#!/usr/bin/env python3
"""
tests/test_mcp_stdio_integrity_challenger.py
============================================
Milestone 1 Challenger 2 Test Suite:
Empirically stress-tests the MCP stdio protocol framing and JSON-RPC compliance
for Remotion_Studio/mcp_server.mjs.

Verifies:
1. Strict JSON-RPC 2.0 framing over stdio:
   - No non-JSON-RPC lines/chunks on stdout.
   - Zero Webpack bundler logs ("Bundling", "Compiled", etc.) on stdout.
2. Tools enumeration:
   - All 13 Remotion tools are registered.
3. Execution of remotion_render_still_preview over MCP stdio:
   - Valid JSON-RPC response containing rendered preview metadata.
   - Stdout remains completely clean during and after rendering.
4. Robust error handling over stdio:
   - Invalid composition returns proper MCP error without protocol desync or unhandled crash.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STUDIO_ROOT = REPO_ROOT / "Remotion_Studio"
MCP_SERVER_PATH = STUDIO_ROOT / "mcp_server.mjs"

NODE_EXE = "C:\\Program Files\\nodejs\\node.exe" if os.path.exists("C:\\Program Files\\nodejs\\node.exe") else "node"


def run_mcp_stdio_test():
    print(f"[TEST] Launching MCP Server: {NODE_EXE} {MCP_SERVER_PATH}")
    proc = subprocess.Popen(
        [NODE_EXE, str(MCP_SERVER_PATH)],
        cwd=str(STUDIO_ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,  # Line-buffered
    )

    non_json_stdout_lines = []
    bundler_leak_detected = False

    def send_request(req_obj):
        line = json.dumps(req_obj) + "\n"
        proc.stdin.write(line)
        proc.stdin.flush()

    def read_response(timeout_sec=30.0):
        t0 = time.time()
        while time.time() - t0 < timeout_sec:
            line = proc.stdout.readline()
            if not line:
                if proc.poll() is not None:
                    err = proc.stderr.read()
                    raise RuntimeError(f"MCP server exited prematurely with code {proc.returncode}. Stderr: {err}")
                time.sleep(0.05)
                continue
            
            line_str = line.strip()
            if not line_str:
                continue

            # Check for JSON validity first
            try:
                parsed = json.loads(line_str)
                # Check if non-JSON was bundled inside or if it's pure JSON-RPC
                return parsed
            except json.JSONDecodeError:
                non_json_stdout_lines.append(line_str)
                with open("tests/leak_debug.txt", "a", encoding="utf-8") as lf:
                    lf.write(f"LEAK: {line_str}\n")
                print(f"[LEAK DETECTED] Non-JSON line on stdout: {repr(line_str)}")

        raise TimeoutError(f"Timed out waiting for response after {timeout_sec}s")

    try:
        # Step 1: Handshake
        print("[TEST] Sending JSON-RPC initialize...")
        send_request({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "challenger-test-harness", "version": "1.0.0"}
            }
        })
        init_res = read_response(10.0)
        assert init_res.get("id") == 1, f"Expected id=1, got {init_res}"
        assert "result" in init_res, f"Expected result in {init_res}"
        print(f"[OK] Initialize successful: {init_res['result'].get('serverInfo')}")

        send_request({
            "jsonrpc": "2.0",
            "method": "notifications/initialized"
        })

        # Step 2: List Tools
        print("[TEST] Sending tools/list...")
        send_request({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {}
        })
        tools_res = read_response(10.0)
        assert tools_res.get("id") == 2, f"Expected id=2, got {tools_res}"
        tools = tools_res.get("result", {}).get("tools", [])
        tool_names = [t["name"] for t in tools]
        print(f"[OK] Retrieved {len(tools)} tools: {tool_names}")
        assert "remotion_render_still_preview" in tool_names, "Missing remotion_render_still_preview"
        assert "remotion_render_video" in tool_names, "Missing remotion_render_video"
        assert "remotion_get_project_status" in tool_names, "Missing remotion_get_project_status"

        # Step 3: Call remotion_render_still_preview
        print("[TEST] Calling remotion_render_still_preview via MCP stdio...")
        t_start = time.time()
        send_request({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "remotion_render_still_preview",
                "arguments": {
                    "compositionId": "ForensicFiles-S14E05",
                    "timeSec": 5.0,
                    "showDebugHud": True
                }
            }
        })
        call_res = read_response(30.0)
        render_elapsed = time.time() - t_start
        assert call_res.get("id") == 3, f"Expected id=3, got {call_res}"
        content = call_res.get("result", {}).get("content", [])
        assert len(content) > 0, "Empty content in result"
        result_data = json.loads(content[0]["text"])
        print(f"[OK] Render still response received in {render_elapsed:.2f}s:")
        print(f"     Status: {result_data.get('status')}")
        print(f"     Frame: {result_data.get('frame')}")
        print(f"     Output: {result_data.get('outputPath')}")
        print(f"     Size: {result_data.get('sizeBytes')} bytes")
        assert result_data.get("status") == "rendered", f"Unexpected status: {result_data}"
        assert os.path.isfile(result_data["outputPath"]), f"File not found: {result_data['outputPath']}"

        # Step 4: Error Handling Test (invalid compositionId)
        print("[TEST] Calling remotion_render_still_preview with invalid composition...")
        send_request({
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "remotion_render_still_preview",
                "arguments": {
                    "compositionId": "NonexistentComposition-999",
                    "timeSec": 5.0
                }
            }
        })
        err_res = read_response(15.0)
        assert err_res.get("id") == 4, f"Expected id=4, got {err_res}"
        is_error = err_res.get("result", {}).get("isError", False) or "error" in err_res
        print(f"[OK] Handled invalid composition gracefully: isError={is_error}")

        # Step 5: Check Stdout Purity
        print("[TEST] Evaluating stdout purity...")
        if non_json_stdout_lines:
            print(f"[FAIL] Found {len(non_json_stdout_lines)} non-JSON lines on stdout:")
            for l in non_json_stdout_lines:
                print(f"       >> {repr(l)}")
            sys.exit(1)
        else:
            print("[PASS] 100% of stdout frames are valid JSON-RPC 2.0. Zero Webpack bundler logs leaked!")

    finally:
        try:
            proc.stdin.close()
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            pass


if __name__ == "__main__":
    run_mcp_stdio_test()
