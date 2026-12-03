#!/usr/bin/env python3
"""
scripts/storyblocks_cli_helper.py
=================================
Direct Storyblocks MCP Client (with Mcp-Method + Mcp-Name headers) for searching
and downloading 100% No-Actor / Cinematic B-Roll into Video_Vu_An.
"""

import argparse
import importlib.util
import json
import os
import sys
import urllib.request
from pathlib import Path

BRIDGE_PATH = Path(r"C:\Users\hanh\.gemini\config\storyblocks_mcp_bridge.py")


def _load_bridge():
    spec = importlib.util.spec_from_file_location("storyblocks_mcp_bridge", BRIDGE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class StoryblocksDirectClient:
    def __init__(self):
        self.bridge = _load_bridge()
        self.token = self.bridge.get_valid_access_token(allow_interactive=False)
        self.session_id = None
        self._init_session()

    def _post(self, payload: dict) -> dict | None:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": self.bridge.USER_AGENT,
        }
        if payload.get("method"):
            headers["Mcp-Method"] = str(payload["method"])
        params = payload.get("params")
        if isinstance(params, dict) and params.get("name"):
            headers["Mcp-Name"] = str(params["name"])
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        raw = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.bridge.MCP_ENDPOINT, data=raw, headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
            if sid:
                self.session_id = sid
            if resp.status == 202 or "id" not in payload:
                return None
            body = resp.read().decode("utf-8", errors="replace")
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/event-stream" in ctype:
                for line in body.splitlines():
                    if line.startswith("data:"):
                        txt = line[5:].strip()
                        if txt:
                            return json.loads(txt)
            return json.loads(body.strip())

    def _init_session(self):
        self._post(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "true-crime-broll-harvester", "version": "1.0.0"},
                },
            }
        )
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call_tool(self, tool_name: str, arguments: dict) -> dict:
        res = self._post(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            }
        )
        return res


def main():
    parser = argparse.ArgumentParser(description="Storyblocks B-Roll CLI Helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    s_search = sub.add_parser("search")
    s_search.add_argument("--keywords", required=True)
    s_search.add_argument("--required", required=False, default="")
    s_search.add_argument("--limit", type=int, default=10)
    s_search.add_argument("--no-people", action="store_true", default=False)

    s_dl = sub.add_parser("download")
    s_dl.add_argument("--id", type=int, required=True)
    s_dl.add_argument("--out", required=True)

    args = parser.parse_args()
    client = StoryblocksDirectClient()

    if args.cmd == "search":
        q = {
            "keywords": args.keywords,
            "results_per_page": args.limit,
        }
        if args.required:
            q["required_keywords"] = args.required
        res = client.call_tool("search_videos", q)
        sc = res.get("result", {}).get("structuredContent", {})
        print(f"Total matches: {sc.get('total_results', 0)}")
        for item in sc.get("results", []):
            print(f"  ID={item.get('id')} | {item.get('title')} | dur={item.get('duration')}s | preview={item.get('preview_urls', {}).get('mp4_preview_url', '')}")
    elif args.cmd == "download":
        res = client.call_tool(
            "get_download_url", {"contentClass": "videos", "stockItemId": args.id}
        )
        content_list = res.get("result", {}).get("content", [])
        text_payload = content_list[0].get("text", "{}") if content_list else "{}"
        parsed = json.loads(text_payload)
        # Find MP4 HD or 1080p URL
        dl_url = None
        if isinstance(parsed, dict):
            formats = parsed.get("HDMP4") or parsed.get("MP4") or parsed.get("urls") or parsed
            if isinstance(formats, str) and formats.startswith("http"):
                dl_url = formats
            elif isinstance(formats, dict):
                for k in ["1080p", "720p", "HDMP4", "MP4", "url"]:
                    if k in formats and isinstance(formats[k], str) and formats[k].startswith("http"):
                        dl_url = formats[k]
                        break
                if not dl_url:
                    for v in formats.values():
                        if isinstance(v, str) and v.startswith("http"):
                            dl_url = v
                            break
                        elif isinstance(v, dict):
                            for vv in v.values():
                                if isinstance(vv, str) and vv.startswith("http"):
                                    dl_url = vv
                                    break
        if not dl_url:
            print("Raw download response:", json.dumps(parsed, indent=2))
            sys.exit(1)
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(dl_url, headers={"User-Agent": client.bridge.USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as resp, open(out_path, "wb") as f:
            f.write(resp.read())
        print(f"Downloaded {out_path.name} ({out_path.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
