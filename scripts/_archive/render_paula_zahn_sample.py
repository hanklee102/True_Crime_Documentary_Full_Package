"""
Full Production Pipeline for Paula Zahn Tail Sample Video (S29E09).
100% Remediation Architecture:
1. 100% Visual Coverage:
   - ZERO original Investigation Discovery broadcast video frames exposed.
   - 100% visual track covered by continuous alternating sequence of 1080p B-roll clips (3.5s–4.5s)
     and authentic case photos (4.5s–5.5s).
2. Buttery-Smooth, Jitter-Free Ken Burns Zoom:
   - Pre-rendered using Python OpenCV (cv2.warpAffine with float32 sub-pixel coordinates
     and cv2.INTER_CUBIC interpolation) at 30.0 fps progressive.
   - Zero integer pixel-rounding jitter.
3. Clean Audio Narrative:
   - Cuts: [0.0s – 88.0s] (Cold open hook) + [140.0s – 2463.73s] (Core narrative). Total: 2411.71s (~40.2 min).
   - Excised: host monologue ("Hi, I'm Paula Zahn...") at 88s–140s and outro credits at 2463.73s.
4. Two-Pass EBU R128 Loudness Normalization:
   - Target: -14.5 LUFS, True Peak <= -1.0 dBTP, 48000 Hz AAC stereo.
5. Output Deliverable:
   output_paula_zahn_tail/Paula_Zahn_Tail_Sample_S29E09.mp4
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

SOURCE_VIDEO = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/S29E09_Source.mp4")
CLEAN_AUDIO_WAV = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/s29e09_clean_narrative.wav")
BROLL_VAULT_INDEX = Path("d:/True_Crime_Documentary_Full_Package/assets/broll_cache/broll_vault_index.json")
CASE_PHOTOS_DIR = Path("d:/True_Crime_Documentary_Full_Package/assets/broll_cache/s29e09/case_photos")
PHOTO_CLIPS_DIR = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/photo_clips")

TEMP_DIR = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/temp_render")
OUTPUT_VIDEO = Path("d:/True_Crime_Documentary_Full_Package/output_paula_zahn_tail/Paula_Zahn_Tail_Sample_S29E09.mp4")

# Timeline total duration: 88.0 + (2463.73 - 140.0) = 2411.73s (~40.2 minutes)
TIMELINE_TOTAL_DURATION = 2411.71

# 12 Act Structure (~200s per act) for modular, crash-resilient rendering
ACT_BOUNDARIES = [
    (0.0, 200.0, "Act 01: Cold Open & Missing Report"),
    (200.0, 400.0, "Act 02: Initial Search & Weld County Alert"),
    (400.0, 600.0, "Act 03: Vehicle Discovery & Crime Scene"),
    (600.0, 800.0, "Act 04: Sheriff Investigation & Evidence Log"),
    (800.0, 1000.0, "Act 05: Autopsy Findings & Forensics"),
    (1000.0, 1200.0, "Act 06: Suspect Scrutiny & Alibi Check"),
    (1200.0, 1400.0, "Act 07: The Decades Turn Cold"),
    (1400.0, 1600.0, "Act 08: Cold Case Reopening & Family Hope"),
    (1600.0, 1800.0, "Act 09: CBI Laboratory DNA Breakthrough"),
    (1800.0, 2000.0, "Act 10: CODIS Hit on James Herman Dye"),
    (2000.0, 2200.0, "Act 11: Wichita Arrest & Extradition"),
    (2200.0, TIMELINE_TOTAL_DURATION, "Act 12: Trial, Verdict & Justice Delivered"),
]


def ensure_clean_audio() -> Path:
    """Extract clean audio narrative [0-88s] + [140-2463.73s] to 48kHz stereo WAV."""
    if CLEAN_AUDIO_WAV.exists() and CLEAN_AUDIO_WAV.stat().st_size > 400_000_000:
        print(f"[Audio Pipeline] Clean audio WAV exists: {CLEAN_AUDIO_WAV.name} ({CLEAN_AUDIO_WAV.stat().st_size/(1024*1024):.1f} MB)")
        return CLEAN_AUDIO_WAV

    print("[Audio Pipeline] Extracting clean audio narrative from S29E09_Source.mp4...")
    cmd = [
        "ffmpeg", "-y",
        "-ss", "0.0", "-t", "88.0", "-i", str(SOURCE_VIDEO),
        "-ss", "140.0", "-t", "2323.73", "-i", str(SOURCE_VIDEO),
        "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[a];[a]aformat=sample_rates=48000:channel_layouts=stereo[out]",
        "-map", "[out]",
        "-c:a", "pcm_s16le",
        str(CLEAN_AUDIO_WAV),
    ]
    subprocess.run(cmd, check=True)
    print(f"[Audio Pipeline] Successfully extracted clean audio: {CLEAN_AUDIO_WAV.name}")
    return CLEAN_AUDIO_WAV


def ensure_photo_zoom_clips() -> List[Tuple[Path, Path]]:
    """
    Ensure all 23 case photos are pre-rendered into smooth float32 Ken Burns zoom clips.
    Returns list of pairs: [(photo_XX_zoom_in.mp4, photo_XX_zoom_out.mp4), ...]
    """
    PHOTO_CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    photos = sorted(list(CASE_PHOTOS_DIR.glob("*.jpg")) + list(CASE_PHOTOS_DIR.glob("*.png")))
    assert len(photos) >= 20, f"Expected >= 20 photos in {CASE_PHOTOS_DIR}, found {len(photos)}"

    dur = 6.0
    fps = 30.0
    n_frames = int(round(dur * fps))
    pairs: List[Tuple[Path, Path]] = []

    print(f"[Photo Engine] Verifying/rendering {len(photos)*2} Ken Burns clips via OpenCV float32...")
    for idx, p in enumerate(photos, 1):
        in_clip = PHOTO_CLIPS_DIR / f"photo_{idx:02d}_zoom_in.mp4"
        out_clip = PHOTO_CLIPS_DIR / f"photo_{idx:02d}_zoom_out.mp4"
        pairs.append((in_clip, out_clip))

        # Check if already rendered
        if in_clip.exists() and in_clip.stat().st_size > 50000 and out_clip.exists() and out_clip.stat().st_size > 50000:
            continue

        data = np.fromfile(str(p), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        assert img is not None, f"Failed to load image: {p}"
        h, w = img.shape[:2]

        for mode, target_file in [("zoom_in", in_clip), ("zoom_out", out_clip)]:
            if target_file.exists() and target_file.stat().st_size > 50000:
                continue

            cmd = [
                "ffmpeg", "-y",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-s", "1920x1080", "-pix_fmt", "bgr24", "-r", "30",
                "-i", "-",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                "-pix_fmt", "yuv420p",
                str(target_file),
            ]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for f_idx in range(n_frames):
                alpha = f_idx / (n_frames - 1)
                s = (1.0 + 0.10 * alpha) if mode == "zoom_in" else (1.10 - 0.10 * alpha)
                ww = w / s
                hh = h / s
                x0 = (w - ww) / 2.0
                y0 = (h - hh) / 2.0
                src_pts = np.float32([[x0, y0], [x0 + ww, y0], [x0, y0 + hh]])
                dst_pts = np.float32([[0.0, 0.0], [1920.0, 0.0], [0.0, 1080.0]])
                M = cv2.getAffineTransform(src_pts, dst_pts)
                frame = cv2.warpAffine(img, M, (1920, 1080), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            proc.wait()

    print(f"[Photo Engine] All {len(photos)*2} Ken Burns photo zoom clips verified ready!")
    return pairs


def load_resources() -> Tuple[List[str], List[Tuple[Path, Path]]]:
    with open(BROLL_VAULT_INDEX, "r", encoding="utf-8") as f:
        broll_data = json.load(f)
    brolls = [clip["path"] for clip in broll_data.get("clips", [])]
    photo_pairs = ensure_photo_zoom_clips()
    return brolls, photo_pairs


def build_act_sequence(
    act_dur: float,
    brolls: List[str],
    photo_pairs: List[Tuple[Path, Path]],
    act_index: int,
) -> List[Dict[str, Any]]:
    """
    Build a 100% continuous alternating visual sequence of B-rolls and Ken Burns photos
    that sums EXACTLY to act_dur with ZERO gaps and ZERO original broadcast video exposed.
    """
    broll_durations = [3.8, 4.2, 3.6, 4.5, 4.0, 3.5, 4.4, 4.1]
    photo_durations = [4.8, 5.2, 4.6, 5.0, 4.5, 5.4, 4.7, 5.1]

    seq: List[Dict[str, Any]] = []
    curr_t = 0.0
    seg_idx = 0
    broll_offset = (act_index - 1) * 25
    photo_offset = (act_index - 1) * 10

    while curr_t < (act_dur - 0.1):
        rem = act_dur - curr_t

        if seg_idx % 2 == 0:
            # B-roll slot
            raw_dur = broll_durations[seg_idx % len(broll_durations)]
            dur = min(raw_dur, rem)
            if rem < 2.0 and seq:
                # Merge tiny remainder into previous segment
                seq[-1]["duration"] = round(seq[-1]["duration"] + rem, 3)
                curr_t = act_dur
                break

            b_idx = (broll_offset + seg_idx // 2) % len(brolls)
            clip_path = brolls[b_idx]
            seq.append({
                "type": "broll",
                "path": clip_path,
                "duration": round(dur, 3),
            })
            curr_t += dur
        else:
            # Case Photo slot
            raw_dur = photo_durations[seg_idx % len(photo_durations)]
            dur = min(raw_dur, rem)
            if rem < 2.0 and seq:
                seq[-1]["duration"] = round(seq[-1]["duration"] + rem, 3)
                curr_t = act_dur
                break

            p_idx = (photo_offset + seg_idx // 2) % len(photo_pairs)
            in_clip, out_clip = photo_pairs[p_idx]
            photo_clip = in_clip if ((seg_idx // 2) % 2 == 0) else out_clip
            seq.append({
                "type": "photo",
                "path": str(photo_clip.resolve()),
                "duration": round(dur, 3),
            })
            curr_t += dur

        seg_idx += 1

    total_calc = sum(s["duration"] for s in seq)
    diff = round(act_dur - total_calc, 3)
    if abs(diff) > 0.001 and seq:
        seq[-1]["duration"] = round(seq[-1]["duration"] + diff, 3)

    return seq


def render_act(
    act_index: int,
    act_start: float,
    act_end: float,
    act_title: str,
    sequence: List[Dict[str, Any]],
    temp_dir: Path,
) -> Path:
    out_act = temp_dir / f"act_{act_index:02d}.mp4"
    if out_act.exists() and out_act.stat().st_size > 10_000_000:
        print(f"  [{act_title}] Already rendered: {out_act.name} ({out_act.stat().st_size / (1024*1024):.1f} MB)")
        return out_act

    act_dur = round(act_end - act_start, 3)
    print(f"\n--- RENDERING {act_title} [{act_start:.2f}s - {act_end:.2f}s] ({len(sequence)} visual clips, 100% coverage) ---")

    inputs: List[str] = []
    # Input 0: Audio from clean WAV
    inputs.extend(["-ss", f"{act_start:.3f}", "-t", f"{act_dur:.3f}", "-i", str(CLEAN_AUDIO_WAV.resolve())])

    # Inputs 1..N: Visual segments
    fc_filters: List[str] = []
    concat_tags: List[str] = []

    for idx, seg in enumerate(sequence, 1):
        dur = seg["duration"]
        inputs.extend(["-stream_loop", "-1", "-t", f"{dur + 1.0:.3f}", "-i", seg["path"]])
        fc_filters.append(
            f"[{idx}:v]scale=1920:1080:flags=bicubic,fps=30,setsar=1,trim=0:{dur:.3f},setpts=PTS-STARTPTS[v_{idx}];"
        )
        concat_tags.append(f"[v_{idx}]")

    num_clips = len(sequence)
    fc_filters.append("".join(concat_tags) + f"concat=n={num_clips}:v=1:a=0[v_act];")
    fc_filters.append("[0:a]aformat=sample_rates=48000:channel_layouts=stereo[a_act]")

    fc_script_path = temp_dir / f"act_{act_index:02d}_filter.txt"
    with open(fc_script_path, "w", encoding="utf-8") as f:
        f.write("\n".join(fc_filters))

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex_script", str(fc_script_path.resolve()),
        "-map", "[v_act]",
        "-map", "[a_act]",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-t", f"{act_dur:.3f}",
        "-movflags", "+faststart",
        str(out_act),
    ]

    t0 = time.time()
    subprocess.run(cmd, check=True)
    elapsed = time.time() - t0
    size_mb = out_act.stat().st_size / (1024 * 1024)
    print(f"  [DONE {act_title}] Rendered {out_act.name} in {elapsed:.1f}s ({size_mb:.1f} MB, {size_mb/(act_dur/60):.1f} MB/min)")
    return out_act


def concatenate_acts(act_files: List[Path], temp_dir: Path) -> Path:
    concat_list = temp_dir / "act_concat_list.txt"
    with open(concat_list, "w", encoding="utf-8") as f:
        for a in act_files:
            f.write(f"file '{a.resolve().as_posix()}'\n")

    unnorm_path = temp_dir / "full_unnormalized.mp4"
    print(f"\n[Concat Demuxer] Concatenating {len(act_files)} acts to {unnorm_path.name}...")
    cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        "-movflags", "+faststart",
        str(unnorm_path),
    ]
    t0 = time.time()
    subprocess.run(cmd, check=True)
    print(f"[Concat Demuxer] Concatenated in {time.time()-t0:.1f}s ({unnorm_path.stat().st_size / (1024*1024):.1f} MB)")
    return unnorm_path


def apply_two_pass_loudnorm(unnorm_video: Path, final_output: Path) -> Path:
    final_output.parent.mkdir(parents=True, exist_ok=True)
    print("\n" + "="*70)
    print("STEP: TWO-PASS EBU R128 AUDIO NORMALIZATION (-14.5 LUFS)")
    print("="*70)

    print("[loudnorm Pass 1] Measuring integrated loudness & dynamics...")
    meas_cmd = [
        "ffmpeg", "-y",
        "-i", str(unnorm_video),
        "-vn",
        "-af", "loudnorm=I=-14.5:TP=-2.0:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    res = subprocess.run(meas_cmd, capture_output=True, text=True, check=False)
    stderr = res.stderr

    json_match = re.search(r"\{[\s\S]*\"input_i\"[\s\S]*\}", stderr)
    assert json_match is not None, f"Failed to parse loudnorm JSON from stderr:\n{stderr[-1000:]}"
    meas = json.loads(json_match.group(0))
    print(f"  Measured Input I:      {meas.get('input_i')} LUFS")
    print(f"  Measured Input TP:     {meas.get('input_tp')} dBTP")
    print(f"  Measured Input LRA:    {meas.get('input_lra')} LU")
    print(f"  Measured Input Thresh: {meas.get('input_thresh')} LUFS")
    print(f"  Target Offset:         {meas.get('target_offset')}")

    print("\n[loudnorm Pass 2] Applying normalization and muxing to final deliverable...")
    pass2_filter = (
        f"loudnorm=I=-14.5:TP=-2.0:LRA=11:"
        f"measured_I={meas.get('input_i')}:"
        f"measured_TP={meas.get('input_tp')}:"
        f"measured_LRA={meas.get('input_lra')}:"
        f"measured_thresh={meas.get('input_thresh')}:"
        f"offset={meas.get('target_offset')}:linear=false,"
        f"alimiter=limit=-1.5dB:level=false,"
        f"aformat=sample_rates=48000:channel_layouts=stereo"
    )

    norm_cmd = [
        "ffmpeg", "-y",
        "-i", str(unnorm_video),
        "-af", pass2_filter,
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-movflags", "+faststart",
        str(final_output),
    ]
    t0 = time.time()
    subprocess.run(norm_cmd, check=True)
    elapsed = time.time() - t0
    final_mb = final_output.stat().st_size / (1024 * 1024)
    print(f"[loudnorm Pass 2] Completed in {elapsed:.1f}s -> {final_output} ({final_mb:.1f} MB)")
    return final_output


def main() -> None:
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    t_start_all = time.time()

    print("="*70)
    print("PAULA ZAHN TAIL SAMPLE VIDEO: 100% VISUAL COVERAGE & JITTER-FREE KEN BURNS")
    print("="*70)

    # 1. Clean audio narrative
    ensure_clean_audio()

    # 2. Pre-render Ken Burns zoom clips and load B-rolls
    brolls, photo_pairs = load_resources()

    # 3. Clean intermediate concat files to ensure fresh final concat
    for old_file in [TEMP_DIR / "full_unnormalized.mp4", TEMP_DIR / "act_concat_list.txt"]:
        try:
            if old_file.exists():
                old_file.unlink()
        except Exception:
            pass
    # Clean incomplete acts (< 10MB)
    for old_act in TEMP_DIR.glob("act_*.mp4"):
        if old_act.stat().st_size < 10_000_000:
            try:
                old_act.unlink()
            except Exception:
                pass

    # 4. Render each of the 12 Acts with 100% visual coverage
    act_files: List[Path] = []
    for idx, (st, et, title) in enumerate(ACT_BOUNDARIES, 1):
        act_dur = round(et - st, 3)
        sequence = build_act_sequence(act_dur, brolls, photo_pairs, idx)
        act_p = render_act(idx, st, et, title, sequence, TEMP_DIR)
        act_files.append(act_p)

    # 5. Concatenate acts
    unnorm_video = concatenate_acts(act_files, TEMP_DIR)

    # 6. Two-Pass Audio Normalization
    final_video = apply_two_pass_loudnorm(unnorm_video, OUTPUT_VIDEO)

    total_time = time.time() - t_start_all
    print("\n" + "="*70)
    print(f"PRODUCTION COMPLETE IN {total_time/60:.2f} MINUTES!")
    print(f"DELIVERABLE: {final_video}")
    print("="*70)


if __name__ == "__main__":
    main()
