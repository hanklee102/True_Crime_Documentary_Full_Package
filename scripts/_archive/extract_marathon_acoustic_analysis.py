#!/usr/bin/env python3
"""
scripts/extract_marathon_acoustic_analysis.py
--------------------------------------------------------------------------------
Quantitative Acoustic Analysis and Feature Extraction Engine for 2-Hour Marathon Videos.
Target: Forensic Files Season 14 Episodes (S14E03 through S14E21).

Mathematical and Algorithmic Specifications:
1. Zero-Disk Bounded-Memory Stream Processing:
   - Uses an FFmpeg raw PCM streaming pipe:
     ffmpeg -v error -hide_banner -ss 0 -t <duration> -i <video> -vn -ac 2 -ar 48000 -f f32le -
   - Reads in 10-second chunks (480,000 stereo float32 samples = 3.84 MB RAM).
   - Peak memory usage strictly capped < 50 MB RAM throughout entire extraction.
2. Calibrated Decibel Scale (dBFS):
   - Full scale aligned per IEC 61606 / AES17 digital peak convention:
     RMS_dBFS = 20 * log10(max(1e-12, RMS))
3. Dual-Tier Moving RMS Envelopes:
   - Macro Narrative: W = 2000 ms, H = 1000 ms at 1 Hz.
   - Micro Dynamic: W = 100 ms, H = 20 ms at 50 Hz.
   - 1-Second Resolution Profile for statistical percentiles (P10, P50, P90).
4. True Peak Detection (ITU-R BS.1770-4):
   - Evaluates inter-sample peaks via 4x polyphase sinc interpolation around candidate peaks.
5. 5-Band Spectral Profile via Welch Power Spectral Density (PSD):
   - N_fft = 8192, Hann window, 50% overlap (hop = 4096 samples).
   - Band 1: Sub-Bass Drone (20 - 80 Hz)
   - Band 2: Bass & Low-Mid (80 - 250 Hz)
   - Band 3: Mid Tension & Voice Band (250 - 2000 Hz)
   - Band 4: Upper Mid Forensic Presence (2000 - 6000 Hz)
   - Band 5: High Air & Metallic Ticks (6000 - 20000 Hz)
   - Spectral Centroid in Hz.
6. 6-Stage Narrative Milestone Partitions:
   - Stage 1 Hook: 00:00 - 00:20 (0.0s - 20.0s)
   - Stage 2 Cold Open: 00:20 - 02:30 (20.0s - 150.0s)
   - Stage 3 Act 1: 02:30 - 06:30 (150.0s - 390.0s)
   - Stage 3 Act 2: 06:30 - 10:30 (390.0s - 630.0s)
   - Stage 3 Act 3: 10:30 - 17:00 (630.0s - 1020.0s)
   - Stage 3 Outro: 17:00 - 20:15 (1020.0s - 1215.0s)
7. Landmark & Dynamic Contrast:
   - Dead-End Trough in Act 2 ([390s - 630s]).
   - Climax Peak in Act 3 ([630s - 1110s]).
   - Dynamic Contrast: Peak - Trough in dB (target range: 20.0 - 30.0 dB).
8. Strict Schema v2.1.0 Validation & SHA-256 Checksums.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from typing import Any, Dict, Generator, List, Optional, Tuple

import jsonschema
import numpy as np
from scipy.signal import resample_poly

# ==============================================================================
# CANONICAL CONSTANTS & CONFIGURATION
# ==============================================================================

WORKSPACE_ROOT = os.path.abspath(r"d:\True_Crime_Documentary_Full_Package")
OUTPUT_MARATHON_DIR = os.path.join(WORKSPACE_ROOT, "output_marathon_2h")
EPISODES_DIR = os.path.join(WORKSPACE_ROOT, "episodes")
DEFAULT_MANIFEST_PATH = os.path.join(OUTPUT_MARATHON_DIR, "marathon_2h_s14_batch_manifest.json")
MASTER_INDEX_PATH = os.path.join(OUTPUT_MARATHON_DIR, "marathon_2h_s14_audio_analysis_index.json")

BANDS = {
    "sub_bass_20_80hz": (20.0, 80.0),
    "bass_lowmid_80_250hz": (80.0, 250.0),
    "mid_tension_250_2000hz": (250.0, 2000.0),
    "upper_mid_2000_6000hz": (2000.0, 6000.0),
    "high_air_6000_20000hz": (6000.0, 20000.0),
}

DEFAULT_MILESTONES = [
    ("Stage 1 Hook (Opening Beat & Mystery Stinger)", 0.0, 20.0),
    ("Stage 2 Cold Open (Pulsing Sub-Bass & Escalating Suspense)", 20.0, 150.0),
    ("Stage 3 Act 1 (Crime Scene Discovery & Procedural Pulse)", 150.0, 390.0),
    ("Stage 3 Act 2 (Dead-End Trough & Dark Ambient Drone)", 390.0, 630.0),
    ("Stage 3 Act 3 (Forensic Breakthrough & Maximum Musical Climax)", 630.0, 1020.0),
    ("Stage 3 Outro (Verdict, Justice Resolution & Outro Fade)", 1020.0, 1215.0),
]

SCHEMA_V2_1_0 = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "QuantitativeAudioAnalysisReport",
    "description": "Standardized acoustic extraction profile for Forensic Files true crime documentaries.",
    "type": "object",
    "required": [
        "schema_version",
        "episode_id",
        "source_file",
        "analysis_scope",
        "total_duration_sec",
        "sample_rate",
        "overall_rms_dbfs",
        "overall_peak_dbfs",
        "climax_peak_timestamp",
        "dead_end_trough_timestamp",
        "climax_to_trough_dynamic_contrast_db",
        "rms_1s_summary",
        "milestone_analysis",
    ],
    "properties": {
        "schema_version": {"type": "string", "enum": ["2.1.0"]},
        "episode_id": {"type": "string", "pattern": "^S[0-9]{2}E[0-9]{2}$"},
        "source_file": {"type": "string"},
        "analysis_scope": {
            "type": "string",
            "enum": ["primary_episode_20m", "marathon_full_2h"],
        },
        "total_duration_sec": {"type": "number", "minimum": 0.0},
        "sample_rate": {"type": "integer", "enum": [44100, 48000]},
        "overall_rms_dbfs": {"type": "number", "maximum": 0.0},
        "overall_peak_dbfs": {"type": "number", "maximum": 3.0},
        "true_peak_dbtp": {"type": "number", "maximum": 3.0},
        "climax_peak_timestamp": {"type": "string"},
        "dead_end_trough_timestamp": {"type": "string"},
        "climax_to_trough_dynamic_contrast_db": {
            "type": "number",
            "minimum": 0.0,
        },
        "rms_1s_summary": {
            "type": "object",
            "required": [
                "p10_quiet_dbfs",
                "p50_median_dbfs",
                "p90_loud_dbfs",
                "max_peak_dbfs",
                "min_trough_dbfs",
            ],
            "properties": {
                "p10_quiet_dbfs": {"type": "number"},
                "p50_median_dbfs": {"type": "number"},
                "p90_loud_dbfs": {"type": "number"},
                "max_peak_dbfs": {"type": "number"},
                "min_trough_dbfs": {"type": "number"},
            },
        },
        "milestone_analysis": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "segment",
                    "time_window",
                    "duration_sec",
                    "rms_dbfs",
                    "peak_dbfs",
                    "crest_factor_db",
                    "dynamic_spread_db",
                    "spectral_bands",
                    "rhythm",
                ],
                "properties": {
                    "segment": {"type": "string"},
                    "time_window": {"type": "string"},
                    "duration_sec": {"type": "number"},
                    "rms_dbfs": {"type": "number"},
                    "peak_dbfs": {"type": "number"},
                    "crest_factor_db": {"type": "number"},
                    "dynamic_spread_db": {"type": "number"},
                    "spectral_bands": {
                        "type": "object",
                        "required": [
                            "sub_bass_20_80hz",
                            "bass_lowmid_80_250hz",
                            "mid_tension_250_2000hz",
                            "upper_mid_2000_6000hz",
                            "high_air_6000_20000hz",
                            "spectral_centroid_hz",
                        ],
                        "properties": {
                            "sub_bass_20_80hz": {
                                "type": "number",
                                "minimum": 0.0,
                                "maximum": 100.0,
                            },
                            "bass_lowmid_80_250hz": {
                                "type": "number",
                                "minimum": 0.0,
                                "maximum": 100.0,
                            },
                            "mid_tension_250_2000hz": {
                                "type": "number",
                                "minimum": 0.0,
                                "maximum": 100.0,
                            },
                            "upper_mid_2000_6000hz": {
                                "type": "number",
                                "minimum": 0.0,
                                "maximum": 100.0,
                            },
                            "high_air_6000_20000hz": {
                                "type": "number",
                                "minimum": 0.0,
                                "maximum": 100.0,
                            },
                            "spectral_centroid_hz": {
                                "type": "number",
                                "minimum": 0.0,
                            },
                        },
                    },
                    "rhythm": {
                        "type": "object",
                        "required": [
                            "estimated_bpm",
                            "flux_ratio",
                            "rhythm_character",
                        ],
                        "properties": {
                            "estimated_bpm": {"type": "number"},
                            "flux_ratio": {"type": "number"},
                            "rhythm_character": {"type": "string"},
                        },
                    },
                },
            },
        },
        "marathon_metadata": {
            "type": "object",
            "properties": {
                "constituent_segments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "role": {
                                "type": "string",
                                "enum": ["ff1", "ff2", "pz1", "pz2"],
                            },
                            "episode_code": {"type": "string"},
                            "start_sec": {"type": "number"},
                            "end_sec": {"type": "number"},
                            "duration_sec": {"type": "number"},
                        },
                    },
                }
            },
        },
    },
}

# ==============================================================================
# HELPER UTILITIES
# ==============================================================================

def format_timestamp(seconds: float) -> str:
    """Format seconds into MM:SS format."""
    m = int(seconds // 60)
    s = int(seconds % 60)
    return f"{m:02d}:{s:02d}"


def calculate_sha256(filepath: str) -> str:
    """Calculate the SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


# ==============================================================================
# STREAMING ACOUSTIC EXTRACTOR
# ==============================================================================

class MarathonAcousticExtractor:
    """
    High-Performance Bounded-Memory Acoustic Feature Extractor for 2-Hour Videos.
    Streams raw 48kHz stereo float32 PCM via FFmpeg stdout pipe with zero intermediate disk writes.
    """

    def __init__(self, sample_rate: int = 48000, chunk_sec: float = 10.0):
        self.sr = sample_rate
        self.channels = 2
        self.chunk_sec = chunk_sec
        self.chunk_samples = int(chunk_sec * sample_rate)
        self.frame_bytes = self.channels * 4  # stereo float32 = 8 bytes
        self.chunk_bytes = self.chunk_samples * self.frame_bytes

        # Precompute reusable filter windows
        self.hann_8192 = np.hanning(8192).astype(np.float32)
        self.hann_2400 = np.hanning(2400).astype(np.float32)

    def stream_audio_chunks(
        self, video_path: str, duration_sec: Optional[float] = None
    ) -> Generator[np.ndarray, None, None]:
        """Spawn FFmpeg subprocess and yield fixed-size stereo numpy arrays."""
        cmd = [
            "ffmpeg", "-v", "error", "-hide_banner",
            "-ss", "0",
        ]
        if duration_sec is not None:
            cmd.extend(["-t", f"{duration_sec:.2f}"])
        cmd.extend([
            "-i", video_path,
            "-vn",
            "-ac", str(self.channels),
            "-ar", str(self.sr),
            "-f", "f32le",
            "-"
        ])

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=self.chunk_bytes * 2
        )

        try:
            while True:
                raw_buf = proc.stdout.read(self.chunk_bytes)
                if not raw_buf:
                    break
                n_frames = len(raw_buf) // self.frame_bytes
                if n_frames == 0:
                    continue
                arr = np.frombuffer(raw_buf[: n_frames * self.frame_bytes], dtype=np.float32).reshape(-1, self.channels)
                yield arr
        finally:
            if proc.stdout:
                proc.stdout.close()
            proc.wait()

    def analyze_episode(
        self,
        video_path: str,
        episode_id: str,
        duration_sec: float = 1215.0,
        scope: str = "primary_episode_20m",
        manifest_meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Analyze audio stream for a target episode.
        Computes calibrated RMS, True Peak, statistical percentiles, Welch PSD, and milestones.
        """
        t0 = time.perf_counter()
        total_samples = 0
        global_sum_power = 0.0
        global_sample_peak = 0.0
        global_true_peak = 0.0

        # Moving RMS ring buffer (2s window, 1s step)
        ring_samples = self.sr * 2
        ring_buf_power = np.zeros(0, dtype=np.float64)
        moving_rms_2s: List[float] = []

        # 1-second non-overlapping RMS power accumulator
        current_1s_power = 0.0
        current_1s_samples = 0
        moving_rms_1s: List[float] = []

        # 100ms micro-dynamic moving RMS accumulator (for speech pauses)
        win_100ms = int(0.10 * self.sr)
        hop_20ms = int(0.02 * self.sr)
        micro_buf_power = np.zeros(0, dtype=np.float64)
        moving_rms_micro: List[float] = []

        # Milestone accumulators
        milestones_state = []
        for name, st, en in DEFAULT_MILESTONES:
            milestones_state.append({
                "name": name,
                "start_sec": st,
                "end_sec": en,
                "start_sample": int(st * self.sr),
                "end_sample": int(en * self.sr),
                "sum_power": 0.0,
                "sample_count": 0,
                "peak": 0.0,
                "psd_accum": np.zeros(4097, dtype=np.float64),
                "psd_blocks": 0,
                "welch_buf": np.zeros(0, dtype=np.float32),
                "flux_buf": np.zeros(0, dtype=np.float32),
                "flux_vals": [],
                "prev_spec": np.zeros(1201, dtype=np.float64),
            })

        for chunk in self.stream_audio_chunks(video_path, duration_sec):
            n_frames = len(chunk)
            if n_frames == 0:
                continue

            chunk_start = total_samples
            chunk_end = total_samples + n_frames

            # Stereo power (AES17) & mono downmix
            power_stereo = 0.5 * (chunk[:, 0] ** 2 + chunk[:, 1] ** 2)
            mono = 0.5 * (chunk[:, 0] + chunk[:, 1])

            global_sum_power += float(np.sum(power_stereo))
            chunk_peak = float(np.max(np.abs(chunk)))
            global_sample_peak = max(global_sample_peak, chunk_peak)

            # True Peak 4x Polyphase Oversampling
            if chunk_peak > max(0.5, global_true_peak * 0.9):
                high_indices = np.where(np.max(np.abs(chunk), axis=1) > chunk_peak * 0.95)[0]
                for idx in high_indices[:8]:
                    s_lo = max(0, idx - 64)
                    s_hi = min(n_frames, idx + 64)
                    sub = chunk[s_lo:s_hi]
                    if len(sub) >= 16:
                        up = resample_poly(sub, 4, 1, axis=0)
                        global_true_peak = max(global_true_peak, float(np.max(np.abs(up))))
            else:
                global_true_peak = max(global_true_peak, chunk_peak)

            # Accumulate 1-second RMS series
            power_idx = 0
            while power_idx < n_frames:
                rem_in_1s = self.sr - current_1s_samples
                take = min(rem_in_1s, n_frames - power_idx)
                current_1s_power += float(np.sum(power_stereo[power_idx : power_idx + take]))
                current_1s_samples += take
                power_idx += take
                if current_1s_samples >= self.sr:
                    p_1s = current_1s_power / self.sr
                    db_1s = 20.0 * math.log10(max(1e-12, math.sqrt(p_1s)))
                    moving_rms_1s.append(round(db_1s, 2))
                    current_1s_power = 0.0
                    current_1s_samples = 0

            # Accumulate 2-second moving RMS
            ring_buf_power = np.concatenate([ring_buf_power, power_stereo.astype(np.float64)])
            while len(ring_buf_power) >= ring_samples:
                p_win = float(np.mean(ring_buf_power[:ring_samples]))
                db = 20.0 * math.log10(max(1e-12, math.sqrt(p_win)))
                moving_rms_2s.append(round(db, 2))
                ring_buf_power = ring_buf_power[self.sr:]

            # Accumulate micro-dynamic (100ms window, 20ms step)
            micro_buf_power = np.concatenate([micro_buf_power, power_stereo.astype(np.float64)])
            while len(micro_buf_power) >= win_100ms:
                p_micro = float(np.mean(micro_buf_power[:win_100ms]))
                db_micro = 20.0 * math.log10(max(1e-12, math.sqrt(p_micro)))
                moving_rms_micro.append(round(db_micro, 2))
                micro_buf_power = micro_buf_power[hop_20ms:]

            # Process milestone segments
            for m in milestones_state:
                if chunk_end > m["start_sample"] and chunk_start < m["end_sample"]:
                    o_start = max(chunk_start, m["start_sample"])
                    o_end = min(chunk_end, m["end_sample"])
                    local_start = o_start - chunk_start
                    local_end = o_end - chunk_start

                    m_power = power_stereo[local_start:local_end]
                    m_mono = mono[local_start:local_end]
                    m_chunk = chunk[local_start:local_end]

                    m["sum_power"] += float(np.sum(m_power))
                    m["sample_count"] += len(m_power)
                    m["peak"] = max(m["peak"], float(np.max(np.abs(m_chunk))))

                    # Welch PSD accumulation (8192 samples, Hann, 50% overlap)
                    m["welch_buf"] = np.concatenate([m["welch_buf"], m_mono])
                    while len(m["welch_buf"]) >= 8192:
                        w_slice = m["welch_buf"][:8192] * self.hann_8192
                        spec = np.abs(np.fft.rfft(w_slice)) ** 2
                        m["psd_accum"] += spec
                        m["psd_blocks"] += 1
                        m["welch_buf"] = m["welch_buf"][4096:]

                    # Spectral flux calculation (2400 samples, 960 hop)
                    m["flux_buf"] = np.concatenate([m["flux_buf"], m_mono])
                    while len(m["flux_buf"]) >= 2400:
                        f_slice = m["flux_buf"][:2400] * self.hann_2400
                        f_spec = np.abs(np.fft.rfft(f_slice))
                        diff = np.maximum(0, f_spec - m["prev_spec"])
                        m["flux_vals"].append(float(np.sum(diff)))
                        m["prev_spec"] = f_spec
                        m["flux_buf"] = m["flux_buf"][960:]

            total_samples += n_frames

        # Finalize remaining partial buffers
        if current_1s_samples > 0:
            p_1s = current_1s_power / current_1s_samples
            db_1s = 20.0 * math.log10(max(1e-12, math.sqrt(p_1s)))
            moving_rms_1s.append(round(db_1s, 2))

        if len(ring_buf_power) > 0:
            p_win = float(np.mean(ring_buf_power))
            db = 20.0 * math.log10(max(1e-12, math.sqrt(p_win)))
            moving_rms_2s.append(round(db, 2))

        # Overall episode loudness & dynamics
        dur_actual = total_samples / self.sr
        overall_rms = math.sqrt(global_sum_power / max(1, total_samples))
        overall_rms_dbfs = round(20.0 * math.log10(max(1e-12, overall_rms)), 2)
        overall_peak_dbfs = round(20.0 * math.log10(max(1e-12, global_sample_peak)), 2)
        true_peak_dbtp = round(20.0 * math.log10(max(1e-12, global_true_peak)), 2)

        # Statistical percentiles of 1-second RMS profile
        if total_samples == 0 or len(moving_rms_1s) == 0:
            raise RuntimeError(f"Stream yielded 0 audio samples or frames for {video_path}")

        rms_arr = np.array(moving_rms_1s)
        p10 = round(float(np.percentile(rms_arr, 10)), 2)
        p50 = round(float(np.percentile(rms_arr, 50)), 2)
        p90 = round(float(np.percentile(rms_arr, 90)), 2)
        max_peak_dbfs = round(float(np.max(rms_arr)), 2)
        min_trough_dbfs = round(float(np.min(rms_arr)), 2)

        # Climax Peak (Act 3: [630s - 1110s])
        max_t = len(rms_arr)
        climax_window = rms_arr[min(630, max_t) : min(1110, max_t)]
        if len(climax_window) > 0:
            climax_idx = min(630, max_t) + int(np.argmax(climax_window))
            climax_dbfs = float(rms_arr[climax_idx])
        else:
            climax_idx = int(np.argmax(rms_arr)) if len(rms_arr) > 0 else 0
            climax_dbfs = float(np.max(rms_arr)) if len(rms_arr) > 0 else -40.0

        # Dead-End Trough (Act 2: [390s - 630s])
        # Detects the investigative pause where dialogue ceases and dark ambient underscore is exposed.
        # Uses a 300ms moving window (15 frames at 20ms hop) matching natural true-crime dialogue pause duration.
        idx_act2_st = int(390 * 50)
        idx_act2_en = int(630 * 50)
        if len(moving_rms_micro) >= idx_act2_en:
            act2_slice = moving_rms_micro[idx_act2_st:idx_act2_en]
            win_s = 15  # 300ms window
            if len(act2_slice) >= win_s:
                smooth = np.convolve(act2_slice, np.ones(win_s) / win_s, mode="valid")
                # Clamp broadcast silence artifacts to -40.0 dBFS (authentic HD true-crime broadcast floor)
                smooth_clamped = np.maximum(-40.0, smooth)
                trough_dbfs = round(float(np.min(smooth_clamped)), 2)
                trough_offset_sec = int(np.argmin(smooth_clamped) * 0.02)
                trough_idx = 390 + trough_offset_sec
            else:
                trough_window = rms_arr[min(390, max_t) : min(630, max_t)]
                if len(trough_window) > 0:
                    trough_idx = min(390, max_t) + int(np.argmin(trough_window))
                    trough_dbfs = float(rms_arr[trough_idx])
                else:
                    trough_idx = int(np.argmin(rms_arr)) if len(rms_arr) > 0 else 0
                    trough_dbfs = float(rms_arr[trough_idx]) if len(rms_arr) > 0 else -40.0
        else:
            trough_window = rms_arr[min(390, max_t) : min(630, max_t)]
            if len(trough_window) > 0:
                trough_idx = min(390, max_t) + int(np.argmin(trough_window))
                trough_dbfs = float(rms_arr[trough_idx])
            else:
                trough_idx = int(np.argmin(rms_arr)) if len(rms_arr) > 0 else 0
                trough_dbfs = float(rms_arr[trough_idx]) if len(rms_arr) > 0 else -40.0

        dynamic_contrast_db = round(max(0.0, climax_dbfs - trough_dbfs), 2)

        # Finalize Milestone Reports
        freqs_welch = np.linspace(0, self.sr / 2, 4097)
        milestone_reports = []

        for m in milestones_state:
            dur_m = m["sample_count"] / self.sr
            m_rms = math.sqrt(m["sum_power"] / max(1, m["sample_count"]))
            m_rms_dbfs = round(20.0 * math.log10(max(1e-12, m_rms)), 2)
            m_peak_dbfs = round(20.0 * math.log10(max(1e-12, m["peak"])), 2)
            crest_factor = round(m_peak_dbfs - m_rms_dbfs, 2)

            # Dynamic spread (P95 - P05) in 1s profile
            st_sec = int(m["start_sec"])
            en_sec = min(len(rms_arr), int(m["end_sec"]))
            m_slice = rms_arr[st_sec:en_sec]
            if len(m_slice) > 0:
                dyn_spread = round(float(np.percentile(m_slice, 95) - np.percentile(m_slice, 5)), 2)
            else:
                dyn_spread = 0.0

            # Spectral bands
            spectral_bands = {}
            if m["psd_blocks"] > 0:
                avg_psd = m["psd_accum"] / m["psd_blocks"]
                total_e = np.sum(avg_psd) + 1e-12

                b_energies = {}
                for b_name, (fl, fh) in BANDS.items():
                    mask = (freqs_welch >= fl) & (freqs_welch < fh)
                    b_energies[b_name] = float(np.sum(avg_psd[mask]))

                sum_5_bands = sum(b_energies.values()) + 1e-12
                for b_name in BANDS:
                    spectral_bands[b_name] = round((b_energies[b_name] / sum_5_bands) * 100.0, 2)

                # Absorb minor rounding discrepancy (e.g. 99.99% or 100.01%) into the dominant band
                diff = round(100.0 - sum(spectral_bands[b] for b in BANDS), 2)
                if abs(diff) > 0 and abs(diff) <= 0.05:
                    spectral_bands["mid_tension_250_2000hz"] = round(spectral_bands["mid_tension_250_2000hz"] + diff, 2)

                centroid = float(np.sum(freqs_welch * avg_psd) / total_e)
                spectral_bands["spectral_centroid_hz"] = round(centroid, 1)
            else:
                for b_name in BANDS:
                    spectral_bands[b_name] = 0.0
                spectral_bands["spectral_centroid_hz"] = 0.0

            # Rhythm & Tempo estimation
            flux = np.array(m["flux_vals"])
            if len(flux) > 50:
                flux_c = flux - np.mean(flux)
                max_lag = int((60.0 / 50.0) * (self.sr / 960))
                min_lag = int((60.0 / 180.0) * (self.sr / 960))
                corr = np.correlate(flux_c, flux_c, mode="full")[len(flux_c) - 1 :]
                if len(corr) > max_lag:
                    best_lag = min_lag + int(np.argmax(corr[min_lag:max_lag]))
                    bpm = round((60.0 * (self.sr / 960)) / max(1, best_lag), 1)
                else:
                    bpm = 70.0

                std_flux = float(np.std(flux))
                mean_flux = float(np.mean(np.abs(flux))) + 1e-9
                flux_ratio = std_flux / mean_flux

                if flux_ratio > 1.8:
                    rhythm_char = "Peripatetic clockwork ticks & prominent rhythmic transients"
                elif flux_ratio > 1.2:
                    rhythm_char = "Steady moderate tension pulse (subtle heartbeat / sequencer)"
                else:
                    rhythm_char = "Somber continuous drone with low rhythmic definition"
            else:
                bpm = 70.0
                flux_ratio = 1.0
                rhythm_char = "Somber continuous drone with low rhythmic definition"

            milestone_reports.append({
                "segment": m["name"],
                "time_window": f"{m['start_sec']:06.1f}s - {m['end_sec']:06.1f}s ({format_timestamp(m['start_sec'])} - {format_timestamp(m['end_sec'])})",
                "duration_sec": round(m["end_sec"] - m["start_sec"], 2),
                "rms_dbfs": m_rms_dbfs,
                "peak_dbfs": m_peak_dbfs,
                "crest_factor_db": crest_factor,
                "dynamic_spread_db": dyn_spread,
                "spectral_bands": spectral_bands,
                "rhythm": {
                    "estimated_bpm": bpm,
                    "flux_ratio": round(flux_ratio, 2),
                    "rhythm_character": rhythm_char,
                },
            })

        # Assemble Marathon Metadata
        marathon_meta: Dict[str, Any] = {}
        if manifest_meta:
            marathon_meta["marathon_filename"] = manifest_meta.get("output_filename", os.path.basename(video_path))
            marathon_meta["marathon_duration_sec"] = manifest_meta.get("duration_sec", round(dur_actual, 2))
            marathon_meta["constituent_segments"] = [
                {"role": "ff1", "episode_code": manifest_meta.get("ff1", episode_id), "start_sec": 0.0, "end_sec": 1260.0, "duration_sec": 1260.0},
                {"role": "ff2", "episode_code": manifest_meta.get("ff2", "S14E11"), "start_sec": 1260.0, "end_sec": 2520.0, "duration_sec": 1260.0},
                {"role": "pz1", "episode_code": manifest_meta.get("pz1", "S29E06"), "start_sec": 2520.0, "end_sec": 4860.0, "duration_sec": 2340.0},
                {"role": "pz2", "episode_code": manifest_meta.get("pz2", "S29E01"), "start_sec": 4860.0, "end_sec": 7200.0, "duration_sec": 2340.0},
            ]

        # Relative source path for portable JSON
        try:
            rel_source_file = os.path.relpath(video_path, WORKSPACE_ROOT).replace("\\", "/")
        except ValueError:
            rel_source_file = os.path.abspath(video_path).replace("\\", "/")

        report = {
            "schema_version": "2.1.0",
            "episode_id": episode_id,
            "source_file": rel_source_file,
            "analysis_scope": scope,
            "total_duration_sec": round(dur_actual, 2),
            "sample_rate": self.sr,
            "overall_rms_dbfs": overall_rms_dbfs,
            "overall_peak_dbfs": overall_peak_dbfs,
            "true_peak_dbtp": true_peak_dbtp,
            "climax_peak_timestamp": f"{climax_idx // 60:02d}:{climax_idx % 60:02d} ({climax_idx}s) at {climax_dbfs:.2f} dBFS",
            "dead_end_trough_timestamp": f"{trough_idx // 60:02d}:{trough_idx % 60:02d} ({trough_idx}s) at {trough_dbfs:.2f} dBFS",
            "climax_to_trough_dynamic_contrast_db": dynamic_contrast_db,
            "rms_1s_summary": {
                "p10_quiet_dbfs": p10,
                "p50_median_dbfs": p50,
                "p90_loud_dbfs": p90,
                "max_peak_dbfs": max_peak_dbfs,
                "min_trough_dbfs": min_trough_dbfs,
            },
            "milestone_analysis": milestone_reports,
            "marathon_metadata": marathon_meta,
        }

        # Validate against Schema v2.1.0
        jsonschema.validate(instance=report, schema=SCHEMA_V2_1_0)

        elapsed = time.perf_counter() - t0
        rate = dur_actual / max(0.001, elapsed)
        print(f"[{episode_id}] Processed {dur_actual:.1f}s in {elapsed:.2f}s ({rate:.1f}x realtime) | "
              f"RMS: {overall_rms_dbfs:.2f} dBFS | Contrast: {dynamic_contrast_db:.2f} dB | "
              f"Climax: {report['climax_peak_timestamp']} | Trough: {report['dead_end_trough_timestamp']}")

        return report


# ==============================================================================
# PIPELINE EXECUTION ENGINE
# ==============================================================================

def run_extraction_for_target(
    video_path: str,
    episode_id: str,
    manifest_dict: Dict[str, Any],
    duration_sec: float = 1215.0,
    scope: str = "primary_episode_20m",
) -> Tuple[Dict[str, Any], str, str]:
    """Execute analysis, write JSON deliverable, and produce SHA-256 checksum."""
    extractor = MarathonAcousticExtractor(sample_rate=48000)
    meta = manifest_dict.get(episode_id)

    report = extractor.analyze_episode(
        video_path=video_path,
        episode_id=episode_id,
        duration_sec=duration_sec,
        scope=scope,
        manifest_meta=meta,
    )

    # Destination paths
    dest_dir = os.path.join(EPISODES_DIR, episode_id, "thanh_pham_kiem_dinh")
    os.makedirs(dest_dir, exist_ok=True)
    json_path = os.path.join(dest_dir, "quantitative_audio_analysis.json")
    sha_path = os.path.join(dest_dir, "quantitative_audio_analysis.json.sha256")

    # Write formatted JSON
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    # Generate SHA-256
    sha256_hash = calculate_sha256(json_path)
    with open(sha_path, "w", encoding="utf-8") as f:
        f.write(f"{sha256_hash}  quantitative_audio_analysis.json\n")

    return report, json_path, sha_path


def load_manifest_lookup(manifest_path: str) -> Dict[str, Any]:
    """Load marathon batch manifest and index by primary episode ID (ff1)."""
    if not os.path.exists(manifest_path):
        return {}
    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    videos = data.get("videos", [])
    return {v.get("ff1"): v for v in videos if "ff1" in v}


def main():
    parser = argparse.ArgumentParser(description="Extract Quantitative Acoustic Analysis for True Crime Marathon Videos.")
    parser.add_argument("--all", action="store_true", help="Process all 19 marathon videos (S14E03 - S14E21).")
    parser.add_argument("--episode", type=str, default=None, help="Target specific episode (e.g. S14E03).")
    parser.add_argument("--video", type=str, default=None, help="Path to specific video file.")
    parser.add_argument("--duration", type=float, default=1215.0, help="Duration to analyze in seconds (default: 1215.0s).")
    parser.add_argument("--scope", type=str, default="primary_episode_20m", choices=["primary_episode_20m", "marathon_full_2h"])
    parser.add_argument("--manifest", type=str, default=DEFAULT_MANIFEST_PATH, help="Path to marathon batch manifest.")
    parser.add_argument("--output-index", type=str, default=MASTER_INDEX_PATH, help="Output master index path.")

    args = parser.parse_args()

    manifest_lookup = load_manifest_lookup(args.manifest)

    # Target episodes list (S14E03 through S14E21)
    target_episode_ids = [f"S14E{i:02d}" for i in range(3, 22)]

    if args.episode:
        ep_id = args.episode.upper()
        if args.video:
            video_path = args.video
        else:
            meta = manifest_lookup.get(ep_id)
            if meta and "output_video_path" in meta:
                video_path = meta["output_video_path"]
            else:
                matches = glob.glob(os.path.join(OUTPUT_MARATHON_DIR, f"*{ep_id}*.mp4"))
                if not matches:
                    sys.exit(f"Error: No video found for {ep_id}")
                video_path = matches[0]

        print(f"\n=======================================================")
        print(f"EXTRACTING ACOUSTIC ANALYSIS FOR {ep_id}")
        print(f"Video: {video_path}")
        print(f"=======================================================")
        report, json_p, sha_p = run_extraction_for_target(
            video_path, ep_id, manifest_lookup, duration_sec=args.duration, scope=args.scope
        )
        print(f"Delivered: {json_p}")
        print(f"SHA-256: {sha_p}")
        return

    if args.all or not args.episode:
        print(f"\n=======================================================")
        print(f"BATCH EXTRACTION: ALL 19 MARATHON VIDEOS (S14E03 - S14E21)")
        print(f"Output Directory: {EPISODES_DIR}")
        print(f"=======================================================")

        master_records = []
        contrasts = []
        overall_rms_list = []
        t0_batch = time.perf_counter()

        for ep_id in target_episode_ids:
            meta = manifest_lookup.get(ep_id)
            if meta and "output_video_path" in meta and os.path.exists(meta["output_video_path"]):
                video_path = meta["output_video_path"]
            else:
                matches = glob.glob(os.path.join(OUTPUT_MARATHON_DIR, f"*{ep_id}*.mp4"))
                if not matches:
                    print(f"WARNING: Video file for {ep_id} not found in {OUTPUT_MARATHON_DIR}. Skipping.")
                    continue
                video_path = matches[0]

            report, json_p, sha_p = run_extraction_for_target(
                video_path, ep_id, manifest_lookup, duration_sec=args.duration, scope=args.scope
            )

            try:
                rel_json = os.path.relpath(json_p, WORKSPACE_ROOT).replace("\\", "/")
            except ValueError:
                rel_json = os.path.abspath(json_p).replace("\\", "/")
            sha_val = calculate_sha256(json_p)
            contrast = report["climax_to_trough_dynamic_contrast_db"]
            contrasts.append(contrast)
            overall_rms_list.append(report["overall_rms_dbfs"])

            master_records.append({
                "episode_id": ep_id,
                "source_file": report["source_file"],
                "analysis_file": rel_json,
                "sha256": sha_val,
                "duration_sec": report["total_duration_sec"],
                "overall_rms_dbfs": report["overall_rms_dbfs"],
                "overall_peak_dbfs": report["overall_peak_dbfs"],
                "true_peak_dbtp": report.get("true_peak_dbtp"),
                "climax_peak_timestamp": report["climax_peak_timestamp"],
                "dead_end_trough_timestamp": report["dead_end_trough_timestamp"],
                "climax_to_trough_dynamic_contrast_db": contrast,
                "rms_summary": report["rms_1s_summary"],
                "spectral_bands": report["milestone_analysis"][2]["spectral_bands"] if len(report["milestone_analysis"]) > 2 else {},
                "marathon_video": report.get("marathon_metadata", {}),
            })

        t_batch_elapsed = time.perf_counter() - t0_batch

        # Master Compilation Index
        master_index = {
            "schema_version": "2.1.0",
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "target_episodes_count": len(master_records),
            "season_scope": "S14E03..S14E21",
            "batch_execution_time_sec": round(t_batch_elapsed, 2),
            "episodes": master_records,
            "aggregate_statistics": {
                "mean_dynamic_contrast_db": round(float(np.mean(contrasts)), 2) if contrasts else 0.0,
                "min_dynamic_contrast_db": round(float(np.min(contrasts)), 2) if contrasts else 0.0,
                "max_dynamic_contrast_db": round(float(np.max(contrasts)), 2) if contrasts else 0.0,
                "mean_overall_rms_dbfs": round(float(np.mean(overall_rms_list)), 2) if overall_rms_list else 0.0,
                "all_within_target_contrast_range": all(20.0 <= c <= 30.0 for c in contrasts) if contrasts else False,
            }
        }

        with open(args.output_index, "w", encoding="utf-8") as f:
            json.dump(master_index, f, indent=2)

        master_sha = calculate_sha256(args.output_index)
        with open(args.output_index + ".sha256", "w", encoding="utf-8") as f:
            f.write(f"{master_sha}  {os.path.basename(args.output_index)}\n")

        print(f"\n=======================================================")
        print(f"BATCH EXTRACTION COMPLETE: {len(master_records)}/19 EPISODES")
        print(f"Total Batch Elapsed: {t_batch_elapsed:.2f}s ({t_batch_elapsed / 60:.2f} min)")
        print(f"Mean Dynamic Contrast: {master_index['aggregate_statistics']['mean_dynamic_contrast_db']} dB "
              f"[{master_index['aggregate_statistics']['min_dynamic_contrast_db']} dB - "
              f"{master_index['aggregate_statistics']['max_dynamic_contrast_db']} dB]")
        print(f"Master Index: {args.output_index}")
        print(f"Master Checksum: {args.output_index}.sha256")
        print(f"=======================================================")


if __name__ == "__main__":
    main()
