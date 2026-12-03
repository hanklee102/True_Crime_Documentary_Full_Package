#!/usr/bin/env python3
"""
Test Suite: Milestone 3 Remotion Inspection Client & Adversarial Audit Adapter
=============================================================================
Verifies:
  - Feature 8: Automated MCP Frame Inspection Client (`scripts/inspect_remotion_frames.py`)
  - Feature 9: Remotion Timeline Audit Adapter in `scripts/audit_episode_adversarial.py`
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from core.services.adversarial_audit_service import (
    AdversarialAuditService,
    resolve_remotion_media_path,
)
from scripts.audit_episode_adversarial import run_8gate_adversarial_audit
from scripts.inspect_remotion_frames import inspect_image_file, inspect_remotion_frames


class TestMilestone3InspectionAndAudit(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = WORKSPACE_ROOT / "episodes" / "test_m3_tmp"
        self.tmp_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        import shutil
        if self.tmp_dir.exists():
            shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_feature08_image_analysis_pass_and_fail(self):
        """Feature 8: Verifies PIL luminance and dimension evaluation."""
        # 1. Valid 1920x1080 non-blank frame
        valid_img_path = self.tmp_dir / "valid_frame.jpg"
        from PIL import ImageDraw
        img = Image.new("RGB", (1920, 1080), color=(50, 80, 120))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, 960, 1080], fill=(220, 180, 140))
        img.save(valid_img_path)

        res = inspect_image_file(valid_img_path)
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["dimensions"], [1920, 1080])
        self.assertGreater(res["mean_luminance"], 5.0)
        self.assertGreater(res["std_luminance"], 3.0)

        # 2. Blank black frame
        black_img_path = self.tmp_dir / "black_frame.jpg"
        black_img = Image.new("RGB", (1920, 1080), color=(0, 0, 0))
        black_img.save(black_img_path)

        res_black = inspect_image_file(black_img_path)
        self.assertEqual(res_black["status"], "FAIL")
        self.assertIn("black", str(res_black["failure_reason"]).lower())

        # 3. Wrong dimensions (e.g. 1280x720)
        small_img_path = self.tmp_dir / "small_frame.jpg"
        small_img = Image.new("RGB", (1280, 720), color=(100, 100, 100))
        small_img.save(small_img_path)

        res_small = inspect_image_file(small_img_path)
        self.assertEqual(res_small["status"], "FAIL")
        self.assertIn("1280x720", str(res_small["failure_reason"]))

    def test_feature08_s14e05_actual_inspection_stills(self):
        """Feature 8: Verifies S14E05 generated inspection stills and report."""
        report_path = WORKSPACE_ROOT / "episodes" / "S14E05" / "thanh_pham_kiem_dinh" / "inspection_stills" / "inspection_report.json"
        self.assertTrue(report_path.exists(), f"Missing inspection_report.json at {report_path}")

        with open(report_path, "r", encoding="utf-8") as f:
            report = json.load(f)

        self.assertEqual(report["overall_status"], "PASS")
        self.assertEqual(report["total_frames"], 5)
        self.assertEqual(report["passed_frames"], 5)
        self.assertEqual(report["failed_frames"], 0)

        for frame_info in report["frames"]:
            self.assertEqual(frame_info["status"], "PASS")
            self.assertEqual(frame_info["dimensions"], [1920, 1080])
            self.assertGreater(frame_info["mean_luminance"], 5.0)
            self.assertGreater(frame_info["std_luminance"], 3.0)
            self.assertTrue(os.path.exists(frame_info["image_path"]))

    def test_feature09_remotion_media_path_resolver(self):
        """Feature 9: Tests resolve_remotion_media_path against media buckets."""
        resolved = resolve_remotion_media_path(
            "media/episodes/S14E05/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav",
            str(WORKSPACE_ROOT),
            str(APP_ROOT),
        )
        self.assertTrue(os.path.exists(resolved), f"Expected audio file at {resolved}")

    def test_feature09_remotion_audit_adapter_gate_evaluations(self):
        """Feature 9: Tests AdversarialAuditService Remotion timeline evaluation."""
        sample_timeline = {
            "compositionId": "ForensicFiles-S14E05",
            "fps": 30,
            "width": 1920,
            "height": 1080,
            "durationSec": 1200.0,
            "mainTrack": {
                "videoSrc": "media/downloads/Medical Detectives -Forensic Files- in HD - Season 14- Episode 5 - A Squire-s Riches.mp4",
                "scale": 1.0,
                "transX": 0.0,
                "transY": 0.0,
                "volume": 1.0,
                "audioSrc": "media/episodes/S14E05/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav",
            },
            "overlays": [
                {
                    "slot": 1,
                    "id": "slot-001",
                    "startSec": 0.0,
                    "endSec": 2.5,
                    "type": "VIDEO",
                    "src": "media/episodes/S14E05/cold_open/cold_open_v4_full16x9_01_02470_02496_1080p.mp4",
                    "trackIndex": 2,
                    "opacity": 1.0,
                    "kenBurns": "none",
                    "transitionFrames": 10,
                },
                {
                    "slot": 2,
                    "id": "slot-002",
                    "startSec": 2.5,
                    "endSec": 5.0,
                    "type": "IMAGE",
                    "src": "media/broll_cache/public_case_photos_s14e05/s14e05_case_02_lake_barrington_illinois_countryside.jpg",
                    "trackIndex": 3,
                    "opacity": 1.0,
                    "kenBurns": "zoom-in",
                    "transitionFrames": 10,
                },
            ],
        }

        service = AdversarialAuditService()
        audit_res = service._audit_remotion(
            episode_id="s14e05",
            remotion_timeline=sample_timeline,
            output_dir=str(self.tmp_dir),
        )

        gv = audit_res["gate_verdicts"]
        # Gate 6
        self.assertEqual(gv["gate_6_draft_integrity"]["engine"], "remotion")
        self.assertEqual(gv["gate_6_draft_integrity"]["status"], "PASS")

        # Gate 2
        self.assertEqual(gv["gate_2_framing_and_audio"]["status"], "PASS")
        self.assertEqual(gv["gate_2_framing_and_audio"]["scale_x"], 1.0)
        self.assertEqual(gv["gate_2_framing_and_audio"]["transform_y"], 0.0)

    def test_feature09_s14e05_remotion_and_capcut_modes(self):
        """Feature 9: Verifies run_8gate_adversarial_audit in both remotion and capcut modes."""
        # Test remotion mode
        remotion_report = run_8gate_adversarial_audit("S14E05", engine="remotion")
        self.assertEqual(remotion_report["final_verdict"], "PASS")
        self.assertEqual(remotion_report["engine"], "remotion")
        for g_name, g_info in remotion_report["gate_verdicts"].items():
            self.assertEqual(g_info["status"], "PASS", f"{g_name} failed in remotion mode")

        # Test capcut mode
        capcut_report = run_8gate_adversarial_audit("S14E05", engine="capcut")
        self.assertEqual(capcut_report["final_verdict"], "PASS")
        self.assertEqual(capcut_report["engine"], "capcut")
        for g_name, g_info in capcut_report["gate_verdicts"].items():
            self.assertEqual(g_info["status"], "PASS", f"{g_name} failed in capcut mode")


if __name__ == "__main__":
    unittest.main()
