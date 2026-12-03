#!/usr/bin/env python3
"""
scripts/extract_suno_test_slices.py

Extracts 10-30s real defect slices from cached audio stems in:
  assets/suno_audio_library/stems_cache/
and cues in:
  assets/suno_audio_library/
into:
  assets/suno_audio_library/test_slices/

Covers the 5 Suno audio replacement defects:
  1. Defect 1: Loud-music pause ghost bleed in vocal stem (S14E01 [25.0s .. 45.0s])
  2. Defect 2: Rapid envelope amplitude jumps > 3 dB / 180ms (S14E01 [26.0s .. 46.0s])
  3. Defect 3: 54-second mechanical Suno loop periodicity (S14E01 Act 2 Cue 2 Slice A & B, step = 51.514s)
  4. Defect 4: Static 2000 Hz cut truncating high-frequency air in non-dialogue pauses (S14E01 [0.0s .. 20.0s])
  5. Defect 5: Loss of scene Foley/SFX from discarded orig_music (S14E09 [1124.0s .. 1138.0s] .38 gunshots)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Dict, Any, List

import numpy as np
import soundfile as sf

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STEMS_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library" / "stems_cache"
DEFAULT_CUES_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library"
DEFAULT_OUT_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library" / "test_slices"

SR = 44100


def tile_cue_legacy(cue_wave: np.ndarray, total_samples: int, sr: int = SR) -> np.ndarray:
    """
    Simulates the legacy _tile_with_xfade from scripts/suno_envelope_replace_s14e01_2h.py.
    Trims 3s head/tail from cue, then tiles with 2.5s crossfade.
    """
    if cue_wave.shape[1] > sr * 12:
        cue = cue_wave[:, sr * 3 : cue_wave.shape[1] - sr * 3]
    else:
        cue = cue_wave
    src_len = cue.shape[1]
    xfade = int(2.5 * sr)
    step = src_len - xfade

    fade_in = (0.5 * (1.0 - np.cos(np.pi * np.arange(xfade, dtype=np.float32) / xfade)))[None, :]
    fade_out = 1.0 - fade_in

    buf = np.zeros((2, total_samples), dtype=np.float32)
    cursor = 0
    while cursor < total_samples:
        take = min(src_len, total_samples - cursor)
        if cursor == 0:
            buf[:, :take] = cue[:, :take]
        else:
            ov = min(xfade, take)
            buf[:, cursor : cursor + ov] = (
                buf[:, cursor : cursor + ov] * fade_out[:, :ov] + cue[:, :ov] * fade_in[:, :ov]
            )
            if take > ov:
                buf[:, cursor + ov : cursor + take] = cue[:, ov:take]
        cursor += step
    return buf


def extract_slices(
    stems_dir: Path = DEFAULT_STEMS_DIR,
    cues_dir: Path = DEFAULT_CUES_DIR,
    out_dir: Path = DEFAULT_OUT_DIR,
) -> List[Dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, Any]] = []

    print(f"=== Extracting Suno Defect Test Slices ===")
    print(f"Source stems directory: {stems_dir}")
    print(f"Source cues directory:  {cues_dir}")
    print(f"Destination directory:  {out_dir}")

    # Helper function to read, slice, and write
    def _slice_stem(
        src_file: Path,
        start_sec: float,
        end_sec: float,
        dest_filename: str,
        label: str,
        defect_id: int,
    ) -> Dict[str, Any]:
        if not src_file.is_file():
            print(f"  [WARN] Source file not found: {src_file}")
            return {}

        st_frame = int(start_sec * SR)
        en_frame = int(end_sec * SR)
        data, sr = sf.read(str(src_file), start=st_frame, stop=en_frame, dtype="float32", always_2d=True)
        # Transpose to (channels, samples)
        data = data.T
        dest_path = out_dir / dest_filename
        # Save as standard 16-bit PCM WAV (or float32)
        sf.write(str(dest_path), data.T, sr, subtype="PCM_16")

        rms = float(np.sqrt(np.mean(data ** 2)) + 1e-12)
        peak = float(np.max(np.abs(data)))
        db_rms = 20.0 * np.log10(rms)
        db_peak = 20.0 * np.log10(peak)

        info = {
            "defect_id": defect_id,
            "label": label,
            "filename": dest_filename,
            "src_file": str(src_file.name),
            "start_sec": start_sec,
            "end_sec": end_sec,
            "duration_sec": round(end_sec - start_sec, 3),
            "samples": data.shape[1],
            "channels": data.shape[0],
            "sr": sr,
            "rms_dbfs": round(db_rms, 2),
            "peak_dbfs": round(db_peak, 2),
        }
        manifest.append(info)
        print(f"  [Defect {defect_id}] {dest_filename:38s} | {info['duration_sec']:5.1f}s | RMS: {db_rms:6.2f} dBFS | Peak: {db_peak:6.2f} dBFS")
        return info

    # 1. Defect 1: Loud-Music Pause Ghost Bleed in Vocal Stem (S14E01 [25.0s .. 45.0s])
    s14e01_voc = stems_dir / "S14E01_vocals_full.wav"
    s14e01_mus = stems_dir / "S14E01_orig_music_full.wav"
    _slice_stem(s14e01_voc, 25.0, 45.0, "defect1_s14e01_25s_45s_vocals.wav", "S14E01 Vocal Pause Bleed", 1)
    _slice_stem(s14e01_mus, 25.0, 45.0, "defect1_s14e01_25s_45s_orig_music.wav", "S14E01 Orig Music Pause Bed", 1)

    # 2. Defect 2: Rapid Envelope Amplitude Jumping (S14E01 [26.0s .. 46.0s])
    _slice_stem(s14e01_mus, 26.0, 46.0, "defect2_s14e01_26s_46s_orig_music.wav", "S14E01 Orig Music Step Jumps", 2)
    _slice_stem(s14e01_voc, 26.0, 46.0, "defect2_s14e01_26s_46s_vocals.wav", "S14E01 Vocals for Jump Window", 2)
    suno_cue1 = cues_dir / "suno_cue_01_act1_cold_open.wav"
    _slice_stem(suno_cue1, 3.0, 23.0, "defect2_suno_cue1_20s.wav", "Suno Cue 1 Bed Slice (20s)", 2)

    # 3. Defect 3: 54s Mechanical Suno Loop Periodicity (Cue 2 Loop Step Period = 51.514s)
    suno_cue2 = cues_dir / "suno_cue_02_act2_investigation.wav"
    if suno_cue2.is_file():
        c2_data, sr = sf.read(str(suno_cue2), dtype="float32", always_2d=True)
        c2_data = c2_data.T
        # Generate 320 seconds of legacy tiled stream
        tiled_stream = tile_cue_legacy(c2_data, total_samples=int(320.0 * SR), sr=SR)
        
        # Slice A: [200.0s .. 215.0s] (15s)
        # Slice B: [251.514s .. 266.514s] (15s, exactly 51.514s step apart)
        sa_st, sa_en = int(200.0 * SR), int(215.0 * SR)
        sb_st, sb_en = int(251.514 * SR), int(266.514 * SR)
        slice_a = tiled_stream[:, sa_st:sa_en]
        slice_b = tiled_stream[:, sb_st:sb_en]

        sf.write(str(out_dir / "defect3_suno_cue2_slice_a.wav"), slice_a.T, SR, subtype="PCM_16")
        sf.write(str(out_dir / "defect3_suno_cue2_slice_b.wav"), slice_b.T, SR, subtype="PCM_16")

        corr = float(np.corrcoef(slice_a[0], slice_b[0])[0, 1])
        print(f"  [Defect 3] defect3_suno_cue2_slice_a.wav         |  15.0s | Cycle 1 [200.0s .. 215.0s]")
        print(f"  [Defect 3] defect3_suno_cue2_slice_b.wav         |  15.0s | Cycle 2 [251.514s .. 266.514s] (Corr = {corr:.6f})")

        manifest.append({
            "defect_id": 3,
            "label": "Suno Cue 2 Cycle A",
            "filename": "defect3_suno_cue2_slice_a.wav",
            "start_sec": 200.0,
            "end_sec": 215.0,
            "duration_sec": 15.0,
            "sr": SR,
        })
        manifest.append({
            "defect_id": 3,
            "label": "Suno Cue 2 Cycle B (Identical Repetition)",
            "filename": "defect3_suno_cue2_slice_b.wav",
            "start_sec": 251.514,
            "end_sec": 266.514,
            "duration_sec": 15.0,
            "sr": SR,
            "legacy_cross_correlation": round(corr, 6),
        })

    # 4. Defect 4: Static 2000 Hz Low-Pass Cut Truncating HF in Non-Dialogue Intervals (S14E01 [0.0s .. 20.0s])
    _slice_stem(s14e01_mus, 0.0, 20.0, "defect4_s14e01_0s_20s_orig_music.wav", "S14E01 Cold Open Orig Music", 4)
    _slice_stem(s14e01_voc, 0.0, 20.0, "defect4_s14e01_0s_20s_vocals.wav", "S14E01 Cold Open Vocals", 4)
    _slice_stem(suno_cue1, 3.0, 23.0, "defect4_suno_cue1_0s_20s.wav", "Suno Cue 1 Full Bandwidth (20s)", 4)

    # 5. Defect 5: Total Loss of Scene SFX / Foley from Discarded orig_music (S14E09 [1124.0s .. 1138.0s])
    s14e09_mus = stems_dir / "S14E09_orig_music_full.wav"
    s14e09_voc = stems_dir / "S14E09_vocals_full.wav"
    _slice_stem(s14e09_mus, 1124.0, 1138.0, "defect5_s14e09_1124s_1138s_orig_music.wav", "S14E09 Gunshot Foley Transients", 5)
    _slice_stem(s14e09_voc, 1124.0, 1138.0, "defect5_s14e09_1124s_1138s_vocals.wav", "S14E09 Vocals During Gunshots", 5)

    # Optional Bonus Slice: S14E01 [180.0s .. 195.0s] 911 phone ring SFX
    _slice_stem(s14e01_mus, 180.0, 195.0, "defect5_s14e01_180s_195s_911_orig_music.wav", "S14E01 911 Phone Ring SFX", 5)

    # Save manifest JSON
    manifest_path = out_dir / "test_slices_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"\nManifest saved to: {manifest_path} ({len(manifest)} slices recorded)")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract Suno 5-Defect Test Slices")
    parser.add_argument("--stems-dir", type=Path, default=DEFAULT_STEMS_DIR, help="Path to stems_cache/")
    parser.add_argument("--cues-dir", type=Path, default=DEFAULT_CUES_DIR, help="Path to Suno cues directory")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for slices")
    args = parser.parse_args()

    extract_slices(args.stems_dir, args.cues_dir, args.out_dir)
