#!/usr/bin/env python3
"""
Adversarial Empirical Verification Suite — Challenger 2 (Anti-deadlock & Invariant Boundaries)
Target: Antigravity 2.0 Package 1 Lifecycle Hooks
- scripts/hooks/stop_batch_guard.py
- scripts/hooks/pre_tool_guard.py

Empirically tests:
1. Anti-deadlock safety circuit breaker (simulating 4+ consecutive failed continuations).
2. Timeline protection edge cases in pre_tool_guard.py (project.json vs draft_content.json payloads).
3. Paula Zahn download parameter enforcement (OK.ru video vs banned RSS MP3 & YouTube).
4. Boundary gap discovery (documenting evasion edge cases for quality hardening).
"""
import json
import os
import subprocess
import sys
import unittest

WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def invoke_hook(cmd_args, payload, cwd=WORKSPACE_ROOT):
    p = subprocess.Popen(
        cmd_args,
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    out, err = p.communicate(json.dumps(payload))
    if p.returncode != 0:
        raise RuntimeError(f"Hook command '{' '.join(cmd_args)}' failed (code {p.returncode}): {err}")
    try:
        return json.loads(out.strip())
    except Exception as e:
        raise ValueError(f"Failed to parse hook output as JSON: {out!r}, err: {err!r}") from e


class TestStopBatchGuardDeadlockBreaker(unittest.TestCase):
    """Stress-test the anti-deadlock circuit breaker in stop_batch_guard.py"""

    def setUp(self):
        self.state_file = os.path.join(WORKSPACE_ROOT, ".agents", ".hook_state", "stop_guard_state.json")
        self.manifest_file = os.path.join(WORKSPACE_ROOT, "batch_manifest.json")
        self.had_manifest = os.path.isfile(self.manifest_file)
        self.original_manifest = None
        if self.had_manifest:
            with open(self.manifest_file, "r", encoding="utf-8") as f:
                self.original_manifest = f.read()

        # Reset hook state
        invoke_hook(["python", "scripts/hooks/stop_batch_guard.py"], {"terminationReason": "USER_CANCELED"})

    def tearDown(self):
        # Restore or clean up batch manifest
        if self.had_manifest and self.original_manifest is not None:
            with open(self.manifest_file, "w", encoding="utf-8") as f:
                f.write(self.original_manifest)
        elif os.path.isfile(self.manifest_file):
            os.remove(self.manifest_file)

        # Reset hook state
        invoke_hook(["python", "scripts/hooks/stop_batch_guard.py"], {"terminationReason": "USER_CANCELED"})

    def test_01_emergency_exit_pass_through(self):
        """Emergency and engine abort signals must NEVER be trapped or blocked."""
        reasons = [
            "USER_CANCELED",
            "ERROR",
            "MAX_INVOCATIONS",
            "MAX_FORCED_INVOCATIONS",
            "MAX_TOKEN_BUDGET_EXCEEDED",
        ]
        for r in reasons:
            res = invoke_hook(["python", "scripts/hooks/stop_batch_guard.py"], {"terminationReason": r})
            self.assertEqual(res.get("decision"), "allow_stop", f"Failed to allow emergency exit for {r}")

    def test_02_five_successive_cycles_anti_deadlock_tripwire(self):
        """Simulate a stuck state where remaining tickets are not resolving.

        Cycles 1..4 must force continuation.
        Cycle 5 (after 4 consecutive failed attempts) must trip the safety circuit breaker
        and return 'allow_stop' with safety tripwire message.
        """
        # Create simulated active batch session with an episode that has unresolved tickets
        simulated_manifest = {
            "batch_id": "simulated_deadlock_batch",
            "queue": [
                {"episode_id": "S11E27", "status": "in_progress"}
            ]
        }
        with open(self.manifest_file, "w", encoding="utf-8") as f:
            json.dump(simulated_manifest, f)

        # 4 consecutive cycles of forced continuation
        for cycle in range(1, 5):
            res = invoke_hook(["python", "scripts/hooks/stop_batch_guard.py"], {"terminationReason": "NO_TOOL_CALL"})
            self.assertEqual(
                res.get("decision"),
                "continue",
                f"Cycle {cycle} expected decision 'continue', got {res}",
            )
            self.assertTrue(
                "remediation tickets" in res.get("reason", "").lower() or "pending batch queue" in res.get("reason", "").lower(),
                f"Expected reason to mention tickets or queue, got: {res.get('reason')}",
            )

            # Verify state file tracks continuation count
            self.assertTrue(os.path.isfile(self.state_file), "State file must exist during tracking")
            with open(self.state_file, "r", encoding="utf-8") as f:
                state_data = json.load(f)
            self.assertEqual(
                state_data.get("continuation_count"),
                cycle,
                f"Expected continuation_count={cycle}, got {state_data.get('continuation_count')}",
            )

        # 5th cycle: safety circuit breaker MUST trip
        res_trip = invoke_hook(["python", "scripts/hooks/stop_batch_guard.py"], {"terminationReason": "NO_TOOL_CALL"})
        self.assertEqual(
            res_trip.get("decision"),
            "allow_stop",
            f"Cycle 5 must trip safety breaker and allow_stop, got {res_trip}",
        )
        self.assertIn("Safety tripwire triggered", res_trip.get("reason", ""))
        self.assertIn("4 consecutive attempts", res_trip.get("reason", ""))

        # Verify state file reset to 0 after tripwire
        with open(self.state_file, "r", encoding="utf-8") as f:
            state_data = json.load(f)
        self.assertEqual(
            state_data.get("continuation_count"),
            0,
            "State continuation_count must be reset to 0 after tripwire fires",
        )

    def test_03_no_active_batch_manifest_allows_stop(self):
        """When batch_manifest.json does not exist, stop must be allowed to prevent entrapping ad-hoc tasks."""
        if os.path.isfile(self.manifest_file):
            os.remove(self.manifest_file)

        res = invoke_hook(["python", "scripts/hooks/stop_batch_guard.py"], {"terminationReason": "NO_TOOL_CALL"})
        self.assertEqual(res.get("decision"), "allow_stop")

    def test_04_execution_from_agents_directory(self):
        """Hook must resolve workspace root correctly even when executed from .agents/"""
        agents_dir = os.path.join(WORKSPACE_ROOT, ".agents")
        res = invoke_hook(
            ["python", "scripts/hooks/stop_batch_guard.py"],
            {"terminationReason": "USER_CANCELED"},
            cwd=agents_dir,
        )
        self.assertEqual(res.get("decision"), "allow_stop")


class TestPreToolGuardTimelineProtection(unittest.TestCase):
    """Test timeline protection edge cases in pre_tool_guard.py"""

    def test_01_legitimate_multi_timeline_payload_allowed(self):
        """Valid CapCut Multi-Timeline container payload must be allowed."""
        valid_payload = json.dumps({
            "config": {
                "color_space": -1,
                "render_index_track_mode_on": False,
                "use_float_render": False,
            },
            "id": "5EA7F95B-C8C1-4433-BB05-D308E3E16272",
            "main_timeline_id": "91E08AC5-22FB-47e2-9AA0-7DC300FAEA2B",
            "timelines": [
                {
                    "id": "91E08AC5-22FB-47e2-9AA0-7DC300FAEA2B",
                    "name": "Timeline 01",
                }
            ],
            "version": 0,
        })

        for path in [
            "CapCut_Drafts/test/Timelines/project.json",
            "capcut_drafts\\test\\timelines\\project.json",
            "Timelines/project.json",
            "D:\\True_Crime_Documentary_Full_Package\\CapCut_Drafts\\test\\Timelines\\project.json",
        ]:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "file_write"],
                {"toolCall": {"name": "write_to_file", "args": {"TargetFile": path, "CodeContent": valid_payload}}},
            )
            self.assertEqual(res.get("decision"), "allow", f"Failed to allow valid project.json on path: {path}")

    def test_02_draft_content_payload_denied(self):
        """Attempting to overwrite Timelines/project.json with draft_content payload must be denied."""
        corrupted_payloads = [
            # Payload with tracks
            json.dumps({"tracks": [{"type": "video", "segments": []}]}),
            # Payload with materials
            json.dumps({"materials": {"videos": [], "audios": []}}),
            # Full draft_content structure
            json.dumps({
                "canvas_config": {"width": 1920, "height": 1080},
                "materials": {"videos": []},
                "tracks": [{"id": "t1"}],
            }),
        ]

        for payload in corrupted_payloads:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "file_write"],
                {
                    "toolCall": {
                        "name": "write_to_file",
                        "args": {
                            "TargetFile": "CapCut_Drafts/test/Timelines/project.json",
                            "CodeContent": payload,
                        },
                    }
                },
            )
            self.assertEqual(res.get("decision"), "deny", f"Failed to deny corrupted payload: {payload[:50]}")
            self.assertIn("CRITICAL PRODUCTION VIOLATION", res.get("reason", ""))

    def test_03_broken_and_invalid_json_denied(self):
        """Malformed JSON or missing required container keys must be denied."""
        cases = [
            ("{ malformed json", "SYNTAX ERROR"),
            ("not valid json at all", "SYNTAX ERROR"),
            ("{}", "INVALID CONTAINER INDEX"),
            ('{"main_timeline_id": "test"}', "INVALID CONTAINER INDEX"),
            ('{"timelines": []}', "INVALID CONTAINER INDEX"),
            ('{"config": {}}', "INVALID CONTAINER INDEX"),
        ]

        for code_content, expected_reason in cases:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "file_write"],
                {
                    "toolCall": {
                        "name": "write_to_file",
                        "args": {
                            "TargetFile": "CapCut_Drafts/test/Timelines/project.json",
                            "CodeContent": code_content,
                        },
                    }
                },
            )
            self.assertEqual(res.get("decision"), "deny", f"Failed to deny invalid case: {code_content}")
            self.assertIn(expected_reason, res.get("reason", ""))

    def test_04_replace_file_content_guard(self):
        """replace_file_content tool must also be guarded against corrupted payloads."""
        # Replacement containing tracks without main_timeline_id -> deny
        res = invoke_hook(
            ["python", "scripts/hooks/pre_tool_guard.py", "--target", "file_write"],
            {
                "toolCall": {
                    "name": "replace_file_content",
                    "args": {
                        "TargetFile": "CapCut_Drafts/test/Timelines/project.json",
                        "ReplacementContent": '  "tracks": [],\n  "materials": {}',
                    },
                }
            },
        )
        self.assertEqual(res.get("decision"), "deny")

        # Replacement containing valid snippet -> allow
        res = invoke_hook(
            ["python", "scripts/hooks/pre_tool_guard.py", "--target", "file_write"],
            {
                "toolCall": {
                    "name": "replace_file_content",
                    "args": {
                        "TargetFile": "CapCut_Drafts/test/Timelines/project.json",
                        "ReplacementContent": '  "name": "Timeline 02"',
                    },
                }
            },
        )
        self.assertEqual(res.get("decision"), "allow")

    def test_05_unrelated_files_allowed(self):
        """Writes to non-project.json files must be allowed unconditionally by this guard."""
        cases = [
            ("foo.py", "print('hello world')"),
            ("scripts/test.py", "def foo(): pass"),
            ("CapCut_Drafts/test/draft_content.json", json.dumps({"materials": {}, "tracks": []})),
            ("other_timelines/notes.txt", "Some text with 'tracks' and 'materials' mentioned"),
        ]

        for path, content in cases:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "file_write"],
                {
                    "toolCall": {
                        "name": "write_to_file",
                        "args": {
                            "TargetFile": path,
                            "CodeContent": content,
                        },
                    }
                },
            )
            self.assertEqual(res.get("decision"), "allow", f"Unrelated file write blocked: {path}")


class TestPreToolGuardPaulaZahnEnforcement(unittest.TestCase):
    """Test Paula Zahn download parameter enforcement in pre_tool_guard.py"""

    def test_01_valid_okru_command_allowed(self):
        """Command using --mode okru must be allowed."""
        cmd = "python scripts/download_paula_zahn_sources.py --mode okru"
        res = invoke_hook(
            ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
            {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
        )
        self.assertEqual(res.get("decision"), "allow")

    def test_02_banned_rss_feed_denied(self):
        """Commands specifying --mode rss must be denied with RULE 10 VIOLATION."""
        cmds = [
            "python scripts/download_paula_zahn_sources.py --mode rss",
            "python scripts/download_paula_zahn_sources.py --mode RSS",
            "python scripts/download_paula_zahn_sources.py --limit 5 --mode rss",
        ]
        for cmd in cmds:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
                {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
            )
            self.assertEqual(res.get("decision"), "deny", f"Failed to deny banned RSS command: {cmd}")
            self.assertIn("RULE 10 VIOLATION", res.get("reason", ""))
            self.assertIn("audio-only rss", res.get("reason", "").lower())

    def test_03_audioboom_and_mp3_sources_denied(self):
        """Commands referencing audioboom or .mp3 for Paula Zahn must be denied."""
        cmds = [
            "python scripts/download_paula_zahn_sources.py --url https://audioboom.com/channel/on-the-case",
            "python scripts/download_paula_zahn_sources.py --output ep1.mp3",
            "yt-dlp https://audioboom.com/posts/123 -o paula_zahn.mp3",
            "yt-dlp -x --audio-format mp3 https://ok.ru/video/123 -o paula_zahn_s28e01.mp3",
            "curl https://rss.art19.com/on-the-case -o paula_zahn_feed.xml",
            "python scripts/download_paula_zahn_sources.py --source podcast",
        ]
        for cmd in cmds:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
                {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
            )
            self.assertEqual(res.get("decision"), "deny", f"Failed to deny audioboom/mp3 command: {cmd}")
            self.assertIn("RULE 10 VIOLATION", res.get("reason", ""))

    def test_04_youtube_sources_for_paula_zahn_denied(self):
        """Commands referencing YouTube sources for Paula Zahn must be denied."""
        cmds = [
            "yt-dlp https://www.youtube.com/watch?v=12345 -o paula_zahn_s28e01.mp4",
            "yt-dlp https://youtu.be/12345 -o paula_zahn_ep2.mp4",
            "yt_dlp ytdl://youtube.com/watch?v=123 paula_zahn",
            "python scripts/download_paula_zahn_sources.py --url https://youtube.com/watch?v=123",
        ]
        for cmd in cmds:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
                {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
            )
            self.assertEqual(res.get("decision"), "deny", f"Failed to deny YouTube Paula Zahn command: {cmd}")
            self.assertIn("RULE 10 VIOLATION", res.get("reason", ""))
            self.assertIn("youtube", res.get("reason", "").lower())

    def test_05_parameter_rewriting_to_force_okru(self):
        """Command with non-okru parameter must be rewritten to --mode okru."""
        cmd = "python scripts/download_paula_zahn_sources.py --mode fast --limit 5"
        res = invoke_hook(
            ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
            {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
        )
        self.assertEqual(res.get("decision"), "allow")
        overwritten_cmd = res.get("overwrite", {}).get("CommandLine", "")
        self.assertIn("--mode okru", overwritten_cmd)

    def test_06_unrelated_commands_allowed(self):
        """Commands not targeting Paula Zahn downloads must be allowed."""
        cmds = [
            "pytest tests/",
            "python scripts/download_broll.py",
            "yt-dlp https://www.youtube.com/watch?v=12345 -o forensic_files_s13e01.mp4",
            "git status",
        ]
        for cmd in cmds:
            res = invoke_hook(
                ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
                {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
            )
            self.assertEqual(res.get("decision"), "allow", f"Unrelated command blocked: {cmd}")

    def test_07_parameter_equals_rss_denied(self):
        """Commands specifying --mode=rss must be denied with RULE 10 VIOLATION."""
        cmd = "python scripts/download_paula_zahn_sources.py --mode=rss"
        res = invoke_hook(
            ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
            {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
        )
        self.assertEqual(res.get("decision"), "deny", f"Expected --mode=rss to be denied, got {res}")
        self.assertIn("RULE 10 VIOLATION", res.get("reason", ""))

    def test_08_hyphenated_podcast_slug_denied(self):
        """Commands referencing hyphenated Paula Zahn podcast slugs must be denied."""
        cmd = "curl -O https://audioboom.com/channel/on-the-case-with-paula-zahn.mp3"
        res = invoke_hook(
            ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
            {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
        )
        self.assertEqual(res.get("decision"), "deny", f"Expected hyphenated podcast URL to be denied, got {res}")
        self.assertIn("RULE 10 VIOLATION", res.get("reason", ""))

    def test_09_parameter_equals_fast_rewritten(self):
        """Commands specifying --mode=fast must be rewritten to --mode okru."""
        cmd = "python scripts/download_paula_zahn_sources.py --mode=fast --limit 5"
        res = invoke_hook(
            ["python", "scripts/hooks/pre_tool_guard.py", "--target", "command_exec"],
            {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}},
        )
        self.assertEqual(res.get("decision"), "allow")
        overwritten_cmd = res.get("overwrite", {}).get("CommandLine", "")
        self.assertEqual(overwritten_cmd, "python scripts/download_paula_zahn_sources.py --mode okru --limit 5")


if __name__ == "__main__":
    unittest.main()
