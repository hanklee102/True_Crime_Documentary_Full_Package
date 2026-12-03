"""
tests/test_challenger_suno_m11_fuzzer_2.py

Adversarial Verification & Fuzzing Harness for Milestone 11 Iteration 2:
Empirical audit of core/services/suno_dsp_remediation.py following Worker 2 remediation.
"""

from __future__ import annotations

import time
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


class TestChallengerSunoM11Fuzzer2(unittest.TestCase):
    """Adversarial challenger test suite identifying residual edge-case bugs."""

    # -------------------------------------------------------------------------
    # RESIDUAL VULNERABILITIES IDENTIFIED BY FUZZER 2
    # -------------------------------------------------------------------------

    def test_vulnerability_01_vad_gate_sr48k_padlen_crash(self):
        """
        REMEDIATION VERIFIED: apply_vocal_vad_gate handles broadcast standard
        sr=48000, 88200, 96000 for buffers of length 4000..4800 samples without crashing.
        """
        for sr in [48000, 88200, 96000]:
            sig = np.zeros(4000, dtype=np.float32)
            out = apply_vocal_vad_gate(sig, sr=sr)
            self.assertEqual(out.shape, sig.shape)
            self.assertFalse(np.isnan(out).any())

    def test_vulnerability_02_dynamic_band4_air_off_by_one_n15_crash(self):
        """
        REMEDIATION VERIFIED: synthesize_dynamic_band4_air handles min_len == 15
        without filter padlen crash.
        """
        suno = np.zeros((2, 15), dtype=np.float32)
        vocal = np.zeros((2, 15), dtype=np.float32)
        out = synthesize_dynamic_band4_air(suno, vocal)
        self.assertEqual(out.shape, (2, 15))
        self.assertFalse(np.isnan(out).any())

    def test_vulnerability_03_dynamic_band4_air_empty_band3_gain_crash(self):
        """
        REMEDIATION VERIFIED: synthesize_dynamic_band4_air handles empty band3_gain
        (len == 0) without empty axis padding crash.
        """
        suno = np.zeros((2, 100), dtype=np.float32)
        vocal = np.zeros((2, 100), dtype=np.float32)
        empty_gain = np.zeros(0, dtype=np.float32)
        out = synthesize_dynamic_band4_air(suno, vocal, band3_gain=empty_gain)
        self.assertEqual(out.shape, (2, 100))
        self.assertFalse(np.isnan(out).any())

    # -------------------------------------------------------------------------
    # VERIFIED RESOLUTIONS FROM WORKER 2
    # -------------------------------------------------------------------------

    def test_verified_01_vad_gate_sr44k_tiny_arrays_handled(self):
        """Verify that at sr=44100, arrays < 4000 samples return early without crashing."""
        for n in [0, 1, 10, 100, 1000, 3999]:
            sig = np.zeros(n, dtype=np.float32)
            out = apply_vocal_vad_gate(sig, sr=44100)
            self.assertEqual(out.shape, sig.shape)
            self.assertFalse(np.isnan(out).any())

    def test_verified_02_dynamic_band4_air_stem_length_alignment(self):
        """Verify stem length discrepancy alignment when suno != vocal."""
        suno = np.zeros((2, 88200), dtype=np.float32)
        vocal = np.zeros((2, 44100), dtype=np.float32)
        out = synthesize_dynamic_band4_air(suno, vocal)
        self.assertEqual(out.shape, (2, 44100))
        self.assertFalse(np.isnan(out).any())

    def test_verified_03_dynamic_band4_air_2d_gain_broadcasting(self):
        """Verify that passing 2D band3_gain preserves strictly 2D output shape (2, N)."""
        suno = np.zeros((2, 44100), dtype=np.float32)
        vocal = np.zeros((2, 44100), dtype=np.float32)
        b3_gain = np.ones((2, 44100), dtype=np.float32)
        out = synthesize_dynamic_band4_air(suno, vocal, band3_gain=b3_gain)
        self.assertEqual(out.shape, (2, 44100))

    def test_verified_04_short_cues_no_infinite_loop(self):
        """Verify build_4act_suno_stream_varied terminates cleanly on cues <= 2.5s."""
        short_cue = np.zeros((2, int(1.5 * SR)), dtype=np.float32)  # 1.5s
        t0 = time.perf_counter()
        out = build_4act_suno_stream_varied(short_cue, total_samples=int(5.0 * SR), sr=SR)
        t1 = time.perf_counter()
        self.assertEqual(out.shape, (2, int(5.0 * SR)))
        self.assertLess(t1 - t0, 3.0, "Execution took too long; potential hang!")

    def test_verified_05_sfx_vectorized_execution_speed(self):
        """Verify execution speed of vectorized extract_and_restore_sfx on 5.292M samples."""
        n_samples = 5_292_000
        sig = np.zeros(n_samples, dtype=np.float32)
        sig[1000:1500] = 1.0  # transient

        t0 = time.perf_counter()
        out = extract_and_restore_sfx(sig, sr=SR)
        t1 = time.perf_counter()
        elapsed = t1 - t0

        self.assertEqual(out.shape, sig.shape)
        self.assertFalse(np.isnan(out).any())
        self.assertLess(elapsed, 10.0, f"Vectorized SFX took {elapsed:.2f}s > 10.0s!")

    # -------------------------------------------------------------------------
    # NUMERICAL STABILITY & FUZZING SWEEP
    # -------------------------------------------------------------------------

    def test_fuzz_subnormal_floats(self):
        """Fuzz all functions with IEEE 754 subnormal floats (1e-42)."""
        subnormal = np.float32(1e-42)
        n = 44100
        arr_1d = np.full(n, subnormal, dtype=np.float32)
        arr_2d = np.full((2, n), subnormal, dtype=np.float32)

        out_vad = apply_vocal_vad_gate(arr_1d)
        self.assertFalse(np.isnan(out_vad).any())
        self.assertFalse(np.isinf(out_vad).any())

        out_slew = apply_envelope_slew_limiter(arr_1d)
        self.assertFalse(np.isnan(out_slew).any())
        self.assertFalse(np.isinf(out_slew).any())

        out_stream = build_4act_suno_stream_varied(arr_2d, total_samples=n)
        self.assertFalse(np.isnan(out_stream).any())
        self.assertFalse(np.isinf(out_stream).any())

        out_air = synthesize_dynamic_band4_air(arr_2d, arr_2d)
        self.assertFalse(np.isnan(out_air).any())
        self.assertFalse(np.isinf(out_air).any())

        out_sfx = extract_and_restore_sfx(arr_1d)
        self.assertFalse(np.isnan(out_sfx).any())
        self.assertFalse(np.isinf(out_sfx).any())

    def test_fuzz_extreme_amplitudes(self):
        """Fuzz all functions with extreme amplitudes from 1e-12 to 1e6."""
        for amp in [1e-12, 1e-6, 1e2, 1e4, 1e6]:
            n = 44100
            arr_1d = (np.sin(np.linspace(0, 50, n)) * amp).astype(np.float32)
            arr_2d = np.stack([arr_1d, arr_1d])

            out_vad = apply_vocal_vad_gate(arr_1d)
            self.assertFalse(np.isnan(out_vad).any(), f"VAD NaN at amp={amp}")
            self.assertFalse(np.isinf(out_vad).any(), f"VAD Inf at amp={amp}")

            out_slew = apply_envelope_slew_limiter(arr_1d)
            self.assertFalse(np.isnan(out_slew).any(), f"Slew NaN at amp={amp}")
            self.assertFalse(np.isinf(out_slew).any(), f"Slew Inf at amp={amp}")

            out_air = synthesize_dynamic_band4_air(arr_2d, arr_2d)
            self.assertFalse(np.isnan(out_air).any(), f"Air NaN at amp={amp}")
            self.assertFalse(np.isinf(out_air).any(), f"Air Inf at amp={amp}")

            out_sfx = extract_and_restore_sfx(arr_1d)
            self.assertFalse(np.isnan(out_sfx).any(), f"SFX NaN at amp={amp}")
            self.assertFalse(np.isinf(out_sfx).any(), f"SFX Inf at amp={amp}")


if __name__ == "__main__":
    unittest.main()
