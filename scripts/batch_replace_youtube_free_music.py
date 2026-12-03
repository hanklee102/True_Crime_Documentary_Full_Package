#!/usr/bin/env python3
"""
Batch Redo All 15 Videos Using Real YouTube Audio Library Tracks (`assets/youtube_audio_library/`).
Keeps `MDXNetVocalIsolator` and YouTube Audio Library cache loaded in RAM across all jobs.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Tuple

import soundfile as sf

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
SCRIPTS_DIR = WORKSPACE_ROOT / "scripts"
REMOTION_SCRIPTS_DIR = WORKSPACE_ROOT / "Remotion_Studio" / "scripts"
for p in (SCRIPTS_DIR, REMOTION_SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from detect_and_remove_music_uvr5 import (
    DEFAULT_MODEL_PATH,
    _load_youtube_audio_library_cache,
    format_timestamp,
    parse_segments_arg,
    remove_music_from_segments,
)
from selective_vocal_separator import MDXNetVocalIsolator

TAIL_DIR = WORKSPACE_ROOT / "output_paula_zahn_tail"
EPISODES_DIR = WORKSPACE_ROOT / "episodes"

# All 15 videos requested by the user:
# (label, input_path, canonical_paths_to_update, segments_str, vocals_already_clean)
JOBS = [
    # 1. Fast jobs where segments already contain 100% isolated vocals in *_NoMusic.mp4 (9 videos)
    (
        "Paula_Zahn_Tail_S29E06",
        TAIL_DIR / "Paula_Zahn_Tail_S29E06_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S29E06.mp4", TAIL_DIR / "Paula_Zahn_Tail_S29E06_NoMusic.mp4"],
        "20:14-20:50,38:29-39:26",
        True,
    ),
    (
        "Paula_Zahn_Tail_S28E02",
        TAIL_DIR / "Paula_Zahn_Tail_S28E02_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S28E02.mp4", TAIL_DIR / "Paula_Zahn_Tail_S28E02_NoMusic.mp4"],
        "06:24-06:58,17:45-18:21",
        True,
    ),
    (
        "Paula_Zahn_Tail_S28E05",
        TAIL_DIR / "Paula_Zahn_Tail_S28E05_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S28E05.mp4", TAIL_DIR / "Paula_Zahn_Tail_S28E05_NoMusic.mp4"],
        "24:22-25:03,35:43-36:42",
        True,
    ),
    (
        "Paula_Zahn_Tail_S28E06",
        TAIL_DIR / "Paula_Zahn_Tail_S28E06_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S28E06.mp4", TAIL_DIR / "Paula_Zahn_Tail_S28E06_NoMusic.mp4"],
        "10:14-10:57,15:43-16:41",
        True,
    ),
    (
        "Paula_Zahn_Tail_S28E08",
        TAIL_DIR / "Paula_Zahn_Tail_S28E08_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S28E08.mp4", TAIL_DIR / "Paula_Zahn_Tail_S28E08_NoMusic.mp4"],
        "09:56-11:13,38:21-39:32",
        True,
    ),
    (
        "Paula_Zahn_Tail_S29E02",
        TAIL_DIR / "Paula_Zahn_Tail_S29E02_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S29E02.mp4", TAIL_DIR / "Paula_Zahn_Tail_S29E02_NoMusic.mp4"],
        "19:40-20:41",
        True,
    ),
    (
        "Paula_Zahn_Tail_S29E03",
        TAIL_DIR / "Paula_Zahn_Tail_S29E03_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S29E03.mp4", TAIL_DIR / "Paula_Zahn_Tail_S29E03_NoMusic.mp4"],
        "05:47-06:41",
        True,
    ),
    (
        "Paula_Zahn_Tail_S29E09",
        TAIL_DIR / "Paula_Zahn_Tail_S29E09_NoMusic.mp4",
        [TAIL_DIR / "Paula_Zahn_Tail_S29E09.mp4", TAIL_DIR / "Paula_Zahn_Tail_S29E09_NoMusic.mp4"],
        "35:54-36:51",
        True,
    ),
    (
        "Forensic_Files_S14E01",
        EPISODES_DIR / "S14E01" / "video_xuat" / "Forensic_Files_S14E01_Purebread_V4_Full16x9_NoMusic.mp4",
        [
            EPISODES_DIR / "S14E01" / "video_xuat" / "Forensic_Files_S14E01_Purebread_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E01" / "video_xuat" / "Forensic_Files_S14E01_Purebread_V4_Full16x9_NoMusic.mp4",
            EPISODES_DIR / "S14E01" / "video_xuat" / "Forensic_Files_S14E01_Purebread_V4_Full16x9_FreeMusic.mp4",
        ],
        "17:31-18:00",
        True,
    ),
    # 2. Short-segment Forensic Files V4 episodes (5 videos)
    (
        "Forensic_Files_S14E03",
        EPISODES_DIR / "S14E03" / "video_xuat" / "Forensic_Files_S14E03_HellsKitchen_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E03" / "video_xuat" / "Forensic_Files_S14E03_HellsKitchen_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E03" / "video_xuat" / "Forensic_Files_S14E03_HellsKitchen_V4_Full16x9_FreeMusic.mp4",
        ],
        "13:30-14:15",
        False,
    ),
    (
        "Forensic_Files_S14E11",
        EPISODES_DIR / "S14E11" / "video_xuat" / "Forensic_Files_S14E11_WaterLogged_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E11" / "video_xuat" / "Forensic_Files_S14E11_WaterLogged_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E11" / "video_xuat" / "Forensic_Files_S14E11_WaterLogged_V4_Full16x9_FreeMusic.mp4",
        ],
        "16:43-17:10",
        False,
    ),
    (
        "Forensic_Files_S14E13",
        EPISODES_DIR / "S14E13" / "video_xuat" / "Forensic_Files_S14E13_LowMaintenance_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E13" / "video_xuat" / "Forensic_Files_S14E13_LowMaintenance_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E13" / "video_xuat" / "Forensic_Files_S14E13_LowMaintenance_V4_Full16x9_FreeMusic.mp4",
        ],
        "17:00-18:00",
        False,
    ),
    (
        "Forensic_Files_S14E17",
        EPISODES_DIR / "S14E17" / "video_xuat" / "Forensic_Files_S14E17_SeeingRed_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E17" / "video_xuat" / "Forensic_Files_S14E17_SeeingRed_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E17" / "video_xuat" / "Forensic_Files_S14E17_SeeingRed_V4_Full16x9_FreeMusic.mp4",
        ],
        "00:00-01:10",
        False,
    ),
    (
        "Forensic_Files_S14E16",
        EPISODES_DIR / "S14E16" / "video_xuat" / "Forensic_Files_S14E16_GoneBallistic_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E16" / "video_xuat" / "Forensic_Files_S14E16_GoneBallistic_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E16" / "video_xuat" / "Forensic_Files_S14E16_GoneBallistic_V4_Full16x9_FreeMusic.mp4",
        ],
        "01:34-03:07,16:23-17:29",
        False,
    ),
    # 3. Long-segment Forensic Files V4 episodes (3 videos)
    (
        "Forensic_Files_S14E05",
        EPISODES_DIR / "S14E05" / "video_xuat" / "Forensic_Files_S14E05_ASquiresRiches_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E05" / "video_xuat" / "Forensic_Files_S14E05_ASquiresRiches_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E05" / "video_xuat" / "Forensic_Files_S14E05_ASquiresRiches_V4_Full16x9_FreeMusic.mp4",
        ],
        "00:00-04:52,09:28-20:05",
        False,
    ),
    (
        "Forensic_Files_S14E07",
        EPISODES_DIR / "S14E07" / "video_xuat" / "Forensic_Files_S14E07_FreezeFramed_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E07" / "video_xuat" / "Forensic_Files_S14E07_FreezeFramed_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E07" / "video_xuat" / "Forensic_Files_S14E07_FreezeFramed_V4_Full16x9_FreeMusic.mp4",
        ],
        "00:00-14:58,16:07-19:10",
        False,
    ),
    (
        "Forensic_Files_S14E10",
        EPISODES_DIR / "S14E10" / "video_xuat" / "Forensic_Files_S14E10_FilteredOut_V4_Full16x9_FreeMusic.mp4",
        [
            EPISODES_DIR / "S14E10" / "video_xuat" / "Forensic_Files_S14E10_FilteredOut_V4_Full16x9.mp4",
            EPISODES_DIR / "S14E10" / "video_xuat" / "Forensic_Files_S14E10_FilteredOut_V4_Full16x9_FreeMusic.mp4",
        ],
        "00:37-08:03,10:04-19:15",
        False,
    ),
]


def main() -> int:
    sr = 44100
    print("[INIT] Pre-loading 6 YouTube Audio Library tracks into RAM...")
    yt_cache = _load_youtube_audio_library_cache(sr)
    for tr in yt_cache:
        print(f"  - {tr['name']} ({tr['root_note']}, Centroid={tr['centroid_hz']} Hz)")

    print("[INIT] Initializing UVR5 Kim_Vocal_2.onnx on GPU (fast single-pass denoise=False)...")
    isolator = MDXNetVocalIsolator(DEFAULT_MODEL_PATH)
    print(f"       Active Provider: {getattr(isolator, 'active_provider', 'DmlExecutionProvider')}")

    summary_rows = []
    for job_idx, (label, in_mp4, target_paths, seg_str, vocals_clean) in enumerate(JOBS, 1):
        t_job = time.time()
        print(f"\n==================================================================")
        print(f"[{job_idx:02d}/{len(JOBS):02d}] Processing {label} | Segments: {seg_str} | CleanVocals={vocals_clean}")
        print(f"==================================================================")

        with tempfile.TemporaryDirectory(prefix=f"yt_batch_{label}_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            extracted_wav = tmp_path / "input_44k.wav"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(in_mp4),
                    "-vn",
                    "-acodec",
                    "pcm_f32le",
                    "-ar",
                    str(sr),
                    "-ac",
                    "2",
                    str(extracted_wav),
                ],
                check=True,
            )
            audio_data, _ = sf.read(str(extracted_wav), dtype="float32", always_2d=True)
            wave_2ch = audio_data.T
            total_duration = wave_2ch.shape[1] / float(sr)

            segments = parse_segments_arg(seg_str, total_duration)
            cleaned_wave, seg_stats = remove_music_from_segments(
                wave_2ch=wave_2ch,
                sr=sr,
                segments=segments,
                isolator=isolator,
                music_gain=0.0,
                replace_with_free_music=True,
                vocals_already_clean=False,
                fast_gpu=True,
                vocal_cache_prefix=label,
            )

            cleaned_wav = tmp_path / "cleaned_44k.wav"
            sf.write(str(cleaned_wav), cleaned_wave.T, sr, subtype="PCM_16")

            staged_mp4 = in_mp4.parent / f"__yt_staged_{label}.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(in_mp4),
                    "-i",
                    str(cleaned_wav),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-b:a",
                    "192k",
                    "-movflags",
                    "+faststart",
                    str(staged_mp4),
                ],
                check=True,
            )

        # Link staged_mp4 to all target canonical paths
        linked_any = False
        for tp in target_paths:
            try:
                if tp.exists():
                    tp.unlink()
                os.link(staged_mp4, tp)
                linked_any = True
            except PermissionError:
                print(f"  [WARN] {tp.name} is open in another process; keeping backup at {tp.with_name(tp.stem + '_YTLib.mp4')}")
                alt = tp.with_name(tp.stem + "_YTLib.mp4")
                if alt.exists():
                    alt.unlink()
                os.link(staged_mp4, alt)
                linked_any = True

        if linked_any and staged_mp4.exists():
            staged_mp4.unlink()

        report_path = target_paths[0].with_suffix(".music_removal_report.json")
        report_payload = {
            "label": label,
            "output_video": str(target_paths[0]),
            "duration_sec": round(total_duration, 2),
            "mode": "replaced_with_youtube_audio_library",
            "segments_cleaned": seg_stats,
            "elapsed_sec": round(time.time() - t_job, 2),
        }
        report_path.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        summary_rows.append(report_payload)
        print(f"  -> Completed {label} in {report_payload['elapsed_sec']}s")

    summary_file = WORKSPACE_ROOT / "assets" / "youtube_audio_library" / "batch_16_videos_summary.json"
    summary_file.write_text(json.dumps(summary_rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[ALL DONE] Saved full batch summary to: {summary_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
