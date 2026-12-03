#!/usr/bin/env python3
"""Forwarding wrapper for Forensic_Files_iOS27_App/scripts/capcut_export_watcher.py"""
import os
import runpy
import sys

TARGET = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "Forensic_Files_iOS27_App",
    "scripts",
    "capcut_export_watcher.py",
)

if __name__ == "__main__":
    runpy.run_path(TARGET, run_name="__main__")
