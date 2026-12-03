#!/usr/bin/env python3
"""
tests/test_v65_turbo_render.py
==============================
Comprehensive Unit & Integration Safety Suite for Option A:
  Remotion V6.5 Turbo + Visually Lossless High@L4.0 VBR CQ 18 + Overnight Batch Orchestrator.

Covers:
  1. Backward compatibility of `build_remotion_render_command()` & `render_episode` alias.
  2. `--quality-mode cq18|abr` & explicit CLI `--video-bitrate` auto-detection (`FORENSIC_NVENC_CQ18`).
  3. `--turbo` (`concurrency=6, offthread=4`) + 6GB RTX 2060 VRAM Guard clamping (`>6 -> 6`) & `BELOW_NORMAL_PRIORITY_CLASS`.
  4. Rspack `%TEMP%` pre-bundling: shared bundle reuse (never deleted) vs ephemeral bundle `try...finally` cleanup on error/interrupt.
  5. `C:` NVMe staging + `<4 GiB` output disk guard + cross-drive `WinError 17` protection + zero `%TEMP%` leak cleanup.
  6. Scoped `--muted` + `{"skipInternalAudio":true}` ONLY when `frames is None and mastered_audio.is_file()`.
  7. `RemotionLogThrottler` `5%` milestone log compression + verbatim warning/error pass-through.
  8. `render_verification_report.json` v2.1 (`video_profile`, `video_level`, `quality_mode`, `elapsed_render_sec`,
     `effective_fps`, and `generate_2hour_marathon.validate_stream_parity()` compatibility).
  9. `forensic_brain_cli.py` `render-approved --turbo` + `batch-render-approved` `<2s` fail-fast approval gate,
     `0%` GPU `--dry-run`, `--skip-existing-verified`, and 1-shared-bundle sequential execution.
 10. `scripts/sync_forensic_brain_plugin.py --verify` (`parity_ok: true`).
"""

from __future__ import annotations

import argparse
from collections import namedtuple
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from scripts import forensic_brain_cli, sync_forensic_brain_plugin
from scripts.generate_2hour_marathon import validate_stream_parity
from scripts.render_remotion_episode import (
    MIN_NVME_STAGING_FREE_BYTES,
    MIN_OUTPUT_DRIVE_FREE_BYTES,
    SUBPROC_FLAGS,
    RemotionLogThrottler,
    _cleanup_staged_raw_mp4,
    _safe_move_or_replace,
    build_marathon_parity_probe_entry,
    build_remotion_render_command,
    build_rspack_bundle,
    check_render_disk_space_and_select_staging,
    mux_mastered_wav_into_mp4,
    parse_args,
    probe_media_file,
    remux_to_canonical_timescale,
    render_episode,
    render_remotion_episode,
    resolve_effective_quality_mode,
    resolve_safe_render_concurrency,
    resolve_scoped_audio_bypass,
    write_render_verification_report,
)

DiskUsage = namedtuple("DiskUsage", ["total", "used", "free"])


class TestV65TurboRenderEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="test_v65_turbo_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # 1. Backward Compatibility & CLI Command Construction
    # ------------------------------------------------------------------
    def test_backward_compatible_command_defaults_and_v65_kwargs(self) -> None:
        self.assertIs(render_episode, render_remotion_episode)

        default_cmd = build_remotion_render_command(
            entry_point="src/index.ts",
            composition_id="ForensicFiles-S13E01",
            output_mp4="out/test.mp4",
        )
        self.assertIn("--video-bitrate=6000k", default_cmd)
        self.assertIn("--offthreadvideo-video-threads=2", default_cmd)
        self.assertIn("--concurrency=2", default_cmd)
        self.assertIn("--jpeg-quality=95", default_cmd)
        self.assertNotIn("--muted", default_cmd)
        self.assertFalse(any(a.startswith("--props=") for a in default_cmd))
        self.assertFalse(any("--crf" in a for a in default_cmd))

        turbo_cmd = build_remotion_render_command(
            entry_point="C:/Temp/forensic_rspack_shared",
            composition_id="ForensicFiles-S13E01",
            output_mp4="C:/Temp/forensic_render_staging/raw.mp4",
            concurrency=6,
            offthread_threads=4,
            muted=True,
            props_json='{"skipInternalAudio":true}',
            jpeg_quality=95,
        )
        self.assertIn("C:/Temp/forensic_rspack_shared", turbo_cmd)
        self.assertIn("--concurrency=6", turbo_cmd)
        self.assertIn("--offthreadvideo-video-threads=4", turbo_cmd)
        self.assertIn("--muted", turbo_cmd)
        self.assertIn('--props={"skipInternalAudio":true}', turbo_cmd)
        self.assertIn("--jpeg-quality=95", turbo_cmd)

        with self.assertRaises(ValueError):
            build_remotion_render_command("src/index.ts", "ForensicFiles-S13E01", "out.mp4", crf=18)

    # ------------------------------------------------------------------
    # 2. Quality Mode (`cq18` vs `abr`) & Explicit `--video-bitrate`
    # ------------------------------------------------------------------
    def test_quality_mode_resolution_and_cli_bitrate_detection(self) -> None:
        # Default -> cq18 ("1")
        self.assertEqual(resolve_effective_quality_mode(None, "6000k", False), ("cq18", "1"))
        # Explicit --quality-mode abr -> abr ("0")
        self.assertEqual(resolve_effective_quality_mode("abr", "6000k", False), ("abr", "0"))
        # Explicit --video-bitrate on CLI without --quality-mode -> abr ("0")
        self.assertEqual(resolve_effective_quality_mode(None, "8500k", True), ("abr", "0"))
        self.assertEqual(resolve_effective_quality_mode(None, "6000k", True), ("abr", "0"))
        # Explicit non-default video_bitrate via Python API without quality_mode -> abr ("0")
        self.assertEqual(resolve_effective_quality_mode(None, "9000k", False), ("abr", "0"))
        # Explicit --video-bitrate WITH explicit --quality-mode cq18 -> cq18 ("1")
        self.assertEqual(resolve_effective_quality_mode("cq18", "8500k", True), ("cq18", "1"))

        with self.assertRaises(ValueError):
            resolve_effective_quality_mode("cbr_invalid", "6000k", False)

        args_default = parse_args(["--episode-id", "S13E01"])
        self.assertFalse(args_default.video_bitrate_explicit)
        self.assertIsNone(args_default.quality_mode)

        args_vb = parse_args(["--episode-id", "S13E01", "--video-bitrate", "8000k"])
        self.assertTrue(args_vb.video_bitrate_explicit)
        self.assertEqual(
            resolve_effective_quality_mode(args_vb.quality_mode, args_vb.video_bitrate, args_vb.video_bitrate_explicit),
            ("abr", "0"),
        )

        args_vb_eq = parse_args(["--episode-id", "S13E01", "--video-bitrate=7500k"])
        self.assertTrue(args_vb_eq.video_bitrate_explicit)

    # ------------------------------------------------------------------
    # 3. Safe Concurrency, `--turbo`, & 6GB RTX 2060 VRAM Guard (#A2)
    # ------------------------------------------------------------------
    def test_safe_concurrency_and_vram_guard(self) -> None:
        # Desktop-safe non-turbo defaults
        conc, off_t, warn = resolve_safe_render_concurrency(concurrency=None, turbo=False, gpu_vram_gb=6.0)
        self.assertEqual((conc, off_t, warn), (2, 2, None))

        # Turbo defaults on 6GB RTX 2060
        conc, off_t, warn = resolve_safe_render_concurrency(concurrency=None, turbo=True, gpu_vram_gb=6.0)
        self.assertEqual((conc, off_t, warn), (6, 4, None))

        # Requesting >6 on 6.0 GB GPU clamps to 6 with [VRAM Guard Warning]
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            conc, off_t, warn = resolve_safe_render_concurrency(
                concurrency=10, turbo=True, allow_high_concurrency=False, gpu_vram_gb=6.0
            )
        self.assertEqual(conc, 6)
        self.assertEqual(off_t, 4)
        self.assertIsNotNone(warn)
        self.assertIn("[VRAM Guard Warning]", buf.getvalue())

        # Explicit --allow-high-concurrency overrides clamp
        conc_override, _, warn_override = resolve_safe_render_concurrency(
            concurrency=10, turbo=True, allow_high_concurrency=True, gpu_vram_gb=6.0
        )
        self.assertEqual(conc_override, 10)
        self.assertIsNone(warn_override)

        # >6.5 GB GPU allows >6 without warning
        conc_12gb, _, warn_12gb = resolve_safe_render_concurrency(
            concurrency=8, turbo=True, allow_high_concurrency=False, gpu_vram_gb=12.0
        )
        self.assertEqual(conc_12gb, 8)
        self.assertIsNone(warn_12gb)

        if sys.platform == "win32":
            self.assertEqual(SUBPROC_FLAGS, getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000))

    # ------------------------------------------------------------------
    # 4. Rspack Bundle Helper & Reuse vs Ephemeral Cleanup
    # ------------------------------------------------------------------
    def test_build_rspack_bundle_and_cleanup_on_failure(self) -> None:
        fake_remotion = self.tmp_dir / "Remotion_Studio"
        cli_js = fake_remotion / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
        cli_js.parent.mkdir(parents=True, exist_ok=True)
        cli_js.write_text("// stub cli", encoding="utf-8")
        out_bundle = self.tmp_dir / "rspack_out"

        def _fake_ok_run(cmd, **kwargs):
            self.assertIn("bundle", cmd)
            self.assertIn("--rspack", cmd)
            self.assertEqual(kwargs.get("creationflags"), SUBPROC_FLAGS)
            out_bundle.mkdir(parents=True, exist_ok=True)
            (out_bundle / "index.html").write_text("<html></html>", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="Bundled", stderr="")

        with mock.patch("scripts.render_remotion_episode.subprocess.run", side_effect=_fake_ok_run):
            built = build_rspack_bundle(remotion_root=fake_remotion, out_dir=out_bundle)
        self.assertEqual(built, out_bundle.resolve())
        self.assertTrue((built / "index.html").is_file())

        # Failure cleans up partial bundle directory
        fail_bundle = self.tmp_dir / "rspack_fail"
        fail_bundle.mkdir(parents=True, exist_ok=True)
        (fail_bundle / "partial.js").write_text("x", encoding="utf-8")
        with mock.patch(
            "scripts.render_remotion_episode.subprocess.run",
            return_value=subprocess.CompletedProcess(["node"], 1, stdout="", stderr="Rspack error"),
        ):
            with self.assertRaises(RuntimeError):
                build_rspack_bundle(remotion_root=fake_remotion, out_dir=fail_bundle)
        self.assertFalse(fail_bundle.exists())

    def test_render_reuses_shared_bundle_and_cleans_ephemeral_bundle_on_exception(self) -> None:
        fake_remotion = self.tmp_dir / "Remotion_Studio"
        fake_tl = fake_remotion / "public" / "timelines" / "s99e99.json"
        fake_tl.parent.mkdir(parents=True, exist_ok=True)
        fake_tl.write_text(json.dumps({"compositionId": "ForensicFiles-S99E99", "overlays": []}), encoding="utf-8")
        fake_wav = self.tmp_dir / "audio.wav"
        fake_wav.write_bytes(b"RIFF0000WAVE")
        out_mp4 = self.tmp_dir / "slice_out.mp4"

        shared_bundle = self.tmp_dir / "shared_batch_bundle"
        shared_bundle.mkdir(parents=True, exist_ok=True)
        (shared_bundle / "index.html").write_text("<html>shared</html>", encoding="utf-8")

        staged_raw = self.tmp_dir / "forensic_render_staging" / "ForensicFiles-S99E99_raw_test.mp4"
        staged_raw.parent.mkdir(parents=True, exist_ok=True)
        staged_raw.write_bytes(b"partial_raw_bytes")

        # Case A: Shared bundle passed via entry_point -> NOT deleted even if Popen raises KeyboardInterrupt!
        with (
            mock.patch("scripts.render_remotion_episode.REMOTION_ROOT", fake_remotion),
            mock.patch("scripts.render_remotion_episode.detect_gpu_vram_gb", return_value=6.0),
            mock.patch("scripts.render_remotion_episode.check_render_disk_space_and_select_staging", return_value=(staged_raw, {"staging_mode": "nvme_temp", "staging_dir": str(staged_raw.parent), "output_drive_free_gb": 50.0, "temp_drive_free_gb": 40.0})),
            mock.patch("scripts.render_remotion_episode.ensure_conformed_30fps_v1_track", return_value=None),
            mock.patch("scripts.render_remotion_episode.ensure_timeline_overlays_browser_h264", return_value={"failed": 0}),
            mock.patch("scripts.render_remotion_episode.ensure_remotion_api_server", return_value=None),
            mock.patch("scripts.render_remotion_episode.build_rspack_bundle") as mock_bundle,
            mock.patch("scripts.render_remotion_episode.subprocess.Popen", side_effect=KeyboardInterrupt("simulated Ctrl+C")),
        ):
            with self.assertRaises(KeyboardInterrupt):
                render_remotion_episode(
                    episode_id="S99E99",
                    output_path=str(out_mp4),
                    audio_wav=str(fake_wav),
                    frames="0-29",
                    entry_point=str(shared_bundle),
                    turbo=True,
                )
        mock_bundle.assert_not_called()
        self.assertTrue(shared_bundle.is_dir(), "Shared batch bundle MUST NOT be deleted by render_remotion_episode!")
        self.assertFalse(staged_raw.exists(), "Staged raw MP4 MUST be cleaned in finally block on KeyboardInterrupt!")
        self.assertFalse(staged_raw.parent.exists(), "Empty forensic_render_staging dir MUST be pruned!")

        # Case B: entry_point="src/index.ts" -> builds ephemeral bundle and deletes it in finally on failure
        staged_raw_2 = self.tmp_dir / "forensic_render_staging" / "ForensicFiles-S99E99_raw_test2.mp4"
        staged_raw_2.parent.mkdir(parents=True, exist_ok=True)
        staged_raw_2.write_bytes(b"partial_raw_bytes_2")
        created_ephemeral_dirs = []

        def _fake_ephemeral_bundle(remotion_root, out_dir, entry_file="src/index.ts"):
            p = Path(out_dir)
            p.mkdir(parents=True, exist_ok=True)
            (p / "index.html").write_text("<html>temp</html>", encoding="utf-8")
            created_ephemeral_dirs.append(p)
            return p

        with (
            mock.patch("scripts.render_remotion_episode.REMOTION_ROOT", fake_remotion),
            mock.patch("scripts.render_remotion_episode.detect_gpu_vram_gb", return_value=6.0),
            mock.patch("scripts.render_remotion_episode.check_render_disk_space_and_select_staging", return_value=(staged_raw_2, {"staging_mode": "nvme_temp", "staging_dir": str(staged_raw_2.parent), "output_drive_free_gb": 50.0, "temp_drive_free_gb": 40.0})),
            mock.patch("scripts.render_remotion_episode.ensure_conformed_30fps_v1_track", return_value=None),
            mock.patch("scripts.render_remotion_episode.ensure_timeline_overlays_browser_h264", return_value={"failed": 0}),
            mock.patch("scripts.render_remotion_episode.ensure_remotion_api_server", return_value=None),
            mock.patch("scripts.render_remotion_episode.build_rspack_bundle", side_effect=_fake_ephemeral_bundle),
            mock.patch("scripts.render_remotion_episode.subprocess.Popen", side_effect=RuntimeError("simulated render crash")),
        ):
            with self.assertRaises(RuntimeError):
                render_remotion_episode(
                    episode_id="S99E99",
                    output_path=str(out_mp4),
                    audio_wav=str(fake_wav),
                    frames="0-29",
                    entry_point="src/index.ts",
                )
        self.assertEqual(len(created_ephemeral_dirs), 1)
        self.assertFalse(created_ephemeral_dirs[0].exists(), "Ephemeral Rspack dir MUST be deleted on exception!")
        self.assertFalse(staged_raw_2.exists())

    # ------------------------------------------------------------------
    # 5. Disk Space Guard, NVMe Temp Staging & Cross-Drive WinError 17
    # ------------------------------------------------------------------
    def test_disk_space_guard_and_nvme_staging_fallback(self) -> None:
        out_mp4 = self.tmp_dir / "out" / "episode.mp4"

        # < 4 GiB on output drive -> raises RuntimeError
        with mock.patch(
            "scripts.render_remotion_episode.shutil.disk_usage",
            return_value=DiskUsage(100 * 1024**3, 98 * 1024**3, 2 * 1024**3),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                check_render_disk_space_and_select_staging(out_mp4, "ForensicFiles-S13E01", remotion_root=self.tmp_dir)
            self.assertIn("[Disk Space Guard]", str(ctx.exception))

        # >= 4 GiB output + >= 8 GiB %TEMP% -> nvme_temp staging
        def _usage_nvme_ok(path_str: str) -> DiskUsage:
            if Path(path_str).resolve() == Path(tempfile.gettempdir()).resolve():
                return DiskUsage(500 * 1024**3, 400 * 1024**3, MIN_NVME_STAGING_FREE_BYTES + 1024**3)
            return DiskUsage(1000 * 1024**3, 900 * 1024**3, MIN_OUTPUT_DRIVE_FREE_BYTES + 2 * 1024**3)

        with mock.patch("scripts.render_remotion_episode.shutil.disk_usage", side_effect=_usage_nvme_ok):
            staged_mp4, info = check_render_disk_space_and_select_staging(
                out_mp4, "ForensicFiles-S13E01", remotion_root=self.tmp_dir
            )
        self.assertEqual(info["staging_mode"], "nvme_temp")
        self.assertEqual(staged_mp4.parent.name, "forensic_render_staging")
        _cleanup_staged_raw_mp4(staged_mp4)

        # >= 4 GiB output + < 8 GiB %TEMP% -> remotion_out_fallback
        def _usage_temp_low(path_str: str) -> DiskUsage:
            if Path(path_str).resolve() == Path(tempfile.gettempdir()).resolve():
                return DiskUsage(500 * 1024**3, 496 * 1024**3, 3 * 1024**3)
            return DiskUsage(1000 * 1024**3, 900 * 1024**3, 20 * 1024**3)

        with mock.patch("scripts.render_remotion_episode.shutil.disk_usage", side_effect=_usage_temp_low):
            fallback_mp4, info_fb = check_render_disk_space_and_select_staging(
                out_mp4, "ForensicFiles-S13E01", remotion_root=self.tmp_dir
            )
        self.assertEqual(info_fb["staging_mode"], "remotion_out_fallback")
        self.assertEqual(fallback_mp4.parent, (self.tmp_dir / "out").resolve())

    def test_cross_drive_safe_move_and_remux_unlink_never_trigger_winerror_17(self) -> None:
        src = self.tmp_dir / "c_drive_sim" / "staged.mp4"
        dst = self.tmp_dir / "d_drive_sim" / "final.mp4"
        src.parent.mkdir(parents=True, exist_ok=True)
        dst.parent.mkdir(parents=True, exist_ok=True)
        payload = b"forensic_lossless_cq18_video_payload" * 64
        src.write_bytes(payload)

        real_splitdrive = os.path.splitdrive

        def _fake_splitdrive(p: str):
            norm = p.replace("\\", "/")
            if "/c_drive_sim" in norm:
                return ("C:", norm)
            if "/d_drive_sim" in norm:
                return ("D:", norm)
            return real_splitdrive(p)

        orig_replace = Path.replace

        def _guarded_replace(self_path: Path, target_path: Path):
            d1 = _fake_splitdrive(str(self_path))[0]
            d2 = _fake_splitdrive(str(target_path))[0]
            if d1 != d2:
                raise OSError(17, "The system cannot move the file to a different disk drive")
            return orig_replace(self_path, target_path)

        with (
            mock.patch("os.path.splitdrive", side_effect=_fake_splitdrive),
            mock.patch.object(Path, "replace", autospec=True, side_effect=_guarded_replace),
        ):
            moved = _safe_move_or_replace(src, dst)

        self.assertEqual(moved, dst.resolve())
        self.assertFalse(src.exists())
        self.assertEqual(dst.read_bytes(), payload)

        # Also test real FFmpeg remux_to_canonical_timescale with unlink_raw=True across simulated drives
        raw_90k = self.tmp_dir / "c_drive_sim" / "raw_90k.mp4"
        final_15k = self.tmp_dir / "d_drive_sim" / "slice_15360.mp4"
        ff_res = subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=navy:s=1920x1080:r=30:d=0.5",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-t", "0.5",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                str(raw_90k),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ff_res.returncode, 0, ff_res.stderr)

        with (
            mock.patch("os.path.splitdrive", side_effect=_fake_splitdrive),
            mock.patch.object(Path, "replace", autospec=True, side_effect=_guarded_replace),
        ):
            remuxed = remux_to_canonical_timescale(
                raw_mp4=raw_90k,
                final_mp4=final_15k,
                target_timescale=15360,
                unlink_raw=True,
            )
        self.assertTrue(remuxed.is_file())
        self.assertFalse(raw_90k.exists(), "raw_mp4 must be unlinked when unlink_raw=True")
        probe = probe_media_file(final_15k)
        self.assertEqual(probe["video"]["timescale"], 15360)

    # ------------------------------------------------------------------
    # 6. Scoped `--muted` + `skipInternalAudio` (#A4)
    # ------------------------------------------------------------------
    def test_scoped_muted_and_skip_internal_audio(self) -> None:
        wav_exists = self.tmp_dir / "audio_mastered_isolated_vocals.wav"
        wav_exists.write_bytes(b"RIFF")
        wav_missing = self.tmp_dir / "missing.wav"

        # Full render with mastered WAV -> muted=True + skipInternalAudio=true
        muted, props = resolve_scoped_audio_bypass(frames=None, mastered_audio=wav_exists)
        self.assertTrue(muted)
        self.assertEqual(json.loads(props or "{}"), {"skipInternalAudio": True})

        # Merges cleanly with custom user props
        muted_m, props_m = resolve_scoped_audio_bypass(
            frames=None,
            mastered_audio=wav_exists,
            user_props_json='{"disableV1Culling": true}',
        )
        self.assertTrue(muted_m)
        self.assertEqual(json.loads(props_m or "{}"), {"disableV1Culling": True, "skipInternalAudio": True})

        # Slice render (frames != None) -> MUST keep muted=False and NOT inject skipInternalAudio!
        muted_slice, props_slice = resolve_scoped_audio_bypass(frames="7560-7709", mastered_audio=wav_exists)
        self.assertFalse(muted_slice)
        self.assertIsNone(props_slice)

        # Missing mastered WAV -> muted=False
        muted_no_wav, props_no_wav = resolve_scoped_audio_bypass(frames=None, mastered_audio=wav_missing)
        self.assertFalse(muted_no_wav)
        self.assertIsNone(props_no_wav)

    # ------------------------------------------------------------------
    # 7. Clean 5% Milestone Progress Logging
    # ------------------------------------------------------------------
    def test_remotion_log_throttler_5pct_milestones_and_verbatim_alerts(self) -> None:
        throttler = RemotionLogThrottler(step_pct=5)
        emitted = []
        for frame_i in range(1, 1001):
            out = throttler.process_line(f"Rendered {frame_i}/1000, time remaining: 42s")
            if out is not None:
                emitted.append(out)

        # 0%, 5%, 10%, ..., 100% -> 21 milestones instead of 1,000 raw spam lines
        self.assertEqual(len(emitted), 21)
        self.assertIn("0%", emitted[0])
        self.assertIn("100%", emitted[-1])

        # Warnings and errors are ALWAYS emitted verbatim even mid-progress
        warn_line = throttler.process_line("Rendered 502/1000 [Warning] WebGL context pressure detected")
        self.assertIsNotNone(warn_line)
        self.assertIn("WebGL context pressure", warn_line or "")

    # ------------------------------------------------------------------
    # 8. Enhanced `render_verification_report.json` + Marathon Parity
    # ------------------------------------------------------------------
    def test_enhanced_verification_report_and_marathon_stream_parity(self) -> None:
        synth_mp4 = self.tmp_dir / "Forensic_Files_S13E01_Remotion_NVENC.mp4"
        res = subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "testsrc=s=1920x1080:r=30:d=1.0",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.0",
                "-af", "pan=stereo|c0=c0|c1=c0",
                "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.0",
                "-pix_fmt", "yuv420p", "-video_track_timescale", "15360",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                str(synth_mp4),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        probe = probe_media_file(synth_mp4)
        parity_entry = build_marathon_parity_probe_entry(synth_mp4, probe)
        # Must pass generate_2hour_marathon.validate_stream_parity directly without raising!
        validate_stream_parity([parity_entry], expected_timescale=15360, max_av_drift_sec=0.033)

        rep_path = self.tmp_dir / "render_verification_report.json"
        write_render_verification_report(
            report_path=rep_path,
            episode_id="S13E01",
            composition_id="ForensicFiles-S13E01",
            output_mp4=synth_mp4,
            probe_data=probe,
            quality_mode="cq18",
            elapsed_render_sec=5.0,
            rendered_frames=30,
        )
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        self.assertEqual(rep["status"], "PASS")
        self.assertEqual(rep["quality_mode"], "cq18")
        self.assertEqual(rep["video_profile"], "High")
        self.assertEqual(rep["video_level"], 40)
        self.assertEqual(rep["elapsed_render_sec"], 5.0)
        self.assertEqual(rep["effective_fps"], 6.0)
        self.assertTrue(rep["stream_parity"]["marathon_concat_compatible"])
        self.assertTrue(rep["invariants"]["stream_parity_ok"])

        # Drifted audio (> 0.033s) must fail report status and stream_parity
        bad_probe = json.loads(json.dumps(probe))
        bad_probe["duration_delta_sec"] = 0.125
        bad_probe["duration_aligned"] = False
        rep_bad_path = self.tmp_dir / "render_verification_report_bad.json"
        write_render_verification_report(
            report_path=rep_bad_path,
            episode_id="S13E01",
            composition_id="ForensicFiles-S13E01",
            output_mp4=synth_mp4,
            probe_data=bad_probe,
            quality_mode="cq18",
            elapsed_render_sec=5.0,
        )
        rep_bad = json.loads(rep_bad_path.read_text(encoding="utf-8"))
        self.assertEqual(rep_bad["status"], "FAIL")
        self.assertFalse(rep_bad["stream_parity"]["marathon_concat_compatible"])

    # ------------------------------------------------------------------
    # 9. `forensic_brain_cli.py`: `batch-render-approved` Pre-Flight & Orchestration
    # ------------------------------------------------------------------
    def test_parse_approve_map_strict_validation(self) -> None:
        pairs = forensic_brain_cli.parse_approve_map(
            "s13e01=e68e0cf36f947a49, S13E02=5932cb3caf204d70"
        )
        self.assertEqual(
            pairs,
            [("S13E01", "e68e0cf36f947a49"), ("S13E02", "5932cb3caf204d70")],
        )

        for bad_input in (
            "",
            "S13E01",
            "S13E01=short",
            "S13E01=ZZZZ0cf36f947a49",
            "BADEP=e68e0cf36f947a49",
            "S13E01=e68e0cf36f947a49,S13E01=5932cb3caf204d70",
        ):
            with self.assertRaises(PermissionError):
                forensic_brain_cli.parse_approve_map(bad_input)

    def test_batch_render_approved_live_dry_run_and_fail_fast_gate(self) -> None:
        s13e01_manifest = WORKSPACE_ROOT / "episodes" / "S13E01" / "thanh_pham_kiem_dinh" / "prerender_draft_manifest.json"
        s13e02_manifest = WORKSPACE_ROOT / "episodes" / "S13E02" / "thanh_pham_kiem_dinh" / "prerender_draft_manifest.json"
        if not (s13e01_manifest.is_file() and s13e02_manifest.is_file()):
            self.skipTest("Live S13E01/S13E02 manifests not present in workspace")

        tok1 = json.loads(s13e01_manifest.read_text(encoding="utf-8"))["approval_token"]
        tok2 = json.loads(s13e02_manifest.read_text(encoding="utf-8"))["approval_token"]

        # 1. Valid tokens -> dry-run PASS in < 2.0s with 0 mutations
        t0 = time.perf_counter()
        out_buf = io.StringIO()
        with mock.patch("sys.stdout", out_buf):
            rc_ok = forensic_brain_cli.main(
                [
                    "batch-render-approved",
                    "--dry-run",
                    "--approve-map",
                    f"S13E01={tok1},S13E02={tok2}",
                    "--json",
                ]
            )
        dt_ok = time.perf_counter() - t0
        self.assertEqual(rc_ok, 0)
        self.assertLess(dt_ok, 2.0)
        payload_ok = json.loads(out_buf.getvalue())
        self.assertTrue(payload_ok["preflight_passed"])
        self.assertEqual(payload_ok["episode_count"], 2)
        self.assertEqual(payload_ok["effective_concurrency"], 6)

        # 2. Wrong token on episode #2 -> FAIL-FAST in < 1.0s BEFORE starting Episode #1!
        t1 = time.perf_counter()
        err_buf = io.StringIO()
        with mock.patch("sys.stderr", err_buf):
            rc_bad = forensic_brain_cli.main(
                [
                    "batch-render-approved",
                    "--approve-map",
                    f"S13E01={tok1},S13E02=deadbeef00000000",
                ]
            )
        dt_bad = time.perf_counter() - t1
        self.assertEqual(rc_bad, 2)
        self.assertLess(dt_bad, 1.0)
        self.assertIn("[PRE-RENDER GATE BLOCKED]", err_buf.getvalue())

    def test_batch_render_approved_shared_rspack_bundle_sequential_and_cleanup(self) -> None:
        s13e01_manifest = WORKSPACE_ROOT / "episodes" / "S13E01" / "thanh_pham_kiem_dinh" / "prerender_draft_manifest.json"
        s13e02_manifest = WORKSPACE_ROOT / "episodes" / "S13E02" / "thanh_pham_kiem_dinh" / "prerender_draft_manifest.json"
        if not (s13e01_manifest.is_file() and s13e02_manifest.is_file()):
            self.skipTest("Live S13E01/S13E02 manifests not present in workspace")

        tok1 = json.loads(s13e01_manifest.read_text(encoding="utf-8"))["approval_token"]
        tok2 = json.loads(s13e02_manifest.read_text(encoding="utf-8"))["approval_token"]
        summary_out = self.tmp_dir / "batch_summary.json"

        bundle_calls = []
        step_calls = []

        def _fake_bundle(remotion_root, out_dir, entry_file="src/index.ts"):
            p = Path(out_dir)
            p.mkdir(parents=True, exist_ok=True)
            (p / "index.html").write_text("<html>shared</html>", encoding="utf-8")
            bundle_calls.append(p)
            return p

        def _fake_run_step(name, script_fp, cli_args, quiet=False):
            # Shared bundle must exist while each sequential episode runs
            self.assertEqual(len(bundle_calls), 1)
            self.assertTrue(bundle_calls[0].is_dir())
            self.assertIn("--entry-point", cli_args)
            ep_idx = cli_args.index("--episode-id") + 1
            step_calls.append((cli_args[ep_idx], list(cli_args)))
            return {"step": name, "exit_code": 0, "elapsed_sec": 1.25}

        with (
            mock.patch("scripts.render_remotion_episode.build_rspack_bundle", side_effect=_fake_bundle),
            mock.patch("scripts.forensic_brain_cli._run_python_step", side_effect=_fake_run_step),
            mock.patch(
                "scripts.forensic_brain_cli._safe_load_json",
                side_effect=lambda fp: {"status": "PASS", "effective_fps": 62.5, "video_profile": "High", "video_level": 40, "quality_mode": "cq18"}
                if Path(fp).name == "render_verification_report.json"
                else json.loads(Path(fp).read_text(encoding="utf-8")),
            ),
        ):
            rc = forensic_brain_cli.main(
                [
                    "batch-render-approved",
                    "--approve-map",
                    f"S13E01={tok1},S13E02={tok2}",
                    "--turbo",
                    "--output",
                    str(summary_out),
                    "--json",
                ]
            )

        self.assertEqual(rc, 0)
        self.assertEqual(len(bundle_calls), 1, "Batch orchestrator must build ONE shared Rspack bundle!")
        self.assertEqual([ep for ep, _ in step_calls], ["S13E01", "S13E02"])
        self.assertFalse(bundle_calls[0].exists(), "Shared Rspack bundle must be cleaned in finally block!")
        self.assertTrue(summary_out.is_file())
        self.assertTrue(summary_out.with_name("batch_summary.json.sha256").is_file())

    # ------------------------------------------------------------------
    # 10. Plugin Mirror Parity Check
    # ------------------------------------------------------------------
    def test_plugin_mirror_parity_verify(self) -> None:
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            rc = sync_forensic_brain_plugin.main(["--verify"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["parity_ok"])

    # ------------------------------------------------------------------
    # 11. Real FFmpeg B-Frame + Single-GOP `elst` Zero-Start & Sanity Regression
    # ------------------------------------------------------------------
    def test_bframe_single_gop_remux_and_wav_mux_preserve_elst_zero_start_and_sanity(self) -> None:
        """
        Regression test for Gate 3 live NVENC findings:
          1. Single-file `-c:v copy` remux and 24-bit WAV `mux_mastered_wav_into_mp4` MUST preserve
             MP4 B-frame (`bf=2`) + AAC `elst` edit lists (`start_time == 0.000000`, `start_time_zero_ok == True`),
             never shifting `video.start_time` to `+0.100s` via `-fflags +genpts`.
          2. `scan_rendered_mp4_content_sanity` on a `5.2s` (`156`-frame) clip with a `250`-frame (`8.33s`)
             single-keyframe GOP MUST advance past keyframe `0` so `frozen_video_detected` is `False`
             and `content_sanity_ok` is `True`.
        """
        raw_bframe_mp4 = self.tmp_dir / "raw_bframe_250gop.mp4"
        remuxed_slice_mp4 = self.tmp_dir / "remuxed_slice_15360.mp4"
        mastered_wav = self.tmp_dir / "mastered_24bit.wav"
        muxed_full_mp4 = self.tmp_dir / "muxed_full_15360.mp4"

        # Try h264_nvenc with B-frames=2 & 250-frame GOP first; fall back to libx264 -bf 2 -g 250 if NVENC busy
        nvenc_cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=5.2",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5.2",
            "-af", "pan=stereo|c0=c0|c1=c0",
            "-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq",
            "-profile:v", "high", "-level:v", "4.0", "-bf", "2", "-g", "250",
            "-pix_fmt", "yuv420p", "-video_track_timescale", "90000",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            str(raw_bframe_mp4),
        ]
        res_enc = subprocess.run(nvenc_cmd, capture_output=True, text=True, check=False)
        if res_enc.returncode != 0:
            x264_cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=5.2",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5.2",
                "-af", "pan=stereo|c0=c0|c1=c0",
                "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.0",
                "-bf", "2", "-g", "250", "-keyint_min", "250", "-sc_threshold", "0",
                "-pix_fmt", "yuv420p", "-video_track_timescale", "90000",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                str(raw_bframe_mp4),
            ]
            res_enc = subprocess.run(x264_cmd, capture_output=True, text=True, check=False)
        self.assertEqual(res_enc.returncode, 0, res_enc.stderr)

        # Generate 24-bit 48kHz stereo WAV
        res_wav = subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "sine=frequency=520:sample_rate=48000:duration=5.25",
                "-af", "pan=stereo|c0=c0|c1=c0",
                "-c:a", "pcm_s24le", "-ar", "48000", "-ac", "2",
                str(mastered_wav),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_wav.returncode, 0, res_wav.stderr)

        # Path A: Slice remux (`remux_to_canonical_timescale`)
        remux_to_canonical_timescale(raw_mp4=raw_bframe_mp4, final_mp4=remuxed_slice_mp4, target_timescale=15360)
        probe_slice = probe_media_file(remuxed_slice_mp4)
        rep_slice_fp = self.tmp_dir / "slice_report.json"
        write_render_verification_report(
            report_path=rep_slice_fp,
            episode_id="S13E01",
            composition_id="ForensicFiles-S13E01",
            output_mp4=remuxed_slice_mp4,
            probe_data=probe_slice,
            quality_mode="cq18",
            elapsed_render_sec=2.6,
            rendered_frames=156,
        )
        rep_slice = json.loads(rep_slice_fp.read_text(encoding="utf-8"))
        self.assertEqual(rep_slice["status"], "PASS", json.dumps(rep_slice, indent=2))
        self.assertTrue(rep_slice["invariants"]["start_time_zero_ok"])
        self.assertLessEqual(abs(float(rep_slice["video_stream"]["start_time_sec"])), 0.005)
        self.assertTrue(rep_slice["invariants"]["content_sanity_ok"])
        self.assertFalse(rep_slice["content_sanity"]["frozen_video_detected"])
        self.assertGreater(rep_slice["content_sanity"]["max_inter_sample_mad"], 1.0)
        self.assertTrue(rep_slice["stream_parity"]["marathon_concat_compatible"])

        # Path B: Full-render 24-bit WAV mux (`mux_mastered_wav_into_mp4`)
        mux_mastered_wav_into_mp4(
            video_mp4=raw_bframe_mp4,
            mastered_wav=mastered_wav,
            output_mp4=muxed_full_mp4,
            target_timescale=15360,
        )
        probe_mux = probe_media_file(muxed_full_mp4)
        rep_mux_fp = self.tmp_dir / "mux_report.json"
        write_render_verification_report(
            report_path=rep_mux_fp,
            episode_id="S13E01",
            composition_id="ForensicFiles-S13E01",
            output_mp4=muxed_full_mp4,
            probe_data=probe_mux,
            quality_mode="cq18",
            elapsed_render_sec=2.6,
            rendered_frames=156,
        )
        rep_mux = json.loads(rep_mux_fp.read_text(encoding="utf-8"))
        self.assertEqual(rep_mux["status"], "PASS", json.dumps(rep_mux, indent=2))
        self.assertTrue(rep_mux["invariants"]["start_time_zero_ok"])
        self.assertLessEqual(abs(float(rep_mux["video_stream"]["start_time_sec"])), 0.005)
        self.assertLessEqual(abs(float(rep_mux["audio_stream"]["start_time_sec"])), 0.005)
        self.assertTrue(rep_mux["invariants"]["duration_sync_tolerance_033s"])
        self.assertTrue(rep_mux["invariants"]["content_sanity_ok"])
        self.assertFalse(rep_mux["content_sanity"]["frozen_video_detected"])
        self.assertTrue(rep_mux["stream_parity"]["marathon_concat_compatible"])


if __name__ == "__main__":
    unittest.main()
