#!/usr/bin/env python3
"""
tests/test_emotion_prosody_pacing.py
====================================
Unit & Real GPU Verification Suite for:
  1. `PhonemeForcedAligner` (`WAV2VEC2_ASR_BASE_960H` CTC Viterbi trellis + 10ms consonant onset/offset guard)
  2. `NeuralSpeechEmotionAnalyzer` (`superb/wav2vec2-base-superb-er` + F0 tremor / pause prosody)
  3. `AdversarialAuditService` Gate 3 `emotionHold` witness window ceiling (`<= 4.85s` vs `<= 4.05s`)
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path
import unittest

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_ROOT = REPO_ROOT / "Forensic_Files_iOS27_App"


def _load_emotion_module():
    mod_path = REPO_ROOT / "core" / "services" / "emotion_prosody_pacing.py"
    spec = importlib.util.spec_from_file_location("emotion_prosody_pacing_root", mod_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["emotion_prosody_pacing_root"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestEmotionProsodyPacing(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ep_mod = _load_emotion_module()
        cls.aligner = cls.ep_mod.PhonemeForcedAligner()
        cls.emotion_analyzer = cls.ep_mod.NeuralSpeechEmotionAnalyzer()

    def test_01_cuda_gpu_and_wav2vec2_ctc_aligner_live(self) -> None:
        """Verifies CUDA GPU execution and real S13E01 witness phoneme alignment with 0 mid-word splits."""
        self.assertTrue(torch.cuda.is_available(), "CUDA GPU must be active on RTX 2060")
        self.assertTrue(self.aligner.device.startswith("cuda"))
        self.assertIn("wav2vec2_base_960h", self.aligner.backend)

        # Load real 4.5s speech slice around Gene Sundeen's grief testimony in S13E01 (~195.5s-200.5s)
        import soundfile as sf

        wav_path = REPO_ROOT / "episodes" / "S13E01" / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav"
        self.assertTrue(wav_path.is_file())
        info = sf.info(str(wav_path))
        sr = info.samplerate
        s_frame = int(195.0 * sr)
        n_frames = int(6.0 * sr)
        clip, _ = sf.read(str(wav_path), start=s_frame, frames=n_frames, dtype="float32", always_2d=False)
        mono_16k = self.ep_mod._to_mono_16k(clip, sr)

        # Shift word timestamps relative to the 195.0s slice start (`0.0..6.0s`)
        mock_words = [
            {"word": "She", "start": 1.32, "end": 1.58},
            {"word": "was", "start": 1.58, "end": 1.84},
            {"word": "my", "start": 1.84, "end": 2.12},
            {"word": "love.", "start": 2.12, "end": 2.68},
            {"word": "And", "start": 2.88, "end": 3.12},
            {"word": "she", "start": 3.12, "end": 3.36},
            {"word": "was", "start": 3.36, "end": 3.62},
            {"word": "my", "start": 3.62, "end": 3.88},
            {"word": "life.", "start": 3.88, "end": 4.56},
        ]
        aligned = self.aligner.align_words_in_window(mono_16k, mock_words, 0.8, 5.2)
        self.assertEqual(len(aligned), len(mock_words))
        for i, aw in enumerate(aligned):
            self.assertLess(aw.phoneme_start, aw.phoneme_end)
            if i > 0:
                self.assertGreaterEqual(aw.phoneme_start, aligned[i - 1].phoneme_end - 1e-4)

        snapped = self.ep_mod.snap_phoneme_word_safe_frame(2.76, mock_words, aligned, direction="nearest")
        self.assertFalse(self.ep_mod._is_word_split_any(snapped, mock_words, aligned))

    def test_02_neural_speech_emotion_and_prosody_differentiation(self) -> None:
        """Verifies neural `wav2vec2-base-superb-er` + F0 tremor prosody differentiates expressive grief vs flat tone."""
        sr = 16000
        t = np.linspace(0.0, 3.0, 3 * sr, endpoint=False, dtype=np.float32)

        # Steady flat procedural tone (zero tremor, zero hesitation pauses, flat pitch)
        flat_sig = (0.18 * np.sin(2.0 * np.pi * 145.0 * t)).astype(np.float32)
        flat_pros = self.ep_mod.compute_acoustic_prosody_features(flat_sig, sr=sr)

        # Tremulous, choked-up grief contour (downward pitch slope + 6Hz vocal tremor + hesitation pauses)
        f0_inst = 215.0 - 18.0 * t + 11.5 * np.sin(2.0 * np.pi * 6.2 * t)
        phase = 2.0 * np.pi * np.cumsum(f0_inst) / float(sr)
        grief_sig = (0.28 * np.sin(phase) + 0.10 * np.sin(2.0 * phase)).astype(np.float32)
        # Insert choked-up hesitation pauses
        grief_sig[int(0.85 * sr) : int(1.22 * sr)] *= 0.02
        grief_sig[int(1.95 * sr) : int(2.25 * sr)] *= 0.02
        grief_pros = self.ep_mod.compute_acoustic_prosody_features(grief_sig, sr=sr)

        self.assertGreater(grief_pros["prosody_affect_score"], flat_pros["prosody_affect_score"] + 0.25)
        self.assertGreater(grief_pros["pause_hesitation_ratio"], 0.15)

        emo_out = self.emotion_analyzer.score_witness_segment(
            grief_sig,
            speaker_role="LAY_WITNESS",
            transcript_excerpt="She was my love. And she was my life.",
        )
        self.assertIn("emotion_score", emo_out)
        self.assertIn("neural_probabilities", emo_out)
        self.assertTrue(0.0 <= emo_out["emotion_score"] <= 1.0)

    def test_03_gate3_emotion_hold_allows_up_to_485s_while_rejecting_unflagged_long_gap(self) -> None:
        """Verifies AdversarialAuditService Gate 3 honors `emotionHold: True` (`<= 4.85s`) and rejects unflagged `4.45s`."""
        if str(APP_ROOT) not in sys.path:
            sys.path.insert(0, str(APP_ROOT))
        from core.services.adversarial_audit_service import AdversarialAuditService

        auditor = AdversarialAuditService()
        base_tl = {
            "compositionId": "ForensicFiles-S99E09",
            "durationSec": 300.0,
            "mainTrack": {
                "videoSrc": "media/episodes/S13E01/video_xuat/Forensic_Files_S13E01_TrackV1_Synced.mp4",
                "audioSrc": "media/episodes/S13E01/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav",
                "scale": 1.0,
                "transX": 0.0,
                "transY": 0.0,
                "volume": 1.0,
            },
            "overlays": [
                {"slot": 1, "id": "s1", "startSec": 0.0, "endSec": 4.0, "type": "VIDEO", "src": "a.mp4", "transitionFrames": 4, "trackIndex": 2},
                {"slot": 2, "id": "s2", "startSec": 4.0, "endSec": 8.0, "type": "VIDEO", "src": "b.mp4", "transitionFrames": 4, "trackIndex": 2},
                {"slot": 3, "id": "s3", "startSec": 8.0, "endSec": 12.0, "type": "VIDEO", "src": "c.mp4", "transitionFrames": 4, "trackIndex": 2},
                {"slot": 4, "id": "s4", "startSec": 12.0, "endSec": 16.0, "type": "VIDEO", "src": "d.mp4", "transitionFrames": 4, "trackIndex": 2},
                {"slot": 5, "id": "s5", "startSec": 16.0, "endSec": 20.0, "type": "VIDEO", "src": "e.mp4", "transitionFrames": 4, "trackIndex": 2},
                {"slot": 6, "id": "s6", "startSec": 20.0, "endSec": 160.0, "type": "IMAGE", "src": "p1.jpg", "kenBurns": "zoom-in", "transitionFrames": 0, "trackIndex": 3},
                # 4.40s witness gap [160.0 .. 164.40]
                {"slot": 7, "id": "s7", "startSec": 164.40, "endSec": 180.0, "type": "VIDEO", "src": "v1.mp4", "transitionFrames": 0, "trackIndex": 4},
                {"slot": 8, "id": "s8", "startSec": 182.5, "endSec": 195.0, "type": "VIDEO", "src": "v2.mp4", "transitionFrames": 0, "trackIndex": 4},
                {"slot": 9, "id": "s9", "startSec": 197.5, "endSec": 210.0, "type": "VIDEO", "src": "v3.mp4", "transitionFrames": 0, "trackIndex": 4},
                {"slot": 10, "id": "s10", "startSec": 212.5, "endSec": 225.0, "type": "VIDEO", "src": "v4.mp4", "transitionFrames": 0, "trackIndex": 4},
                {"slot": 11, "id": "s11", "startSec": 227.5, "endSec": 300.0, "type": "VIDEO", "src": "v5.mp4", "transitionFrames": 0, "trackIndex": 4},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            rep_unflagged = auditor.audit_draft(episode_id="S99E09", engine="remotion", remotion_timeline=base_tl, output_dir=td)
            self.assertEqual(rep_unflagged["gate_verdicts"]["gate_3_pacing_and_timeline"]["status"], "FAIL")

            # Flagging the bounding overlay `emotionHold: True` makes the 4.40s emotional hold PASS Gate 3!
            flagged_tl = {**base_tl, "overlays": [dict(o) for o in base_tl["overlays"]]}
            flagged_tl["overlays"][6]["emotionHold"] = True
            rep_flagged = auditor.audit_draft(episode_id="S99E09", engine="remotion", remotion_timeline=flagged_tl, output_dir=td)
            self.assertEqual(rep_flagged["gate_verdicts"]["gate_3_pacing_and_timeline"]["status"], "PASS")

    def test_04_s13e01_converged_timeline_and_cli_wiring(self) -> None:
        """Verifies S13E01 converged timeline, witness_index.json, overlay_manifest.json, and CLI subcommand wiring."""
        import json

        tl_fp = REPO_ROOT / "Remotion_Studio" / "public" / "timelines" / "s13e01.json"
        wi_fp = REPO_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "witness_index.json"
        om_fp = REPO_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "overlay_manifest.json"
        self.assertTrue(tl_fp.is_file())
        self.assertTrue(wi_fp.is_file())
        self.assertTrue(om_fp.is_file())

        tl = json.loads(tl_fp.read_text(encoding="utf-8"))
        wi = json.loads(wi_fp.read_text(encoding="utf-8"))
        om = json.loads(om_fp.read_text(encoding="utf-8"))

        self.assertEqual(len(wi.get("witness_windows", [])), 34)
        self.assertGreaterEqual(int(wi.get("emotion_hold_windows_count", 0)), 8)
        self.assertGreaterEqual(int(wi.get("expanded_emotion_windows_count", 0)), 5)
        self.assertLessEqual(float(wi.get("max_witness_drought_sec", 999.0)), 72.0)

        self.assertEqual(len(tl.get("witnessWindows", [])), 34)
        self.assertEqual(len(tl.get("overlays", [])), len(om))

        img_ovs = [o for o in tl["overlays"] if o.get("type") == "IMAGE"]
        self.assertEqual(len(img_ovs), 52)
        callouts = [o for o in img_ovs if o.get("evidenceCallout")]
        self.assertGreaterEqual(len(callouts), 6)
        for o in img_ovs:
            self.assertIn("focalOrigin", o)
            self.assertIn("zoomStart", o)
            self.assertIn("zoomEnd", o)
            self.assertIn("panXStart", o)
            self.assertIn("panXEnd", o)
            src_low = str(o.get("src", "")).lower()
            if "/nan_nhan/" in src_low or "/hung_thu/" in src_low:
                self.assertIsNone(o.get("evidenceCallout"))

        self.assertFalse((REPO_ROOT / "Remotion_Studio" / "public" / "media").exists())


if __name__ == "__main__":
    unittest.main()
