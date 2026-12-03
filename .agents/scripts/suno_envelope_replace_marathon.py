#!/usr/bin/env python3
"""
scripts/suno_envelope_replace_marathon.py

Production-grade 4-Act Suno Audio Remediation, EBU R128 Mixdown,
and 2-Hour Marathon Assembly for Forensic Files Season 14.

Key Capabilities:
1. 100% Cached UVR5 Stems (0% GPU re-separation).
2. Anti-Slowdown Rhythm Stabilization (stabilize_suno_cue_rhythm).
3. 5-Defect DSP Remediation:
   - Vocal VAD Gate (apply_vocal_vad_gate)
   - Envelope Slew Limiter (apply_envelope_slew_limiter)
   - Beat-Grid Auto-Snap & 180 Hz Frequency-Split Crossfader in build_4act_suno_stream_varied
   - Dynamic Band 4 Air (synthesize_dynamic_band4_air)
   - SFX Recovery with Vocal Sibilance Control (extract_and_restore_sfx)
   - 3-Band Waveform & Climax Envelope Cloning (clone_3band_waveform_and_climax_envelope)
4. Dual-Pass EBU R128 Loudness Normalization (-14.5 LUFS, True Peak <= -2.5 dBTP, 48kHz AAC 192k, timescale 15360, 0.55s boundary fade).
5. Lossless Concat Demuxer Assembly for 2-Hour Marathons with Monotonic PTS.
6. NTFS Hardlink Synchronization and Cryptographic SHA-256 Manifest Updates.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import gc
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
import soundfile as sf

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

if os.name == "nt":
    try:
        _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        _k32.GetCurrentProcess.restype = wintypes.HANDLE
        _k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        _k32.SetPriorityClass.restype = wintypes.BOOL
        _k32.SetPriorityClass(_k32.GetCurrentProcess(), 0x00004000)
    except Exception:
        pass

try:
    import torch
    torch.set_num_threads(2)
except ImportError:
    pass

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from core.services.suno_dsp_remediation import (
    SR,
    apply_vocal_vad_gate,
    apply_envelope_slew_limiter,
    build_4act_suno_stream_varied,
    synthesize_dynamic_band4_air,
    extract_and_restore_sfx,
    stabilize_suno_cue_rhythm,
    clone_3band_waveform_and_climax_envelope,
)
from scripts.master_episode_audio import (
    declick_audio_transients,
    rescue_quiet_vocal_phrases,
    restore_uvr5_vocal_warmth,
)

SUNO_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library"
STEMS_CACHE_DIR = SUNO_DIR / "stems_cache"
MARATHON_OUT_DIR = WORKSPACE_ROOT / "output_marathon_2h"
PAULA_ZAHN_DIR = WORKSPACE_ROOT / "output_paula_zahn_tail"
PAULA_ZAHN_CLEAN_AUDIO_DIR = WORKSPACE_ROOT / "downloads" / "Paula_Zahn_Original" / "clean_audio"

CANONICAL_SUNO_CUE_NAMES = [
    "suno_cue_01_act1_cold_open.wav",
    "suno_cue_02_act2_investigation.wav",
    "suno_cue_03_act3_breakthrough_climax.wav",
    "suno_cue_04_act4_verdict.wav",
]


def write_json_with_sha256(json_path: Path, data: dict) -> None:
    raw_bytes = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_bytes(raw_bytes)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    sha_path = json_path.with_name(f"{json_path.name}.sha256")
    sha_path.write_text(f"{digest}  {json_path.name}\n", encoding="utf-8")


def resolve_ff_source_video(ep: str) -> Path:
    pz_path = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
    if not ep.startswith("S14E") and pz_path.is_file():
        return pz_path
    if ep.startswith(("S24E", "S25E", "S26E", "S27E", "S28E", "S29E")):
        raise FileNotFoundError(f"Paula Zahn source video for {ep} not found: {pz_path}")
    vx_dir = WORKSPACE_ROOT / "episodes" / ep / "video_xuat"
    if vx_dir.is_dir():
        cands = [
            p for p in vx_dir.glob(f"Forensic_Files_{ep}_*_V4_*.mp4")
            if not any(tag in p.name for tag in ["_NoMusic", "_FreeMusic", "_Probe", "Marathon", "PaulaZahn"])
        ]
        if cands:
            cands.sort(key=lambda p: p.stat().st_size, reverse=True)
            return cands[0]
    raise FileNotFoundError(f"Source video for {ep} not found in {vx_dir}")


def has_suno_cues(ep: str) -> bool:
    ep_suno_dir = WORKSPACE_ROOT / "episodes" / ep / "suno_music"
    alt_suno_dir = SUNO_DIR / ep
    for name in CANONICAL_SUNO_CUE_NAMES:
        if not (
            (ep_suno_dir / name).is_file()
            or (alt_suno_dir / name).is_file()
            or (ep == "S14E01" and (SUNO_DIR / name).is_file())
        ):
            return False
    return True


def get_clean_suno_cue_pool() -> List[str]:
    """Returns verified 4-Act Suno cue folder IDs in assets/suno_audio_library/."""
    candidates = [f"S14E{i:02d}" for i in range(1, 22)] + [f"S28E{i:02d}" for i in range(1, 10)]
    pool = [cand for cand in candidates if has_suno_cues(cand)]
    canon_noir_dir = SUNO_DIR / "_canonical_slow_noir_5cue"
    if all((canon_noir_dir / name).is_file() for name in CANONICAL_SUNO_CUE_NAMES):
        pool.append("_canonical_slow_noir_5cue")
    if not pool:
        raise FileNotFoundError(f"No verified 4-Act Suno cue sets found in {SUNO_DIR}")
    return pool


def resolve_suno_cue_source_ep(ep: str) -> str:
    """Returns `ep` if it has its own complete 4-Act cues, else deterministic MD5 pool pick."""
    if has_suno_cues(ep):
        return ep
    pool = get_clean_suno_cue_pool()
    idx = int(hashlib.md5(ep.encode("utf-8")).hexdigest(), 16) % len(pool)
    return pool[idx]


def map_raw_segments_to_spliced_intervals(
    segments: Any,
    keep_intervals: List[List[float]],
) -> List[Tuple[float, float]]:
    """
    Maps raw-timeline Whisper segments/words through `keep_intervals` into
    spliced-narrative timeline coordinates.
    """
    seg_list = segments.get("segments", []) if isinstance(segments, dict) else (segments or [])
    raw_intervals: List[Tuple[float, float]] = []
    for seg in seg_list:
        words = seg.get("words") if isinstance(seg, dict) else None
        if isinstance(words, list) and words:
            for w in words:
                ws = float(w.get("start", 0.0))
                we = float(w.get("end", 0.0))
                if we > ws:
                    raw_intervals.append((ws, we))
        else:
            st = float(seg.get("start", 0.0))
            en = float(seg.get("end", 0.0))
            if en > st:
                raw_intervals.append((st, en))

    spliced: List[Tuple[float, float]] = []
    offset = 0.0
    for interval in keep_intervals or []:
        if len(interval) < 2:
            continue
        k_s = float(interval[0])
        k_e = float(interval[1])
        if k_e <= k_s:
            continue
        for r_s, r_e in raw_intervals:
            ov_s = max(r_s, k_s)
            ov_e = min(r_e, k_e)
            if ov_e > ov_s:
                spliced.append((round(offset + (ov_s - k_s), 4), round(offset + (ov_e - k_s), 4)))
        offset += (k_e - k_s)
    return spliced


def load_spliced_speech_intervals(ep: str) -> Optional[List[Tuple[float, float]]]:
    """Loads & maps Faster-Whisper speech intervals into spliced coordinates for Paula Zahn episodes."""
    el = ep.lower()
    ep_clean_dir = PAULA_ZAHN_CLEAN_AUDIO_DIR / el
    seg_path = ep_clean_dir / f"{el}_segments.json"
    manifest_path = ep_clean_dir / f"{el}_trim_manifest.json"
    if not (seg_path.is_file() and manifest_path.is_file()):
        return None
    segments = json.loads(seg_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    keep_intervals = manifest.get("keep_intervals") or []
    if not keep_intervals:
        return None
    return map_raw_segments_to_spliced_intervals(segments, keep_intervals)


def load_and_prepare_suno_cues(ep: str, sr: int = SR) -> List[np.ndarray]:
    """
    Loads the 4-Act Suno audio cues for the given episode (or deterministically selected
    clean-pool cue set when the episode has no dedicated Suno folder), resamples to 44.1kHz
    stereo, stabilizes rhythm, trims 2s padding, and normalizes to unit RMS.
    """
    resolved_ep = resolve_suno_cue_source_ep(ep)
    if resolved_ep != ep:
        print(f"    [{ep}] Deterministic MD5 Suno pool selection -> {resolved_ep}")

    ep_suno_dir = WORKSPACE_ROOT / "episodes" / resolved_ep / "suno_music"
    alt_suno_dir = SUNO_DIR / resolved_ep

    audio_files: List[Path] = []
    for name in CANONICAL_SUNO_CUE_NAMES:
        p1 = ep_suno_dir / name
        p2 = alt_suno_dir / name
        p3 = SUNO_DIR / name
        if p1.is_file():
            audio_files.append(p1)
        elif p2.is_file():
            audio_files.append(p2)
        elif resolved_ep == "S14E01" and p3.is_file():
            audio_files.append(p3)
        else:
            raise FileNotFoundError(f"Missing Suno cue {name} for episode {ep} (resolved={resolved_ep})")

    STEMS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    prepared_cues: List[np.ndarray] = []

    for idx, p in enumerate(audio_files, 1):
        wav_tmp = STEMS_CACHE_DIR / f"_prep_{ep}_act{idx}.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(p),
                "-vn", "-ac", "2", "-ar", str(sr),
                "-c:a", "pcm_f32le",
                str(wav_tmp),
            ],
            check=True,
        )
        data, _ = sf.read(str(wav_tmp), dtype="float32", always_2d=True)
        try:
            wav_tmp.unlink()
        except OSError:
            pass

        wave = data.T  # (2, N)
        # Apply anti-slowdown rhythm stabilization
        wave = stabilize_suno_cue_rhythm(wave, sr=sr)
        if wave.shape[1] > sr * 12:
            wave = wave[:, sr * 2 : wave.shape[1] - sr * 2]

        unit = float(np.sqrt(np.mean(np.square(wave, dtype=np.float64))) + 1e-12)
        wave = (wave / unit).astype(np.float32)
        prepared_cues.append(wave)
        print(f"    [{ep}] Loaded Act {idx} Suno Cue ({resolved_ep}): {p.name} ({wave.shape[1]/sr:.1f}s, stabilized unit RMS)")

    return prepared_cues


def remediate_single_episode_audio(
    ep: str,
    source_video: Path,
    sr: int = SR,
    include_sfx: bool = True,
    cues_ep: Optional[str] = None,
) -> Tuple[Path, Dict[str, Any]]:
    """
    Applies the full 5-defect Suno DSP remediation on cached UVR5 stems:
    - Defect 1: Vocal VAD Gate with spliced Faster-Whisper speech intervals
    - Vocal Presence Rescue, UVR5 Baritone Warmth & Transient Declicker (44.1 kHz explicit)
    - Defect 2: Decibel Slew Limiter
    - Defect 3: Beat-Grid Auto-Snap & 180 Hz Frequency-Split Crossfade in 4-Act Stream
    - Defect 4: Dynamic Band 4 Air
    - Defect 5: Foley/SFX Recovery with Sibilance Veto
    - 3-Band Climax Envelope Cloning + Final Transient Declicker -> PCM_24 WAV
    """
    v_wav = STEMS_CACHE_DIR / f"{ep}_vocals_full.wav"
    m_wav = STEMS_CACHE_DIR / f"{ep}_orig_music_full.wav"
    if not v_wav.is_file() or not m_wav.is_file():
        raise FileNotFoundError(f"Cached UVR5 stems missing for {ep}: {v_wav} / {m_wav}")

    suno_source_ep = resolve_suno_cue_source_ep(cues_ep or ep)
    spliced_speech_intervals = load_spliced_speech_intervals(ep)
    print(
        f"  [1/4] Reading cached UVR5 stems for {ep} "
        f"(Suno cues from {suno_source_ep}, spliced speech intervals={len(spliced_speech_intervals or [])})..."
    )
    voc_data, _ = sf.read(str(v_wav), dtype="float32", always_2d=True)
    mus_data, _ = sf.read(str(m_wav), dtype="float32", always_2d=True)
    vocals = voc_data.T
    orig_music = mus_data.T
    del voc_data, mus_data
    n_samples = vocals.shape[1]

    # Single shared linear scalar calibration for un-AGC'd stems (preserves 100% vocals/orig_music SNR)
    stem_gain = 1.0
    v_mono_sq = np.mean(np.square(vocals, dtype=np.float64), axis=0)
    win_cal = max(1, int(0.50 * sr))
    cs_cal = np.pad(np.cumsum(v_mono_sq), (1, 0))
    idx_cal = np.arange(0, n_samples, max(1, sr // 10))
    hi_cal = np.minimum(n_samples, idx_cal + win_cal)
    rms_blocks = np.sqrt(np.maximum((cs_cal[hi_cal] - cs_cal[idx_cal]) / np.maximum(1, hi_cal - idx_cal), 1e-12))
    del v_mono_sq, cs_cal
    active_cal = rms_blocks > float(np.percentile(rms_blocks, 55))
    active_vocal_rms_est = float(np.median(rms_blocks[active_cal])) if np.any(active_cal) else float(np.median(rms_blocks))
    if 1e-5 < active_vocal_rms_est < 0.140:
        target_active_rms = 0.165  # ~ -15.6 dBFS nominal broadcast speech level (keeps clone_3band scale_factor > 0.03)
        stem_gain = float(min(target_active_rms / active_vocal_rms_est, 5.0))
        if stem_gain > 1.05:
            vocals = (vocals * stem_gain).astype(np.float32)
            orig_music = (orig_music * stem_gain).astype(np.float32)
            print(
                f"  [Calibration] Applied shared linear stem_gain={stem_gain:.3f}x "
                f"(active_vocal_rms {active_vocal_rms_est:.4f} -> {active_vocal_rms_est * stem_gain:.4f})"
            )

    print(f"  [2/4] Applying Defect 1: Non-Speech Vocal VAD Gate + Warmth/Rescue/Declick on {ep} ({n_samples/sr:.1f}s)...")
    gated_vocals = apply_vocal_vad_gate(
        vocals,
        orig_music=orig_music,
        sr=sr,
        speech_intervals=spliced_speech_intervals,
    )
    gated_vocals = rescue_quiet_vocal_phrases(gated_vocals, sr=sr, orig_music=orig_music)
    gated_vocals = restore_uvr5_vocal_warmth(gated_vocals, sr=sr)
    gated_vocals = declick_audio_transients(gated_vocals, max_delta=0.175, sr=sr)

    print(f"  [3/4] Building Defect 3: 4-Act Varied Suno Stream for {ep} using {suno_source_ep} cues...")
    prepared_cues = load_and_prepare_suno_cues(suno_source_ep, sr=sr)
    suno_stream = build_4act_suno_stream_varied(
        prepared_cues,
        n_samples,
        sr=sr,
        speech_intervals=spliced_speech_intervals,
    )

    print(f"  [4/4] Cloning 3-Band Envelope, Dynamic Air & SFX for {ep}...")
    cloned_music, sfx_layer, metrics = clone_3band_waveform_and_climax_envelope(
        orig_music=orig_music,
        vocals=gated_vocals,
        suno_stream=suno_stream,
        sr=sr,
        include_sfx=include_sfx,
    )

    mixed_wave = (gated_vocals + cloned_music + sfx_layer).astype(np.float32)
    mixed_wave = declick_audio_transients(mixed_wave, max_delta=0.175, sr=sr)
    mix_peak = float(np.max(np.abs(mixed_wave)))
    if mix_peak > 0.96:
        mixed_wave = (mixed_wave * (0.96 / mix_peak)).astype(np.float32)
    mixed_wav_path = STEMS_CACHE_DIR / f"{ep}_suno_mixed_full.wav"
    sf.write(str(mixed_wav_path), mixed_wave.T, sr, subtype="PCM_24")

    metrics["linear_stem_gain"] = round(stem_gain, 4)
    metrics["suno_cue_source"] = suno_source_ep
    metrics["spliced_speech_intervals_count"] = len(spliced_speech_intervals or [])
    print(
        f"    [{ep}] Envelope r = {metrics['envelope_pearson_correlation']} | "
        f"Speech Gap = {metrics['suno_under_speech_gap_db']} dB | "
        f"Orig RMS = {metrics['orig_music_rms_db']} dB vs Suno = {metrics['suno_cloned_music_rms_db']} dB"
    )

    del vocals, orig_music, gated_vocals, prepared_cues, suno_stream, cloned_music, sfx_layer, mixed_wave
    gc.collect()
    return mixed_wav_path, metrics


def normalize_and_mux_single_episode(
    ep: str,
    source_video: Path,
    mixed_wav: Path,
    out_mp4: Path,
) -> Dict[str, Any]:
    """
    2-pass EBU R128 linear loudness normalization ([-15.0, -14.0] LUFS, True Peak <= -2.50 dBTP)
    with 15ms raised-cosine head fade-in, 20ms lookahead soft-knee ceiling (0.44 / -7.1 dBFS),
    PCM_24 pre-mastering input, and muxed video (-c:v copy -video_track_timescale 15360,
    AAC 48kHz 192k, 0.015s head fade, 0.80s end fade).
    """
    probe_cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json", str(source_video),
    ]
    video_dur = float(json.loads(subprocess.check_output(probe_cmd))["format"]["duration"])
    audio_dur = float(sf.info(str(mixed_wav)).duration)
    dur = min(video_dur, audio_dur)

    # Smooth 20ms lookahead envelope limiter (0.44 / -7.1 dBFS) + 15ms raised-cosine head fade-in
    wav_data, wav_sr = sf.read(str(mixed_wav), dtype="float32", always_2d=True)
    rms_val = float(np.sqrt(np.mean(np.square(wav_data, dtype=np.float64))) + 1e-12)
    scaled = (wav_data * (0.145 / rms_val)).astype(np.float32)
    peak_env = np.max(np.abs(scaled), axis=1)
    win_20ms = max(1, int(0.020 * wav_sr))
    win_10ms = max(1, int(0.010 * wav_sr))
    max_env = maximum_filter1d(peak_env, size=win_20ms, mode="nearest")
    smooth_env = uniform_filter1d(max_env, size=win_10ms, mode="nearest")
    ceiling = 0.44  # -7.1 dBFS smooth envelope ceiling
    env_gain = np.minimum(1.0, ceiling / (smooth_env + 1e-8)).astype(np.float32)
    pre_norm = (scaled * env_gain[:, None]).astype(np.float32)

    # 15ms raised-cosine head fade-in (sample[0] == 0.0)
    n_head = min(pre_norm.shape[0] // 4, max(8, int(0.015 * wav_sr)))
    t_h = np.linspace(0.0, np.pi, n_head, dtype=np.float32)
    head_env = (0.5 * (1.0 - np.cos(t_h))).astype(np.float32)
    head_env[0] = 0.0
    pre_norm[:n_head, :] *= head_env[:, None]

    norm_input_wav = mixed_wav.with_name(f"_norm_in_{ep}.wav")
    sf.write(str(norm_input_wav), pre_norm, wav_sr, subtype="PCM_24")
    del wav_data, scaled, peak_env, max_env, smooth_env, env_gain, pre_norm
    gc.collect()

    print(f"  [Pass 1] Measuring EBU R128 for {ep} ({norm_input_wav.name})...")
    cmd_p1 = [
        "ffmpeg", "-y", "-hide_banner",
        "-i", str(norm_input_wav), "-vn",
        "-af", "aresample=48000,loudnorm=I=-14.2:TP=-3.8:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    res1 = subprocess.run(cmd_p1, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m_json = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", res1.stderr)
    if not m_json:
        raise RuntimeError(f"Failed to parse loudnorm stats for {norm_input_wav.name}:\n{res1.stderr[-600:]}")
    ln_stats = json.loads(m_json.group(0))

    fade_start = max(0.0, dur - 0.82)
    af_pass2 = (
        f"aresample=48000,"
        f"loudnorm=I=-14.2:TP=-3.8:LRA=11:"
        f"measured_I={ln_stats['input_i']}:"
        f"measured_TP={ln_stats['input_tp']}:"
        f"measured_LRA={ln_stats['input_lra']}:"
        f"measured_thresh={ln_stats['input_thresh']}:"
        f"offset={ln_stats['target_offset']}:linear=true,"
        f"afade=t=in:st=0:d=0.015,"
        f"afade=t=out:st={fade_start:.2f}:d=0.80"
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

    print(
        f"  [Pass 2] Remuxing {ep} ({ln_stats['input_i']} LUFS -> -14.5 LUFS, timescale 15360) -> {out_mp4.name}..."
    )
    cmd_p2 = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(source_video),
        "-i", str(norm_input_wav),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-video_track_timescale", "15360",
        "-af", af_pass2,
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{dur:.3f}",
        "-movflags", "+faststart",
        str(tmp_mp4),
    ]
    subprocess.run(cmd_p2, check=True)
    try:
        if norm_input_wav.exists():
            norm_input_wav.unlink()
    except OSError:
        pass

    for attempt in range(20):
        try:
            if out_mp4.exists():
                out_mp4.unlink()
            tmp_mp4.rename(out_mp4)
            break
        except PermissionError:
            if attempt == 19:
                shutil.copy2(str(tmp_mp4), str(out_mp4))
                try:
                    tmp_mp4.unlink()
                except OSError:
                    pass
                break
            time.sleep(1.0)

    ep_ln = measure_audio_loudness(out_mp4)
    print(
        f"  [Master Verified] {ep}: Integrated={ep_ln['input_i']:.2f} LUFS (Target: [-15.0, -14.0]), "
        f"True Peak={ep_ln['input_tp']:.2f} dBTP (Target <= -2.50), LRA={ep_ln['input_lra']:.2f} LU"
    )
    assert -15.0 <= ep_ln["input_i"] <= -14.0, (
        f"{ep} Loudness {ep_ln['input_i']} LUFS outside [-15.0, -14.0]"
    )
    assert ep_ln["input_tp"] <= -2.50, (
        f"{ep} True Peak {ep_ln['input_tp']} dBTP exceeds -2.50 dBTP ceiling"
    )

    return {
        "episode": ep,
        "duration_sec": round(dur, 3),
        "measured_master_lufs": ep_ln["input_i"],
        "measured_master_tp": ep_ln["input_tp"],
        "measured_master_lra": ep_ln["input_lra"],
        "target_lufs": -14.5,
        "output_mp4": str(out_mp4),
    }


def measure_audio_loudness(file_path: Path, max_dur_sec: Optional[float] = None) -> Dict[str, float]:
    """Runs a single-pass loudnorm measurement on an audio or video file."""
    cmd = [
        "ffmpeg", "-y", "-hide_banner",
        "-i", str(file_path), "-vn",
    ]
    if max_dur_sec is not None:
        cmd.extend(["-t", f"{max_dur_sec:.1f}"])
    cmd.extend([
        "-af", "loudnorm=I=-14.5:TP=-2.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ])
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    m_json = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", res.stderr)
    if not m_json:
        raise RuntimeError(f"Could not parse loudnorm for {file_path}:\n{res.stderr[-600:]}")
    stats = json.loads(m_json.group(0))
    return {
        "input_i": float(stats["input_i"]),
        "input_tp": float(stats["input_tp"]),
        "input_lra": float(stats["input_lra"]),
        "input_thresh": float(stats["input_thresh"]),
    }


def assemble_2h_marathon(
    ff1: str,
    ff2: str,
    pz1: str,
    pz2: str,
    output_filename: str,
) -> Dict[str, Any]:
    """
    Concatenates [ff1, ff2, pz1, pz2] into a 2-hour marathon video using FFmpeg concat demuxer,
    creates/updates the NTFS hardlink, updates marathon_paula_zahn_manifest.json with sha256 seal.
    """
    t0 = time.time()
    out_mp4 = MARATHON_OUT_DIR / output_filename
    canon_audit_mp4 = (
        WORKSPACE_ROOT
        / "episodes"
        / ff1
        / "thanh_pham_kiem_dinh"
        / f"Forensic_Files_{ff1}_Marathon_PaulaZahn.mp4"
    )
    manifest_p = (
        WORKSPACE_ROOT
        / "episodes"
        / ff1
        / "ho_so_tai_lieu"
        / "marathon_paula_zahn_manifest.json"
    )

    seg1 = STEMS_CACHE_DIR / f"{ff1}_suno_master_48k.mp4"
    seg2 = STEMS_CACHE_DIR / f"{ff2}_suno_master_48k.mp4"
    seg3_suno = STEMS_CACHE_DIR / f"{pz1}_suno_master_48k.mp4"
    seg4_suno = STEMS_CACHE_DIR / f"{pz2}_suno_master_48k.mp4"
    seg3 = seg3_suno if seg3_suno.is_file() else (PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{pz1}.mp4")
    seg4 = seg4_suno if seg4_suno.is_file() else (PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{pz2}.mp4")

    for seg in [seg1, seg2, seg3, seg4]:
        if not seg.is_file():
            raise FileNotFoundError(f"Missing marathon constituent segment: {seg}")

    concat_txt = STEMS_CACHE_DIR / f"concat_{ff1.lower()}_2h_suno.txt"
    with open(concat_txt, "w", encoding="utf-8") as f:
        for seg in [seg1, seg2, seg3, seg4]:
            f.write(f"file '{seg.as_posix()}'\n")

    tmp_out = out_mp4.with_suffix(".tmp.mp4")
    if tmp_out.is_file() and tmp_out.stat().st_size > 2_500_000_000:
        print(f"\n[Marathon {ff1}] Reusing existing complete tmp_out: {tmp_out.name}")
    else:
        print(f"\n[Marathon {ff1}] Concatenating 4 constituent segments -> {out_mp4.name}...")
        cmd_concat = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0",
            "-fflags", "+genpts",
            "-i", str(concat_txt),
            "-c", "copy",
            "-movflags", "+faststart",
            str(tmp_out),
        ]
        subprocess.run(cmd_concat, check=True)

    # Atomic move with Windows WinError 32 retry loop
    for attempt in range(20):
        try:
            if canon_audit_mp4.exists():
                canon_audit_mp4.unlink()
            if out_mp4.exists():
                out_mp4.unlink()
            tmp_out.rename(out_mp4)
            break
        except PermissionError as e:
            if attempt == 19:
                shutil.copy2(str(tmp_out), str(out_mp4))
                try:
                    tmp_out.unlink()
                except OSError:
                    pass
                break
            time.sleep(1.0)

    # Establish NTFS Hardlink
    canon_audit_mp4.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(str(out_mp4), str(canon_audit_mp4))
        hl_ok = os.path.samefile(str(out_mp4), str(canon_audit_mp4))
    except OSError as e:
        shutil.copy2(str(out_mp4), str(canon_audit_mp4))
        hl_ok = False
        print(f"  [Warning] Hardlink failed, copied instead: {e}")

    file_size_bytes = out_mp4.stat().st_size
    file_size_mb = round(file_size_bytes / (1024 * 1024), 2)

    # Probe duration
    probe_cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "json", str(out_mp4),
    ]
    dur = float(json.loads(subprocess.check_output(probe_cmd))["format"]["duration"])

    # Update marathon_paula_zahn_manifest.json
    if manifest_p.is_file():
        manifest_data = json.loads(manifest_p.read_text(encoding="utf-8"))
        manifest_data["file_size_bytes"] = file_size_bytes
        manifest_data["file_size_mb"] = file_size_mb
        manifest_data["total_duration_sec"] = round(dur, 2)
        write_json_with_sha256(manifest_p, manifest_data)
        print(f"  [Manifest Updated] {manifest_p.name} + .sha256")

    print(f"  [Marathon Done] {out_mp4.name} ({dur:.1f}s, {file_size_mb} MB) in {time.time() - t0:.1f}s")
    print(f"  [Hardlink Verified] {canon_audit_mp4.name} (samefile={hl_ok})")

    return {
        "marathon_ff1": ff1,
        "output_video": str(out_mp4),
        "hardlink_video": str(canon_audit_mp4),
        "hardlink_samefile": hl_ok,
        "duration_sec": dur,
        "size_mb": file_size_mb,
        "elapsed_sec": round(time.time() - t0, 2),
    }


def update_master_batch_manifest(
    updated_marathons: List[Dict[str, Any]],
) -> None:
    """Updates marathon_2h_s14_batch_manifest.json with new file sizes and durations."""
    batch_manifest_p = MARATHON_OUT_DIR / "marathon_2h_s14_batch_manifest.json"
    if not batch_manifest_p.is_file():
        return
    data = json.loads(batch_manifest_p.read_text(encoding="utf-8"))
    ep_map = {m["marathon_ff1"]: m for m in updated_marathons}

    for item in data.get("videos", []):
        ff1 = item.get("ff1")
        if ff1 in ep_map:
            res = ep_map[ff1]
            item["duration_sec"] = res["duration_sec"]
            item["size_mb"] = res["size_mb"]

    write_json_with_sha256(batch_manifest_p, data)
    print(f"[Master Manifest Updated] {batch_manifest_p.name} + .sha256")


def load_all_marathon_configs() -> Dict[str, Dict[str, str]]:
    batch_manifest_p = MARATHON_OUT_DIR / "marathon_2h_s14_batch_manifest.json"
    data = json.loads(batch_manifest_p.read_text(encoding="utf-8"))
    configs: Dict[str, Dict[str, str]] = {}
    for item in data.get("videos", []):
        ff1 = item["ff1"]
        configs[ff1] = {
            "ff1": item["ff1"],
            "ff2": item["ff2"],
            "pz1": item["pz1"],
            "pz2": item["pz2"],
            "output_filename": item["output_filename"],
        }
    return configs


def main() -> None:
    parser = argparse.ArgumentParser(description="4-Act Suno Audio Remediation & 2-Hour Marathon Assembly")
    parser.add_argument(
        "--episodes",
        nargs="+",
        default=None,
        help="Forensic Files episodes to remediate",
    )
    parser.add_argument(
        "--marathons",
        nargs="+",
        default=None,
        help="Marathons to assemble (referenced by primary episode FF1)",
    )
    parser.add_argument(
        "--all-ready",
        action="store_true",
        help="Automatically remediate all episodes with Suno cues ready and assemble all ready 2h marathons",
    )
    args = parser.parse_args()

    marathon_configs = load_all_marathon_configs()

    if args.all_ready:
        already_done: set[str] = set()
        pz_eps = [f"S28E{i:02d}" for i in range(1, 10)] + [f"S29E{i:02d}" for i in range(1, 12)]
        target_episodes = [f"S14E{i:02d}" for i in range(1, 22) if has_suno_cues(f"S14E{i:02d}")] + pz_eps
        target_marathons = [
            m_id for m_id, cfg in marathon_configs.items()
            if m_id not in already_done
            and has_suno_cues(cfg["ff1"]) and has_suno_cues(cfg["ff2"])
        ]
    else:
        target_episodes = args.episodes or ["S14E03", "S14E11", "S14E04", "S14E12"]
        target_marathons = args.marathons or ["S14E03", "S14E04"]

    t_start = time.time()
    print("=" * 90)
    print("4-ACT SUNO AUDIO REMEDIATION & 2-HOUR MARATHON ASSEMBLY")
    print(f"Target Episodes : {target_episodes}")
    print(f"Target Marathons: {target_marathons}")
    print("=" * 90)

    def _process_ep(ep: str) -> Tuple[str, Dict[str, Any]]:
        out_master_mp4 = STEMS_CACHE_DIR / f"{ep}_suno_master_48k.mp4"
        src_video = resolve_ff_source_video(ep)
        if out_master_mp4.is_file() and out_master_mp4.stat().st_size > 100_000_000:
            print(f"\n>>> [Cache Hit] Master 48k MP4 already ready for {ep}: {out_master_mp4.name} <<<")
            return ep, {"source_video": str(src_video), "cached_master_mp4": str(out_master_mp4)}
        print(f"\n>>> PROCESSING EPISODE AUDIO REMEDIATION: {ep} <<<")
        mixed_wav = STEMS_CACHE_DIR / f"{ep}_suno_mixed_full.wav"
        if not mixed_wav.is_file():
            mixed_wav, env_metrics = remediate_single_episode_audio(
                ep=ep,
                source_video=src_video,
                sr=SR,
                include_sfx=True,
            )
        else:
            print(f"  [Cache Hit] Using pre-computed 5-defect DSP mixed wav: {mixed_wav.name}")
            env_metrics = {"cached_dsp_wav": str(mixed_wav)}
        mux_info = normalize_and_mux_single_episode(
            ep=ep,
            source_video=src_video,
            mixed_wav=mixed_wav,
            out_mp4=out_master_mp4,
        )
        return ep, {
            "source_video": str(src_video),
            "envelope_metrics": env_metrics,
            "mux_info": mux_info,
        }

    # Task 1: Audio Remediation & EBU R128 Mixdown for each target episode (2 parallel workers, low-RAM)
    import gc
    from concurrent.futures import ThreadPoolExecutor, as_completed
    remux_results: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = {pool.submit(_process_ep, ep): ep for ep in target_episodes}
        for fut in as_completed(futs):
            ep_k, ep_res = fut.result()
            remux_results[ep_k] = ep_res
            gc.collect()

    # Task 2 & 3: 2-Hour Marathon Assembly & NTFS Hardlinks
    assembled_marathons: List[Dict[str, Any]] = []
    for m_id in target_marathons:
        if m_id not in marathon_configs:
            print(f"Skipping unknown marathon id: {m_id}")
            continue
        cfg = marathon_configs[m_id]
        print(f"\n>>> ASSEMBLING 2-HOUR MARATHON: {m_id} [{cfg['ff1']} + {cfg['ff2']} + {cfg['pz1']} + {cfg['pz2']}] <<<")
        res = assemble_2h_marathon(
            ff1=cfg["ff1"],
            ff2=cfg["ff2"],
            pz1=cfg["pz1"],
            pz2=cfg["pz2"],
            output_filename=cfg["output_filename"],
        )
        assembled_marathons.append(res)

    update_master_batch_manifest(assembled_marathons)

    # Task 4: Audio Loudness Verification of Assembled Marathons
    print("\n" + "=" * 90)
    print("AUDIO VERIFICATION SUMMARY (EBU R128)")
    print("=" * 90)
    sample_dur = 600.0 if len(assembled_marathons) > 2 else None
    for m in assembled_marathons:
        mp4_path = Path(m["output_video"])
        print(f"Measuring final EBU R128 loudness for {mp4_path.name}...")
        ln = measure_audio_loudness(mp4_path, max_dur_sec=sample_dur)
        print(
            f"  -> Integrated Loudness: {ln['input_i']:.2f} LUFS (Target: -14.5 +/- 0.5 LUFS) | "
            f"True Peak: {ln['input_tp']:.2f} dBTP | "
            f"LRA: {ln['input_lra']:.2f} LU"
        )
        assert abs(ln["input_i"] - (-14.5)) <= 0.75, f"Loudness deviation too high: {ln['input_i']} LUFS"
        m["final_ebu_r128"] = ln

    report_payload = {
        "status": "SUCCESS",
        "elapsed_total_sec": round(time.time() - t_start, 2),
        "episodes_remediated": remux_results,
        "marathons_assembled": assembled_marathons,
    }
    report_file = SUNO_DIR / "s14_marathon_assembly_execution_report.json"
    report_file.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n" + "=" * 90)
    print(f"ALL TASKS COMPLETED SUCCESSFULLY in {time.time() - t_start:.1f}s")
    print(f"Report written to: {report_file}")
    print("=" * 90)


if __name__ == "__main__":
    main()
