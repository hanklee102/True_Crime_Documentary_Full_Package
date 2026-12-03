#!/usr/bin/env python3
"""
adversarial_audit_service.py (Root `core.services` Dual-Namespace Bridge)
=========================================================================
Canonical re-export bridge to `Forensic_Files_iOS27_App/core/services/adversarial_audit_service.py`
preserving the root `<PKG_ROOT>/core` namespace in `sys.modules` per the Dual-`core/` Namespace Guardrail.
"""

from __future__ import annotations

import importlib
from pathlib import Path
import sys

_PKG_ROOT = Path(__file__).resolve().parents[2]
_APP_ROOT = _PKG_ROOT / "Forensic_Files_iOS27_App"


def _load_app_adversarial_audit_module():
    cache_key = "_canonical_app_adversarial_audit_service"
    cached = sys.modules.get(cache_key)
    if cached is not None:
        return cached

    this_mod_name = __name__
    this_mod_obj = sys.modules.get(this_mod_name)
    saved_core = {
        k: v
        for k, v in list(sys.modules.items())
        if k == "core" or k.startswith("core.")
    }
    saved_sys_path = list(sys.path)
    try:
        for k in list(saved_core.keys()):
            sys.modules.pop(k, None)
        sys.path.insert(0, str(_APP_ROOT))

        app_mod = importlib.import_module("core.services.adversarial_audit_service")
        sys.modules[cache_key] = app_mod
        return app_mod
    finally:
        for k in [k for k in list(sys.modules.keys()) if k == "core" or k.startswith("core.")]:
            sys.modules.pop(k, None)
        sys.modules.update(saved_core)
        if this_mod_obj is not None:
            sys.modules[this_mod_name] = this_mod_obj
        sys.path[:] = saved_sys_path


_mod = _load_app_adversarial_audit_module()
for _k, _v in vars(_mod).items():
    if not _k.startswith("__"):
        globals()[_k] = _v

__all__ = [k for k in globals() if not k.startswith("_")]
