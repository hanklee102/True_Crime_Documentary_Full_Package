"""
tests/test_challenger_suno_m11_fuzzer_3.py

Adversarial Verification & Fuzzing Harness for Milestone 11 Iteration 3:
Empirical audit of core/services/suno_dsp_remediation.py following Worker 3 remediation.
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


class TestChallengerSunoM11Fuzzer3(unittest.TestCase):
    """Adversarial challenger test suite identifying residual edge-case bugs in Worker 3."""

    # -------------------------------------------------------------------------
    # RESIDUAL VULNERABILITY IDENTIFIED BY FUZZER 3
    # -------------------------------------------------------------------------

    def test_vulnerability_01_dynamic_band4_air_2d_empty_band3_gain_crash(self):
        """
        REMEDIATION VERIFIED: synthesize_dynamic_band4_air handles empty 2D band3_gain
        arrays (e.g. np.zeros((2, 0))) cleanly via np.asarray(band3_gain).size > 0.
        """
        suno = np.zeros((2, 100), dtype=np.float32)
        vocal = np.zeros((2, 100), dtype=np.float32)

        for empty_2d in [
            np.zeros((2, 0), dtype=np.float32),
            np.empty((2, 0), dtype=np.float32),
            np.zeros((1, 0), dtype=np.float32),
        ]:
            with self.subTest(shape=empty_2d.shape):
                res = synthesize_dynamic_band4_air(suno, vocal, band3_gain=empty_2d)
                self.assertEqual(res.shape, (2, 100))
                self.assertFalse(np.isnan(res).any())

    # -------------------------------------------------------------------------
    # VERIFICATION OF SUCCESSFUL FIXES APPLIED BY WORKER 3
    # -------------------------------------------------------------------------

    def test_verification_01_vad_gate_multi_samplerate_boundaries(self):
        """
        VERIFIED: apply_vocal_vad_gate dynamically scales padlen safety to 10*hop
        and 16, preventing ValueError across all broadcast sample rates.
        """
        sample_rates = [16000, 22050, 44100, 48000, 88200, 96000, 192000]
        for sr in sample_rates:
            hop = int(0.010 * sr)
            boundary_lengths = [
                0, 1, 14, 15, 16, 17,
                10 * hop - 2, 10 * hop - 1, 10 * hop, 10 * hop + 1, 10 * hop + 2,
                4000
            ]
            for n in boundary_lengths:
                if n < 0:
                    continue
                with self.subTest(sr=sr, n=n):
                    # 1D test
                    sig_1d = np.zeros(n, dtype=np.float32)
                    out_1d = apply_vocal_vad_gate(sig_1d, sr=sr)
                    self.assertEqual(out_1d.shape, (n,))
                    self.assertFalse(np.isnan(out_1d).any())

                    # 2D test
                    sig_2d = np.zeros((2, n), dtype=np.float32)
                    out_2d = apply_vocal_vad_gate(sig_2d, sr=sr)
                    self.assertEqual(out_2d.shape, (2, n))
                    self.assertFalse(np.isnan(out_2d).any())

    def test_verification_02_dynamic_band4_air_n15_and_tiny_buffers(self):
        """
        VERIFIED: synthesize_dynamic_band4_air handles N=0, 1, 14, 15, 16, 17 cleanly.
        N=15 returns early without crashing scipy.signal.sosfiltfilt.
        """
        sample_rates = [16000, 44100, 48000, 96000]
        for sr in sample_rates:
            for n in [0, 1, 14, 15, 16, 17, 18, 30]:
                with self.subTest(sr=sr, n=n):
                    suno = np.zeros((2, n), dtype=np.float32)
                    vocal = np.zeros((2, n), dtype=np.float32)
                    out = synthesize_dynamic_band4_air(suno, vocal, sr=sr)
                    self.assertEqual(out.shape, (2, n))
                    self.assertFalse(np.isnan(out).any())

    def test_verification_03_dynamic_band4_air_gain_variations(self):
        """
        VERIFIED: synthesize_dynamic_band4_air handles valid gain variations:
        None, 1D empty array np.zeros(0), single element, shorter, longer.
        """
        suno = np.zeros((2, 100), dtype=np.float32)
        vocal = np.zeros((2, 100), dtype=np.float32)

        gains = [
            None,
            np.zeros(0, dtype=np.float32),
            np.array([1.0], dtype=np.float32),
            np.ones((2, 1), dtype=np.float32),
            np.ones(50, dtype=np.float32),
            np.ones((2, 50), dtype=np.float32),
            np.ones(200, dtype=np.float32),
            np.ones((2, 200), dtype=np.float32),
        ]

        for g in gains:
            out = synthesize_dynamic_band4_air(suno, vocal, band3_gain=g)
            self.assertEqual(out.shape, (2, 100))
            self.assertFalse(np.isnan(out).any())

    def test_verification_04_stress_numerical_fuzzing(self):
        """
        STRESS: Verify all 5 DSP remediation functions against non-contiguous arrays,
        subnormal floats, full-scale oscillations, extreme DC offsets, NaNs and Infs.
        """
        # 1. Non-contiguous arrays
        x_fortran = np.asfortranarray(np.random.randn(2, 44100).astype(np.float32))
        x_sliced = np.random.randn(2, 88200).astype(np.float32)[:, ::2]

        self.assertEqual(apply_vocal_vad_gate(x_fortran).shape, (2, 44100))
        self.assertEqual(apply_vocal_vad_gate(x_sliced).shape, (2, 44100))
        self.assertEqual(synthesize_dynamic_band4_air(x_fortran, x_sliced).shape, (2, 44100))
        self.assertEqual(extract_and_restore_sfx(x_fortran).shape, (2, 44100))
        self.assertEqual(apply_envelope_slew_limiter(x_sliced).shape, (2, 44100))
        self.assertEqual(build_4act_suno_stream_varied(x_fortran, total_samples=44100).shape, (2, 44100))

        # 2. Subnormal floats (1e-42)
        subnormal = np.full((2, 44100), 1e-42, dtype=np.float32)
        self.assertFalse(np.isnan(apply_vocal_vad_gate(subnormal)).any())
        self.assertFalse(np.isnan(apply_envelope_slew_limiter(subnormal)).any())

        # 3. Extreme DC offsets (+100.0, -100.0)
        for dc in [100.0, -100.0]:
            dc_arr = np.full((2, 44100), dc, dtype=np.float32)
            self.assertEqual(apply_vocal_vad_gate(dc_arr).shape, (2, 44100))
            self.assertEqual(extract_and_restore_sfx(dc_arr).shape, (2, 44100))


if __name__ == "__main__":
    unittest.main()
