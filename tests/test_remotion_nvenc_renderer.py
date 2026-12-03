#!/usr/bin/env python3
"""
Test Suite: Milestone 4 Headless GPU NVENC Renderer (Feature 10 & 11)
=====================================================================
Verifies:
  - Feature 10: Headless GPU NVENC Renderer (`scripts/render_remotion_episode.py`)
  - Feature 11: Standalone S14E05 Video Output and ffprobe verification report
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from scripts.render_remotion_episode import (
    build_remotion_render_command,
    compute_fast_media_fingerprint,
    compute_prerender_approval_token,
    probe_media_file,
    remux_to_canonical_timescale,
    verify_prerender_draft_gate,
    write_render_verification_report,
)


class TestMilestone4NvencRenderer(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = WORKSPACE_ROOT / "episodes" / "test_m4_tmp"
        self.tmp_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        import shutil
        if self.tmp_dir.exists():
            shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_feature10_command_builder_happy_path(self):
        """Feature 10: build_remotion_render_command produces expected NVENC CLI args."""
        cmd = build_remotion_render_command(
            entry_point="src/index.ts",
            composition_id="ForensicFiles-S14E05",
            output_mp4="out.mp4",
            hardware_acceleration="if-possible",
            video_bitrate="6000k",
            fps=30,
        )
        cmd_str = " ".join(cmd)
        self.assertIn("node_modules/@remotion/cli/remotion-cli.js", cmd_str)
        self.assertIn("ForensicFiles-S14E05", cmd)
        self.assertIn("--codec=h264", cmd)
        self.assertIn("--hardware-acceleration=if-possible", cmd)
        self.assertIn("--video-bitrate=6000k", cmd)
        self.assertIn("--pixel-format=yuv420p", cmd)
        self.assertIn("--color-space=bt709", cmd)
        self.assertIn("--fps=30", cmd)
        self.assertIn("--audio-codec=aac", cmd)
        self.assertIn("--audio-bitrate=192k", cmd)
        self.assertIn("--sample-rate=48000", cmd)
        self.assertNotIn("--crf", cmd_str)

    def test_feature10_command_builder_strict_crf_rejection(self):
        """Feature 10: Prohibits CRF flag to prevent disabling NVENC hardware acceleration."""
        with self.assertRaises(ValueError) as ctx:
            build_remotion_render_command(
                entry_point="src/index.ts",
                composition_id="ForensicFiles-S14E05",
                output_mp4="out.mp4",
                crf=23,
            )
        self.assertIn("CRF flag is strictly forbidden", str(ctx.exception))

    def test_feature10_command_builder_frames_and_concurrency(self):
        """Feature 10: Supports frames filter and concurrency overrides."""
        cmd = build_remotion_render_command(
            entry_point="src/index.ts",
            composition_id="ForensicFiles-S14E05",
            output_mp4="out.mp4",
            concurrency=8,
            frames="0-150",
            quiet=True,
        )
        self.assertIn("--concurrency=8", cmd)
        self.assertIn("--frames=0-150", cmd)
        self.assertIn("--quiet", cmd)

    def test_feature10_probe_media_file_synthetic_check(self):
        """Feature 10: probe_media_file correctly extracts stream information."""
        # Generate a small 1-second synthetic test video using ffmpeg
        test_video = self.tmp_dir / "test_synth.mp4"
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=1920x1080:r=30:d=1.0",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-t", "1.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-video_track_timescale", "15360",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            str(test_video),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, f"FFmpeg synthetic video failed: {res.stderr}")

        probe = probe_media_file(test_video)
        self.assertEqual(probe["video"]["width"], 1920)
        self.assertEqual(probe["video"]["height"], 1080)
        self.assertEqual(probe["video"]["timescale"], 15360)
        self.assertEqual(probe["video"]["r_frame_rate"], "30/1")
        self.assertEqual(probe["audio"]["sample_rate"], 48000)
        self.assertEqual(probe["audio"]["channels"], 2)
        self.assertLessEqual(probe["duration_delta_sec"], 0.033)
        self.assertTrue(probe["duration_aligned"])

    def test_feature10_remux_to_canonical_timescale(self):
        """Feature 10: Converts a 90000 timescale video to 15360 timescale via FFmpeg stream copy."""
        # Generate a video with timescale 90000
        raw_video = self.tmp_dir / "raw_90000.mp4"
        remuxed_video = self.tmp_dir / "remuxed_15360.mp4"

        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=1920x1080:r=30:d=1.0",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-t", "1.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            str(raw_video),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0)

        # Confirm raw video has timescale 90000
        probe_raw = probe_media_file(raw_video)
        self.assertEqual(probe_raw["video"]["timescale"], 90000)

        # Remux to 15360
        out = remux_to_canonical_timescale(raw_video, remuxed_video, target_timescale=15360)
        self.assertTrue(out.is_file())

        probe_remux = probe_media_file(remuxed_video)
        self.assertEqual(probe_remux["video"]["timescale"], 15360)
        self.assertEqual(probe_remux["video"]["width"], 1920)
        self.assertEqual(probe_remux["video"]["height"], 1080)
        self.assertLessEqual(probe_remux["duration_delta_sec"], 0.033)

    def test_feature11_write_render_verification_report(self):
        """Feature 11: Writes schema-compliant render_verification_report.json."""
        report_path = self.tmp_dir / "render_verification_report.json"
        mock_output = self.tmp_dir / "Forensic_Files_S14E05_Remotion_NVENC.mp4"
        mock_output.write_bytes(b"dummy_mp4_bytes")

        mock_probe = {
            "file_size_bytes": 1024000,
            "format_duration": 1200.0,
            "video": {
                "codec_name": "h264",
                "profile": "High",
                "level": 40,
                "width": 1920,
                "height": 1080,
                "r_frame_rate": "30/1",
                "fps": 30.0,
                "time_base": "1/15360",
                "timescale": 15360,
                "duration": 1200.0,
                "bit_rate": 6000000,
            },
            "audio": {
                "codec_name": "aac",
                "profile": "LC",
                "sample_rate": 48000,
                "channels": 2,
                "duration": 1200.021,
                "bit_rate": 192000,
            },
            "duration_delta_sec": 0.021,
            "duration_aligned": True,
        }

        written = write_render_verification_report(
            report_path=report_path,
            episode_id="S14E05",
            composition_id="ForensicFiles-S14E05",
            output_mp4=mock_output,
            probe_data=mock_probe,
        )
        self.assertTrue(written.is_file())

        with open(written, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["episode_id"], "S14E05")
        self.assertEqual(data["composition_id"], "ForensicFiles-S14E05")
        self.assertTrue(data["invariants"]["timescale_15360"])
        self.assertTrue(data["invariants"]["width_1920"])
        self.assertTrue(data["invariants"]["height_1080"])
        self.assertTrue(data["invariants"]["duration_sync_tolerance_033s"])

    def test_prerender_draft_cryptographic_gate_blocks_blind_and_stale_renders(self):
        """Verifies hard Pre-Render Draft Gate blocks missing, failed, stale, or unapproved full renders."""
        import hashlib

        ep = "S99E01"
        tl_path = self.tmp_dir / "s99e01.json"
        aud_path = self.tmp_dir / "audio_mastered_isolated_vocals.wav"
        v1_path = self.tmp_dir / "Forensic_Files_S99E01_TrackV1_Synced.mp4"
        draft_dir = self.tmp_dir / "draft_gate"
        draft_dir.mkdir(parents=True, exist_ok=True)

        v1_path.write_bytes(b"FAKE_V1_VIDEO_STREAM_" * 256)
        aud_path.write_bytes(b"FAKE_MASTERED_WAV_" * 256)
        tl_obj = {
            "compositionId": "ForensicFiles-S99E01",
            "durationSec": 600.0,
            "mainTrack": {
                "videoSrc": str(v1_path),
                "audioSrc": str(aud_path),
            },
            "overlays": [],
        }
        tl_path.write_text(json.dumps(tl_obj), encoding="utf-8")

        # 1. Missing draft artifacts -> PermissionError
        with self.assertRaises(PermissionError):
            verify_prerender_draft_gate(ep, tl_path, aud_path, approve_draft=None, draft_dir=draft_dir)

        tl_sha = hashlib.sha256(tl_path.read_bytes()).hexdigest()
        aud_fp = compute_fast_media_fingerprint(aud_path)
        v1_fp = compute_fast_media_fingerprint(v1_path)
        token = compute_prerender_approval_token(ep, tl_sha, aud_fp, v1_fp)

        (draft_dir / f"{ep}_PreRender_Draft_Player.html").write_text("<html>draft</html>", encoding="utf-8")
        (draft_dir / f"{ep}_PreRender_Witness_Cutaway_Proof.jpg").write_bytes(b"\xff\xd8\xff\xe0proof1")
        (draft_dir / f"{ep}_PreRender_3Stage_Storyboard_Proof.jpg").write_bytes(b"\xff\xd8\xff\xe0proof2")
        manifest_path = draft_dir / "prerender_draft_manifest.json"

        # 2. Failed witness gate -> PermissionError even with token
        manifest_path.write_text(
            json.dumps(
                {
                    "episode": ep,
                    "witness_gate_passed": False,
                    "gate_failures": ["max_witness_drought_sec=410s > 95.0s"],
                    "timeline_sha256": tl_sha,
                    "audio_fingerprint": aud_fp,
                    "v1_fingerprint": v1_fp,
                    "approval_token": token,
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(PermissionError):
            verify_prerender_draft_gate(ep, tl_path, aud_path, approve_draft=token, draft_dir=draft_dir)

        # 3. Passing manifest, but missing or wrong --approve-draft -> PermissionError
        manifest_path.write_text(
            json.dumps(
                {
                    "episode": ep,
                    "witness_gate_passed": True,
                    "gate_failures": [],
                    "timeline_sha256": tl_sha,
                    "audio_fingerprint": aud_fp,
                    "v1_fingerprint": v1_fp,
                    "approval_token": token,
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(PermissionError):
            verify_prerender_draft_gate(ep, tl_path, aud_path, approve_draft=None, draft_dir=draft_dir)
        with self.assertRaises(PermissionError):
            verify_prerender_draft_gate(ep, tl_path, aud_path, approve_draft="deadbeef00000000", draft_dir=draft_dir)

        # 4. Exact valid --approve-draft token -> PASS
        verified = verify_prerender_draft_gate(ep, tl_path, aud_path, approve_draft=token, draft_dir=draft_dir)
        self.assertEqual(verified["approval_token"], token)

        # 5. Mutating timeline JSON after draft -> Stale draft PermissionError
        tl_obj["durationSec"] = 601.0
        tl_path.write_text(json.dumps(tl_obj), encoding="utf-8")
        with self.assertRaises(PermissionError):
            verify_prerender_draft_gate(ep, tl_path, aud_path, approve_draft=token, draft_dir=draft_dir)

    def test_capcut_v4_prerender_html_layout_witness_seek_and_stage1_zindex(self):
        """Verifies CapCut V4 4-layer HTML draft layout, #W face seek, Stage-1 zIndex, and file:/// fallback."""
        import importlib.util

        eng_path = (
            Path(__file__).resolve().parent.parent
            / ".agents"
            / "skills"
            / "forensic-remotion-v5-winning-formula"
            / "scripts"
            / "prerender_draft_engine.py"
        )
        spec = importlib.util.spec_from_file_location("prerender_draft_engine_test", eng_path)
        eng = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(eng)

        out_html = self.tmp_dir / "S13E01_PreRender_Draft_Player.html"
        sample_img = self.tmp_dir / "photo_01.jpg"
        sample_img.write_bytes(b"\xff\xd8\xff\xe0JFIF")
        tl = {
            "compositionId": "ForensicFiles-S13E01",
            "title": "Forensic Files - S13E01 Frozen Assets",
            "durationSec": 200.0,
            "fps": 30,
            "mainTrack": {
                "videoSrc": str(sample_img),
                "audioSrc": str(sample_img),
            },
            "overlays": [
                {"slot": 3, "id": "ov3", "startSec": 5.65, "endSec": 8.70, "type": "IMAGE", "src": str(sample_img), "trackIndex": 3, "transitionFrames": 6, "enabled": True},
                {"slot": 4, "id": "ov4", "startSec": 8.50, "endSec": 12.15, "type": "VIDEO", "src": str(sample_img), "trackIndex": 2, "transitionFrames": 6, "enabled": True},
                {"slot": 50, "id": "ov50", "startSec": 152.0, "endSec": 156.5, "type": "VIDEO", "src": str(sample_img), "trackIndex": 4, "transitionFrames": 0, "enabled": True},
            ],
            "textLayers": [
                {"id": "hud1", "badge": "CASE FILE", "text": "FROZEN ASSETS", "startSec": 12.5, "endSec": 18.0, "enabled": True},
            ],
        }
        gaps = [
            {"id": "W01", "index": 1, "stage": "S2", "startSec": 43.433, "endSec": 46.233, "durationSec": 2.8, "passed": True, "transcriptSnippet": "Lou Romain witness"},
        ]
        manifest = {
            "witness_gate_passed": True,
            "gate_failures": [],
            "approval_token": "abc12345def67890",
            "witness_gaps_total": 1,
            "stage2_witness_gaps": 1,
            "stage3_witness_gaps": 0,
            "verified_face_gaps": 1,
            "witness_split_gaps": 0,
            "max_witness_drought_sec": 43.4,
            "worst_drought_interval": [0.0, 43.433],
            "ground_truth_witness_recall": 1.0,
            "ground_truth_revealed": 1,
            "ground_truth_total": 1,
            "missing_media_count": 0,
            "elapsed_sec": 1.2,
        }
        eng._render_interactive_draft_html(out_html, "S13E01", tl, gaps, {"windows": []}, manifest)
        html_txt = out_html.read_text(encoding="utf-8")

        self.assertIn("Text / HUD — Thẻ Thông Tin", html_txt)
        self.assertIn("Tầng 4 — B-Roll Minh Họa (02:30–End)", html_txt)
        self.assertIn("Tầng 3 — Ảnh Thật Vụ Án (100% Photos)", html_txt)
        self.assertIn("Tầng 2 — Video Vụ Án Mở Đầu (00:00–02:30)", html_txt)
        self.assertIn("Tầng 1 — Video Gốc &amp; Nhân Chứng (Track V1)", html_txt)
        self.assertIn("http://localhost:3000/ForensicFiles-S13E01", html_txt)
        self.assertIn("fileFallbackMap", html_txt)
        self.assertIn("file:///", html_txt)
        self.assertIn("witnessFaceTargetSec", html_txt)
        self.assertIn("computeOverlayVisualZ", html_txt)
        self.assertIn("zoomBtn20", html_txt)


if __name__ == "__main__":
    unittest.main()
