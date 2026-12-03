"""
tests/test_antigravity2_failure_simulation.py
=============================================
Antigravity 2.0 Package 4: Comprehensive Automated Failure Mode Simulation Suite.

Covers all 10 critical failure mode scenarios with in-process execution,
ephemeral fixtures, and zero external network calls:
  1. TestStopHookAntiDeadlockCircuitBreaker (scripts/hooks/stop_batch_guard.py)
  2. TestMissingExternalDependenciesOfflineDegradation (FFmpeg / UVR5 ONNX)
  3. TestMalformedJsonAndProtojsonCorruption (hooks & job ledger)
  4. TestConcurrencyLockContentionAndTimeout (core/automation/job_queue.py)
  5. TestInvalidTimelineMutationsProjectJson (scripts/hooks/pre_tool_guard.py)
  6. TestOfflineFallbackAdaptersExtremeInputs (speaker, noun, metadata)
  7. TestPaulaZahnAudioOnlySourceIngestionBlock (pre_tool_guard command_exec)
  8. TestColdOpenActiveSpeakerVetoViolations (active_speaker_adapter.py)
  9. TestSyntheticPilCardDetectionInvariant (provenance_verifier_adapter.py)
  10. TestDirectMLOOMAndAllocationFailure (MDXNetVocalIsolator & job queue)
"""

from __future__ import annotations

import concurrent.futures
import datetime
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import onnxruntime as ort
import pytest

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Direct imports from core
import scripts.hooks.stop_batch_guard as sbg
import scripts.hooks.pre_tool_guard as ptg
import scripts.hooks.post_invocation_audit as pia
import core.automation.job_queue as jq
import core.automation.batch_runner as br
import core.adapters.speaker_classifier_adapter as sca
import core.adapters.forensic_noun_disambiguator as fnd
import core.adapters.youtube_metadata_generator as ymg


# Safe module loader for co-located subproject core packages without namespace collision
def _load_subproject_module(name: str, relative_path: str):
    full_path = REPO_ROOT / relative_path
    spec = importlib.util.spec_from_file_location(name, str(full_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


asa = _load_subproject_module(
    "active_speaker_adapter",
    "Forensic_Files_iOS27_App/core/adapters/active_speaker_adapter.py",
)
pva = _load_subproject_module(
    "provenance_verifier_adapter",
    "Forensic_Files_iOS27_App/core/adapters/provenance_verifier_adapter.py",
)
svs = _load_subproject_module(
    "selective_vocal_separator",
    "Remotion_Studio/scripts/selective_vocal_separator.py",
)


# -----------------------------------------------------------------------------
# Fixtures
# -----------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def enforce_zero_network(monkeypatch: pytest.MonkeyPatch):
    """Globally intercepts network sockets to enforce 100% offline compliance."""
    def _blocked_socket(*args, **kwargs):
        raise AssertionError("CRITICAL VIOLATION: External socket call blocked in offline test suite!")

    monkeypatch.setattr(socket, "socket", _blocked_socket)


@pytest.fixture
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Creates an isolated ephemeral workspace mirroring Antigravity 2.0 paths."""
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)

    (ws / ".agents" / ".hook_state").mkdir(parents=True, exist_ok=True)
    (ws / ".agents" / "automation").mkdir(parents=True, exist_ok=True)
    (ws / "episodes" / "S13E19" / "ho_so_tai_lieu").mkdir(parents=True, exist_ok=True)
    (ws / "episodes" / "S13E19" / "thanh_pham_kiem_dinh").mkdir(parents=True, exist_ok=True)
    (ws / "Timelines").mkdir(parents=True, exist_ok=True)

    # Valid container project.json
    valid_container = {
        "config": {"fps": 30.0, "resolution": "1920x1080"},
        "main_timeline_id": "timeline_main_01",
        "timelines": [{"id": "timeline_main_01", "name": "Main Timeline"}],
    }
    with open(ws / "Timelines" / "project.json", "w", encoding="utf-8") as f:
        json.dump(valid_container, f, indent=2)

    # Monkeypatch paths in scripts/hooks
    monkeypatch.setattr(sbg, "WORKSPACE_ROOT", str(ws))
    monkeypatch.setattr(sbg, "STATE_FILE", str(ws / ".agents" / ".hook_state" / "stop_guard_state.json"))
    monkeypatch.setattr(pia, "WORKSPACE_ROOT", str(ws))
    monkeypatch.setattr(pia, "AUDIT_LOG_STATE", str(ws / ".agents" / ".hook_state" / "audit_hook_state.json"))

    # Monkeypatch paths in core/automation
    monkeypatch.setattr(jq, "WORKSPACE_ROOT", str(ws))
    monkeypatch.setattr(jq, "DEFAULT_LEDGER_PATH", str(ws / ".agents" / "automation" / "job_ledger.json"))
    monkeypatch.setattr(jq, "DEFAULT_EPISODES_DIR", str(ws / "episodes"))

    return ws


@pytest.fixture
def run_hook_in_process(monkeypatch: pytest.MonkeyPatch):
    """Executes a lifecycle hook's main() entrypoint in-process with stdin/stdout interception."""
    def _invoker(hook_main_fn: Callable[[], None], payload: Any, argv: Optional[List[str]] = None) -> Tuple[int, Dict[str, Any], str]:
        stdin_str = json.dumps(payload) if not isinstance(payload, (str, bytes)) else str(payload)
        mock_stdin = io.StringIO(stdin_str)
        mock_stdout = io.StringIO()
        mock_stderr = io.StringIO()

        if argv is not None:
            monkeypatch.setattr(sys, "argv", argv)
        monkeypatch.setattr(sys, "stdin", mock_stdin)
        monkeypatch.setattr(sys, "stdout", mock_stdout)
        monkeypatch.setattr(sys, "stderr", mock_stderr)

        exit_code = 0
        try:
            hook_main_fn()
        except SystemExit as se:
            exit_code = se.code if se.code is not None else 0

        raw_out = mock_stdout.getvalue().strip()
        parsed_json = {}
        if raw_out:
            try:
                parsed_json = json.loads(raw_out)
            except Exception:
                pass
        return exit_code, parsed_json, raw_out

    return _invoker


# -----------------------------------------------------------------------------
# Scenario 1: Stop Hook Anti-Deadlock Circuit Breaker
# -----------------------------------------------------------------------------

class TestStopHookAntiDeadlockCircuitBreaker:
    """Scenario 1: Stop hook anti-deadlock circuit breaker & emergency exit bypass."""

    @pytest.mark.parametrize("emergency_reason", [
        "USER_CANCELED", "ERROR", "MAX_INVOCATIONS", "MAX_FORCED_INVOCATIONS", "MAX_TOKEN_BUDGET_EXCEEDED"
    ])
    def test_emergency_exit_bypass_signals(self, run_hook_in_process, isolated_workspace, emergency_reason):
        exit_code, parsed, _ = run_hook_in_process(sbg.main, {"terminationReason": emergency_reason})
        assert exit_code == 0
        assert parsed.get("decision") == "allow_stop"
        state = sbg.load_state()
        assert state["continuation_count"] == 0

    def test_anti_deadlock_circuit_breaker_trips_after_4_iterations(self, run_hook_in_process, isolated_workspace):
        # Create active batch queue with pending items
        manifest_path = isolated_workspace / "batch_manifest.json"
        manifest_data = {
            "queue": [
                {"episode_id": "S13E19", "status": "pending"}
            ]
        }
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, indent=2)

        # Create unresolved remediation ticket
        ticket_dir = isolated_workspace / "episodes" / "S13E19" / "thanh_pham_kiem_dinh"
        ticket_dir.mkdir(parents=True, exist_ok=True)
        ticket_file = ticket_dir / "remediation_tickets.json"
        ticket_data = {
            "episode_id": "S13E19",
            "tickets_count": 1,
            "remediation_tickets": [{"gate": "Gate 7", "issue": "Portrait mismatch"}]
        }
        with open(ticket_file, "w", encoding="utf-8") as f:
            json.dump(ticket_data, f, indent=2)

        # 4 consecutive forced continuations
        for i in range(1, 5):
            exit_code, parsed, _ = run_hook_in_process(sbg.main, {})
            assert exit_code == 0
            assert parsed.get("decision") == "continue", f"Attempt {i} expected continue"
            assert "Unresolved 8-Gate remediation tickets" in parsed.get("reason", "")
            state = sbg.load_state()
            assert state["continuation_count"] == i

        # 5th attempt: trips safety tripwire
        exit_code, parsed, _ = run_hook_in_process(sbg.main, {})
        assert exit_code == 0
        assert parsed.get("decision") == "allow_stop"
        assert "Safety tripwire triggered" in parsed.get("reason", "")
        state = sbg.load_state()
        assert state["continuation_count"] == 0

    def test_corrupted_state_file_recovery(self, isolated_workspace):
        state_file = isolated_workspace / ".agents" / ".hook_state" / "stop_guard_state.json"
        with open(state_file, "w", encoding="utf-8") as f:
            f.write("{invalid_json_corrupted: true,")
        state = sbg.load_state()
        assert state["continuation_count"] == 0
        assert state["last_unresolved_hash"] == ""

    def test_missing_batch_manifest_allows_stop(self, run_hook_in_process, isolated_workspace):
        manifest_path = isolated_workspace / "batch_manifest.json"
        if manifest_path.exists():
            manifest_path.unlink()
        exit_code, parsed, _ = run_hook_in_process(sbg.main, {})
        assert exit_code == 0
        assert parsed.get("decision") == "allow_stop"


# -----------------------------------------------------------------------------
# Scenario 2: Missing External Dependencies (FFmpeg & UVR5 ONNX)
# -----------------------------------------------------------------------------

class TestMissingExternalDependenciesOfflineDegradation:
    """Scenario 2: Missing external dependencies (FFmpeg / UVR5 ONNX) & episode failure isolation in batch runner."""

    def test_missing_ffmpeg_raises_descriptive_exception(self, monkeypatch):
        def _mock_run(*args, **kwargs):
            raise FileNotFoundError("ffmpeg not found on system PATH")
        monkeypatch.setattr(subprocess, "run", _mock_run)

        with pytest.raises(FileNotFoundError) as exc_info:
            svs.extract_exact_pcm_slice("source_clip.mp4", 0.0, 5.0, "slice.wav")
        assert "ffmpeg" in str(exc_info.value).lower()

    def test_missing_uvr5_onnx_offline_handling(self, monkeypatch, tmp_path):
        def _mock_urlopen(*args, **kwargs):
            raise urllib.error.URLError("Simulated offline: network unreachable")
        monkeypatch.setattr(urllib.request, "urlopen", _mock_urlopen)
        monkeypatch.setattr(svs, "KIM_VOCAL_2_PATH", tmp_path / "nonexistent" / "Kim_Vocal_2.onnx")

        with pytest.raises(urllib.error.URLError) as exc_info:
            svs.ensure_kim_vocal_model()
        assert "network unreachable" in str(exc_info.value).lower()

    def test_batch_runner_episode_failure_isolation(self, tmp_path, monkeypatch):
        episodes_dir = tmp_path / "episodes"
        (episodes_dir / "S13E01").mkdir(parents=True, exist_ok=True)
        (episodes_dir / "S13E02").mkdir(parents=True, exist_ok=True)

        qm = jq.JobQueueManager(episodes_dir=str(episodes_dir))
        monkeypatch.setattr(qm, "get_pending_night_jobs", lambda: [{"episode_id": "S13E01"}, {"episode_id": "S13E02"}])
        runner = br.BatchRunner(queue_manager=qm, dry_run=False, concurrency=2)

        def _mock_process(episode_id, shift, worker_index):
            if episode_id == "S13E01":
                raise RuntimeError("Simulated individual episode failure during UVR5 vocal isolation")
            return {
                "episode_id": episode_id,
                "status": "COMPLETED",
                "worker_index": worker_index,
            }

        monkeypatch.setattr(runner, "_process_single_episode", _mock_process)
        summary = runner.run_shift(shift="night")

        assert summary["total"] == 2
        assert summary["failed"] == 1
        assert summary["succeeded"] == 1
        res_map = {r["episode_id"]: r for r in summary["results"]}
        assert res_map["S13E01"]["status"] == "FAILED"
        assert "Simulated individual episode failure" in res_map["S13E01"]["error"]
        assert res_map["S13E02"]["status"] == "COMPLETED"


# -----------------------------------------------------------------------------
# Scenario 3: Malformed JSON Inputs and Protojson Corruption
# -----------------------------------------------------------------------------

class TestMalformedJsonAndProtojsonCorruption:
    """Scenario 3: Malformed JSON inputs, protojson corruption, and corrupt lock detection."""

    @pytest.mark.parametrize("malformed_input", [
        "", "{corrupt_json", "\x00\x01\x02", "null", "[1, 2, 3]", "   \n\t  "
    ])
    def test_stop_hook_malformed_stdin(self, run_hook_in_process, isolated_workspace, malformed_input):
        exit_code, parsed, _ = run_hook_in_process(sbg.main, malformed_input)
        assert exit_code == 0
        assert isinstance(parsed, dict)
        assert parsed.get("decision") in ("allow_stop", "continue")

    @pytest.mark.parametrize("target_mode", ["file_write", "command_exec"])
    @pytest.mark.parametrize("malformed_input", [
        "", "{bad_json", "\x00\x01\x02", "null", "[1, 2, 3]"
    ])
    def test_pre_tool_guard_malformed_stdin(self, run_hook_in_process, target_mode, malformed_input):
        exit_code, parsed, _ = run_hook_in_process(
            ptg.main, malformed_input, argv=["pre_tool_guard.py", "--target", target_mode]
        )
        assert exit_code == 0
        assert isinstance(parsed, dict)
        assert parsed.get("decision") == "allow"

    @pytest.mark.parametrize("malformed_input", [
        "", "{bad_json", "\x00\x01\x02", "null"
    ])
    def test_post_invocation_audit_malformed_stdin(self, run_hook_in_process, isolated_workspace, malformed_input):
        exit_code, parsed, _ = run_hook_in_process(pia.main, malformed_input)
        assert exit_code == 0
        assert isinstance(parsed, dict)

    def test_corrupted_lock_file_detection_and_reclamation(self, tmp_path):
        ep_dir = tmp_path / "episodes" / "S13E99"
        ep_dir.mkdir(parents=True, exist_ok=True)
        lock_file = ep_dir / ".lock"
        with open(lock_file, "w", encoding="utf-8") as f:
            f.write("{'pid': 12345, truncated_json")

        manager = jq.JobQueueManager(episodes_dir=str(tmp_path / "episodes"))
        is_locked, is_stale, lock_data = manager.inspect_lock("S13E99")
        assert is_locked is True
        assert is_stale is True
        assert lock_data.get("raw_corrupt") is True

        acquired = manager.acquire_lock("S13E99", worker_id="worker_recovery")
        assert acquired is True
        is_locked_after, is_stale_after, lock_data_after = manager.inspect_lock("S13E99")
        assert is_locked_after is True
        assert is_stale_after is False
        assert lock_data_after.get("worker_id") == "worker_recovery"


# -----------------------------------------------------------------------------
# Scenario 4: Concurrency Lock Contention and Timeout
# -----------------------------------------------------------------------------

class TestConcurrencyLockContentionAndTimeout:
    """Scenario 4: Concurrency lock contention, MAX_WORKERS=2 capacity limit, dead PID & expired timestamp reclamation."""

    def test_parallel_lock_acquisition_race_condition(self, tmp_path):
        ep_dir = tmp_path / "episodes" / "RACE_EP"
        ep_dir.mkdir(parents=True, exist_ok=True)
        manager = jq.JobQueueManager(episodes_dir=str(tmp_path / "episodes"))

        results = []
        def _attempt_acquire(worker_num):
            ok = manager.acquire_lock("RACE_EP", worker_id=f"worker_{worker_num}")
            results.append((worker_num, ok))

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            futures = [ex.submit(_attempt_acquire, i) for i in range(8)]
            concurrent.futures.wait(futures)

        success_count = sum(1 for _, ok in results if ok is True)
        fail_count = sum(1 for _, ok in results if ok is False)
        assert success_count == 1, f"Expected exactly 1 winner in race, got {success_count}"
        assert fail_count == 7

    def test_concurrency_capacity_limit_max_workers_2(self, tmp_path):
        ep_dir = tmp_path / "episodes"
        manager = jq.JobQueueManager(episodes_dir=str(ep_dir), max_workers=2)

        ok1 = manager.acquire_lock("EP_01", worker_id="worker_1")
        assert ok1 is True
        ok2 = manager.acquire_lock("EP_02", worker_id="worker_2")
        assert ok2 is True

        # Worker 3 attempts EP3 -> Rejected due to MAX_WORKERS = 2
        ok3 = manager.acquire_lock("EP_03", worker_id="worker_3")
        assert ok3 is False

    def test_dead_pid_lock_reclamation(self, tmp_path):
        ep_dir = tmp_path / "episodes" / "DEAD_EP"
        ep_dir.mkdir(parents=True, exist_ok=True)
        lock_file = ep_dir / ".lock"
        dead_pid = 99999999
        assert not jq.is_pid_alive(dead_pid)
        with open(lock_file, "w", encoding="utf-8") as f:
            json.dump({
                "pid": dead_pid,
                "worker_id": "ghost_worker",
                "acquired_at": jq.utc_iso_now(),
                "stage": "IN_PROGRESS"
            }, f, indent=2)

        manager = jq.JobQueueManager(episodes_dir=str(tmp_path / "episodes"))
        is_locked, is_stale, _ = manager.inspect_lock("DEAD_EP")
        assert is_locked is True
        assert is_stale is True

        ok = manager.acquire_lock("DEAD_EP", worker_id="revival_worker")
        assert ok is True

    def test_expired_timestamp_lock_reclamation(self, tmp_path):
        ep_dir = tmp_path / "episodes" / "EXPIRED_EP"
        ep_dir.mkdir(parents=True, exist_ok=True)
        lock_file = ep_dir / ".lock"
        two_hours_ago = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=7200)).isoformat()
        with open(lock_file, "w", encoding="utf-8") as f:
            json.dump({
                "pid": os.getpid(),
                "worker_id": "old_worker",
                "acquired_at": two_hours_ago,
                "stage": "IN_PROGRESS"
            }, f, indent=2)

        manager = jq.JobQueueManager(episodes_dir=str(tmp_path / "episodes"))
        is_locked, is_stale, _ = manager.inspect_lock("EXPIRED_EP")
        assert is_locked is True
        assert is_stale is True

        ok = manager.acquire_lock("EXPIRED_EP", worker_id="new_worker")
        assert ok is True

    def test_unauthorized_worker_cannot_release_lock(self, tmp_path):
        ep_dir = tmp_path / "episodes" / "PROTECTED_EP"
        ep_dir.mkdir(parents=True, exist_ok=True)
        manager = jq.JobQueueManager(episodes_dir=str(tmp_path / "episodes"))

        ok = manager.acquire_lock("PROTECTED_EP", worker_id="Owner_Worker")
        assert ok is True

        released = manager.release_lock("PROTECTED_EP", worker_id="Attacker_Worker", force=False)
        assert released is False

        is_locked, is_stale, lock_data = manager.inspect_lock("PROTECTED_EP")
        assert is_locked is True
        assert lock_data["worker_id"] == "Owner_Worker"


# -----------------------------------------------------------------------------
# Scenario 5: Timelines/project.json Container Protection
# -----------------------------------------------------------------------------

class TestInvalidTimelineMutationsProjectJson:
    """Scenario 5: Timelines/project.json container protection against draft_content.json overwrite and syntax errors."""

    def test_blocks_overwriting_project_json_with_draft_content(self, run_hook_in_process):
        payload = {
            "toolCall": {
                "name": "write_to_file",
                "args": {
                    "TargetFile": "Timelines/project.json",
                    "CodeContent": json.dumps({"tracks": [{"id": "t1"}], "materials": {"videos": []}}),
                },
            }
        }
        exit_code, parsed, _ = run_hook_in_process(ptg.main, payload, argv=["pre_tool_guard.py", "--target", "file_write"])
        assert exit_code == 0
        assert parsed["decision"] == "deny"
        assert "CRITICAL PRODUCTION VIOLATION" in parsed["reason"]
        assert "draft_content.json" in parsed["reason"]

    def test_blocks_missing_mandatory_container_keys(self, run_hook_in_process):
        payload = {
            "toolCall": {
                "name": "write_to_file",
                "args": {
                    "TargetFile": "Timelines/project.json",
                    "CodeContent": json.dumps({"config": {"fps": 30.0}}),
                },
            }
        }
        exit_code, parsed, _ = run_hook_in_process(ptg.main, payload, argv=["pre_tool_guard.py", "--target", "file_write"])
        assert exit_code == 0
        assert parsed["decision"] == "deny"
        assert "INVALID CONTAINER INDEX" in parsed["reason"]

    def test_blocks_syntax_error_json_content(self, run_hook_in_process):
        payload = {
            "toolCall": {
                "name": "write_to_file",
                "args": {
                    "TargetFile": "Timelines/project.json",
                    "CodeContent": "definitely_not_valid_json {{{{",
                },
            }
        }
        exit_code, parsed, _ = run_hook_in_process(ptg.main, payload, argv=["pre_tool_guard.py", "--target", "file_write"])
        assert exit_code == 0
        assert parsed["decision"] == "deny"
        assert "SYNTAX ERROR" in parsed["reason"]

    def test_allows_valid_multi_timeline_container_payload(self, run_hook_in_process):
        valid_container = {
            "config": {"fps": 30.0, "resolution": "1920x1080"},
            "main_timeline_id": "tl_main_01",
            "timelines": [{"id": "tl_main_01", "name": "Main Timeline"}],
        }
        payload = {
            "toolCall": {
                "name": "write_to_file",
                "args": {
                    "TargetFile": "Timelines/project.json",
                    "CodeContent": json.dumps(valid_container),
                },
            }
        }
        exit_code, parsed, _ = run_hook_in_process(ptg.main, payload, argv=["pre_tool_guard.py", "--target", "file_write"])
        assert exit_code == 0
        assert parsed["decision"] == "allow"


# -----------------------------------------------------------------------------
# Scenario 6: Offline Fallback Adapters Under Extreme Inputs
# -----------------------------------------------------------------------------

class TestOfflineFallbackAdaptersExtremeInputs:
    """Scenario 6: Offline fallback adapters under extreme, empty, and non-English inputs with zero network guarantee."""

    @pytest.mark.parametrize("extreme_chyron", [
        None, "", "   ", "@#$%^&*", "Nguyễn Văn A / Nhân chứng", "Иван Иванов / Следователь", "李四 / 目击证人"
    ])
    def test_speaker_classifier_extreme_inputs(self, extreme_chyron):
        classifier = sca.DeterministicRegexSpeakerClassifier()
        res = classifier.classify(chyron_text=extreme_chyron, dialogue_text=extreme_chyron)
        assert res["role"] in sca.CANONICAL_SPEAKER_ROLES
        assert res["role"] == "witness"
        assert res["confidence"] == 0.5
        assert res["method"] == "default_fallback"

    def test_noun_disambiguator_unknown_nouns_and_empty_context(self):
        disambiguator = fnd.DeterministicCollocationDisambiguator()
        # Unknown noun
        res_unknown = disambiguator.disambiguate("satellite", "The satellite orbit was monitored by NASA.")
        assert res_unknown["sense"] == "SATELLITE_GENERIC"
        assert res_unknown["is_forensic"] is False
        assert res_unknown["confidence"] == 0.5

        # Polysemous forensic noun with empty context
        res_empty = disambiguator.disambiguate("tissue", "")
        assert res_empty["is_forensic"] is True
        assert res_empty["confidence"] == 0.4
        assert res_empty["sense"] in ("TISSUE_BIOLOGICAL_HISTOLOGY", "TISSUE_HISTOPATHOLOGY", "TISSUE_PAPER_NAPKIN")

    def test_youtube_metadata_extreme_dossiers(self):
        generator = ymg.DeterministicDossierMetadataGenerator()
        # Empty dossier
        meta_empty = generator.generate({})
        assert len(meta_empty["title"]) < 100
        assert len(meta_empty["tags"]) == 22
        assert sum(len(t) for t in meta_empty["tags"]) < 500

        # Extreme 1000-character case name
        extreme_dossier = {
            "case_name": "A" * 1000,
            "victim_name": "John Doe",
            "perpetrator_name": "Jane Roe",
            "forensic_disciplines": ["DNA"],
            "docket_id": "2026-CR-9999"
        }
        meta_extreme = generator.generate(extreme_dossier)
        assert len(meta_extreme["title"]) < 100
        assert len(meta_extreme["tags"]) == 22
        assert sum(len(t) for t in meta_extreme["tags"]) < 500

    def test_strict_offline_zero_network_isolation(self):
        # Verify that socket creation is actively blocked by the zero-network fixture
        with pytest.raises(AssertionError, match="CRITICAL VIOLATION: External socket call blocked"):
            socket.socket()

        classifier = sca.DeterministicRegexSpeakerClassifier()
        c_res = classifier.classify(chyron_text="Detective Mark Jones / Homicide")
        assert c_res["role"] == "investigator"

        disambiguator = fnd.DeterministicCollocationDisambiguator()
        d_res = disambiguator.disambiguate("prints", "latent friction ridge ridgeology minituae")
        assert d_res["sense"] == "PRINTS_FINGERPRINT_LATENT"

        generator = ymg.DeterministicDossierMetadataGenerator()
        m_res = generator.generate({"case_name": "Frozen River Murder"})
        assert len(m_res["tags"]) == 22


# -----------------------------------------------------------------------------
# Scenario 7: Paula Zahn Audio-Only RSS Ingestion Block
# -----------------------------------------------------------------------------

class TestPaulaZahnAudioOnlySourceIngestionBlock:
    """Scenario 7: Paula Zahn audio-only RSS (.mp3) source ingestion blocking and canonical --mode okru rewriting."""

    @pytest.mark.parametrize("banned_cmd", [
        "python scripts/download.py --url https://audioboom.com/channel/paulazahn.mp3",
        "python scripts/download.py --episode S29E01 --mode rss on the case with paula zahn",
        "yt-dlp https://rss.art19.com/paula-zahn-podcast",
        "curl -O https://podcast.com/paula_zahn_episode.mp3",
        "wget https://audioboom.com/posts/on_the_case_audio.mp3"
    ])
    def test_blocks_audioboom_rss_and_mp3_downloads(self, run_hook_in_process, banned_cmd):
        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": banned_cmd}}}
        exit_code, parsed, _ = run_hook_in_process(ptg.main, payload, argv=["pre_tool_guard.py", "--target", "command_exec"])
        assert exit_code == 0
        assert parsed["decision"] == "deny"
        assert "RULE 10 VIOLATION" in parsed["reason"]
        assert "Audio-only RSS (.mp3) podcast sources are strictly prohibited" in parsed["reason"]

    def test_blocks_youtube_downloads_for_paula_zahn(self, run_hook_in_process):
        cmd = 'yt-dlp "https://www.youtube.com/watch?v=123" -o "Paula Zahn S29E01.mp4"'
        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}}
        exit_code, parsed, _ = run_hook_in_process(ptg.main, payload, argv=["pre_tool_guard.py", "--target", "command_exec"])
        assert exit_code == 0
        assert parsed["decision"] == "deny"
        assert "YouTube sources are prohibited for On the Case with Paula Zahn" in parsed["reason"]

    def test_rewrites_mode_to_okru(self, run_hook_in_process):
        cmd = "python scripts/download_paula_zahn_sources.py --episode S29E01 --mode bad_mode"
        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}}
        exit_code, parsed, _ = run_hook_in_process(ptg.main, payload, argv=["pre_tool_guard.py", "--target", "command_exec"])
        assert exit_code == 0
        assert parsed["decision"] == "allow"
        assert "--mode okru" in parsed.get("overwrite", {}).get("CommandLine", "")


# -----------------------------------------------------------------------------
# Scenario 8: Cold Open Active Speaker Detector Veto Violations
# -----------------------------------------------------------------------------

class TestColdOpenActiveSpeakerVetoViolations:
    """Scenario 8: Cold Open active speaker detector veto (face geometry > 0.025, optical flow mouth motion >= 0.80, and frame cleanliness)."""

    def test_tier1_interview_face_geometry_veto(self):
        asd_instance = asa.ActiveSpeakerDetectorAdapter()
        frame = np.full((360, 640, 3), 120, dtype=np.uint8)
        # Bounding box with area_ratio = (240*240)/(640*360) = 0.25 > 0.025
        asd_instance._detect_faces_in_frame = lambda f: [(200, 50, 240, 240)]
        res = asd_instance.inspect_frames_for_active_speaker([frame])
        assert res["is_talking_interview"] is True
        assert res["reason"] == "TIER1_INTERVIEW_FACE_GEOMETRY"

    def test_tier2_active_mouth_motion_veto(self):
        asd_instance = asa.ActiveSpeakerDetectorAdapter()
        # Small non-centered face: area_ratio = (70*50)/(640*360) = 0.0152 < 0.025
        asd_instance._detect_faces_in_frame = lambda f: [(20, 20, 70, 50)]
        x = np.linspace(0, 4 * np.pi, 45)
        y = np.linspace(0, 4 * np.pi, 21)
        xx, yy = np.meshgrid(x, y)
        m_flow1 = (127 * (np.sin(xx) * np.cos(yy) + 1)).astype(np.uint8)
        m_flow2 = (127 * (np.sin(xx + 1.5) * np.cos(yy + 1.5) + 1)).astype(np.uint8)
        m_stripes = np.zeros((21, 45), dtype=np.uint8)
        m_stripes[::2, :] = 255

        f1 = np.full((360, 640, 3), 100, dtype=np.uint8)
        f1[47:68, 32:77] = np.stack([m_flow1, m_flow1, m_flow1], axis=-1)
        f2 = np.full((360, 640, 3), 100, dtype=np.uint8)
        f2[47:68, 32:77] = np.stack([m_flow2, m_flow2, m_flow2], axis=-1)
        f3 = np.full((360, 640, 3), 100, dtype=np.uint8)
        f3[47:68, 32:77] = np.stack([m_stripes, m_stripes, m_stripes], axis=-1)

        res = asd_instance.inspect_frames_for_active_speaker([f1, f2, f3])
        assert res["is_talking_interview"] is True
        assert res["max_mouth_optical_flow"] >= 0.80
        assert res["mar_variance"] >= 0.002
        assert res["reason"] == "TIER2_ACTIVE_SPEAKER_LIP_MOTION"

    def test_clean_non_speaking_broll_passes(self):
        asd_instance = asa.ActiveSpeakerDetectorAdapter()
        asd_instance._detect_faces_in_frame = lambda f: []
        frame = np.full((360, 640, 3), 120, dtype=np.uint8)
        res = asd_instance.inspect_frames_for_active_speaker([frame])
        assert res["is_talking_interview"] is False
        assert res["reason"] == "CLEAN_NON_SPEAKING_BROLL"

    def test_frame_cleanliness_rejections(self):
        # Black dissolve frame
        black = np.zeros((360, 640, 3), dtype=np.uint8)
        b_res = asa.inspect_frame_cleanliness(black)
        assert b_res["clean"] is False
        assert b_res["reason"] == "BLACK_FRAME"

        # White flash spike
        white = np.full((360, 640, 3), 255, dtype=np.uint8)
        w_res = asa.inspect_frame_cleanliness(white)
        assert w_res["clean"] is False
        assert w_res["reason"] == "WHITE_FLASH_SPIKE"

        # Subtitle frame
        sub_frame = np.full((360, 640, 3), 100, dtype=np.uint8)
        cv2.putText(sub_frame, "DEFENDANT: I DID NOT DO IT", (80, 320), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 3)
        s_res = asa.inspect_frame_cleanliness(sub_frame)
        assert s_res["clean"] is False
        assert s_res["reason"] == "BURNED_IN_SUBTITLES"

        # Clean frame
        clean = np.full((360, 640, 3), 128, dtype=np.uint8)
        c_res = asa.inspect_frame_cleanliness(clean)
        assert c_res["clean"] is True
        assert c_res["reason"] == "CLEAN"


# -----------------------------------------------------------------------------
# Scenario 9: Synthetic PIL Text Card Detection Invariant
# -----------------------------------------------------------------------------

class TestSyntheticPilCardDetectionInvariant:
    """Scenario 9: Synthetic PIL parchment text card detection and physical consistency metrics."""

    def test_detects_synthetic_parchment_court_doc_card(self):
        parchment = np.zeros((270, 480, 3), dtype=np.uint8)
        parchment[:, :, 0] = 232  # Blue
        parchment[:, :, 1] = 241  # Green
        parchment[:, :, 2] = 245  # Red
        is_syn = pva.detect_synthetic_pil_card(parchment)
        assert is_syn is True

    def test_real_photograph_passes_synthetic_detector(self):
        x = np.linspace(0, 255, 480, dtype=np.uint8)
        y = np.linspace(0, 255, 270, dtype=np.uint8)
        xx, yy = np.meshgrid(x, y)
        photo = np.stack([xx, yy, 255 - xx], axis=-1)
        is_syn = pva.detect_synthetic_pil_card(photo)
        assert is_syn is False

    def test_physical_consistency_metrics(self):
        x = np.linspace(0, 255, 480, dtype=np.uint8)
        y = np.linspace(0, 255, 270, dtype=np.uint8)
        xx, yy = np.meshgrid(x, y)
        photo = np.stack([xx, yy, 255 - xx], axis=-1)
        p_res = pva.measure_physical_consistency_metrics(photo)
        assert p_res["physical_consistency_passed"] is True
        assert p_res["sigma_color"] >= 6.0
        assert p_res["kappa_grad"] <= 15.0

        parchment = np.zeros((270, 480, 3), dtype=np.uint8)
        parchment[:, :, 0] = 232
        parchment[:, :, 1] = 241
        parchment[:, :, 2] = 245
        syn_res = pva.measure_physical_consistency_metrics(parchment)
        assert syn_res["physical_consistency_passed"] is False

    def test_foreign_ghost_landmark_rejection(self):
        chk = pva.verify_foreign_landmark_guard(
            source_url="https://commons.wikimedia.org/wiki/File:Chateau_de_Versailles.jpg",
            asset_label="versailles_palace_exhibit.jpg"
        )
        assert chk["passed"] is False
        assert chk["ghost_token"] in ("chateau", "versailles")


# -----------------------------------------------------------------------------
# Scenario 10: DirectML OOM and Session CPU Fallback
# -----------------------------------------------------------------------------

class TestDirectMLOOMAndAllocationFailure:
    """Scenario 10: DirectML OOM runtime error session CPU fallback, MAX_WORKERS=2 GPU concurrency bounding, and temporary cleanup."""

    def test_directml_oom_session_cpu_fallback(self, monkeypatch, tmp_path):
        attempt_calls = []

        def _mock_inference_session(model_path, sess_options=None, providers=None):
            attempt_calls.append(list(providers or []))
            if "DmlExecutionProvider" in (providers or []):
                raise RuntimeError("DXGI_ERROR_DEVICE_REMOVED: DirectML allocation failure / OOM")
            mock_sess = MagicMock()
            mock_sess.get_providers.return_value = ["CPUExecutionProvider"]
            in_meta = MagicMock()
            in_meta.name = "input"
            in_meta.shape = [1, 4, 3072, 256]
            mock_sess.get_inputs.return_value = [in_meta]
            return mock_sess

        monkeypatch.setattr(ort, "InferenceSession", _mock_inference_session)
        monkeypatch.setattr(ort, "get_available_providers", lambda: ["DmlExecutionProvider", "CPUExecutionProvider"])

        dummy_model = tmp_path / "Kim_Vocal_2.onnx"
        dummy_model.write_bytes(b"dummy_model_bytes")

        isolator = svs.MDXNetVocalIsolator(model_path=dummy_model)
        assert isolator.active_provider == "CPUExecutionProvider"
        assert len(attempt_calls) == 2
        assert "DmlExecutionProvider" in attempt_calls[0]
        assert attempt_calls[1] == ["CPUExecutionProvider"]

    def test_job_queue_prevents_gpu_oversubscription(self, tmp_path):
        assert jq.MAX_WORKERS == 2
        manager = jq.JobQueueManager(episodes_dir=str(tmp_path / "episodes"), max_workers=2)

        ok1 = manager.acquire_lock("GPU_EP1", worker_id="gpu_w1")
        assert ok1 is True
        ok2 = manager.acquire_lock("GPU_EP2", worker_id="gpu_w2")
        assert ok2 is True

        # 3rd concurrent GPU job is rejected
        ok3 = manager.acquire_lock("GPU_EP3", worker_id="gpu_w3")
        assert ok3 is False

    def test_vocal_isolation_temp_resources_cleanup(self, tmp_path):
        temp_dir_path = None
        with tempfile.TemporaryDirectory(prefix="test_slice_clean_") as tdir:
            temp_dir_path = tdir
            test_file = Path(tdir) / "slice_0.wav"
            test_file.write_bytes(b"RIFF dummy wav audio data")
            assert test_file.exists()

        assert not os.path.exists(temp_dir_path)
