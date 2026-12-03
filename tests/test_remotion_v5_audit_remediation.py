#!/usr/bin/env python3
"""
Regression & Remediation Test Suite for the 54-Point Remotion V5 Workflow Audit:
  - Phase 1: V01, V03, V06, V07, V09, V10, V12, V13, V15, V16, V18, V19, V20, V21
  - Phase 2: W01, W02, W05, W07, W08, W11, W12, W14, W15, V17
  - Phase 3: A02, A08, A09, A10, A12, A14, W17
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = REPO_ROOT / "Forensic_Files_iOS27_App"
STUDIO_ROOT = REPO_ROOT / "Remotion_Studio"

for p in (str(REPO_ROOT), str(APP_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from core.adapters.spacy_chunker_adapter import ActionLevelVetoEngine, SpacyEntityChunkerAdapter  # noqa: E402
from core.services.adversarial_audit_service import AdversarialAuditService  # noqa: E402
from scripts.compile_remotion_timeline import validate_timeline_json  # noqa: E402
from scripts.generate_2hour_marathon import validate_stream_parity  # noqa: E402
from scripts.master_episode_audio import restore_uvr5_vocal_warmth  # noqa: E402
from scripts.render_remotion_episode import build_remotion_render_command  # noqa: E402


def _load_suno_dsp_module():
    dsp_path = REPO_ROOT / "core" / "services" / "suno_dsp_remediation.py"
    spec = importlib.util.spec_from_file_location("suno_dsp_remediation_root", dsp_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_v5_cli_module():
    cli_path = (
        REPO_ROOT
        / ".agents"
        / "skills"
        / "forensic-remotion-v5-winning-formula"
        / "scripts"
        / "remotion_v5_winning_formula_cli.py"
    )
    spec = importlib.util.spec_from_file_location("remotion_v5_winning_formula_cli", cli_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestRemotionV5AuditRemediation(unittest.TestCase):
    def test_v15_w02_a14_dynamic_text_layers_zod_schema_and_enabled_filter(self) -> None:
        v5_cli = _load_v5_cli_module()
        s14e06_dossier = {
            "schema_version": "1.0.0",
            "episode_id": "s14e06",
            "case_name": "The Murder of Effie Ratley (State of Florida v. Michael Ratley)",
            "jurisdiction": "Nassau County, Florida (Fourth Judicial Circuit)",
            "date_of_incident": "2007-01-27",
            "victim": {"name": "Effie Ratley", "role": "Victim", "description": "Mother in Bryceville, FL."},
            "suspect": {"name": "Michael Ratley", "role": "Perpetrator", "motive": "Staged intruder break-in."},
            "key_evidence": [
                "Utility knife in pickup truck matching slice cuts on bedroom window screen",
                "December 2006 trailer arson wiring tampering and petroleum accelerant",
                "High-velocity blood spatter contradicting 911 intruder timeline",
            ],
            "investigators": ["Nassau County Sheriff Tommy Seagraves"],
        }
        mock_transcript = [
            {"start": 44.2, "end": 48.0, "text": "Michael called 911 claiming an intruder attacked his wife."},
            {"start": 231.0, "end": 236.0, "text": "Investigators examined blood evidence on the bedroom screen."},
            {"start": 1092.0, "end": 1098.0, "text": "The jury found Michael Ratley guilty and sentenced him to life."},
        ]
        witness_gaps = [(230.0, 236.0)]

        layers = v5_cli._build_dynamic_text_layers_from_dossier(
            "S14E06",
            s14e06_dossier,
            1180.0,
            transcript=mock_transcript,
            witness_gaps=witness_gaps,
        )
        self.assertEqual(len(layers), 12)

        # Every layer must survive `.filter((layer) => layer.enabled)` and carry real dossier entities
        enabled_layers = [l for l in layers if l.get("enabled") is True and l.get("text")]
        self.assertEqual(len(enabled_layers), 12)
        combined_text = json.dumps(layers)
        self.assertIn("EFFIE RATLEY", combined_text)
        self.assertIn("MICHAEL RATLEY", combined_text)
        self.assertIn("NASSAU COUNTY", combined_text)
        self.assertNotIn("CASE VICTIM", combined_text)

        # HUD #01 must have shifted outside witness gap [230.0, 236.0]
        hud1 = next(l for l in layers if l["id"] == "txt_hud_01")
        self.assertFalse(hud1["startSec"] < 236.0 and hud1["endSec"] > 230.0)

        # HUD corners alternate top-right / top-left
        hud_positions = [l["position"] for l in layers if l["stylePreset"] == "forensic-hud"]
        self.assertIn("top-right", hud_positions)
        self.assertIn("top-left", hud_positions)

        # Validate complete timeline object against Remotion_Studio/src/schema.ts via Node + Zod
        sample_tl = {
            "compositionId": "ForensicFiles-S14E06",
            "title": "Forensic Files - S14E06 (Remastered 1080p)",
            "fps": 30,
            "width": 1920,
            "height": 1080,
            "durationSec": 1180.0,
            "timelineFile": "timelines/s14e06.json",
            "mainTrack": {
                "videoSrc": "media/episodes/S14E06/video_xuat/Forensic_Files_S14E06_TrackV1_Synced.mp4",
                "audioSrc": "media/episodes/S14E06/audio/audio_mastered_isolated_vocals.wav",
                "trimBeforeSec": 0.0,
                "part1DurationSec": 1180.0,
                "volume": 1.0,
                "playbackRate": 1.0,
                "scale": 1.0,
                "transX": 0.0,
                "transY": 0.0,
                "rotationDeg": 0.0,
            },
            "overlays": [
                {
                    "slot": 1,
                    "id": "slot-001",
                    "startSec": 0.0,
                    "endSec": 4.0,
                    "type": "IMAGE",
                    "src": "media/episodes/S14E05/nan_nhan/s14e05_case_01.jpg",
                    "kenBurns": "zoom-in",
                    "zoomStart": 1.0,
                    "zoomEnd": 1.06,
                    "panXStart": -12.0,
                    "panXEnd": 12.0,
                    "panYStart": -6.0,
                    "panYEnd": 6.0,
                    "transitionFrames": 4,
                    "trackIndex": 4,
                    "enabled": True,
                }
            ],
            "textLayers": layers,
            "globalEffects": {
                "brightness": 1.0,
                "contrast": 1.0,
                "saturation": 1.0,
                "vignetteIntensity": 0.0,
                "filmGrainIntensity": 0.024,
                "globalZoom": 1.0,
                "globalTiltDeg": 0.0,
                "showDebugHud": False,
            },
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
            json.dump(sample_tl, tf)
            tmp_path = Path(tf.name)
        try:
            self.assertTrue(validate_timeline_json(tmp_path, STUDIO_ROOT))
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_v10_gate1_rejects_zero_byte_and_corrupt_media_assets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            zero_jpg = Path(td) / "zero_byte.jpg"
            zero_jpg.write_bytes(b"")
            corrupt_jpg = Path(td) / "corrupt_header.jpg"
            corrupt_jpg.write_bytes(b"NOT_A_VALID_JPEG_STREAM" * 10)

            tl = {
                "compositionId": "ForensicFiles-S14E99",
                "durationSec": 60.0,
                "mainTrack": {
                    "videoSrc": "media/episodes/S14E99/missing.mp4",
                    "audioSrc": str(corrupt_jpg),
                    "scale": 1.0,
                    "transX": 0.0,
                    "transY": 0.0,
                    "volume": 1.0,
                },
                "overlays": [
                    {
                        "slot": 1,
                        "id": "s1",
                        "startSec": 0.0,
                        "endSec": 4.0,
                        "type": "IMAGE",
                        "src": str(zero_jpg),
                        "kenBurns": "zoom-in",
                        "trackIndex": 3,
                    },
                    {
                        "slot": 2,
                        "id": "s2",
                        "startSec": 4.0,
                        "endSec": 8.0,
                        "type": "IMAGE",
                        "src": str(corrupt_jpg),
                        "kenBurns": "zoom-out",
                        "trackIndex": 3,
                    },
                ],
            }
            auditor = AdversarialAuditService()
            rep = auditor.audit_draft(
                episode_id="S14E99",
                engine="remotion",
                remotion_timeline=tl,
                output_dir=td,
            )
            g1 = rep["gate_verdicts"]["gate_1_provenance"]
            self.assertEqual(g1["status"], "FAIL")
            self.assertGreaterEqual(g1["missing_media_count"], 2)

    def test_v01_v19_render_command_concurrency_and_seamless_aac(self) -> None:
        cmd = build_remotion_render_command(
            "src/index.ts",
            "ForensicFiles-S14E05",
            "episodes/S14E05/video_xuat/Forensic_Files_S14E05_Remotion_NVENC.mp4",
        )
        self.assertIn("--concurrency=2", cmd)
        self.assertIn("--for-seamless-aac-concatenation", cmd)
        self.assertIn("--gl=angle", cmd)
        self.assertIn("--offthreadvideo-video-threads=2", cmd)
        with self.assertRaises(ValueError):
            build_remotion_render_command("src/index.ts", "ForensicFiles-S14E05", "out.mp4", crf=21)

    def test_v07_v20_marathon_stream_parity_rejects_bad_timescale_and_fps(self) -> None:
        good_probe = {
            "path": Path("good.mp4"),
            "width": 1920,
            "height": 1080,
            "fps": 30.0,
            "timescale": 15360,
            "audio_sample_rate": 48000,
            "audio_channels": 2,
        }
        validate_stream_parity([good_probe])

        bad_ts = {**good_probe, "path": Path("bad_ts.mp4"), "timescale": 90000}
        with self.assertRaises(ValueError):
            validate_stream_parity([bad_ts])

        bad_fps = {**good_probe, "path": Path("bad_fps.mp4"), "fps": 29.97}
        with self.assertRaises(ValueError):
            validate_stream_parity([bad_fps])

    def test_v13_v16_typescript_compile_clean(self) -> None:
        tsc_js = STUDIO_ROOT / "node_modules" / "typescript" / "bin" / "tsc"
        res = subprocess.run(
            ["node", str(tsc_js), "--noEmit"],
            cwd=str(STUDIO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=f"TypeScript check failed:\n{res.stdout}\n{res.stderr}")

    def test_w08_w11_idiom_guard_and_veto_engine(self) -> None:
        chunker = SpacyEntityChunkerAdapter()
        res = chunker.extract_atomic_chunks_and_tokens(
            "He was caught in a web of lies and acted in cold blood; there was no smoking gun."
        )
        self.assertNotIn("web", res["atomic_tokens"])
        self.assertNotIn("gun", res["atomic_tokens"])
        self.assertNotIn("blood", res["atomic_tokens"])

        veto = ActionLevelVetoEngine(case_dossier={"case_name": "S14E02 Hear No Evil"})
        eval_res = veto.evaluate_pair(
            "Investigators searched for a smoking gun in the web of lies",
            "close-up-pointing-gun-pistol.mp4",
        )
        self.assertFalse(eval_res["passed"])

    def test_a08_a10_audio_dsp_uvr5_warmth_and_act_seams(self) -> None:
        sr = 48000
        t = np.linspace(0.0, 2.0, 2 * sr, endpoint=False, dtype=np.float32)
        baritone = 0.12 * np.sin(2.0 * np.pi * 180.0 * t) + 0.04 * np.sin(2.0 * np.pi * 7500.0 * t)
        stereo_v = np.stack([baritone, baritone], axis=0).astype(np.float32)
        warmed = restore_uvr5_vocal_warmth(stereo_v, sr=sr)
        self.assertEqual(warmed.shape, stereo_v.shape)
        self.assertTrue(np.all(np.isfinite(warmed)))
        # Energy in baritone-dominant test signal increases gently (+body warmth)
        self.assertGreater(float(np.sqrt(np.mean(warmed ** 2))), float(np.sqrt(np.mean(stereo_v ** 2))))

        suno_dsp = _load_suno_dsp_module()
        cue = np.stack([0.08 * np.sin(2.0 * np.pi * 110.0 * t), 0.08 * np.sin(2.0 * np.pi * 110.0 * t)], axis=0)
        stream = suno_dsp.build_4act_suno_stream_varied([cue, cue * 0.9, cue * 1.1, cue], total_samples=6 * sr, sr=sr)
        self.assertEqual(stream.shape, (2, 6 * sr))
        self.assertTrue(np.all(np.isfinite(stream)))

    def test_v2_audio_deesser_zero_sibilant_flatlines_and_speech_protection(self) -> None:
        from scripts.master_episode_audio import declick_audio_transients

        sr = 48000
        t = np.linspace(0.0, 1.0, sr, endpoint=False, dtype=np.float32)
        # Hot 7.5 kHz speech sibilant burst where raw |dx| ~ 0.24 > 0.175
        env_sib = np.exp(-0.5 * ((t - 0.5) / 0.045) ** 2).astype(np.float32)
        sib_sig = 0.08 * np.sin(2.0 * np.pi * 210.0 * t) + 0.26 * env_sib * np.sin(2.0 * np.pi * 7500.0 * t)
        stereo_sib = np.stack([sib_sig, sib_sig], axis=0).astype(np.float32)

        cleaned = declick_audio_transients(stereo_sib, max_delta=0.175, sr=sr)
        mono_c = np.mean(cleaned, axis=0)
        self.assertLessEqual(float(np.max(np.abs(np.diff(mono_c)))), 0.175)

        # Must produce ZERO straight-line linear bridges (>= 5 samples with d^2 x == 0)
        d1 = np.abs(np.diff(mono_c))
        d2 = np.abs(np.diff(mono_c, n=2))
        flat = (d2 < 1e-6) & (d1[:-1] > 0.008)
        padded = np.concatenate([[False], flat, [False]])
        edges = np.diff(padded.astype(np.int8))
        bridges = int(np.sum((np.where(edges == -1)[0] - np.where(edges == 1)[0]) >= 5))
        self.assertEqual(bridges, 0)

        # Whisper word interval protection inside apply_vocal_vad_gate
        suno_dsp = _load_suno_dsp_module()
        quiet_onset = np.zeros((2, sr), dtype=np.float32)
        quiet_onset[:, int(0.30 * sr) : int(0.65 * sr)] = 0.004 * np.sin(
            2.0 * np.pi * 240.0 * t[int(0.30 * sr) : int(0.65 * sr)]
        )
        bg = np.full((2, sr), 0.0002, dtype=np.float32)
        gated = suno_dsp.apply_vocal_vad_gate(quiet_onset, bg, sr=sr, speech_intervals=[(0.30, 0.65)])
        in_word_ratio = float(
            np.sqrt(np.mean(gated[:, int(0.32 * sr) : int(0.62 * sr)] ** 2))
            / (np.sqrt(np.mean(quiet_onset[:, int(0.32 * sr) : int(0.62 * sr)] ** 2)) + 1e-12)
        )
        self.assertGreaterEqual(in_word_ratio, 0.95)

    def test_prerender_draft_abutting_word_snapper_drought_and_fast_s14e05_draft(self) -> None:
        v5_cli = _load_v5_cli_module()

        # 1. Abutting Faster-Whisper words (0.00s silence gap at t=42.32s) snap cleanly without mid-word split
        abutting_tr = [
            {
                "start": 41.80,
                "end": 43.20,
                "words": [
                    {"word": "crime.", "start": 41.80, "end": 42.32},
                    {"word": "When", "start": 42.32, "end": 42.72},
                    {"word": "police", "start": 42.72, "end": 43.20},
                ],
            }
        ]
        snapped = v5_cli._snap_word_safe_cut(42.33, abutting_tr, direction="nearest")
        self.assertAlmostEqual(snapped, 42.333, places=3)
        for w in abutting_tr[0]["words"]:
            self.assertFalse(v5_cli.is_mid_word_split(snapped, w["start"], w["end"]))

        # True interior cut (e.g. 42.52 inside [42.32, 42.72]) MUST be flagged as mid-word split
        self.assertTrue(v5_cli.is_mid_word_split(42.52, 42.32, 42.72))

        # 2. Exact covered-drought formula (prev_gap_end -> next_gap_start, NOT midpoint-to-midpoint)
        gaps = [(40.0, 43.0), (110.0, 113.0), (200.0, 203.0)]
        dm = v5_cli.compute_witness_drought_metrics(gaps, duration_sec=300.0)
        # Span from 113.0 -> 200.0 is 87.0s; trailing 203.0 -> 265.0 is 62.0s; leading 20.0 -> 40.0 is 20.0s
        self.assertEqual(dm["max_witness_drought_sec"], 87.0)
        self.assertEqual(dm["worst_drought_interval"], [113.0, 200.0])

        # New episodes enforce stage2 >= 2, stage3 >= 18, max_drought <= 95.0s
        ok_sparse, reasons = v5_cli.check_witness_density_and_drought("S13E01", dm)
        self.assertFalse(ok_sparse)
        self.assertTrue(any("stage3_witness_gaps" in r for r in reasons))

        # 3. End-to-end Zero-GPU Pre-Render Draft on S14E05 into temp dir (< 6.0s, 0% public/media bloat)
        with tempfile.TemporaryDirectory() as td:
            manifest = v5_cli.build_prerender_draft("S14E05", output_dir=Path(td))
            self.assertTrue(manifest["witness_gate_passed"], msg=f"Failures: {manifest.get('gate_failures')}")
            self.assertLess(manifest["elapsed_sec"], 8.0)
            self.assertEqual(manifest["witness_gaps_total"], 17)
            self.assertEqual(manifest["verified_face_gaps"], 17)
            for key in ("draft_player_html", "witness_cutaway_proof_jpg", "storyboard_proof_jpg", "manifest_json"):
                p = Path(manifest["artifacts"][key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, msg=f"Missing artifact: {p}")
            html_txt = Path(manifest["artifacts"]["draft_player_html"]).read_text(encoding="utf-8")
            self.assertIn("X-Ray Track V1", html_txt)
            self.assertIn("GT Witness Audit", html_txt)
            self.assertIn(manifest["approval_token"], html_txt)
            self.assertFalse((STUDIO_ROOT / "public" / "media").exists())

    def test_round9_evidence_callout_emotion_hold_waveform_and_live_trim_api(self) -> None:
        import urllib.request
        import wave

        v5_cli = _load_v5_cli_module()
        draft_eng_path = (
            REPO_ROOT
            / ".agents"
            / "skills"
            / "forensic-remotion-v5-winning-formula"
            / "scripts"
            / "prerender_draft_engine.py"
        )
        spec = importlib.util.spec_from_file_location("prerender_draft_engine_r9", draft_eng_path)
        assert spec and spec.loader
        draft_eng = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(draft_eng)

        # 1. Zod Schema Validation for Round 9 `evidenceCallout`, `emotionHold`, `witnessWindows`, and camera pan/zoom
        s14_path = STUDIO_ROOT / "public" / "timelines" / "s14e05.json"
        tl_sample = json.loads(s14_path.read_text(encoding="utf-8"))
        img_slot = next(o for o in tl_sample["overlays"] if o.get("type") == "IMAGE")
        img_slot["evidenceCallout"] = {
            "cx": 0.62,
            "cy": 0.48,
            "w": 0.24,
            "h": 0.20,
            "label": "BLOOD STAIN PATTERN",
            "confidence": 0.84,
        }
        img_slot["emotionHold"] = False
        img_slot["focalOrigin"] = "62% 48%"
        img_slot["zoomStart"] = 1.02
        img_slot["zoomEnd"] = 1.09
        img_slot["panXStart"] = 14.0
        img_slot["panXEnd"] = -18.0
        img_slot["panYStart"] = 8.0
        img_slot["panYEnd"] = -10.0
        tl_sample["witnessWindows"] = [
            {
                "id": "W01",
                "startSec": 85.0,
                "endSec": 89.5,
                "emotionHold": True,
                "emotionScore": 0.82,
                "emotionLabel": "grief",
                "speaker": "Witness",
            }
        ]
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tl_sample_file = td_path / "tl_sample_r9.json"
            tl_sample_file.write_text(json.dumps(tl_sample), encoding="utf-8")
            self.assertTrue(validate_timeline_json(tl_sample_file, STUDIO_ROOT))

            # 2. Fast Strided WAV Waveform Extractor (2,400 bins on 16/24-bit PCM WAV)
            wav_p = td_path / "synth_24bit.wav"
            sr = 48000
            n_frames = sr * 4
            t = np.linspace(0.0, 4.0, n_frames, endpoint=False, dtype=np.float32)
            env = np.where((t >= 1.0) & (t <= 3.0), 0.75, 0.08).astype(np.float32)
            pcm16 = np.clip(env * np.sin(2.0 * np.pi * 220.0 * t) * 32767.0, -32768, 32767).astype("<i2")
            stereo16 = np.column_stack([pcm16, pcm16])
            with wave.open(str(wav_p), "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(stereo16.tobytes())

            peaks = draft_eng.compute_wav_waveform_peaks(wav_p, bins=2400)
            self.assertEqual(len(peaks), 2400)
            self.assertGreater(max(peaks[700:1700]), 0.65)
            self.assertLess(max(peaks[:400]), 0.15)

            # 3. `emotionHold` witness window (4.40s <= 4.85s) passes `build_prerender_draft` & emits Round 9 UI controls
            custom_tl = json.loads(s14_path.read_text(encoding="utf-8"))
            # Widen the first open witness gap slightly to ~4.40s and mark it `emotionHold: True` via `witnessWindows`
            base_gaps = draft_eng.extract_open_v1_gaps(custom_tl["overlays"], min_gap_sec=0.5)
            g0_s, g0_e = base_gaps[0]
            target_e = round(g0_s + 4.40, 3)
            for ov in custom_tl["overlays"]:
                if ov.get("enabled", True) and ov["startSec"] < target_e and ov["endSec"] > g0_s:
                    if ov["endSec"] - target_e >= 0.8:
                        ov["startSec"] = target_e
            first_img = next(
                o
                for o in custom_tl["overlays"]
                if o.get("type") == "IMAGE"
                and "/nan_nhan/" not in str(o.get("src", ""))
                and "/hung_thu/" not in str(o.get("src", ""))
            )
            first_img["evidenceCallout"] = {
                "cx": 0.55,
                "cy": 0.52,
                "w": 0.22,
                "h": 0.20,
                "label": "EXHIBIT A",
                "confidence": 0.91,
            }
            custom_tl["witnessWindows"] = [
                {
                    "id": "W01",
                    "startSec": g0_s,
                    "endSec": target_e,
                    "emotionHold": True,
                    "emotionScore": 0.88,
                    "emotionLabel": "sad",
                }
            ]
            custom_tl_file = td_path / "s14e05_r9_custom.json"
            custom_tl_file.write_text(json.dumps(custom_tl), encoding="utf-8")

            r9_manifest = v5_cli.build_prerender_draft(
                "S14E05", output_dir=td_path / "draft_out", timeline_path=custom_tl_file
            )
            self.assertTrue(r9_manifest["witness_gaps"][0]["emotionHold"])
            self.assertTrue(r9_manifest["witness_gaps"][0]["durationOk"])
            self.assertNotIn("witness_duration_out_of_bounds=1", r9_manifest["gate_failures"])
            self.assertGreaterEqual(r9_manifest["emotion_hold_witness_gaps"], 1)
            self.assertGreaterEqual(r9_manifest["evidence_callout_slots"], 1)
            self.assertEqual(r9_manifest["waveform_bins"], 2400)
            r9_html = Path(r9_manifest["artifacts"]["draft_player_html"]).read_text(encoding="utf-8")
            for needle in (
                'id="waveformCanvas"',
                'id="copyApproveBtn"',
                'id="refreshTokenBtn"',
                "trim-handle",
                "renderEvidenceReticle",
            ):
                self.assertIn(needle, r9_html)

            # Without `emotionHold`, the exact same 4.40s witness gap MUST fail the 4.05s ceiling (`durationOk == False`)
            custom_tl["witnessWindows"] = []
            custom_tl_file_no_emo = td_path / "s14e05_r9_no_emo.json"
            custom_tl_file_no_emo.write_text(json.dumps(custom_tl), encoding="utf-8")
            no_emo_manifest = v5_cli.build_prerender_draft(
                "S14E05", output_dir=td_path / "draft_no_emo", timeline_path=custom_tl_file_no_emo
            )
            self.assertFalse(no_emo_manifest["witness_gaps"][0]["durationOk"])
            self.assertFalse(no_emo_manifest["witness_gate_passed"])
            self.assertTrue(any("witness_duration_out_of_bounds=" in f for f in no_emo_manifest["gate_failures"]))

        # 4. Live `:3123` `/waveform` & `/trim-edge` integration test on `replica_360s.json` (restored byte-for-byte!)
        with urllib.request.urlopen(
            "http://127.0.0.1:3123/api/timelines/ForensicFiles-S14E05/waveform?bins=2400", timeout=5
        ) as resp:
            wf_json = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(wf_json["bins"], 2400)
        self.assertEqual(len(wf_json["peaks"]), 2400)

        replica_path = STUDIO_ROOT / "public" / "timelines" / "replica_360s.json"
        orig_replica_bytes = replica_path.read_bytes()
        try:
            rep_data = json.loads(orig_replica_bytes.decode("utf-8"))
            target_ov = next(
                o for o in rep_data["overlays"] if o.get("enabled", True) and o.get("type") == "IMAGE"
            )
            new_end = round(float(target_ov["endSec"]) - 0.20, 3)
            req = urllib.request.Request(
                "http://127.0.0.1:3123/api/timelines/ForensicFiles-Replica-360s/trim-edge",
                data=json.dumps(
                    {
                        "targetType": "overlay",
                        "idOrIndex": target_ov["slot"],
                        "edge": "end",
                        "newTimeSec": new_end,
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as tr_resp:
                tr_json = json.loads(tr_resp.read().decode("utf-8"))
            self.assertEqual(tr_json["status"], "trimmed")
            snapped_expected = round(round(new_end * 30.0) / 30.0, 3)
            self.assertAlmostEqual(float(tr_json["updatedSlot"]["endSec"]), snapped_expected, places=2)
        finally:
            replica_path.write_bytes(orig_replica_bytes)

    def test_wave2_v6_depth_parallax_micro_transitions_kinetic_huds_and_broll_swap_api(self) -> None:
        import urllib.error
        import urllib.request

        v5_cli = _load_v5_cli_module()
        s14_path = STUDIO_ROOT / "public" / "timelines" / "s14e05.json"
        tl_v6 = json.loads(s14_path.read_text(encoding="utf-8"))

        img_overlays = [
            o
            for o in tl_v6["overlays"]
            if o.get("enabled", True)
            and o.get("type") == "IMAGE"
            and "/nan_nhan/" not in str(o.get("src", ""))
            and "/hung_thu/" not in str(o.get("src", ""))
        ]
        self.assertGreaterEqual(len(img_overlays), 3)

        # Configure V6 Dual-Plane Depth Parallax + Reticle Plane + ColorGrade (brightness >= 1.0) + Micro-Transitions
        img_overlays[0]["depthMapSrc"] = img_overlays[0]["src"]
        img_overlays[0]["parallaxIntensity"] = 0.30
        img_overlays[0]["enableMicroDof"] = True
        img_overlays[0]["reticlePlane"] = "foreground"
        img_overlays[0]["transitionPreset"] = "evidence-flashbulb"
        img_overlays[0]["transitionDurationFrames"] = 6
        img_overlays[0]["colorGrade"] = {
            "brightness": 1.02,
            "contrast": 1.04,
            "saturate": 0.96,
            "sepia": 0.03,
            "hueRotateDeg": -2.0,
            "cctPreset": "neutral",
        }
        img_overlays[0]["evidenceCallout"] = {
            "cx": 0.54,
            "cy": 0.49,
            "w": 0.24,
            "h": 0.20,
            "label": "TRACE FIBER EXHIBIT",
            "confidence": 0.89,
        }
        img_overlays[1]["transitionPreset"] = "crime-shutter"
        img_overlays[1]["transitionDurationFrames"] = 5
        img_overlays[2]["transitionPreset"] = "act-optical-dissolve"
        img_overlays[2]["transitionDurationFrames"] = 10

        tl_v6["narrativeTensionCurve"] = [round(0.25 + 0.55 * (i / 599.0), 4) for i in range(600)]
        tl_v6["witnessWindows"] = [
            {
                "id": "W01",
                "startSec": 85.0,
                "endSec": 88.2,
                "emotionHold": False,
                "emotionScore": 0.42,
                "speaker": "Forensic Examiner",
                "hasBakedChyron": False,
                "witnessName": "DR. HENRY LEE",
                "witnessRole": "Forensic Criminalist",
            }
        ]
        tl_v6["textLayers"].extend(
            [
                {
                    "id": "v6_act_stamp_1",
                    "text": "THE DISAPPEARANCE",
                    "subtext": "ACT I — INITIAL INVESTIGATION",
                    "badge": "ACT 01 // DOSSIER",
                    "actNumber": 1,
                    "actProgress": 0.25,
                    "startSec": 26.0,
                    "endSec": 31.0,
                    "position": "top-left",
                    "stylePreset": "act-chapter-stamp",
                    "color": "#FFFFFF",
                    "backgroundColor": "rgba(8, 13, 23, 0.90)",
                    "fontSize": 32,
                    "opacity": 1.0,
                    "enabled": True,
                },
                {
                    "id": "v6_chain_1",
                    "text": "LATENT PRINT LIFT #A-14",
                    "badge": "CHAIN OF CUSTODY",
                    "lines": ["COLLECTED -> SEALED", "AFIS VERIFIED"],
                    "startSec": 195.0,
                    "endSec": 200.0,
                    "position": "top-right",
                    "stylePreset": "evidence-chain-badge",
                    "color": "#FFFFFF",
                    "backgroundColor": "rgba(6, 18, 24, 0.90)",
                    "fontSize": 28,
                    "opacity": 1.0,
                    "enabled": True,
                },
                {
                    "id": "v6_chyron_1",
                    "text": "DR. HENRY LEE",
                    "subtext": "Forensic Criminalist",
                    "badge": "WITNESS TESTIMONY",
                    "ocrVerifiedClean": True,
                    "startSec": 85.2,
                    "endSec": 88.0,
                    "position": "bottom-left",
                    "stylePreset": "witness-chyron",
                    "color": "#FFFFFF",
                    "backgroundColor": "rgba(8, 15, 28, 0.92)",
                    "fontSize": 30,
                    "opacity": 1.0,
                    "enabled": True,
                },
            ]
        )

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tl_v6_file = td_path / "s14e05_v6.json"
            tl_v6_file.write_text(json.dumps(tl_v6), encoding="utf-8")
            self.assertTrue(validate_timeline_json(tl_v6_file, STUDIO_ROOT))

            # Brightness < 1.0 MUST be rejected by ColorGradeSchema (100% Original Brightness Invariant)
            tl_dark = json.loads(json.dumps(tl_v6))
            tl_dark["overlays"][0]["colorGrade"] = {"brightness": 0.85}
            tl_dark_file = td_path / "s14e05_v6_dark_illegal.json"
            tl_dark_file.write_text(json.dumps(tl_dark), encoding="utf-8")
            self.assertFalse(validate_timeline_json(tl_dark_file, STUDIO_ROOT))

            # Build Zero-GPU V6 Pre-Render Draft into isolated temp dir
            v6_manifest = v5_cli.build_prerender_draft(
                "S14E05", output_dir=td_path / "v6_draft", timeline_path=tl_v6_file
            )
            self.assertEqual(v6_manifest["schema_version"], "1.2.0")
            self.assertEqual(v6_manifest["depth_parallax_slots"], 1)
            self.assertEqual(v6_manifest["micro_transition_slots"], 3)
            self.assertEqual(v6_manifest["narrative_tension_bins"], 600)

            draft_html_path = Path(v6_manifest["artifacts"]["draft_player_html"])
            v6_html = draft_html_path.read_text(encoding="utf-8")
            for needle in (
                'id="tensionToggleBtn"',
                'id="brollPickerModal"',
                "openBrollPicker",
                "fg-depth-plane",
                "act-chapter-stamp",
                "evidence-chain-badge",
                "witness-chyron",
                "narrativeTensionCurve",
            ):
                self.assertIn(needle, v6_html)

            # Verify zero runtime JS syntax/page errors in headless Chromium
            chrome_exe = (
                STUDIO_ROOT
                / "node_modules"
                / ".remotion"
                / "chrome-headless-shell"
                / "win64"
                / "chrome-headless-shell-win64"
                / "chrome-headless-shell.exe"
            )
            if chrome_exe.is_file():
                from playwright.sync_api import sync_playwright

                page_errors: list[str] = []
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=str(chrome_exe), headless=True)
                    page = browser.new_page(viewport={"width": 1600, "height": 960})
                    page.on("pageerror", lambda err: page_errors.append(str(err)))
                    page.goto(draft_html_path.as_uri(), wait_until="domcontentloaded")
                    page.wait_for_timeout(250)
                    page.locator("#tensionToggleBtn").click()
                    page.locator("#tensionToggleBtn").click()
                    # At default 1.0x Fit (.zoom-compact), 1-click on .clip-seg.t4 MUST open #brollPickerModal directly
                    page.locator(".clip-seg.t4").first.click()
                    modal_disp = page.locator("#brollPickerModal").evaluate("el => getComputedStyle(el).display")
                    self.assertEqual(modal_disp, "flex")
                    page.keyboard.press("Escape")
                    modal_disp_after = page.locator("#brollPickerModal").evaluate("el => getComputedStyle(el).display")
                    self.assertEqual(modal_disp_after, "none")
                    browser.close()
                self.assertEqual(page_errors, [], msg=f"Draft HTML threw JS errors: {page_errors}")

        # Live `:3123` `/slot-alternatives` + `/swap-slot` + duplicate/Gate-5 guards on `replica_360s.json`
        replica_path = STUDIO_ROOT / "public" / "timelines" / "replica_360s.json"
        orig_replica_bytes = replica_path.read_bytes()
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:3123/api/timelines/ForensicFiles-Replica-360s/slot-alternatives?slot=26&limit=6",
                timeout=5,
            ) as alt_resp:
                alt_json = json.loads(alt_resp.read().decode("utf-8"))
            self.assertEqual(alt_json["slot"], 26)
            self.assertGreaterEqual(len(alt_json["alternatives"]), 1)
            candidate = next(c for c in alt_json["alternatives"] if not c.get("inUseOnTimeline"))

            swap_req = urllib.request.Request(
                "http://127.0.0.1:3123/api/timelines/ForensicFiles-Replica-360s/swap-slot",
                data=json.dumps({"slotOrId": 26, "newSrc": candidate["src"], "trimBeforeSec": 0.0}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(swap_req, timeout=5) as sw_resp:
                sw_json = json.loads(sw_resp.read().decode("utf-8"))
            self.assertEqual(sw_json["status"], "swapped")
            self.assertEqual(sw_json["updatedSlot"]["src"], candidate["src"])

            # Attempting to reuse the exact same clip on another slot (slot 24) MUST be rejected with HTTP 400
            dup_req = urllib.request.Request(
                "http://127.0.0.1:3123/api/timelines/ForensicFiles-Replica-360s/swap-slot",
                data=json.dumps({"slotOrId": 24, "newSrc": candidate["src"], "trimBeforeSec": 0.0}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as dup_ctx:
                urllib.request.urlopen(dup_req, timeout=5)
            self.assertEqual(dup_ctx.exception.code, 400)
        finally:
            replica_path.write_bytes(orig_replica_bytes)


if __name__ == "__main__":
    unittest.main()
