"""
tests/test_suno_dsp_fuzzer.py

Adversarial Stress Testing & Fuzzing Harness for Suno DSP Remediation (core/services/suno_dsp_remediation.py).
Evaluates numerical stability (0 NaN, 0 Inf, 0 uncaught exceptions) under extreme signals:
- Complete digital silence (1D & 2D, zeros)
- Extreme DC offsets (+1.0, -1.0, +10.0, -10.0)
- Full-scale Nyquist oscillations (alternating +1.0, -1.0 at Fs/2)
- High-crest noise bursts (white & pink noise)
- Tiny arrays (< 100 samples)
- Massive arrays (> 5M samples)
- Pathological edge cases: step functions (0 -> 10,000), negative gains, stem length mismatches, and cue length bounds.
"""

from __future__ import annotations

import unittest
import numpy as np
from core.services.suno_dsp_remediation import (
    SR,
    apply_vocal_vad_gate,
    apply_envelope_slew_limiter,
    build_4act_suno_stream_varied,
    synthesize_dynamic_band4_air,
    extract_and_restore_sfx,
)


def assert_finite(test_case: unittest.TestCase, arr: np.ndarray, name: str = "Array") -> None:
    """Oracle asserting zero NaN and zero Inf values in output arrays."""
    nan_count = int(np.isnan(arr).sum())
    inf_count = int(np.isinf(arr).sum())
    test_case.assertEqual(nan_count, 0, f"{name} contains {nan_count} NaN values!")
    test_case.assertEqual(inf_count, 0, f"{name} contains {inf_count} Inf values!")


class TestSunoDspAdversarialFuzzer(unittest.TestCase):
    """Adversarial fuzzer suite testing numerical stability and boundary conditions."""

    def test_01_fuzz_pure_digital_silence(self):
        """Fuzz all DSP functions with pure digital silence (1D and 2D zeros)."""
        n = SR  # 1 second
        silence_1d = np.zeros(n, dtype=np.float32)
        silence_2d = np.zeros((2, n), dtype=np.float32)

        # 1. VAD Gate on silence
        out_vad_1d = apply_vocal_vad_gate(silence_1d, sr=SR)
        assert_finite(self, out_vad_1d, "VAD Gate 1D silence")
        self.assertEqual(out_vad_1d.shape, silence_1d.shape)
        self.assertAlmostEqual(float(np.max(np.abs(out_vad_1d))), 0.0, places=5)

        out_vad_2d = apply_vocal_vad_gate(silence_2d, sr=SR)
        assert_finite(self, out_vad_2d, "VAD Gate 2D silence")
        self.assertEqual(out_vad_2d.shape, silence_2d.shape)

        # 2. Slew Limiter on silence (zero gain)
        out_slew_1d = apply_envelope_slew_limiter(silence_1d, sr=SR)
        assert_finite(self, out_slew_1d, "Slew Limiter 1D silence")
        self.assertEqual(out_slew_1d.shape, silence_1d.shape)
        # Should stay bounded at minimum floor (1e-4)
        self.assertTrue(np.all(out_slew_1d >= 1e-5))

        out_slew_2d = apply_envelope_slew_limiter(silence_2d, sr=SR)
        assert_finite(self, out_slew_2d, "Slew Limiter 2D silence")

        # 3. Dynamic Band 4 Air on silence
        out_air = synthesize_dynamic_band4_air(silence_2d, silence_2d, sr=SR)
        assert_finite(self, out_air, "Band 4 Air silence")
        self.assertEqual(out_air.shape, silence_2d.shape)

        # 4. SFX Transient extraction on silence
        out_sfx_1d = extract_and_restore_sfx(silence_1d, sr=SR)
        assert_finite(self, out_sfx_1d, "SFX 1D silence")
        self.assertEqual(float(np.max(np.abs(out_sfx_1d))), 0.0)

        out_sfx_2d = extract_and_restore_sfx(silence_2d, sr=SR)
        assert_finite(self, out_sfx_2d, "SFX 2D silence")

    def test_02_fuzz_extreme_dc_offsets(self):
        """Fuzz with extreme DC offsets (+1.0, -1.0, +10.0, -10.0)."""
        n = SR
        dc_levels = [1.0, -1.0, 10.0, -10.0]

        for dc in dc_levels:
            sig_1d = np.full(n, dc, dtype=np.float32)
            sig_2d = np.full((2, n), dc, dtype=np.float32)

            # VAD Gate: Bandpass (200-3600Hz) must reject pure DC
            out_vad = apply_vocal_vad_gate(sig_1d, sr=SR)
            assert_finite(self, out_vad, f"VAD Gate DC={dc}")

            # Slew limiter on DC gain
            out_slew = apply_envelope_slew_limiter(sig_1d, sr=SR)
            assert_finite(self, out_slew, f"Slew Limiter DC={dc}")

            # Band 4 Air: Bandpass (2000-16000Hz) rejects DC
            out_air = synthesize_dynamic_band4_air(sig_2d, sig_2d, sr=SR)
            assert_finite(self, out_air, f"Band 4 Air DC={dc}")
            # Steady state DC output through 2000Hz bandpass should be virtually 0
            self.assertLess(float(np.max(np.abs(out_air[:, int(0.2 * n):]))), 1e-3)

            # SFX: 30Hz high-pass filter rejects DC
            out_sfx = extract_and_restore_sfx(sig_1d, sr=SR)
            assert_finite(self, out_sfx, f"SFX DC={dc}")
            self.assertLess(float(np.max(np.abs(out_sfx[int(0.2 * n):]))), 1e-3)

    def test_03_fuzz_full_scale_nyquist_oscillations(self):
        """Fuzz with full-scale Nyquist frequency oscillations (alternating +1.0, -1.0 at Fs/2)."""
        n = SR
        nyquist_1d = np.tile(np.array([1.0, -1.0], dtype=np.float32), n // 2)
        nyquist_2d = np.stack([nyquist_1d, -nyquist_1d])

        # VAD Gate: Bandpass (200-3600Hz) should attenuate Nyquist (22050Hz)
        out_vad = apply_vocal_vad_gate(nyquist_1d, sr=SR)
        assert_finite(self, out_vad, "VAD Gate Nyquist")

        # Slew limiter
        out_slew = apply_envelope_slew_limiter(nyquist_1d, sr=SR)
        assert_finite(self, out_slew, "Slew Limiter Nyquist")

        # Band 4 Air: Bandpass (2000-16000Hz) attenuates 22050Hz
        out_air = synthesize_dynamic_band4_air(nyquist_2d, nyquist_2d, sr=SR)
        assert_finite(self, out_air, "Band 4 Air Nyquist")

        # SFX
        out_sfx = extract_and_restore_sfx(nyquist_1d, sr=SR)
        assert_finite(self, out_sfx, "SFX Nyquist")

    def test_04_fuzz_high_crest_noise_bursts(self):
        """Fuzz with high-crest white noise and impulsive spikes."""
        n = SR * 2
        np.random.seed(1337)
        noise = (np.random.randn(n) * 0.2).astype(np.float32)
        # Inject sparse severe spikes (crest factor > 20 dB)
        spike_indices = [int(0.2 * n), int(0.5 * n), int(0.8 * n)]
        for idx in spike_indices:
            noise[idx] = 1.0
            noise[idx + 1] = -1.0

        out_vad = apply_vocal_vad_gate(noise, sr=SR)
        assert_finite(self, out_vad, "VAD Gate Noise Burst")

        out_slew = apply_envelope_slew_limiter(np.abs(noise), sr=SR)
        assert_finite(self, out_slew, "Slew Limiter Noise Burst")

        noise_2d = np.stack([noise, noise])
        out_air = synthesize_dynamic_band4_air(noise_2d, noise_2d, sr=SR)
        assert_finite(self, out_air, "Band 4 Air Noise Burst")

        out_sfx = extract_and_restore_sfx(noise, sr=SR)
        assert_finite(self, out_sfx, "SFX Noise Burst")

    def test_05_fuzz_massive_arrays_5m_samples(self):
        """Fuzz with large arrays (> 5,000,000 samples, ~120s @ 44.1kHz)."""
        n_samples = 5_292_000  # Exactly 120s
        large_wave = np.zeros(n_samples, dtype=np.float32)
        large_wave[SR * 10 : SR * 15] = 0.5  # 5s burst in middle

        out_vad = apply_vocal_vad_gate(large_wave, sr=SR)
        assert_finite(self, out_vad, "VAD Gate 5M samples")
        self.assertEqual(len(out_vad), n_samples)

        out_slew = apply_envelope_slew_limiter(large_wave, sr=SR)
        assert_finite(self, out_slew, "Slew Limiter 5M samples")
        self.assertEqual(len(out_slew), n_samples)

        large_2d = np.stack([large_wave, large_wave])
        out_air = synthesize_dynamic_band4_air(large_2d, large_2d, sr=SR)
        assert_finite(self, out_air, "Band 4 Air 5M samples")
        self.assertEqual(out_air.shape, (2, n_samples))

    def test_06_fuzz_slew_limiter_pathological_step_and_bounds(self):
        """Stress-test slew limiter on massive step function (0 -> 10,000 -> 0) and negative gain."""
        sr = 44100
        n = 3 * sr
        raw_gain = np.ones(n, dtype=np.float32) * 1e-4
        raw_gain[sr : 2 * sr] = 10000.0  # Massive 160 dB jump

        smooth = apply_envelope_slew_limiter(raw_gain, s_rise=15.0, s_fall=14.0, ctrl_hz=200.0, sr=sr)
        assert_finite(self, smooth, "Slew Limiter Step Function")

        # Check maximum delta across all sliding 180ms windows
        w = int(0.180 * sr)
        smooth_db = 20.0 * np.log10(np.maximum(smooth, 1e-12))
        deltas = np.abs(smooth_db[w:] - smooth_db[:-w])
        max_delta = float(np.max(deltas))

        # Must satisfy strict <= 3.00 dB limit (ideal bound is 2.70 dB)
        self.assertLessEqual(max_delta, 3.00, f"Slew rate violation: max delta was {max_delta:.4f} dB > 3.00 dB!")
        self.assertAlmostEqual(max_delta, 2.70, delta=0.05)

        # Test negative gain clamping on array >= hop length
        neg_gain_long = np.full(sr, -10.0, dtype=np.float32)
        out_neg_long = apply_envelope_slew_limiter(neg_gain_long, sr=sr)
        assert_finite(self, out_neg_long, "Slew Limiter Negative Gain (Long)")
        self.assertTrue(np.all(out_neg_long >= 1e-5))

        # Remediation verification on sub-hop length: when len < hop (220 samples),
        # num_ctrl == 0, gain must be clamped to positive floor >= 1e-4.
        sub_hop_neg = np.array([-10.0, -1.0, 0.0, 1.0], dtype=np.float32)
        out_sub_hop = apply_envelope_slew_limiter(sub_hop_neg, sr=sr)
        assert_finite(self, out_sub_hop, "Slew Limiter Sub-Hop")
        self.assertTrue(np.all(out_sub_hop >= 1e-4), "Sub-hop array must be clamped to positive floor >= 1e-4")
        self.assertEqual(len(out_sub_hop), len(sub_hop_neg))

    def test_07_fuzz_vocal_vad_gate_zero_vs_continuous_high_energy(self):
        """Stress-test vocal VAD gate with zero-energy vs 0 dBFS continuous full-scale audio."""
        sr = 44100
        t = np.arange(sr * 2) / sr
        sine_full = np.sin(2 * np.pi * 1000 * t).astype(np.float32)  # 0 dBFS continuous sine

        out_sine = apply_vocal_vad_gate(sine_full, sr=sr)
        assert_finite(self, out_sine, "VAD Gate Continuous Sine")
        # Continuous vocal speech must stay open (no unwanted attenuation)
        peak_ratio = float(np.max(np.abs(out_sine[int(0.5 * sr) :])) / np.max(np.abs(sine_full)))
        self.assertGreaterEqual(peak_ratio, 0.95)

    def test_08_fuzz_extract_sfx_transient_clipping(self):
        """Stress-test SFX extraction for transient preservation and over-unity pass-through."""
        sr = 44100
        gunshot = np.zeros(sr, dtype=np.float32)
        impulse_len = int(0.02 * sr)
        gunshot[1000 : 1000 + impulse_len] = np.exp(-np.linspace(0, 10, impulse_len))

        # Unity input: Specification requires retention >= 0.65 (65%)
        out_unity = extract_and_restore_sfx(gunshot, sr=sr)
        assert_finite(self, out_unity, "SFX Unity Gunshot")
        unity_peak = float(np.max(np.abs(out_unity)))
        self.assertGreaterEqual(unity_peak, 0.65, f"Peak retention was {unity_peak:.4f} < 0.650")
        self.assertLessEqual(unity_peak, 1.05)

        # Over-unity input (1.5 peak)
        out_hot = extract_and_restore_sfx(gunshot * 1.5, sr=sr)
        assert_finite(self, out_hot, "SFX Hot Gunshot")
        hot_peak = float(np.max(np.abs(out_hot)))
        # Demonstrates linear transient extraction without clipping
        self.assertAlmostEqual(hot_peak / unity_peak, 1.5, places=2)

    def test_09_remediated_tiny_arrays_vad_gate_no_crash(self):
        """
        REMEDIATION VERIFICATION: apply_vocal_vad_gate handles tiny arrays (< 3970 samples)
        with 0 uncaught exceptions and preserves shape.
        """
        tiny_lengths = [0, 1, 10, 50, 99, 100, 500, 1000, 3969]
        for n in tiny_lengths:
            sig = np.zeros(n, dtype=np.float32)
            out = apply_vocal_vad_gate(sig, sr=SR)
            assert_finite(self, out, f"VAD gate on N={n}")
            self.assertEqual(out.shape, sig.shape)

    def test_10_remediated_tiny_arrays_band4_and_sfx_no_crash(self):
        """
        REMEDIATION VERIFICATION: Band 4 Air (< 15 samples) and SFX (< 10 samples)
        handle tiny arrays with 0 uncaught exceptions.
        """
        for n in [0, 1, 10]:
            sig_2d = np.zeros((2, n), dtype=np.float32)
            out = synthesize_dynamic_band4_air(sig_2d, sig_2d, sr=SR)
            assert_finite(self, out, f"Band 4 Air on N={n}")
            self.assertEqual(out.shape, sig_2d.shape)

        for n in [0, 1]:
            sig_1d = np.zeros(n, dtype=np.float32)
            out = extract_and_restore_sfx(sig_1d, sr=SR)
            assert_finite(self, out, f"SFX on N={n}")
            self.assertEqual(out.shape, sig_1d.shape)

    def test_11_remediated_mismatched_stem_lengths_handled_safely(self):
        """
        REMEDIATION VERIFICATION: synthesize_dynamic_band4_air aligns stem lengths
        and executes with 0 uncaught exceptions when vocal < suno or suno < vocal.
        """
        suno = np.zeros((2, 2 * SR), dtype=np.float32)  # 2.0s
        vocal = np.zeros((2, 1 * SR), dtype=np.float32)  # 1.0s (shorter)
        out = synthesize_dynamic_band4_air(suno, vocal, sr=SR)
        assert_finite(self, out, "Band 4 Air mismatched stems")
        self.assertEqual(out.shape[1], min(suno.shape[1], vocal.shape[1]))
        self.assertEqual(out.shape[0], 2)

    def test_12_remediated_short_cue_infinite_loop_hazard_resolved(self):
        """
        REMEDIATION VERIFICATION: build_4act_suno_stream_varied executes cleanly on short cues
        (<= 2.5s) without infinite loop and returns valid stream.
        """
        short_cue = np.zeros((2, int(2.0 * SR)), dtype=np.float32)  # 2.0s < 2.5s
        out = build_4act_suno_stream_varied(short_cue, total_samples=int(5.0 * SR), sr=SR)
        assert_finite(self, out, "Short cue varied stream")
        self.assertEqual(out.shape, (2, int(5.0 * SR)))


if __name__ == "__main__":
    unittest.main()
