#!/usr/bin/env python3
"""
scripts/splice_s14e05_stems.py
Excises the 42.72s rambling diesel monologue from S14E05 audio stems
and splices the 15.86s Teaser Hook with an 80ms equal-power cosine crossfade.
"""

import math
import shutil
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

WORKSPACE = Path(r"d:\True_Crime_Documentary_Full_Package")
HOOK_PATH = WORKSPACE / "episodes" / "S14E05" / "ho_so_tai_lieu" / "s14e05_surgical_15s_cold_open_hook.wav"
VOCALS_PATH = WORKSPACE / "assets" / "suno_audio_library" / "stems_cache" / "S14E05_vocals_full.wav"
ORIG_MUSIC_PATH = WORKSPACE / "assets" / "suno_audio_library" / "stems_cache" / "S14E05_orig_music_full.wav"

TARGET_SR = 48000
RAW_SPLICE_SEC = 86.80
RAW_START_OFFSET = 40.00
TAIL_START_SEC = RAW_SPLICE_SEC - RAW_START_OFFSET  # 46.80s
XFADE_SEC = 0.080  # 80ms crossfade


def equal_power_cosine_crossfade(part1: np.ndarray, part2: np.ndarray, xfade_samples: int) -> np.ndarray:
    """
    Splices part1 (2, N1) and part2 (2, N2) with an equal-power cosine crossfade
    over xfade_samples:
      fade_out(t) = cos(pi/2 * t / L)
      fade_in(t) = sin(pi/2 * t / L)
    satisfying: fade_out(t)^2 + fade_in(t)^2 = 1.0 (constant power).
    """
    assert part1.ndim == 2 and part2.ndim == 2, "Audio must be (channels, samples)"
    assert part1.shape[0] == part2.shape[0], "Channel count must match"

    n1 = part1.shape[1]
    n2 = part2.shape[1]
    assert n1 >= xfade_samples and n2 >= xfade_samples, "Parts must be longer than xfade length"

    # Pre-crossfade body of part1
    body1 = part1[:, : n1 - xfade_samples]
    tail1 = part1[:, n1 - xfade_samples :]

    # Crossfade head of part2
    head2 = part2[:, : xfade_samples]
    body2 = part2[:, xfade_samples :]

    # Ramps
    t = np.linspace(0.0, 1.0, xfade_samples, endpoint=False, dtype=np.float32)
    # Cosine equal-power weights
    w_out = np.cos(0.5 * np.pi * t)[None, :]
    w_in = np.sin(0.5 * np.pi * t)[None, :]

    xfaded = tail1 * w_out + head2 * w_in
    return np.concatenate([body1, xfaded, body2], axis=1).astype(np.float32)


def main():
    print("=== S14E05 AUDIO STEM SPLICER ===")
    print(f"Loading Teaser Hook: {HOOK_PATH.name}...")
    hook_data, hook_sr = sf.read(str(HOOK_PATH), dtype="float32", always_2d=True)
    hook_wave = hook_data.T  # (2, N)
    if hook_sr != TARGET_SR:
        gcd = math.gcd(TARGET_SR, hook_sr)
        hook_wave = resample_poly(hook_wave, TARGET_SR // gcd, hook_sr // gcd, axis=1).astype(np.float32)

    hook_dur = hook_wave.shape[1] / TARGET_SR
    print(f"Hook duration: {hook_dur:.4f}s ({hook_wave.shape[1]} samples at {TARGET_SR} Hz)")

    # 1. Splice Vocals
    print(f"\nLoading Vocals Stem: {VOCALS_PATH.name}...")
    v_data, v_sr = sf.read(str(VOCALS_PATH), dtype="float32", always_2d=True)
    v_wave = v_data.T

    # Take tail from TAIL_START_SEC (46.80s)
    tail_sample = int(round(TAIL_START_SEC * v_sr))
    v_tail = v_wave[:, tail_sample:]

    if v_sr != TARGET_SR:
        gcd = math.gcd(TARGET_SR, v_sr)
        v_tail = resample_poly(v_tail, TARGET_SR // gcd, v_sr // gcd, axis=1).astype(np.float32)

    tail_dur = v_tail.shape[1] / TARGET_SR
    print(f"Vocals tail duration: {tail_dur:.4f}s ({v_tail.shape[1]} samples at {TARGET_SR} Hz)")

    xfade_samples = int(round(XFADE_SEC * TARGET_SR))
    print(f"Applying {XFADE_SEC*1000:.1f}ms equal-power cosine crossfade ({xfade_samples} samples)...")
    spliced_vocals = equal_power_cosine_crossfade(hook_wave, v_tail, xfade_samples)
    spliced_dur = spliced_vocals.shape[1] / TARGET_SR
    print(f"Spliced vocals duration: {spliced_dur:.4f}s ({spliced_vocals.shape[1]} samples)")

    # Backup original vocals
    backup_v = VOCALS_PATH.with_name(f"{VOCALS_PATH.stem}_untrimmed_backup.wav")
    if not backup_v.exists():
        print(f"Backing up original vocals to {backup_v.name}...")
        shutil.copy2(VOCALS_PATH, backup_v)

    # Write spliced vocals
    print(f"Writing spliced vocals to {VOCALS_PATH.name}...")
    sf.write(str(VOCALS_PATH), spliced_vocals.T, TARGET_SR, subtype="PCM_24")

    # 2. Splice Original Music Stem
    if ORIG_MUSIC_PATH.exists():
        print(f"\nLoading Orig Music Stem: {ORIG_MUSIC_PATH.name}...")
        m_data, m_sr = sf.read(str(ORIG_MUSIC_PATH), dtype="float32", always_2d=True)
        m_wave = m_data.T

        m_tail = m_wave[:, tail_sample:]
        if m_sr != TARGET_SR:
            gcd = math.gcd(TARGET_SR, m_sr)
            m_tail = resample_poly(m_tail, TARGET_SR // gcd, m_sr // gcd, axis=1).astype(np.float32)

        # Hook portion for music: zeros with smooth fade-in
        hook_music = np.zeros_like(hook_wave)
        spliced_music = equal_power_cosine_crossfade(hook_music, m_tail, xfade_samples)

        backup_m = ORIG_MUSIC_PATH.with_name(f"{ORIG_MUSIC_PATH.stem}_untrimmed_backup.wav")
        if not backup_m.exists():
            print(f"Backing up original music to {backup_m.name}...")
            shutil.copy2(ORIG_MUSIC_PATH, backup_m)

        print(f"Writing spliced orig music to {ORIG_MUSIC_PATH.name}...")
        sf.write(str(ORIG_MUSIC_PATH), spliced_music.T, TARGET_SR, subtype="PCM_24")

    print("\n[SUCCESS] Audio stems successfully spliced and synchronized!")


if __name__ == "__main__":
    main()
