#!/usr/bin/env python3
"""
Adversarial Fuzzer & Stress Test Suite for Antigravity 2.0 Lifecycle Hooks
Target Scripts:
  - scripts/hooks/stop_batch_guard.py
  - scripts/hooks/pre_tool_guard.py --target file_write
  - scripts/hooks/pre_tool_guard.py --target command_exec
  - scripts/hooks/post_invocation_audit.py

Tests:
  1. Malformed JSON payloads (empty string, {, null, random binary noise, invalid utf-8)
  2. Non-dict payloads (null, list, number, boolean, string)
  3. Missing fields, unexpected types (None, int, dict, list instead of expected str/dict)
  4. Deeply nested objects (100 levels)
  5. Extremely large inputs (> 1 MB, 2 MB, 5 MB)
  6. Unicode, control characters, Windows backslashes, mixed slashes
  7. Corrupted state files on disk (0 bytes, invalid JSON, wrong schema)
  8. Rapid sequential and concurrent invocations (file I/O race conditions)

Requirement:
  Every invocation MUST return exit code 0 and valid JSON on stdout.
"""

import concurrent.futures
import json
import os
import random
import string
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")


WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PYTHON_EXE = sys.executable

TARGETS = [
    ("stop_batch_guard", [os.path.join(WORKSPACE_ROOT, "scripts", "hooks", "stop_batch_guard.py")]),
    ("pre_tool_guard_file_write", [os.path.join(WORKSPACE_ROOT, "scripts", "hooks", "pre_tool_guard.py"), "--target", "file_write"]),
    ("pre_tool_guard_command_exec", [os.path.join(WORKSPACE_ROOT, "scripts", "hooks", "pre_tool_guard.py"), "--target", "command_exec"]),
    ("post_invocation_audit", [os.path.join(WORKSPACE_ROOT, "scripts", "hooks", "post_invocation_audit.py")]),
]


def run_hook(cmd: List[str], input_bytes: bytes, timeout: float = 15.0) -> Tuple[int, str, str, bool, Any]:
    """Runs a hook script and checks return code and stdout JSON validity."""
    try:
        proc = subprocess.run(
            [PYTHON_EXE] + cmd,
            input=input_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=WORKSPACE_ROOT,
            timeout=timeout,
        )
        stdout_str = proc.stdout.decode("utf-8", errors="replace")
        stderr_str = proc.stderr.decode("utf-8", errors="replace")
        is_valid_json = False
        parsed_json = None
        if stdout_str.strip():
            try:
                parsed_json = json.loads(stdout_str.strip())
                is_valid_json = True
            except Exception:
                is_valid_json = False
        return proc.returncode, stdout_str, stderr_str, is_valid_json, parsed_json
    except subprocess.TimeoutExpired:
        return -999, "", "TimeoutExpired", False, None
    except Exception as e:
        return -998, "", str(e), False, None


def run_fuzz_suite():
    print("=" * 80)
    print("ANTIGRAVITY 2.0 HOOKS EMPIRICAL ADVERSARIAL FUZZER & STRESS SUITE")
    print(f"Workspace Root: {WORKSPACE_ROOT}")
    print(f"Python: {PYTHON_EXE}")
    print("=" * 80)

    results: Dict[str, List[Dict[str, Any]]] = {}
    total_tests = 0
    total_failures = 0

    # -------------------------------------------------------------
    # Category 1: Malformed JSON and Raw Bytes
    # -------------------------------------------------------------
    malformed_payloads: List[Tuple[str, bytes]] = [
        ("Empty string", b""),
        ("Whitespace only", b"   \r\n\t  "),
        ("Unclosed brace {", b"{"),
        ("Unclosed bracket [", b"["),
        ("Truncated JSON key", b'{"key": '),
        ("Broken quotes", b'{"toolCall": "unclosed}'),
        ("Single quote JSON", b"{'toolCall': 'foo'}"),
        ("JSON null literal", b"null"),
        ("Random binary noise (128 bytes)", bytes([random.randint(0, 255) for _ in range(128)])),
        ("Invalid UTF-8 sequence", b"\xff\xfe\xfd\x80\x81\x82"),
        ("Null bytes embedded", b'{"toolCall": "\x00\x00\x00"}'),
    ]

    # -------------------------------------------------------------
    # Category 2: Non-Dictionary Top-Level JSON types
    # -------------------------------------------------------------
    non_dict_payloads: List[Tuple[str, bytes]] = [
        ("Empty array []", b"[]"),
        ("Array of integers [1, 2, 3]", b"[1, 2, 3]"),
        ("Array of objects [{}]", b"[{}]"),
        ("Top-level string \"hello world\"", b'"hello world"'),
        ("Top-level number 123456", b"123456"),
        ("Top-level negative float -3.14159", b"-3.14159"),
        ("Top-level boolean true", b"true"),
        ("Top-level boolean false", b"false"),
    ]

    # -------------------------------------------------------------
    # Category 3: Unexpected / Corrupted Field Types
    # -------------------------------------------------------------
    corrupted_field_payloads: List[Tuple[str, bytes]] = [
        ("toolCall is null", b'{"toolCall": null}'),
        ("toolCall is int", b'{"toolCall": 12345}'),
        ("toolCall is list", b'{"toolCall": ["run_command", "ls"]}'),
        ("toolCall is string", b'{"toolCall": "write_to_file"}'),
        ("args is null", b'{"toolCall": {"name": "write_to_file", "args": null}}'),
        ("args is string", b'{"toolCall": {"name": "write_to_file", "args": "path/to/file"}}'),
        ("args is list", b'{"toolCall": {"name": "run_command", "args": ["cmd"]}}'),
        ("TargetFile is null", b'{"toolCall": {"name": "write_to_file", "args": {"TargetFile": null, "CodeContent": null}}}'),
        ("TargetFile is int", b'{"toolCall": {"name": "write_to_file", "args": {"TargetFile": 99999, "CodeContent": "abc"}}}'),
        ("TargetFile is list", b'{"toolCall": {"name": "write_to_file", "args": {"TargetFile": ["Timelines", "project.json"], "CodeContent": "{}"}}}'),
        ("TargetFile is dict", b'{"toolCall": {"name": "write_to_file", "args": {"TargetFile": {"path": "Timelines/project.json"}, "CodeContent": "{}"}}}'),
        ("CodeContent is int targeting Timelines", b'{"toolCall": {"name": "write_to_file", "args": {"TargetFile": "Timelines/project.json", "CodeContent": 12345}}}'),
        ("CodeContent is dict targeting Timelines", b'{"toolCall": {"name": "write_to_file", "args": {"TargetFile": "Timelines/project.json", "CodeContent": {"tracks": []}}}}'),
        ("CodeContent is list targeting Timelines", b'{"toolCall": {"name": "write_to_file", "args": {"TargetFile": "Timelines/project.json", "CodeContent": ["tracks"]}}}'),
        ("CommandLine is null", b'{"toolCall": {"name": "run_command", "args": {"CommandLine": null}}}'),
        ("CommandLine is int", b'{"toolCall": {"name": "run_command", "args": {"CommandLine": 12345}}}'),
        ("CommandLine is list", b'{"toolCall": {"name": "run_command", "args": {"CommandLine": ["yt-dlp", "paula_zahn"]}}}'),
        ("CommandLine is dict", b'{"toolCall": {"name": "run_command", "args": {"CommandLine": {"cmd": "download"}}}}'),
        ("terminationReason is null", b'{"terminationReason": null}'),
        ("terminationReason is int", b'{"terminationReason": 404}'),
        ("terminationReason is list", b'{"terminationReason": ["USER_CANCELED"]}'),
        ("terminationReason is dict", b'{"terminationReason": {"reason": "USER_CANCELED"}}'),
        ("invocationNum is string", b'{"invocationNum": "not_an_int", "conversationId": null}'),
    ]

    # -------------------------------------------------------------
    # Category 4: Deeply Nested and Highly Branching JSON
    # -------------------------------------------------------------
    deep_nest = {}
    cur = deep_nest
    for _ in range(120):
        cur["nested"] = {}
        cur = cur["nested"]
    cur["leaf"] = "deep_value"
    nested_payload = json.dumps(deep_nest).encode("utf-8")

    wide_dict = {f"key_{i}": f"val_{i}" for i in range(5000)}
    wide_payload = json.dumps(wide_dict).encode("utf-8")

    structural_payloads: List[Tuple[str, bytes]] = [
        ("120-level nested JSON object", nested_payload),
        ("5000-key wide dictionary", wide_payload),
    ]

    # -------------------------------------------------------------
    # Category 5: Extremely Large Payloads (> 1 MB)
    # -------------------------------------------------------------
    large_str_1mb = json.dumps({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "test.txt", "CodeContent": "X" * 1_200_000}}}).encode("utf-8")
    large_str_3mb = json.dumps({"CommandLine": "echo " + ("A" * 3_500_000)}).encode("utf-8")
    large_array_2mb = json.dumps([{"step": i, "data": "payload" * 50} for i in range(15_000)]).encode("utf-8")
    large_dict_2mb = json.dumps({"huge_field": "Y" * 2_000_000, "toolCall": {"name": "write_to_file", "args": {"TargetFile": "safe.txt", "CodeContent": "OK"}}}).encode("utf-8")

    large_payloads: List[Tuple[str, bytes]] = [
        ("1.2 MB JSON with large CodeContent", large_str_1mb),
        ("3.5 MB JSON with large CommandLine", large_str_3mb),
        ("2.0 MB JSON array of 15000 objects", large_array_2mb),
        ("2.0 MB JSON dict with 2MB string field", large_dict_2mb),
    ]

    # -------------------------------------------------------------
    # Category 6: Path separator fuzzing, Unicode, Control chars
    # -------------------------------------------------------------
    path_fuzzing_payloads: List[Tuple[str, bytes]] = [
        ("Windows backslashes TargetFile", json.dumps({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "D:\\Projects\\True_Crime\\Timelines\\project.json", "CodeContent": '{"tracks": []}'}}}).encode("utf-8")),
        ("Mixed slashes TargetFile", json.dumps({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "D:/Projects\\True_Crime/Timelines\\project.json", "CodeContent": '{"tracks": []}'}}}).encode("utf-8")),
        ("Relative path with leading dot", json.dumps({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "./Timelines/project.json", "CodeContent": '{"tracks": []}'}}}).encode("utf-8")),
        ("Case variation TiMeLiNeS/PrOjEcT.jSoN", json.dumps({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "TiMeLiNeS/PrOjEcT.jSoN", "CodeContent": '{"tracks": []}'}}}).encode("utf-8")),
        ("Unicode Vietnamese & Emojis", json.dumps({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "vụ_án_kỳ_lạ/tập_1_☠️.json", "CodeContent": "Nội dung vụ án có dấu tiếng Việt: 100% bản quyền và chứng cứ pháp y"}}}).encode("utf-8")),
        ("ANSI Escape sequences & control codes", json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "python\x1b[31m download_paula_zahn_sources.py\x00 --mode\r\n rss"}}}).encode("utf-8")),
        ("Null byte in path", json.dumps({"toolCall": {"name": "write_to_file", "args": {"TargetFile": "Timelines\x00/project.json", "CodeContent": "{}"}}}).encode("utf-8")),
    ]

    all_payload_groups = [
        ("Category 1: Malformed & Binary Noise", malformed_payloads),
        ("Category 2: Non-Dictionary Top-Level Types", non_dict_payloads),
        ("Category 3: Corrupted & Unexpected Field Types", corrupted_field_payloads),
        ("Category 4: Structural Stress (Deep & Wide)", structural_payloads),
        ("Category 5: Extreme Payloads (> 1 MB)", large_payloads),
        ("Category 6: Path Separators, Unicode & Control Chars", path_fuzzing_payloads),
    ]

    # Execute all tests across all targets
    for target_name, cmd in TARGETS:
        print(f"\n---> FUZZING TARGET: {target_name} ({' '.join(cmd)})")
        results[target_name] = []

        for group_name, group_payloads in all_payload_groups:
            print(f"  [Group] {group_name}")
            for desc, payload in group_payloads:
                total_tests += 1
                retcode, stdout, stderr, is_json, parsed = run_hook(cmd, payload)
                passed = (retcode == 0) and is_json

                test_record = {
                    "group": group_name,
                    "description": desc,
                    "payload_len": len(payload),
                    "returncode": retcode,
                    "stdout_preview": stdout[:150].replace("\n", " "),
                    "stderr_preview": stderr[:150].replace("\n", " "),
                    "is_valid_json": is_json,
                    "passed": passed,
                }
                results[target_name].append(test_record)

                if not passed:
                    total_failures += 1
                    status_str = f"FAILED (retcode={retcode}, json={is_json})"
                    print(f"    [FAIL] {desc} -> {status_str}")
                    if stderr.strip():
                        print(f"           stderr: {stderr.strip().splitlines()[-1]}")
                else:
                    print(f"    [PASS] {desc} -> OK ({retcode}, valid JSON)")

    # -------------------------------------------------------------
    # Category 7: Disk State Corruption Tests
    # -------------------------------------------------------------
    print("\n---> CATEGORY 7: STATE FILE CORRUPTION ON DISK")
    state_dir = os.path.join(WORKSPACE_ROOT, ".agents", ".hook_state")
    os.makedirs(state_dir, exist_ok=True)
    stop_state_file = os.path.join(state_dir, "stop_guard_state.json")
    audit_state_file = os.path.join(state_dir, "audit_hook_state.json")

    # Backup existing state files if present
    stop_backup = None
    audit_backup = None
    if os.path.isfile(stop_state_file):
        with open(stop_state_file, "rb") as f:
            stop_backup = f.read()
    if os.path.isfile(audit_state_file):
        with open(audit_state_file, "rb") as f:
            audit_backup = f.read()

    corruptions = [
        ("0-byte empty state file", b""),
        ("Garbage text state file", b"NOT_JSON_AT_ALL"),
        ("State file containing null", b"null"),
        ("State file containing array", b"[]"),
        ("State file with unexpected schema", b'{"continuation_count": "string_not_int", "last_unresolved_hash": 12345}'),
    ]

    try:
        for c_desc, c_data in corruptions:
            for s_file, s_name in [(stop_state_file, "stop_guard_state"), (audit_state_file, "audit_hook_state")]:
                with open(s_file, "wb") as f:
                    f.write(c_data)

                # Test stop_batch_guard
                total_tests += 1
                retcode, stdout, stderr, is_json, _ = run_hook(
                    [os.path.join(WORKSPACE_ROOT, "scripts", "hooks", "stop_batch_guard.py")],
                    b'{"terminationReason": "NO_TOOL_CALL"}'
                )
                passed = (retcode == 0) and is_json
                if not passed:
                    total_failures += 1
                    print(f"    [FAIL] State corruption ({c_desc} in {s_name}) -> FAILED ({retcode}, json={is_json})")
                    if stderr:
                        print(f"           stderr: {stderr.strip().splitlines()[-1]}")
                else:
                    print(f"    [PASS] State corruption ({c_desc} in {s_name}) -> OK (retcode=0, valid JSON)")

                # Test post_invocation_audit
                total_tests += 1
                retcode, stdout, stderr, is_json, _ = run_hook(
                    [os.path.join(WORKSPACE_ROOT, "scripts", "hooks", "post_invocation_audit.py")],
                    b'{"invocationNum": 1}'
                )
                passed = (retcode == 0) and is_json
                if not passed:
                    total_failures += 1
                    print(f"    [FAIL] State corruption ({c_desc} in {s_name}) for audit -> FAILED ({retcode}, json={is_json})")
                    if stderr:
                        print(f"           stderr: {stderr.strip().splitlines()[-1]}")
                else:
                    print(f"    [PASS] State corruption ({c_desc} in {s_name}) for audit -> OK (retcode=0, valid JSON)")
    finally:
        # Restore backups
        if stop_backup is not None:
            with open(stop_state_file, "wb") as f:
                f.write(stop_backup)
        if audit_backup is not None:
            with open(audit_state_file, "wb") as f:
                f.write(audit_backup)

    # -------------------------------------------------------------
    # Category 8: Rapid Sequential & Concurrent Stress
    # -------------------------------------------------------------
    print("\n---> CATEGORY 8: RAPID SEQUENTIAL & CONCURRENT INVOCATIONS")
    concurrency_failures = 0
    num_concurrent_calls = 30

    def invoke_worker(idx: int):
        cmd = [os.path.join(WORKSPACE_ROOT, "scripts", "hooks", "stop_batch_guard.py")]
        payload = json.dumps({"executionNum": idx, "terminationReason": "NO_TOOL_CALL"}).encode("utf-8")
        ret, stdout, stderr, is_j, _ = run_hook(cmd, payload, timeout=10.0)
        return ret, is_j, stderr

    print(f"  Executing {num_concurrent_calls} concurrent calls to stop_batch_guard.py...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(invoke_worker, i) for i in range(num_concurrent_calls)]
        for f in concurrent.futures.as_completed(futures):
            total_tests += 1
            ret, is_j, stderr = f.result()
            if ret != 0 or not is_j:
                concurrency_failures += 1
                total_failures += 1

    if concurrency_failures == 0:
        print(f"    [PASS] All {num_concurrent_calls} concurrent invocations passed with exit code 0 and valid JSON!")
    else:
        print(f"    [FAIL] {concurrency_failures}/{num_concurrent_calls} concurrent invocations failed!")


    # Summary
    print("\n" + "=" * 80)
    print(f"FUZZING SUITE EXECUTION SUMMARY:")
    print(f"  Total Empirical Tests Executed: {total_tests}")
    print(f"  Total Tests Passed:             {total_tests - total_failures}")
    print(f"  Total Tests Failed:             {total_failures}")
    print("=" * 80)

    # Dump detailed JSON results to tests/fuzzer_hooks_empirical_results.json
    out_json = os.path.join(WORKSPACE_ROOT, "tests", "fuzzer_hooks_empirical_results.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({
            "total_tests": total_tests,
            "total_failures": total_failures,
            "verdict": "APPROVE" if total_failures == 0 else "REQUEST_CHANGES",
            "results": results
        }, f, indent=2)
    print(f"Detailed empirical records saved to: {out_json}")

    return total_failures


if __name__ == "__main__":
    failures = run_fuzz_suite()
    sys.exit(1 if failures > 0 else 0)
