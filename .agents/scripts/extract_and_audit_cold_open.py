#!/usr/bin/env python3
"""Forwarding wrapper for .agents/skills/forensic-cold-open-extractor/scripts/extract_and_audit_cold_open.py"""
import os
import runpy
import sys

TARGET = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".agents",
    "skills",
    "forensic-cold-open-extractor",
    "scripts",
    "extract_and_audit_cold_open.py",
)

if __name__ == "__main__":
    runpy.run_path(TARGET, run_name="__main__")
