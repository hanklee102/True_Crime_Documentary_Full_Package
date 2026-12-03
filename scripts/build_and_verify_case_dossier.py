#!/usr/bin/env python3
"""Forwarding wrapper for .agents/skills/forensic-case-dossier-builder/scripts/build_and_verify_case_dossier.py"""
import os
import runpy
import sys

TARGET = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".agents",
    "skills",
    "forensic-case-dossier-builder",
    "scripts",
    "build_and_verify_case_dossier.py",
)

if __name__ == "__main__":
    runpy.run_path(TARGET, run_name="__main__")
