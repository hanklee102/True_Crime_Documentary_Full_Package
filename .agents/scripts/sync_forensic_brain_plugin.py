#!/usr/bin/env python3
"""
scripts/sync_forensic_brain_plugin.py
=====================================
Synchronizes and verifies byte-exact SHA-256 parity between the canonical workspace plugin
(`.agents/plugins/forensic-remotion-brain`) and the global mirror (`~/.gemini/config/plugins/forensic-remotion-brain`).

Usage:
  - Sync canonical -> global mirror & verify:
      .venv\\Scripts\\python.exe -X utf8 scripts/sync_forensic_brain_plugin.py
  - Read-only parity verification:
      .venv\\Scripts\\python.exe -X utf8 scripts/sync_forensic_brain_plugin.py --verify
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import List, Optional

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from scripts.forensic_brain_cli import verify_or_sync_plugin_bundle


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sync_forensic_brain_plugin.py",
        description="Sync or verify SHA-256 parity for forensic-remotion-brain plugin mirrors.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify parity in read-only mode without copying canonical files to global mirror.",
    )
    args = parser.parse_args(argv)

    result = verify_or_sync_plugin_bundle(sync_global=not args.verify)
    result["mode"] = "verify" if args.verify else "sync"
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("parity_ok") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
