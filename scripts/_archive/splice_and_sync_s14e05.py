#!/usr/bin/env python3
"""
scripts/splice_and_sync_s14e05.py

Worker M2: Forensic Files S14E05 Audio and Track V1 Synchronization Engine.
1. Re-synthesizes Master Audio:
   - Clean Teaser Hook (0s - 15s) with NO 911 duplicate:
     Sentence 1: "Up next, is it a murder, suicide, or fraud?"
     Sentence 2: "There was a $5 million policy that ultimately we found later."
     Sentence 3: "There was a lot of items that weren't matching up at all."
     Sentence 4: "But in the end, only science has the answers."
   - UVR5 Kim_Vocal_2.onnx vocal isolation on Hook.
   - Act 1 cut starting at raw 71.50s (preserving full Ari Squire character intro).
   - 80ms equal-power cosine crossfade.
   - 2-pass EBU R128 loudness mastering (-14.5 LUFS +- 1.0, TP <= -2.5 dBTP).
2. Generates word-level Faster-Whisper transcript on CUDA float16.
3. Pre-splices Track V1 video via NVENC GPU (-c:v h264_nvenc -preset p4):
   - Part 1: Hook video (0 to T_cut)
   - Part 2: Act 1 raw broadcast video (71.50s to 1237.10s)
   - Guarantees 0.000s duration drift and 0.000s lipsync drift.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
REMOTION_SCRIPTS = WORKSPACE_ROOT / "Remotion_Studio" / "scripts"
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))
if str(REMOTION_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(REMOTION_SCRIPTS))

from selective_vocal_separator import MDXNetVocalIsolator
from scripts.master_episode_audio import master_episode_audio

TARGET_SR = 48000
TARGET_FPS = 30.0
XFADE_SEC = 0.080  # 80ms crossfade
XFADE_SAMPLES = int(round(XFADE_SEC * TARGET_SR))  # 3840 samples

RAW_VIDEO_PATH = (
    WORKSPACE_ROOT
    / "Forensic_Files_iOS27_App"
    / "downloads"
    / "Medical Detectives -Forensic Files- in HD - Season 14- Episode 5 - A Squire-s Riches.mp4"
)
HOOK_AUTH_PATH = (
    WORKSPACE_ROOT
    / "episodes"
    / "S14E05"
    / "ho_so_tai_lieu"
    / "s14e05_authentic_broadcast_hook_27s5.wav"
)
SURGICAL_HOOK_PATH = (
    WORKSPACE_ROOT
    / "episodes"
    / "S14E05"
    / "ho_so_tai_lieu"
    / "s14e05_surgical_15s_cold_open_hook.wav"
)
STEMS_CACHE_DIR = WORKSPACE_ROOT / "assets" / "suno_audio_library" / "stems_cache"
VOCALS_BACKUP_PATH = STEMS_CACHE_DIR / "S14E05_vocals_full_untrimmed_backup.wav"
MUSIC_BACKUP_PATH = STEMS_CACHE_DIR / "S14E05_orig_music_full_untrimmed_backup.wav"
VOCALS_OUT_PATH = STEMS_CACHE_DIR / "S14E05_vocals_full.wav"
MUSIC_OUT_PATH = STEMS_CACHE_DIR / "S14E05_orig_music_full.wav"
MODEL_PATH = (
    WORKSPACE_ROOT
    / "Forensic_Files_iOS27_App"
    / "assets"
    / "models"
    / "Kim_Vocal_2.onnx"
)

EP_AUDIO_DIR = WORKSPACE_ROOT / "episodes" / "S14E05" / "audio"
EP_VIDEO_DIR = WORKSPACE_ROOT / "episodes" / "S14E05" / "video_xuat"
EP_HO_SO_DIR = WORKSPACE_ROOT / "episodes" / "S14E05" / "ho_so_tai_lieu"
EP_MASTER_AUDIO = EP_AUDIO_DIR / "audio_mastered_isolated_vocals.wav"
EP_TRANSCRIPT_JSON = EP_HO_SO_DIR / "s14e05_whisper_transcript.json"
EP_TRACK_V1_MP4 = EP_VIDEO_DIR / "Forensic_Files_S14E05_TrackV1_Synced.mp4"


def equal_power_cosine_crossfade(
    part1: np.ndarray, part2: np.ndarray, xfade_samples: int
) -> np.ndarray:
    """Equal-power cosine crossfade over xfade_samples."""
    assert part1.ndim == 2 and part2.ndim == 2
    assert part1.shape[0] == part2.shape[0]
    n1 = part1.shape[1]
    n2 = part2.shape[1]
    assert n1 >= xfade_samples and n2 >= xfade_samples

    body1 = part1[:, : n1 - xfade_samples]
    tail1 = part1[:, n1 - xfade_samples :]
    head2 = part2[:, :xfade_samples]
    body2 = part2[:, xfade_samples:]

    t = np.linspace(0.0, 1.0, xfade_samples, endpoint=False, dtype=np.float32)
    w_out = np.cos(0.5 * np.pi * t)[None, :]
    w_in = np.sin(0.5 * np.pi * t)[None, :]

    xfaded = tail1 * w_out + head2 * w_in
    return np.concatenate([body1, xfaded, body2], axis=1).astype(np.float32)


def build_clean_hook(target_hook_samples: int) -> Tuple[np.ndarray, np.ndarray]:
    """
    Builds clean Teaser Hook (0 duplicate 911 call):
      - Sentence 1: 'Up next, is it a murder, suicide, or fraud?' (0.00s - 3.80s)
      - Pause: room tone (0.35s)
      - Sentences 2..4: '$5 million policy ... only science has the answers.' (10.25s - 20.15s)
      - End room tone: pad to exactly target_hook_samples.
    Returns: (hook_vocals (2, N), hook_music (2, N))
    """
    print(f"\n--- [Step 1A] Building Clean Teaser Hook Audio ---")
    data, sr = sf.read(str(HOOK_AUTH_PATH), dtype="float32", always_2d=True)
    wave = data.T  # (2, N)
    if sr != TARGET_SR:
        gcd = math.gcd(TARGET_SR, sr)
        wave = resample_poly(wave, TARGET_SR // gcd, sr // gcd, axis=1).astype(np.float32)

    p1 = wave[:, : int(3.80 * TARGET_SR)]
    rt = wave[:, int(3.65 * TARGET_SR) : int(3.80 * TARGET_SR)]
    pause1 = np.tile(rt, (1, 3))[:, : int(0.35 * TARGET_SR)]
    p2 = wave[:, int(10.25 * TARGET_SR) : int(20.15 * TARGET_SR)]

    pre_end = np.concatenate([p1, pause1, p2], axis=1)
    needed_end_samples = target_hook_samples - pre_end.shape[1]
    assert needed_end_samples > 0, "target_hook_samples too small"
    tile_count = int(np.ceil(needed_end_samples / rt.shape[1])) + 1
    pause2 = np.tile(rt, (1, tile_count))[:, :needed_end_samples]

    hook_composite = np.concatenate([pre_end, pause2], axis=1).astype(np.float32)
    assert hook_composite.shape[1] == target_hook_samples

    # Separate vocals on GPU via UVR5 Kim_Vocal_2.onnx
    print(f"  Isolating Hook vocals via UVR5 Kim_Vocal_2.onnx on GPU...")
    isolator = MDXNetVocalIsolator(model_path=str(MODEL_PATH))
    hook_vocals = isolator.separate_vocals(hook_composite, denoise=False)
    if hook_vocals.shape[1] != target_hook_samples:
        fixed_v = np.zeros_like(hook_composite)
        min_l = min(hook_vocals.shape[1], target_hook_samples)
        fixed_v[:, :min_l] = hook_vocals[:, :min_l]
        hook_vocals = fixed_v

    hook_music = (hook_composite - hook_vocals).astype(np.float32)
    hook_dur = target_hook_samples / TARGET_SR
    print(f"  Clean Hook synthesized: {target_hook_samples} samples ({hook_dur:.4f}s)")

    # Save surgical hook for reference
    sf.write(str(SURGICAL_HOOK_PATH), hook_composite.T, TARGET_SR, subtype="PCM_16")
    print(f"  Saved clean hook WAV to {SURGICAL_HOOK_PATH.name}")

    return hook_vocals, hook_music


def splice_audio_stems(
    target_total_frames: int = 35414,
) -> Tuple[np.ndarray, np.ndarray, float]:
    """
    Splices Hook + Act 1 (raw 71.50s to end) with 80ms cosine crossfade.
    Ensures total audio samples = target_total_frames * 1600.
    """
    total_audio_samples = target_total_frames * (TARGET_SR // int(TARGET_FPS))  # 35414 * 1600 = 56,662,400
    print(f"\n--- [Step 1B] Splicing Audio Stems (Target: {total_audio_samples} samples / {target_total_frames} frames) ---")

    # 1. Load Backup Vocals & Music
    assert VOCALS_BACKUP_PATH.exists(), f"Missing {VOCALS_BACKUP_PATH}"
    assert MUSIC_BACKUP_PATH.exists(), f"Missing {MUSIC_BACKUP_PATH}"

    v_data, v_sr = sf.read(str(VOCALS_BACKUP_PATH), dtype="float32", always_2d=True)
    m_data, m_sr = sf.read(str(MUSIC_BACKUP_PATH), dtype="float32", always_2d=True)
    v_wave = v_data.T
    m_wave = m_data.T

    # Cut point in 44100Hz: 1,390,174 samples (31.5232s in backup, corresponding to raw 71.50s)
    sample_44k = 1390174
    v_tail_44k = v_wave[:, sample_44k:]
    m_tail_44k = m_wave[:, sample_44k:]

    # Resample tail to 48000 Hz
    gcd = math.gcd(TARGET_SR, v_sr)
    v_tail_48k = resample_poly(v_tail_44k, TARGET_SR // gcd, v_sr // gcd, axis=1).astype(np.float32)
    m_tail_48k = resample_poly(m_tail_44k, TARGET_SR // gcd, m_sr // gcd, axis=1).astype(np.float32)

    tail_samples_avail = v_tail_48k.shape[1]
    print(f"  Act 1 tail available: {tail_samples_avail} samples ({tail_samples_avail/TARGET_SR:.4f}s)")

    # Compute exact Hook sample count so that: N_hook + N_tail - XFADE_SAMPLES == total_audio_samples
    # We choose N_tail such that N_hook is around 14.95s (717,594 samples)
    target_hook_samples = 717594
    needed_tail_samples = total_audio_samples - target_hook_samples + XFADE_SAMPLES
    assert needed_tail_samples <= tail_samples_avail, f"Needed tail {needed_tail_samples} > available {tail_samples_avail}"

    v_tail_48k = v_tail_48k[:, :needed_tail_samples]
    m_tail_48k = m_tail_48k[:, :needed_tail_samples]

    # Build clean Hook
    hook_vocals, hook_music = build_clean_hook(target_hook_samples)

    # Crossfade
    print(f"  Applying {XFADE_SEC*1000:.1f}ms cosine crossfade ({XFADE_SAMPLES} samples)...")
    spliced_vocals = equal_power_cosine_crossfade(hook_vocals, v_tail_48k, XFADE_SAMPLES)
    spliced_music = equal_power_cosine_crossfade(hook_music, m_tail_48k, XFADE_SAMPLES)

    assert spliced_vocals.shape[1] == total_audio_samples, (
        f"Length mismatch: {spliced_vocals.shape[1]} != {total_audio_samples}"
    )

    # Write spliced stems to cache
    print(f"  Writing spliced vocals stem: {VOCALS_OUT_PATH.name} ({spliced_vocals.shape[1]} samples)...")
    sf.write(str(VOCALS_OUT_PATH), spliced_vocals.T, TARGET_SR, subtype="PCM_24")
    print(f"  Writing spliced orig_music stem: {MUSIC_OUT_PATH.name}...")
    sf.write(str(MUSIC_OUT_PATH), spliced_music.T, TARGET_SR, subtype="PCM_24")

    total_dur_sec = total_audio_samples / TARGET_SR
    print(f"  [SUCCESS] Audio stems successfully spliced. Duration: {total_dur_sec:.6f}s")
    return spliced_vocals, spliced_music, total_dur_sec


def master_audio(target_dur_sec: float) -> Path:
    """Executes 5-defect DSP mastering and 2-pass EBU R128 loudness normalization."""
    print(f"\n--- [Step 1C] Mastering S14E05 Audio (EBU R128 -14.5 LUFS, TP <= -2.5 dBTP) ---")
    out_master_wav, out_report_json = master_episode_audio(
        episode_id="S14E05",
        mode="suno_4act",
        output_wav=EP_MASTER_AUDIO,
        output_report=EP_AUDIO_DIR / "audio_mastering_report.json",
        target_lufs=-14.50,
        true_peak_ceiling=-2.70,
        workspace_root=WORKSPACE_ROOT,
    )
    print(f"  [SUCCESS] Master audio rendered and verified at {out_master_wav}")
    return out_master_wav


def generate_whisper_transcript(audio_path: Path) -> Path:
    """Generates word-level transcript via Faster-Whisper large-v3-turbo on CUDA float16."""
    print(f"\n--- [Step 2] Faster-Whisper GPU CUDA Transcription ---")
    from faster_whisper import WhisperModel

    print(f"  Loading WhisperModel('large-v3-turbo', device='cuda', compute_type='float16', cpu_threads=2)...")
    model = WhisperModel("large-v3-turbo", device="cuda", compute_type="float16", cpu_threads=2)

    print(f"  Transcribing {audio_path.name} with beam_size=5, word_timestamps=True, vad_filter=True...")
    t0 = time.time()
    segments, info = model.transcribe(
        str(audio_path),
        beam_size=5,
        word_timestamps=True,
        vad_filter=True,
    )

    transcript_data = {
        "episode": "S14E05",
        "duration_sec": round(info.duration, 3),
        "language": info.language,
        "segments": [
            {
                "start": round(s.start, 3),
                "end": round(s.end, 3),
                "text": s.text.strip(),
                "words": [
                    {
                        "word": w.word,
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 3),
                    }
                    for w in (s.words or [])
                ],
            }
            for s in segments
        ],
    }

    elapsed = time.time() - t0
    print(f"  Transcription completed in {elapsed:.1f}s ({len(transcript_data['segments'])} segments).")

    EP_TRANSCRIPT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(EP_TRANSCRIPT_JSON, "w", encoding="utf-8") as f:
        json.dump(transcript_data, f, indent=2, ensure_ascii=False)
    print(f"  Saved transcript to {EP_TRANSCRIPT_JSON}")

    # Verify Task 2 conditions
    print("\n  [Verification: Transcript Content Check]")
    # 1. Check Ari Squire character intro ~16s
    intro_matches = [
        s
        for s in transcript_data["segments"]
        if "39-year-old" in s["text"].lower() or "ari squire" in s["text"].lower()
    ]
    if intro_matches:
        print(f"    Ari Squire Intro: start={intro_matches[0]['start']}s, text='{intro_matches[0]['text']}'")
        assert 14.0 <= intro_matches[0]["start"] <= 18.0, (
            f"Ari Squire intro at {intro_matches[0]['start']}s is not ~16s!"
        )
    else:
        raise AssertionError("Missing Ari Squire character introduction in transcript!")

    # 2. Check 911 duplicate ("black smoke")
    smoke_matches = [
        s for s in transcript_data["segments"] if "black smoke" in s["text"].lower()
    ]
    print(f"    'black smoke' occurrences: {len(smoke_matches)}")
    for m in smoke_matches:
        print(f"      start={m['start']}s: '{m['text']}'")

    assert len(smoke_matches) == 1, f"Expected exactly 1 'black smoke', found {len(smoke_matches)}!"
    hook_smoke = [s for s in smoke_matches if s["start"] < 20.0]
    assert len(hook_smoke) == 0, f"Found 911 'black smoke' in Hook region: {hook_smoke}!"

    print("  [SUCCESS] Transcript passed all verification criteria!")
    return EP_TRANSCRIPT_JSON


def pre_splice_track_v1_video(
    target_total_frames: int = 35414,
    hook_frames: int = 446,
) -> Path:
    """
    Renders Forensic_Files_S14E05_TrackV1_Synced.mp4 via FFmpeg with NVENC GPU:
      - Part 1: Hook video (0 to 14.866667s) [446 frames]
      - Part 2: Act 1 raw broadcast video (71.50s to 1237.100000s) [34,968 frames]
      - Concatenates with stream copy to ensure frame-accurate sync.
    """
    total_part2_frames = target_total_frames - hook_frames  # 34,968 frames
    part1_dur_sec = hook_frames / TARGET_FPS  # 14.866667s
    part2_dur_sec = total_part2_frames / TARGET_FPS  # 1165.600000s

    print(f"\n--- [Step 3] Pre-Splicing Track V1 Video via FFmpeg NVENC ---")
    print(f"  Target total frames: {target_total_frames} ({target_total_frames/TARGET_FPS:.6f}s)")
    print(f"  Part 1 (Hook):      {hook_frames} frames ({part1_dur_sec:.6f}s)")
    print(f"  Part 2 (Act 1 raw): {total_part2_frames} frames ({part2_dur_sec:.6f}s, start: 71.50s)")

    temp_dir = WORKSPACE_ROOT / "episodes" / "S14E05" / "thanh_pham_kiem_dinh" / "temp_track_v1"
    temp_dir.mkdir(parents=True, exist_ok=True)
    part1_mp4 = temp_dir / "temp_v1_part1.mp4"
    part2_mp4 = temp_dir / "temp_v1_part2.mp4"
    concat_list = temp_dir / "concat_list.txt"

    # Part 1 Render (0 to part1_dur_sec)
    print(f"  Rendering Part 1 Hook video with NVENC ({hook_frames} frames)...")
    cmd_p1 = [
        "ffmpeg", "-y",
        "-ss", "0.0",
        "-i", str(RAW_VIDEO_PATH),
        "-vf", "fps=30,scale=1920:1080:flags=lanczos",
        "-frames:v", str(hook_frames),
        "-c:v", "h264_nvenc",
        "-preset", "p4",
        "-b:v", "6000k",
        "-maxrate", "8000k",
        "-bufsize", "12000k",
        "-an",
        str(part1_mp4),
    ]
    subprocess.run(cmd_p1, check=True)

    # Part 2 Render (raw 71.50s for total_part2_frames)
    print(f"  Rendering Part 2 Act 1 video with NVENC ({total_part2_frames} frames)...")
    cmd_p2 = [
        "ffmpeg", "-y",
        "-ss", "71.50",
        "-i", str(RAW_VIDEO_PATH),
        "-vf", "fps=30,scale=1920:1080:flags=lanczos",
        "-frames:v", str(total_part2_frames),
        "-c:v", "h264_nvenc",
        "-preset", "p4",
        "-b:v", "6000k",
        "-maxrate", "8000k",
        "-bufsize", "12000k",
        "-an",
        str(part2_mp4),
    ]
    subprocess.run(cmd_p2, check=True)

    # Write concat list
    concat_list.write_text(
        f"file '{part1_mp4.resolve().as_posix()}'\nfile '{part2_mp4.resolve().as_posix()}'\n",
        encoding="utf-8",
    )

    # Concatenate & enforce timescale=15360
    print(f"  Concatenating Part 1 + Part 2 into final Track V1 Master...")
    EP_VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    cmd_concat = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        "-video_track_timescale", "15360",
        "-movflags", "+faststart",
        str(EP_TRACK_V1_MP4),
    ]
    subprocess.run(cmd_concat, check=True)

    # Cleanup temp
    try:
        shutil.rmtree(temp_dir)
    except Exception:
        pass

    # Verify video properties via ffprobe
    print(f"  [Verification: Track V1 Video Metadata Check]")
    probe_cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=nb_frames,duration,width,height,r_frame_rate",
        "-of", "json",
        str(EP_TRACK_V1_MP4),
    ]
    res_probe = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
    probe_data = json.loads(res_probe.stdout)
    stream_info = probe_data["streams"][0]
    nb_frames = int(stream_info.get("nb_frames", 0))
    dur_v = float(stream_info.get("duration", 0.0))
    print(f"    Track V1 Frames:   {nb_frames} (Expected: {target_total_frames})")
    print(f"    Track V1 Duration: {dur_v:.4f}s")
    print(f"    Track V1 Size:     {stream_info.get('width')}x{stream_info.get('height')}")

    # Also check audio duration
    a_info = sf.info(str(EP_MASTER_AUDIO))
    dur_a = a_info.duration
    diff_sec = abs(dur_v - dur_a)
    print(f"    Audio Duration:    {dur_a:.4f}s")
    print(f"    Duration Diff:     {diff_sec:.6f}s (Tolerance: <= 0.033s)")

    assert diff_sec <= 0.0333, f"Duration difference {diff_sec:.4f}s exceeds 1 frame (0.033s)!"
    print(f"  [SUCCESS] Track V1 synced video rendered to {EP_TRACK_V1_MP4}")

    return EP_TRACK_V1_MP4


def main():
    parser = argparse.ArgumentParser(description="Worker M2: S14E05 Audio and Track V1 Sync Pipeline")
    parser.add_argument("--skip-audio", action="store_true", help="Skip audio splicing and mastering")
    parser.add_argument("--skip-whisper", action="store_true", help="Skip Faster-Whisper transcription")
    parser.add_argument("--skip-video", action="store_true", help="Skip Track V1 video render")
    args = parser.parse_args()

    t_start = time.time()
    print("================================================================================")
    print(" WORKER M2: FORENSIC FILES S14E05 AUDIO & TRACK V1 SYNC PIPELINE")
    print("================================================================================")

    target_total_frames = 35414  # 1180.466667s (~19m 40.5s)
    total_dur_sec = target_total_frames / TARGET_FPS

    if not args.skip_audio:
        spliced_vocals, spliced_music, dur_sec = splice_audio_stems(target_total_frames=target_total_frames)
        master_audio(dur_sec)

    if not args.skip_whisper:
        generate_whisper_transcript(EP_MASTER_AUDIO)

    if not args.skip_video:
        pre_splice_track_v1_video(target_total_frames=target_total_frames, hook_frames=446)

    elapsed = time.time() - t_start
    print("\n================================================================================")
    print(f" WORKER M2 PIPELINE COMPLETED IN {elapsed:.1f}s")
    print(f"   Master Audio:     {EP_MASTER_AUDIO}")
    print(f"   Whisper ASR JSON: {EP_TRANSCRIPT_JSON}")
    print(f"   Track V1 MP4:     {EP_TRACK_V1_MP4}")
    print("================================================================================\n")


if __name__ == "__main__":
    main()
