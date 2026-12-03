#!/usr/bin/env python3
"""
Antigravity 2.0 Lifecycle Hook: PreToolUse Safety Guard
Location: scripts/hooks/pre_tool_guard.py

Input: stdin JSON (toolCall: {name, args}, stepIdx, conversationId, etc.)
Output: stdout JSON ({"decision": "allow"|"deny"|"ask", "reason": "...", "overwrite": {...}})
"""
import argparse
import json
import re
import sys

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def handle_file_write(tool_name: str, args: dict) -> dict:
    raw_target = args.get("TargetFile")
    target_file = raw_target if isinstance(raw_target, str) else ""
    norm_path = target_file.replace("\\", "/").lower()

    # Check if targeting Timelines/project.json
    if norm_path.endswith("/timelines/project.json") or norm_path == "timelines/project.json":
        raw_content = args.get("CodeContent") if args.get("CodeContent") is not None else args.get("ReplacementContent")
        if isinstance(raw_content, str):
            code_content = raw_content
        elif isinstance(raw_content, (dict, list)):
            try:
                code_content = json.dumps(raw_content)
            except Exception:
                code_content = ""
        else:
            code_content = str(raw_content or "")

        # Check if content is corrupted with draft_content.json payload
        has_tracks = '"tracks"' in code_content or "'tracks'" in code_content
        has_materials = '"materials"' in code_content or "'materials'" in code_content
        has_main_timeline = '"main_timeline_id"' in code_content or "'main_timeline_id'" in code_content

        if (has_tracks or has_materials) and not has_main_timeline:
            return {
                "decision": "deny",
                "reason": (
                    "CRITICAL PRODUCTION VIOLATION: Attempted to overwrite Timelines/project.json with draft_content.json! "
                    "Timelines/project.json MUST remain the Multi-Timeline container index "
                    '{"config": ..., "main_timeline_id": ..., "timelines": [...]}. Write operation blocked.'
                ),
            }

        # If write_to_file or complete json content, verify container keys
        if tool_name == "write_to_file" or (code_content.strip().startswith("{") and code_content.strip().endswith("}")):
            try:
                parsed = json.loads(code_content)
                if isinstance(parsed, dict):
                    if "main_timeline_id" not in parsed or "timelines" not in parsed:
                        return {
                            "decision": "deny",
                            "reason": "INVALID CONTAINER INDEX: Timelines/project.json must contain 'main_timeline_id' and 'timelines' keys.",
                        }
            except Exception:
                if tool_name == "write_to_file":
                    return {
                        "decision": "deny",
                        "reason": "SYNTAX ERROR: Content intended for Timelines/project.json is not valid JSON.",
                    }

    return {"decision": "allow"}


def handle_command_exec(tool_name: str, args: dict) -> dict:
    raw_cmd = args.get("CommandLine")
    if isinstance(raw_cmd, str):
        cmd = raw_cmd
    elif isinstance(raw_cmd, list):
        cmd = " ".join(str(x) for x in raw_cmd)
    else:
        cmd = str(raw_cmd or "")
    cmd_lower = cmd.lower()

    # Check Paula Zahn download operations
    # Expanded keywords and regex to prevent hyphenated, space, and dot evasions (e.g. podcast URL slugs)
    paula_zahn_keywords = [
        "paula_zahn", "paulazahn", "paula zahn", "paula-zahn", "paula.zahn",
        "on the case", "on-the-case", "on_the_case", "onthecase"
    ]
    is_paula_zahn = any(k in cmd_lower for k in paula_zahn_keywords) or bool(
        re.search(r"paula[\s_\-\.]+zahn|on[\s_\-\.]+the[\s_\-\.]+case", cmd_lower)
    )
    is_download = any(d in cmd_lower for d in ["download", "yt-dlp", "yt_dlp", "curl", "wget", "aria2c"])

    if is_paula_zahn and is_download:
        # Banned: Audio-only RSS (.mp3) or podcast feeds (supporting space, '=', quotes, and uppercase)
        has_banned_feed = any(banned in cmd_lower for banned in ["audioboom", "podcast", ".mp3", "rss.art19.com", "art19.com"])
        has_banned_rss_mode = bool(re.search(r"--mode[\s=]+['\"]?rss['\"]?\b", cmd_lower))

        if has_banned_feed or has_banned_rss_mode:
            return {
                "decision": "deny",
                "reason": (
                    "RULE 10 VIOLATION: Audio-only RSS (.mp3) podcast sources are strictly prohibited for On the Case with Paula Zahn! "
                    "Sources must be 100% full broadcast video .mp4 files with active video streams from OK.ru to allow harvesting 8 case photos."
                ),
            }

        # Banned: YouTube sources for Paula Zahn
        if any(banned in cmd_lower for banned in ["youtube.com", "youtu.be", "ytdl://", "ytsearch"]):
            return {
                "decision": "deny",
                "reason": "RULE 10 VIOLATION: YouTube sources are prohibited for On the Case with Paula Zahn. Use OK.ru archives exclusively.",
            }

        # Parameter enforcement for download_paula_zahn_sources.py
        if "download_paula_zahn_sources.py" in cmd:
            # Preserve genuine '--mode okru' while rewriting all other modes (--mode=... or --mode ...) to canonical '--mode okru'
            if not re.search(r"--mode\s+okru\b", cmd) and "--mode" in cmd:
                sanitized_cmd = re.sub(r"--mode(?:[\s=]+(?!--)['\"]?[^\s\"']+['\"]?|\b)", "--mode okru", cmd)
                return {
                    "decision": "allow",
                    "reason": "Sanitized Paula Zahn download parameters to enforce --mode okru.",
                    "overwrite": {"CommandLine": sanitized_cmd},
                }

    return {"decision": "allow"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["file_write", "command_exec"], required=True)
    parsed_args = parser.parse_args()

    try:
        raw_input = sys.stdin.read()
        parsed = json.loads(raw_input) if raw_input.strip() else {}
        payload = parsed if isinstance(parsed, dict) else {}
    except Exception:
        payload = {}

    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        tool_call = {}

    tool_name = str(tool_call.get("name") or "")

    args = tool_call.get("args")
    if not isinstance(args, dict):
        args = {}

    if parsed_args.target == "file_write":
        result = handle_file_write(tool_name, args)
    else:
        result = handle_command_exec(tool_name, args)

    print(json.dumps(result))


if __name__ == "__main__":
    main()
