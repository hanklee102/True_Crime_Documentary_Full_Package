#!/usr/bin/env python3
"""Forwarding wrapper for .agents/skills/forensic-specialized-science-resolver/scripts/resolve_specialized_science_assets.py"""
import os
import runpy
import sys

TARGET = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".agents",
    "skills",
    "forensic-specialized-science-resolver",
    "scripts",
    "resolve_specialized_science_assets.py",
)

if __name__ == "__main__":
    runpy.run_path(TARGET, run_name="__main__")
