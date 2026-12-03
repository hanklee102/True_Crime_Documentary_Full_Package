#!/usr/bin/env python3
"""
prerender_draft_engine.py (Root `core.services` Bridge)
=======================================================
Canonical re-export bridge to `.agents/skills/forensic-remotion-v5-winning-formula/scripts/prerender_draft_engine.py`
so callers importing `core.services.prerender_draft_engine` and skill CLI scripts share the exact
same implementation with zero split-brain.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

_PKG_ROOT = Path(__file__).resolve().parents[2]
_CANONICAL_PATH = (
    _PKG_ROOT
    / ".agents"
    / "skills"
    / "forensic-remotion-v5-winning-formula"
    / "scripts"
    / "prerender_draft_engine.py"
)

_MOD_NAME = "_canonical_prerender_draft_engine"
_mod = sys.modules.get(_MOD_NAME)
if _mod is None:
    _spec = importlib.util.spec_from_file_location(_MOD_NAME, str(_CANONICAL_PATH))
    if _spec is None or _spec.loader is None:
        raise ImportError(f"Unable to load canonical prerender_draft_engine from {_CANONICAL_PATH}")
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[_MOD_NAME] = _mod
    _spec.loader.exec_module(_mod)

for _k, _v in vars(_mod).items():
    if not _k.startswith("__"):
        globals()[_k] = _v

__all__ = [k for k in globals() if not k.startswith("_")]
