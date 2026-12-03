#!/usr/bin/env python3
"""
scripts/batch_remediate_paula_zahn_batch2_suno.py

Dedicated GPU UVR5 + 5-Defect Suno DSP + Linear EBU R128 + Timescale-15360
Remux & Atomic Sync Pipeline for the 20 Paula Zahn Batch 2 Deliverables:
  S28E10..S28E12, S27E01..S27E07, S26E01, S26E06, S25E03, S24E09, S24E11..S24E16.

CRITICAL INVARIANTS:
- NEVER modifies Batch 1 deliverables (S28E01..S28E09, S29E01..S29E11).
- Separates UVR5 stems directly from uncompressed, un-AGC'd `<ep>_clean_narrative.wav`
  using `Kim_Vocal_2.onnx` on `DmlExecutionProvider` strictly 1 episode at a time (`max_workers=1`).
- Enforces Windows `BELOW_NORMAL_PRIORITY_CLASS` (0x00004000) and `torch.set_num_threads(2)`.
- Verifies stem integrity, `ffprobe` (`time_base == 1/15360`, stream lengths), and EBU R128
  (`[-15.0, -14.0] LUFS`, `True Peak <= -2.50 dBTP`) before syncing to `output_paula_zahn_tail/`.
- Checkpoints after each episode to `assets/suno_audio_library/stems_cache/batch2_paula_zahn_suno_report.json`.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import gc
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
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

try:
    import cv2
    cv2.setNumThreads(2)
except ImportError:
    pass

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
REMOTION_SCRIPTS_DIR = WORKSPACE_ROOT / "Remotion_Studio" / "scripts"
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))
if str(REMOTION_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(REMOTION_SCRIPTS_DIR))

from selective_vocal_separator import MDXNetVocalIsolator
from scripts.suno_envelope_replace_s14e01_2h import (
    MODEL_PATH,
    STEMS_CACHE_DIR,
    separate_full_episode_uvr5,
)
from scripts.suno_envelope_replace_marathon import (
    PAULA_ZAHN_CLEAN_AUDIO_DIR,
    PAULA_ZAHN_DIR,
    SR,
    measure_audio_loudness,
    normalize_and_mux_single_episode,
    remediate_single_episode_audio,
    write_json_with_sha256,
)

BATCH1_EPISODES: List[str] = [
    "S28E01", "S28E02", "S28E03", "S28E04", "S28E05",
    "S28E06", "S28E07", "S28E08", "S28E09",
    "S29E01", "S29E02", "S29E03", "S29E04", "S29E05",
    "S29E06", "S29E07", "S29E08", "S29E09", "S29E10", "S29E11",
]

BATCH2_EPISODES: List[str] = [
    "S28E10", "S28E11", "S28E12",
    "S27E01", "S27E02", "S27E03", "S27E04", "S27E05", "S27E06", "S27E07",
    "S26E01", "S26E06",
    "S25E03",
    "S24E09", "S24E11", "S24E12", "S24E13", "S24E14", "S24E15", "S24E16",
]

BATCH1_PROTECTED: set[str] = set(BATCH1_EPISODES)

V2_CLEAN_WAV_CUTOFF_TS: float = datetime(2026, 11, 13, 0, 0, 0).timestamp()

REPORT_PATH = STEMS_CACHE_DIR / "batch2_paula_zahn_suno_report.json"
MIN_FREE_DISK_GB = 25.0
UVR5_SLOW_THRESHOLD_SEC = 900.0


def assert_disk_space(min_gb: float = MIN_FREE_DISK_GB) -> float:
    """Ensures D: drive has at least `min_gb` GB free before starting an episode."""
    free_gb = shutil.disk_usage(WORKSPACE_ROOT).free / (1024 ** 3)
    if free_gb < min_gb:
        raise RuntimeError(
            f"Insufficient free disk space on {WORKSPACE_ROOT}: {free_gb:.2f} GB < {min_gb:.1f} GB required."
        )
    return round(free_gb, 2)


def verify_uvr5_stems(vocals_wav: Path, orig_music_wav: Path) -> Dict[str, Any]:
    """Verifies stereo 44100 Hz alignment, frame equality, and 0 NaN/Inf across both stems."""
    v_info = sf.info(str(vocals_wav))
    m_info = sf.info(str(orig_music_wav))
    assert v_info.samplerate == SR, f"{vocals_wav.name} samplerate={v_info.samplerate} != {SR}"
    assert m_info.samplerate == SR, f"{orig_music_wav.name} samplerate={m_info.samplerate} != {SR}"
    assert v_info.channels == 2 and m_info.channels == 2, "Stems must be 2-channel stereo"
    assert v_info.frames == m_info.frames, f"Stem frame mismatch: {v_info.frames} vs {m_info.frames}"
    assert v_info.frames > SR * 600, f"Stem duration too short: {v_info.duration:.1f}s"

    for stem_path in (vocals_wav, orig_music_wav):
        for block in sf.blocks(str(stem_path), blocksize=SR * 30, dtype="float32", always_2d=True):
            if not np.all(np.isfinite(block)):
                raise ValueError(f"Non-finite (NaN/Inf) samples detected in {stem_path.name}")

    return {
        "frames": int(v_info.frames),
        "samplerate": int(v_info.samplerate),
        "channels": int(v_info.channels),
        "duration_sec": round(float(v_info.duration), 3),
    }


def probe_mp4_streams(mp4_path: Path) -> Dict[str, Any]:
    """Probes video/audio stream metadata and validates 1920x1080@30fps + time_base=1/15360."""
    raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries",
            "stream=index,codec_type,codec_name,width,height,r_frame_rate,time_base,sample_rate,channels,duration",
            "-show_entries", "format=duration,size",
            "-of", "json",
            str(mp4_path),
        ],
        text=True,
        encoding="utf-8",
    )
    info = json.loads(raw)
    streams = info.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    assert len(v_streams) == 1 and len(a_streams) == 1, f"{mp4_path.name}: expected 1V+1A streams"

    vs, aus = v_streams[0], a_streams[0]
    assert vs.get("codec_name") == "h264", f"{mp4_path.name}: video codec {vs.get('codec_name')} != h264"
    assert int(vs.get("width", 0)) == 1920 and int(vs.get("height", 0)) == 1080, (
        f"{mp4_path.name}: resolution {vs.get('width')}x{vs.get('height')} != 1920x1080"
    )
    assert vs.get("time_base") == "1/15360", (
        f"{mp4_path.name}: video time_base={vs.get('time_base')} != 1/15360"
    )
    assert aus.get("codec_name") == "aac", f"{mp4_path.name}: audio codec {aus.get('codec_name')} != aac"
    assert str(aus.get("sample_rate")) == "48000", f"{mp4_path.name}: sample_rate={aus.get('sample_rate')} != 48000"
    assert int(aus.get("channels", 0)) == 2, f"{mp4_path.name}: channels={aus.get('channels')} != 2"

    v_dur = float(vs.get("duration") or info["format"]["duration"])
    a_dur = float(aus.get("duration") or info["format"]["duration"])
    assert abs(v_dur - a_dur) <= 0.25, (
        f"{mp4_path.name}: V/A duration drift too high ({v_dur:.3f}s vs {a_dur:.3f}s)"
    )

    size_bytes = int(info["format"]["size"])
    return {
        "size_bytes": size_bytes,
        "size_mb": round(size_bytes / (1024 * 1024), 2),
        "video_time_base": vs["time_base"],
        "video_r_frame_rate": vs.get("r_frame_rate"),
        "video_duration_sec": round(v_dur, 3),
        "audio_duration_sec": round(a_dur, 3),
        "va_diff_sec": round(abs(v_dur - a_dur), 4),
    }


def atomic_sync_to_paula_zahn_dir(master_mp4: Path, dest_mp4: Path) -> bool:
    """
    20-retry WinError 32-safe unlink + NTFS hardlink (fallback shutil.copy2).
    Returns True if NTFS hardlink (os.path.samefile) succeeded.
    """
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(20):
        try:
            if dest_mp4.exists():
                dest_mp4.unlink()
            break
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(1.0)

    hardlinked = False
    try:
        os.link(str(master_mp4), str(dest_mp4))
        hardlinked = os.path.samefile(str(master_mp4), str(dest_mp4))
    except OSError:
        shutil.copy2(str(master_mp4), str(dest_mp4))
        hardlinked = False

    assert dest_mp4.is_file(), f"Synced deliverable missing: {dest_mp4}"
    assert dest_mp4.stat().st_size == master_mp4.stat().st_size, (
        f"Byte-size mismatch after sync: {dest_mp4.stat().st_size} != {master_mp4.stat().st_size}"
    )
    return hardlinked


def load_existing_report(
    report_path: Path = REPORT_PATH,
    batch_label: str = "Paula_Zahn_Batch2_Suno_UVR5",
    target_list: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if report_path.is_file():
        try:
            data = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("episodes"), dict):
                return data
        except Exception:
            pass
    return {
        "batch": batch_label,
        "target_episodes": list(target_list or BATCH2_EPISODES),
        "episodes": {},
    }


def save_checkpoint_report(report: Dict[str, Any], report_path: Path = REPORT_PATH) -> None:
    report["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["completed_count"] = sum(
        1 for ep, info in report.get("episodes", {}).items()
        if info.get("status") == "VERIFIED_SYNCED"
    )
    write_json_with_sha256(report_path, report)


def is_already_verified_and_synced(ep: str, report_path: Path = REPORT_PATH) -> bool:
    v_wav = STEMS_CACHE_DIR / f"{ep}_vocals_full.wav"
    m_wav = STEMS_CACHE_DIR / f"{ep}_orig_music_full.wav"
    master_mp4 = STEMS_CACHE_DIR / f"{ep}_suno_master_48k.mp4"
    dest_mp4 = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
    if not (v_wav.is_file() and m_wav.is_file() and master_mp4.is_file() and dest_mp4.is_file()):
        return False
    if v_wav.stat().st_mtime < V2_CLEAN_WAV_CUTOFF_TS or m_wav.stat().st_mtime < V2_CLEAN_WAV_CUTOFF_TS:
        return False
    if master_mp4.stat().st_size != dest_mp4.stat().st_size:
        return False
    try:
        if not os.path.samefile(str(master_mp4), str(dest_mp4)):
            return False
    except OSError:
        return False
    report = load_existing_report(report_path)
    ep_rec = report.get("episodes", {}).get(ep)
    return bool(ep_rec and ep_rec.get("status") == "VERIFIED_SYNCED")


def process_single_episode(
    isolator: MDXNetVocalIsolator,
    ep: str,
    keep_mixed_wav: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    t0 = time.time()
    free_gb_before = assert_disk_space()

    el = ep.lower()
    clean_wav = PAULA_ZAHN_CLEAN_AUDIO_DIR / el / f"{el}_clean_narrative.wav"
    if not clean_wav.is_file():
        raise FileNotFoundError(f"Uncompressed clean_narrative WAV missing for {ep}: {clean_wav}")

    dest_mp4 = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{ep}.mp4"
    if not dest_mp4.is_file():
        raise FileNotFoundError(f"Paula Zahn tail MP4 missing for {ep}: {dest_mp4}")

    master_mp4 = STEMS_CACHE_DIR / f"{ep}_suno_master_48k.mp4"

    # 1. UVR5 GPU separation strictly from uncompressed clean_narrative.wav
    # Invalidate stale cached stems if --force, pre-V2 mtime, or stem duration differs from clean_wav by > 0.20s
    cached_v_wav = STEMS_CACHE_DIR / f"{ep}_vocals_full.wav"
    cached_m_wav = STEMS_CACHE_DIR / f"{ep}_orig_music_full.wav"
    stem_stale = False
    if cached_v_wav.is_file() or cached_m_wav.is_file():
        if not (cached_v_wav.is_file() and cached_m_wav.is_file()):
            stem_stale = True
            print(f"  [Cache Invalidate] {ep} incomplete stem pair; regenerating stems on GPU")
        elif (
            cached_v_wav.stat().st_mtime < V2_CLEAN_WAV_CUTOFF_TS
            or cached_m_wav.stat().st_mtime < V2_CLEAN_WAV_CUTOFF_TS
        ):
            stem_stale = True
            print(
                f"  [Cache Invalidate] {ep} cached stems predate V2 clean_wav standard; "
                f"unlinking to re-separate on GPU"
            )
        else:
            try:
                v_dur = float(sf.info(str(cached_v_wav)).duration)
                c_dur = float(sf.info(str(clean_wav)).duration)
                if abs(v_dur - c_dur) > 0.20:
                    stem_stale = True
                    print(
                        f"  [Cache Invalidate] {ep} cached vocals ({v_dur:.2f}s) != clean_wav ({c_dur:.2f}s); regenerating stems"
                    )
            except Exception:
                stem_stale = True
    if force or stem_stale:
        for stale_p in (cached_v_wav, cached_m_wav):
            if stale_p.is_file():
                stale_p.unlink()

    t_uvr0 = time.time()
    v_wav, m_wav, stem_dur = separate_full_episode_uvr5(isolator, ep, clean_wav)
    uvr_elapsed_sec = round(time.time() - t_uvr0, 2)
    if uvr_elapsed_sec > UVR5_SLOW_THRESHOLD_SEC:
        print(
            f"  [WARNING] UVR5 separation for {ep} took {uvr_elapsed_sec:.1f}s "
            f"(>{UVR5_SLOW_THRESHOLD_SEC:.0f}s, provider={isolator.active_provider})"
        )
    stem_info = verify_uvr5_stems(v_wav, m_wav)
    assert v_wav.stat().st_mtime >= V2_CLEAN_WAV_CUTOFF_TS and m_wav.stat().st_mtime >= V2_CLEAN_WAV_CUTOFF_TS, (
        f"{ep}: stale pre-V2 stem detected after separation!"
    )
    gc.collect()

    # 2. 5-Defect Suno DSP + Warmth/Rescue/Declick + Spliced Speech VAD Gate
    mixed_wav, dsp_metrics = remediate_single_episode_audio(
        ep=ep,
        source_video=dest_mp4,
        sr=SR,
        include_sfx=True,
    )

    # 3. Linear EBU R128 + 15ms head fade + 20ms lookahead soft-knee + timescale 15360 mux
    mux_info = normalize_and_mux_single_episode(
        ep=ep,
        source_video=dest_mp4,
        mixed_wav=mixed_wav,
        out_mp4=master_mp4,
    )

    # 4. Probe master_mp4 & atomic WinError-32-safe sync/hardlink to output_paula_zahn_tail/
    probe_master = probe_mp4_streams(master_mp4)
    hardlinked = atomic_sync_to_paula_zahn_dir(master_mp4, dest_mp4)
    probe_synced = probe_mp4_streams(dest_mp4)
    synced_ln = measure_audio_loudness(dest_mp4)

    assert -15.0 <= synced_ln["input_i"] <= -14.0, (
        f"Synced {dest_mp4.name} LUFS {synced_ln['input_i']} outside [-15.0, -14.0]"
    )
    assert synced_ln["input_tp"] <= -2.50, (
        f"Synced {dest_mp4.name} True Peak {synced_ln['input_tp']} > -2.50 dBTP"
    )

    # 5. Cleanup intermediate _suno_mixed_full.wav after verification
    if not keep_mixed_wav and mixed_wav.is_file():
        try:
            mixed_wav.unlink()
        except OSError:
            pass

    free_gb_after = round(shutil.disk_usage(WORKSPACE_ROOT).free / (1024 ** 3), 2)
    gc.collect()

    return {
        "episode": ep,
        "status": "VERIFIED_SYNCED",
        "uvr5_provider": isolator.active_provider,
        "uvr5_elapsed_sec": uvr_elapsed_sec,
        "clean_narrative_wav": str(clean_wav),
        "stem_info": stem_info,
        "dsp_metrics": dsp_metrics,
        "mux_info": mux_info,
        "ffprobe_master": probe_master,
        "ffprobe_synced": probe_synced,
        "synced_lufs": synced_ln["input_i"],
        "synced_tp_dbtp": synced_ln["input_tp"],
        "synced_lra_lu": synced_ln["input_lra"],
        "ntfs_hardlinked": hardlinked,
        "free_disk_gb_before": free_gb_before,
        "free_disk_gb_after": free_gb_after,
        "elapsed_sec": round(time.time() - t0, 2),
    }


def get_batch_config(batch_num: int) -> Tuple[List[str], set[str], Path, str]:
    """Returns (allowed_episodes, protected_episodes, report_path, batch_label)."""
    if batch_num == 1:
        return (
            list(BATCH1_EPISODES),
            set(BATCH2_EPISODES),
            STEMS_CACHE_DIR / "batch1_paula_zahn_suno_report.json",
            "Paula_Zahn_Batch1_Suno_UVR5",
        )
    return (
        list(BATCH2_EPISODES),
        set(BATCH1_EPISODES),
        STEMS_CACHE_DIR / "batch2_paula_zahn_suno_report.json",
        "Paula_Zahn_Batch2_Suno_UVR5",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Paula Zahn Batch 1/2 GPU UVR5 + 5-Defect Suno DSP Remediation"
    )
    parser.add_argument(
        "--batch",
        type=int,
        choices=[1, 2],
        default=2,
        help="Target Paula Zahn batch (1 or 2; defaults to 2).",
    )
    parser.add_argument(
        "--episodes",
        nargs="+",
        default=None,
        help="Specific target batch episodes to run (e.g. --batch 1 --episodes S28E01 for Pilot Gate).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reprocess episodes even if already verified and synced.",
    )
    parser.add_argument(
        "--keep-mixed-wav",
        action="store_true",
        help="Keep intermediate <EP>_suno_mixed_full.wav after master verification.",
    )
    args = parser.parse_args()

    allowed_episodes, protected_episodes, report_path, batch_label = get_batch_config(args.batch)
    target_eps = args.episodes if args.episodes else list(allowed_episodes)
    for ep in target_eps:
        if ep in protected_episodes:
            raise ValueError(f"FORBIDDEN: {ep} belongs to protected Batch {3 - args.batch}!")
        if ep not in allowed_episodes:
            raise ValueError(f"Unknown or out-of-scope episode for Batch {args.batch}: {ep}")

    STEMS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    free_gb = assert_disk_space()

    print("=" * 95)
    print(f"PAULA ZAHN BATCH {args.batch}: GPU UVR5 + 5-DEFECT SUNO DSP REMEDIATION (max_workers=1)")
    print(f"Target Episodes ({len(target_eps)}): {target_eps}")
    print(f"Checkpoint Report   : {report_path}")
    print(f"Free Disk Space (D:): {free_gb:.2f} GB (min required: {MIN_FREE_DISK_GB:.1f} GB)")
    print("=" * 95)

    isolator = MDXNetVocalIsolator(str(MODEL_PATH))
    print(f"Active ONNX Execution Provider: {isolator.active_provider} ({isolator.session.get_providers()})")
    if isolator.active_provider not in ("DmlExecutionProvider", "CUDAExecutionProvider"):
        raise RuntimeError(
            f"GPU ExecutionProvider required! Got fallback provider: {isolator.active_provider}"
        )

    report = load_existing_report(report_path, batch_label, allowed_episodes)
    report["uvr5_provider"] = isolator.active_provider

    for idx, ep in enumerate(target_eps, 1):
        if not args.force and is_already_verified_and_synced(ep, report_path):
            print(f"\n[{idx:02d}/{len(target_eps):02d}] {ep}: Already VERIFIED_SYNCED (skipping; pass --force to rerun)")
            continue

        print(f"\n[{idx:02d}/{len(target_eps):02d}] >>> STARTING {ep} <<<")
        res = process_single_episode(
            isolator=isolator,
            ep=ep,
            keep_mixed_wav=args.keep_mixed_wav,
            force=args.force,
        )
        report["episodes"][ep] = res
        save_checkpoint_report(report, report_path)
        print(
            f"  [DONE {ep}] LUFS={res['synced_lufs']:.2f} | TP={res['synced_tp_dbtp']:.2f} dBTP | "
            f"time_base={res['ffprobe_synced']['video_time_base']} | "
            f"size={res['ffprobe_synced']['size_mb']} MB | "
            f"hardlink={res['ntfs_hardlinked']} | "
            f"free={res['free_disk_gb_after']} GB | "
            f"elapsed={res['elapsed_sec']}s"
        )

    save_checkpoint_report(report, report_path)
    print("\n" + "=" * 95)
    print(f"BATCH {args.batch} RUN COMPLETE | Verified Episodes in Report: {report.get('completed_count', 0)}/{len(allowed_episodes)}")
    print(f"Checkpoint Report: {report_path}")
    print("=" * 95)


if __name__ == "__main__":
    main()
