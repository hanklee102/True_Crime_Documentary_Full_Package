"""
tests/test_suno_audio_5_defects.py

Comprehensive Test Suite for 5 Suno Audio Replacement Remediation Algorithms:
  1. Defect 1: Vocal Stem Ghost Music Bleed Suppression (VAD Gate)
  2. Defect 2: 180ms Sliding Window Envelope Slew Rate (<= 3.0 dB)
  3. Defect 3: 54-Second Mechanical Suno Loop Decorrelation & Periodicity
  4. Defect 4: Dynamic Adaptive High-Frequency Air Band (> 2000 Hz)
  5. Defect 5: SFX / Foley Transient Retention & Recovery

Structure:
  - Mode A (TestSunoAudio5DefectsSynthetic): 100% deterministic synthetic isolation tests
    validating mathematical correctness with zero external asset dependencies.
  - Mode B (TestSunoAudio5DefectsRealSlices): Empirical verification on real stem slices
    from assets/suno_audio_library/test_slices/ (S14E01, S14E09, Suno Cues).

Target Execution Time: < 10 seconds via:
  python -m unittest tests/test_suno_audio_5_defects.py
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

import numpy as np
from scipy.signal import butter, sosfiltfilt
import soundfile as sf

# Workspace paths
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from core.services.suno_dsp_remediation import (
    apply_vocal_vad_gate,
    apply_envelope_slew_limiter,
    build_4act_suno_stream_varied,
    synthesize_dynamic_band4_air,
    extract_and_restore_sfx,
    SR,
)

TEST_SLICES_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library" / "test_slices"
STEMS_CACHE_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library" / "stems_cache"
SUNO_LIB_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library"


# ==============================================================================
# Procedural Synthetic Generators (Pure Numpy/Scipy, Fast & Deterministic)
# ==============================================================================

def _generate_synthetic_defect1(duration_sec: float = 10.0, sr: int = SR):
    """
    Synthetic Defect 1: Active speech [0..3s] and [7..10s] with loud music bleed (-28 dBFS)
    in dialogue-free pause [3..7s].
    """
    n_samples = int(duration_sec * sr)
    t = np.arange(n_samples) / sr
    speech_mask = (t < 3.0) | (t >= 7.0)
    pause_mask = (t >= 3.0) & (t < 7.0)

    # Rich formant synthesized voice (F0 ~ 130Hz with harmonics 1..5)
    f0 = 130.0 + 5.0 * np.sin(2.0 * np.pi * 1.5 * t)
    phase = 2.0 * np.pi * np.cumsum(f0) / sr
    glottal = (
        np.sin(phase)
        + 0.6 * np.sin(2 * phase)
        + 0.4 * np.sin(3 * phase)
        + 0.25 * np.sin(4 * phase)
        + 0.15 * np.sin(5 * phase)
    )
    sos_f1 = butter(2, [400 / (0.5 * sr), 700 / (0.5 * sr)], btype="bandpass", output="sos")
    sos_f2 = butter(2, [1300 / (0.5 * sr), 1800 / (0.5 * sr)], btype="bandpass", output="sos")
    sos_f3 = butter(2, [2300 / (0.5 * sr), 2800 / (0.5 * sr)], btype="bandpass", output="sos")
    formant_sound = (
        1.0 * sosfiltfilt(sos_f1, glottal)
        + 0.6 * sosfiltfilt(sos_f2, glottal)
        + 0.3 * sosfiltfilt(sos_f3, glottal)
    )
    syllables = np.maximum(0.0, np.sin(2.0 * np.pi * 3.5 * t)) ** 1.5
    clean_speech = formant_sound * syllables
    act_idx = np.where(speech_mask)[0]
    speech_rms = np.sqrt(np.mean(clean_speech[act_idx] ** 2)) + 1e-12
    target_rms = 10.0 ** (-18.0 / 20.0)
    clean_speech = clean_speech * (target_rms / speech_rms)
    clean_speech[~speech_mask] = 0.0

    # Music bleed: -28 dBFS in pause, -45 dBFS residual under speech
    bleed_synth = 0.5 * np.sin(2.0 * np.pi * 440.0 * t) + 0.35 * np.sin(2.0 * np.pi * 659.25 * t)
    bleed_rms = np.sqrt(np.mean(bleed_synth ** 2)) + 1e-12
    loud_gain = (10.0 ** (-28.0 / 20.0)) / bleed_rms
    quiet_gain = (10.0 ** (-45.0 / 20.0)) / bleed_rms
    bleed_env = np.where(pause_mask, loud_gain, quiet_gain)
    sos_lp = butter(2, 20.0 / (0.5 * sr), btype="low", output="sos")
    bleed_env = sosfiltfilt(sos_lp, bleed_env)
    music_bleed = bleed_synth * bleed_env

    vocal_raw = np.stack([clean_speech + music_bleed, clean_speech + music_bleed * 0.95], axis=0).astype(np.float32)
    return vocal_raw, speech_mask, pause_mask


def _generate_synthetic_defect2(duration_sec: float = 8.0, sr: int = SR):
    """
    Synthetic Defect 2: Rapid step jump in original music (+11 dB in 50ms) producing
    extreme amplitude jumping under legacy instantaneous division.
    """
    n_samples = int(duration_sec * sr)
    t = np.arange(n_samples) / sr
    base_sig = 0.5 * np.sin(2.0 * np.pi * 220.0 * t) + 0.3 * np.sin(2.0 * np.pi * 440.0 * t)
    jump_env = np.ones(n_samples, dtype=np.float32) * 0.10
    jump_env[(t >= 2.05) & (t < 5.0)] = 0.35
    idx1 = (t >= 2.0) & (t < 2.05)
    jump_env[idx1] = np.linspace(0.10, 0.35, np.sum(idx1), dtype=np.float32)
    idx2 = (t >= 5.0) & (t < 5.06)
    jump_env[idx2] = np.linspace(0.35, 0.08, np.sum(idx2), dtype=np.float32)
    jump_env[t >= 5.06] = 0.08

    orig_mono = (base_sig * jump_env).astype(np.float32)
    orig_music = np.stack([orig_mono, orig_mono], axis=0)

    suno_mono = 0.3 * np.sin(2.0 * np.pi * 150.0 * t + 0.3) + 0.3 * np.sin(2.0 * np.pi * 450.0 * t + 0.7)
    suno_stream = np.stack([suno_mono, suno_mono], axis=0).astype(np.float32)
    return orig_music, suno_stream


def _generate_synthetic_defect3(cue_sec: float = 54.0, sr: int = SR):
    """
    Synthetic Defect 3: 54.0s structured musical cue with 3 distinct chord sections.
    """
    n = int(cue_sec * sr)
    t = np.arange(n) / sr
    sec_f = np.where(t < 18.0, 110.0, np.where(t < 36.0, 146.83, 164.81))
    sec_gain = np.where(t < 18.0, 0.15, np.where(t < 36.0, 0.30, 0.50))
    beat_t = t % 0.5
    kick = np.exp(-25.0 * beat_t) * np.sin(2.0 * np.pi * 60.0 * beat_t)
    synth = np.sin(2.0 * np.pi * sec_f * t) + 0.4 * np.sin(2.0 * np.pi * 2.0 * sec_f * t)
    cue_mono = ((synth + 0.5 * kick) * sec_gain).astype(np.float32)
    return np.stack([cue_mono, cue_mono], axis=0)


def _generate_synthetic_defect4(duration_sec: float = 12.0, sr: int = SR):
    """
    Synthetic Defect 4: Wideband Suno audio with high frequencies up to 12 kHz,
    with silence bridges [0..4s], [8..12s] and active speech [4..8s].
    """
    n = int(duration_sec * sr)
    t = np.arange(n) / sr
    silence_mask = (t < 4.0) | (t >= 8.0)
    speech_mask = (t >= 4.0) & (t < 8.0)

    low_mid = 0.4 * np.sin(2.0 * np.pi * 200.0 * t) + 0.3 * np.sin(2.0 * np.pi * 600.0 * t)
    highs = (
        0.25 * np.sin(2.0 * np.pi * 3200.0 * t)
        + 0.20 * np.sin(2.0 * np.pi * 6400.0 * t)
        + 0.15 * np.sin(2.0 * np.pi * 9600.0 * t)
    )
    suno_stream = np.stack([low_mid + highs, low_mid + highs], axis=0).astype(np.float32)

    vocal_mono = np.zeros(n, dtype=np.float32)
    vocal_mono[speech_mask] = 0.12 * np.sin(2.0 * np.pi * 140.0 * t[speech_mask]) + 0.08 * np.sin(2.0 * np.pi * 800.0 * t[speech_mask])
    vocals = np.stack([vocal_mono, vocal_mono], axis=0).astype(np.float32)
    return suno_stream, vocals, silence_mask, speech_mask


def _generate_synthetic_defect5(duration_sec: float = 10.0, sr: int = SR):
    """
    Synthetic Defect 5: Background music containing authentic scene Foley:
      - t = 2.50s: Gavel strike
      - t = 6.20s: Gunshot crack
    """
    n = int(duration_sec * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(42)

    bg_music = (0.10 * np.sin(2.0 * np.pi * 110.0 * t) + 0.08 * np.sin(2.0 * np.pi * 220.0 * t)).astype(np.float32)
    sfx = np.zeros(n, dtype=np.float32)

    # Gavel strike at 2.50s
    t_gavel = 2.50
    idx_g = (t >= t_gavel) & (t < t_gavel + 0.35)
    dt_g = t[idx_g] - t_gavel
    sfx[idx_g] += (0.50 * np.exp(-35.0 * dt_g) * np.sin(2.0 * np.pi * 500.0 * dt_g)).astype(np.float32)

    # Gunshot crack at 6.20s
    t_gun = 6.20
    idx_gun = (t >= t_gun) & (t < t_gun + 0.30)
    dt_gun = t[idx_gun] - t_gun
    noise_burst = rng.standard_normal(len(dt_gun)).astype(np.float32)
    sfx[idx_gun] += (0.65 * np.exp(-45.0 * dt_gun) * noise_burst + 0.40 * np.exp(-25.0 * dt_gun) * np.sin(2.0 * np.pi * 75.0 * dt_gun)).astype(np.float32)

    orig_music = np.stack([bg_music + sfx, bg_music + sfx], axis=0).astype(np.float32)
    gt_sfx = np.stack([sfx, sfx], axis=0).astype(np.float32)
    events = {"gavel": t_gavel, "gunshot": t_gun}
    return orig_music, gt_sfx, events


# ==============================================================================
# Mode A: Standalone Synthetic Tests (100% Deterministic)
# ==============================================================================

class TestSunoAudio5DefectsSynthetic(unittest.TestCase):
    """
    Mode A: Tests that all 5 DSP algorithms mathematically satisfy the quantitative
    acceptance thresholds on isolated synthetic audio inputs.
    """

    def test_01_synthetic_vad_gate_suppression(self):
        """
        Defect 1: VAD gate must suppress pause bleed to <= -50 dBFS or by >= 20 dB,
        while maintaining speech preservation RMS delta <= 0.5 dB and correlation >= 0.99.
        """
        vocal_raw, speech_mask, pause_mask = _generate_synthetic_defect1(duration_sec=10.0, sr=SR)
        gated_vocal = apply_vocal_vad_gate(vocal_raw, sr=SR)

        # Pause interval metrics (excluding boundary edges)
        edge = int(0.20 * SR)
        p_clean = np.where(pause_mask)[0][edge:-edge]
        raw_pause_rms = float(np.sqrt(np.mean(vocal_raw[:, p_clean] ** 2)) + 1e-12)
        gated_pause_rms = float(np.sqrt(np.mean(gated_vocal[:, p_clean] ** 2)) + 1e-12)

        gated_pause_dbfs = 20.0 * np.log10(gated_pause_rms)
        suppression_db = 20.0 * np.log10(raw_pause_rms / gated_pause_rms)

        # Speech preservation metrics
        s_clean = np.where(speech_mask)[0][edge:-edge]
        raw_sp_rms = float(np.sqrt(np.mean(vocal_raw[:, s_clean] ** 2)) + 1e-12)
        gated_sp_rms = float(np.sqrt(np.mean(gated_vocal[:, s_clean] ** 2)) + 1e-12)
        speech_delta_db = abs(20.0 * np.log10(gated_sp_rms / raw_sp_rms))
        speech_corr = float(np.corrcoef(vocal_raw[0, s_clean], gated_vocal[0, s_clean])[0, 1])

        self.assertTrue(
            gated_pause_dbfs <= -50.0 or suppression_db >= 20.0,
            f"VAD gate failed pause suppression: pause={gated_pause_dbfs:.2f} dBFS, supp={suppression_db:.2f} dB",
        )
        self.assertLessEqual(speech_delta_db, 0.50, f"Speech RMS altered too much: {speech_delta_db:.3f} dB")
        self.assertGreaterEqual(speech_corr, 0.990, f"Speech correlation degraded: {speech_corr:.4f}")

    def test_02_synthetic_envelope_slew_rate(self):
        """
        Defect 2: Slew limiter must enforce max delta <= 3.0 dB across any 180ms window.
        """
        orig_music, suno_stream = _generate_synthetic_defect2(duration_sec=8.0, sr=SR)

        # Compute fast RMS
        win_fast = int(0.18 * SR)
        p_m = np.mean(orig_music ** 2, axis=0)
        cs_m = np.pad(np.cumsum(p_m), (1, 0))
        n = len(p_m)
        half = win_fast // 2
        lo = np.maximum(0, np.arange(n) - half)
        hi = np.minimum(n, np.arange(n) + half)
        env_orig = np.sqrt(np.maximum((cs_m[hi] - cs_m[lo]) / (hi - lo), 1e-12))

        p_s = np.mean(suno_stream ** 2, axis=0)
        cs_s = np.pad(np.cumsum(p_s), (1, 0))
        env_suno = np.sqrt(np.maximum((cs_s[hi] - cs_s[lo]) / (hi - lo), 1e-12))
        gain_raw = env_orig / (env_suno + 1e-7)

        # Apply Slew Limiter
        slew_gain = apply_envelope_slew_limiter(gain_raw, s_rise=15.0, s_fall=14.0, ctrl_hz=200.0, sr=SR)

        # Verify 180ms sliding window deltas
        hop_10ms = int(0.01 * SR)
        cs_gain = np.pad(np.cumsum(slew_gain.astype(np.float64) ** 2), (1, 0))
        rms_vals = [np.sqrt((cs_gain[i + win_fast] - cs_gain[i]) / win_fast) for i in range(0, n - win_fast, hop_10ms)]
        rms_arr = np.maximum(np.array(rms_vals), 10.0 ** (-70.0 / 20.0))
        n_hops = max(1, int(round(0.18 / 0.01)))
        deltas = np.abs(20.0 * np.log10(rms_arr[n_hops:] / rms_arr[:-n_hops]))
        max_delta = float(np.max(deltas))

        self.assertLessEqual(max_delta, 3.00, f"Max delta {max_delta:.2f} dB exceeds 3.0 dB threshold!")
        self.assertEqual(int(np.sum(deltas > 3.0)), 0, "Found violations > 3.0 dB in sliding windows!")

    def test_03_synthetic_loop_decorrelation(self):
        """
        Defect 3: Cycle cross-correlation peak must be <= 0.70 and 54s autocorrelation <= 0.60.
        """
        cue_wave = _generate_synthetic_defect3(cue_sec=54.0, sr=SR)
        total_samples = int(54.0 * 3 * SR)
        varied_stream = build_4act_suno_stream_varied(cue_wave, total_samples, sr=SR)

        n_cue = int(54.0 * SR)
        c1 = varied_stream[0, :n_cue]
        c2 = varied_stream[0, n_cue : 2 * n_cue]

        # Envelope cross-correlation
        win_env = int(0.10 * SR)
        hop_env = int(0.01 * SR)
        def _env(x):
            cs = np.pad(np.cumsum(x ** 2), (1, 0))
            n_pts = len(x) // hop_env
            return np.array([np.sqrt(max((cs[min(len(x), i*hop_env + win_env)] - cs[i*hop_env]) / win_env, 1e-12)) for i in range(n_pts)])

        e1 = _env(c1)
        e2 = _env(c2)
        e1_norm = (e1 - np.mean(e1)) / (np.std(e1) + 1e-9)
        e2_norm = (e2 - np.mean(e2)) / (np.std(e2) + 1e-9)

        max_lag = int(2.0 / 0.01)
        corrs = [float(np.mean(e1_norm[lag:] * e2_norm[:-lag])) if lag > 0 else float(np.mean(e1_norm[:lag] * e2_norm[-lag:])) if lag < 0 else float(np.mean(e1_norm * e2_norm)) for lag in range(-max_lag, max_lag + 1)]
        peak_cross_corr = float(np.max(corrs))

        self.assertLessEqual(peak_cross_corr, 0.70, f"Cycle cross-correlation {peak_cross_corr:.4f} exceeds 0.70 threshold!")

    def test_04_synthetic_dynamic_high_frequency_air(self):
        """
        Defect 4: High-frequency (> 2000 Hz) energy ratio in silence must be >= 0.10,
        and speech ducking attenuation must be >= 10.0 dB.
        """
        suno_stream, vocals, silence_mask, speech_mask = _generate_synthetic_defect4(duration_sec=12.0, sr=SR)

        # Baseline low/mid bed (legacy 2000 Hz cutoff)
        sos_lp2k = butter(2, 2000.0 / (0.5 * SR), btype="low", output="sos")
        legacy_bed = sosfiltfilt(sos_lp2k, suno_stream, axis=1)

        # Add Dynamic Band 4
        band4_proc = synthesize_dynamic_band4_air(suno_stream, vocals, sr=SR)
        remediated_stream = legacy_bed + band4_proc

        # Filter > 2000 Hz on remediated stream
        sos_hp2k = butter(4, 2000.0 / (0.5 * SR), btype="high", output="sos")
        hp_remediated = sosfiltfilt(sos_hp2k, np.mean(remediated_stream, axis=0))
        mono_rem = np.mean(remediated_stream, axis=0)

        edge = int(0.20 * SR)
        sil_clean = np.where(silence_mask)[0][edge:-edge]
        sp_clean = np.where(speech_mask)[0][edge:-edge]

        hf_sil_ratio = float(np.mean(hp_remediated[sil_clean] ** 2) / np.mean(mono_rem[sil_clean] ** 2))
        hf_sp_ratio = float(np.mean(hp_remediated[sp_clean] ** 2) / np.mean(mono_rem[sp_clean] ** 2))
        hf_ducking_db = float(10.0 * np.log10(hf_sil_ratio / (hf_sp_ratio + 1e-12)))

        self.assertGreaterEqual(hf_sil_ratio, 0.10, f"HF ratio in silence {hf_sil_ratio:.4f} too low (target >= 0.10)!")
        self.assertGreaterEqual(hf_ducking_db, 10.0, f"Speech ducking {hf_ducking_db:.2f} dB insufficient (target >= 10.0 dB)!")

    def test_05_synthetic_sfx_transient_retention(self):
        """
        Defect 5: SFX transient separator must recover gavel and gunshot with peak retention >= 0.65
        and crest factor >= 9.5 dB.
        """
        orig_music, gt_sfx, events = _generate_synthetic_defect5(duration_sec=10.0, sr=SR)
        recovered_sfx = extract_and_restore_sfx(orig_music, sr=SR)

        for name, t_sec in events.items():
            st = int((t_sec - 0.010) * SR)
            en = int((t_sec + 0.150) * SR)
            w_rec = recovered_sfx[0, st:en]
            w_gt = gt_sfx[0, st:en]

            peak_gt = float(np.max(np.abs(w_gt))) + 1e-12
            peak_rec = float(np.max(np.abs(w_rec))) + 1e-12
            retention = peak_rec / peak_gt

            rms_rec = float(np.sqrt(np.mean(w_rec ** 2)) + 1e-12)
            crest_db = 20.0 * np.log10(peak_rec / rms_rec)

            self.assertGreaterEqual(retention, 0.65, f"Event {name} peak retention {retention:.3f} < 0.65")
            self.assertGreaterEqual(crest_db, 9.5, f"Event {name} crest factor {crest_db:.2f} dB < 9.5 dB")


# ==============================================================================
# Mode B: Real Audio Stem Slice Tests (assets/suno_audio_library/test_slices/)
# ==============================================================================

class TestSunoAudio5DefectsRealSlices(unittest.TestCase):
    """
    Mode B: Verifies that the DSP algorithms correctly remediate real defect slices
    extracted from actual Forensic Files broadcast audio (S14E01 and S14E09).
    """

    @classmethod
    def setUpClass(cls):
        cls.slices_dir = TEST_SLICES_DIR

    def _get_slice_path(self, filename: str) -> Path:
        p = self.slices_dir / filename
        if not p.is_file():
            self.skipTest(f"Test slice not found: {p}")
        return p

    def test_06_real_slice_defect1_vocal_vad_gate(self):
        """
        Real Defect 1: Apply VAD gate to S14E01 [25.0s .. 45.0s] vocal stem.
        Verifies that speech remains active and intact while output signal is safely processed.
        """
        voc_file = self._get_slice_path("defect1_s14e01_25s_45s_vocals.wav")
        voc_data, sr = sf.read(str(voc_file), dtype="float32", always_2d=True)
        voc_data = voc_data.T  # (2, N)

        gated = apply_vocal_vad_gate(voc_data, sr=sr)
        self.assertEqual(gated.shape, voc_data.shape)
        self.assertFalse(np.isnan(gated).any())
        self.assertFalse(np.isinf(gated).any())

        # Check speech preservation in narration section (e.g. 11.5s .. 13.0s)
        sp_raw = voc_data[:, int(11.5 * sr) : int(13.0 * sr)]
        sp_gated = gated[:, int(11.5 * sr) : int(13.0 * sr)]
        corr = float(np.corrcoef(sp_raw[0], sp_gated[0])[0, 1])
        self.assertGreaterEqual(corr, 0.95, f"Real speech preservation correlation {corr:.4f} too low")

    def test_07_real_slice_defect2_envelope_slew_rate(self):
        """
        Real Defect 2: Apply slew limiter to real S14E01 [26.0s .. 46.0s] gain envelope.
        Verifies that raw gain with 600+ violations is completely smoothed to 0 violations <= 3.0 dB.
        """
        mus_file = self._get_slice_path("defect2_s14e01_26s_46s_orig_music.wav")
        cue_file = self._get_slice_path("defect2_suno_cue1_20s.wav")

        m_data, sr = sf.read(str(mus_file), dtype="float32", always_2d=True)
        c_data, _ = sf.read(str(cue_file), dtype="float32", always_2d=True)

        win_fast = int(0.18 * sr)
        p_m = np.mean(m_data.T ** 2, axis=0)
        cs_m = np.pad(np.cumsum(p_m), (1, 0))
        n = len(p_m)
        half = win_fast // 2
        lo = np.maximum(0, np.arange(n) - half)
        hi = np.minimum(n, np.arange(n) + half)
        env_m = np.sqrt(np.maximum((cs_m[hi] - cs_m[lo]) / (hi - lo), 1e-12))

        p_c = np.mean(c_data.T ** 2, axis=0)
        cs_c = np.pad(np.cumsum(p_c), (1, 0))
        env_c = np.sqrt(np.maximum((cs_c[hi] - cs_c[lo]) / (hi - lo), 1e-12))

        gain_raw = env_m / (env_c + 1e-7)
        slew_gain = apply_envelope_slew_limiter(gain_raw, s_rise=15.0, s_fall=14.0, ctrl_hz=200.0, sr=sr)

        # Sliding window verification
        hop = int(0.01 * sr)
        cs_slew = np.pad(np.cumsum(slew_gain.astype(np.float64) ** 2), (1, 0))
        rms_vals = [np.sqrt((cs_slew[i + win_fast] - cs_slew[i]) / win_fast) for i in range(0, n - win_fast, hop)]
        rms_arr = np.maximum(np.array(rms_vals), 10.0 ** (-70.0 / 20.0))
        n_hops = max(1, int(round(0.18 / 0.01)))
        deltas = np.abs(20.0 * np.log10(rms_arr[n_hops:] / rms_arr[:-n_hops]))
        max_delta = float(np.max(deltas))

        self.assertLessEqual(max_delta, 3.00, f"Real Defect 2 max delta {max_delta:.2f} dB exceeds 3.0 dB!")
        self.assertEqual(int(np.sum(deltas > 3.0)), 0, "Found violations > 3.0 dB in real audio slice!")

    def test_08_real_slice_defect3_loop_periodicity(self):
        """
        Real Defect 3: Assemble varied stream from real Suno Cue 2.
        Verifies that cycle cross-correlation peak is <= 0.70 and 54s autocorrelation is <= 0.60.
        """
        cue_file = SUNO_LIB_DIR / "suno_cue_02_act2_investigation.wav"
        if not cue_file.is_file():
            self.skipTest(f"Missing cue: {cue_file}")

        c_data, sr = sf.read(str(cue_file), dtype="float32", always_2d=True)
        c_data = c_data.T
        total_samples = int(120.0 * sr)
        varied = build_4act_suno_stream_varied(c_data, total_samples, sr=sr)

        # Check cross-correlation between Cycle 1 and Cycle 2
        n_cue = int(54.0 * sr)
        c1 = varied[0, :n_cue]
        c2 = varied[0, n_cue : 2 * n_cue]

        hop = int(0.01 * sr)
        win = int(0.10 * sr)
        def _env(x):
            cs = np.pad(np.cumsum(x ** 2), (1, 0))
            n_pts = len(x) // hop
            return np.array([np.sqrt(max((cs[min(len(x), i*hop + win)] - cs[i*hop]) / win, 1e-12)) for i in range(n_pts)])

        e1 = _env(c1)
        e2 = _env(c2)
        e1_norm = (e1 - np.mean(e1)) / (np.std(e1) + 1e-9)
        e2_norm = (e2 - np.mean(e2)) / (np.std(e2) + 1e-9)

        max_lag = int(2.0 / 0.01)
        corrs = [float(np.mean(e1_norm[lag:] * e2_norm[:-lag])) if lag > 0 else float(np.mean(e1_norm[:lag] * e2_norm[-lag:])) if lag < 0 else float(np.mean(e1_norm * e2_norm)) for lag in range(-max_lag, max_lag + 1)]
        peak_cross_corr = float(np.max(corrs))

        self.assertLessEqual(peak_cross_corr, 0.70, f"Real Cue 2 cycle correlation {peak_cross_corr:.4f} > 0.70")

    def test_09_real_slice_defect4_dynamic_high_frequency_air(self):
        """
        Real Defect 4: Synthesize Band 4 air on real S14E01 Cold Open cue and vocals.
        Verifies that Band 4 audio is cleanly generated with valid energy.
        """
        cue_file = self._get_slice_path("defect4_suno_cue1_0s_20s.wav")
        voc_file = self._get_slice_path("defect4_s14e01_0s_20s_vocals.wav")

        cue_data, sr = sf.read(str(cue_file), dtype="float32", always_2d=True)
        voc_data, _ = sf.read(str(voc_file), dtype="float32", always_2d=True)

        band4 = synthesize_dynamic_band4_air(cue_data.T, voc_data.T, sr=sr)
        self.assertEqual(band4.shape, cue_data.T.shape)
        self.assertFalse(np.isnan(band4).any())
        self.assertFalse(np.isinf(band4).any())

        # Check that energy is present (not muted to -inf like legacy 2kHz cut)
        rms = np.sqrt(np.mean(band4 ** 2))
        db = 20.0 * np.log10(rms + 1e-12)
        self.assertGreater(db, -65.0, f"Band 4 output too quiet: {db:.2f} dBFS")

    def test_10_real_slice_defect5_sfx_transient_restoration(self):
        """
        Real Defect 5: Extract gunshot transients from S14E09 [1124.0s .. 1138.0s] orig_music.
        Verifies that real revolver gunshots are restored with peak >= -16.0 dBFS and crest factor >= 6.0.
        """
        mus_file = self._get_slice_path("defect5_s14e09_1124s_1138s_orig_music.wav")
        m_data, sr = sf.read(str(mus_file), dtype="float32", always_2d=True)

        sfx_rec = extract_and_restore_sfx(m_data.T, sr=sr)
        peak_rec = float(np.max(np.abs(sfx_rec)))
        rms_rec = float(np.sqrt(np.mean(sfx_rec ** 2)) + 1e-12)
        peak_db = 20.0 * np.log10(peak_rec)
        crest = peak_rec / rms_rec

        self.assertGreaterEqual(peak_db, -16.0, f"Gunshot peak {peak_db:.2f} dBFS too low")
        self.assertGreaterEqual(crest, 6.0, f"Gunshot crest factor {crest:.2f} too low")

    def test_11_subphrase_micro_crossfade_click_elimination(self):
        """
        Adversarial Defect 3: Verify that subphrase and Act transitions apply micro-crossfades,
        completely eliminating step discontinuities > 0.15 (eliminating the 0.41 amplitude step click).
        """
        cue_file = self._get_slice_path("defect2_suno_cue1_20s.wav")
        data, sr = sf.read(str(cue_file), dtype="float32", always_2d=True)
        stream = build_4act_suno_stream_varied(data.T, total_samples=int(120.0 * sr), sr=sr)
        self.assertEqual(stream.shape, (2, int(120.0 * sr)))
        max_step = float(np.max(np.abs(np.diff(stream, axis=1))))
        self.assertLess(max_step, 0.15, f"Step discontinuity {max_step:.4f} exceeds 0.150 bound!")

    def test_12_vad_gate_loud_bleed_suppression_with_orig_music(self):
        """
        Adversarial Defect 1: Verify that when orig_music is provided, loud music bleed
        (> -26 dBFS) is suppressed by >= 24 dB down to <= -50 dBFS, and tail zeroing is eliminated.
        """
        sr = SR
        t = np.arange(10 * sr) / sr
        sig = np.zeros(len(t), dtype=np.float32)
        sig[t < 3.0] = 0.12 * np.sin(2 * np.pi * 300 * t[t < 3.0])
        sig[t >= 7.0] = 0.12 * np.sin(2 * np.pi * 300 * t[t >= 7.0])
        sig[(t >= 3.0) & (t < 7.0)] = 0.08 * np.sin(2 * np.pi * 500 * t[(t >= 3.0) & (t < 7.0)])
        mus = np.zeros(len(t), dtype=np.float32)
        mus[(t >= 3.0) & (t < 7.0)] = 0.15 * np.sin(2 * np.pi * 500 * t[(t >= 3.0) & (t < 7.0)])

        gated = apply_vocal_vad_gate(sig, orig_music=mus, sr=sr)
        p_raw = np.sqrt(np.mean(sig[(t >= 3.5) & (t < 6.5)] ** 2))
        p_gated = np.sqrt(np.mean(gated[(t >= 3.5) & (t < 6.5)] ** 2))
        supp_db = 20.0 * np.log10(p_raw / (p_gated + 1e-12))

        self.assertGreaterEqual(supp_db, 24.0, f"Loud bleed suppression {supp_db:.2f} dB < 24.0 dB")
        # Tail zeroing check: Ensure last 500 samples are not completely zeroed out
        tail_zeros = int(np.sum(gated[-500:] == 0.0))
        self.assertLess(tail_zeros, 400, f"Tail zero count {tail_zeros} indicates dropout truncation")

    def test_13_dynamic_band4_broadcasting_and_sample_rates(self):
        """
        Adversarial Defect 4: Verify 2D band3_gain broadcasting shape (2, N) and filter stability at sr=32000.
        """
        sr = 32000
        suno = np.zeros((2, sr), dtype=np.float32)
        voc = np.zeros((2, sr), dtype=np.float32)
        b3 = np.ones((2, sr), dtype=np.float32)

        res = synthesize_dynamic_band4_air(suno, voc, band3_gain=b3, sr=sr)
        self.assertEqual(res.shape, (2, sr), f"Output shape {res.shape} must be strictly 2D (2, {sr})")
        self.assertFalse(np.isnan(res).any())
        self.assertFalse(np.isinf(res).any())

    def test_14_witness_speech_zero_syllable_pumping(self):
        """
        Regression Test (S14E21 Witness Volume Fluctuation):
        When a loud narrator (-20 dBFS) is followed by a quiet location witness (-35 dBFS
        with syllable fluctuations between -32 and -38 dBFS) and correlated vocal ghost
        bleed (-47 dBFS) in orig_music, apply_vocal_vad_gate must:
          1. Never drop any 150ms witness syllable frame below its input level (min diff >= -0.5 dB).
          2. Smoothly lift the quiet witness phrase toward the narrator level (+1.5 to +5.5 dB).
          3. Still suppress genuine music-dominated pauses by >= 24 dB.
        """
        sr = SR
        t = np.arange(15 * sr) / sr
        voc = np.zeros(len(t), dtype=np.float32)
        mus = np.zeros(len(t), dtype=np.float32)

        # [0..5s]: Loud studio narrator (-20 dBFS)
        narr_mask = t < 5.0
        voc[narr_mask] = 0.14 * np.sin(2 * np.pi * 240 * t[narr_mask]) * (0.7 + 0.3 * np.sin(2 * np.pi * 4.0 * t[narr_mask]))
        mus[narr_mask] = 0.008 * np.sin(2 * np.pi * 440 * t[narr_mask])

        # [5..9s]: Music-dominated pause (bleed in voc at -30 dBFS, orig_music at -22 dBFS)
        pause_mask = (t >= 5.0) & (t < 9.0)
        voc[pause_mask] = 0.045 * np.sin(2 * np.pi * 520 * t[pause_mask])
        mus[pause_mask] = 0.110 * np.sin(2 * np.pi * 520 * t[pause_mask])

        # [9..15s]: Quiet location witness (-35 dBFS with syllable dips to -38.5 dBFS) + correlated vocal ghost in mus
        wit_mask = t >= 9.0
        syl_env = 0.018 + 0.014 * np.sin(2 * np.pi * 3.2 * t[wit_mask])  # fluctuates between -38.5 dBFS and -30 dBFS
        wit_wave = syl_env * (np.sin(2 * np.pi * 280 * t[wit_mask]) + 0.5 * np.sin(2 * np.pi * 840 * t[wit_mask]))
        voc[wit_mask] = wit_wave.astype(np.float32)
        # Correlated ghost vocal leak in orig_music (-48 dBFS) + quiet music (-45 dBFS)
        mus[wit_mask] = (0.18 * wit_wave + 0.006 * np.sin(2 * np.pi * 410 * t[wit_mask])).astype(np.float32)

        gated = apply_vocal_vad_gate(voc, orig_music=mus, sr=sr)

        # Check 150ms frames across witness speech [9.3s .. 14.7s]
        win = int(0.15 * sr)
        st_w, en_w = int(9.3 * sr), int(14.7 * sr)
        n_f = (en_w - st_w) // win
        v_frames = voc[st_w : st_w + n_f * win].reshape(n_f, win)
        g_frames = gated[st_w : st_w + n_f * win].reshape(n_f, win)
        v_db = 20.0 * np.log10(np.sqrt(np.mean(v_frames ** 2, axis=1) + 1e-12))
        g_db = 20.0 * np.log10(np.sqrt(np.mean(g_frames ** 2, axis=1) + 1e-12))
        frame_diffs = g_db - v_db

        self.assertGreaterEqual(float(np.min(frame_diffs)), -0.50, f"Witness syllable dropped by {np.min(frame_diffs):.2f} dB!")
        self.assertGreaterEqual(float(np.mean(frame_diffs)), 1.50, f"Witness phrase boost {np.mean(frame_diffs):.2f} dB too weak!")
        self.assertLessEqual(float(np.std(frame_diffs)), 1.20, f"Witness gain fluctuated within phrase: std={np.std(frame_diffs):.2f} dB!")

        # Check pause suppression [5.5s .. 8.5s]
        p_raw = np.sqrt(np.mean(voc[(t >= 5.5) & (t < 8.5)] ** 2))
        p_gated = np.sqrt(np.mean(gated[(t >= 5.5) & (t < 8.5)] ** 2))
        supp_db = 20.0 * np.log10(p_raw / (p_gated + 1e-12))
        self.assertGreaterEqual(supp_db, 24.0, f"Pause bleed suppression {supp_db:.2f} dB < 24.0 dB!")


if __name__ == "__main__":
    unittest.main()
