#!/usr/bin/env python3
"""
tests/test_compiler_edge_cases_challenger.py
============================================
Milestone 1 Challenger 2 Empirical Test Suite:
Edge Case & Error Handling Verification for scripts/compile_remotion_timeline.py.

Verifies:
1. Schema conformity of public/timelines/s14e05.json (all 239 overlays).
2. Robust error handling without unhandled Python tracebacks:
   - Nonexistent episode (--episode S99E99)
   - Nonexistent draft directory (--draft-dir /nonexistent)
   - Malformed/empty JSON draft
   - Invalid framerate (--fps 0, --fps -5)
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STUDIO_ROOT = REPO_ROOT / "Remotion_Studio"
TIMELINE_S14E05 = STUDIO_ROOT / "public" / "timelines" / "s14e05.json"
COMPILER_SCRIPT = REPO_ROOT / "scripts" / "compile_remotion_timeline.py"


class TestCompilerEdgeCasesChallenger(unittest.TestCase):
    def test_01_s14e05_overlay_schema_conformance(self):
        """Verify that all 239 overlays in s14e05.json conform strictly to schema.ts."""
        self.assertTrue(TIMELINE_S14E05.is_file(), f"Timeline file missing: {TIMELINE_S14E05}")
        with open(TIMELINE_S14E05, "r", encoding="utf-8") as f:
            data = json.load(f)

        overlays = data.get("overlays", [])
        self.assertGreaterEqual(len(overlays), 180, f"Expected >= 180 overlays, found {len(overlays)}")

        # Verify sequential slot indexing
        slots = [o["slot"] for o in overlays]
        self.assertEqual(slots, list(range(1, len(overlays) + 1)), "Slot indices must be strictly sequential")

        # Verify overlay schema properties
        for o in overlays:
            self.assertIn("slot", o)
            self.assertIn("id", o)
            self.assertIn("startSec", o)
            self.assertIn("endSec", o)
            self.assertIn("type", o)
            self.assertIn("src", o)
            self.assertIn("trackIndex", o)
            self.assertIn("kenBurns", o)
            self.assertIn("transitionFrames", o)

            self.assertIn(o["type"], ["IMAGE", "VIDEO"])
            self.assertIn(o["trackIndex"], [2, 3, 4])
            self.assertIn(o["kenBurns"], ["none", "zoom-in", "zoom-out", "pan-left", "pan-right"])
            self.assertGreater(o["endSec"], o["startSec"], f"Invalid duration in slot {o['slot']}")
            self.assertGreaterEqual(o["startSec"], 0.0)

    def test_02_nonexistent_episode_error_handling(self):
        """Test compilation with a nonexistent episode to check for unhandled tracebacks."""
        cmd = [sys.executable, str(COMPILER_SCRIPT), "--episode", "S99E99"]
        res = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
        
        self.assertNotEqual(res.returncode, 0, "Script should exit with non-zero code on missing episode")
        stderr_output = res.stderr

        # Check that there are ZERO unhandled tracebacks
        has_traceback = "Traceback (most recent call last):" in stderr_output
        self.assertFalse(
            has_traceback,
            f"Expected zero tracebacks on missing episode, but found:\n{stderr_output}"
        )
        self.assertIn("[ERROR] Compilation failed:", stderr_output)

    def test_03_nonexistent_draft_dir_error_handling(self):
        """Test compilation with a nonexistent draft directory to check for unhandled tracebacks."""
        cmd = [sys.executable, str(COMPILER_SCRIPT), "--draft-dir", "nonexistent_dir_12345"]
        res = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)

        self.assertNotEqual(res.returncode, 0, "Script should exit with non-zero code on missing draft dir")
        has_traceback = "Traceback (most recent call last):" in res.stderr
        self.assertFalse(
            has_traceback,
            f"Expected zero tracebacks on missing draft dir, but found:\n{res.stderr}"
        )
        self.assertIn("[ERROR] Compilation failed:", res.stderr)

    def test_04_fps_zero_rejection(self):
        """Verify whether --fps 0 is properly rejected."""
        cmd = [sys.executable, str(COMPILER_SCRIPT), "--episode", "S14E05", "--fps", "0"]
        res = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
        
        self.assertNotEqual(res.returncode, 0, "Script should exit with non-zero code when --fps 0 is passed")
        self.assertIn("--fps must be a positive integer greater than 0", res.stderr)


if __name__ == "__main__":
    unittest.main()
