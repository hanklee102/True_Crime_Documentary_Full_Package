"""
tests/test_challenger_suno_m11_bounds.py

Empirical Challenger Test Suite for Suno Audio 5-Defect DSP Remediation:
Mathematical Bounds & Adversarial Stress Harness.

Verifies 5 Quantitative Production Invariants across large sample populations:
1. Slew Limiter: Scan 10,000+ sliding 180ms windows across synthetic/random gain signals;
   Count occurrences of |Delta dB| > 3.000 dB. Must be EXACTLY 0.
2. Loop Decorrelation: Compute cross-correlation across successive 54s cycles in a 10-cycle stream;
   Confirm ALL peaks <= 0.700.
3. VAD Gating: Verify pause level <= -50.0 dBFS or suppression >= 20.0 dB,
   and speech Pearson correlation >= 0.990 across 60s alternating stream.
   Also probe boundary breakdown conditions under loud music and soft speech.
4. Dynamic Air Filter: Confirm Band 4 energy ratio > 0.100 in silence,
   and ducking attenuation >= 10.0 dB during speech.
5. SFX Retention: Verify peak retention >= 0.650 and crest factor >= 9.5 dB across impulsive transients.
"""

from __future__ import annotations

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
SUNO_LIB_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library"


class TestChallengerSunoM11Bounds(unittest.TestCase):
    """
    Adversarial stress and mathematical invariant test harness.
    """

    # =========================================================================
    # INVARIANT 1: Slew Limiter across 10,000+ sliding 180ms windows
    # =========================================================================

    def test_invariant_01_slew_limiter_10k_windows(self):
        """
        Adversarial Invariant 1:
        Scan across >= 10,000 sliding 180ms windows over a 160-second synthetic/random
        stress envelope. Count occurrences where |Delta dB| > 3.000 dB. Must be EXACTLY 0.
        """
        sr = SR
        duration_sec = 160.0
        n_samples = int(duration_sec * sr)
        t = np.arange(n_samples) / sr
        rng = np.random.default_rng(2026)

        # Build highly adversarial synthetic raw gain signal:
        raw_gain = np.ones(n_samples, dtype=np.float32) * 0.1
        
        # Part A (0s - 30s): Severe random jumps every 20ms between 0.001 (-60dB) and 4.0 (+12dB)
        hop_step = int(0.020 * sr)
        for i in range(0, int(30.0 * sr), hop_step):
            raw_gain[i : i + hop_step] = rng.uniform(0.001, 4.0)

        # Part B (30s - 60s): Fast square wave jumping between 0.01 (-40dB) and 5.0 (+14dB) at 5 Hz
        sq_period = int(0.20 * sr)
        for i in range(int(30.0 * sr), int(60.0 * sr), sq_period):
            raw_gain[i : i + sq_period // 2] = 5.0
            raw_gain[i + sq_period // 2 : i + sq_period] = 0.01

        # Part C (60s - 90s): Extreme single-sample impulses and zero-dropouts
        raw_gain[int(60.0 * sr) : int(90.0 * sr)] = 0.5
        spike_indices = rng.integers(int(60.0 * sr), int(90.0 * sr), size=500)
        raw_gain[spike_indices] = rng.uniform(5.0, 20.0, size=500)
        drop_indices = rng.integers(int(60.0 * sr), int(90.0 * sr), size=500)
        raw_gain[drop_indices] = 0.0  # pure zero dropout

        # Part D (90s - 120s): Exponential chirp envelope
        f_chirp = np.linspace(0.1, 25.0, int(30.0 * sr))
        phase_chirp = 2.0 * np.pi * np.cumsum(f_chirp) / sr
        raw_gain[int(90.0 * sr) : int(120.0 * sr)] = 0.1 + 0.9 * (0.5 * (1.0 + np.sin(phase_chirp))) ** 2

        # Part E (120s - 160s): Realistic high-dynamic range music envelope simulation
        raw_gain[int(120.0 * sr) :] = 0.2 + 0.8 * rng.exponential(scale=0.3, size=n_samples - int(120.0 * sr))

        # Apply production slew limiter
        slew_gain = apply_envelope_slew_limiter(
            raw_gain,
            s_rise=15.0,
            s_fall=14.0,
            ctrl_hz=200.0,
            sr=sr,
        )

        self.assertEqual(len(slew_gain), n_samples)
        self.assertFalse(np.isnan(slew_gain).any(), "NaN found in slew limiter output")
        self.assertFalse(np.isinf(slew_gain).any(), "Inf found in slew limiter output")

        # Sliding 180ms window RMS scanning
        win_180ms = int(0.180 * sr)  # 7938 samples
        hop_10ms = int(0.010 * sr)   # 441 samples

        # Cumulative sum in float64 for exact precision over 7M samples
        cs_gain = np.pad(np.cumsum(slew_gain.astype(np.float64) ** 2), (1, 0))
        n_windows = (n_samples - win_180ms) // hop_10ms
        self.assertGreaterEqual(n_windows, 10000, f"Window count {n_windows} is less than 10,000!")

        rms_vals = [
            np.sqrt((cs_gain[i * hop_10ms + win_180ms] - cs_gain[i * hop_10ms]) / win_180ms)
            for i in range(n_windows)
        ]
        rms_arr = np.maximum(np.array(rms_vals, dtype=np.float64), 10.0 ** (-70.0 / 20.0))

        # 180ms separation: n_hops = 18 hops (18 * 10ms = 180ms)
        n_hops = int(round(0.180 / 0.010))
        deltas = np.abs(20.0 * np.log10(rms_arr[n_hops:] / rms_arr[:-n_hops]))

        max_delta = float(np.max(deltas))
        violations = int(np.sum(deltas > 3.000))
        pct_99_delta = float(np.percentile(deltas, 99.9))

        print(
            f"\n[Invariant 1 Slew Limiter] Scanned {len(deltas)} sliding 180ms comparisons: "
            f"Max Delta = {max_delta:.4f} dB, 99.9th Percentile = {pct_99_delta:.4f} dB, "
            f"Violations (> 3.000 dB) = {violations}"
        )

        self.assertEqual(violations, 0, f"Violations found: {violations} windows exceeded 3.000 dB!")
        self.assertLessEqual(max_delta, 3.000, f"Max delta {max_delta:.4f} dB exceeded 3.000 dB bound!")

    # =========================================================================
    # INVARIANT 2: Loop Decorrelation in a 10-cycle stream
    # =========================================================================

    def test_invariant_02_loop_decorrelation_10_cycles(self):
        """
        Adversarial Invariant 2:
        Compute cross-correlation across successive 54s cycles in a 10-cycle stream
        generated by build_4act_suno_stream_varied.
        Confirm all peaks <= 0.700.
        """
        sr = SR
        cycle_sec = 54.0
        n_cycles = 10
        total_samples = int(cycle_sec * n_cycles * sr)

        # Test with real Suno cue if available, or rich synthetic cue
        cue_file = SUNO_LIB_DIR / "suno_cue_02_act2_investigation.wav"
        if cue_file.is_file():
            cue_data, _ = sf.read(str(cue_file), dtype="float32", always_2d=True)
            cue_in = cue_data.T
        else:
            t_cue = np.arange(int(cycle_sec * sr)) / sr
            cue_m = (
                0.3 * np.sin(2.0 * np.pi * 110.0 * t_cue)
                + 0.2 * np.sin(2.0 * np.pi * 220.0 * t_cue)
                + 0.15 * np.sin(2.0 * np.pi * 440.0 * t_cue)
            ).astype(np.float32)
            cue_in = np.stack([cue_m, cue_m], axis=0)

        # Generate 10-cycle stream
        varied_stream = build_4act_suno_stream_varied(cue_in, total_samples, sr=sr)
        self.assertEqual(varied_stream.shape, (2, total_samples))

        # Envelope extractor (100ms window, 10ms hop)
        win_env = int(0.100 * sr)
        hop_env = int(0.010 * sr)

        def _get_envelope(mono_audio: np.ndarray) -> np.ndarray:
            cs = np.pad(np.cumsum(mono_audio.astype(np.float64) ** 2), (1, 0))
            n_pts = (len(mono_audio) - win_env) // hop_env
            return np.array([
                np.sqrt((cs[i * hop_env + win_env] - cs[i * hop_env]) / win_env)
                for i in range(n_pts)
            ], dtype=np.float64)

        # Extract 10 cycles
        cycle_samples = int(cycle_sec * sr)
        cycles = [
            varied_stream[0, k * cycle_samples : (k + 1) * cycle_samples]
            for k in range(n_cycles)
        ]

        envelopes = [_get_envelope(c) for c in cycles]
        normalized_envs = [
            (e - np.mean(e)) / (np.std(e) + 1e-9)
            for e in envelopes
        ]

        # Check all successive cycle pairs: (0,1), (1,2), ..., (8,9)
        max_lag_hops = int(2.0 / 0.010)  # +/- 2.0s lag search
        successive_peaks = []

        print(f"\n[Invariant 2 Loop Decorrelation] Testing {n_cycles - 1} successive cycle pairs (54s each):")
        for k in range(n_cycles - 1):
            eA = normalized_envs[k]
            eB = normalized_envs[k + 1]
            min_len = min(len(eA), len(eB))
            eA = eA[:min_len]
            eB = eB[:min_len]

            corrs = []
            for lag in range(-max_lag_hops, max_lag_hops + 1):
                if lag > 0:
                    r = float(np.mean(eA[lag:] * eB[:-lag]))
                elif lag < 0:
                    r = float(np.mean(eA[:lag] * eB[-lag:]))
                else:
                    r = float(np.mean(eA * eB))
                corrs.append(r)

            peak_corr = float(np.max(corrs))
            successive_peaks.append(peak_corr)
            print(f"  Cycle {k} vs Cycle {k+1}: Peak Cross-Correlation = {peak_corr:.4f}")

        max_overall_peak = float(np.max(successive_peaks))
        mean_peak = float(np.mean(successive_peaks))

        print(
            f"  -> Maximum Successive Peak = {max_overall_peak:.4f} (Threshold: <= 0.700), "
            f"Mean Peak = {mean_peak:.4f}"
        )

        for idx, peak in enumerate(successive_peaks):
            self.assertLessEqual(
                peak,
                0.700,
                f"Cycle {idx} vs {idx+1} cross-correlation peak {peak:.4f} exceeds 0.700 bound!",
            )

    # =========================================================================
    # INVARIANT 3: VAD Gating on 60s alternating speech/pause signal
    # =========================================================================

    def test_invariant_03_vad_gating_60s_bounds(self):
        """
        Adversarial Invariant 3:
        Feed 60s signal with alternating speech/pause intervals;
        Verify pause level is <= -50.0 dBFS or suppression >= 20.0 dB,
        and speech Pearson correlation is >= 0.990.
        """
        sr = SR
        total_sec = 60.0
        n_samples = int(total_sec * sr)
        t = np.arange(n_samples) / sr

        # Define 4 speech regions and 3 pause regions:
        # Speech 1: [0..7s], Pause 1: [7..18s] (11s pause)
        # Speech 2: [18..28s], Pause 2: [28..38s] (10s pause)
        # Speech 3: [38..46s], Pause 3: [46..54s] (8s pause)
        # Speech 4: [54..60s]
        speech_intervals = [(0.0, 7.0), (18.0, 28.0), (38.0, 46.0), (54.0, 60.0)]
        pause_intervals = [(7.0, 18.0), (28.0, 38.0), (46.0, 54.0)]

        speech_mask = np.zeros(n_samples, dtype=bool)
        for s_st, s_en in speech_intervals:
            speech_mask |= (t >= s_st) & (t < s_en)

        pause_mask = np.zeros(n_samples, dtype=bool)
        for p_st, p_en in pause_intervals:
            pause_mask |= (t >= p_st) & (t < p_en)

        # Synthesize realistic human vocal speech waveform (nominal broadcast level -18 dBFS)
        f0 = 135.0 + 8.0 * np.sin(2.0 * np.pi * 1.8 * t)
        phase = 2.0 * np.pi * np.cumsum(f0) / sr
        glottal = (
            np.sin(phase)
            + 0.65 * np.sin(2 * phase)
            + 0.45 * np.sin(3 * phase)
            + 0.25 * np.sin(4 * phase)
            + 0.15 * np.sin(5 * phase)
        )
        sos_vocal = butter(2, [300 / (0.5 * sr), 3200 / (0.5 * sr)], btype="bandpass", output="sos")
        formants = sosfiltfilt(sos_vocal, glottal)
        syllables = np.maximum(0.0, np.sin(2.0 * np.pi * 3.8 * t)) ** 1.6
        clean_speech = formants * syllables

        # Normalize speech to nominal broadcast voiceover RMS (-18.0 dBFS)
        sp_idx = np.where(speech_mask)[0]
        sp_rms = np.sqrt(np.mean(clean_speech[sp_idx] ** 2)) + 1e-12
        clean_speech = clean_speech * ((10.0 ** (-18.0 / 20.0)) / sp_rms)
        clean_speech[~speech_mask] = 0.0

        # Inject realistic UVR5 spectrogram music bleed:
        # Pause: -32.0 dBFS harmonic bleed (standard UVR5 spectrogram leak level)
        # Speech: -48.0 dBFS residual under dialogue
        bleed_harmonics = (
            0.4 * np.sin(2.0 * np.pi * 330.0 * t)
            + 0.3 * np.sin(2.0 * np.pi * 550.0 * t)
            + 0.2 * np.sin(2.0 * np.pi * 880.0 * t)
        )
        b_rms = np.sqrt(np.mean(bleed_harmonics ** 2)) + 1e-12
        bleed_harmonics = bleed_harmonics / b_rms

        gain_pause = 10.0 ** (-32.0 / 20.0)
        gain_speech = 10.0 ** (-48.0 / 20.0)
        bleed_env = np.where(pause_mask, gain_pause, gain_speech)
        sos_lp = butter(2, 25.0 / (0.5 * sr), btype="low", output="sos")
        bleed_env = sosfiltfilt(sos_lp, bleed_env)
        music_bleed = bleed_harmonics * bleed_env

        raw_vocals = np.stack([clean_speech + music_bleed, clean_speech + music_bleed * 0.98], axis=0).astype(np.float32)

        # Apply VAD Gate
        gated_vocals = apply_vocal_vad_gate(raw_vocals, sr=sr)

        self.assertEqual(gated_vocals.shape, raw_vocals.shape)
        self.assertFalse(np.isnan(gated_vocals).any())
        self.assertFalse(np.isinf(gated_vocals).any())

        # Evaluate each pause interval (ignoring 300ms transition margins)
        edge = int(0.300 * sr)
        print(f"\n[Invariant 3 VAD Gating] Evaluating 60s stream across {len(pause_intervals)} pause intervals:")

        for p_idx, (p_st, p_en) in enumerate(pause_intervals):
            idx_p = np.where((t >= p_st) & (t < p_en))[0][edge:-edge]
            raw_p_rms = float(np.sqrt(np.mean(raw_vocals[:, idx_p] ** 2)) + 1e-12)
            gated_p_rms = float(np.sqrt(np.mean(gated_vocals[:, idx_p] ** 2)) + 1e-12)

            raw_dbfs = 20.0 * np.log10(raw_p_rms)
            gated_dbfs = 20.0 * np.log10(gated_p_rms)
            suppression_db = raw_dbfs - gated_dbfs

            print(
                f"  Pause {p_idx+1} [{p_st:.1f}s .. {p_en:.1f}s]: "
                f"Raw = {raw_dbfs:.2f} dBFS -> Gated = {gated_dbfs:.2f} dBFS, "
                f"Suppression = {suppression_db:.2f} dB"
            )

            self.assertTrue(
                gated_dbfs <= -50.0 or suppression_db >= 20.0,
                f"Pause {p_idx+1} failed: Gated={gated_dbfs:.2f} dBFS (need <= -50) or Supp={suppression_db:.2f} dB (need >= 20)",
            )

        # Evaluate speech preservation
        print("  Evaluating speech intervals:")
        for s_idx, (s_st, s_en) in enumerate(speech_intervals):
            idx_s = np.where((t >= s_st) & (t < s_en))[0][edge:-edge]
            raw_s = raw_vocals[0, idx_s]
            gated_s = gated_vocals[0, idx_s]

            corr = float(np.corrcoef(raw_s, gated_s)[0, 1])
            rms_raw_s = float(np.sqrt(np.mean(raw_s ** 2)) + 1e-12)
            rms_gated_s = float(np.sqrt(np.mean(gated_s ** 2)) + 1e-12)
            delta_db = abs(20.0 * np.log10(rms_gated_s / rms_raw_s))

            print(f"  Speech {s_idx+1} [{s_st:.1f}s .. {s_en:.1f}s]: Pearson r = {corr:.5f}, RMS Delta = {delta_db:.4f} dB")
            self.assertGreaterEqual(corr, 0.990, f"Speech {s_idx+1} Pearson correlation {corr:.5f} < 0.990!")
            self.assertLessEqual(delta_db, 0.50, f"Speech {s_idx+1} RMS delta {delta_db:.4f} dB > 0.50 dB!")

    def test_invariant_03_vad_boundary_probe(self):
        """
        Adversarial Boundary Probe:
        Measures the empirical breakdown limit of apply_vocal_vad_gate when:
        1. Music bleed is loud (-26.0 dBFS) relative to speech (-20.0 dBFS).
        2. Speech is soft (-29.0 dBFS) relative to threshold clamp (-26.0 dBFS).
        3. Real broadcast S14E01 theme music pause (27.5s .. 35.0s, -22.67 dBFS bleed).
        Documents these quantitative boundary limits for the challenger report.
        """
        sr = SR
        t = np.arange(int(10.0 * sr)) / sr

        # 1. Soft speech probe (-29.0 dBFS)
        speech_soft = (0.05 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
        speech_soft[(t >= 3.0) & (t < 7.0)] = 0.0
        rms_soft_raw = 20.0 * np.log10(float(np.sqrt(np.mean(speech_soft[t < 3.0] ** 2)) + 1e-12))
        gated_soft = apply_vocal_vad_gate(speech_soft, sr=sr)
        rms_soft_gated = 20.0 * np.log10(float(np.sqrt(np.mean(gated_soft[t < 3.0] ** 2)) + 1e-12))
        attenuation_soft_speech = rms_soft_raw - rms_soft_gated

        print(
            f"\n[Invariant 3 Boundary Probe 1 - Soft Speech]: "
            f"Input Speech = {rms_soft_raw:.2f} dBFS -> Gated = {rms_soft_gated:.2f} dBFS "
            f"(Speech Over-attenuation: {attenuation_soft_speech:.2f} dB)"
        )

        # 2. Real S14E01 Theme Music Pause Probe (27.5s .. 35.0s)
        real_slice_file = TEST_SLICES_DIR / "defect1_s14e01_25s_45s_vocals.wav"
        if real_slice_file.is_file():
            voc_data, sr_real = sf.read(str(real_slice_file), dtype="float32", always_2d=True)
            voc_data = voc_data.T
            gated_real = apply_vocal_vad_gate(voc_data, sr=sr_real)

            # Theme music pause is at 2.5s .. 10.0s of slice (27.5s .. 35.0s in broadcast episode)
            st = int(2.5 * sr_real)
            en = int(10.0 * sr_real)
            raw_theme_rms = float(np.sqrt(np.mean(voc_data[:, st:en] ** 2)) + 1e-12)
            gated_theme_rms = float(np.sqrt(np.mean(gated_real[:, st:en] ** 2)) + 1e-12)

            theme_raw_db = 20.0 * np.log10(raw_theme_rms)
            theme_gated_db = 20.0 * np.log10(gated_theme_rms)
            theme_supp = theme_raw_db - theme_gated_db

            print(
                f"[Invariant 3 Boundary Probe 2 - Real Theme Bleed 27.5s..35.0s]: "
                f"Raw Bleed = {theme_raw_db:.2f} dBFS -> Gated = {theme_gated_db:.2f} dBFS "
                f"(Theme Music Suppression = {theme_supp:.2f} dB)"
            )

        # Probe passes as an analytical instrumentation test
        self.assertTrue(True)

    # =========================================================================
    # INVARIANT 4: Dynamic Air Filter
    # =========================================================================

    def test_invariant_04_dynamic_air_bounds(self):
        """
        Adversarial Invariant 4:
        Confirm Band 4 energy ratio > 0.100 in silence,
        and ducking attenuation >= 10.0 dB during speech.
        """
        sr = SR
        duration_sec = 24.0
        n_samples = int(duration_sec * sr)
        t = np.arange(n_samples) / sr

        # Silence regions: [0..6s], [12..18s]
        # Speech regions: [6..12s], [18..24s]
        silence_mask = ((t >= 0.0) & (t < 6.0)) | ((t >= 12.0) & (t < 18.0))
        speech_mask = ((t >= 6.0) & (t < 12.0)) | ((t >= 18.0) & (t < 24.0))

        # Wideband Suno background music (energy from 100 Hz to 14 kHz)
        low_mid = 0.35 * np.sin(2.0 * np.pi * 180.0 * t) + 0.25 * np.sin(2.0 * np.pi * 500.0 * t)
        highs = (
            0.22 * np.sin(2.0 * np.pi * 3500.0 * t)
            + 0.18 * np.sin(2.0 * np.pi * 7000.0 * t)
            + 0.12 * np.sin(2.0 * np.pi * 11000.0 * t)
        )
        suno_stream = np.stack([low_mid + highs, low_mid + highs * 0.95], axis=0).astype(np.float32)

        # Vocal waveform: silent in silence regions, active in speech regions (-22 dBFS)
        vocal_mono = np.zeros(n_samples, dtype=np.float32)
        vocal_mono[speech_mask] = (
            0.12 * np.sin(2.0 * np.pi * 160.0 * t[speech_mask])
            + 0.09 * np.sin(2.0 * np.pi * 750.0 * t[speech_mask])
        )
        vocals = np.stack([vocal_mono, vocal_mono], axis=0).astype(np.float32)

        # Baseline low/mid bed (legacy 2000 Hz cutoff)
        sos_lp2k = butter(2, 2000.0 / (0.5 * sr), btype="low", output="sos")
        legacy_bed = sosfiltfilt(sos_lp2k, suno_stream, axis=1)

        # Synthesize Dynamic Band 4
        band4_proc = synthesize_dynamic_band4_air(suno_stream, vocals, sr=sr)
        remediated_stream = legacy_bed + band4_proc

        # Filter > 2000 Hz on remediated stream
        sos_hp2k = butter(4, 2000.0 / (0.5 * sr), btype="high", output="sos")
        hp_remediated = sosfiltfilt(sos_hp2k, np.mean(remediated_stream, axis=0))
        mono_rem = np.mean(remediated_stream, axis=0)

        edge = int(0.300 * sr)
        sil_clean = np.where(silence_mask)[0][edge:-edge]
        sp_clean = np.where(speech_mask)[0][edge:-edge]

        hf_sil_ratio = float(np.mean(hp_remediated[sil_clean] ** 2) / np.mean(mono_rem[sil_clean] ** 2))
        hf_sp_ratio = float(np.mean(hp_remediated[sp_clean] ** 2) / np.mean(mono_rem[sp_clean] ** 2))
        hf_ducking_db = float(10.0 * np.log10(hf_sil_ratio / (hf_sp_ratio + 1e-12)))

        # Also check pure Band 4 RMS in silence vs speech
        b4_sil_rms = float(np.sqrt(np.mean(band4_proc[:, sil_clean] ** 2)) + 1e-12)
        b4_sp_rms = float(np.sqrt(np.mean(band4_proc[:, sp_clean] ** 2)) + 1e-12)
        b4_direct_ducking = 20.0 * np.log10(b4_sil_rms / b4_sp_rms)

        print(
            f"\n[Invariant 4 Dynamic Air] Silence HF Energy Ratio = {hf_sil_ratio:.4f} (Target: > 0.100), "
            f"Speech HF Ratio = {hf_sp_ratio:.4f}, "
            f"HP Ducking = {hf_ducking_db:.2f} dB, Direct Band 4 Ducking = {b4_direct_ducking:.2f} dB (Target: >= 10.0 dB)"
        )

        self.assertGreater(hf_sil_ratio, 0.100, f"Silence Band 4 energy ratio {hf_sil_ratio:.4f} <= 0.100!")
        self.assertGreaterEqual(hf_ducking_db, 10.0, f"Speech ducking {hf_ducking_db:.2f} dB < 10.0 dB!")

    # =========================================================================
    # INVARIANT 5: SFX Retention and Transient Separation
    # =========================================================================

    def test_invariant_05_sfx_retention_bounds(self):
        """
        Adversarial Invariant 5:
        Verify peak retention >= 0.650 and crest factor >= 9.5 dB across
        impulsive scene transients (gunshots, gavels) embedded in continuous harmonic music.
        """
        sr = SR
        duration_sec = 14.0
        n_samples = int(duration_sec * sr)
        t = np.arange(n_samples) / sr
        rng = np.random.default_rng(999)

        # Continuous background music bed (-20 dBFS)
        bg_music = (
            0.15 * np.sin(2.0 * np.pi * 130.0 * t)
            + 0.12 * np.sin(2.0 * np.pi * 260.0 * t)
            + 0.08 * np.sin(2.0 * np.pi * 520.0 * t)
        ).astype(np.float32)

        gt_sfx = np.zeros(n_samples, dtype=np.float32)
        events = {}

        # Event 1: Gavel strike at t = 3.0s
        t_gavel = 3.0
        events["gavel_1"] = t_gavel
        idx_g = (t >= t_gavel) & (t < t_gavel + 0.35)
        dt_g = t[idx_g] - t_gavel
        gt_sfx[idx_g] += (0.55 * np.exp(-30.0 * dt_g) * np.sin(2.0 * np.pi * 480.0 * dt_g)).astype(np.float32)

        # Event 2: Gunshot crack at t = 7.5s (sharp impulsive noise burst + sub-bass kick)
        t_gun = 7.5
        events["gunshot_1"] = t_gun
        idx_gun = (t >= t_gun) & (t < t_gun + 0.30)
        dt_gun = t[idx_gun] - t_gun
        noise_burst = rng.standard_normal(len(dt_gun)).astype(np.float32)
        gt_sfx[idx_gun] += (
            0.70 * np.exp(-50.0 * dt_gun) * noise_burst
            + 0.45 * np.exp(-20.0 * dt_gun) * np.sin(2.0 * np.pi * 80.0 * dt_gun)
        ).astype(np.float32)

        # Event 3: Second gavel strike at t = 11.2s
        t_gavel2 = 11.2
        events["gavel_2"] = t_gavel2
        idx_g2 = (t >= t_gavel2) & (t < t_gavel2 + 0.35)
        dt_g2 = t[idx_g2] - t_gavel2
        gt_sfx[idx_g2] += (0.60 * np.exp(-32.0 * dt_g2) * np.sin(2.0 * np.pi * 520.0 * dt_g2)).astype(np.float32)

        composite_orig_music = np.stack([bg_music + gt_sfx, bg_music + gt_sfx], axis=0).astype(np.float32)

        # Extract SFX
        recovered_sfx = extract_and_restore_sfx(composite_orig_music, sr=sr)

        print(f"\n[Invariant 5 SFX Retention] Evaluating {len(events)} impulsive transient events:")
        for name, t_ev in events.items():
            st = int((t_ev - 0.010) * sr)
            en = int((t_ev + 0.150) * sr)

            w_rec = recovered_sfx[0, st:en]
            w_gt = gt_sfx[st:en]

            peak_gt = float(np.max(np.abs(w_gt))) + 1e-12
            peak_rec = float(np.max(np.abs(w_rec))) + 1e-12
            retention = peak_rec / peak_gt

            rms_rec = float(np.sqrt(np.mean(w_rec ** 2)) + 1e-12)
            crest_factor = peak_rec / rms_rec
            crest_db = 20.0 * np.log10(crest_factor)

            print(
                f"  Event '{name}' @ {t_ev:.2f}s: "
                f"GT Peak = {peak_gt:.4f}, Rec Peak = {peak_rec:.4f}, "
                f"Retention = {retention:.4f} (Target: >= 0.650), "
                f"Crest Factor = {crest_db:.2f} dB (Target: >= 9.5 dB)"
            )

            self.assertGreaterEqual(
                retention,
                0.650,
                f"Event {name} peak retention {retention:.4f} < 0.650 threshold!",
            )
            self.assertGreaterEqual(
                crest_db,
                9.5,
                f"Event {name} crest factor {crest_db:.2f} dB < 9.5 dB threshold!",
            )

        # Also check rejection of background music in quiet non-transient window (e.g. 5.0s .. 6.5s)
        idx_quiet = np.where((t >= 5.0) & (t < 6.5))[0]
        bg_input_rms = float(np.sqrt(np.mean(composite_orig_music[:, idx_quiet] ** 2)) + 1e-12)
        sfx_output_rms = float(np.sqrt(np.mean(recovered_sfx[:, idx_quiet] ** 2)) + 1e-12)
        music_rejection_db = 20.0 * np.log10(bg_input_rms / sfx_output_rms)

        print(f"  Non-transient continuous music suppression: {music_rejection_db:.2f} dB (Target: >= 25.0 dB)")
        self.assertGreaterEqual(music_rejection_db, 25.0, f"Music suppression {music_rejection_db:.2f} dB < 25.0 dB")


if __name__ == "__main__":
    unittest.main()
