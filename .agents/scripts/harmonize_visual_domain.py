#!/usr/bin/env python3
"""Forwarding wrapper for .agents/skills/forensic-domain-visual-harmonizer/scripts/harmonize_visual_domain.py"""
import os
import runpy
import sys

TARGET = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".agents",
    "skills",
    "forensic-domain-visual-harmonizer",
    "scripts",
    "harmonize_visual_domain.py",
)

import importlib.util

spec = importlib.util.spec_from_file_location("harmonize_visual_domain_impl", TARGET)
if spec and spec.loader:
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    for k, v in mod.__dict__.items():
        if not k.startswith("__"):
            globals()[k] = v

if __name__ == "__main__":
    if "main" in globals():
        sys.exit(main() or 0)

