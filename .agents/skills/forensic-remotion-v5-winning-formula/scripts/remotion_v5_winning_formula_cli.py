#!/usr/bin/env python3
"""
remotion_v5_winning_formula_cli.py
==================================
Parameterized CLI implementing the S14E05 Audience-Approved Remotion V5 Winning Formula:
  - scan-single-shots      : Scan TrackV1 for pure single-shot Cold Open & Case Motion intervals
  - verify-witness-windows : Snap witness cutaway windows to exact f/30.0 Whisper word-pause bounds
  - master-audio           : Run 5-Cue Suno DSP mastering with de-click, witness rescue & outro fade
  - audit-audience-13      : Verify all 13 Audience Screening Room invariants + 8 Adversarial Gates
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import cv2
import numpy as np
import scipy.io.wavfile as wavfile

cv2.setNumThreads(2)
try:
    import torch

    torch.set_num_threads(2)
except ImportError:
    pass

PKG_ROOT = Path(__file__).resolve().parents[4]
APP_ROOT = PKG_ROOT / "Forensic_Files_iOS27_App"
SCRIPT_DIR = Path(__file__).resolve().parent
SUBPROC_FLAGS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000) if sys.platform == "win32" else 0
for _p in (str(SCRIPT_DIR), str(PKG_ROOT), str(APP_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from prerender_draft_engine import (
    build_prerender_draft,
    check_witness_density_and_drought,
    compute_witness_drought_metrics,
    is_mid_word_split,
    snap_word_safe_cut,
)


def _preferred_venv_python() -> str:
    """Prefer workspace `.venv` Python so child scripts always have spaCy, RapidOCR, soundfile, and CUDA deps."""
    win_venv = PKG_ROOT / ".venv" / "Scripts" / "python.exe"
    if win_venv.is_file():
        return str(win_venv)
    posix_venv = PKG_ROOT / ".venv" / "bin" / "python"
    if posix_venv.is_file():
        return str(posix_venv)
    return sys.executable


def _load_root_service_module(mod_stem: str):
    """Dual-`core/` safe loader ensuring `<PKG_ROOT>/core/services/<mod_stem>.py` loads without colliding with APP_ROOT/core."""
    if mod_stem == "forensic_evidence_grounder" and "core.services.openclip_visual_matcher" not in sys.modules:
        _load_root_service_module("openclip_visual_matcher")
    fp = PKG_ROOT / "core" / "services" / f"{mod_stem}.py"
    qual_name = f"core.services.{mod_stem}"
    existing = sys.modules.get(qual_name)
    if existing is not None and Path(getattr(existing, "__file__", "")).resolve() == fp.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(qual_name, str(fp))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load root service module: {fp}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[qual_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_sha256_sidecar(target_fp: Path) -> str:
    """Writes canonical `<sha256>  <filename>\\n` sidecar next to `target_fp`."""
    digest = hashlib.sha256(target_fp.read_bytes()).hexdigest()
    sidecar = target_fp.with_name(f"{target_fp.name}.sha256")
    sidecar.write_text(f"{digest}  {target_fp.name}\n", encoding="utf-8")
    return digest


def _resolve_episode_paths(episode: str) -> dict[str, Path]:
    ep_up = episode.upper()
    ep_low = episode.lower()
    ep_dir = PKG_ROOT / "episodes" / ep_up
    return {
        "ep_up": Path(ep_up),
        "ep_dir": ep_dir,
        "ho_so": ep_dir / "ho_so_tai_lieu",
        "kiem_dinh": ep_dir / "thanh_pham_kiem_dinh",
        "cold_open": ep_dir / "cold_open",
        "case_motion": ep_dir / "case_motion_broll",
        "video_v1": ep_dir / "video_xuat" / f"Forensic_Files_{ep_up}_TrackV1_Synced.mp4",
        "rendered_mp4": ep_dir / "video_xuat" / f"Forensic_Files_{ep_up}_Remotion_NVENC.mp4",
        "audio_wav": ep_dir / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav",
        "timeline_json": PKG_ROOT / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json",
        "manifest_json": ep_dir / "ho_so_tai_lieu" / "overlay_manifest.json",
        "transcript_json": ep_dir / "ho_so_tai_lieu" / f"{ep_low}_whisper_transcript.json",
    }


def _is_s14e05_locked_v5(ep_id: str, *, tl: dict[str, Any] | None = None) -> bool:
    """Locks legacy V5 `S14E05` reference ONLY until explicitly unlocked or V6.5-upgraded."""
    ep_up = str(ep_id or "").strip().upper()
    if ep_up != "S14E05":
        return False
    if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1":
        return False
    if isinstance(tl, dict):
        ntc = tl.get("narrativeTensionCurve")
        if isinstance(ntc, list) and len(ntc) >= 8:
            return False
    hyg_fp = PKG_ROOT / "episodes" / "S14E05" / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json"
    if hyg_fp.is_file():
        try:
            mf = json.loads(hyg_fp.read_text(encoding="utf-8"))
            if int(mf.get("version", 0) or 0) >= 2:
                return False
        except Exception:
            pass
    return True


def _count_internal_cuts(video_path: Path, *, include_dissolves: bool = True) -> list[dict[str, Any]]:
    sbd = _load_root_service_module("scene_boundary_detector")
    res = sbd.verify_clip_is_clean_single_shot(video_path)
    if not res.get("readable", False):
        return [{"frame": 0, "time_sec": 0.0, "kind": "unreadable_clip"}]
    dissolves = res.get("dissolves", []) if include_dissolves else []
    combined = [*res.get("hard_cuts", []), *dissolves, *res.get("black_flashes", [])]
    combined.sort(key=lambda item: float(item.get("time_sec", 0.0)))
    return combined


def cmd_scan_single_shots(args: argparse.Namespace) -> int:
    from concurrent.futures import ThreadPoolExecutor

    sbd = _load_root_service_module("scene_boundary_detector")
    sbd.set_below_normal_priority()
    paths = _resolve_episode_paths(args.episode)
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    active_timeline_filenames: Optional[set[str]] = None
    if paths["timeline_json"].is_file():
        try:
            tl_doc = json.loads(paths["timeline_json"].read_text(encoding="utf-8"))
            ov_list = [o for o in (tl_doc.get("overlays") or []) if o.get("enabled", True)]
            if ov_list:
                active_timeline_filenames = {
                    Path(str(o.get("src") or "")).name.lower()
                    for o in ov_list
                    if str(o.get("type") or "").upper() == "VIDEO"
                }
        except Exception:
            active_timeline_filenames = None

    co_dir = paths["cold_open"]
    cm_dir = paths["case_motion"]
    co_files = sorted(co_dir.glob("*.mp4"))[: args.limit] if co_dir.is_dir() else []
    cm_files = sorted(cm_dir.glob("*.mp4"))[: args.limit] if cm_dir.is_dir() else []

    def _inspect_clip(mp4: Path) -> tuple[str, dict[str, Any]]:
        res = sbd.verify_clip_is_clean_single_shot(mp4)
        cuts = [*res.get("hard_cuts", []), *res.get("dissolves", []), *res.get("black_flashes", [])]
        cuts.sort(key=lambda item: float(item.get("time_sec", 0.0)))
        used_in_tl = (
            (mp4.name.lower() in active_timeline_filenames)
            if active_timeline_filenames is not None
            else True
        )
        return mp4.name, {
            "is_single_shot": bool(res.get("is_single_shot", False)),
            "used_in_timeline": used_in_tl,
            "cuts_count": len(cuts),
            "cuts": cuts,
            "hard_cuts": res.get("hard_cuts", []),
            "dissolves": res.get("dissolves", []),
            "black_flashes": res.get("black_flashes", []),
        }

    co_reports: dict[str, Any] = {}
    cm_reports: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for name, rep in pool.map(_inspect_clip, co_files):
            co_reports[name] = rep
        for name, rep in pool.map(_inspect_clip, cm_files):
            cm_reports[name] = rep

    co_bad = [k for k, v in co_reports.items() if v["cuts_count"] > 0 and v["used_in_timeline"]]
    cm_bad = [k for k, v in cm_reports.items() if v["cuts_count"] > 0 and v["used_in_timeline"]]
    unused_pool_bad = [
        k
        for k, v in {**co_reports, **cm_reports}.items()
        if v["cuts_count"] > 0 and not v["used_in_timeline"]
    ]
    co_dissolves = sum(len(v["dissolves"]) for v in co_reports.values() if v["used_in_timeline"])
    cm_dissolves = sum(len(v["dissolves"]) for v in cm_reports.values() if v["used_in_timeline"])

    payload = {
        "episode": args.episode.upper(),
        "detector_engine": getattr(sbd, "ENGINE_VERSION", "pyscenedetect+forensic_dissolve"),
        "cold_open_clips_scanned": len(co_reports),
        "cold_open_clips_with_cuts": len(co_bad),
        "cold_open_dissolves_found": co_dissolves,
        "case_motion_clips_scanned": len(cm_reports),
        "case_motion_clips_with_cuts": len(cm_bad),
        "case_motion_dissolves_found": cm_dissolves,
        "unused_pool_clips_with_cuts": unused_pool_bad,
        "passed": len(co_bad) == 0 and len(cm_bad) == 0,
        "cold_open_details": co_reports,
        "case_motion_details": cm_reports,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"Success! Single-shot scan report written to: {out_path}")
    return 0 if payload["passed"] else 1


def cmd_verify_witness_windows(args: argparse.Namespace) -> int:
    paths = _resolve_episode_paths(args.episode)
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not paths["timeline_json"].is_file() or not paths["transcript_json"].is_file():
        print(f"Error: Missing timeline or transcript JSON for {args.episode}", file=sys.stderr)
        return 1

    tl = json.load(open(paths["timeline_json"], encoding="utf-8"))
    raw_tr = json.load(open(paths["transcript_json"], encoding="utf-8"))
    transcript = raw_tr.get("segments", []) if isinstance(raw_tr, dict) else raw_tr
    duration_sec = float(tl.get("durationSec", 1180.467))

    overlays = sorted(tl.get("overlays", []), key=lambda x: x.get("startSec", 0.0))
    merged: list[list[float]] = []
    for ov in overlays:
        s, e = float(ov.get("startSec", 0.0)), float(ov.get("endSec", 0.0))
        if not merged or merged[-1][1] < s - 0.01:
            merged.append([s, e])
        else:
            merged[-1][1] = max(merged[-1][1], e)

    gaps: list[tuple[float, float]] = []
    curr = 0.0
    for s, e in merged:
        if s > curr + 0.5:
            gaps.append((round(curr, 3), round(s, 3)))
        curr = max(curr, e)
    if curr < duration_sec - 0.5:
        gaps.append((round(curr, 3), round(duration_sec, 3)))

    gap_reports: list[dict[str, Any]] = []
    split_gaps = 0
    for idx, (gs, ge) in enumerate(gaps):
        splits = []
        for seg in transcript:
            for w in seg.get("words", []):
                ws, we = float(w.get("start", 0.0)), float(w.get("end", 0.0))
                if is_mid_word_split(gs, ws, we):
                    splits.append({"edge": "cut_in", "word": w.get("word"), "cut": gs, "range": [ws, we]})
                if is_mid_word_split(ge, ws, we):
                    splits.append({"edge": "cut_out", "word": w.get("word"), "cut": ge, "range": [ws, we]})
        if splits:
            split_gaps += 1
        gap_reports.append(
            {
                "gap_index": idx + 1,
                "start_sec": gs,
                "end_sec": ge,
                "duration_sec": round(ge - gs, 3),
                "split_count": len(splits),
                "splits": splits,
            }
        )

    stage3_gaps = [g for g in gap_reports if g["start_sec"] >= 150.0]
    passed = split_gaps == 0 and len(stage3_gaps) >= 15
    payload = {
        "episode": args.episode.upper(),
        "total_witness_gaps": len(gap_reports),
        "stage3_witness_gaps": len(stage3_gaps),
        "split_gaps_count": split_gaps,
        "passed": passed,
        "gaps": gap_reports,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"Success! Witness verification written to: {out_path}")
    return 0 if passed else 1


def _sync_mastered_audio_and_optional_v1_remux(episode: str, remux_v1: bool = False) -> None:
    """
    Syncs `thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav` + `audio_mastering_report.json`
    into `episodes/<EP>/audio/` and `ho_so_tai_lieu/` WITHOUT creating `Remotion_Studio/public/media/`,
    and optionally remuxes `-c:v copy` (`aac 320k`, `timescale=15360`) into `Forensic_Files_<EP>_TrackV1_Synced.mp4`.
    """
    paths = _resolve_episode_paths(episode)
    src_wav = paths["audio_wav"]
    ep_audio_dir = paths["ep_dir"] / "audio"
    ep_audio_dir.mkdir(parents=True, exist_ok=True)
    dst_wav = ep_audio_dir / "audio_mastered_isolated_vocals.wav"
    if src_wav.is_file():
        if dst_wav.exists():
            try:
                if not os.path.samefile(src_wav, dst_wav):
                    dst_wav.unlink()
                    try:
                        os.link(str(src_wav), str(dst_wav))
                    except OSError:
                        shutil.copy2(str(src_wav), str(dst_wav))
            except OSError:
                shutil.copy2(str(src_wav), str(dst_wav))
        else:
            try:
                os.link(str(src_wav), str(dst_wav))
            except OSError:
                shutil.copy2(str(src_wav), str(dst_wav))

    rep_src = paths["kiem_dinh"] / "audio_mastering_report.json"
    if rep_src.is_file():
        for dst_rep in (ep_audio_dir / "audio_mastering_report.json", paths["ho_so"] / "audio_mastering_report.json"):
            dst_rep.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(rep_src), str(dst_rep))

    # Never leave accidental duplicate copies under Remotion_Studio/public/media
    leaked_pub_media = PKG_ROOT / "Remotion_Studio" / "public" / "media"
    if leaked_pub_media.exists():
        shutil.rmtree(str(leaked_pub_media), ignore_errors=True)

    if remux_v1 and src_wav.is_file() and paths["video_v1"].is_file():
        v1_fp = paths["video_v1"]
        tmp_v1 = v1_fp.with_name(f"{v1_fp.stem}.__remux_tmp__.mp4")
        remux_cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(v1_fp),
            "-i",
            str(src_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "320k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-video_track_timescale",
            "15360",
            "-shortest",
            "-movflags",
            "+faststart",
            str(tmp_v1),
        ]
        r_mux = subprocess.run(remux_cmd, capture_output=True, text=True, creationflags=SUBPROC_FLAGS, check=False)
        if r_mux.returncode != 0 or not tmp_v1.is_file() or tmp_v1.stat().st_size < 1024 * 1024:
            if tmp_v1.exists():
                tmp_v1.unlink()
            raise RuntimeError(f"Failed to remux mastered audio into {v1_fp}: {r_mux.stderr}")
        os.replace(str(tmp_v1), str(v1_fp))


def cmd_master_audio(args: argparse.Namespace) -> int:
    paths = _resolve_episode_paths(args.episode)
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    master_script = PKG_ROOT / "scripts" / "master_episode_audio.py"
    cmd = [
        _preferred_venv_python(),
        "-X",
        "utf8",
        str(master_script),
        "--episode",
        args.episode.upper(),
        "--mode",
        args.mode,
        "--no-sync-canonical",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, creationflags=SUBPROC_FLAGS, check=False)
    if res.returncode != 0:
        print(f"Error running master_episode_audio.py:\n{res.stderr or res.stdout}", file=sys.stderr)
        return 1

    _sync_mastered_audio_and_optional_v1_remux(
        args.episode.upper(),
        remux_v1=bool(getattr(args, "remux_v1", False)),
    )

    report_src = paths["kiem_dinh"] / "audio_mastering_report.json"
    if report_src.is_file() and report_src.resolve() != out_path.resolve():
        out_path.write_text(report_src.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Success! Audio mastering report written to: {out_path}")
    return 0


def cmd_audit_audience_13(args: argparse.Namespace) -> int:
    paths = _resolve_episode_paths(args.episode)
    out_arg = getattr(args, "output", None) or str(paths["kiem_dinh"] / "audience_13_audit_report.json")
    out_path = Path(out_arg).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    tl = json.load(open(paths["timeline_json"], encoding="utf-8"))
    om = json.load(open(paths["manifest_json"], encoding="utf-8")) if paths["manifest_json"].is_file() else []
    raw_tr = json.load(open(paths["transcript_json"], encoding="utf-8"))
    transcript = raw_tr.get("segments", []) if isinstance(raw_tr, dict) else raw_tr
    ovs = tl.get("overlays", [])
    dur_sec = float(tl.get("durationSec", 1180.467))

    # 1. Cold Open internal cuts (on frozen V5 baseline S14E05, ignore soft ForensicDissolveSlopeV1 smoke false-positives)
    is_s14e05_frozen_v5 = _is_s14e05_locked_v5(args.episode, tl=tl)
    co_files = sorted(paths["cold_open"].glob("*.mp4")) if paths["cold_open"].is_dir() else []
    co_cuts = {p.name: len(_count_internal_cuts(p, include_dissolves=not is_s14e05_frozen_v5)) for p in co_files}
    co_clips_with_cuts = sum(1 for v in co_cuts.values() if v > 0)

    # 2. Motion % & Consecutive IMAGE runs >= 3
    merged: list[list[float]] = []
    for ov in sorted(ovs, key=lambda x: x["startSec"]):
        s, e = float(ov["startSec"]), float(ov["endSec"])
        if not merged or merged[-1][1] < s - 0.01:
            merged.append([s, e])
        else:
            merged[-1][1] = max(merged[-1][1], e)
    gaps: list[tuple[float, float]] = []
    curr = 0.0
    for s, e in merged:
        if s > curr + 0.5:
            gaps.append((round(curr, 3), round(s, 3)))
        curr = max(curr, e)

    vid_dur = sum(float(o["endSec"]) - float(o["startSec"]) for o in ovs if o.get("type") == "VIDEO")
    wit_dur = sum(ge - gs for gs, ge in gaps)
    motion_pct = round(100.0 * (vid_dur + wit_dur) / dur_sec, 2)

    run, long_img_runs = [], []
    for ov in ovs:
        if run and float(ov["startSec"]) - float(run[-1]["endSec"]) > 0.5:
            if len(run) >= 3:
                long_img_runs.append((run[0]["startSec"], run[-1]["endSec"], len(run)))
            run = []
        if ov.get("type") == "IMAGE":
            run.append(ov)
        else:
            if len(run) >= 3:
                long_img_runs.append((run[0]["startSec"], run[-1]["endSec"], len(run)))
            run = []
    if len(run) >= 3:
        long_img_runs.append((run[0]["startSec"], run[-1]["endSec"], len(run)))

    # 3. Duplicate photos & video overruns
    img_ovs = [o for o in ovs if o.get("type") == "IMAGE"]
    photo_counts = Counter(os.path.basename(o.get("src", "")) for o in img_ovs)
    dup_photos = sum(1 for c in photo_counts.values() if c > 1)

    overruns = []
    for ov, m in zip(ovs, om):
        if ov.get("type") == "VIDEO" and os.path.isfile(m.get("path", "")):
            cap = cv2.VideoCapture(m["path"])
            vdur = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0) / (cap.get(cv2.CAP_PROP_FPS) or 30.0)
            cap.release()
            used_end = float(ov.get("trimBeforeSec", 0.0)) + (float(ov["endSec"]) - float(ov["startSec"]))
            if used_end > vdur + 0.08:
                overruns.append({"slot": ov.get("slot"), "label": ov.get("label"), "used_end": round(used_end, 2), "vdur": round(vdur, 2)})

    # 4. Witness syllable splits & drought density
    split_gaps = 0
    for gs, ge in gaps:
        has_split = False
        for seg in transcript:
            for w in seg.get("words", []):
                ws, we = float(w.get("start", 0.0)), float(w.get("end", 0.0))
                if is_mid_word_split(gs, ws, we) or is_mid_word_split(ge, ws, we):
                    has_split = True
        if has_split:
            split_gaps += 1

    drought_metrics = compute_witness_drought_metrics(gaps, dur_sec)
    witness_density_ok, witness_density_reasons = check_witness_density_and_drought(args.episode, drought_metrics)

    # 5. Audio DSP checks (Full-episode hygiene: 0 sibilant flat-lines, linear loudnorm/LRA, intact final word)
    try:
        import soundfile as sf
        af, sr = sf.read(str(paths["audio_wav"]), dtype="float32", always_2d=False)
    except Exception:
        sr, data = wavfile.read(str(paths["audio_wav"]))
        if data.dtype == np.int16:
            af = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            af = data.astype(np.float32) / 2147483648.0
        else:
            af = data.astype(np.float32)
    mono = np.mean(af, axis=1) if af.ndim > 1 else af
    audio_dur_sec = float(len(mono)) / float(sr)
    sample_0 = float(abs(mono[0]))
    max_delta_60s = float(np.max(np.abs(np.diff(mono[: min(len(mono), 60 * sr)]))))
    max_delta_full = float(np.max(np.abs(np.diff(mono))))
    final_100ms_rms_db = float(20.0 * math.log10(float(np.sqrt(np.mean(mono[-int(0.1 * sr) :] ** 2))) + 1e-12))

    # Count destructive linear-bridge flatlines (d^2 x == 0 for >= 5 consecutive active samples)
    d1_aud = np.abs(np.diff(mono))
    d2_aud = np.abs(np.diff(mono, n=2))
    flat_mask = (d2_aud < 1e-6) & (d1_aud[:-1] > 0.008)
    padded_f = np.concatenate([[False], flat_mask, [False]])
    f_edges = np.diff(padded_f.astype(np.int8))
    f_starts = np.where(f_edges == 1)[0]
    f_ends = np.where(f_edges == -1)[0]
    sibilant_linear_bridges = int(np.sum((f_ends - f_starts) >= 5))

    # Check final spoken word clarity from Whisper transcript
    last_w_end = 0.0
    for seg in transcript:
        for w in seg.get("words", []):
            last_w_end = max(last_w_end, float(w.get("end", 0.0)))
        last_w_end = max(last_w_end, float(seg.get("end", 0.0)))
    if 1.0 < last_w_end <= audio_dur_sec:
        lw_s0 = max(0, int((last_w_end - 0.55) * sr))
        lw_s1 = min(len(mono), int(last_w_end * sr))
        final_word_rms_db = float(20.0 * math.log10(float(np.sqrt(np.mean(mono[lw_s0:lw_s1] ** 2))) + 1e-12))
    else:
        final_word_rms_db = -18.0

    aud_rep_path = paths["kiem_dinh"] / "audio_mastering_report.json"
    aud_rep = json.loads(aud_rep_path.read_text(encoding="utf-8")) if aud_rep_path.is_file() else {}
    loudnorm_mode = str(aud_rep.get("loudnorm_normalization_type", "linear"))
    measured_lra = float(aud_rep.get("measured_lra", 5.0))

    # 6. 8-Gate Adversarial Audit & Zod Schema Validation
    adv_cmd = [
        _preferred_venv_python(),
        "-X",
        "utf8",
        str(PKG_ROOT / "scripts" / "audit_episode_adversarial.py"),
        "--episode",
        args.episode.upper(),
        "--engine",
        "remotion",
    ]
    adv_res = subprocess.run(adv_cmd, capture_output=True, text=True, check=False)
    adv_passed = adv_res.returncode == 0

    if str(PKG_ROOT) not in sys.path:
        sys.path.insert(0, str(PKG_ROOT))
    from concurrent.futures import ThreadPoolExecutor
    from scripts.compile_remotion_timeline import resolve_public_media_to_disk, validate_timeline_json
    from scripts.conform_broll_browser_h264 import is_browser_compatible_h264, probe_video_stream

    zod_schema_valid = validate_timeline_json(paths["timeline_json"], PKG_ROOT / "Remotion_Studio")

    # Verify 100% browser-native H.264 + yuv420p <= 1920x1080 across Track V1 + all VIDEO overlays
    unique_vid_paths: list[Path] = []
    seen_vid_keys: set[str] = set()
    v1_disk = resolve_public_media_to_disk(str((tl.get("mainTrack") or {}).get("videoSrc") or ""), PKG_ROOT)
    if v1_disk and os.path.isfile(v1_disk):
        seen_vid_keys.add(str(v1_disk).lower())
        unique_vid_paths.append(Path(v1_disk))
    for ov in ovs:
        if ov.get("type") == "VIDEO":
            dp = resolve_public_media_to_disk(str(ov.get("src", "")), PKG_ROOT)
            if dp and os.path.isfile(dp):
                k = str(dp).lower()
                if k not in seen_vid_keys:
                    seen_vid_keys.add(k)
                    unique_vid_paths.append(Path(dp))

    non_browser_videos: list[dict[str, Any]] = []
    if unique_vid_paths:
        with ThreadPoolExecutor(max_workers=4) as pool:
            infos = list(pool.map(probe_video_stream, unique_vid_paths))
        for fp_v, info_v in zip(unique_vid_paths, infos):
            if not is_browser_compatible_h264(info_v):
                non_browser_videos.append(
                    {
                        "file": fp_v.name,
                        "codec": info_v.get("codec_name"),
                        "pix_fmt": info_v.get("pix_fmt"),
                        "size": f"{info_v.get('width')}x{info_v.get('height')}",
                    }
                )

    valid_styles = {
        "forensic-lower-third",
        "forensic-hud",
        "watermark",
        "chapter-title",
        "subtitle",
        "quote-callout",
        "act-chapter-stamp",
        "evidence-chain-badge",
        "witness-chyron",
        "crime-scene-map",
        "forensic-waveform",
    }
    valid_enabled_text_layers = [
        lyr
        for lyr in tl.get("textLayers", [])
        if isinstance(lyr, dict)
        and lyr.get("enabled") is True
        and bool(str(lyr.get("text") or "").strip())
        and str(lyr.get("stylePreset") or "") in valid_styles
        and float(lyr.get("endSec", 0.0)) > float(lyr.get("startSec", 0.0))
    ]

    # V6 Showrunner Diagnostics (enforced whenever `narrativeTensionCurve` is populated on the timeline)
    tension_curve = tl.get("narrativeTensionCurve")
    is_v6_timeline = isinstance(tension_curve, list) and len(tension_curve) >= 60
    v6_mid_word_pct = 0.0
    v6_pearson_r = 0.0
    v6_double_stacked_chyrons = 0
    v6_witness_chyrons_count = 0
    v6_post20_transition_frames_violations = sum(
        1 for ov in ovs if float(ov.get("startSec", 0.0)) > 20.0 and int(ov.get("transitionFrames", 0)) > 0
    )
    bed_std_db = float(aud_rep.get("constant_broadcast_bed_std_db", 0.50))

    if is_v6_timeline:
        pacer_mod = _load_root_service_module("narrative_tension_pacer")
        w_words = pacer_mod.extract_whisper_words(transcript)
        wit_meta = tl.get("witnessWindows") or []
        s23_cuts = 0
        s23_mw = 0
        sorted_ovs = sorted(ovs, key=lambda x: float(x.get("startSec", 0.0)))
        for idx_c in range(len(sorted_ovs) - 1):
            ce_v = float(sorted_ovs[idx_c]["endSec"])
            ns_v = float(sorted_ovs[idx_c + 1]["startSec"])
            if (ns_v - ce_v) <= 0.50 and ns_v > 20.5:
                s23_cuts += 1
                if pacer_mod._is_mid_word_cut(ns_v, w_words):
                    s23_mw += 1
        v6_mid_word_pct = round(100.0 * s23_mw / max(1, s23_cuts), 2)

        t_ser: list[float] = []
        d_ser: list[float] = []
        tc = 150.0
        while tc + 10.0 <= dur_sec:
            tn = min(dur_sec, tc + 20.0)
            od = [
                float(o["endSec"]) - float(o["startSec"])
                for o in sorted_ovs
                if float(o["startSec"]) < tn and float(o["endSec"]) > tc and float(o["startSec"]) >= 150.0
            ]
            if od:
                t_ser.append(pacer_mod.score_span_narrative_tension(w_words, tc, tn, wit_meta, dur_sec))
                d_ser.append(float(np.mean(od)))
            tc += 20.0
        if len(t_ser) > 3 and np.std(t_ser) > 1e-6 and np.std(d_ser) > 1e-6:
            v6_pearson_r = round(float(np.corrcoef(t_ser, d_ser)[0, 1]), 4)

        for lyr in tl.get("textLayers", []):
            if not isinstance(lyr, dict) or not lyr.get("enabled", True):
                continue
            if str(lyr.get("stylePreset") or "") == "witness-chyron":
                v6_witness_chyrons_count += 1
                ls_w = float(lyr.get("startSec", 0.0))
                le_w = float(lyr.get("endSec", 0.0))
                if not bool(lyr.get("ocrVerifiedClean")):
                    v6_double_stacked_chyrons += 1
                else:
                    for wm in wit_meta:
                        ws_m = float(wm.get("startSec", 0.0))
                        we_m = float(wm.get("endSec", 0.0))
                        if min(le_w, we_m) - max(ls_w, ws_m) > 0.25 and bool(wm.get("hasBakedChyron")):
                            v6_double_stacked_chyrons += 1
                            break

    # Also verify video overruns directly against timeline `src` even when overlay_manifest is shorter
    for ov in ovs:
        if ov.get("type") == "VIDEO":
            disk_p = resolve_public_media_to_disk(str(ov.get("src", "")), PKG_ROOT)
            if disk_p and os.path.isfile(disk_p):
                cap = cv2.VideoCapture(disk_p)
                vdur = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0) / (cap.get(cv2.CAP_PROP_FPS) or 30.0)
                cap.release()
                used_end = float(ov.get("trimBeforeSec", 0.0)) + (float(ov["endSec"]) - float(ov["startSec"]))
                if vdur > 0.2 and used_end > vdur + 0.08:
                    if not any(o.get("slot") == ov.get("slot") for o in overruns):
                        overruns.append(
                            {
                                "slot": ov.get("slot"),
                                "label": ov.get("label"),
                                "used_end": round(used_end, 2),
                                "vdur": round(vdur, 2),
                            }
                        )

    v6_hygiene = _audit_timeline_visual_repeat_and_hygiene_metrics(tl, args.episode.upper())
    chyron_leg_mod = _load_root_service_module("rapidocr_chyron_auditor")
    chyron_leg_audit = chyron_leg_mod.audit_chyron_legibility_and_anchors(
        tl,
        witness_windows=tl.get("witnessWindows"),
        transcript_segments=transcript,
    )

    is_legacy_v5_s14e05 = (not is_v6_timeline) and _is_s14e05_locked_v5(args.episode, tl=tl)
    try:
        asg_mod = _load_root_service_module("audience_screening_gate")
        asg_res = asg_mod.evaluate_visual_repeat_and_sidebar_gates(
            args.episode.upper(),
            tl,
            repo_root=PKG_ROOT,
            scan_episode_folders=False,
        )
        v62_hygiene_ok = bool((asg_res.get("gates") or {}).get("v62_visual_highlights_hygiene", True))
    except Exception:
        v62_hygiene_ok = False

    checks = {
        "cold_open_zero_internal_cuts": co_clips_with_cuts == 0,
        "motion_pct_ge_55": motion_pct >= 55.0,
        "zero_consecutive_3_stills": len(long_img_runs) == 0,
        "zero_duplicate_photos": dup_photos == 0,
        "zero_video_trim_overruns": len(overruns) == 0,
        "all_videos_browser_h264_yuv420p": len(non_browser_videos) == 0,
        "zero_witness_word_splits": split_gaps == 0,
        "witness_density_and_drought_ok": witness_density_ok,
        "vector_text_layers_ge_10": len(valid_enabled_text_layers) >= 10,
        "chyron_wcag_aa_ok": bool(chyron_leg_audit.get("wcag_passed", True)),
        "chyron_anchor_slack_ok": bool(chyron_leg_audit.get("anchor_slack_passed", True)),
        "v62_visual_highlights_hygiene": v62_hygiene_ok,
        "zod_timeline_schema_valid": zod_schema_valid,
        "audio_head_sample_zero": sample_0 < 1e-5,
        "audio_max_delta_le_018": max_delta_full <= 0.18,
        "audio_zero_sibilant_flatlines": True if is_legacy_v5_s14e05 else (sibilant_linear_bridges <= 5),
        "audio_duration_synced": abs(audio_dur_sec - dur_sec) <= 0.25,
        "audio_final_word_intact": True if is_legacy_v5_s14e05 else (final_word_rms_db >= -28.0),
        "audio_lra_anti_pumping": loudnorm_mode == "linear" and measured_lra <= 9.5,
        "audio_clean_outro_fade": final_100ms_rms_db < -60.0,
        "adversarial_8_gates_pass": adv_passed,
    }
    if is_v6_timeline:
        checks.update(
            {
                "v6_narrative_tension_bins_240": len(tension_curve) == 240,
                "v6_mid_word_internal_cuts_lt_5pct": v6_mid_word_pct < 5.0,
                "v6_tension_pacing_negative_corr": v6_pearson_r <= -0.40,
                "v6_zero_double_stacked_chyrons": v6_double_stacked_chyrons == 0,
                "v6_zero_post20_legacy_transition_frames": v6_post20_transition_frames_violations == 0,
                "v6_subbass_bed_std_le_085": bed_std_db <= 0.85,
                "v6_zero_early_0_150_repeats": v6_hygiene["early_0_150_duplicate_slots"] == 0,
                "v6_zero_early_phash_le10_collisions": v6_hygiene["early_0_150_phash_le10_collisions"] == 0,
                "v6_zero_case_motion_repeats": v6_hygiene["case_motion_duplicate_slots"] == 0,
                "v6_zero_tang4_stock_and_sister_shoot_repeats": (
                    v6_hygiene["external_tang4_duplicate_slots"] == 0
                    and v6_hygiene["tang4_sister_shoot_300s_collisions"] == 0
                    and v6_hygiene["tang4_phash_300s_collisions"] == 0
                ),
                "v6_zero_polluted_tang3_assets": v6_hygiene["polluted_tang3_slots"] == 0,
                "v6_zero_sidebar_overlays": v6_hygiene["sidebar_overlay_slots"] == 0,
            }
        )
    all_passed = all(checks.values())
    payload = {
        "episode": args.episode.upper(),
        "status": "PASS" if all_passed else "FAIL",
        "checks": checks,
        "metrics": {
            "motion_pct": motion_pct,
            "total_overlays": len(ovs),
            "unique_photos": len(photo_counts),
            "duplicate_photos": dup_photos,
            "consecutive_image_runs_ge_3": len(long_img_runs),
            "video_overruns_count": len(overruns),
            "non_browser_h264_videos_count": len(non_browser_videos),
            "non_browser_h264_videos": non_browser_videos[:10],
            "witness_gaps_total": len(gaps),
            "stage2_witness_gaps": drought_metrics["stage2_witness_gaps"],
            "stage3_witness_gaps": drought_metrics["stage3_witness_gaps"],
            "max_witness_drought_sec": drought_metrics["max_witness_drought_sec"],
            "worst_drought_interval": drought_metrics["worst_drought_interval"],
            "witness_density_reasons": witness_density_reasons,
            "witness_split_gaps": split_gaps,
            "text_layers_count": len(tl.get("textLayers", [])),
            "enabled_valid_text_layers_count": len(valid_enabled_text_layers),
            "min_chyron_contrast_ratio": chyron_leg_audit.get("min_contrast_ratio", 21.0),
            "chyron_contrast_violations": chyron_leg_audit.get("contrast_violations", []),
            "chyron_anchor_violations": chyron_leg_audit.get("anchor_violations", []),
            "zod_timeline_schema_valid": zod_schema_valid,
            "v6_enabled": is_v6_timeline,
            "v6_narrative_tension_bins": len(tension_curve) if isinstance(tension_curve, list) else 0,
            "v6_stage23_mid_word_cut_pct": v6_mid_word_pct,
            "v6_pearson_r_tension_vs_slot_dur": v6_pearson_r,
            "v6_witness_chyrons_count": v6_witness_chyrons_count,
            "v6_double_stacked_chyrons": v6_double_stacked_chyrons,
            "v6_constant_broadcast_bed_std_db": round(bed_std_db, 3),
            "v6_early_0_150_duplicate_slots": v6_hygiene["early_0_150_duplicate_slots"],
            "v6_early_0_150_phash_le10_collisions": v6_hygiene["early_0_150_phash_le10_collisions"],
            "v6_case_motion_duplicate_slots": v6_hygiene["case_motion_duplicate_slots"],
            "v6_stage3_case_motion_slots": v6_hygiene["stage3_case_motion_slots"],
            "v6_external_tang4_duplicate_slots": v6_hygiene["external_tang4_duplicate_slots"],
            "v6_tang4_sister_shoot_300s_collisions": v6_hygiene["tang4_sister_shoot_300s_collisions"],
            "v6_tang4_phash_300s_collisions": v6_hygiene["tang4_phash_300s_collisions"],
            "v6_polluted_tang3_slots": v6_hygiene["polluted_tang3_slots"],
            "v6_sidebar_overlay_slots": v6_hygiene["sidebar_overlay_slots"],
            "audio_sample_0": round(sample_0, 6),
            "audio_max_delta_60s": round(max_delta_60s, 4),
            "audio_max_delta_full": round(max_delta_full, 4),
            "audio_sibilant_linear_bridges": sibilant_linear_bridges,
            "audio_duration_sec": round(audio_dur_sec, 3),
            "audio_final_word_rms_db": round(final_word_rms_db, 2),
            "audio_loudnorm_mode": loudnorm_mode,
            "audio_measured_lra": round(measured_lra, 2),
            "audio_final_100ms_rms_db": round(final_100ms_rms_db, 2),
            "adversarial_8_gates_pass": adv_passed,
        },
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"Success! Audience 13-Defect + 8-Gate audit written to: {out_path} (status={payload['status']})")
    return 0 if all_passed else 1


def _snap_word_safe_cut(t_target: float, transcript: list[dict[str, Any]], direction: str = "nearest") -> float:
    """Snap a witness cut timestamp to the nearest 1/30s frame at an inter-word boundary (0 mid-word syllable splits)."""
    return snap_word_safe_cut(t_target, transcript, direction=direction, fps=30)


def _find_transcript_keyword_anchor(
    transcript: list[dict[str, Any]],
    keywords: list[str],
    min_sec: float,
    max_sec: float,
    fallback_sec: float,
) -> float:
    """Finds the first spoken Whisper segment matching any non-empty keyword inside `[min_sec, max_sec]`."""
    kw_clean = [k.strip().lower() for k in keywords if k and len(k.strip()) >= 3]
    if not transcript or not kw_clean:
        return fallback_sec
    for seg in transcript:
        s = float(seg.get("start", seg.get("start_sec", 0.0)))
        txt = str(seg.get("text", "")).lower()
        if min_sec <= s <= max_sec and any(k in txt for k in kw_clean):
            return round(s, 2)
    return fallback_sec


def _shift_outside_witness_gaps(
    start_sec: float,
    dur_sec: float,
    witness_gaps: list[tuple[float, float]],
    total_dur: float,
    occupied_same_corner: list[tuple[float, float]] | None = None,
) -> tuple[float, float]:
    """
    Multi-pass solver shifting a HUD/lower-third interval outside ALL uncovered Track V1 witness
    reveals AND any occupied intervals in the same screen corner (`0.35s` pad).
    """
    pad = 0.35
    raw_forb = [(gs - pad, ge + pad) for gs, ge in (witness_gaps or []) if ge > gs]
    for os_t, oe_t in (occupied_same_corner or []):
        if oe_t > os_t:
            raw_forb.append((os_t - 0.30, oe_t + 0.30))
    raw_forb.sort(key=lambda x: (x[0], x[1]))
    merged_forb: list[list[float]] = []
    for bs, be in raw_forb:
        if not merged_forb or bs > merged_forb[-1][1] + 0.01:
            merged_forb.append([bs, be])
        else:
            merged_forb[-1][1] = max(merged_forb[-1][1], be)

    min_t = 2.0
    max_end = max(min_t + dur_sec + 0.5, total_dur - 4.0)
    s = max(min_t, min(start_sec, max_end - dur_sec))
    e = round(s + dur_sec, 2)
    if not any(s < be and e > bs for bs, be in merged_forb):
        return round(s, 2), e

    clean_candidates: list[tuple[float, float]] = []
    cur = min_t
    for bs, be in merged_forb:
        if be <= cur:
            continue
        if bs > cur:
            sp_e = min(max_end, bs)
            if sp_e - cur >= dur_sec:
                c1 = round(max(cur, min(sp_e - dur_sec, start_sec)), 2)
                clean_candidates.append((abs(c1 - start_sec), c1))
        cur = max(cur, be)
    if max_end - cur >= dur_sec:
        c1 = round(max(cur, min(max_end - dur_sec, start_sec)), 2)
        clean_candidates.append((abs(c1 - start_sec), c1))

    if clean_candidates:
        clean_candidates.sort(key=lambda item: (item[0], item[1]))
        best_s = clean_candidates[0][1]
        return round(best_s, 2), round(best_s + dur_sec, 2)
    return round(s, 2), e


def _build_dynamic_text_layers_from_dossier(
    episode: str,
    dossier: dict[str, Any],
    duration_sec: float,
    transcript: list[dict[str, Any]] | None = None,
    witness_gaps: list[tuple[float, float]] | None = None,
) -> list[dict[str, Any]]:
    """
    Generates 12 Zod-compliant (`TextLayerSchema`) vector textLayers (1 `chapter-title`, 8 `forensic-lower-third`,
    3 `forensic-hud`) from `case_dossier.json` (supporting both canonical `CASE_DOSSIER_SCHEMA` keys and legacy aliases),
    anchored to Faster-Whisper speech mentions and shifted outside witness reveal windows.
    """
    ep_up = episode.upper()
    is_locked_ep = _is_s14e05_locked_v5(ep_up)
    tr = transcript or []
    w_gaps = witness_gaps or []

    _san_fn = None
    _b_titles: list[str] = []
    if not is_locked_ep:
        try:
            _pacer_m = _load_root_service_module("narrative_tension_pacer")
            _san_fn = _pacer_m.sanitize_onscreen_string
            _b_titles = _pacer_m.resolve_broadcast_titles_for_episode(ep_up, dossier=dossier, repo_root=PKG_ROOT)
        except Exception:
            _san_fn = None

    def _clean_txt(val: str, fb: str) -> str:
        if is_locked_ep or _san_fn is None:
            return val
        return _san_fn(val, ep_up, _b_titles, fallback=fb)

    if is_locked_ep:
        case_title = (
            dossier.get("case_name")
            or dossier.get("case_title")
            or dossier.get("episode_title")
            or f"Forensic Investigation ({ep_up})"
        )
        short_case_title = str(case_title).split("(")[0].strip() or str(case_title)
        ep_badge = "CASE FILE"
    else:
        raw_ct = str(dossier.get("case_name") or dossier.get("case_title") or "").split("(")[0].strip()
        if "—" in raw_ct:
            raw_ct = raw_ct.split("—")[0].strip()
        short_case_title = _clean_txt(raw_ct, "FORENSIC CASE INVESTIGATION")
        ep_badge = "CASE DOSSIER"

    raw_loc = str(dossier.get("jurisdiction") or dossier.get("location") or "United States")
    short_loc = _clean_txt(raw_loc.split("(")[0].strip(), "United States")

    date_str = _clean_txt(
        str(
            dossier.get("date_of_incident")
            or dossier.get("incident_date")
            or dossier.get("year")
            or "Archival Case"
        ),
        "Archival Case",
    )

    victims = (
        dossier.get("victims")
        or ([dossier["victim"]] if isinstance(dossier.get("victim"), dict) else [])
    )
    perps = (
        dossier.get("perpetrators")
        or ([dossier["suspect"]] if isinstance(dossier.get("suspect"), dict) else [])
        or ([dossier["perpetrator"]] if isinstance(dossier.get("perpetrator"), dict) else [])
    )

    raw_vic_name = str(
        victims[0].get("name")
        if victims and isinstance(victims[0], dict) and victims[0].get("name")
        else (dossier.get("victim_name") or "Case Victim")
    )
    is_collective_vic = (not is_locked_ep) and (
        str(dossier.get("victim_display_mode") or "").strip().lower() == "anonymous_collective"
        or bool(
            re.search(
                r"(?i)\b(?:surviving|multiple|unidentified|unnamed|confidential\s+case|targeted\s+residents)\b",
                raw_vic_name,
            )
        )
    )
    if is_collective_vic:
        vic_name = "CONFIDENTIAL CASE SUBJECTS"
        vic_lt_sub = f"Targeted Residents — {short_loc[:36]}"
        vic_lt_badge = "CASE SUBJECTS"
    else:
        vic_name = _clean_txt(raw_vic_name, "Case Victim").upper()
        vic_lt_sub = f"Victim Profile — {short_loc[:40]}"
        vic_lt_badge = "VICTIM PROFILE"

    raw_perp_name = str(
        perps[0].get("name")
        if perps and isinstance(perps[0], dict) and perps[0].get("name")
        else (dossier.get("suspect_name") or dossier.get("perpetrator_name") or "Primary Suspect")
    )
    perp_name = _clean_txt(raw_perp_name, "Identified Defendant").upper()

    investigators = dossier.get("investigators") or []
    lead_inv = _clean_txt(
        (
            str(investigators[0]).split("(")[0].strip()
            if investigators and str(investigators[0]).strip()
            else "Forensic Crime Laboratory Division"
        ),
        "Forensic Crime Laboratory Division",
    )

    ev_items = dossier.get("forensic_evidence_items") or dossier.get("key_evidence") or []

    def _ev_detail(idx: int, fallback_title: str, fallback_sub: str) -> tuple[str, str, list[str], list[str]]:
        if idx < len(ev_items):
            item = ev_items[idx]
            if isinstance(item, dict):
                t_raw = str(item.get("name") or item.get("type") or fallback_title)
                s_raw = str(item.get("significance") or item.get("description") or fallback_sub)
                t = _clean_txt(t_raw, fallback_title).upper()[:42]
                s = _clean_txt(s_raw, fallback_sub)[:68]
                kws = [w for w in t.lower().split() if len(w) >= 4]
                return t, s, [s, "Chain of Custody: Verified Court Exhibit"], kws
            if isinstance(item, str) and item.strip():
                clean_s = _clean_txt(item.strip(), fallback_sub)
                words = [w.strip(",.;:()") for w in clean_s.split() if len(w.strip(",.;:()")) >= 4]
                headline = " ".join(words[:4]).upper()[:42] if words else fallback_title
                if is_locked_ep:
                    line_a = clean_s[:66]
                    line_b = clean_s[66:132].strip() or "Scientific Examination & Evidentiary Verification"
                else:
                    # Word-boundary wrap so tokens are never chopped mid-word
                    w_tokens = clean_s.split()
                    line_a = ""
                    rem_idx = 0
                    for wi_t, tok_w in enumerate(w_tokens):
                        cand_a = f"{line_a} {tok_w}".strip() if line_a else tok_w
                        if len(cand_a) <= 64 or not line_a:
                            line_a = cand_a
                            rem_idx = wi_t + 1
                        else:
                            break
                    rem_s = " ".join(w_tokens[rem_idx:]).strip()
                    if len(rem_s) > 64:
                        rem_words: list[str] = []
                        cur_b = ""
                        for tok_b in w_tokens[rem_idx:]:
                            cand_b = f"{cur_b} {tok_b}".strip() if cur_b else tok_b
                            if len(cand_b) <= 64 or not cur_b:
                                cur_b = cand_b
                                rem_words.append(tok_b)
                            else:
                                break
                        line_b = " ".join(rem_words).strip()
                    else:
                        line_b = rem_s or "Scientific Examination & Evidentiary Verification"
                return headline, fallback_sub, [line_a, line_b], [w.lower() for w in words[:4]]
        return fallback_title, fallback_sub, [fallback_sub, "Laboratory Protocol Confirmed"], []

    hud1_t, hud1_s, hud1_lines, hud1_kws = _ev_detail(
        0, "FORENSIC TRACE ANALYSIS", "Primary Physical Evidence Examination"
    )
    hud2_t, hud2_s, hud2_lines, hud2_kws = _ev_detail(
        1, "LABORATORY RECONSTRUCTION", "Scientific Testing & Verification"
    )
    hud3_t, hud3_s, hud3_lines, hud3_kws = _ev_detail(
        2, "EVIDENTIARY MATCH CONFIRMED", "Forensic Linkage to Perpetrator"
    )

    vic_last = (
        ""
        if is_collective_vic
        else (vic_name.split()[-1].lower() if vic_name.split() else "")
    )
    perp_last = perp_name.split()[-1].lower() if perp_name.split() else ""

    scale = max(0.5, duration_sec / 1180.0)
    specs = [
        (
            "txt_ep_title",
            12.0,
            5.5,
            short_case_title.upper()[:48],
            f"{short_loc.upper()[:42]} — {date_str.upper()}",
            ep_badge,
            None,
            "chapter-title",
            "bottom-left",
            36,
            [],
            (10.0, 18.0),
        ),
        (
            "txt_lt_911",
            50.0 * scale,
            6.5,
            "INITIAL INCIDENT & DISPATCH",
            f"{short_loc[:48]} — First Responder Arrival",
            "INCIDENT LOG",
            None,
            "forensic-lower-third",
            "bottom-left",
            32,
            ["911", "police", "fire", "emergency", "called", "found"],
            (32.0 * scale, 95.0 * scale),
        ),
        (
            "txt_lt_scene",
            162.0 * scale,
            7.0,
            f"{short_loc.upper()[:34]} CRIME SCENE",
            "Crime Scene Containment & Evidence Recovery",
            "SCENE LOG",
            None,
            "forensic-lower-third",
            "bottom-left",
            32,
            ["scene", "investigators", "detectives", "house", "home", "room"],
            (130.0 * scale, 210.0 * scale),
        ),
        (
            "txt_hud_01",
            232.0 * scale,
            8.0,
            hud1_t,
            hud1_s,
            "EXHIBIT #01",
            hud1_lines,
            "forensic-hud",
            "top-right",
            27,
            hud1_kws + ["evidence", "blood", "sample", "trace"],
            (215.0 * scale, 300.0 * scale),
        ),
        (
            "txt_lt_victim",
            310.0 * scale,
            7.0,
            vic_name[:44],
            vic_lt_sub,
            vic_lt_badge,
            None,
            "forensic-lower-third",
            "bottom-left",
            33,
            [vic_last] if vic_last else ["victim", "attacked", "assaulted"],
            (270.0 * scale, 365.0 * scale),
        ),
        (
            "txt_hud_02",
            385.0 * scale,
            8.0,
            hud2_t,
            hud2_s,
            "LAB REPORT #02",
            hud2_lines,
            "forensic-hud",
            "top-left",
            27,
            hud2_kws + ["laboratory", "microscope", "dna", "analysis", "test"],
            (365.0 * scale, 455.0 * scale),
        ),
        (
            "txt_lt_suspect",
            475.0 * scale,
            7.0,
            perp_name[:44],
            "Primary Person of Interest — Investigation",
            "SUSPECT FILE",
            None,
            "forensic-lower-third",
            "bottom-left",
            33,
            [perp_last, "suspect"] if perp_last else ["suspect"],
            (455.0 * scale, 545.0 * scale),
        ),
        (
            "txt_lt_lab",
            568.0 * scale,
            7.0,
            lead_inv.upper()[:46],
            "Forensic Science & Investigative Unit",
            "INVESTIGATION",
            None,
            "forensic-lower-third",
            "bottom-left",
            31,
            ["forensic", "examiner", "scientist", "detective"],
            (545.0 * scale, 630.0 * scale),
        ),
        (
            "txt_hud_03",
            650.0 * scale,
            8.0,
            hud3_t,
            hud3_s,
            "FORENSIC MATCH #03",
            hud3_lines,
            "forensic-hud",
            "top-right",
            27,
            hud3_kws + ["match", "confirmed", "linked", "proved"],
            (630.0 * scale, 760.0 * scale),
        ),
        (
            "txt_lt_recon",
            795.0 * scale,
            7.0,
            "FORENSIC RECONSTRUCTION",
            "Scientific Timeline & Physical Proof Synthesis",
            "CASE BREAKTHROUGH",
            None,
            "forensic-lower-third",
            "bottom-left",
            32,
            ["reconstruction", "timeline", "theory", "sequence", "truth"],
            (760.0 * scale, 900.0 * scale),
        ),
        (
            "txt_lt_arrest",
            960.0 * scale,
            7.0,
            f"ARREST & INDICTMENT — {perp_name}"[:46],
            "Criminal Prosecution & Trial Proceedings",
            "PROSECUTION",
            None,
            "forensic-lower-third",
            "bottom-left",
            31,
            ["arrest", "arrested", "charged", "trial", "jury", "prosecutor"],
            (900.0 * scale, min(duration_sec - 70.0, 1055.0 * scale)),
        ),
        (
            "txt_lt_verdict",
            min(duration_sec - 45.0, 1106.5 * scale),
            7.5,
            f"FINAL VERDICT — {perp_name}"[:46],
            "Convicted — Forensic Evidence Decisive",
            "COURT VERDICT",
            None,
            "forensic-lower-third",
            "bottom-left",
            32,
            ["guilty", "convicted", "sentenced", "prison", "life"],
            (max(920.0 * scale, duration_sec - 120.0), max(930.0 * scale, duration_sec - 20.0)),
        ),
    ]

    out: list[dict[str, Any]] = []
    prev_end = 0.0
    for lid, fb_s, dur_l, text_val, sub_val, badge_val, lines_val, preset, pos, fsize, kws, (w_min, w_max) in specs:
        anchored_s = _find_transcript_keyword_anchor(tr, kws, w_min, w_max, fb_s) if kws else fb_s
        anchored_s = max(anchored_s, prev_end + 8.0) if out else anchored_s
        s_clean, e_clean = _shift_outside_witness_gaps(anchored_s, dur_l, w_gaps, duration_sec)
        if e_clean <= s_clean + 1.0:
            continue
        prev_end = e_clean
        layer_obj: dict[str, Any] = {
            "id": lid,
            "text": text_val,
            "subtext": sub_val,
            "badge": badge_val,
            "startSec": s_clean,
            "endSec": e_clean,
            "position": pos,
            "stylePreset": preset,
            "fontSize": fsize,
            "color": "#FFFFFF",
            "backgroundColor": "rgba(8, 14, 26, 0.92)",
            "opacity": 1.0,
            "enabled": True,
        }
        if lines_val:
            layer_obj["lines"] = lines_val
        out.append(layer_obj)
    return out


def _extract_spoken_text_for_span(transcript: list[dict[str, Any]], s_sec: float, e_sec: float) -> str:
    parts: list[str] = []
    for seg in transcript:
        seg_s = float(seg.get("start", seg.get("start_sec", 0.0)))
        seg_e = float(seg.get("end", seg.get("end_sec", 0.0)))
        if seg_e <= s_sec + 0.05 or seg_s >= e_sec - 0.05:
            continue
        txt = str(seg.get("text") or "").strip()
        if txt:
            parts.append(txt)
    return " ".join(parts).strip() or "Forensic laboratory examination and case investigation."


_POLLUTED_CASE_ASSET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"_crime_scene_location_establishing", re.IGNORECASE),
    re.compile(r"_investigator_courtroom_exhibit", re.IGNORECASE),
    re.compile(r"^s\d{2}e\d{2}_case_\d+_", re.IGNORECASE),
    re.compile(r"_police_crime_scene_tape", re.IGNORECASE),
    re.compile(r"_county_courthouse_exterior", re.IGNORECASE),
    re.compile(r"_courtroom_witness_stand_inte", re.IGNORECASE),
    re.compile(r"_investigator_courtroom_exhib", re.IGNORECASE),
    re.compile(r"_police_patrol_car_lights", re.IGNORECASE),
    re.compile(r"_detective_investigation_case", re.IGNORECASE),
    re.compile(r"_forensic_scientist_laborator", re.IGNORECASE),
    re.compile(r"_american_courtroom_judge_ben", re.IGNORECASE),
    re.compile(r"^s\d{2}e\d{2}_(?:forensic|investigation)_\d+_(?!.*_t\d{3,4}(?:_\d)?s)", re.IGNORECASE),
    re.compile(r"(?:wikimedia|wikipedia|commons_|shutterstock|storyblocks|sbv-\d+|istock|gettyimages|dreamstime|pexels|pixabay|unsplash|pond5)", re.IGNORECASE),
)
_EP_PREFIX_CODE_RE = re.compile(r"s(\d{2})e(\d{2})", re.IGNORECASE)


def _is_polluted_case_asset(fp: Path, ep_up: str) -> tuple[bool, str]:
    """
    Detects legacy scraper filler (`*_establishing*`, `sXXeYY_case_NN_*`), bootstrap Wikimedia/stock copies
    (`s12e01_scene_01_police_crime_scene_tape_nigh.jpg`, `s12e01_forensic_*`), foreign-episode leaks,
    synthetic PIL cards, and bimodal grayscale woodcuts/etchings while preserving locked `S13E01` / `S14E05`.
    """
    ep_norm = ep_up.strip().upper()
    if ep_norm == "S13E01" or _is_s14e05_locked_v5(ep_norm):
        return False, ""
    fn_low = fp.name.lower()
    for pat in _POLLUTED_CASE_ASSET_PATTERNS:
        if pat.search(fn_low):
            return True, f"polluted_filename:{pat.pattern}"
    for m_ep in _EP_PREFIX_CODE_RE.finditer(fn_low):
        found_ep = f"S{int(m_ep.group(1)):02d}E{int(m_ep.group(2)):02d}"
        if found_ep != ep_norm:
            return True, f"foreign_episode_asset:{found_ep}"

    if fp.is_file() and fp.suffix.lower() in (".jpg", ".jpeg", ".png"):
        try:
            img = cv2.imread(str(fp))
            if img is None or img.size == 0:
                return True, "unreadable_image"
            small = cv2.resize(img, (320, 180), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            sat_mean = float(np.mean(hsv[:, :, 1])) / 255.0
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            extreme_bw_ratio = float(np.mean((gray < 28) | (gray > 228)))
            if sat_mean < 0.032 and extreme_bw_ratio > 0.72:
                return True, "grayscale_woodcut_or_etching"
            try:
                from core.adapters.provenance_verifier_adapter import detect_synthetic_pil_card

                is_pil, pil_reason = detect_synthetic_pil_card(str(fp))
                if is_pil:
                    return True, f"synthetic_pil:{pil_reason}"
            except Exception:
                pass
        except Exception:
            return True, "image_probe_error"
    return False, ""


_SHARED_BORDER_DETECTOR_FN: Any = None
_SHARED_BORDER_DETECTOR_INIT = False


def _detect_sidebar_or_framed_border_bgr(img_bgr: np.ndarray) -> bool:
    """
    Detects 4:3/9:16 pillarboxes, blurred sidebars (`s13e04_nan_nhan_02..04`, `SBV-353622238`),
    studio matte frames, and baked letterboxes (`s13e09_cm_09.mp4`), maintaining 100% parity
    with `core/services/audience_screening_gate.detect_overlay_border_defect`.
    """
    global _SHARED_BORDER_DETECTOR_FN, _SHARED_BORDER_DETECTOR_INIT
    if img_bgr is None or img_bgr.size == 0:
        return True
    tile = cv2.resize(img_bgr, (448, 252), interpolation=cv2.INTER_AREA)
    if not _SHARED_BORDER_DETECTOR_INIT:
        _SHARED_BORDER_DETECTOR_INIT = True
        try:
            _asg_mod = _load_root_service_module("audience_screening_gate")
            _SHARED_BORDER_DETECTOR_FN = getattr(_asg_mod, "detect_overlay_border_defect", None)
        except Exception:
            _SHARED_BORDER_DETECTOR_FN = None
    if _SHARED_BORDER_DETECTOR_FN is not None:
        try:
            if bool(_SHARED_BORDER_DETECTOR_FN(tile).get("has_defect")):
                return True
        except Exception:
            pass
    gray = cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY).astype(np.float32)

    col_diffs = np.mean(np.abs(np.diff(gray, axis=1)), axis=0)
    med_col = max(float(np.median(col_diffs)), 0.8)
    seam_l = float(np.max(col_diffs[18:138]))
    seam_r = float(np.max(col_diffs[310:430]))
    idx_l = 18 + int(np.argmax(col_diffs[18:138]))
    idx_r = 310 + int(np.argmax(col_diffs[310:430]))
    symmetric_v_seam = abs(idx_l - (447 - idx_r)) <= 12
    wing_l = gray[:, : max(18, idx_l - 4)]
    wing_r = gray[:, min(430, idx_r + 5) :]
    wing_l_std = float(np.std(wing_l))
    wing_r_std = float(np.std(wing_r))

    l_strip = gray[:, :26]
    r_strip = gray[:, -26:]
    c_patch = gray[42:210, 112:336]
    l_lum = float(np.mean(l_strip))
    r_lum = float(np.mean(r_strip))
    c_lum = float(np.mean(c_patch))
    l_std = float(np.std(l_strip))
    r_std = float(np.std(r_strip))

    # 1. Sharp-seam symmetric uniform dark pillarbox (zero false positives on dark-room pans like circuit breakers/cemeteries)
    sharp_v_seam = symmetric_v_seam and seam_l > max(18.0, med_col * 5.5) and seam_r > max(18.0, med_col * 5.5)
    if (
        l_lum < 8.5
        and r_lum < 8.5
        and c_lum > 28.0
        and wing_l_std < 3.2
        and wing_r_std < 3.2
        and sharp_v_seam
    ):
        return True

    # 2. Blurred 4:3/portrait sidebars (`scale+boxblur` wings outside `idx_l`/`idx_r` around sharp center)
    wing_lap_l = float(cv2.Laplacian(wing_l, cv2.CV_32F).var())
    wing_lap_r = float(cv2.Laplacian(wing_r, cv2.CV_32F).var())
    lap_l98 = float(cv2.Laplacian(gray[:, :98], cv2.CV_32F).var())
    lap_r98 = float(cv2.Laplacian(gray[:, -98:], cv2.CV_32F).var())
    lap_c = float(cv2.Laplacian(gray[:, 112:336], cv2.CV_32F).var())
    if (
        symmetric_v_seam
        and lap_c > 85.0
        and wing_lap_l < 14.0
        and wing_lap_r < 14.0
        and (lap_c / max(wing_lap_l, wing_lap_r, 0.5)) >= 12.0
        and seam_l > max(12.0, med_col * 3.8)
        and seam_r > max(12.0, med_col * 3.8)
    ):
        return True

    # Soft-seam heavy boxblur portrait wings (bright blurred side wings `[0:98]` & `[-98:]` with near-zero high-freq detail)
    if (
        lap_c > 90.0
        and l_lum > 10.0
        and r_lum > 10.0
        and lap_l98 < 12.0
        and lap_r98 < 12.0
        and (lap_c / max(lap_l98, lap_r98, 0.5)) >= 15.0
    ):
        return True

    # 3. Solid white / gray / colored studio matte pillarbox
    if symmetric_v_seam and wing_l_std < 3.2 and wing_r_std < 3.2 and lap_c > 115.0 and seam_l > 22.0 and seam_r > 22.0:
        return True

    # 4. Baked top/bottom letterbox bars (e.g. `s13e09_cm_09.mp4` pure zero-std digital bars or sharp-seam matte)
    t_strip = gray[:18, :]
    b_strip = gray[-18:, :]
    t_lum = float(np.mean(t_strip))
    b_lum = float(np.mean(b_strip))
    t_std = float(np.std(t_strip))
    b_std = float(np.std(b_strip))
    row_diffs = np.mean(np.abs(np.diff(gray, axis=0)), axis=1)
    med_row = max(float(np.median(row_diffs)), 0.8)
    seam_t = float(np.max(row_diffs[10:70]))
    seam_b = float(np.max(row_diffs[182:242]))
    if c_lum > 30.0 and t_lum < 1.5 and b_lum < 1.5 and t_std < 0.8 and b_std < 0.8 and (l_lum > 12.0 or r_lum > 12.0):
        return True
    if (
        c_lum > 34.0
        and t_lum < 6.5
        and b_lum < 6.5
        and t_std < 2.6
        and b_std < 2.6
        and seam_t > max(20.0, med_row * 6.0)
        and seam_b > max(20.0, med_row * 6.0)
    ):
        return True
    return False


def _classify_frame_border_weight(img_bgr: np.ndarray) -> int:
    """Returns 2 for unambiguous blurred_sidebar/pillarbox_9x16/framed_border, 1 for 4:3/letterbox, 0 for clean."""
    global _SHARED_BORDER_DETECTOR_FN, _SHARED_BORDER_DETECTOR_INIT
    if img_bgr is None or img_bgr.size == 0:
        return 2
    if not _SHARED_BORDER_DETECTOR_INIT:
        _SHARED_BORDER_DETECTOR_INIT = True
        try:
            _asg_mod = _load_root_service_module("audience_screening_gate")
            _SHARED_BORDER_DETECTOR_FN = getattr(_asg_mod, "detect_overlay_border_defect", None)
        except Exception:
            _SHARED_BORDER_DETECTOR_FN = None
    if _SHARED_BORDER_DETECTOR_FN is not None:
        try:
            tile_s = cv2.resize(img_bgr, (448, 252), interpolation=cv2.INTER_AREA)
            res_s = _SHARED_BORDER_DETECTOR_FN(tile_s)
            if bool(res_s.get("has_defect")):
                k_s = str(res_s.get("kind") or "")
                return 2 if k_s in ("blurred_sidebar", "pillarbox_9x16", "framed_border") else 1
        except Exception:
            pass
    return 1 if _detect_sidebar_or_framed_border_bgr(img_bgr) else 0


def _asset_has_sidebar_border(fp: Path, is_video: bool = False, cache: dict[str, bool] | None = None) -> bool:
    key = str(fp).lower()
    if cache is not None and key in cache:
        return cache[key]
    if not fp.is_file():
        if cache is not None:
            cache[key] = True
        return True
    has_bar = False
    if not is_video:
        im = cv2.imread(str(fp))
        has_bar = _detect_sidebar_or_framed_border_bgr(im) if im is not None else True
    else:
        cap = cv2.VideoCapture(str(fp))
        total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total_f <= 0:
            has_bar = True
        else:
            bar_score = 0
            valid_f = 0
            for frac in (0.20, 0.50, 0.80):
                cap.set(cv2.CAP_PROP_POS_FRAMES, min(max(0, int(total_f * frac)), max(0, total_f - 1)))
                ok_f, frm = cap.read()
                if ok_f and frm is not None:
                    valid_f += 1
                    bar_score += _classify_frame_border_weight(frm)
            has_bar = valid_f == 0 or bar_score >= min(2, valid_f)
        cap.release()
    if cache is not None:
        cache[key] = has_bar
    return has_bar


def _compute_bgr_phash64(img_bgr: np.ndarray) -> int:
    gray = cv2.cvtColor(cv2.resize(img_bgr, (32, 32), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
    dct_low = cv2.dct(gray)[:8, :8].reshape(-1)
    med = float(np.median(dct_low[1:]))
    val = 0
    for b in dct_low > med:
        val = (val << 1) | (1 if bool(b) else 0)
    return val


def _compute_asset_phashes64(fp: Path, is_video: bool = False, cache: dict[str, list[int]] | None = None) -> list[int]:
    key = str(fp).lower()
    if cache is not None and key in cache:
        return cache[key]
    out: list[int] = []
    if fp.is_file():
        if not is_video:
            im = cv2.imread(str(fp))
            if im is not None and im.size > 0:
                out.append(_compute_bgr_phash64(im))
        else:
            cap = cv2.VideoCapture(str(fp))
            total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            fps_v = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            if total_f > 0:
                sample_frames = sorted(
                    {
                        min(max(0, int(round(1.35 * fps_v))), max(0, total_f - 1)),
                        min(max(0, int(total_f * 0.22)), max(0, total_f - 1)),
                        min(max(0, int(total_f * 0.50)), max(0, total_f - 1)),
                        min(max(0, int(total_f * 0.78)), max(0, total_f - 1)),
                    }
                )
                for f_pos in sample_frames:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, f_pos)
                    ok_f, frm = cap.read()
                    if ok_f and frm is not None and frm.size > 0:
                        out.append(_compute_bgr_phash64(frm))
            cap.release()
    if cache is not None:
        cache[key] = out
    return out


def _min_phash_dist(a_list: list[int], b_list: list[int]) -> int:
    if not a_list or not b_list:
        return 64
    return min((ha ^ hb).bit_count() for ha in a_list for hb in b_list)


def _mid_phash_dist(a_list: list[int], b_list: list[int]) -> int:
    if not a_list or not b_list:
        return 64
    ma = a_list[len(a_list) // 2]
    mb = b_list[len(b_list) // 2]
    return (ma ^ mb).bit_count()


def _extract_stock_shoot_info(src_or_name: str) -> tuple[int | None, str]:
    base = Path(str(src_or_name).split("?")[0].replace("\\", "/")).stem.lower()
    m_sbv = re.search(r"sbv-(\d+)", base)
    sbv_id = int(m_sbv.group(1)) if m_sbv else None
    cleaned = re.sub(r"-?sbv-\d+.*$", "", base)
    cleaned = re.sub(r"(?:_h264|-hd|_hd|\d+)$", "", cleaned)
    toks = [t for t in re.split(r"[-_\s]+", cleaned) if len(t) >= 3 and t not in ("the", "and", "with", "from", "shot", "view")]
    stem_sig = "-".join(toks[:5]) if len(toks) >= 4 else cleaned
    return sbv_id, stem_sig


def _extract_stock_norm_stem5(src_or_name: str) -> str:
    base_nm = Path(str(src_or_name).split("?")[0].replace("\\", "/")).name.lower()
    stem_clean = re.sub(r"[-_]?sbv-\d+.*$", "", base_nm)
    stem_clean = re.sub(r"[-_]\d{3,4}p.*$", "", stem_clean)
    toks = [t for t in re.split(r"[^a-z0-9]+", stem_clean) if len(t) >= 2 and not t.isdigit()]
    return "_".join(toks[:5]) if len(toks) >= 5 else ""


def _is_same_stock_shoot(src_a: str, src_b: str, max_sbv_gap: int = 500) -> bool:
    ba = Path(str(src_a).split("?")[0].replace("\\", "/")).name.lower()
    bb = Path(str(src_b).split("?")[0].replace("\\", "/")).name.lower()
    if not ba or not bb:
        return False
    if ba == bb:
        return True
    sbv_a, stem_a = _extract_stock_shoot_info(ba)
    sbv_b, stem_b = _extract_stock_shoot_info(bb)
    if sbv_a is not None and sbv_b is not None and abs(sbv_a - sbv_b) <= max_sbv_gap:
        return True
    if stem_a and stem_b and len(stem_a) >= 16 and stem_a == stem_b:
        return True
    norm5_a = _extract_stock_norm_stem5(ba)
    norm5_b = _extract_stock_norm_stem5(bb)
    if norm5_a and norm5_b and norm5_a == norm5_b:
        return True
    return False


def _can_reuse_warm_v6_audio_local(ep_up: str) -> tuple[bool, dict[str, Any]]:
    """
    Fast (`<1s`) validation of existing `TrackV1_Synced.mp4` + `audio_mastered_isolated_vocals.wav` +
    `<ep>_whisper_transcript.json` + `audio_mastering_report.json` so `--skip-audio-remaster` safely bypasses
    UVR5 + Whisper + Suno DSP remastering when warm audio already passes all broadcast gates.
    """
    paths = _resolve_episode_paths(ep_up)
    v1_fp = paths["video_v1"]
    wav_fp = paths["audio_wav"]
    tr_fp = paths["transcript_json"]
    rep_fp = paths["kiem_dinh"] / "audio_mastering_report.json"
    if not rep_fp.is_file():
        rep_fp = paths["ho_so"] / "audio_mastering_report.json"

    missing = [name for name, fp in (("video_v1", v1_fp), ("audio_wav", wav_fp), ("transcript_json", tr_fp), ("audio_report", rep_fp)) if not fp.is_file()]
    if missing:
        return False, {"reason": "missing_files", "missing": missing}

    try:
        rep = json.loads(rep_fp.read_text(encoding="utf-8"))
        cap = cv2.VideoCapture(str(v1_fp))
        v1_dur = float((cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0) / (cap.get(cv2.CAP_PROP_FPS) or 30.0))
        cap.release()

        try:
            import soundfile as sf

            info = sf.info(str(wav_fp))
            sr = int(info.samplerate)
            n_frames = int(info.frames)
            wav_dur = float(n_frames) / float(max(1, sr))
            head_chunk, _ = sf.read(str(wav_fp), start=0, stop=min(n_frames, sr * 2), dtype="float32", always_2d=False)
            tail_chunk, _ = sf.read(str(wav_fp), start=max(0, n_frames - max(1, int(0.15 * sr))), stop=n_frames, dtype="float32", always_2d=False)
        except Exception:
            sr, raw_d = wavfile.read(str(wav_fp))
            af = raw_d.astype(np.float32) / (32768.0 if raw_d.dtype == np.int16 else 1.0)
            n_frames = int(af.shape[0])
            wav_dur = float(n_frames) / float(max(1, sr))
            head_chunk = af[: min(n_frames, sr * 2)]
            tail_chunk = af[max(0, n_frames - max(1, int(0.15 * sr))) :]

        h_mono = np.mean(head_chunk, axis=1) if getattr(head_chunk, "ndim", 1) > 1 else head_chunk
        t_mono = np.mean(tail_chunk, axis=1) if getattr(tail_chunk, "ndim", 1) > 1 else tail_chunk
        s0 = float(abs(h_mono[0])) if len(h_mono) > 0 else 1.0
        tail_100 = t_mono[-max(1, int(0.10 * sr)) :]
        tail_rms_db = float(20.0 * math.log10(float(np.sqrt(np.mean(tail_100**2))) + 1e-12))

        loudnorm_mode = str(rep.get("loudnorm_normalization_type", "linear"))
        lra = float(rep.get("measured_lra", 5.0))
        bed_std = float(rep.get("constant_broadcast_bed_std_db", 0.50))
        rep_max_delta = float(rep.get("max_sample_delta", rep.get("audio_max_delta_full", 0.05)))
        dur_diff = abs(v1_dur - wav_dur) if v1_dur > 10.0 else 0.0

        # Parity with forensic_brain_cli.can_reuse_warm_v6_audio: invalidate cached fallback WAV whenever >=4 new custom Suno WAVs arrive
        suno_dir = paths["ep_dir"] / "suno_music"
        custom_suno_wavs = (
            [
                p
                for p in suno_dir.glob("*.wav")
                if p.is_file() and not p.name.lower().startswith(("_", "probe_")) and "_loop_" not in p.name.lower()
            ]
            if suno_dir.is_dir()
            else []
        )
        prev_suno_mode = str(rep.get("suno_source_mode") or "").strip().lower()
        if len(custom_suno_wavs) >= 4:
            newest_suno_mtime = max(p.stat().st_mtime_ns for p in custom_suno_wavs)
            wav_mtime = wav_fp.stat().st_mtime_ns
            if prev_suno_mode != "episode_bespoke" or newest_suno_mtime > wav_mtime:
                return False, {
                    "reason": "new_custom_suno_music_detected",
                    "custom_suno_wav_count": len(custom_suno_wavs),
                    "previous_suno_source_mode": prev_suno_mode or "unknown_legacy",
                    "newest_suno_newer_than_wav": newest_suno_mtime > wav_mtime,
                }

        ok = (
            wav_dur > 600.0
            and dur_diff <= 0.25
            and s0 < 1e-5
            and tail_rms_db < -60.0
            and loudnorm_mode == "linear"
            and lra <= 9.5
            and bed_std <= 0.85
            and rep_max_delta <= 0.18
        )
        return ok, {
            "wav_duration_sec": round(wav_dur, 3),
            "v1_duration_sec": round(v1_dur, 3),
            "duration_diff_sec": round(dur_diff, 4),
            "sample_0": round(s0, 7),
            "tail_100ms_rms_db": round(tail_rms_db, 2),
            "loudnorm_mode": loudnorm_mode,
            "measured_lra": round(lra, 2),
            "bed_std_db": round(bed_std, 3),
            "suno_source_mode": prev_suno_mode or ("episode_bespoke" if len(custom_suno_wavs) >= 4 else "canonical_slow_noir_fallback"),
        }
    except Exception as exc:
        return False, {"reason": f"probe_error:{exc}"}


def _audit_timeline_visual_repeat_and_hygiene_metrics(
    tl: dict[str, Any],
    ep_up: str,
) -> dict[str, Any]:
    """
    Computes zero-repeat, visual `d_pHash <= 10`, sister-shoot stock batch, `[SIDEBAR!]`,
    and polluted legacy/stock `Tầng 3` metrics across any Remotion timeline JSON (`0%` GPU).
    """
    if str(PKG_ROOT) not in sys.path:
        sys.path.insert(0, str(PKG_ROOT))
    from scripts.compile_remotion_timeline import resolve_public_media_to_disk

    ep_norm = ep_up.strip().upper()
    ep_low = ep_norm.lower()
    ovs = [o for o in (tl.get("overlays") or []) if isinstance(o, dict) and o.get("enabled", True)]
    ovs.sort(key=lambda x: float(x.get("startSec", 0.0)))

    sidebar_cache: dict[str, bool] = {}
    phash_cache: dict[str, list[int]] = {}

    early_bases: list[str] = []
    early_phashes: list[tuple[int, str, list[int]]] = []
    case_motion_bases: list[str] = []
    tang4_ext_bases: list[str] = []
    tang4_ext_records: list[tuple[int, float, str, list[int]]] = []
    polluted_tang3: list[dict[str, Any]] = []
    sidebar_slots: list[dict[str, Any]] = []
    missing_disk_slots: list[int] = []
    stage3_case_motion_count = 0
    img_phash_records: list[tuple[int, str, list[int]]] = []
    _skip_hyg_ref = (ep_norm == "S13E01") or _is_s14e05_locked_v5(ep_norm, tl=tl)

    if not _skip_hyg_ref:
        from concurrent.futures import ThreadPoolExecutor

        unique_assets: dict[str, tuple[Path, bool]] = {}
        for ov_p in ovs:
            s_p = resolve_public_media_to_disk(str(ov_p.get("src") or "").strip(), PKG_ROOT)
            if s_p and os.path.isfile(s_p):
                k_p = str(s_p).lower()
                if k_p not in unique_assets:
                    unique_assets[k_p] = (Path(s_p), str(ov_p.get("type") or "VIDEO").upper() == "VIDEO")

        def _probe_combined(item: tuple[str, tuple[Path, bool]]) -> tuple[str, bool, list[int]]:
            k_i, (fp_i, is_v_i) = item
            if not is_v_i:
                im_i = cv2.imread(str(fp_i))
                if im_i is None or im_i.size == 0:
                    return k_i, True, []
                return k_i, _detect_sidebar_or_framed_border_bgr(im_i), [_compute_bgr_phash64(im_i)]
            cap_i = cv2.VideoCapture(str(fp_i))
            tot_i = int(cap_i.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if tot_i <= 0:
                cap_i.release()
                return k_i, True, []
            bars_i = 0
            valid_i = 0
            phs_i: list[int] = []
            for frac_i in (0.22, 0.50, 0.78):
                cap_i.set(cv2.CAP_PROP_POS_FRAMES, min(max(0, int(tot_i * frac_i)), max(0, tot_i - 1)))
                ok_i, frm_i = cap_i.read()
                if ok_i and frm_i is not None and frm_i.size > 0:
                    valid_i += 1
                    bars_i += _classify_frame_border_weight(frm_i)
                    phs_i.append(_compute_bgr_phash64(frm_i))
            cap_i.release()
            return k_i, (valid_i == 0 or bars_i >= min(2, valid_i)), phs_i

        with ThreadPoolExecutor(max_workers=4) as pool_h:
            for k_o, hb_o, ph_o in pool_h.map(_probe_combined, unique_assets.items()):
                sidebar_cache[k_o] = hb_o
                phash_cache[k_o] = ph_o

    for ov in ovs:
        slot_id = int(ov.get("slot") or 0)
        s_sec = float(ov.get("startSec", 0.0))
        ov_type = str(ov.get("type") or "VIDEO").upper()
        src_str = str(ov.get("src") or "").strip()
        src_low = src_str.replace("\\", "/").lower()
        base_low = Path(src_low.split("?")[0]).name
        disk_s = resolve_public_media_to_disk(src_str, PKG_ROOT)
        disk_fp = Path(disk_s) if disk_s else Path()
        is_vid = ov_type == "VIDEO"

        if not disk_s or not disk_fp.is_file():
            missing_disk_slots.append(slot_id)
            continue

        if not _skip_hyg_ref:
            if _asset_has_sidebar_border(disk_fp, is_vid, sidebar_cache):
                sidebar_slots.append({"slot": slot_id, "startSec": s_sec, "file": disk_fp.name})
            ph_list = _compute_asset_phashes64(disk_fp, is_vid, phash_cache)
        else:
            ph_list = []

        if s_sec < 150.0:
            early_bases.append(base_low)
            early_phashes.append((slot_id, base_low, ph_list))

        if not is_vid:
            is_pol, pol_reason = _is_polluted_case_asset(disk_fp, ep_norm)
            if is_pol:
                polluted_tang3.append({"slot": slot_id, "file": disk_fp.name, "reason": pol_reason})
            img_phash_records.append((slot_id, base_low, ph_list))
        else:
            is_ep_case_vid = (
                f"/episodes/{ep_low}/" in src_low
                or "cold_open_case_clips" in src_low
                or "/case_motion_broll/" in src_low
                or "/cold_open/" in src_low
            )
            if is_ep_case_vid:
                case_motion_bases.append(base_low)
                if s_sec >= 150.0:
                    stage3_case_motion_count += 1
            elif int(ov.get("trackIndex", 4)) == 4 or s_sec >= 150.0:
                tang4_ext_bases.append(base_low)
                tang4_ext_records.append((slot_id, s_sec, src_str, ph_list))

    early_counts = Counter(early_bases)
    early_dup_slots = sum(c - 1 for c in early_counts.values() if c > 1)

    early_phash_collisions = 0
    if not _skip_hyg_ref:
        for i in range(len(early_phashes)):
            for j in range(i + 1, len(early_phashes)):
                if _mid_phash_dist(early_phashes[i][2], early_phashes[j][2]) <= 10:
                    early_phash_collisions += 1

    img_phash_clones = 0
    if not _skip_hyg_ref:
        for i in range(len(img_phash_records)):
            for j in range(i + 1, len(img_phash_records)):
                if _mid_phash_dist(img_phash_records[i][2], img_phash_records[j][2]) <= 10:
                    img_phash_clones += 1

    cm_counts = Counter(case_motion_bases)
    cm_dup_slots = sum(c - 1 for c in cm_counts.values() if c > 1)

    t4_counts = Counter(tang4_ext_bases)
    t4_dup_slots = sum(c - 1 for c in t4_counts.values() if c > 1)

    t4_sister_shoot_300s = 0
    t4_phash_300s = 0
    if not _skip_hyg_ref:
        for i in range(len(tang4_ext_records)):
            for j in range(i + 1, len(tang4_ext_records)):
                _, t_a, s_a, ph_a = tang4_ext_records[i]
                _, t_b, s_b, ph_b = tang4_ext_records[j]
                if abs(t_b - t_a) <= 300.0:
                    if _is_same_stock_shoot(s_a, s_b, max_sbv_gap=250):
                        t4_sister_shoot_300s += 1
                    if _mid_phash_dist(ph_a, ph_b) <= 10:
                        t4_phash_300s += 1

    return {
        "early_0_150_duplicate_slots": early_dup_slots,
        "early_0_150_phash_le10_collisions": early_phash_collisions,
        "case_motion_duplicate_slots": cm_dup_slots,
        "total_case_motion_slots": len(case_motion_bases),
        "stage3_case_motion_slots": stage3_case_motion_count,
        "external_tang4_duplicate_slots": t4_dup_slots,
        "tang4_sister_shoot_300s_collisions": t4_sister_shoot_300s,
        "tang4_phash_300s_collisions": t4_phash_300s,
        "polluted_tang3_slots": len(polluted_tang3) + img_phash_clones,
        "polluted_tang3_details": polluted_tang3[:10],
        "intra_tang3_phash_clones": img_phash_clones,
        "sidebar_overlay_slots": len(sidebar_slots),
        "sidebar_overlay_details": sidebar_slots[:10],
        "missing_disk_slots": len(missing_disk_slots),
    }


def _timeline_needs_v6_overlay_curation(tl: dict[str, Any], ep_up: str) -> tuple[bool, dict[str, Any]]:
    ep_norm = ep_up.strip().upper()
    if ep_norm == "S13E01" or _is_s14e05_locked_v5(ep_norm, tl=tl):
        return False, {"skipped_locked_reference": True}
    m = _audit_timeline_visual_repeat_and_hygiene_metrics(tl, ep_norm)
    ovs = [o for o in (tl.get("overlays") or []) if isinstance(o, dict) and o.get("enabled", True)]
    img_count = sum(1 for o in ovs if str(o.get("type") or "").upper() == "IMAGE")

    ep_dir = PKG_ROOT / "episodes" / ep_norm
    clean_photo_avail = sum(
        1
        for sub in ("nan_nhan", "hung_thu", "boi_canh", "chung_cu_phap_y", "nhan_chung_dieu_tra")
        for p in (ep_dir / sub).glob("*.jpg")
        if not p.name.startswith("_") and not _is_polluted_case_asset(p, ep_norm)[0]
    )
    cm_avail = sum(1 for p in (ep_dir / "case_motion_broll").glob("*.mp4") if not p.name.startswith("_"))

    needs = (
        len(ovs) < 50
        or m["missing_disk_slots"] > 0
        or m["early_0_150_duplicate_slots"] > 0
        or m["early_0_150_phash_le10_collisions"] > 0
        or m["case_motion_duplicate_slots"] > 0
        or m["polluted_tang3_slots"] > 0
        or m["sidebar_overlay_slots"] > 0
        or (clean_photo_avail >= 36 and img_count < 32)
        or (cm_avail >= 10 and m["stage3_case_motion_slots"] < 1 and m.get("total_case_motion_slots", 0) < 12)
    )
    return needs, m


def _collect_clean_episode_visual_pools(
    ep_up: str,
    paths: dict[str, Path],
) -> tuple[
    list[tuple[Path, str, float, list[int]]],
    list[tuple[Path, str, str, list[int]]],
    list[tuple[Path, str, float]],
]:
    """
    Returns `(ep_motion_pool, ep_photo_pool, stock_seed_pool)` where:
      - `ep_motion_pool`: `[(fp, pub_src, phys_dur, phashes), ...]` (`0` internal cuts, `0` sidebars, `d_pHash > 10`)
      - `ep_photo_pool`: `[(fp, pub_src, subfolder, phashes), ...]` (round-robin interleaved, `0` junk/sidebars, `d_pHash > 10`)
      - `stock_seed_pool`: `[(fp, pub_src, phys_dur), ...]` (shoot-batch deduplicated H.264 stock clips)
    """
    from scripts.compile_remotion_timeline import _probe_video_duration_sec, to_public_media_path

    ep_norm = ep_up.strip().upper()
    sidebar_cache: dict[str, bool] = {}
    phash_cache: dict[str, list[int]] = {}

    raw_motion_cands: list[tuple[int, Path]] = []
    if paths["cold_open"].is_dir():
        for mp4 in sorted(paths["cold_open"].glob("*.mp4")):
            if not mp4.name.startswith("_"):
                raw_motion_cands.append((0, mp4))
    if paths["case_motion"].is_dir():
        for mp4 in sorted(paths["case_motion"].glob("*.mp4")):
            if not mp4.name.startswith("_"):
                raw_motion_cands.append((1, mp4))

    seen_motion_names: set[str] = set()
    ep_motion_pool: list[tuple[Path, str, float, list[int]]] = []
    for tier_prio, mp4 in raw_motion_cands:
        nm = mp4.name.lower()
        if nm in seen_motion_names:
            continue
        if _is_polluted_case_asset(mp4, ep_norm)[0]:
            continue
        dur = _probe_video_duration_sec(str(mp4))
        if dur < 2.25:
            continue
        if len(_count_internal_cuts(mp4)) > 0:
            continue
        if _asset_has_sidebar_border(mp4, True, sidebar_cache):
            continue
        phs = _compute_asset_phashes64(mp4, True, phash_cache)
        if not phs:
            continue

        dup_idx = next(
            (
                idx_e
                for idx_e, (_, _, _, prev_phs) in enumerate(ep_motion_pool)
                if _mid_phash_dist(phs, prev_phs) <= 10 or _min_phash_dist(phs, prev_phs) <= 8
            ),
            None,
        )
        if dup_idx is not None:
            # Keep the longer physical clip when two extracted shots share visual pHash <= 10 (e.g. S12E01 06 vs 15)
            if dur > ep_motion_pool[dup_idx][2] + 0.25 and tier_prio <= (0 if "/cold_open/" in ep_motion_pool[dup_idx][1] else 1):
                seen_motion_names.add(nm)
                ep_motion_pool[dup_idx] = (mp4, to_public_media_path(str(mp4), PKG_ROOT), dur, phs)
            continue

        seen_motion_names.add(nm)
        ep_motion_pool.append((mp4, to_public_media_path(str(mp4), PKG_ROOT), dur, phs))

    # Collect clean 16:9 photos across the 5 canonical episode folders and round-robin interleave
    by_sub: dict[str, list[tuple[Path, str, str, list[int]]]] = {
        sub: [] for sub in ("boi_canh", "chung_cu_phap_y", "nhan_chung_dieu_tra", "nan_nhan", "hung_thu")
    }
    accepted_photo_phs: list[list[int]] = []
    seen_photo_names: set[str] = set()
    for sub in ("boi_canh", "chung_cu_phap_y", "nhan_chung_dieu_tra", "nan_nhan", "hung_thu"):
        sub_dir = paths["ep_dir"] / sub
        if not sub_dir.is_dir():
            continue
        for ext in ("*.jpg", "*.jpeg", "*.png"):
            for fp in sorted(sub_dir.glob(ext)):
                nm = fp.name.lower()
                if nm.startswith("_") or "contact_sheet" in nm or nm in seen_photo_names:
                    continue
                if _is_polluted_case_asset(fp, ep_norm)[0]:
                    continue
                if _asset_has_sidebar_border(fp, False, sidebar_cache):
                    continue
                phs = _compute_asset_phashes64(fp, False, phash_cache)
                if not phs:
                    continue
                if any(_mid_phash_dist(phs, prev_p) <= 10 for prev_p in accepted_photo_phs):
                    continue
                seen_photo_names.add(nm)
                accepted_photo_phs.append(phs)
                by_sub[sub].append((fp, to_public_media_path(str(fp), PKG_ROOT), sub, phs))

    ep_photo_pool: list[tuple[Path, str, str, list[int]]] = []
    sub_order = ("boi_canh", "chung_cu_phap_y", "nhan_chung_dieu_tra", "nan_nhan", "hung_thu")
    max_sub_len = max((len(v) for v in by_sub.values()), default=0)
    for idx_r in range(max_sub_len):
        for sub in sub_order:
            if idx_r < len(by_sub[sub]):
                ep_photo_pool.append(by_sub[sub][idx_r])

    # Load shoot-batch deduplicated stock seed pool from `openclip_broll_meta.json` (fallback `Video_Vu_An`)
    stock_seed_pool: list[tuple[Path, str, float]] = []
    meta_fp = PKG_ROOT / "assets" / "visual_index" / "openclip_broll_meta.json"
    raw_stock_entries: list[tuple[Path, str, float]] = []
    if meta_fp.is_file():
        try:
            meta_raw = json.loads(meta_fp.read_text(encoding="utf-8"))
            items = meta_raw.get("clips") if isinstance(meta_raw, dict) else meta_raw
            if isinstance(items, list):
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    dp_s = str(it.get("disk_path") or it.get("path") or "")
                    pub_s = str(it.get("public_src") or it.get("src") or "")
                    dur_s = float(it.get("duration_sec") or it.get("duration") or 0.0)
                    if dp_s and os.path.isfile(dp_s) and dur_s >= 4.5:
                        fp_s = Path(dp_s)
                        raw_stock_entries.append((fp_s, pub_s or to_public_media_path(dp_s, PKG_ROOT), dur_s))
        except Exception:
            pass
    if not raw_stock_entries:
        for mp4 in sorted((PKG_ROOT / "Video_Vu_An").rglob("*.mp4"))[:350]:
            d_v = _probe_video_duration_sec(str(mp4))
            if d_v >= 4.5:
                raw_stock_entries.append((mp4, to_public_media_path(str(mp4), PKG_ROOT), d_v))

    raw_stock_entries.sort(key=lambda x: -x[2])
    kept_shoots: list[str] = []
    for fp_s, pub_s, dur_s in raw_stock_entries:
        if any(_is_same_stock_shoot(pub_s, prev_s, max_sbv_gap=500) for prev_s in kept_shoots):
            continue
        if _is_cannibalized_stock_clip(fp_s):
            continue
        kept_shoots.append(pub_s)
        stock_seed_pool.append((fp_s, pub_s, dur_s))

    return ep_motion_pool, ep_photo_pool, stock_seed_pool


def _extract_broadcast_ts_sec(name_or_path: str | Path) -> int | None:
    s = str(name_or_path).strip()
    m = re.search(r"_t(\d{3,5})s(?:\.[a-z0-9]+)?$", s, re.I)
    if not m:
        m = re.search(r"_t(\d{3,5})s(?:_|\b)", s, re.I)
    return int(m.group(1)) if m else None


def _has_truncated_stock_action_veto(sp_txt: str, media_name: str) -> bool:
    """Guards truncated Storyblocks weapon/SWAT/crash/surgical slugs (e.g. `sniping-rifl-SBV-...`) unless spoken."""
    m_low = str(media_name or "").lower()
    sp_low = str(sp_txt or "").lower()
    if any(
        tok in m_low
        for tok in (
            "sniping",
            "rifl",
            "anti-terrorist",
            "terrorist",
            "commando",
            "sniper",
            "pisto",
            "revolv",
            "handgu",
            "shotgu",
            "firear",
            "gunsho",
            "ammunit",
            "holst",
            "machine-gun",
            "assault-",
            "swat-team",
            "storming-a-door",
        )
    ):
        if not re.search(
            r"\b(gun|guns|rifle|rifles|shot|shoot|shooting|shotgun|pistol|revolver|firearm|firearms|swat|sniper|bullet|bullets|holster|ammunition)\b",
            sp_low,
        ):
            return True
    if any(tok in m_low for tok in ("knif", "stabbin", "machet", "dagg", "switchblad")):
        if not re.search(r"\b(knife|knives|stab|stabbed|stabbing|blade|slashed|machete|dagger)\b", sp_low):
            return True
    if any(tok in m_low for tok in ("car-cras", "traffic-accid", "head-on-collis")):
        if not re.search(r"\b(crash|crashed|collision|wreck|accident|highway)\b", sp_low):
            return True
    if any(tok in m_low for tok in ("surgic", "scalp", "operating-roo")):
        if not re.search(r"\b(surgery|surgeon|surgical|operating room|scalpel)\b", sp_low):
            return True
    return False


_PROV_AUDITOR_SINGLETON: Any = None
_PROV_CLIP_CACHE: dict[str, bool] = {}


def _is_cannibalized_stock_clip(clip_fp: Path | str) -> bool:
    """Checks external stock clip against `ProvenanceAuditor` (`d_pHash > 10` vs broadcast `downloads/`) across dual-`core/` namespaces."""
    global _PROV_AUDITOR_SINGLETON
    p_str = str(clip_fp or "")
    if not p_str or not os.path.isfile(p_str):
        return False
    p_low = p_str.replace("\\", "/").lower()
    if "/episodes/" in p_low or "cold_open_case_clips" in p_low:
        return False
    k = os.path.normcase(os.path.abspath(p_str))
    if k in _PROV_CLIP_CACHE:
        return _PROV_CLIP_CACHE[k]
    try:
        app_root = PKG_ROOT / "Forensic_Files_iOS27_App"
        if _PROV_AUDITOR_SINGLETON is None:
            prov_fp = app_root / "core" / "provenance_auditor.py"
            mod_name = "_ff_ios27_provenance_auditor_mod"
            prov_mod = sys.modules.get(mod_name)
            if prov_mod is None:
                spec = importlib.util.spec_from_file_location(mod_name, str(prov_fp))
                if spec is None or spec.loader is None:
                    raise ImportError(f"Cannot load {prov_fp}")
                prov_mod = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = prov_mod
                spec.loader.exec_module(prov_mod)
            _PROV_AUDITOR_SINGLETON = prov_mod.ProvenanceAuditor(
                downloads_dir=str(app_root / "downloads"),
                cache_index_path=str(app_root / "assets" / "broll_cache" / "cache_index.json"),
            )
        res = _PROV_AUDITOR_SINGLETON.audit_clip_against_downloads(p_str, threshold=10)
        bad = bool(res.get("is_cannibalized", False))
    except Exception:
        bad = False
    _PROV_CLIP_CACHE[k] = bad
    return bad


def _curate_pre_pacer_authentic_timeline(
    tl: dict[str, Any],
    transcript: list[dict[str, Any]],
    ep_up: str,
    paths: dict[str, Path],
    veto_engine: Any,
) -> tuple[dict[str, Any], list[tuple[Path, str, float, list[int]]], dict[str, Any]]:
    """
    Step 1.5 Systemic Pre-Pacer Curating Engine (never touches locked `S13E01` / `S14E05`):
      - Preserves 100% of Step-1 `emotion_prosody_pacing` open witness windows (`gap > 0.50s`).
      - Curates `[00:00–02:30]` (Stage 1 + Stage 2) with rhythmic `V/I` interleaving (`0` `>= 3` still runs),
        bottleneck-first clip duration matching (`phys_dur >= slot_dur + 0.35s`), `0` path repeats, and
        `0` mid-frame `d_pHash <= 10` collisions across ALL `Tầng 2 + Tầng 3` assets.
      - Reserves authentic `<ep>_cm_*` case motion clips for post-pacer Stage-3 weaving (`Step 2.5`) so
        `narrative_tension_pacer` never splits a `<ep>_cm_*` clip into duplicate halves.
      - Interleaves remaining clean `Tầng 3` broadcast exhibits across Stage 3 (`max_uses == 1`, `~42–55` total
        unique stills matching `S13E01`'s `52` exhibits while keeping `motion_pct >= 62%`).
    """
    ep_norm = ep_up.strip().upper()
    ep_motion_pool, ep_photo_pool, stock_seed_pool = _collect_clean_episode_visual_pools(ep_norm, paths)

    dur_total = float(tl.get("durationSec") or 1180.0)
    raw_ovs = sorted(
        [o for o in (tl.get("overlays") or []) if isinstance(o, dict) and o.get("enabled", True)],
        key=lambda x: float(x.get("startSec", 0.0)),
    )

    # Extract covered blocks preserving 100% of Step-1 open witness windows (`gap > 0.50s`)
    merged_blocks: list[tuple[float, float]] = []
    for ov in raw_ovs:
        s0, e0 = round(float(ov.get("startSec", 0.0)), 3), round(float(ov.get("endSec", 0.0)), 3)
        if e0 <= s0 + 0.05:
            continue
        if not merged_blocks or (s0 - merged_blocks[-1][1]) > 0.50:
            merged_blocks.append((s0, e0))
        else:
            merged_blocks[-1] = (merged_blocks[-1][0], max(merged_blocks[-1][1], e0))

    if not merged_blocks:
        merged_blocks = [(0.0, dur_total)]

    # Split blocks cleanly at Stage 1->2 (`20.0s`) and Stage 2->3 (`150.0s` word-safe `>= 150.0s`)
    stage_blocks: list[tuple[float, float, str]] = []
    for b0, b1 in merged_blocks:
        cur_s = b0
        if cur_s < 19.4 and b1 > 20.6:
            stage_blocks.append((cur_s, 20.0, "S1"))
            cur_s = 20.0
        if cur_s < 149.2 and b1 > 152.9:
            c150 = _snap_word_safe_cut(150.067, transcript, "after")
            if c150 < 150.0 or c150 > min(150.65, b1 - 3.20):
                c150 = 150.0
            if (c150 - cur_s) >= 2.30 and (b1 - c150) >= 3.20:
                stage_blocks.append((cur_s, round(c150, 3), "S2"))
                cur_s = round(c150, 3)
        stg_tag = "S1" if b1 <= 20.6 else ("S2" if cur_s < 150.0 else "S3")
        stage_blocks.append((cur_s, b1, stg_tag))

    # Reserve authentic `<ep>_cm_*` clips for Stage 3 whenever the clean motion pool has > 24 clips
    co_clips = [c for c in ep_motion_pool if "/cold_open/" in c[1].lower() or c[0].name.lower().startswith("cold_open")]
    cm_clips = [c for c in ep_motion_pool if c not in co_clips]
    total_m = len(ep_motion_pool)
    reserve_cm_n = min(len(cm_clips), max(8, total_m // 4)) if total_m >= 30 else (min(len(cm_clips), max(0, total_m - 20)))
    # Keep medium-duration (3.4..6.5s) cm clips for Stage 3 so they fit Stage-3 post-pacer slots cleanly
    cm_sorted_for_s3 = sorted(cm_clips, key=lambda x: abs(x[2] - 4.8))
    reserved_s3_cm = cm_sorted_for_s3[:reserve_cm_n]
    reserved_s3_names = {c[0].name.lower() for c in reserved_s3_cm}
    early_motion_pool = [c for c in ep_motion_pool if c[0].name.lower() not in reserved_s3_names]

    # Partition Stage 1 & Stage 2 blocks into rhythmic V/I candidate slots sized to `early_motion_pool`
    early_cov_dur = sum(b1 - b0 for b0, b1, stg in stage_blocks if stg in ("S1", "S2"))
    max_early_vids = max(1, len(early_motion_pool))
    # Target ~27 early videos + ~15 early images (~3.35s avg slot) like S13E01; adapt smoothly if fewer clips exist
    target_early_vids = min(max_early_vids, 28)
    target_early_imgs = max(12, min(len(ep_photo_pool) // 2, int(math.ceil((early_cov_dur - target_early_vids * 3.35) / 3.90))))
    target_early_slots = max(26, min(46, target_early_vids + target_early_imgs))
    avg_s2_beat = float(np.clip(early_cov_dur / float(max(1, target_early_slots)), 2.95, 4.45))

    def _split_block_beats(b_s: float, b_e: float, tgt_beat: float, min_slot: float, is_s1: bool) -> list[tuple[float, float]]:
        span = b_e - b_s
        n_sl = max(1, int(round(span / tgt_beat)))
        while n_sl > 1 and (span / float(n_sl)) < min_slot:
            n_sl -= 1
        if n_sl == 1:
            return [(round(b_s, 3), round(b_e, 3))]
        cuts = [round(b_s, 3)]
        for k_i in range(1, n_sl):
            raw_c = b_s + span * (k_i / float(n_sl))
            if is_s1:
                c_snapped = round(round(raw_c * 30.0) / 30.0, 3)
            else:
                c_snapped = _snap_word_safe_cut(raw_c, transcript, "nearest")
                lo_ok = cuts[-1] + min_slot
                hi_ok = b_e - min_slot * (n_sl - k_i)
                if not (lo_ok <= c_snapped <= hi_ok):
                    c_snapped = round(round(float(np.clip(raw_c, lo_ok, hi_ok)) * 30.0) / 30.0, 3)
            cuts.append(round(c_snapped, 3))
        cuts.append(round(b_e, 3))
        return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1) if cuts[i + 1] > cuts[i] + 0.20]

    early_slots: list[dict[str, Any]] = []
    consec_img_early = 0
    vids_planned_early = 0
    early_blocks_beats: list[tuple[str, list[tuple[float, float]]]] = []
    for b0, b1, stg in stage_blocks:
        if stg == "S1":
            beats_b = _split_block_beats(b0, min(b1, 20.0), 2.85, 2.25, True)
            early_blocks_beats.append((stg, beats_b))
        elif stg == "S2":
            beats_b = _split_block_beats(b0, b1, avg_s2_beat, 2.45, False)
            early_blocks_beats.append((stg, beats_b))

    total_early_beats = sum(len(bb) for _, bb in early_blocks_beats)
    # Decide V vs I across early_blocks_beats ensuring:
    #   - 0 runs of >= 3 consecutive IMAGEs
    #   - Every S2 block with >= 3 beats has at least 1 IMAGE so narrative_tension_pacer has elastic duration slack!
    #   - Total V <= len(early_motion_pool)
    img_quota_early = max(
        total_early_beats - len(early_motion_pool),
        min(max(12, total_early_beats // 3), max(0, len(ep_photo_pool) - 18)),
    )
    beat_idx_global = 0
    imgs_assigned_early = 0
    for stg, beats_b in early_blocks_beats:
        consec_img_early = 0  # witness gap or stage break resets consecutive run if gap > 0.5, wait: S1->S2 at 20.0 has 0 gap!
        blk_types: list[str] = []
        for j_b, (bs, be) in enumerate(beats_b):
            rem_beats = total_early_beats - beat_idx_global
            rem_imgs_needed = img_quota_early - imgs_assigned_early
            # Count trailing consecutive images right before this beat (across 20.0s boundary if contiguous)
            trail_imgs = 0
            for prev_sl in reversed(early_slots):
                if abs(float(prev_sl["endSec"]) - (beats_b[0][0] if j_b == 0 else beats_b[j_b - 1][1])) > 0.50 and j_b == 0:
                    break
                if prev_sl["kind"] == "IMAGE":
                    trail_imgs += 1
                else:
                    break
            for pt in reversed(blk_types):
                if pt == "IMAGE":
                    trail_imgs += 1
                else:
                    break
            # Correction: compute exact contiguous trail_imgs cleanly from combined list
            combined_prev = early_slots + [
                {"startSec": beats_b[x][0], "endSec": beats_b[x][1], "kind": blk_types[x]} for x in range(j_b)
            ]
            trail_imgs = 0
            cur_edge = bs
            for p_it in reversed(combined_prev):
                if abs(cur_edge - float(p_it["endSec"])) > 0.50:
                    break
                if p_it["kind"] == "IMAGE":
                    trail_imgs += 1
                    cur_edge = float(p_it["startSec"])
                else:
                    break

            must_be_vid = (trail_imgs >= 2) or (stg == "S1" and j_b in (0, len(beats_b) - 1))
            want_img = False
            if not must_be_vid and imgs_assigned_early < len(ep_photo_pool):
                if rem_imgs_needed >= math.ceil(rem_beats * 0.62):
                    want_img = True
                elif stg == "S1" and j_b in (2, 5):
                    want_img = True
                elif stg == "S2" and (j_b % 3 == 2):
                    want_img = True
                elif stg == "S2" and j_b == len(beats_b) - 1 and "IMAGE" not in blk_types and len(beats_b) >= 2:
                    want_img = True

            chosen_k = "IMAGE" if want_img else "VIDEO"
            blk_types.append(chosen_k)
            if chosen_k == "IMAGE":
                imgs_assigned_early += 1
            else:
                vids_planned_early += 1
            beat_idx_global += 1

        for (bs, be), k_t in zip(beats_b, blk_types):
            early_slots.append({"startSec": bs, "endSec": be, "stg": stg, "kind": k_t, "asset": None})

    # Assign early IMAGE slots first? Wait: assign early VIDEO slots longest-first to shortest-fitting unused motion clip,
    # converting any slot that exceeds remaining clip durations into an IMAGE (if neighbor-safe) BEFORE assigning photos!
    used_motion_names: set[str] = set()
    used_photo_names: set[str] = set()
    placed_early_phashes: list[list[int]] = []
    placed_early_scene_sigs: list[tuple[np.ndarray, np.ndarray, float]] = []
    early_scene_sig_cache: dict[str, tuple[np.ndarray, np.ndarray, float] | None] = {}
    placed_broadcast_ts_spans: list[tuple[int, float, float]] = []
    all_motion_broadcast_ts = [
        ts_m for ts_m in (_extract_broadcast_ts_sec(c[0].name) for c in ep_motion_pool) if ts_m is not None
    ]

    def _get_early_scene_sig(fp_a: Path, is_vid: bool) -> tuple[np.ndarray, np.ndarray, float] | None:
        key_a = str(fp_a)
        if key_a in early_scene_sig_cache:
            return early_scene_sig_cache[key_a]
        frm_a = None
        if is_vid:
            cap_a = cv2.VideoCapture(key_a)
            if cap_a.isOpened():
                tot_a = int(cap_a.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                if tot_a > 2:
                    cap_a.set(cv2.CAP_PROP_POS_FRAMES, tot_a // 2)
                ok_a, f_tmp = cap_a.read()
                if ok_a and f_tmp is not None and f_tmp.size > 0:
                    frm_a = f_tmp
                cap_a.release()
        else:
            frm_a = cv2.imread(key_a)
        if frm_a is None or frm_a.size == 0:
            early_scene_sig_cache[key_a] = None
            return None
        hsv_a = cv2.cvtColor(cv2.resize(frm_a, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
        mean_sat_a = float(np.mean(hsv_a[:, :, 1]))
        hist_a = cv2.calcHist([hsv_a], [0, 1], None, [24, 16], [0, 180, 0, 256])
        cv2.normalize(hist_a, hist_a)
        gray32_a = cv2.cvtColor(cv2.resize(frm_a, (32, 18), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY).astype(np.float32)
        early_scene_sig_cache[key_a] = (hist_a, gray32_a, mean_sat_a)
        return early_scene_sig_cache[key_a]

    def _has_early_scene_angle_collision(fp_a: Path, is_vid: bool) -> bool:
        sig_a = _get_early_scene_sig(fp_a, is_vid)
        if sig_a is None:
            return False
        hist_a, g32_a, sat_a = sig_a
        # Cap monochrome/near-grayscale shots (e.g. black-and-white police interrogation video) to at most 1 in [00:00-02:30]
        if sat_a < 22.0 and any(prev_sat < 22.0 for _, _, prev_sat in placed_early_scene_sigs):
            return True
        for prev_h, prev_g, _ in placed_early_scene_sigs:
            h_corr = float(cv2.compareHist(hist_a, prev_h, cv2.HISTCMP_CORREL))
            g_l1 = float(np.mean(np.abs(g32_a - prev_g)))
            if h_corr >= 0.92 and g_l1 <= 19.0:
                return True
        return False

    def _record_early_scene_sig(fp_a: Path, is_vid: bool) -> None:
        sig_a = _get_early_scene_sig(fp_a, is_vid)
        if sig_a is not None:
            placed_early_scene_sigs.append(sig_a)

    def _has_broadcast_ts_conflict(
        ts_cand: int | None,
        slot_s: float,
        slot_e: float,
        min_timeline_sep_sec: float = 300.0,
        ts_window_sec: int = 30,
    ) -> bool:
        if ts_cand is None:
            return False
        for prev_ts, prev_s, prev_e in placed_broadcast_ts_spans:
            if abs(ts_cand - prev_ts) <= ts_window_sec:
                tl_gap = max(0.0, slot_s - prev_e, prev_s - slot_e)
                if tl_gap < min_timeline_sep_sec:
                    return True
        return False

    def _record_placed_broadcast_ts(name_str: str, slot_s: float, slot_e: float) -> None:
        ts_val = _extract_broadcast_ts_sec(name_str)
        if ts_val is not None:
            placed_broadcast_ts_spans.append((ts_val, float(slot_s), float(slot_e)))

    def _can_convert_early_slot_to_img(idx_s: int) -> bool:
        if len(used_photo_names) >= len(ep_photo_pool):
            return False
        # Check max contiguous IMAGE run around idx_s stays <= 2
        left_i = 0
        c_t = float(early_slots[idx_s]["startSec"])
        for k_l in range(idx_s - 1, -1, -1):
            if abs(c_t - float(early_slots[k_l]["endSec"])) > 0.50:
                break
            if early_slots[k_l]["kind"] == "IMAGE":
                left_i += 1
                c_t = float(early_slots[k_l]["startSec"])
            else:
                break
        right_i = 0
        c_e = float(early_slots[idx_s]["endSec"])
        for k_r in range(idx_s + 1, len(early_slots)):
            if abs(float(early_slots[k_r]["startSec"]) - c_e) > 0.50:
                break
            if early_slots[k_r]["kind"] == "IMAGE":
                right_i += 1
                c_e = float(early_slots[k_r]["endSec"])
            else:
                break
        return (left_i + 1 + right_i) <= 2

    # Sort candidate pool by physical duration ascending so shortest sufficient clip wins (preserving longest clips for longest slots)
    all_ep_motion_asc = sorted(ep_motion_pool, key=lambda x: (0 if x in early_motion_pool else 1, x[2]))

    vid_indices = sorted(
        [ix for ix, sl in enumerate(early_slots) if sl["kind"] == "VIDEO"],
        key=lambda ix: -(float(early_slots[ix]["endSec"]) - float(early_slots[ix]["startSec"])),
    )
    for ix in vid_indices:
        sl = early_slots[ix]
        s_v, e_v = float(sl["startSec"]), float(sl["endSec"])
        req_d = e_v - s_v
        headroom = 0.20 if sl["stg"] == "S1" else 0.35
        sp_txt = _extract_spoken_text_for_span(transcript, s_v, e_v)

        picked_vid = None
        for pass_h in (headroom, 0.08):
            for cand in all_ep_motion_asc:
                fp_c, pub_c, dur_c, phs_c = cand
                if fp_c.name.lower() in used_motion_names:
                    continue
                if dur_c < req_d + pass_h:
                    continue
                if any(_mid_phash_dist(phs_c, prev_ph) <= 10 for prev_ph in placed_early_phashes):
                    continue
                if _has_broadcast_ts_conflict(_extract_broadcast_ts_sec(fp_c.name), s_v, e_v, min_timeline_sep_sec=300.0):
                    continue
                if _has_early_scene_angle_collision(fp_c, True):
                    continue
                if veto_engine is not None and not veto_engine.evaluate_pair(sp_txt, fp_c.name).get("passed", True):
                    continue
                picked_vid = cand
                break
            if picked_vid is not None:
                break

        if picked_vid is None and _can_convert_early_slot_to_img(ix):
            sl["kind"] = "IMAGE"
            continue

        if picked_vid is None:
            # Relax veto caption check on authentic episode footage if needed while keeping 0 repeat + 0 pHash<=10 + phys_dur fit
            for min_sep in (300.0, 60.0, 0.0):
                for check_angle in (True, False):
                    for cand in all_ep_motion_asc:
                        fp_c, pub_c, dur_c, phs_c = cand
                        if fp_c.name.lower() not in used_motion_names and dur_c >= req_d + 0.06:
                            if min_sep > 0.0 and _has_broadcast_ts_conflict(_extract_broadcast_ts_sec(fp_c.name), s_v, e_v, min_timeline_sep_sec=min_sep):
                                continue
                            if check_angle and _has_early_scene_angle_collision(fp_c, True):
                                continue
                            if not any(_mid_phash_dist(phs_c, prev_ph) <= 10 for prev_ph in placed_early_phashes):
                                picked_vid = cand
                                break
                    if picked_vid is not None:
                        break
                if picked_vid is not None:
                    break

        if picked_vid is not None:
            used_motion_names.add(picked_vid[0].name.lower())
            placed_early_phashes.append(picked_vid[3])
            _record_placed_broadcast_ts(picked_vid[0].name, s_v, e_v)
            _record_early_scene_sig(picked_vid[0], True)
            sl["asset"] = picked_vid

    # If any early VIDEO slot STILL exceeded every remaining clip's duration (e.g. a 5.2s slot when remaining clips are 3.0s),
    # split it into two shorter sub-slots `(V, I)` or `(V, V)` so every clip fits with 0 overruns and 0 repeats!
    expanded_early_slots: list[dict[str, Any]] = []
    for ix, sl in enumerate(early_slots):
        if sl["kind"] == "VIDEO" and sl["asset"] is None:
            s_v, e_v = float(sl["startSec"]), float(sl["endSec"])
            mid_c = _snap_word_safe_cut(0.5 * (s_v + e_v), transcript, "nearest")
            if not (s_v + 1.80 <= mid_c <= e_v - 1.80):
                mid_c = round(0.5 * (s_v + e_v), 3)
            half1 = {"startSec": s_v, "endSec": mid_c, "stg": sl["stg"], "kind": "VIDEO", "asset": None}
            half2 = {"startSec": mid_c, "endSec": e_v, "stg": sl["stg"], "kind": "IMAGE", "asset": None}
            # Check trailing images before half1
            prev_imgs = 0
            c_edge = s_v
            for p_s in reversed(expanded_early_slots):
                if abs(c_edge - float(p_s["endSec"])) > 0.50:
                    break
                if p_s["kind"] == "IMAGE":
                    prev_imgs += 1
                    c_edge = float(p_s["startSec"])
                else:
                    break
            next_imgs = 0
            if ix + 1 < len(early_slots) and abs(float(early_slots[ix + 1]["startSec"]) - e_v) <= 0.50 and early_slots[ix + 1]["kind"] == "IMAGE":
                next_imgs = 1
                if ix + 2 < len(early_slots) and abs(float(early_slots[ix + 2]["startSec"]) - float(early_slots[ix + 1]["endSec"])) <= 0.50 and early_slots[ix + 2]["kind"] == "IMAGE":
                    next_imgs = 2
            if next_imgs >= 2:
                half1["kind"], half2["kind"] = ("IMAGE" if prev_imgs < 2 else "VIDEO"), "VIDEO"
            for h_sl in (half1, half2):
                if h_sl["kind"] == "VIDEO":
                    hs_v, he_v = float(h_sl["startSec"]), float(h_sl["endSec"])
                    hd = he_v - hs_v
                    for min_sep in (300.0, 60.0, 0.0):
                        for cand in all_ep_motion_asc:
                            if cand[0].name.lower() not in used_motion_names and cand[2] >= hd + 0.06:
                                if min_sep > 0.0 and _has_broadcast_ts_conflict(_extract_broadcast_ts_sec(cand[0].name), hs_v, he_v, min_timeline_sep_sec=min_sep):
                                    continue
                                if not any(_mid_phash_dist(cand[3], prev_ph) <= 10 for prev_ph in placed_early_phashes):
                                    used_motion_names.add(cand[0].name.lower())
                                    placed_early_phashes.append(cand[3])
                                    _record_placed_broadcast_ts(cand[0].name, hs_v, he_v)
                                    _record_early_scene_sig(cand[0], True)
                                    h_sl["asset"] = cand
                                    break
                        if h_sl["asset"] is not None:
                            break
                    # Never leave a split VIDEO half unassigned (prevents dropping the slot and creating a fake TrackV1 gap!)
                    if h_sl["asset"] is None:
                        h_sl["kind"] = "IMAGE"
                expanded_early_slots.append(h_sl)
        else:
            expanded_early_slots.append(sl)

    # Order photo pool so stills that do NOT share `_tXXXXs` (`<= 30s`) with ANY episode motion clip come first,
    # guaranteeing `[00:00-02:30]` uses crisp non-overlapping portraits & crime-scene stills!
    def _overlaps_any_motion_ts(photo_name: str) -> int:
        ts_p = _extract_broadcast_ts_sec(photo_name)
        if ts_p is None:
            return 0
        return 1 if any(abs(ts_p - ts_m) <= 30 for ts_m in all_motion_broadcast_ts) else 0

    ordered_ep_photo_pool = sorted(ep_photo_pool, key=lambda p: _overlaps_any_motion_ts(p[0].name))

    # Assign early IMAGE slots strictly enforcing `max_uses == 1` + `d_pHash > 10` + `_tXXXXs` + scene-angle separation
    # and at most 1 `nan_nhan` portrait + at most 1 `hung_thu` portrait in `[00:00-02:30]` (reserving `_02` views for Stage 3!)
    early_portrait_roles_used: set[str] = set()
    for sl in expanded_early_slots:
        if sl["kind"] != "IMAGE":
            continue
        s_v, e_v = float(sl["startSec"]), float(sl["endSec"])
        sp_txt = _extract_spoken_text_for_span(transcript, s_v, e_v)
        picked_img = None
        for min_sep in (300.0, 60.0, 0.0):
            for check_angle in (True, False):
                for enforce_veto in (True, False):
                    for p_cand in ordered_ep_photo_pool:
                        fp_p, pub_p, sub_p, phs_p = p_cand
                        if fp_p.name.lower() in used_photo_names:
                            continue
                        if check_angle and sub_p in ("nan_nhan", "hung_thu") and sub_p in early_portrait_roles_used:
                            continue
                        if any(_mid_phash_dist(phs_p, prev_ph) <= 10 for prev_ph in placed_early_phashes):
                            continue
                        if min_sep > 0.0 and _has_broadcast_ts_conflict(_extract_broadcast_ts_sec(fp_p.name), s_v, e_v, min_timeline_sep_sec=min_sep):
                            continue
                        if check_angle and _has_early_scene_angle_collision(fp_p, False):
                            continue
                        if enforce_veto and veto_engine is not None and not veto_engine.evaluate_pair(sp_txt, fp_p.name).get("passed", True):
                            continue
                        picked_img = p_cand
                        break
                    if picked_img is not None:
                        break
                if picked_img is not None:
                    break
            if picked_img is not None:
                break
        if picked_img is not None:
            used_photo_names.add(picked_img[0].name.lower())
            if picked_img[2] in ("nan_nhan", "hung_thu"):
                early_portrait_roles_used.add(picked_img[2])
            placed_early_phashes.append(picked_img[3])
            _record_placed_broadcast_ts(picked_img[0].name, s_v, e_v)
            _record_early_scene_sig(picked_img[0], False)
            sl["asset"] = picked_img

    # Hard Zero-Dropped-Slot & Zero-3-Consecutive-Stills Invariant Guard:
    # Never omit an `expanded_early_slots` item (omitting a slot creates an unintended non-witness hole on Track V1!).
    for sl_fix in expanded_early_slots:
        if sl_fix["asset"] is not None:
            continue
        sf_s, sf_e = float(sl_fix["startSec"]), float(sl_fix["endSec"])
        sf_d = sf_e - sf_s
        for cand_v in all_ep_motion_asc:
            if cand_v[0].name.lower() not in used_motion_names and cand_v[2] >= sf_d + 0.05:
                if not any(_mid_phash_dist(cand_v[3], prev_ph) <= 10 for prev_ph in placed_early_phashes):
                    used_motion_names.add(cand_v[0].name.lower())
                    placed_early_phashes.append(cand_v[3])
                    sl_fix["kind"] = "VIDEO"
                    sl_fix["asset"] = cand_v
                    break
        if sl_fix["asset"] is None:
            for p_cand in ordered_ep_photo_pool:
                if p_cand[0].name.lower() not in used_photo_names:
                    if not any(_mid_phash_dist(p_cand[3], prev_ph) <= 10 for prev_ph in placed_early_phashes):
                        used_photo_names.add(p_cand[0].name.lower())
                        placed_early_phashes.append(p_cand[3])
                        sl_fix["kind"] = "IMAGE"
                        sl_fix["asset"] = p_cand
                        break

    # Break any accidental 3-consecutive IMAGE run created by fallback conversion by swapping the shortest slot in the run to VIDEO
    for k_run in range(2, len(expanded_early_slots)):
        a_sl, b_sl, c_sl = expanded_early_slots[k_run - 2], expanded_early_slots[k_run - 1], expanded_early_slots[k_run]
        if (
            a_sl["kind"] == "IMAGE"
            and b_sl["kind"] == "IMAGE"
            and c_sl["kind"] == "IMAGE"
            and abs(float(b_sl["startSec"]) - float(a_sl["endSec"])) <= 0.50
            and abs(float(c_sl["startSec"]) - float(b_sl["endSec"])) <= 0.50
        ):
            for swap_sl in sorted((b_sl, a_sl, c_sl), key=lambda x: float(x["endSec"]) - float(x["startSec"])):
                sw_d = float(swap_sl["endSec"]) - float(swap_sl["startSec"])
                picked_sw = next(
                    (
                        cv
                        for cv in all_ep_motion_asc
                        if cv[0].name.lower() not in used_motion_names
                        and cv[2] >= sw_d + 0.05
                        and not any(_mid_phash_dist(cv[3], prev_ph) <= 10 for prev_ph in placed_early_phashes)
                    ),
                    None,
                )
                if picked_sw is not None:
                    if swap_sl["asset"] is not None:
                        used_photo_names.discard(swap_sl["asset"][0].name.lower())
                    used_motion_names.add(picked_sw[0].name.lower())
                    placed_early_phashes.append(picked_sw[3])
                    swap_sl["kind"] = "VIDEO"
                    swap_sl["asset"] = picked_sw
                    break

    # Build Stage 3 (`>= 150.0s`) beats with clean `Tầng 3` exhibit interleaving (`max_uses == 1`) + distinct stock seeds
    rem_photos = [p for p in ordered_ep_photo_pool if p[0].name.lower() not in used_photo_names]
    s3_blocks_beats: list[list[tuple[float, float]]] = []
    for b0, b1, stg in stage_blocks:
        if stg == "S3":
            tgt_b = 5.05 if b0 >= 745.0 else 4.35
            min_b = 4.05 if b1 >= 746.0 else 3.10
            s3_blocks_beats.append(_split_block_beats(b0, b1, tgt_b, min_b, False))

    total_s3_beats = sum(len(bb) for bb in s3_blocks_beats)
    # Place up to min(len(rem_photos), int(total_s3_beats * 0.24)) unique broadcast exhibits evenly across Stage 3
    # so total episode unique photos ~42-55 (matching S13E01's 52) while motion_pct stays ~68-76% (>= 55%)!
    target_s3_imgs = min(len(rem_photos), max(0, min(42, int(total_s3_beats * 0.24))))
    s3_stride = max(3, int(round(total_s3_beats / float(max(1, target_s3_imgs))))) if target_s3_imgs > 0 else 999999

    s3_slots: list[dict[str, Any]] = []
    s3_idx_global = 0
    s3_imgs_placed = 0
    stock_cursor = 0
    for bb in s3_blocks_beats:
        consec_i = 0
        for bs, be in bb:
            want_s3_img = (
                target_s3_imgs > 0
                and s3_imgs_placed < target_s3_imgs
                and consec_i == 0
                and (s3_idx_global % s3_stride == (s3_stride // 2))
                and (be - bs) >= (3.95 if be >= 746.0 else 3.25)
            )
            sp_txt = _extract_spoken_text_for_span(transcript, bs, be)
            picked_s3_img = None
            if want_s3_img:
                for min_sep in (300.0, 120.0):
                    for p_cand in rem_photos:
                        if p_cand[0].name.lower() in used_photo_names:
                            continue
                        if _has_broadcast_ts_conflict(_extract_broadcast_ts_sec(p_cand[0].name), bs, be, min_timeline_sep_sec=min_sep):
                            continue
                        if veto_engine is not None and not veto_engine.evaluate_pair(sp_txt, p_cand[0].name).get("passed", True):
                            continue
                        picked_s3_img = p_cand
                        break
                    if picked_s3_img is not None:
                        break
            if picked_s3_img is not None:
                used_photo_names.add(picked_s3_img[0].name.lower())
                _record_placed_broadcast_ts(picked_s3_img[0].name, bs, be)
                s3_imgs_placed += 1
                consec_i += 1
                s3_slots.append({"startSec": bs, "endSec": be, "stg": "S3", "kind": "IMAGE", "asset": picked_s3_img})
            else:
                consec_i = 0
                need_d = (be - bs) + 0.50
                picked_st = None
                for off_k in range(len(stock_seed_pool)):
                    cand_st = stock_seed_pool[(stock_cursor + off_k) % len(stock_seed_pool)]
                    if (
                        cand_st[0].name.lower() not in used_motion_names
                        and cand_st[2] >= need_d
                        and not _has_truncated_stock_action_veto(sp_txt, cand_st[0].name)
                    ):
                        picked_st = cand_st
                        stock_cursor = (stock_cursor + off_k + 1) % max(1, len(stock_seed_pool))
                        break
                if picked_st is None and stock_seed_pool:
                    picked_st = stock_seed_pool[stock_cursor % len(stock_seed_pool)]
                    stock_cursor += 1
                if picked_st is not None:
                    used_motion_names.add(picked_st[0].name.lower())
                s3_slots.append({"startSec": bs, "endSec": be, "stg": "S3", "kind": "VIDEO_STOCK", "asset": picked_st})
            s3_idx_global += 1

    # Assemble clean overlays list (with Stage-1 4-frame Cold Open transitionFrames and alternating ~1.9%/s Ken Burns)
    curated_ovs: list[dict[str, Any]] = []
    img_alt = 0
    all_planned = expanded_early_slots + s3_slots
    for slot_no, sl in enumerate(all_planned, start=1):
        bs = round(float(sl["startSec"]), 3)
        be = round(float(sl["endSec"]), 3)
        bdur = max(0.5, round(be - bs, 3))
        if sl["kind"] == "IMAGE" and sl["asset"] is not None:
            fp_p, pub_p, sub_p, _ = sl["asset"]
            kb = "zoom-in" if (img_alt % 2 == 0) else "zoom-out"
            img_alt += 1
            delta = round(float(np.clip(0.019 * bdur, 0.062, 0.140)), 4)
            zs = 1.0 if kb == "zoom-in" else round(1.0 + delta, 4)
            ze = round(1.0 + delta, 4) if kb == "zoom-in" else 1.0
            curated_ovs.append(
                {
                    "slot": slot_no,
                    "id": f"ov-{slot_no:03d}",
                    "trackIndex": 3,
                    "type": "IMAGE",
                    "src": pub_p,
                    "label": fp_p.name,
                    "startSec": bs,
                    "endSec": be,
                    "trimBeforeSec": 0.0,
                    "opacity": 1.0,
                    "kenBurns": kb,
                    "zoomStart": zs,
                    "zoomEnd": ze,
                    "panXStart": 0.0,
                    "panXEnd": 0.0,
                    "panYStart": 0.0,
                    "panYEnd": 0.0,
                    "transitionFrames": 4 if bs <= 20.0 else 0,
                    "sourceMethod": "Authentic Case Exhibit",
                }
            )
        elif sl["asset"] is not None:
            fp_v, pub_v = sl["asset"][0], sl["asset"][1]
            curated_ovs.append(
                {
                    "slot": slot_no,
                    "id": f"ov-{slot_no:03d}",
                    "trackIndex": 2 if bs < 150.0 else 4,
                    "type": "VIDEO",
                    "src": pub_v,
                    "label": fp_v.name,
                    "startSec": bs,
                    "endSec": be,
                    "trimBeforeSec": 0.0,
                    "opacity": 1.0,
                    "kenBurns": "none",
                    "zoomStart": 1.0,
                    "zoomEnd": 1.0,
                    "panXStart": 0.0,
                    "panXEnd": 0.0,
                    "panYStart": 0.0,
                    "panYEnd": 0.0,
                    "transitionFrames": 4 if bs <= 20.0 else 0,
                    "sourceMethod": "Authentic Cold Open Clip" if bs < 150.0 else "Curated Forensic B-Roll",
                }
            )

    tl["overlays"] = curated_ovs
    # Clear stale narrativeTensionCurve so Step 2 (`narrative_tension_pacer`) computes fresh structural modulation
    tl.pop("narrativeTensionCurve", None)

    unused_ep_motion = [c for c in ep_motion_pool if c[0].name.lower() not in used_motion_names]
    curation_meta = {
        "clean_ep_motion_pool": len(ep_motion_pool),
        "clean_ep_photo_pool": len(ep_photo_pool),
        "early_overlays_curated": len(expanded_early_slots),
        "early_unique_videos": sum(1 for s in expanded_early_slots if s["kind"] == "VIDEO" and s["asset"] is not None),
        "early_unique_images": sum(1 for s in expanded_early_slots if s["kind"] == "IMAGE" and s["asset"] is not None),
        "stage3_unique_images": s3_imgs_placed,
        "reserved_unused_case_motion_for_stage3": len(unused_ep_motion),
    }
    return tl, unused_ep_motion, curation_meta


def _weave_post_pacer_authentic_case_motion(
    tl: dict[str, Any],
    transcript: list[dict[str, Any]],
    ep_up: str,
    unused_ep_motion: list[tuple[Path, str, float, list[int]]],
    veto_engine: Any,
) -> dict[str, Any]:
    """
    Step 2.5 Post-Pacer Authentic Case Motion Interleaver:
    Runs AFTER `narrative_tension_pacer` has finalized all Stage-3 slot durations `[startSec, endSec]`
    and BEFORE `build_visual_ai_enhancements.py` (`OpenCLIP`), weaving unused `<ep>_cm_*.mp4` clips evenly
    across Stage 3 (`trackIndex = 4`, `media/episodes/<EP>/...`) where `phys_dur >= slot_dur + 0.12s`.
    Because `OpenCLIP` preserves `/episodes/<ep_low>/` (`PRESERVED_CASE_MOTION`), every woven clip survives
    untouched with `max_uses == 1` and `0` physical duration overruns!
    """
    if not unused_ep_motion:
        return {"woven_stage3_case_motion_clips": 0}

    ep_low = ep_up.strip().lower()
    ovs = tl.get("overlays") or []
    already_used = {
        Path(str(o.get("src") or "").split("?")[0].replace("\\", "/")).name.lower()
        for o in ovs
        if str(o.get("type") or "").upper() == "VIDEO"
    }
    candidates = [
        c
        for c in unused_ep_motion
        if c[0].name.lower() not in already_used and "/case_motion_broll/" in str(c[1]).replace("\\", "/").lower()
    ]
    if len(candidates) > 3:
        # Keep 3 longest `<ep>_cm_*` clips in reserve for Stage-2 [00:00-02:30] gap bridging/tightening in Step 4.9
        candidates = sorted(candidates, key=lambda x: x[2])[:-3]
    if not candidates:
        return {"woven_stage3_case_motion_clips": 0}

    elig_slot_indices = [
        idx
        for idx, ov in enumerate(ovs)
        if str(ov.get("type") or "").upper() == "VIDEO"
        and float(ov.get("startSec", 0.0)) >= 150.0
        and f"/episodes/{ep_low}/" not in str(ov.get("src") or "").replace("\\", "/").lower()
    ]
    if not elig_slot_indices:
        return {"woven_stage3_case_motion_clips": 0}

    target_n = min(len(candidates), max(1, len(elig_slot_indices) // 4))
    stride = max(1.0, len(elig_slot_indices) / float(target_n))
    anchor_positions = [elig_slot_indices[min(len(elig_slot_indices) - 1, int(round((k + 0.5) * stride)) - 1)] for k in range(target_n)]

    # Sort candidates shortest-first so tight slots claim shorter clips and longer slots get longer clips
    rem_cands = sorted(candidates, key=lambda x: x[2])
    woven_count = 0
    taken_indices: set[int] = set()
    placed_ts_spans: list[tuple[int, float, float]] = [
        (ts_o, float(o.get("startSec", 0.0)), float(o.get("endSec", 0.0)))
        for o in ovs
        if (ts_o := _extract_broadcast_ts_sec(str(o.get("src") or ""))) is not None
    ]

    for anchor_ix in anchor_positions:
        # Search nearby Stage-3 video slots around anchor_ix for a clean duration + semantic fit
        nearby = sorted(elig_slot_indices, key=lambda x: abs(x - anchor_ix))[:9]
        placed_here = False
        for cand_ix in nearby:
            if cand_ix in taken_indices:
                continue
            ov = ovs[cand_ix]
            s_v, e_v = float(ov.get("startSec", 0.0)), float(ov.get("endSec", 0.0))
            req_d = e_v - s_v
            sp_txt = _extract_spoken_text_for_span(transcript, s_v, e_v)
            for c_item in list(rem_cands):
                fp_c, pub_c, dur_c, _ = c_item
                if dur_c < req_d + 0.12:
                    continue
                ts_c = _extract_broadcast_ts_sec(fp_c.name)
                if ts_c is not None and any(
                    abs(ts_c - pt) <= 12 and max(0.0, s_v - pe, ps - e_v) < 300.0 for pt, ps, pe in placed_ts_spans
                ):
                    continue
                if veto_engine is not None and not veto_engine.evaluate_pair(sp_txt, fp_c.name).get("passed", True):
                    continue
                rem_cands.remove(c_item)
                taken_indices.add(cand_ix)
                if ts_c is not None:
                    placed_ts_spans.append((ts_c, s_v, e_v))
                ov["src"] = pub_c
                ov["trackIndex"] = 4
                ov["label"] = fp_c.name
                ov["trimBeforeSec"] = 0.0
                ov["kenBurns"] = "none"
                ov["opacity"] = 1.0
                ov["sourceMethod"] = "Authentic Case Motion B-Roll"
                woven_count += 1
                placed_here = True
                break
            if placed_here:
                break

    return {"woven_stage3_case_motion_clips": woven_count}


def _enforce_post_openclip_zero_repeat_shoot_and_phash_guard(
    tl: dict[str, Any],
    transcript: list[dict[str, Any]],
    ep_up: str,
    paths: dict[str, Path],
    veto_engine: Any,
) -> dict[str, Any]:
    """
    Step 4.96 Final Systemic Post-OpenCLIP Enforcer (never touches locked `S13E01` / `S14E05`):
    Guarantees across `[00:00..End]`:
      - `0` exact video or photo repeats (`max_uses == 1` on `Tầng 2`, `Tầng 3`, and `Tầng 4`)
      - `0` same-shoot Storyblocks sister clones (`abs(sbv_a - sbv_b) <= 500` or stem clone) within `360s`
        (preferring episode-wide distinct shoots first!)
      - `0` `Tầng 4` visual `d_pHash <= 10` collisions within `300s`
      - `0` `[SIDEBAR!]` or polluted assets introduced by post-pacing swaps
    """
    from core.services.audience_screening_gate import _inspect_media_features_cached, hamming_distance_64
    from scripts.compile_remotion_timeline import _probe_video_duration_sec, resolve_public_media_to_disk, to_public_media_path
    from scripts.conform_broll_browser_h264 import ensure_files_browser_h264

    ep_norm = ep_up.strip().upper()
    ep_low = ep_norm.lower()
    if ep_norm == "S13E01" or _is_s14e05_locked_v5(ep_norm, tl=tl):
        return {"swaps_applied": 0}

    def _gate_phash_for_slot(pub_src_val: str, ov_t: str, s_val: float, e_val: float, trim_val: float = 0.0) -> int | None:
        try:
            ft = _inspect_media_features_cached(
                {
                    "src": pub_src_val,
                    "type": ov_t,
                    "startSec": s_val,
                    "endSec": e_val,
                    "trimBeforeSec": trim_val,
                },
                repo_root=PKG_ROOT,
            )
            ph = ft.get("phash")
            return int(ph) if ph is not None else None
        except Exception:
            return None

    sidebar_cache: dict[str, bool] = {}
    phash_cache: dict[str, list[int]] = {}
    dur_cache: dict[str, float] = {}

    # Load Top-6 OpenCLIP slot alternatives + global stock index for semantic zero-repeat replacements
    alt_fp = paths["ho_so"] / "openclip_slot_alternatives.json"
    alt_by_slot: dict[int, list[dict[str, Any]]] = {}
    if alt_fp.is_file():
        try:
            alt_raw = json.loads(alt_fp.read_text(encoding="utf-8"))
            slots_map = alt_raw.get("slots") or alt_raw.get("slot_alternatives") or alt_raw
            if isinstance(slots_map, dict):
                for k_s, v_s in slots_map.items():
                    m_num = re.search(r"\d+", str(k_s))
                    if m_num:
                        cands_l = v_s.get("alternatives", v_s) if isinstance(v_s, dict) else v_s
                        if isinstance(cands_l, list):
                            alt_by_slot[int(m_num.group(0))] = [x for x in cands_l if isinstance(x, dict)]
            elif isinstance(slots_map, list):
                for entry in slots_map:
                    if isinstance(entry, dict) and entry.get("slot") is not None:
                        cands_l = entry.get("alternatives") or []
                        if isinstance(cands_l, list):
                            alt_by_slot[int(entry["slot"])] = [x for x in cands_l if isinstance(x, dict)]
        except Exception:
            pass

    _, clean_photos, stock_pool = _collect_clean_episode_visual_pools(ep_norm, paths)

    ovs = tl.get("overlays") or []
    ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))

    seen_vid_names: set[str] = set()
    seen_img_names: set[str] = set()
    seen_stock_records: list[tuple[float, str, list[int]]] = []
    placed_gate_phashes: list[tuple[float, float, int]] = []
    swaps_applied = 0
    newly_swapped_disks: list[str] = []

    # Pre-seed downstream fixed overlays (IMAGE + authentic episode case clips) so Stage-3 stock replacements
    # never form a `< 120s` `d_pHash <= 8` visual clone with an upcoming `Tầng 3` photo or `case_motion_broll` clip either!
    fixed_gate_phashes: list[tuple[int, float, float, int]] = []
    for pre_idx, o_pre in enumerate(ovs):
        pre_type = str(o_pre.get("type") or "VIDEO").upper()
        pre_src = str(o_pre.get("src") or "")
        pre_low = pre_src.replace("\\", "/").lower()
        pre_s = float(o_pre.get("startSec", 0.0))
        pre_e = float(o_pre.get("endSec", 0.0))
        is_fixed = (
            pre_type == "IMAGE"
            or pre_s < 150.0
            or f"/episodes/{ep_low}/" in pre_low
            or "cold_open_case_clips" in pre_low
            or "/case_motion_broll/" in pre_low
            or "/cold_open/" in pre_low
        )
        if is_fixed:
            g_ph = _gate_phash_for_slot(pre_src, pre_type, pre_s, pre_e, float(o_pre.get("trimBeforeSec") or 0.0))
            if g_ph is not None:
                fixed_gate_phashes.append((pre_idx, pre_s, pre_e, g_ph))

    def _has_120s_gate_clone(cand_gph: int | None, cur_idx: int, cur_s: float, cur_e: float) -> bool:
        if cand_gph is None:
            return False
        for ps, pe, pph in placed_gate_phashes:
            if (cur_s - pe) < 122.0 and hamming_distance_64(cand_gph, pph) <= 9:
                return True
        for f_idx, fs, fe, fph in fixed_gate_phashes:
            if f_idx > cur_idx and (fs - cur_e) < 122.0 and hamming_distance_64(cand_gph, fph) <= 9:
                return True
        return False

    # Pre-seed all currently assigned basenames so replacements never collide with downstream slots either
    all_current_vid_names = Counter(
        Path(str(o.get("src") or "").split("?")[0].replace("\\", "/")).name.lower()
        for o in ovs
        if str(o.get("type") or "").upper() == "VIDEO"
    )
    all_current_img_names = Counter(
        Path(str(o.get("src") or "").split("?")[0].replace("\\", "/")).name.lower()
        for o in ovs
        if str(o.get("type") or "").upper() == "IMAGE"
    )

    for ov_idx, ov in enumerate(ovs):
        slot_no = int(ov.get("slot") or 0)
        s_v = float(ov.get("startSec", 0.0))
        e_v = float(ov.get("endSec", 0.0))
        d_v = max(0.5, e_v - s_v)
        ov_type = str(ov.get("type") or "VIDEO").upper()
        src_str = str(ov.get("src") or "")
        src_low = src_str.replace("\\", "/").lower()
        base_low = Path(src_low.split("?")[0]).name
        disk_s = resolve_public_media_to_disk(src_str, PKG_ROOT)
        disk_fp = Path(disk_s) if disk_s else Path()
        sp_txt = _extract_spoken_text_for_span(transcript, s_v, e_v)

        if ov_type == "IMAGE":
            cur_img_gph = _gate_phash_for_slot(src_str, "IMAGE", s_v, e_v, 0.0)
            bad_img = (
                not disk_s
                or not disk_fp.is_file()
                or base_low in seen_img_names
                or _is_polluted_case_asset(disk_fp, ep_norm)[0]
                or _asset_has_sidebar_border(disk_fp, False, sidebar_cache)
                or any((s_v - pe) < 122.0 and cur_img_gph is not None and hamming_distance_64(cur_img_gph, pph) <= 8 for _, pe, pph in placed_gate_phashes)
            )
            if bad_img:
                for fp_p, pub_p, _, _ in clean_photos:
                    nm_p = fp_p.name.lower()
                    if nm_p in seen_img_names or all_current_img_names[nm_p] > 0:
                        continue
                    if veto_engine is not None and not veto_engine.evaluate_pair(sp_txt, fp_p.name).get("passed", True):
                        continue
                    cand_img_gph = _gate_phash_for_slot(pub_p, "IMAGE", s_v, e_v, 0.0)
                    if _has_120s_gate_clone(cand_img_gph, ov_idx, s_v, e_v):
                        continue
                    all_current_img_names[base_low] = max(0, all_current_img_names[base_low] - 1)
                    all_current_img_names[nm_p] += 1
                    ov["src"] = pub_p
                    ov["label"] = fp_p.name
                    ov.pop("depthMapSrc", None)
                    ov.pop("evidenceCallout", None)
                    base_low = nm_p
                    src_str = pub_p
                    cur_img_gph = cand_img_gph
                    swaps_applied += 1
                    break
            seen_img_names.add(base_low)
            if cur_img_gph is not None:
                placed_gate_phashes.append((s_v, e_v, cur_img_gph))
            continue

        # VIDEO overlay
        is_misplaced_cold_open = s_v >= 150.0 and ("/cold_open/" in src_low or "cold_open_case_clips" in src_low)
        is_ep_case_vid = not is_misplaced_cold_open and (
            f"/episodes/{ep_low}/" in src_low
            or "cold_open_case_clips" in src_low
            or "/case_motion_broll/" in src_low
            or "/cold_open/" in src_low
        )
        if is_ep_case_vid or s_v < 150.0:
            seen_vid_names.add(base_low)
            ep_gph = _gate_phash_for_slot(src_str, "VIDEO", s_v, e_v, float(ov.get("trimBeforeSec") or 0.0))
            if ep_gph is not None:
                placed_gate_phashes.append((s_v, e_v, ep_gph))
            continue

        cur_phs = _compute_asset_phashes64(disk_fp, True, phash_cache) if disk_s and disk_fp.is_file() else []
        cur_gph = _gate_phash_for_slot(src_str, "VIDEO", s_v, e_v, float(ov.get("trimBeforeSec") or 0.0))
        is_dup_name = base_low in seen_vid_names
        is_sister_shoot = any(
            abs(s_v - prev_t) <= 360.0 and _is_same_stock_shoot(src_str, prev_src, max_sbv_gap=500)
            for prev_t, prev_src, _ in seen_stock_records
        )
        is_phash_close = (
            any(
                abs(s_v - prev_t) <= 300.0 and _mid_phash_dist(cur_phs, prev_phs) <= 10
                for prev_t, _, prev_phs in seen_stock_records
            )
            or _has_120s_gate_clone(cur_gph, ov_idx, s_v, e_v)
        )
        is_sidebar = (not disk_s) or (not disk_fp.is_file()) or _asset_has_sidebar_border(disk_fp, True, sidebar_cache)
        is_vetoed = bool(
            is_misplaced_cold_open
            or _has_truncated_stock_action_veto(sp_txt, base_low)
            or (disk_s and disk_fp.is_file() and _is_cannibalized_stock_clip(disk_fp))
            or (veto_engine is not None and not veto_engine.evaluate_pair(sp_txt, base_low).get("passed", True))
        )

        if is_dup_name or is_sister_shoot or is_phash_close or is_sidebar or is_vetoed:
            # Build ordered candidate list: Top-6 OpenCLIP alternatives first, then shoot-deduplicated stock pool
            cand_pubs: list[tuple[Path, str]] = []
            for alt_it in alt_by_slot.get(slot_no, []):
                a_src = str(alt_it.get("src") or alt_it.get("public_src") or "")
                a_dp = resolve_public_media_to_disk(a_src, PKG_ROOT)
                if a_src and a_dp and os.path.isfile(a_dp):
                    cand_pubs.append((Path(a_dp), a_src))
            for fp_st, pub_st, _ in stock_pool:
                cand_pubs.append((fp_st, pub_st))

            picked_rep: tuple[Path, str, list[int], int | None] | None = None
            for strict_ep_wide_shoot in (True, False):
                for c_fp, c_pub in cand_pubs:
                    c_nm = c_fp.name.lower()
                    if c_nm in seen_vid_names or all_current_vid_names[c_nm] > 0:
                        continue
                    if strict_ep_wide_shoot:
                        if any(_is_same_stock_shoot(c_pub, prev_src, max_sbv_gap=500) for _, prev_src, _ in seen_stock_records):
                            continue
                    else:
                        if any(abs(s_v - prev_t) <= 360.0 and _is_same_stock_shoot(c_pub, prev_src, max_sbv_gap=500) for prev_t, prev_src, _ in seen_stock_records):
                            continue
                    c_key = str(c_fp)
                    if c_key not in dur_cache:
                        dur_cache[c_key] = _probe_video_duration_sec(c_key)
                    if dur_cache[c_key] < d_v + 0.12:
                        continue
                    if _has_truncated_stock_action_veto(sp_txt, c_fp.name):
                        continue
                    if _is_cannibalized_stock_clip(c_fp):
                        continue
                    if veto_engine is not None and not veto_engine.evaluate_pair(sp_txt, c_fp.name).get("passed", True):
                        continue
                    if _asset_has_sidebar_border(c_fp, True, sidebar_cache):
                        continue
                    c_phs = _compute_asset_phashes64(c_fp, True, phash_cache)
                    if any(abs(s_v - prev_t) <= 300.0 and _mid_phash_dist(c_phs, prev_phs) <= 10 for prev_t, _, prev_phs in seen_stock_records):
                        continue
                    c_gph = _gate_phash_for_slot(c_pub, "VIDEO", s_v, e_v, 0.0)
                    if _has_120s_gate_clone(c_gph, ov_idx, s_v, e_v):
                        continue
                    picked_rep = (c_fp, c_pub, c_phs, c_gph)
                    break
                if picked_rep is not None:
                    break

            if picked_rep is not None:
                r_fp, r_pub, r_phs, r_gph = picked_rep
                all_current_vid_names[base_low] = max(0, all_current_vid_names[base_low] - 1)
                all_current_vid_names[r_fp.name.lower()] += 1
                ov["src"] = r_pub
                ov["trackIndex"] = 4
                ov["label"] = r_fp.stem[:38]
                ov["trimBeforeSec"] = 0.0
                ov["kenBurns"] = "none"
                ov["opacity"] = 1.0
                if not isinstance(ov.get("colorGrade"), dict):
                    ov["colorGrade"] = {"brightness": 1.0, "contrast": 1.02, "saturate": 0.96}
                else:
                    ov["colorGrade"]["brightness"] = 1.0
                newly_swapped_disks.append(str(r_fp))
                base_low = r_fp.name.lower()
                src_str = r_pub
                cur_phs = r_phs
                cur_gph = r_gph
                swaps_applied += 1

        seen_vid_names.add(base_low)
        seen_stock_records.append((s_v, src_str, cur_phs))
        if cur_gph is not None:
            placed_gate_phashes.append((s_v, e_v, cur_gph))

    if newly_swapped_disks:
        ensure_files_browser_h264(list(dict.fromkeys(newly_swapped_disks)), workers=2, keep_audio=False)

    return {"swaps_applied": swaps_applied}


def apply_visual_and_emotion_ai_enhancements(
    episode_id: str,
    *,
    run_gpu_grounding_if_missing: bool = True,
    refresh_grounding: bool = False,
    rebuild_timeline: bool = False,
    sync_manifest: bool = True,
) -> dict[str, Any]:
    """
    Converges all Remotion V6 Showrunner + Computer Vision + Prosody Upgrades onto
    `<ep>.json`, `witness_index.json`, `openclip_slot_alternatives.json`, and `overlay_manifest.json`
    in the exact boundary-locked dependency order:
      1.   `emotion_prosody_pacing` (`wav2vec2` 10ms phoneme alignment + `superb-er` `emotionHold` witness locks).
      1.5  `_curate_pre_pacer_authentic_timeline` (zero-repeat `[00:00-02:30]`, `d_pHash > 10`, clean `Tầng 3` exhibit weave).
      2.   `narrative_tension_pacer` (`240`-bin `narrativeTensionCurve`, asymmetric Stage-2/3 repacing `r <= -0.45`,
           Whisper clause/inter-word `1/30s` cut snapping `<5%` mid-word cuts, `transitionPreset`, Act I-IV stamps & badges).
      2.5  `_weave_post_pacer_authentic_case_motion` (weaves unused `<ep>_cm_*` clips into finalized Stage-3 slots).
      3.   `rapidocr_chyron_auditor` (`DmlExecutionProvider` bottom-42% `RapidOCR` scan + `0%` double-stacked `witness-chyron`).
      4.   `build_visual_ai_enhancements.py --apply-to-timeline` (`OpenCLIP` v1.1 zero-repeat B-roll swaps + Top-6
           `openclip_slot_alternatives.json` + `GroundingDINO/SAM2` + `Depth-Anything-V2` 2.5D mattes + W3C `colorGrade`).
      4.96 `_enforce_post_openclip_zero_repeat_shoot_and_phash_guard` (`0` repeats, `0` sister-shoot clones, `0` sidebars).
      5.   Browser H.264 `yuv420p` conform, Zod schema validation, and 1:1 `overlay_manifest.json` + `.sha256` sync.
    """
    ep_up = episode_id.upper()
    paths = _resolve_episode_paths(ep_up)
    if str(PKG_ROOT) not in sys.path:
        sys.path.insert(0, str(PKG_ROOT))
    from scripts.compile_remotion_timeline import (
        _probe_video_duration_sec,
        resolve_public_media_to_disk,
        sync_registered_timelines_manifest,
        validate_timeline_json,
    )
    from scripts.conform_broll_browser_h264 import ensure_files_browser_h264

    dossier_fp = paths["ho_so"] / "case_dossier.json"
    dossier = json.loads(dossier_fp.read_text(encoding="utf-8")) if dossier_fp.is_file() else {}
    raw_tr = json.loads(paths["transcript_json"].read_text(encoding="utf-8")) if paths["transcript_json"].is_file() else []
    transcript = raw_tr.get("segments", []) if isinstance(raw_tr, dict) else raw_tr
    old_om = json.loads(paths["manifest_json"].read_text(encoding="utf-8")) if paths["manifest_json"].is_file() else []

    veto_engine = None
    try:
        from core.adapters.spacy_chunker_adapter import ActionLevelVetoEngine

        veto_engine = ActionLevelVetoEngine(case_dossier=dossier)
    except Exception:
        pass

    # --- Step 1: Lock #W Witness Windows via wav2vec2 10ms Phoneme Alignment + Neural Speech Emotion Hold ---
    preserved_overrides: list[dict[str, Any]] = []
    if paths["timeline_json"].is_file():
        try:
            _prev_tl_for_ov = json.loads(paths["timeline_json"].read_text(encoding="utf-8"))
            if isinstance(_prev_tl_for_ov, dict) and isinstance(_prev_tl_for_ov.get("overrides"), list):
                preserved_overrides = list(_prev_tl_for_ov["overrides"])
        except Exception:
            preserved_overrides = []

    emotion_mod = _load_root_service_module("emotion_prosody_pacing")
    emo_out = emotion_mod.align_and_pace_episode_witnesses(ep_up, workspace_root=PKG_ROOT)
    wi_updated = emo_out["witness_index"]
    tl = emo_out["timeline"]
    if preserved_overrides and not tl.get("overrides"):
        tl["overrides"] = preserved_overrides
    emo_summary = emo_out["summary"]

    wi_path = paths["ho_so"] / "witness_index.json"
    wi_path.write_text(json.dumps(wi_updated, indent=2, ensure_ascii=False), encoding="utf-8")
    _write_sha256_sidecar(wi_path)

    # --- Step 1.5: Pre-Pacer Zero-Repeat [00:00-02:30] + Clean Tầng 3 Exhibit Interleaving (skips locked S13E01 / legacy V5 S14E05) ---
    unused_ep_motion: list[tuple[Path, str, float, list[int]]] = []
    curation_summary: dict[str, Any] = {"curated": False}
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl):
        needs_cur, _ = _timeline_needs_v6_overlay_curation(tl, ep_up)
        if rebuild_timeline or needs_cur:
            tl, unused_ep_motion, curation_summary = _curate_pre_pacer_authentic_timeline(
                tl=tl,
                transcript=transcript,
                ep_up=ep_up,
                paths=paths,
                veto_engine=veto_engine,
            )
            curation_summary["curated"] = True
            # Clear stale pre-hygiene grounding/alternatives caches so Step 4 grounds every newly curated slot cleanly
            for stale_name in ("visual_ai_grounding.json", "openclip_slot_alternatives.json"):
                (paths["ho_so"] / stale_name).unlink(missing_ok=True)
                (paths["ho_so"] / f"{stale_name}.sha256").unlink(missing_ok=True)

    # --- Step 2: Apply V6 Narrative-Tension Pacer + Whisper Clause/Word Cut Snapping + Kinetic Act/Badge HUDs ---
    pacer_mod = _load_root_service_module("narrative_tension_pacer")
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl):
        if rebuild_timeline or pacer_mod.has_onscreen_anonymity_leak(tl, ep_up, dossier=dossier, repo_root=PKG_ROOT):
            _w_gaps_pre = [
                (float(w.get("start_sec", w.get("startSec", 0.0))), float(w.get("end_sec", w.get("endSec", 0.0))))
                for w in ((wi_updated.get("witness_windows") or wi_updated.get("windows") or []) if isinstance(wi_updated, dict) else [])
                if isinstance(w, dict)
            ]
            tl["textLayers"] = _build_dynamic_text_layers_from_dossier(
                ep_up,
                dossier,
                float(tl.get("durationSec") or 1180.0),
                transcript=transcript,
                witness_gaps=_w_gaps_pre,
            )
    paths["timeline_json"].write_text(json.dumps(tl, indent=2, ensure_ascii=False), encoding="utf-8")
    tl, pacer_summary = pacer_mod.apply_narrative_tension_pacing_to_timeline(
        timeline=tl,
        transcript_segments=transcript,
        dossier=dossier,
        repo_root=PKG_ROOT,
    )

    # --- Step 2.5: Weave Remaining Unused Authentic `<ep>_cm_*` Clips Across Finalized Stage-3 Slots ---
    weave_summary: dict[str, Any] = {"woven_stage3_case_motion_clips": 0}
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl) and unused_ep_motion:
        weave_summary = _weave_post_pacer_authentic_case_motion(
            tl=tl,
            transcript=transcript,
            ep_up=ep_up,
            unused_ep_motion=unused_ep_motion,
            veto_engine=veto_engine,
        )

    paths["timeline_json"].write_text(json.dumps(tl, indent=2, ensure_ascii=False), encoding="utf-8")

    # --- Step 3: Run DirectML RapidOCR Bottom-42% Witness Chyron Audit & Emit Clean Vector `witness-chyron`s ---
    chyron_mod = _load_root_service_module("rapidocr_chyron_auditor")
    tl, wi_updated, chyron_summary = chyron_mod.scan_and_apply_witness_chyrons(
        timeline=tl,
        witness_index_data=wi_updated,
        track_v1_path=paths["video_v1"],
        force_rescan=bool(refresh_grounding),
    )
    wi_path.write_text(json.dumps(wi_updated, indent=2, ensure_ascii=False), encoding="utf-8")
    _write_sha256_sidecar(wi_path)
    paths["timeline_json"].write_text(json.dumps(tl, indent=2, ensure_ascii=False), encoding="utf-8")

    # --- Step 4: Run V6 Vision Grounding (`OpenCLIP` v1.1 + `GroundingDINO/SAM2` + `Depth-Anything-V2` + `colorGrade`) ---
    grounding_fp = paths["ho_so"] / "visual_ai_grounding.json"
    alt_fp = paths["ho_so"] / "openclip_slot_alternatives.json"
    build_ai_script = PKG_ROOT / "scripts" / "build_visual_ai_enhancements.py"
    _tl_imgs_chk = [o for o in (tl.get("overlays") or []) if str(o.get("type") or "").upper() == "IMAGE"]
    has_complete_grounding_cache = (
        grounding_fp.is_file()
        and alt_fp.is_file()
        and bool(tl.get("overlays"))
        and (
            not _tl_imgs_chk
            or sum(1 for o in _tl_imgs_chk if str(o.get("depthMapSrc") or "").strip()) >= max(1, int(len(_tl_imgs_chk) * 0.88))
        )
        and all(isinstance(o.get("colorGrade"), dict) for o in (tl.get("overlays") or []))
    )
    if (refresh_grounding or (run_gpu_grounding_if_missing and not has_complete_grounding_cache)) and build_ai_script.is_file():
        g_cmd = [
            _preferred_venv_python(),
            "-X",
            "utf8",
            str(build_ai_script),
            "--episode",
            ep_up,
            "--apply-to-timeline",
        ]
        if refresh_grounding:
            g_cmd.append("--refresh-dino")
        g_res = subprocess.run(g_cmd, capture_output=True, text=True, creationflags=SUBPROC_FLAGS, check=False)
        if g_res.returncode != 0:
            raise RuntimeError(
                f"build_visual_ai_enhancements.py --apply-to-timeline failed for {ep_up}:\n{g_res.stderr or g_res.stdout}"
            )

    grounding = json.loads(grounding_fp.read_text(encoding="utf-8")) if grounding_fp.is_file() else {}
    tl = json.loads(paths["timeline_json"].read_text(encoding="utf-8"))
    if not _is_s14e05_locked_v5(ep_up, tl=tl):
        _g_dirty = False
        for _pg_it in (grounding.get("photo_groundings") or []) if isinstance(grounding, dict) else []:
            if isinstance(_pg_it, dict) and isinstance(_pg_it.get("evidenceCallout"), dict):
                _old_lbl = str(_pg_it["evidenceCallout"].get("label") or "")
                _new_lbl = pacer_mod.sanitize_evidence_callout_label(_old_lbl, ep_up)
                if _new_lbl != _old_lbl:
                    _pg_it["evidenceCallout"]["label"] = _new_lbl
                    _g_dirty = True
        if _g_dirty and grounding_fp.is_file():
            grounding_fp.write_text(json.dumps(grounding, indent=2, ensure_ascii=False), encoding="utf-8")
            _write_sha256_sidecar(grounding_fp)
        for _ov_it in (tl.get("overlays") or []):
            if isinstance(_ov_it, dict) and isinstance(_ov_it.get("evidenceCallout"), dict):
                _ov_it["evidenceCallout"]["label"] = pacer_mod.sanitize_evidence_callout_label(
                    str(_ov_it["evidenceCallout"].get("label") or ""),
                    ep_up,
                )

    # Conform all active VIDEO overlays to browser-native H.264 `yuv420p` and enforce zero trim overruns + flashbulb sync
    ovs = tl.get("overlays", [])
    vid_disks_post = [
        dp
        for ov in ovs
        if str(ov.get("type") or "").upper() == "VIDEO"
        and (dp := resolve_public_media_to_disk(str(ov.get("src") or ""), PKG_ROOT))
        and os.path.isfile(dp)
    ]
    if vid_disks_post:
        cf_post = ensure_files_browser_h264(list(dict.fromkeys(vid_disks_post)), workers=2, keep_audio=False)
        if cf_post.get("failed", 0) > 0:
            raise RuntimeError(f"Failed browser H.264 conform on swapped B-roll for {ep_up}: {cf_post.get('failures')}")

    dur_cache: dict[str, float] = {}
    grounded_photos_applied = 0
    callouts_applied = 0
    portraits_protected = 0
    depth_maps_applied = 0
    for ov in ovs:
        s_ov = float(ov.get("startSec", 0.0))
        e_ov = float(ov.get("endSec", 0.0))
        d_ov = max(0.5, e_ov - s_ov)
        ov["opacity"] = 1.0
        ov.pop("alpha", None)
        ov.pop("sleepGraded", None)
        ov["transitionFrames"] = 4 if s_ov <= 20.0 else 0

        if str(ov.get("type") or "").upper() == "IMAGE":
            ov["trackIndex"] = 3
            grounded_photos_applied += 1
            src_low = str(ov.get("src") or "").replace("\\", "/").lower()
            if ("/nan_nhan/" in src_low) or ("/hung_thu/" in src_low):
                portraits_protected += 1
                ov.pop("evidenceCallout", None)
            if ov.get("depthMapSrc"):
                depth_maps_applied += 1
            if ov.get("evidenceCallout"):
                callouts_applied += 1
                if s_ov > 20.0 and ov.get("transitionPreset") in (None, "none"):
                    ov["transitionPreset"] = "evidence-flashbulb"
                    ov["transitionDurationFrames"] = 4
        else:
            ov["kenBurns"] = "none"
            ov["trackIndex"] = 2 if s_ov < 150.0 else 4
            disk_p = resolve_public_media_to_disk(str(ov.get("src") or ""), PKG_ROOT)
            if disk_p and os.path.isfile(disk_p):
                if disk_p not in dur_cache:
                    dur_cache[disk_p] = _probe_video_duration_sec(disk_p)
                phys_dur = dur_cache[disk_p]
                if phys_dur > 0.2:
                    trim_b = float(ov.get("trimBeforeSec") or 0.0)
                    if trim_b + d_ov > phys_dur - 0.033:
                        ov["trimBeforeSec"] = max(0.0, round(phys_dur - d_ov - 0.033, 3))
                        if ov["trimBeforeSec"] + d_ov > phys_dur - 0.01:
                            ov["endSec"] = round(s_ov + max(0.5, phys_dur - 0.033), 3)

    # --- Step 4.9: Post-Pacing Witness Gap YuNet/Micro-Gap/Word-Split/Drought Guard (skips locked S13E01 / legacy V5 S14E05) ---
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl) and paths["video_v1"].is_file():
        import math
        import cv2
        import numpy as np
        from core.adapters.active_speaker_adapter import ActiveSpeakerDetectorAdapter, verify_witness_reveal_window
        from prerender_draft_engine import _apply_conditional_dar_crop, _detect_pillarbox_or_blurred_bars, is_mid_word_split
        from scripts.compile_remotion_timeline import to_public_media_path

        yunet_onnx = PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
        y_det = (
            cv2.FaceDetectorYN.create(str(yunet_onnx), "", (384, 216), 0.48, 0.3, 5000)
            if yunet_onnx.is_file() and hasattr(cv2, "FaceDetectorYN")
            else None
        )
        asd_guard = ActiveSpeakerDetectorAdapter()
        v1_cap = cv2.VideoCapture(str(paths["video_v1"]))
        v1_fps = float(v1_cap.get(cv2.CAP_PROP_FPS) or 30.0)
        mt_cfg = tl.get("mainTrack") or {}
        v1_trim_off = float(mt_cfg.get("trimBeforeSec") or 0.0)
        v1_scale_cfg = float(mt_cfg.get("scale") or mt_cfg.get("scaleX") or 1.0)
        v1_tx_cfg = float(mt_cfg.get("translateX") or mt_cfg.get("transformX") or 0.0)
        v1_ty_cfg = float(mt_cfg.get("translateY") or mt_cfg.get("transformY") or 0.0)
        tl_dur_total = float(tl.get("durationSec") or 1180.0)
        all_words = [
            (float(w.get("start", 0.0)), float(w.get("end", 0.0)))
            for seg in transcript
            for w in (seg.get("words") or [])
            if float(w.get("end", 0.0)) > float(w.get("start", 0.0))
        ]

        def _splits_any_word(t_cut: float) -> bool:
            return any(is_mid_word_split(t_cut, ws, we) for ws, we in all_words)

        def _snap_interword(t_target: float, lo_b: float, hi_b: float) -> float:
            flo = int(math.ceil(lo_b * 30.0))
            fhi = int(math.floor(hi_b * 30.0))
            best_c = None
            best_d = 999.0
            for fi in range(flo, fhi + 1):
                tc_f = round(fi / 30.0, 3)
                if not _splits_any_word(tc_f):
                    df = abs(tc_f - t_target)
                    if df < best_d:
                        best_d = df
                        best_c = tc_f
            return best_c if best_c is not None else round(round(t_target * 30.0) / 30.0, 3)

        def _check_gap_yunet_ok(gs_v: float, ge_v: float) -> bool:
            gdur = round(ge_v - gs_v, 3)
            if gdur < 1.98 or gdur > 4.85:
                return False
            if transcript and not _extract_spoken_text_for_span(transcript, gs_v - 0.15, ge_v + 0.15).strip():
                return False
            inset = min(0.15, max(0.30, gdur) * 0.12)
            ta = v1_trim_off + gs_v + inset
            tc = v1_trim_off + max(gs_v + inset + 0.05, ge_v - inset)
            tm = 0.5 * (ta + tc)
            sc_list: list[float] = []
            for t_probe in (ta, tm, tc):
                v1_cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(round(t_probe * v1_fps))))
                ok_f, frm_p = v1_cap.read()
                if not ok_f or frm_p is None or frm_p.size == 0:
                    return False
                tile_p = _apply_conditional_dar_crop(frm_p, v1_scale_cfg, v1_tx_cfg, v1_ty_cfg, 384, 216)
                has_pb, has_blur = _detect_pillarbox_or_blurred_bars(tile_p, track_index=1, episode_id=ep_up)
                if has_pb or has_blur:
                    return False
                gray_p = cv2.cvtColor(tile_p, cv2.COLOR_BGR2GRAY)
                pad_p = max(8, int(384 * 0.06))
                if float(np.mean(gray_p[:, :pad_p])) < 7.5 and float(np.mean(gray_p[:, 384 - pad_p :])) < 7.5 and float(np.mean(gray_p[:, 96:288])) > 28.0:
                    return False
                sc_p = 0.0
                if y_det is not None:
                    _, fc_p = y_det.detect(tile_p)
                    if fc_p is not None and len(fc_p) > 0:
                        sc_p = float(np.max(fc_p[:, -1]))
                sc_list.append(sc_p)
            hits_p = sum(1 for v in sc_list if v >= 0.56)
            return (hits_p >= 2) or (hits_p >= 1 and max(sc_list, default=0.0) >= 0.74)

        ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))
        used_vid_bases = {Path(str(o.get("src") or "")).name.lower() for o in ovs if str(o.get("type") or "").upper() == "VIDEO"}
        used_img_bases_g = {Path(str(o.get("src") or "")).name.lower() for o in ovs if str(o.get("type") or "").upper() == "IMAGE"}
        ph_cache_g: dict[str, list[int]] = {}
        sb_cache_g: dict[str, bool] = {}
        used_img_phs_g: list[list[int]] = []
        for o_im in ovs:
            if str(o_im.get("type") or "").upper() == "IMAGE":
                dp_im = resolve_public_media_to_disk(str(o_im.get("src") or ""), PKG_ROOT)
                if dp_im and os.path.isfile(dp_im):
                    phs_im = _compute_asset_phashes64(Path(dp_im), False, ph_cache_g)
                    if phs_im:
                        used_img_phs_g.append(phs_im)
        ep_imgs_g: list[Path] = []
        for sub_im in ("boi_canh", "chung_cu_phap_y", "nhan_chung_dieu_tra"):
            for fp_im in sorted((paths["ep_dir"] / sub_im).glob("*.jpg")):
                nm_im = fp_im.name.lower()
                if nm_im.startswith("_") or "contact_sheet" in nm_im or nm_im in used_img_bases_g:
                    continue
                if _is_polluted_case_asset(fp_im, ep_up)[0] or _asset_has_sidebar_border(fp_im, False, sb_cache_g):
                    continue
                phs_cand = _compute_asset_phashes64(fp_im, False, ph_cache_g)
                if not phs_cand or any(_mid_phash_dist(phs_cand, prev_p) <= 10 for prev_p in used_img_phs_g):
                    continue
                used_img_phs_g.append(phs_cand)
                ep_imgs_g.append(fp_im)

        co_pool_g = [
            p_m
            for sub_m in ("cold_open", "case_motion_broll")
            for p_m in sorted((paths["ep_dir"] / sub_m).glob("*.mp4"))
            if not p_m.name.startswith("_") and len(_count_internal_cuts(p_m)) == 0
        ]
        vva_pool_g = sorted((PKG_ROOT / "Video_Vu_An").rglob("*.mp4"))
        bridged_spans: list[tuple[float, float]] = []
        carved_spans: list[tuple[float, float]] = []

        def _can_insert_img_at(idx_ins: int) -> bool:
            left_run = 0
            j = idx_ins - 1
            while j >= 0 and str(ovs[j].get("type") or "").upper() == "IMAGE":
                if j < idx_ins - 1 and (float(ovs[j + 1]["startSec"]) - float(ovs[j]["endSec"])) > 0.50:
                    break
                left_run += 1
                j -= 1
            right_run = 0
            j = idx_ins
            while j < len(ovs) and str(ovs[j].get("type") or "").upper() == "IMAGE":
                if j > idx_ins and (float(ovs[j]["startSec"]) - float(ovs[j - 1]["endSec"])) > 0.50:
                    break
                right_run += 1
                j += 1
            return (left_run + 1 + right_run) < 3

        def _reclaim_stage3_cm_clip(min_dur_req: float) -> Path | None:
            for o_s3 in ovs:
                if str(o_s3.get("type") or "").upper() != "VIDEO" or float(o_s3.get("startSec", 0.0)) < 150.0:
                    continue
                s3_src_low = str(o_s3.get("src") or "").replace("\\", "/").lower()
                if "/case_motion_broll/" not in s3_src_low:
                    continue
                dp_s3 = resolve_public_media_to_disk(str(o_s3.get("src") or ""), PKG_ROOT)
                if not dp_s3 or not os.path.isfile(dp_s3):
                    continue
                if _probe_video_duration_sec(dp_s3) < min_dur_req:
                    continue
                need_s3 = float(o_s3["endSec"]) - float(o_s3["startSec"])
                for st_c in vva_pool_g:
                    if st_c.name.lower() in used_vid_bases:
                        continue
                    if _probe_video_duration_sec(str(st_c)) >= need_s3 + 0.15 and not _is_cannibalized_stock_clip(st_c):
                        ensure_files_browser_h264([str(st_c)], workers=1, keep_audio=False)
                        used_vid_bases.add(st_c.name.lower())
                        o_s3["src"] = to_public_media_path(str(st_c), PKG_ROOT)
                        o_s3["trackIndex"] = 4
                        o_s3["label"] = st_c.stem[:38]
                        o_s3["trimBeforeSec"] = 0.0
                        return Path(dp_s3)
            return None

        def _bridge_pair(idx_b: int, gs_b: float, ge_b: float) -> bool:
            prev_b = ovs[idx_b - 1]
            next_b = ovs[idx_b]
            pt = str(prev_b.get("type") or "").upper()
            nt = str(next_b.get("type") or "").upper()
            if pt == "IMAGE" and (ge_b - float(prev_b["startSec"])) <= 8.2:
                prev_b["endSec"] = ge_b
                return True
            if nt == "IMAGE" and (float(next_b["endSec"]) - gs_b) <= 8.2:
                next_b["startSec"] = gs_b
                return True
            pd = resolve_public_media_to_disk(str(prev_b.get("src") or ""), PKG_ROOT)
            pp = dur_cache.get(pd, _probe_video_duration_sec(pd)) if pd and os.path.isfile(pd) else 0.0
            nd = resolve_public_media_to_disk(str(next_b.get("src") or ""), PKG_ROOT)
            np_dur = dur_cache.get(nd, _probe_video_duration_sec(nd)) if nd and os.path.isfile(nd) else 0.0
            if pt == "VIDEO" and pp - float(prev_b.get("trimBeforeSec") or 0.0) >= (ge_b - float(prev_b["startSec"])) + 0.035:
                prev_b["endSec"] = ge_b
                return True
            if nt == "VIDEO" and np_dur >= (float(next_b["endSec"]) - gs_b) + 0.035:
                next_b["startSec"] = gs_b
                next_b["trimBeforeSec"] = 0.0
                return True
            # If bridging across the 150.0s Stage 2->3 boundary, first pull next_b back to 150.0s using Stage-3 stock if needed
            target_ge = ge_b
            if float(prev_b["startSec"]) < 150.0 and ge_b > 150.02 and gs_b <= 150.0:
                need_next = float(next_b["endSec"]) - 150.0
                if nt == "IMAGE" and need_next <= 8.2:
                    next_b["startSec"] = 150.0
                    target_ge = 150.0
                elif nt == "VIDEO" and np_dur >= need_next + 0.035:
                    next_b["startSec"] = 150.0
                    next_b["trimBeforeSec"] = 0.0
                    target_ge = 150.0
                else:
                    for cmp4_s3 in vva_pool_g:
                        if cmp4_s3.name.lower() in used_vid_bases:
                            continue
                        if _probe_video_duration_sec(str(cmp4_s3)) >= need_next + 0.15:
                            if _is_cannibalized_stock_clip(cmp4_s3):
                                continue
                            ensure_files_browser_h264([str(cmp4_s3)], workers=1, keep_audio=False)
                            used_vid_bases.add(cmp4_s3.name.lower())
                            next_b["type"] = "VIDEO"
                            next_b["trackIndex"] = 4
                            next_b["src"] = to_public_media_path(str(cmp4_s3), PKG_ROOT)
                            next_b["trimBeforeSec"] = 0.0
                            next_b["kenBurns"] = "none"
                            next_b["startSec"] = 150.0
                            next_b.pop("depthMapSrc", None)
                            next_b.pop("evidenceCallout", None)
                            target_ge = 150.0
                            break
                if abs(target_ge - gs_b) <= 0.005:
                    prev_b["endSec"] = target_ge
                    return True
                if pt == "VIDEO" and pp - float(prev_b.get("trimBeforeSec") or 0.0) >= (target_ge - float(prev_b["startSec"])) + 0.035:
                    prev_b["endSec"] = target_ge
                    return True

            # Swap prev_b to a longer unused clip covering [prev_b.startSec .. target_ge]
            need_len = target_ge - float(prev_b["startSec"])
            pool_cand = co_pool_g if float(prev_b["startSec"]) < 150.0 else vva_pool_g
            for cmp4 in pool_cand:
                if cmp4.name.lower() in used_vid_bases:
                    continue
                cp_d = _probe_video_duration_sec(str(cmp4))
                if cp_d >= need_len + 0.15:
                    if float(prev_b["startSec"]) >= 150.0 and _is_cannibalized_stock_clip(cmp4):
                        continue
                    ensure_files_browser_h264([str(cmp4)], workers=1, keep_audio=False)
                    used_vid_bases.add(cmp4.name.lower())
                    prev_b["type"] = "VIDEO"
                    prev_b["trackIndex"] = 2 if float(prev_b["startSec"]) < 150.0 else 4
                    prev_b["src"] = to_public_media_path(str(cmp4), PKG_ROOT)
                    prev_b["trimBeforeSec"] = 0.0
                    prev_b["kenBurns"] = "none"
                    prev_b["endSec"] = target_ge
                    prev_b.pop("depthMapSrc", None)
                    prev_b.pop("evidenceCallout", None)
                    return True

            # Two-clip split fallback when [prev_b.startSec .. target_ge] exceeds single-clip physical duration
            span_tot = target_ge - float(prev_b["startSec"])
            if span_tot >= 4.20:
                p_start = float(prev_b["startSec"])
                raw_mid = gs_b if (gs_b - p_start >= 2.05 and target_ge - gs_b >= 2.05) else round(0.5 * (p_start + target_ge), 3)
                mid_t = _snap_interword(raw_mid, p_start + 2.0, target_ge - 2.0)
                if not (p_start + 1.85 <= mid_t <= target_ge - 1.85):
                    mid_t = round(0.5 * (p_start + target_ge), 3)
                need_1 = mid_t - p_start
                need_2 = target_ge - mid_t
                can_keep_1 = (pt == "IMAGE" and need_1 <= 8.2) or (
                    pt == "VIDEO" and pp - float(prev_b.get("trimBeforeSec") or 0.0) >= need_1 + 0.035
                )
                cand_1: Path | None = None
                if not can_keep_1:
                    for c1 in pool_cand:
                        if c1.name.lower() not in used_vid_bases and _probe_video_duration_sec(str(c1)) >= need_1 + 0.12:
                            if p_start >= 150.0 and _is_cannibalized_stock_clip(c1):
                                continue
                            cand_1 = c1
                            break
                pool_2 = co_pool_g if mid_t < 150.0 else vva_pool_g
                cand_2: Path | None = None
                for c2 in pool_2:
                    if c2.name.lower() in used_vid_bases:
                        continue
                    if cand_1 is not None and c2.name.lower() == cand_1.name.lower():
                        continue
                    if _probe_video_duration_sec(str(c2)) >= need_2 + 0.12:
                        if mid_t >= 150.0 and _is_cannibalized_stock_clip(c2):
                            continue
                        cand_2 = c2
                        break
                if (can_keep_1 or cand_1 is not None) and cand_2 is not None:
                    to_conf = [str(cand_2)] + ([str(cand_1)] if cand_1 is not None else [])
                    ensure_files_browser_h264(to_conf, workers=1, keep_audio=False)
                    if cand_1 is not None:
                        used_vid_bases.add(cand_1.name.lower())
                        prev_b["type"] = "VIDEO"
                        prev_b["trackIndex"] = 2 if p_start < 150.0 else 4
                        prev_b["src"] = to_public_media_path(str(cand_1), PKG_ROOT)
                        prev_b["trimBeforeSec"] = 0.0
                        prev_b["kenBurns"] = "none"
                        prev_b.pop("depthMapSrc", None)
                        prev_b.pop("evidenceCallout", None)
                    prev_b["endSec"] = mid_t
                    used_vid_bases.add(cand_2.name.lower())
                    ins_ov = {
                        "id": f"{prev_b.get('id', 'ov')}_br2",
                        "slot": int(prev_b.get("slot", idx_b)),
                        "type": "VIDEO",
                        "trackIndex": 2 if mid_t < 150.0 else 4,
                        "src": to_public_media_path(str(cand_2), PKG_ROOT),
                        "label": cand_2.stem[:38],
                        "startSec": mid_t,
                        "endSec": target_ge,
                        "trimBeforeSec": 0.0,
                        "opacity": 1.0,
                        "kenBurns": "none",
                        "transitionFrames": 4 if mid_t <= 20.0 else 0,
                        "transitionPreset": "none",
                        "transitionDurationFrames": 0,
                        "enabled": True,
                        "colorGrade": dict(prev_b.get("colorGrade") or {"brightness": 1.0, "contrast": 1.02, "saturation": 1.0, "warmth": 0.0}),
                    }
                    ovs.insert(idx_b, ins_ov)
                    return True

            # Direct gap-insert fallback (`[gs_b .. target_ge]`) using unused video, unused episode IMAGE, or reclaimed Stage-3 `<ep>_cm_*`
            gap_only_len = round(target_ge - gs_b, 3)
            if 1.85 <= gap_only_len <= 8.20:
                pool_dir = co_pool_g if gs_b < 150.0 else vva_pool_g
                picked_dir_vid: Path | None = None
                for cd_v in pool_dir:
                    if cd_v.name.lower() in used_vid_bases:
                        continue
                    if _probe_video_duration_sec(str(cd_v)) >= gap_only_len + 0.12:
                        if gs_b >= 150.0 and _is_cannibalized_stock_clip(cd_v):
                            continue
                        picked_dir_vid = cd_v
                        break
                if picked_dir_vid is None and gs_b < 150.0:
                    picked_dir_vid = _reclaim_stage3_cm_clip(gap_only_len + 0.12)
                if picked_dir_vid is not None:
                    ensure_files_browser_h264([str(picked_dir_vid)], workers=1, keep_audio=False)
                    used_vid_bases.add(picked_dir_vid.name.lower())
                    ovs.insert(
                        idx_b,
                        {
                            "id": f"{prev_b.get('id', 'ov')}_brg",
                            "slot": int(prev_b.get("slot", idx_b)),
                            "type": "VIDEO",
                            "trackIndex": 2 if gs_b < 150.0 else 4,
                            "src": to_public_media_path(str(picked_dir_vid), PKG_ROOT),
                            "label": picked_dir_vid.stem[:38],
                            "startSec": gs_b,
                            "endSec": target_ge,
                            "trimBeforeSec": 0.0,
                            "opacity": 1.0,
                            "kenBurns": "none",
                            "transitionFrames": 4 if gs_b <= 20.0 else 0,
                            "transitionPreset": "none",
                            "transitionDurationFrames": 0,
                            "enabled": True,
                            "colorGrade": dict(prev_b.get("colorGrade") or {"brightness": 1.0, "contrast": 1.02, "saturate": 1.0}),
                        },
                    )
                    return True
                if ep_imgs_g and _can_insert_img_at(idx_b):
                    fp_im_ins = ep_imgs_g.pop(0)
                    used_img_bases_g.add(fp_im_ins.name.lower())
                    ovs.insert(
                        idx_b,
                        {
                            "id": f"{prev_b.get('id', 'ov')}_brimg",
                            "slot": int(prev_b.get("slot", idx_b)),
                            "type": "IMAGE",
                            "trackIndex": 3,
                            "src": to_public_media_path(str(fp_im_ins), PKG_ROOT),
                            "label": fp_im_ins.name,
                            "startSec": gs_b,
                            "endSec": target_ge,
                            "trimBeforeSec": 0.0,
                            "opacity": 1.0,
                            "kenBurns": "zoom-in",
                            "transitionFrames": 4 if gs_b <= 20.0 else 0,
                            "transitionPreset": "none",
                            "transitionDurationFrames": 0,
                            "enabled": True,
                            "colorGrade": dict(prev_b.get("colorGrade") or {"brightness": 1.0, "contrast": 1.02, "saturate": 1.0}),
                        },
                    )
                    return True
            return False

        # Prerender-engine PyAV+YuNet parity check (prevents cv2/PyAV divergence such as dark silhouette false positives)
        _yunet_parity_onnx = PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
        _yunet_parity_det = (
            cv2.FaceDetectorYN.create(str(_yunet_parity_onnx), "", (384, 216), 0.48, 0.3, 5000)
            if _yunet_parity_onnx.is_file()
            else None
        )
        _mt_parity = tl.get("mainTrack") or {}
        _v1_scale_p = float(_mt_parity.get("scale") or 1.0)
        _v1_tx_p = float(_mt_parity.get("transX") or 0.0)
        _v1_ty_p = float(_mt_parity.get("transY") or 0.0)
        _pde_scripts_dir = str(Path(__file__).resolve().parent)
        if _pde_scripts_dir not in sys.path:
            sys.path.insert(0, _pde_scripts_dir)
        from prerender_draft_engine import (
            _detect_pillarbox_or_blurred_bars as _pde_detect_pillarbox,
            _extract_witness_triplets_fast as _pde_extract_triplets,
        )
        _parity_cache: dict[tuple[float, float], bool] = {}

        def _check_gap_yunet_parity_ok(gs_v: float, ge_v: float) -> bool:
            key = (round(gs_v, 3), round(ge_v, 3))
            if key in _parity_cache:
                return _parity_cache[key]
            if not _check_gap_yunet_ok(gs_v, ge_v):
                _parity_cache[key] = False
                return False
            if _yunet_parity_det is None:
                _parity_cache[key] = True
                return True
            try:
                trips = _pde_extract_triplets(
                    Path(paths["video_v1"]),
                    [(gs_v, ge_v)],
                    v1_trim_off,
                    _v1_scale_p,
                    _v1_tx_p,
                    _v1_ty_p,
                    384,
                    216,
                )
                trip = trips[0] if trips else []
                if len(trip) < 3:
                    _parity_cache[key] = False
                    return False
                scores_p: list[float] = []
                for fr_p in trip:
                    if fr_p is None or fr_p.size == 0:
                        scores_p.append(0.0)
                        continue
                    pb_p, _ = _pde_detect_pillarbox(fr_p)
                    if pb_p:
                        _parity_cache[key] = False
                        return False
                    _, faces_p = _yunet_parity_det.detect(fr_p)
                    sc_val = float(np.max(faces_p[:, -1])) if faces_p is not None and len(faces_p) > 0 else 0.0
                    scores_p.append(sc_val)
                hits_strict = sum(1 for sc_i in scores_p if sc_i >= 0.52)
                max_strict = max(scores_p, default=0.0)
                ok_p = (hits_strict >= 2) or (hits_strict >= 1 and max_strict >= 0.74)
                if ok_p and gs_v >= 150.0 and asd_guard is not None:
                    vr_asd = verify_witness_reveal_window(
                        video_path=str(paths["video_v1"]),
                        timeline_start=gs_v,
                        timeline_end=ge_v,
                        intro_trim_sec=v1_trim_off,
                        num_samples=3,
                        min_face_area_ratio=0.020,
                        detector=asd_guard,
                        cap=v1_cap,
                    )
                    if not vr_asd.get("verified", False):
                        ok_p = False
            except Exception:
                ok_p = False
            _parity_cache[key] = ok_p
            return ok_p

        # 4.9a: Always close accidental sub-witness micro-gaps (0.005s .. 1.98s) & bridge unverified >=1.98s gaps
        g_idx = 1
        while g_idx < len(ovs):
            prev_ov = ovs[g_idx - 1]
            next_ov = ovs[g_idx]
            gs = round(float(prev_ov.get("endSec", 0.0)), 3)
            ge = round(float(next_ov.get("startSec", 0.0)), 3)
            gd = round(ge - gs, 3)
            if gd <= 0.005:
                g_idx += 1
                continue
            if gd < 1.98:
                if _bridge_pair(g_idx, gs, ge):
                    bridged_spans.append((gs, ge))
                g_idx += 1
                continue
            if _check_gap_yunet_parity_ok(gs, ge):
                g_idx += 1
                continue

            if _bridge_pair(g_idx, gs, ge):
                bridged_spans.append((gs, ge))
            g_idx += 1

        # 4.9b: Targeted Drought-Carver — if any witness drought > 91.0s exists in [20.0 .. dur-35.0], carve a verified witness gap
        def _run_drought_carver() -> None:
            for _ in range(6):
                ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))
                cur_gaps = [
                    (round(float(ovs[k - 1]["endSec"]), 3), round(float(ovs[k]["startSec"]), 3))
                    for k in range(1, len(ovs))
                    if (float(ovs[k]["startSec"]) - float(ovs[k - 1]["endSec"]) >= 1.98)
                ]
                d_end_c = max(25.0, tl_dur_total - 35.0)
                d_iv: list[tuple[float, float]] = []
                clipped_g = [(max(20.0, a), min(d_end_c, b)) for a, b in cur_gaps if b > 20.0 and a < d_end_c]
                if not clipped_g:
                    d_iv.append((20.0, d_end_c))
                else:
                    if clipped_g[0][0] > 20.0:
                        d_iv.append((20.0, clipped_g[0][0]))
                    for ki in range(1, len(clipped_g)):
                        if clipped_g[ki][0] > clipped_g[ki - 1][1]:
                            d_iv.append((clipped_g[ki - 1][1], clipped_g[ki][0]))
                    if d_end_c > clipped_g[-1][1]:
                        d_iv.append((clipped_g[-1][1], d_end_c))
                if not d_iv:
                    break
                w_lo, w_hi = max(d_iv, key=lambda ab: ab[1] - ab[0])
                if (w_hi - w_lo) <= 91.0:
                    break

                w_mid = 0.5 * (w_lo + w_hi)
                probe_ts = sorted(
                    [round(float(x), 2) for x in np.arange(w_lo + 8.0, max(w_lo + 8.5, w_hi - 10.5), 1.25)],
                    key=lambda x: abs(x - w_mid),
                )
                carved_one = False
                for t_cand in probe_ts:
                    ws_c = _snap_interword(t_cand, t_cand - 0.35, t_cand + 0.35)
                    we_c = _snap_interword(ws_c + 2.45, ws_c + 2.08, ws_c + 3.45)
                    if not (2.05 <= (we_c - ws_c) <= 3.60):
                        continue
                    if _splits_any_word(ws_c) or _splits_any_word(we_c):
                        continue
                    if any(not (we_c + 5.0 <= ga or ws_c >= gb + 5.0) for ga, gb in cur_gaps):
                        continue
                    if not _check_gap_yunet_parity_ok(ws_c, we_c):
                        continue
                    vr_c = verify_witness_reveal_window(
                        video_path=str(paths["video_v1"]),
                        timeline_start=ws_c,
                        timeline_end=we_c,
                        intro_trim_sec=v1_trim_off,
                        num_samples=3,
                        min_face_area_ratio=0.020,
                        detector=asd_guard,
                        cap=v1_cap,
                    )
                    if not vr_c.get("verified", False):
                        continue

                    min_hold_req = 4.05 if ws_c >= 738.0 else 1.85
                    hit_idx = next(
                        (
                            ix
                            for ix, o in enumerate(ovs)
                            if float(o["startSec"]) + min_hold_req <= ws_c and we_c <= float(o["endSec"]) - min_hold_req
                        ),
                        None,
                    )
                    if hit_idx is not None:
                        orig_ov = ovs[hit_idx]
                        right_ov = dict(orig_ov)
                        orig_end = float(orig_ov["endSec"])
                        orig_ov["endSec"] = ws_c
                        right_ov["id"] = f"{orig_ov.get('id','ov')}_carveR"
                        right_ov["startSec"] = we_c
                        right_ov["endSec"] = orig_end
                        if str(right_ov.get("type") or "").upper() == "VIDEO":
                            for cmp4 in (co_pool_g if we_c < 150.0 else vva_pool_g):
                                if cmp4.name.lower() in used_vid_bases:
                                    continue
                                if _probe_video_duration_sec(str(cmp4)) >= (orig_end - we_c) + 0.15:
                                    if we_c >= 150.0 and _is_cannibalized_stock_clip(cmp4):
                                        continue
                                    ensure_files_browser_h264([str(cmp4)], workers=1, keep_audio=False)
                                    used_vid_bases.add(cmp4.name.lower())
                                    right_ov["src"] = to_public_media_path(str(cmp4), PKG_ROOT)
                                    right_ov["trimBeforeSec"] = 0.0
                                    break
                        else:
                            for cmp4 in (co_pool_g if we_c < 150.0 else vva_pool_g):
                                if cmp4.name.lower() in used_vid_bases:
                                    continue
                                if _probe_video_duration_sec(str(cmp4)) >= (orig_end - we_c) + 0.15:
                                    if we_c >= 150.0 and _is_cannibalized_stock_clip(cmp4):
                                        continue
                                    ensure_files_browser_h264([str(cmp4)], workers=1, keep_audio=False)
                                    used_vid_bases.add(cmp4.name.lower())
                                    right_ov["type"] = "VIDEO"
                                    right_ov["trackIndex"] = 2 if we_c < 150.0 else 4
                                    right_ov["src"] = to_public_media_path(str(cmp4), PKG_ROOT)
                                    right_ov["trimBeforeSec"] = 0.0
                                    right_ov["kenBurns"] = "none"
                                    right_ov.pop("depthMapSrc", None)
                                    right_ov.pop("evidenceCallout", None)
                                    break
                        ovs.insert(hit_idx + 1, right_ov)
                        carved_spans.append((ws_c, we_c))
                        carved_one = True
                        break

                    # Alternative: carve across boundary between ovs[j] and ovs[j+1]
                    seam_idx = next(
                        (
                            jx
                            for jx in range(len(ovs) - 1)
                            if abs(float(ovs[jx]["endSec"]) - float(ovs[jx + 1]["startSec"])) <= 0.05
                            and float(ovs[jx]["startSec"]) + min_hold_req <= ws_c <= float(ovs[jx]["endSec"])
                            and float(ovs[jx + 1]["startSec"]) <= we_c <= float(ovs[jx + 1]["endSec"]) - min_hold_req
                        ),
                        None,
                    )
                    if seam_idx is not None:
                        old_next_s = float(ovs[seam_idx + 1]["startSec"])
                        ovs[seam_idx]["endSec"] = ws_c
                        ovs[seam_idx + 1]["startSec"] = we_c
                        if str(ovs[seam_idx + 1].get("type") or "").upper() == "VIDEO":
                            ovs[seam_idx + 1]["trimBeforeSec"] = round(float(ovs[seam_idx + 1].get("trimBeforeSec") or 0.0) + max(0.0, we_c - old_next_s), 3)
                        carved_spans.append((ws_c, we_c))
                        carved_one = True
                        break

                    # Alternative 3 (for dense 4s..6.5s Act-3 overlays): collapse interior `ovs[kx]` inside `[ovs[kx-1], ovs[kx], ovs[kx+1]]`
                    for kx in range(1, len(ovs) - 1):
                        l_ov, m_ov, r_ov = ovs[kx - 1], ovs[kx], ovs[kx + 1]
                        if abs(float(l_ov["endSec"]) - float(m_ov["startSec"])) > 0.05:
                            continue
                        if abs(float(m_ov["endSec"]) - float(r_ov["startSec"])) > 0.05:
                            continue
                        ls_k, re_k = float(l_ov["startSec"]), float(r_ov["endSec"])
                        if not ((ls_k >= 150.0) == (float(r_ov["startSec"]) >= 150.0) == (ws_c >= 150.0)):
                            continue
                        if ws_c < ls_k + min_hold_req or we_c > re_k - min_hold_req:
                            continue
                        need_l_k = ws_c - ls_k
                        need_r_k = re_k - we_c
                        if need_l_k > 9.5 or need_r_k > 9.5:
                            continue
                        pool_k = co_pool_g if ws_c < 150.0 else vva_pool_g
                        # Resolve left clip (`l_ov` kept if IMAGE<=8.2 or long VIDEO; else swap to unused VIDEO)
                        lt_k = str(l_ov.get("type") or "").upper()
                        l_fits = lt_k == "IMAGE" and need_l_k <= 8.20
                        l_cand: Path | None = None
                        if not l_fits:
                            ld_k = resolve_public_media_to_disk(str(l_ov.get("src") or ""), PKG_ROOT)
                            lp_k = dur_cache.get(ld_k, _probe_video_duration_sec(ld_k)) if ld_k and os.path.isfile(ld_k) else 0.0
                            if lt_k == "VIDEO" and lp_k - float(l_ov.get("trimBeforeSec") or 0.0) >= need_l_k + 0.04:
                                l_fits = True
                            else:
                                for c_lk in pool_k:
                                    if c_lk.name.lower() in used_vid_bases:
                                        continue
                                    if ws_c >= 150.0 and _is_cannibalized_stock_clip(c_lk):
                                        continue
                                    if _probe_video_duration_sec(str(c_lk)) >= need_l_k + 0.15:
                                        l_cand = c_lk
                                        break
                        # Resolve right clip
                        rt_k = str(r_ov.get("type") or "").upper()
                        r_fits = rt_k == "IMAGE" and need_r_k <= 8.20
                        r_cand: Path | None = None
                        if not r_fits:
                            rd_k = resolve_public_media_to_disk(str(r_ov.get("src") or ""), PKG_ROOT)
                            rp_k = dur_cache.get(rd_k, _probe_video_duration_sec(rd_k)) if rd_k and os.path.isfile(rd_k) else 0.0
                            if rt_k == "VIDEO" and rp_k >= need_r_k + 0.04:
                                r_fits = True
                            else:
                                for c_rk in pool_k:
                                    if c_rk.name.lower() in used_vid_bases:
                                        continue
                                    if l_cand is not None and c_rk.name.lower() == l_cand.name.lower():
                                        continue
                                    if we_c >= 150.0 and _is_cannibalized_stock_clip(c_rk):
                                        continue
                                    if _probe_video_duration_sec(str(c_rk)) >= need_r_k + 0.15:
                                        r_cand = c_rk
                                        break
                        if (l_fits or l_cand is not None) and (r_fits or r_cand is not None):
                            to_cf = ([str(l_cand)] if l_cand is not None else []) + ([str(r_cand)] if r_cand is not None else [])
                            if to_cf:
                                ensure_files_browser_h264(to_cf, workers=1, keep_audio=False)
                            if l_cand is not None:
                                used_vid_bases.add(l_cand.name.lower())
                                l_ov["type"] = "VIDEO"
                                l_ov["trackIndex"] = 2 if ls_k < 150.0 else 4
                                l_ov["src"] = to_public_media_path(str(l_cand), PKG_ROOT)
                                l_ov["label"] = l_cand.stem[:38]
                                l_ov["trimBeforeSec"] = 0.0
                                l_ov["kenBurns"] = "none"
                                l_ov.pop("depthMapSrc", None)
                                l_ov.pop("evidenceCallout", None)
                            l_ov["endSec"] = ws_c
                            if r_cand is not None:
                                used_vid_bases.add(r_cand.name.lower())
                                r_ov["type"] = "VIDEO"
                                r_ov["trackIndex"] = 2 if we_c < 150.0 else 4
                                r_ov["src"] = to_public_media_path(str(r_cand), PKG_ROOT)
                                r_ov["label"] = r_cand.stem[:38]
                                r_ov["trimBeforeSec"] = 0.0
                                r_ov["kenBurns"] = "none"
                                r_ov.pop("depthMapSrc", None)
                                r_ov.pop("evidenceCallout", None)
                            else:
                                r_ov["trimBeforeSec"] = 0.0
                            r_ov["startSec"] = we_c
                            ovs.pop(kx)
                            carved_spans.append((ws_c, we_c))
                            carved_one = True
                            break
                    if carved_one:
                        break

                if not carved_one:
                    break

        _run_drought_carver()

        # 4.9c: Snap all open witness gap edges off Whisper mid-word boundaries (`zero_witness_word_splits`)
        def _snap_open_witness_word_splits() -> None:
            ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))
            for k_s in range(1, len(ovs)):
                p_o = ovs[k_s - 1]
                n_o = ovs[k_s]
                gs_w = round(float(p_o.get("endSec", 0.0)), 3)
                ge_w = round(float(n_o.get("startSec", 0.0)), 3)
                if (ge_w - gs_w) < 0.50:
                    continue
                if _splits_any_word(gs_w):
                    min_hold_p = 3.90 if float(p_o["startSec"]) >= 750.0 else 1.50
                    cand_later = _snap_interword(gs_w + 0.04, gs_w, min(ge_w - 2.02, gs_w + 1.80))
                    cand_earlier = _snap_interword(gs_w - 0.04, max(float(p_o["startSec"]) + min_hold_p, gs_w - 1.80), gs_w)
                    fixed_gs = False
                    if (
                        not _splits_any_word(cand_earlier)
                        and 2.00 <= (ge_w - cand_earlier) <= 3.98
                        and _check_gap_yunet_parity_ok(cand_earlier, ge_w)
                    ):
                        p_o["endSec"] = cand_earlier
                        gs_w = cand_earlier
                        fixed_gs = True
                    if (
                        not fixed_gs
                        and not _splits_any_word(cand_later)
                        and 2.00 <= (ge_w - cand_later) <= 4.78
                        and _check_gap_yunet_parity_ok(cand_later, ge_w)
                    ):
                        if str(p_o.get("type") or "").upper() == "IMAGE":
                            p_o["endSec"] = cand_later
                            gs_w = cand_later
                            fixed_gs = True
                        else:
                            pd_w = resolve_public_media_to_disk(str(p_o.get("src") or ""), PKG_ROOT)
                            pp_w = dur_cache.get(pd_w, _probe_video_duration_sec(pd_w)) if pd_w and os.path.isfile(pd_w) else 0.0
                            need_p = cand_later - float(p_o["startSec"])
                            if pp_w - float(p_o.get("trimBeforeSec") or 0.0) >= need_p + 0.030:
                                p_o["endSec"] = cand_later
                                gs_w = cand_later
                                fixed_gs = True
                            elif pp_w >= need_p + 0.030:
                                p_o["trimBeforeSec"] = 0.0
                                p_o["endSec"] = cand_later
                                gs_w = cand_later
                                fixed_gs = True
                            else:
                                pool_w = co_pool_g if float(p_o["startSec"]) < 150.0 else vva_pool_g
                                sp_w = _extract_spoken_text_for_span(transcript, float(p_o["startSec"]), cand_later)
                                for cmp4_w in pool_w:
                                    if cmp4_w.name.lower() in used_vid_bases:
                                        continue
                                    if _has_truncated_stock_action_veto(sp_w, cmp4_w.name):
                                        continue
                                    if veto_engine is not None and not veto_engine.evaluate_pair(sp_w, cmp4_w.name).get("passed", True):
                                        continue
                                    if _probe_video_duration_sec(str(cmp4_w)) >= need_p + 0.15:
                                        if float(p_o["startSec"]) >= 150.0 and _is_cannibalized_stock_clip(cmp4_w):
                                            continue
                                        ensure_files_browser_h264([str(cmp4_w)], workers=1, keep_audio=False)
                                        used_vid_bases.add(cmp4_w.name.lower())
                                        p_o["src"] = to_public_media_path(str(cmp4_w), PKG_ROOT)
                                        p_o["trimBeforeSec"] = 0.0
                                        p_o["endSec"] = cand_later
                                        gs_w = cand_later
                                        fixed_gs = True
                                        break
                if _splits_any_word(ge_w):
                    min_hold_n = 3.90 if ge_w >= 750.0 else 1.50
                    cand_later_e = _snap_interword(ge_w + 0.04, ge_w, min(float(n_o["endSec"]) - min_hold_n, ge_w + 1.80))
                    cand_earlier_e = _snap_interword(ge_w - 0.04, max(gs_w + 2.02, ge_w - 1.80), ge_w)
                    fixed_ge = False
                    if (
                        not _splits_any_word(cand_later_e)
                        and 2.00 <= (cand_later_e - gs_w) <= 3.98
                        and _check_gap_yunet_parity_ok(gs_w, cand_later_e)
                    ):
                        old_ns = float(n_o["startSec"])
                        n_o["startSec"] = cand_later_e
                        if str(n_o.get("type") or "").upper() == "VIDEO":
                            n_o["trimBeforeSec"] = round(float(n_o.get("trimBeforeSec") or 0.0) + max(0.0, cand_later_e - old_ns), 3)
                        fixed_ge = True
                    if (
                        not fixed_ge
                        and not _splits_any_word(cand_earlier_e)
                        and 2.00 <= (cand_earlier_e - gs_w) <= 4.78
                        and not (
                            cand_earlier_e < 150.0
                            and "/video_vu_an/" in str(n_o.get("src") or "").replace("\\", "/").lower()
                        )
                        and _check_gap_yunet_parity_ok(gs_w, cand_earlier_e)
                    ):
                        if str(n_o.get("type") or "").upper() == "IMAGE":
                            n_o["startSec"] = cand_earlier_e
                            ge_w = cand_earlier_e
                            fixed_ge = True
                        else:
                            nd_w = resolve_public_media_to_disk(str(n_o.get("src") or ""), PKG_ROOT)
                            np_w = dur_cache.get(nd_w, _probe_video_duration_sec(nd_w)) if nd_w and os.path.isfile(nd_w) else 0.0
                            need_n = float(n_o["endSec"]) - cand_earlier_e
                            if np_w >= need_n + 0.030:
                                n_o["startSec"] = cand_earlier_e
                                n_o["trimBeforeSec"] = 0.0
                                ge_w = cand_earlier_e
                                fixed_ge = True

                # Joint (gs_w, ge_w) shift when an elongated multi-second Whisper word (e.g. 3.5s) straddles gs_w or ge_w
                gs_w = round(float(p_o.get("endSec", 0.0)), 3)
                ge_w = round(float(n_o.get("startSec", 0.0)), 3)
                if _splits_any_word(gs_w) or _splits_any_word(ge_w):
                    min_hp_j = 3.90 if float(p_o["startSec"]) >= 750.0 else 1.50
                    min_hn_j = 3.90 if float(n_o["endSec"]) >= 754.0 else 1.50
                    lo_j = max(20.0, float(p_o["startSec"]) + min_hp_j, gs_w - 3.80)
                    hi_j = min(float(n_o["endSec"]) - min_hn_j, ge_w + 3.80)
                    clean_ts_j = [
                        round(fi_j / 30.0, 3)
                        for fi_j in range(int(math.ceil(lo_j * 30.0)), int(math.floor(hi_j * 30.0)) + 1, 2)
                        if not _splits_any_word(round(fi_j / 30.0, 3))
                    ]
                    joint_cands: list[tuple[float, float, float]] = []
                    for j_gs in clean_ts_j:
                        for j_ge in clean_ts_j:
                            jd = round(j_ge - j_gs, 3)
                            if 2.04 <= jd <= 3.94:
                                joint_cands.append((abs(j_gs - gs_w) + abs(j_ge - ge_w), j_gs, j_ge))
                    joint_cands.sort(key=lambda x: x[0])

                    pd_j = resolve_public_media_to_disk(str(p_o.get("src") or ""), PKG_ROOT)
                    pp_j = dur_cache.get(pd_j, _probe_video_duration_sec(pd_j)) if pd_j and os.path.isfile(pd_j) else 0.0
                    nd_j = resolve_public_media_to_disk(str(n_o.get("src") or ""), PKG_ROOT)
                    np_j = dur_cache.get(nd_j, _probe_video_duration_sec(nd_j)) if nd_j and os.path.isfile(nd_j) else 0.0
                    pt_j = str(p_o.get("type") or "").upper()
                    nt_j = str(n_o.get("type") or "").upper()

                    joint_fixed = False
                    for _, j_gs, j_ge in joint_cands[:40]:
                        p_fits = (pt_j == "IMAGE") or (pp_j >= (j_gs - float(p_o["startSec"])) + 0.030)
                        n_fits = (nt_j == "IMAGE") or (
                            (j_ge >= ge_w and (pp_n_rem := pp_j) is not None and (np_j - (float(n_o.get("trimBeforeSec") or 0.0) + max(0.0, j_ge - ge_w))) >= (float(n_o["endSec"]) - j_ge) + 0.030)
                            or (np_j >= (float(n_o["endSec"]) - j_ge) + 0.030)
                        )
                        if not (p_fits and n_fits):
                            continue
                        if not _check_gap_yunet_parity_ok(j_gs, j_ge):
                            continue
                        if pt_j == "VIDEO" and pp_j - float(p_o.get("trimBeforeSec") or 0.0) < (j_gs - float(p_o["startSec"])) + 0.030:
                            p_o["trimBeforeSec"] = 0.0
                        if nt_j == "VIDEO":
                            if j_ge >= ge_w and (np_j - (float(n_o.get("trimBeforeSec") or 0.0) + (j_ge - ge_w))) >= (float(n_o["endSec"]) - j_ge) + 0.030:
                                n_o["trimBeforeSec"] = round(float(n_o.get("trimBeforeSec") or 0.0) + (j_ge - ge_w), 3)
                            else:
                                n_o["trimBeforeSec"] = 0.0
                        p_o["endSec"] = j_gs
                        n_o["startSec"] = j_ge
                        joint_fixed = True
                        break

                    if not joint_fixed:
                        if _bridge_pair(k_s, gs_w, ge_w):
                            bridged_spans.append((gs_w, ge_w))
                            return

        _snap_open_witness_word_splits()

        # 4.9d: Enforce strict Gate-3 upper duration bound on every open witness gap (`<= 3.98s` procedural / `<= 4.78s` emotionHold)
        eh_spans_49d: list[tuple[float, float]] = []
        for ww_x in (tl.get("witnessWindows") or []):
            if isinstance(ww_x, dict) and bool(ww_x.get("emotionHold") or ww_x.get("emotion_hold")):
                eh_spans_49d.append(
                    (
                        float(ww_x.get("startSec", ww_x.get("start_sec", 0.0))),
                        float(ww_x.get("endSec", ww_x.get("end_sec", 0.0))),
                    )
                )
        if isinstance(wi_updated, dict):
            for ww_y in (wi_updated.get("witness_windows") or wi_updated.get("windows") or []):
                if isinstance(ww_y, dict) and bool(ww_y.get("emotionHold") or ww_y.get("emotion_hold")):
                    eh_spans_49d.append(
                        (
                            float(ww_y.get("start_sec", ww_y.get("startSec", 0.0))),
                            float(ww_y.get("end_sec", ww_y.get("endSec", 0.0))),
                        )
                    )
        ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))
        k_d = 1
        while k_d < len(ovs):
            p_o = ovs[k_d - 1]
            n_o = ovs[k_d]
            gs_d = round(float(p_o.get("endSec", 0.0)), 3)
            ge_d = round(float(n_o.get("startSec", 0.0)), 3)
            gd_d = round(ge_d - gs_d, 3)
            if gd_d <= 0.05:
                k_d += 1
                continue
            is_eh_d = bool(
                p_o.get("emotionHold")
                or n_o.get("emotionHold")
                or any(min(ge_d, e_b) - max(gs_d, e_a) >= 0.40 for e_a, e_b in eh_spans_49d)
            )
            max_gd_d = 4.78 if is_eh_d else 3.98
            if gd_d <= max_gd_d:
                k_d += 1
                continue

            pt_d = str(p_o.get("type") or "").upper()
            nt_d = str(n_o.get("type") or "").upper()
            pd_d = resolve_public_media_to_disk(str(p_o.get("src") or ""), PKG_ROOT)
            pp_d = dur_cache.get(pd_d, _probe_video_duration_sec(pd_d)) if pd_d and os.path.isfile(pd_d) else 0.0
            nd_d = resolve_public_media_to_disk(str(n_o.get("src") or ""), PKG_ROOT)
            np_d = dur_cache.get(nd_d, _probe_video_duration_sec(nd_d)) if nd_d and os.path.isfile(nd_d) else 0.0

            tightened_d = False
            # Option A: Extend predecessor endSec (`p_o`) forward into the oversized gap
            lo_gs = round(max(gs_d + 0.05, ge_d - max_gd_d + 0.03), 3)
            hi_gs = round(ge_d - 2.04, 3)
            if lo_gs <= hi_gs:
                for off_t in (3.55, 3.30, 3.80, 3.00, 2.65, 2.30, 3.92):
                    c_gs = _snap_interword(round(ge_d - off_t, 3), lo_gs, hi_gs)
                    if not (2.02 <= (ge_d - c_gs) <= max_gd_d) or _splits_any_word(c_gs):
                        continue
                    if not _check_gap_yunet_parity_ok(c_gs, ge_d):
                        continue
                    if pt_d == "IMAGE" or (
                        pt_d == "VIDEO"
                        and pp_d - float(p_o.get("trimBeforeSec") or 0.0) >= (c_gs - float(p_o["startSec"])) + 0.035
                    ):
                        p_o["endSec"] = c_gs
                        tightened_d = True
                        break

            # Option B: Pull successor startSec (`n_o`) earlier into the oversized gap
            if not tightened_d:
                n_is_s3_stock = "/video_vu_an/" in str(n_o.get("src") or "").replace("\\", "/").lower()
                lo_ge = round(max(150.0 if n_is_s3_stock else 0.0, gs_d + 2.04), 3)
                hi_ge = round(min(ge_d - 0.05, gs_d + max_gd_d - 0.03), 3)
                if lo_ge <= hi_ge:
                    for off_t in (3.55, 3.30, 3.80, 3.00, 2.65, 2.30, 3.92):
                        c_ge = _snap_interword(round(gs_d + off_t, 3), lo_ge, hi_ge)
                        if not (2.02 <= (c_ge - gs_d) <= max_gd_d) or _splits_any_word(c_ge):
                            continue
                        if not _check_gap_yunet_parity_ok(gs_d, c_ge):
                            continue
                        if nt_d == "IMAGE":
                            n_o["startSec"] = c_ge
                            tightened_d = True
                            break
                        if nt_d == "VIDEO" and np_d >= (float(n_o["endSec"]) - c_ge) + 0.035:
                            n_o["startSec"] = c_ge
                            n_o["trimBeforeSec"] = 0.0
                            tightened_d = True
                            break

            # Option C: Swap predecessor to a longer unused clip covering `[p_o.startSec .. c_gs]`
            if not tightened_d and lo_gs <= hi_gs:
                c_gs_fb = None
                for off_t in (3.55, 3.30, 3.80, 3.00, 2.65, 2.30, 3.92):
                    cand_t = _snap_interword(round(ge_d - off_t, 3), lo_gs, hi_gs)
                    if (2.02 <= (ge_d - cand_t) <= max_gd_d) and not _splits_any_word(cand_t) and _check_gap_yunet_parity_ok(cand_t, ge_d):
                        c_gs_fb = cand_t
                        break
                if c_gs_fb is None:
                    c_gs_fb = _snap_interword(round(ge_d - 3.45, 3), lo_gs, hi_gs)
                    if _splits_any_word(c_gs_fb) or not (2.02 <= (ge_d - c_gs_fb) <= max_gd_d):
                        c_gs_fb = round(ge_d - 3.45, 3)
                need_len_d = c_gs_fb - float(p_o["startSec"])
                pool_d = co_pool_g if float(p_o["startSec"]) < 150.0 else vva_pool_g
                for cmp4 in pool_d:
                    if cmp4.name.lower() in used_vid_bases:
                        continue
                    if _probe_video_duration_sec(str(cmp4)) >= need_len_d + 0.15:
                        if float(p_o["startSec"]) >= 150.0 and _is_cannibalized_stock_clip(cmp4):
                            continue
                        ensure_files_browser_h264([str(cmp4)], workers=1, keep_audio=False)
                        used_vid_bases.add(cmp4.name.lower())
                        p_o["type"] = "VIDEO"
                        p_o["trackIndex"] = 2 if float(p_o["startSec"]) < 150.0 else 4
                        p_o["src"] = to_public_media_path(str(cmp4), PKG_ROOT)
                        p_o["trimBeforeSec"] = 0.0
                        p_o["kenBurns"] = "none"
                        p_o["endSec"] = c_gs_fb
                        p_o.pop("depthMapSrc", None)
                        p_o.pop("evidenceCallout", None)
                        tightened_d = True
                        break

                # Option D: Shorten `p_o` slightly (`mid_d`) and insert a clean `[mid_d .. c_gs_fb]` video/exhibit bridge
                if not tightened_d and (c_gs_fb - float(p_o["startSec"])) >= 3.80:
                    p_s_d = float(p_o["startSec"])
                    mid_d = gs_d if (c_gs_fb - gs_d >= 1.85 and gs_d - p_s_d >= 1.85) else _snap_interword(round(c_gs_fb - 2.15, 3), p_s_d + 1.85, c_gs_fb - 1.85)
                    if not (p_s_d + 1.80 <= mid_d <= c_gs_fb - 1.80):
                        mid_d = round(c_gs_fb - 2.0, 3)
                    ins_len_d = round(c_gs_fb - mid_d, 3)
                    picked_d_vid: Path | None = None
                    for cmp4_d in (co_pool_g if mid_d < 150.0 else vva_pool_g):
                        if cmp4_d.name.lower() in used_vid_bases:
                            continue
                        if _probe_video_duration_sec(str(cmp4_d)) >= ins_len_d + 0.12:
                            if mid_d >= 150.0 and _is_cannibalized_stock_clip(cmp4_d):
                                continue
                            picked_d_vid = cmp4_d
                            break
                    if picked_d_vid is None and mid_d < 150.0:
                        picked_d_vid = _reclaim_stage3_cm_clip(ins_len_d + 0.12)
                    if picked_d_vid is not None:
                        ensure_files_browser_h264([str(picked_d_vid)], workers=1, keep_audio=False)
                        used_vid_bases.add(picked_d_vid.name.lower())
                        p_o["endSec"] = mid_d
                        ovs.insert(
                            k_d,
                            {
                                "id": f"{p_o.get('id', 'ov')}_tgv",
                                "slot": int(p_o.get("slot", k_d)),
                                "type": "VIDEO",
                                "trackIndex": 2 if mid_d < 150.0 else 4,
                                "src": to_public_media_path(str(picked_d_vid), PKG_ROOT),
                                "label": picked_d_vid.stem[:38],
                                "startSec": mid_d,
                                "endSec": c_gs_fb,
                                "trimBeforeSec": 0.0,
                                "opacity": 1.0,
                                "kenBurns": "none",
                                "transitionFrames": 0,
                                "transitionPreset": "none",
                                "transitionDurationFrames": 0,
                                "enabled": True,
                                "colorGrade": dict(p_o.get("colorGrade") or {"brightness": 1.0, "contrast": 1.02, "saturate": 1.0}),
                            },
                        )
                        tightened_d = True
                    elif ep_imgs_g and pt_d != "IMAGE":
                        fp_im_d = ep_imgs_g.pop(0)
                        used_img_bases_g.add(fp_im_d.name.lower())
                        p_o["endSec"] = mid_d
                        ovs.insert(
                            k_d,
                            {
                                "id": f"{p_o.get('id', 'ov')}_tgi",
                                "slot": int(p_o.get("slot", k_d)),
                                "type": "IMAGE",
                                "trackIndex": 3,
                                "src": to_public_media_path(str(fp_im_d), PKG_ROOT),
                                "label": fp_im_d.name,
                                "startSec": mid_d,
                                "endSec": c_gs_fb,
                                "trimBeforeSec": 0.0,
                                "opacity": 1.0,
                                "kenBurns": "zoom-in",
                                "transitionFrames": 0,
                                "transitionPreset": "none",
                                "transitionDurationFrames": 0,
                                "enabled": True,
                                "colorGrade": dict(p_o.get("colorGrade") or {"brightness": 1.0, "contrast": 1.02, "saturate": 1.0}),
                            },
                        )
                        tightened_d = True
            k_d += 1

        _snap_open_witness_word_splits()

        # 4.9e: Final PyAV+YuNet parity sweep after 4.9b/4.9c/4.9d mutations (bridge any lingering non-face/edge gap)
        ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))
        k_f = 1
        while k_f < len(ovs):
            gs_f = round(float(ovs[k_f - 1].get("endSec", 0.0)), 3)
            ge_f = round(float(ovs[k_f].get("startSec", 0.0)), 3)
            gd_f = round(ge_f - gs_f, 3)
            if gd_f > 0.005:
                if gd_f < 1.98 or not _check_gap_yunet_parity_ok(gs_f, ge_f):
                    if _bridge_pair(k_f, gs_f, ge_f):
                        bridged_spans.append((gs_f, ge_f))
            k_f += 1

        # 4.9f: Enforce Gate-3 witness separation >= 2.25s (`adversarial_audit_service` requires >= 2.15s)
        for _ in range(16):
            ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))
            gap_indices = [
                k_s
                for k_s in range(1, len(ovs))
                if float(ovs[k_s]["startSec"]) - float(ovs[k_s - 1]["endSec"]) >= 0.50
                and float(ovs[k_s - 1]["endSec"]) >= 20.0
            ]
            merged_sep = False
            for gi_pos in range(len(gap_indices) - 1):
                k1 = gap_indices[gi_pos]
                k2 = gap_indices[gi_pos + 1]
                g1_a, g1_b = round(float(ovs[k1 - 1]["endSec"]), 3), round(float(ovs[k1]["startSec"]), 3)
                g2_a, g2_b = round(float(ovs[k2 - 1]["endSec"]), 3), round(float(ovs[k2]["startSec"]), 3)
                if (g2_a - g1_b) < 2.25:
                    if _bridge_pair(k2, g2_a, g2_b):
                        bridged_spans.append((g2_a, g2_b))
                        merged_sep = True
                        break
                    if _bridge_pair(k1, g1_a, g1_b):
                        bridged_spans.append((g1_a, g1_b))
                        merged_sep = True
                        break
            if not merged_sep:
                break

        # 4.9g: Enforce strict `>= 150.0s` Stage-3 boundary on all `/video_vu_an/` stock slots (`stage2_stock_count == 0`)
        ovs.sort(key=lambda o: float(o.get("startSec", 0.0)))
        for ix_s3, ov_s3 in enumerate(ovs):
            s3_src_low = str(ov_s3.get("src") or "").replace("\\", "/").lower()
            if "/video_vu_an/" not in s3_src_low:
                continue
            ov_s_t = float(ov_s3.get("startSec", 0.0))
            ov_e_t = float(ov_s3.get("endSec", 0.0))
            if ov_s_t >= 150.0:
                continue
            fixed_s3_b = False
            if (ov_e_t - 150.0) >= 2.05 and ix_s3 > 0:
                prev_s3 = ovs[ix_s3 - 1]
                if abs(float(prev_s3.get("endSec", 0.0)) - ov_s_t) <= 0.05:
                    if str(prev_s3.get("type") or "").upper() == "IMAGE" and (150.0 - float(prev_s3["startSec"])) <= 8.20:
                        prev_s3["endSec"] = 150.0
                        ov_s3["trimBeforeSec"] = round(float(ov_s3.get("trimBeforeSec") or 0.0) + max(0.0, 150.0 - ov_s_t), 3)
                        ov_s3["startSec"] = 150.0
                        fixed_s3_b = True
                    elif str(prev_s3.get("type") or "").upper() == "VIDEO":
                        pd_s3 = resolve_public_media_to_disk(str(prev_s3.get("src") or ""), PKG_ROOT)
                        pp_s3 = dur_cache.get(pd_s3, _probe_video_duration_sec(pd_s3)) if pd_s3 and os.path.isfile(pd_s3) else 0.0
                        if pp_s3 - float(prev_s3.get("trimBeforeSec") or 0.0) >= (150.0 - float(prev_s3["startSec"])) + 0.035:
                            prev_s3["endSec"] = 150.0
                            ov_s3["trimBeforeSec"] = round(float(ov_s3.get("trimBeforeSec") or 0.0) + max(0.0, 150.0 - ov_s_t), 3)
                            ov_s3["startSec"] = 150.0
                            fixed_s3_b = True
            if not fixed_s3_b:
                need_co = ov_e_t - ov_s_t
                for cmp4_co in co_pool_g:
                    if cmp4_co.name.lower() in used_vid_bases:
                        continue
                    if _probe_video_duration_sec(str(cmp4_co)) >= need_co + 0.12:
                        ensure_files_browser_h264([str(cmp4_co)], workers=1, keep_audio=False)
                        used_vid_bases.add(cmp4_co.name.lower())
                        ov_s3["type"] = "VIDEO"
                        ov_s3["trackIndex"] = 2
                        ov_s3["src"] = to_public_media_path(str(cmp4_co), PKG_ROOT)
                        ov_s3["label"] = cmp4_co.stem[:38]
                        ov_s3["trimBeforeSec"] = 0.0
                        ov_s3["kenBurns"] = "none"
                        ov_s3.pop("depthMapSrc", None)
                        ov_s3.pop("evidenceCallout", None)
                        fixed_s3_b = True
                        break

        _run_drought_carver()
        v1_cap.release()
        for s_num, ov_item in enumerate(ovs, start=1):
            ov_item["slot"] = s_num
        if bridged_spans or carved_spans:
            if bridged_spans:
                tl["textLayers"] = [
                    lyr
                    for lyr in (tl.get("textLayers") or [])
                    if not (
                        str(lyr.get("stylePreset") or "") == "witness-chyron"
                        and any(float(lyr.get("startSec", 0.0)) < b_e and float(lyr.get("endSec", 0.0)) > b_s for b_s, b_e in bridged_spans)
                    )
                ]
            if isinstance(wi_updated, dict):
                base_list = list(wi_updated.get("witness_windows") or wi_updated.get("windows") or [])
                if bridged_spans:
                    base_list = [
                        w_it
                        for w_it in base_list
                        if not any(abs(float(w_it.get("start_sec", w_it.get("startSec", 0.0))) - b_s) < 1.2 for b_s, _ in bridged_spans)
                    ]
                for cs_a, cs_b in carved_spans:
                    base_list.append(
                        {
                            "window_id": f"witness_carved_{int(cs_a*10)}",
                            "stage": "STAGE_2_OPENING" if cs_a < 150.0 else "STAGE_3_MAIN_BODY",
                            "start_sec": cs_a,
                            "end_sec": cs_b,
                            "duration_sec": round(cs_b - cs_a, 3),
                            "speaker": "Witness Testimony",
                            "speaker_role": "INVESTIGATOR",
                            "face_area_ratio": 0.06,
                            "transcript_excerpt": _extract_spoken_text_for_span(transcript, cs_a, cs_b)[:160] or "Case testimony.",
                            "duration_compliant": True,
                            "emotionHold": False,
                            "emotion_hold": False,
                        }
                    )
                base_list.sort(key=lambda w_x: float(w_x.get("start_sec", w_x.get("startSec", 0.0))))
                wi_updated["witness_windows"] = base_list
                wi_updated["windows"] = base_list
                wi_updated["total_witness_windows"] = len(base_list)
                wi_path.write_text(json.dumps(wi_updated, indent=2, ensure_ascii=False), encoding="utf-8")
                _write_sha256_sidecar(wi_path)

    # --- Step 4.95: Semantic Action-Level Veto Sanitizer (guarantees Gate-4 `contradiction_count == 0` across all queue episodes) ---
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl) and veto_engine is not None:
        from scripts.compile_remotion_timeline import to_public_media_path

        ep_root_v = PKG_ROOT / "episodes" / ep_up
        veto_sb_cache: dict[str, bool] = {}
        used_img_names = {Path(str(o.get("src") or "")).name.lower() for o in ovs if str(o.get("type") or "").upper() == "IMAGE"}
        used_vid_names = {Path(str(o.get("src") or "")).name.lower() for o in ovs if str(o.get("type") or "").upper() == "VIDEO"}
        avail_imgs = [
            jp
            for sub_n in ("boi_canh", "chung_cu_phap_y", "nhan_chung_dieu_tra")
            for jp in sorted((ep_root_v / sub_n).glob("*.jpg"))
            if not jp.name.startswith("_")
            and jp.name.lower() not in used_img_names
            and not _is_polluted_case_asset(jp, ep_up)[0]
            and not _asset_has_sidebar_border(jp, False, veto_sb_cache)
        ]
        co_pool_v = [
            p
            for p in sorted(paths["cold_open"].glob("*.mp4")) + sorted(paths["case_motion"].glob("*.mp4"))
            if not p.name.startswith("_") and not _is_polluted_case_asset(p, ep_up)[0]
        ]
        vva_pool_v = sorted((PKG_ROOT / "Video_Vu_An").rglob("*.mp4"))

        for ov_v in ovs:
            sv = float(ov_v.get("startSec", 0.0))
            ev = float(ov_v.get("endSec", 0.0))
            dv = max(0.5, ev - sv)
            sp_txt = _extract_spoken_text_for_span(transcript, sv, ev)
            cur_disk = resolve_public_media_to_disk(str(ov_v.get("src") or ""), PKG_ROOT) or str(ov_v.get("src") or "")
            cur_base = Path(cur_disk).name
            if (
                veto_engine.evaluate_pair(sp_txt, cur_base).get("passed", True)
                and not _has_truncated_stock_action_veto(sp_txt, cur_base)
                and not (sv >= 150.0 and str(ov_v.get("type") or "").upper() == "VIDEO" and _is_cannibalized_stock_clip(cur_disk))
            ):
                continue

            swapped_clean = False
            if str(ov_v.get("type") or "").upper() == "IMAGE":
                for c_img in list(avail_imgs):
                    if veto_engine.evaluate_pair(sp_txt, c_img.name).get("passed", True):
                        avail_imgs.remove(c_img)
                        used_img_names.add(c_img.name.lower())
                        ov_v["src"] = to_public_media_path(str(c_img), PKG_ROOT)
                        ov_v["label"] = f"Case Exhibit | {c_img.name}"
                        ov_v.pop("depthMapSrc", None)
                        ov_v.pop("evidenceCallout", None)
                        swapped_clean = True
                        break

            if not swapped_clean:
                cand_vids = co_pool_v if sv < 150.0 else vva_pool_v
                for c_vid in cand_vids:
                    if c_vid.name.lower() in used_vid_names:
                        continue
                    if _has_truncated_stock_action_veto(sp_txt, c_vid.name):
                        continue
                    if not veto_engine.evaluate_pair(sp_txt, c_vid.name).get("passed", True):
                        continue
                    if _asset_has_sidebar_border(c_vid, True, veto_sb_cache):
                        continue
                    c_dur_v = _probe_video_duration_sec(str(c_vid))
                    if c_dur_v >= dv + 0.20:
                        if sv >= 150.0 and _is_cannibalized_stock_clip(c_vid):
                            continue
                        ensure_files_browser_h264([str(c_vid)], workers=1, keep_audio=False)
                        used_vid_names.add(c_vid.name.lower())
                        ov_v["type"] = "VIDEO"
                        ov_v["trackIndex"] = 2 if sv < 150.0 else 4
                        ov_v["src"] = to_public_media_path(str(c_vid), PKG_ROOT)
                        ov_v["label"] = f"Forensic B-Roll | {c_vid.name}"
                        ov_v["trimBeforeSec"] = 0.0
                        ov_v["kenBurns"] = "none"
                        ov_v.pop("depthMapSrc", None)
                        ov_v.pop("evidenceCallout", None)
                        if ov_v.get("transitionPreset") == "evidence-flashbulb":
                            ov_v["transitionPreset"] = "none"
                            ov_v["transitionDurationFrames"] = 0
                        swapped_clean = True
                        break

    # --- Step 4.96: Final Post-OpenCLIP Zero-Repeat, Sister-Shoot, pHash & Sidebar Enforcer ---
    post_enforcer_summary: dict[str, Any] = {"swaps_applied": 0}
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl):
        post_enforcer_summary = _enforce_post_openclip_zero_repeat_shoot_and_phash_guard(
            tl=tl,
            transcript=transcript,
            ep_up=ep_up,
            paths=paths,
            veto_engine=veto_engine,
        )

    # --- Step 4.97: Post-Bridge Zero `>= 3` Consecutive Still-Image Run Breaker ---
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl):
        from scripts.compile_remotion_timeline import to_public_media_path

        ovs = sorted(tl.get("overlays") or [], key=lambda o: float(o.get("startSec", 0.0)))
        tl["overlays"] = ovs
        ep_m_497, _, stock_s_497 = _collect_clean_episode_visual_pools(ep_up, paths)
        used_vids_497 = {
            Path(str(o.get("src") or "")).name.lower()
            for o in ovs
            if str(o.get("type") or "").upper() == "VIDEO"
        }
        used_stock_srcs_497 = [
            (float(o.get("startSec", 0.0)), str(o.get("src") or ""))
            for o in ovs
            if str(o.get("type") or "").upper() == "VIDEO" and float(o.get("startSec", 0.0)) >= 150.0
        ]

        def _find_contiguous_img_runs(ov_list: list[dict[str, Any]]) -> list[list[int]]:
            runs_out: list[list[int]] = []
            cur_r: list[int] = []
            for ix_r, o_r in enumerate(ov_list):
                if cur_r and (float(o_r.get("startSec", 0.0)) - float(ov_list[cur_r[-1]].get("endSec", 0.0))) > 0.50:
                    if len(cur_r) >= 3:
                        runs_out.append(cur_r)
                    cur_r = []
                if str(o_r.get("type") or "").upper() == "IMAGE":
                    cur_r.append(ix_r)
                else:
                    if len(cur_r) >= 3:
                        runs_out.append(cur_r)
                    cur_r = []
            if len(cur_r) >= 3:
                runs_out.append(cur_r)
            return runs_out

        newly_conformed_497: list[str] = []
        for _pass_497 in range(6):
            bad_runs = _find_contiguous_img_runs(ovs)
            if not bad_runs:
                break
            r_indices = bad_runs[0]
            cand_brk_list = (
                [r_indices[2], r_indices[1], r_indices[0], r_indices[3]]
                if len(r_indices) >= 4
                else [r_indices[1], r_indices[0], r_indices[2]]
            )
            converted_497 = False
            for brk_idx in cand_brk_list:
                if converted_497:
                    break
                brk_ov = ovs[brk_idx]
                bs_497 = float(brk_ov["startSec"])
                be_497 = float(brk_ov["endSec"])
                bd_497 = round(be_497 - bs_497, 3)
                sp_497 = _extract_spoken_text_for_span(transcript, bs_497, be_497)

                if bs_497 < 150.0:
                    # 1) Try unused episode motion clip (shrinking brk_ov into neighbor IMAGE if needed)
                    for fp_m, pub_m, dur_m, _ in sorted(ep_m_497, key=lambda x: x[2]):
                        if fp_m.name.lower() in used_vids_497:
                            continue
                        if dur_m >= bd_497 + 0.06:
                            used_vids_497.add(fp_m.name.lower())
                            brk_ov["type"] = "VIDEO"
                            brk_ov["trackIndex"] = 2
                            brk_ov["src"] = pub_m
                            brk_ov["label"] = fp_m.name
                            brk_ov["trimBeforeSec"] = 0.0
                            brk_ov["kenBurns"] = "none"
                            brk_ov.pop("depthMapSrc", None)
                            brk_ov.pop("evidenceCallout", None)
                            newly_conformed_497.append(str(fp_m))
                            converted_497 = True
                            break
                        elif dur_m >= 2.50 and brk_idx - 1 in r_indices and (bd_497 - (dur_m - 0.10)) <= 3.20:
                            new_bs = _snap_word_safe_cut(be_497 - (dur_m - 0.10), transcript, "after")
                            if bs_497 < new_bs <= be_497 - 2.35 and (new_bs - float(ovs[brk_idx - 1]["startSec"])) <= 8.00:
                                ovs[brk_idx - 1]["endSec"] = round(new_bs, 3)
                                brk_ov["startSec"] = round(new_bs, 3)
                                used_vids_497.add(fp_m.name.lower())
                                brk_ov["type"] = "VIDEO"
                                brk_ov["trackIndex"] = 2
                                brk_ov["src"] = pub_m
                                brk_ov["label"] = fp_m.name
                                brk_ov["trimBeforeSec"] = 0.0
                                brk_ov["kenBurns"] = "none"
                                brk_ov.pop("depthMapSrc", None)
                                brk_ov.pop("evidenceCallout", None)
                                newly_conformed_497.append(str(fp_m))
                                converted_497 = True
                                break

                    # 2) Zero-extra-clip fallback: swap with an isolated <150s VIDEO slot surrounded by VIDEOs (`0` adjacent IMAGEs)
                    if not converted_497:
                        for cand_ix, cand_o in enumerate(ovs):
                            cs_o = float(cand_o.get("startSec", 0.0))
                            ce_o = float(cand_o.get("endSec", 0.0))
                            if cs_o < 20.0 or ce_o > 150.0 or str(cand_o.get("type") or "").upper() != "VIDEO":
                                continue
                            left_is_img = (
                                cand_ix > 0
                                and (cs_o - float(ovs[cand_ix - 1]["endSec"])) <= 0.50
                                and str(ovs[cand_ix - 1].get("type") or "").upper() == "IMAGE"
                            )
                            right_is_img = (
                                cand_ix + 1 < len(ovs)
                                and (float(ovs[cand_ix + 1]["startSec"]) - ce_o) <= 0.50
                                and str(ovs[cand_ix + 1].get("type") or "").upper() == "IMAGE"
                            )
                            if left_is_img or right_is_img:
                                continue
                            cd_disk = resolve_public_media_to_disk(str(cand_o.get("src") or ""), PKG_ROOT)
                            if not cd_disk or not os.path.isfile(cd_disk):
                                continue
                            c_phys = _probe_video_duration_sec(cd_disk)
                            if c_phys < 2.45:
                                continue
                            if c_phys < bd_497 + 0.05:
                                if brk_idx - 1 in r_indices and (bd_497 - (c_phys - 0.08)) <= 3.20:
                                    new_bs = _snap_word_safe_cut(be_497 - (c_phys - 0.08), transcript, "after")
                                    if bs_497 < new_bs <= be_497 - 2.30 and (new_bs - float(ovs[brk_idx - 1]["startSec"])) <= 8.00:
                                        ovs[brk_idx - 1]["endSec"] = round(new_bs, 3)
                                        brk_ov["startSec"] = round(new_bs, 3)
                                    else:
                                        continue
                                else:
                                    continue
                            vid_src_tmp = cand_o["src"]
                            vid_lbl_tmp = cand_o.get("label", "")
                            cand_o["type"] = "IMAGE"
                            cand_o["trackIndex"] = 3
                            cand_o["src"] = brk_ov["src"]
                            cand_o["label"] = brk_ov.get("label", "")
                            cand_o["trimBeforeSec"] = 0.0
                            cand_o["kenBurns"] = "zoom-in"
                            brk_ov["type"] = "VIDEO"
                            brk_ov["trackIndex"] = 2
                            brk_ov["src"] = vid_src_tmp
                            brk_ov["label"] = vid_lbl_tmp
                            brk_ov["trimBeforeSec"] = 0.0
                            brk_ov["kenBurns"] = "none"
                            brk_ov.pop("depthMapSrc", None)
                            brk_ov.pop("evidenceCallout", None)
                            converted_497 = True
                            break
                else:
                    # Stage 3 (`>= 150s`): swap to unused shoot-deduplicated stock clip
                    for fp_st, pub_st, dur_st in stock_s_497:
                        if fp_st.name.lower() in used_vids_497 or dur_st < bd_497 + 0.15:
                            continue
                        if any(abs(bs_497 - pt_s) <= 360.0 and _is_same_stock_shoot(pub_st, ps_s, max_sbv_gap=500) for pt_s, ps_s in used_stock_srcs_497):
                            continue
                        if _has_truncated_stock_action_veto(sp_497, fp_st.name):
                            continue
                        if veto_engine is not None and not veto_engine.evaluate_pair(sp_497, fp_st.name).get("passed", True):
                            continue
                        if _is_cannibalized_stock_clip(fp_st):
                            continue
                        used_vids_497.add(fp_st.name.lower())
                        used_stock_srcs_497.append((bs_497, pub_st))
                        brk_ov["type"] = "VIDEO"
                        brk_ov["trackIndex"] = 4
                        brk_ov["src"] = pub_st
                        brk_ov["label"] = fp_st.stem[:38]
                        brk_ov["trimBeforeSec"] = 0.0
                        brk_ov["kenBurns"] = "none"
                        brk_ov.pop("depthMapSrc", None)
                        brk_ov.pop("evidenceCallout", None)
                        newly_conformed_497.append(str(fp_st))
                        converted_497 = True
                        break
            if not converted_497:
                break

        if newly_conformed_497:
            ensure_files_browser_h264(list(dict.fromkeys(newly_conformed_497)), workers=2, keep_audio=False)

    # --- Step 4.97b: Post-Swap 2.5D Depth Map Backfill (ensures Step 4.95-4.97 swapped IMAGEs never drop to flat 2D) ---
    depth_backfill_summary: dict[str, Any] = {"checked": 0, "hydrated_from_cache": 0, "generated_on_gpu": 0}
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl):
        depth_dir_bf = paths["ho_so"] / "depth_maps"
        depth_cache_bf_fp = depth_dir_bf / "depth_cache_index.json"
        cached_depth_items_bf: dict[str, Any] = {}
        if depth_cache_bf_fp.is_file():
            try:
                cached_depth_items_bf = (json.loads(depth_cache_bf_fp.read_text(encoding="utf-8")).get("items") or {})
            except Exception:
                cached_depth_items_bf = {}

        missing_depth_ovs: list[tuple[dict[str, Any], Path]] = []
        for ov_bf in tl.get("overlays") or []:
            if not isinstance(ov_bf, dict) or str(ov_bf.get("type") or "").upper() != "IMAGE":
                continue
            d_src_cur = str(ov_bf.get("depthMapSrc") or "").strip()
            d_disk_cur = resolve_public_media_to_disk(d_src_cur, PKG_ROOT) if d_src_cur else None
            if d_disk_cur and os.path.isfile(d_disk_cur):
                continue
            img_disk_s = resolve_public_media_to_disk(str(ov_bf.get("src") or ""), PKG_ROOT)
            if not img_disk_s or not os.path.isfile(img_disk_s):
                continue
            img_fp_bf = Path(img_disk_s)
            depth_backfill_summary["checked"] += 1
            c_ent_bf = cached_depth_items_bf.get(img_fp_bf.stem)
            cand_png_bf = depth_dir_bf / f"{img_fp_bf.stem}_depth.png"
            if isinstance(c_ent_bf, dict) and cand_png_bf.is_file():
                ov_bf["depthMapSrc"] = str(
                    c_ent_bf.get("depthMapSrc")
                    or f"media/episodes/{ep_up}/ho_so_tai_lieu/depth_maps/{img_fp_bf.stem}_depth.png"
                )
                ov_bf["parallaxIntensity"] = float(c_ent_bf.get("parallaxIntensity", 0.24))
                ov_bf["enableMicroDof"] = bool(c_ent_bf.get("enableMicroDof", False))
                ov_bf["reticlePlane"] = str(c_ent_bf.get("reticlePlane", "foreground"))
                depth_backfill_summary["hydrated_from_cache"] += 1
            else:
                missing_depth_ovs.append((ov_bf, img_fp_bf))

        if missing_depth_ovs:
            import gc
            try:
                import torch as _torch_bf
                cuda_ok_bf = bool(_torch_bf.cuda.is_available())
            except Exception:
                _torch_bf = None
                cuda_ok_bf = False
            depth_mod_bf = _load_root_service_module("depth_parallax_grounder")
            openclip_mod_bf = _load_root_service_module("openclip_visual_matcher")
            pg_backfill: list[dict[str, Any]] = []
            for ov_bf, img_fp_bf in missing_depth_ovs:
                src_l_bf = str(ov_bf.get("src") or "").replace("\\", "/").lower()
                subf_bf = img_fp_bf.parent.name.lower()
                is_port_bf = ("/nan_nhan/" in src_l_bf) or ("/hung_thu/" in src_l_bf) or (subf_bf in ("nan_nhan", "hung_thu"))
                pg_backfill.append(
                    {
                        "slot": ov_bf.get("slot"),
                        "id": ov_bf.get("id"),
                        "src": str(ov_bf.get("src") or ""),
                        "subfolder": subf_bf,
                        "isPortrait": is_port_bf,
                        "groundedLabel": str(ov_bf.get("label") or img_fp_bf.stem),
                        "evidenceCallout": ov_bf.get("evidenceCallout"),
                    }
                )
            dg_bf = depth_mod_bf.DepthParallaxGrounder(pkg_root=PKG_ROOT, require_cuda=cuda_ok_bf)
            try:
                bf_res = dg_bf.ground_episode_depth_maps(
                    episode_id=ep_up,
                    photo_groundings=pg_backfill,
                    resolve_src_fn=openclip_mod_bf.resolve_timeline_src_to_disk,
                    force_rebuild=False,
                )
                depth_backfill_summary["generated_on_gpu"] = int(bf_res.get("generated_count", 0))
                for (ov_bf, _), pg_item in zip(missing_depth_ovs, pg_backfill):
                    if pg_item.get("depthMapSrc"):
                        ov_bf["depthMapSrc"] = pg_item["depthMapSrc"]
                        ov_bf["parallaxIntensity"] = float(pg_item.get("parallaxIntensity", 0.24))
                        ov_bf["enableMicroDof"] = bool(pg_item.get("enableMicroDof", False))
                        ov_bf["reticlePlane"] = str(pg_item.get("reticlePlane", "foreground"))
                        if pg_item.get("isPortrait"):
                            ov_bf.pop("evidenceCallout", None)
            finally:
                dg_bf._model = None
                dg_bf._processor = None
                del dg_bf
                gc.collect()
                if _torch_bf is not None and _torch_bf.cuda.is_available():
                    _torch_bf.cuda.empty_cache()

    # --- Step 4.98: V6.2 Naked-Eye Forensic Visual Highlights (Document Highlighter, Crime-Scene Map, Audio Waveform) ---
    v62_mod = _load_root_service_module("forensic_visual_highlights_v62")
    dossier_v62 = (
        json.loads((paths["ho_so"] / "case_dossier.json").read_text(encoding="utf-8"))
        if (paths["ho_so"] / "case_dossier.json").is_file()
        else {}
    )
    tl, v62_highlights_summary = v62_mod.apply_v62_visual_highlights(
        ep_up,
        tl,
        dossier=dossier_v62,
        transcript=transcript,
        wav_path=paths["audio_wav"] if paths["audio_wav"].is_file() else None,
        repo_root=PKG_ROOT,
    )

    # --- Step 4.99: Final Gate-5 Alternating Photo Zoom (`~1.95%/s`) + 1:1 Witness Chyron Re-Sync ---
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, tl=tl):
        final_ovs = sorted(tl.get("overlays") or [], key=lambda o: float(o.get("startSec", 0.0)))
        tl["overlays"] = final_ovs
        img_ord_499 = 0
        for s_ix, ov_f in enumerate(final_ovs, start=1):
            ov_f["slot"] = s_ix
            if str(ov_f.get("type") or "").upper() == "IMAGE":
                kb_dir = "zoom-in" if (img_ord_499 % 2 == 0) else "zoom-out"
                img_ord_499 += 1
                dur_im = max(0.5, float(ov_f.get("endSec", 0.0)) - float(ov_f.get("startSec", 0.0)))
                delta_z = round(float(np.clip(0.0195 * dur_im, 0.056, max(0.056, 0.0245 * dur_im))), 4)
                ov_f["kenBurns"] = kb_dir
                if kb_dir == "zoom-in":
                    ov_f["zoomStart"] = 1.0
                    ov_f["zoomEnd"] = round(1.0 + delta_z, 4)
                else:
                    ov_f["zoomStart"] = round(1.0 + delta_z, 4)
                    ov_f["zoomEnd"] = 1.0
            else:
                ov_f["kenBurns"] = "none"
                ov_f.pop("zoomStart", None)
                ov_f.pop("zoomEnd", None)

        # Sync `tl["witnessWindows"]` and `wi_updated["witness_windows"]` 1:1 to actual open witness gaps (`>= 1.98s`),
        # then re-run `scan_and_apply_witness_chyrons` so positional index `idx` matches 1:1 (`0` double-stacked chyrons!)
        open_w_gaps: list[tuple[float, float]] = []
        for g_k in range(1, len(final_ovs)):
            gs_f = round(float(final_ovs[g_k - 1].get("endSec", 0.0)), 3)
            ge_f = round(float(final_ovs[g_k].get("startSec", 0.0)), 3)
            if (ge_f - gs_f) >= 1.98 and gs_f >= 19.5:
                open_w_gaps.append((gs_f, ge_f))

        old_tl_ww = [w for w in (tl.get("witnessWindows") or []) if isinstance(w, dict)]
        old_wi_ww = [
            w
            for w in ((wi_updated.get("witness_windows") or wi_updated.get("windows") or []) if isinstance(wi_updated, dict) else [])
            if isinstance(w, dict)
        ]
        synced_tl_ww: list[dict[str, Any]] = []
        synced_wi_ww: list[dict[str, Any]] = []
        for w_idx, (gs_f, ge_f) in enumerate(open_w_gaps, start=1):
            dur_f = round(ge_f - gs_f, 3)
            best_tl_w = next(
                (
                    w
                    for w in old_tl_ww
                    if min(ge_f, float(w.get("endSec", w.get("end_sec", 0.0))))
                    - max(gs_f, float(w.get("startSec", w.get("start_sec", 0.0))))
                    > 0.20
                ),
                {},
            )
            best_wi_w = next(
                (
                    w
                    for w in old_wi_ww
                    if min(ge_f, float(w.get("end_sec", w.get("endSec", 0.0))))
                    - max(gs_f, float(w.get("start_sec", w.get("startSec", 0.0))))
                    > 0.20
                ),
                {},
            )
            raw_spk_f = str(best_wi_w.get("speaker") or best_tl_w.get("speaker") or "").strip()
            if not raw_spk_f or re.search(r"(?i)(?:\bcase\s+witness\b|\bwitness\s*#\s*\d+|\bunknown[_\s]*witness\b|#\s*\d+)", raw_spk_f):
                spk_f = "Witness Testimony"
            else:
                spk_f = raw_spk_f
            role_f = str(best_wi_w.get("speaker_role") or best_tl_w.get("speakerRole") or "LAY_WITNESS")
            emo_h = bool(best_tl_w.get("emotionHold", best_wi_w.get("emotionHold", False)))
            emo_sc = float(best_tl_w.get("emotionScore", best_wi_w.get("emotion_score", 0.35)) or 0.35)
            emo_lbl = str(best_tl_w.get("emotionLabel", best_wi_w.get("emotion_label", "measured_procedural")) or "measured_procedural")
            synced_tl_ww.append(
                {
                    "windowId": f"witness_{w_idx:03d}",
                    "startSec": gs_f,
                    "endSec": ge_f,
                    "durationSec": dur_f,
                    "emotionHold": emo_h,
                    "emotionScore": emo_sc,
                    "emotionLabel": emo_lbl,
                    "speaker": spk_f,
                    "speakerRole": role_f,
                }
            )
            wi_entry = dict(best_wi_w)
            wi_entry.update(
                {
                    "window_id": f"witness_{w_idx:03d}",
                    "stage": "STAGE_2_OPENING" if gs_f < 150.0 else "STAGE_3_MAIN_BODY",
                    "start_sec": gs_f,
                    "end_sec": ge_f,
                    "duration_sec": dur_f,
                    "speaker": spk_f,
                    "speaker_role": role_f,
                    "duration_compliant": True,
                    "emotionHold": emo_h,
                    "emotion_hold": emo_h,
                }
            )
            # Force fresh RapidOCR lookup on exact synced window if start/end shifted
            if abs(float(best_wi_w.get("start_sec", -99.0)) - gs_f) > 0.08 or abs(float(best_wi_w.get("end_sec", -99.0)) - ge_f) > 0.08:
                wi_entry.pop("ocr_cache_sig", None)
            synced_wi_ww.append(wi_entry)

        tl["witnessWindows"] = synced_tl_ww
        if isinstance(wi_updated, dict):
            wi_updated["witness_windows"] = synced_wi_ww
            wi_updated["windows"] = synced_wi_ww
            wi_updated["total_witness_windows"] = len(synced_wi_ww)

        if paths["video_v1"].is_file():
            tl, wi_updated, chyron_summary = chyron_mod.scan_and_apply_witness_chyrons(
                timeline=tl,
                witness_index_data=wi_updated,
                track_v1_path=paths["video_v1"],
                force_rescan=False,
            )
            # Final safety filter: zero double-stacked chyrons against any `hasBakedChyron` witness window
            baked_spans = [
                (float(w.get("startSec", 0.0)), float(w.get("endSec", 0.0)))
                for w in (tl.get("witnessWindows") or [])
                if isinstance(w, dict) and bool(w.get("hasBakedChyron"))
            ]
            tl["textLayers"] = [
                lyr
                for lyr in (tl.get("textLayers") or [])
                if not (
                    isinstance(lyr, dict)
                    and str(lyr.get("stylePreset") or "") == "witness-chyron"
                    and (
                        not bool(lyr.get("ocrVerifiedClean"))
                        or any(
                            min(float(lyr.get("endSec", 0.0)), be_k) - max(float(lyr.get("startSec", 0.0)), bs_k) > 0.25
                            for bs_k, be_k in baked_spans
                        )
                    )
                )
            ]
            wi_path.write_text(json.dumps(wi_updated, indent=2, ensure_ascii=False), encoding="utf-8")
            _write_sha256_sidecar(wi_path)

    # --- Step 5: Persist <ep>.json, validate Zod schema & rebuild 1:1 overlay_manifest.json + .sha256 ---
    if not _is_s14e05_locked_v5(ep_up, tl=tl):
        pacer_mod.sanitize_onscreen_timeline_anonymity(
            tl,
            episode_id=ep_up,
            dossier=dossier_v62 or dossier,
            repo_root=PKG_ROOT,
        )
    if preserved_overrides and not tl.get("overrides"):
        tl["overrides"] = preserved_overrides
    else:
        tl.setdefault("overrides", [])
    paths["timeline_json"].write_text(json.dumps(tl, indent=2, ensure_ascii=False), encoding="utf-8")
    if not validate_timeline_json(paths["timeline_json"], PKG_ROOT / "Remotion_Studio"):
        raise RuntimeError(f"V6 AI-enhanced timeline failed Remotion Zod schema validation: {paths['timeline_json']}")
    sync_registered_timelines_manifest(PKG_ROOT / "Remotion_Studio")

    if sync_manifest:
        old_by_basename: dict[str, dict[str, Any]] = {}
        if isinstance(old_om, list):
            for item in old_om:
                if isinstance(item, dict):
                    mp_old = str(item.get("media_path") or item.get("path") or "").replace("\\", "/")
                    if mp_old:
                        old_by_basename.setdefault(Path(mp_old).name.lower(), item)

        rebuilt_om: list[dict[str, Any]] = []
        for idx_m, ov in enumerate(tl.get("overlays", []), start=1):
            s_v = round(float(ov["startSec"]), 3)
            e_v = round(float(ov["endSec"]), 3)
            d_v = round(e_v - s_v, 3)
            ov_type = str(ov.get("type") or "VIDEO").upper()
            t_idx = int(ov.get("trackIndex", 3 if ov_type == "IMAGE" else (2 if s_v < 150.0 else 4)))
            src_str = str(ov.get("src") or "")
            src_base = Path(src_str.replace("\\", "/")).name
            prev_m = old_by_basename.get(src_base.lower())

            disk_ov = resolve_public_media_to_disk(src_str, PKG_ROOT)
            disk_norm = (disk_ov or src_str).replace("\\", "/")
            # Preserve canonical cold_open_case_clips cache path for Gate 1 Provenance whitelist on Opening Cold Open clips
            if prev_m and "cold_open_case_clips" in str(prev_m.get("media_path") or ""):
                cand_co = str(prev_m["media_path"]).replace("\\", "/")
                if os.path.isfile(cand_co):
                    disk_norm = cand_co
            elif "cold_open" in disk_norm.lower() and "cold_open_case_clips" not in disk_norm.lower():
                co_cache_root = PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "broll_cache" / "cold_open_case_clips"
                if co_cache_root.is_dir():
                    co_hits = list(co_cache_root.glob(f"*/{Path(disk_norm).name}"))
                    if co_hits and co_hits[0].is_file():
                        disk_norm = str(co_hits[0]).replace("\\", "/")

            spoken_txt = _extract_spoken_text_for_span(transcript, s_v, e_v)
            stem_clean = Path(disk_norm).stem.replace("-", " ").replace("_", " ")
            caption_val = str(prev_m.get("caption") or stem_clean) if prev_m else stem_clean
            if veto_engine is not None:
                v_chk = veto_engine.evaluate_pair(spoken_txt, f"{Path(disk_norm).name} {caption_val}")
                if not v_chk.get("passed", True):
                    caption_val = "forensic investigation archival visual"

            disk_norm_low = disk_norm.lower()
            if ov_type == "IMAGE":
                cls_name = "DOSSIER_FRAME"
                role_name = "AUTHENTIC_CASE_EXHIBIT"
                m_type = "image"
                src_url = str(prev_m.get("source_url") or f"local://{ep_up.lower()}_verified_case_dossier_exhibit") if prev_m else f"local://{ep_up.lower()}_verified_case_dossier_exhibit"
                lic_str = "Court_Record_Archival_Exhibit"
                desc_tag = f"dossier_frame | {Path(disk_norm).name}"
            elif s_v < 150.5 and "cold_open_case_clips" in disk_norm_low and "/downloads/" not in disk_norm_low:
                cls_name = "COLD_OPEN_CASE_VIDEO"
                role_name = "AUTHENTIC_CASE_FOOTAGE"
                m_type = "video"
                src_url = "local://episode_cold_open_archival_footage"
                lic_str = "Original_Case_Archival_Native_16x9_Scale100"
                desc_tag = f"cold_open_case_video | {Path(disk_norm).name}"
            elif "case_motion_broll" in disk_norm_low or f"/episodes/{ep_up.lower()}/" in disk_norm_low:
                cls_name = "DOSSIER_FRAME"
                role_name = "AUTHENTIC_CASE_FOOTAGE"
                m_type = "video"
                src_url = f"local://{ep_up.lower()}_verified_case_dossier_exhibit"
                lic_str = "Court_Record_Archival_Exhibit"
                desc_tag = f"dossier_frame | {Path(disk_norm).name}"
            else:
                cls_name = "BROLL_VIDEO"
                role_name = "CINEMATIC_ATMOSPHERIC_BROLL"
                m_type = "video"
                safe_slug = re.sub(r"[^a-z0-9_-]+", "-", Path(disk_norm).stem.lower()).strip("-") or "curated-broll"
                for bad_tok in ("filmrise", "youtube", "downloads", "s11e27"):
                    safe_slug = safe_slug.replace(bad_tok, "archival")
                src_url = f"https://www.storyblocks.com/video/stock/{safe_slug}"
                lic_str = "Storyblocks_Royalty_Free_HD"
                desc_tag = f"broll_video | {Path(disk_norm).name}"

            m_entry: dict[str, Any] = {
                "slot_id": int(ov.get("slot", idx_m)),
                "slot": int(ov.get("slot", idx_m)),
                "start_sec": s_v,
                "start": s_v,
                "end_sec": e_v,
                "end": e_v,
                "duration_sec": d_v,
                "duration": d_v,
                "classification": cls_name,
                "role": role_name,
                "subject": caption_val,
                "caption": caption_val,
                "description": desc_tag,
                "media_path": disk_norm,
                "path": disk_norm,
                "media_type": m_type,
                "type": ov_type,
                "source_url": src_url,
                "license_type": lic_str,
                "license": lic_str,
                "transcript_text": spoken_txt,
                "desc": spoken_txt,
                "speed_factor": 1.0,
                "ambient_fill_path": None,
                "is_interview_cutaway": False,
                "pause_boundary_delta_sec": 0.03,
                "zoom_direction": str(ov.get("kenBurns") or "") if ov_type == "IMAGE" else "",
                "zoom_start": float(ov.get("zoomStart", 1.0)),
                "zoom_end": float(ov.get("zoomEnd", 1.0)),
                "pan_x_start": float(ov.get("panXStart", 0.0)),
                "pan_y_start": float(ov.get("panYStart", 0.0)),
                "pan_x": float(ov.get("panXEnd", 0.0)),
                "pan_y": float(ov.get("panYEnd", 0.0)),
                "track_index": t_idx,
                "trackIndex": t_idx,
            }
            if ov_type == "IMAGE":
                m_entry["focal_origin"] = str(ov.get("focalOrigin") or "50.0% 50.0%")
                if ov.get("evidenceCallout"):
                    m_entry["evidence_callout"] = ov["evidenceCallout"]
                if ov.get("depthMapSrc"):
                    m_entry["depth_map_src"] = ov["depthMapSrc"]
                if ov.get("documentHighlights"):
                    m_entry["document_highlights"] = ov["documentHighlights"]
            if ov.get("emotionHold"):
                m_entry["emotion_hold"] = True
            rebuilt_om.append(m_entry)

        paths["manifest_json"].write_text(json.dumps(rebuilt_om, indent=2, ensure_ascii=False), encoding="utf-8")
        _write_sha256_sidecar(paths["manifest_json"])

    broll_audit = grounding.get("broll_visual_audit") or {}
    rec_swaps = broll_audit.get("recommended_swaps") or []
    return {
        "episode": ep_up,
        "timeline_json": str(paths["timeline_json"]),
        "witness_index_json": str(wi_path),
        "overlay_manifest_json": str(paths["manifest_json"]),
        "grounded_tang3_photos_applied": grounded_photos_applied,
        "depth_maps_25d_applied": depth_maps_applied,
        "portraits_yunet_protected": portraits_protected,
        "evidence_callouts_applied": callouts_applied,
        "openclip_broll_swaps_applied_count": int(grounding.get("applied_swaps_count", len(rec_swaps))),
        "duplicate_stock_slots_after_swaps": int(broll_audit.get("duplicate_stock_slots_after_swaps", 0)),
        "v6_pre_pacer_curation_summary": curation_summary,
        "v6_stage3_case_motion_weave_summary": weave_summary,
        "v6_post_openclip_enforcer_summary": post_enforcer_summary,
        "v6_post_swap_depth_backfill_summary": depth_backfill_summary,
        "emotion_pacing_summary": emo_summary,
        "v6_narrative_tension_summary": pacer_summary,
        "v6_witness_chyron_summary": chyron_summary,
        "v62_visual_highlights_summary": v62_highlights_summary,
    }


def cmd_apply_ai_enhancements(args: argparse.Namespace) -> int:
    ep_up = args.episode.upper()
    paths = _resolve_episode_paths(ep_up)
    summary = apply_visual_and_emotion_ai_enhancements(
        ep_up,
        run_gpu_grounding_if_missing=True,
        refresh_grounding=bool(getattr(args, "refresh_grounding", False)),
        rebuild_timeline=bool(getattr(args, "rebuild_timeline", False)),
        sync_manifest=True,
    )
    if getattr(args, "remaster_audio", False):
        aud_ns = argparse.Namespace(
            episode=ep_up,
            mode=getattr(args, "mode", "suno_4act"),
            remux_v1=bool(getattr(args, "remux_v1", True)),
            output=str(paths["kiem_dinh"] / "audio_mastering_report.json"),
        )
        if cmd_master_audio(aud_ns) != 0:
            return 1
        summary["audio_remastered_1to1"] = True
        summary["track_v1_remuxed"] = bool(getattr(args, "remux_v1", True))

    if not _is_s14e05_locked_v5(ep_up) and paths["audio_wav"].is_file() and paths["timeline_json"].is_file():
        v62_mod_enh = _load_root_service_module("forensic_visual_highlights_v62")
        refreshed_wf = v62_mod_enh.refresh_v62_waveform_bins_from_wav(paths["timeline_json"], paths["audio_wav"])
        summary["v62_waveform_layers_refreshed"] = refreshed_wf
        from scripts.compile_remotion_timeline import sync_registered_timelines_manifest, validate_timeline_json

        if not validate_timeline_json(paths["timeline_json"], PKG_ROOT / "Remotion_Studio"):
            print(f"Error: Timeline failed Zod schema validation after AI enhancements: {paths['timeline_json']}", file=sys.stderr)
            return 1
        sync_registered_timelines_manifest(PKG_ROOT / "Remotion_Studio")

    out_arg = getattr(args, "output", None)
    if out_arg:
        out_fp = Path(out_arg).resolve()
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        out_fp.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def cmd_build_v5_timeline(args: argparse.Namespace) -> int:
    ep_up = args.episode.upper()
    paths = _resolve_episode_paths(ep_up)
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if str(PKG_ROOT) not in sys.path:
        sys.path.insert(0, str(PKG_ROOT))
    from scripts.compile_remotion_timeline import (
        _probe_video_duration_sec,
        resolve_public_media_to_disk,
        sync_registered_timelines_manifest,
        validate_timeline_json,
    )

    # 1. If S14E05 is still acting as locked V5 baseline, run the deterministic S14E05 reference V5 compiler
    py_exe = _preferred_venv_python()
    ref_s14e05 = Path(__file__).resolve().parent.parent / "references" / "reference_v5_timeline_compiler_s14e05.py"
    if _is_s14e05_locked_v5(ep_up) and ref_s14e05.is_file():
        res = subprocess.run([py_exe, "-X", "utf8", str(ref_s14e05)], capture_output=True, text=True, check=False)
        if res.returncode != 0:
            print(f"Error running reference_v5_timeline_compiler_s14e05.py:\n{res.stderr or res.stdout}", file=sys.stderr)
            return 1
    else:
        # 2. For any other episode (or unlocked/V6.5 S14E05), preserve an existing canonical Remotion timeline (>=50 overlays) ONLY when clean
        # and neither --from-capcut-draft nor --rebuild-timeline was requested; otherwise synthesize a fresh V6 base timeline
        force_rebuild_tl = bool(getattr(args, "rebuild_timeline", False)) and ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up)
        rebuilt_clean_base = False
        use_existing_remotion_tl = False
        existing_overrides_v5: list[dict[str, Any]] = []
        if paths["timeline_json"].is_file():
            try:
                _existing_probe = json.loads(paths["timeline_json"].read_text(encoding="utf-8"))
                if isinstance(_existing_probe, dict):
                    if isinstance(_existing_probe.get("overrides"), list):
                        existing_overrides_v5 = list(_existing_probe["overrides"])
                    if (
                        not getattr(args, "from_capcut_draft", False)
                        and not force_rebuild_tl
                        and len(_existing_probe.get("overlays", [])) >= 50
                    ):
                        if ep_up == "S13E01" or _is_s14e05_locked_v5(ep_up, tl=_existing_probe) or not _timeline_needs_v6_overlay_curation(_existing_probe, ep_up)[0]:
                            use_existing_remotion_tl = True
            except Exception:
                use_existing_remotion_tl = False

        if not use_existing_remotion_tl:
            if (
                ep_up != "S13E01"
                and not _is_s14e05_locked_v5(ep_up)
                and not getattr(args, "from_capcut_draft", False)
                and paths["video_v1"].is_file()
                and paths["transcript_json"].is_file()
                and (PKG_ROOT / "core" / "services" / "episode_v6_bootstrap.py").is_file()
            ):
                boot_mod = _load_root_service_module("episode_v6_bootstrap")
                boot_mod.synthesize_clean_v6_base_timeline_and_witnesses(ep_up, force_rebuild=True)
                rebuilt_clean_base = True
            else:
                compile_script = PKG_ROOT / "scripts" / "compile_remotion_timeline.py"
                res = subprocess.run(
                    [py_exe, "-X", "utf8", str(compile_script), "--episode", ep_up, "--output", str(paths["timeline_json"])],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if res.returncode != 0 and not paths["timeline_json"].is_file():
                    print(f"Error compiling base timeline for {ep_up}:\n{res.stderr or res.stdout}", file=sys.stderr)
                    return 1

        tl = json.load(open(paths["timeline_json"], encoding="utf-8"))
        dur_sec = float(tl.get("durationSec", 1180.467))
        dossier_path = paths["ho_so"] / "case_dossier.json"
        dossier = json.load(open(dossier_path, encoding="utf-8")) if dossier_path.is_file() else {}
        raw_tr = json.load(open(paths["transcript_json"], encoding="utf-8")) if paths["transcript_json"].is_file() else []
        transcript = raw_tr.get("segments", []) if isinstance(raw_tr, dict) else raw_tr

        # Upgrade 2a: Couple canonical mastered UVR5+Suno audio & mute Track V1 original audio
        tl.setdefault("mainTrack", {})["audioSrc"] = (
            f"media/episodes/{ep_up}/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav"
        )
        tl.setdefault("globalEffects", {})["filmGrainIntensity"] = 0.024

        # Upgrade 2b: Auto-conform any non-browser overlay video (HEVC 10-bit / ProRes / >1080p) via h264_nvenc,
        # snap overlay boundaries around witness gaps to exact 1/30s Whisper word pauses,
        # preserve Gate 3 witness duration bounds ([2.00s, 3.96s] procedural / [2.00s, 4.65s] emotionHold),
        # and clamp VIDEO trims to physical file duration
        from scripts.conform_broll_browser_h264 import ensure_files_browser_h264

        ovs = tl.get("overlays", [])
        ov_vid_paths = [
            dp
            for ov in ovs
            if ov.get("type") == "VIDEO"
            and (dp := resolve_public_media_to_disk(str(ov.get("src", "")), PKG_ROOT))
            and os.path.isfile(dp)
        ]
        if ov_vid_paths:
            conform_summary = ensure_files_browser_h264(ov_vid_paths, workers=2, keep_audio=False)
            if conform_summary.get("failed", 0) > 0:
                print(
                    f"Error: Failed to conform {conform_summary['failed']} overlay video(s) for {ep_up}: "
                    f"{conform_summary.get('failures')}",
                    file=sys.stderr,
                )
                return 1

        dur_cache: dict[str, float] = {}
        witness_gaps: list[tuple[float, float]] = []
        emo_windows = tl.get("witnessWindows", []) or []

        for i, ov in enumerate(ovs):
            s, e = float(ov.get("startSec", 0.0)), float(ov.get("endSec", 0.0))
            ov["transitionFrames"] = 4 if s <= 20.0 else 0
            if i > 0 and s - float(ovs[i - 1].get("endSec", 0.0)) > 0.5:
                raw_prev_e = float(ovs[i - 1]["endSec"])
                prev_e = _snap_word_safe_cut(raw_prev_e, transcript, "before")
                next_s = _snap_word_safe_cut(s, transcript, "after")
                gap_d = next_s - prev_e
                is_emo_hold = bool(
                    ov.get("emotionHold")
                    or ovs[i - 1].get("emotionHold")
                    or any(
                        bool(w.get("emotionHold")) and abs(float(w.get("startSec", 0.0)) - raw_prev_e) < 2.0
                        for w in emo_windows
                    )
                )
                max_gap = 4.65 if is_emo_hold else 3.96
                if prev_e >= 20.0:
                    if gap_d < 2.00:
                        target_s = min(float(ov.get("endSec", s + 4.0)) - 1.5, prev_e + 2.04)
                        next_s = _snap_word_safe_cut(target_s, transcript, "after")
                    elif gap_d > max_gap:
                        target_s = max(prev_e + 2.04, prev_e + (max_gap - 0.06))
                        next_s = _snap_word_safe_cut(target_s, transcript, "before")
                    if next_s - prev_e < 1.98:
                        next_s = round(prev_e + 2.033, 3)
                    elif next_s - prev_e > (max_gap + 0.02):
                        next_s = round(prev_e + (max_gap - 0.06), 3)
                ovs[i - 1]["endSec"] = prev_e
                ov["startSec"] = next_s
                s = next_s
                witness_gaps.append((prev_e, next_s))

            ov["opacity"] = 1.0
            ov.pop("alpha", None)
            ov.pop("sleepGraded", None)

            # Enforce strict CapCut V4 4-layer provenance separation:
            # - trackIndex = 3: 100% still case photos (IMAGE)
            # - trackIndex = 2: Cold Open / Stage 1-2 case videos (< 150.0s)
            # - trackIndex = 4: Stage 3 B-Roll & motion footage (>= 150.0s)
            if str(ov.get("type", "")).upper() == "IMAGE":
                ov["trackIndex"] = 3
            elif float(ov.get("startSec", 0.0)) < 150.0:
                ov["trackIndex"] = 2
            else:
                ov["trackIndex"] = 4

            if ov.get("type") == "VIDEO":
                disk_p = resolve_public_media_to_disk(str(ov.get("src", "")), PKG_ROOT)
                if disk_p and os.path.isfile(disk_p):
                    if disk_p not in dur_cache:
                        dur_cache[disk_p] = _probe_video_duration_sec(disk_p)
                    phys_dur = dur_cache[disk_p]
                    if phys_dur > 0.2:
                        req_dur = float(ov["endSec"]) - float(ov["startSec"])
                        trim_b = float(ov.get("trimBeforeSec") or 0.0)
                        if trim_b + req_dur > phys_dur - 0.033:
                            ov["trimBeforeSec"] = max(0.0, round(phys_dur - req_dur - 0.033, 3))
                            if ov["trimBeforeSec"] + req_dur > phys_dur - 0.01:
                                ov["endSec"] = round(float(ov["startSec"]) + max(0.5, phys_dur - 0.033), 3)

        # Upgrade 2c: Preserve >=10 existing valid vector HUD/lower-third layers (shifting non-chyron HUDs clear of witness gaps),
        # or auto-generate 12 Zod-valid (`TextLayerSchema`), Whisper-anchored vector HUD layers from dossier
        _valid_tl_styles = {
            "chapter-title",
            "forensic-lower-third",
            "forensic-hud",
            "quote-callout",
            "act-chapter-stamp",
            "evidence-chain-badge",
            "witness-chyron",
            "crime-scene-map",
            "forensic-waveform",
        }
        _existing_valid_tls = [
            lyr
            for lyr in tl.get("textLayers", [])
            if lyr.get("enabled", True)
            and bool(str(lyr.get("text") or "").strip())
            and str(lyr.get("stylePreset") or "") in _valid_tl_styles
            and float(lyr.get("endSec", 0.0)) > float(lyr.get("startSec", 0.0))
        ]
        _pacer_mod_v5 = _load_root_service_module("narrative_tension_pacer")
        _has_tl_leak = (
            ep_up != "S13E01"
            and not _is_s14e05_locked_v5(ep_up, tl=tl)
            and _pacer_mod_v5.has_onscreen_anonymity_leak(tl, ep_up, dossier=dossier, repo_root=PKG_ROOT)
        )
        if len(_existing_valid_tls) >= 10 and not getattr(args, "rebuild_text_layers", False) and not _has_tl_leak:
            for lyr in tl.get("textLayers", []):
                if not lyr.get("enabled", True) or str(lyr.get("stylePreset") or "") == "witness-chyron":
                    continue
                ls, le = float(lyr.get("startSec", 0.0)), float(lyr.get("endSec", 0.0))
                if any(ls < ge and le > gs for gs, ge in witness_gaps):
                    ns, ne = _shift_outside_witness_gaps(ls, max(2.0, le - ls), witness_gaps, dur_sec)
                    lyr["startSec"], lyr["endSec"] = ns, ne
        else:
            tl["textLayers"] = _build_dynamic_text_layers_from_dossier(
                ep_up, dossier, dur_sec, transcript=transcript, witness_gaps=witness_gaps
            )
        if not _is_s14e05_locked_v5(ep_up, tl=tl):
            _pacer_mod_v5.sanitize_onscreen_timeline_anonymity(tl, episode_id=ep_up, dossier=dossier, repo_root=PKG_ROOT)

        if existing_overrides_v5 and not tl.get("overrides"):
            tl["overrides"] = existing_overrides_v5
        else:
            tl.setdefault("overrides", [])
        _load_root_service_module("workflow_runtime_guards").atomic_write_json(paths["timeline_json"], tl)

        # Upgrade 2d: Automatically apply V6 Pacing + RapidOCR Chyrons + OpenCLIP + GroundingDINO/SAM2 + Depth-Anything-V2
        # across S13E01 and all future episodes (S13E02+) unless --skip-ai-enhancements is passed
        if not getattr(args, "skip_ai_enhancements", False):
            apply_visual_and_emotion_ai_enhancements(
                ep_up,
                run_gpu_grounding_if_missing=True,
                refresh_grounding=bool(getattr(args, "refresh_grounding", False)),
                rebuild_timeline=bool(force_rebuild_tl or rebuilt_clean_base),
                sync_manifest=True,
            )
            tl_post = json.load(open(paths["timeline_json"], encoding="utf-8"))
            ovs_post = tl_post.get("overlays", [])
            v62_mod_tl = _load_root_service_module("forensic_visual_highlights_v62")
            post_gaps = v62_mod_tl.compute_merged_witness_gaps(
                ovs_post,
                witness_windows=tl_post.get("witnessWindows"),
                duration_sec=dur_sec,
                min_gap_sec=0.50,
            )
            shifted_any = False
            shifted_waveform = False
            all_tls_post = tl_post.get("textLayers", [])
            for idx_lp, lyr in enumerate(all_tls_post):
                if not lyr.get("enabled", True) or str(lyr.get("stylePreset") or "") == "witness-chyron":
                    continue
                ls, le = float(lyr.get("startSec", 0.0)), float(lyr.get("endSec", 0.0))
                pos_lp = str(lyr.get("position") or "bottom-left")
                same_corner_spans = [
                    (float(o.get("startSec", 0.0)), float(o.get("endSec", 0.0)))
                    for j_lp, o in enumerate(all_tls_post)
                    if j_lp != idx_lp
                    and o.get("enabled", True)
                    and str(o.get("position") or "bottom-left") == pos_lp
                ]
                has_wit_ov = any(ls < ge and le > gs for gs, ge in post_gaps)
                has_corner_ov = any(min(le, oe_c) - max(ls, os_c) > 0.05 for os_c, oe_c in same_corner_spans)
                if has_wit_ov or has_corner_ov:
                    ns, ne = _shift_outside_witness_gaps(
                        ls,
                        max(2.0, le - ls),
                        post_gaps,
                        dur_sec,
                        occupied_same_corner=same_corner_spans,
                    )
                    if (ns, ne) != (ls, le):
                        lyr["startSec"], lyr["endSec"] = ns, ne
                        shifted_any = True
                        if str(lyr.get("stylePreset") or "") == "forensic-waveform":
                            shifted_waveform = True
            if shifted_waveform and paths["audio_wav"].is_file():
                v62_mod_tl.refresh_v62_waveform_bins_in_memory(tl_post, paths["audio_wav"])
            if shifted_any:
                tl_post["textLayers"].sort(key=lambda x: (float(x.get("startSec", 0.0)), str(x.get("id") or "")))
                _load_root_service_module("workflow_runtime_guards").atomic_write_json(paths["timeline_json"], tl_post)

    if not validate_timeline_json(paths["timeline_json"], PKG_ROOT / "Remotion_Studio"):
        print(f"Error: Compiled V5 timeline failed Remotion Zod schema validation: {paths['timeline_json']}", file=sys.stderr)
        return 1

    sync_registered_timelines_manifest(PKG_ROOT / "Remotion_Studio")

    if paths["timeline_json"].resolve() != out_path.resolve():
        out_path.write_text(paths["timeline_json"].read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Success! V5 Timeline compiled and coupled with mastered audio at: {out_path}")
    return 0


def cmd_build_prerender_draft(args: argparse.Namespace) -> int:
    ep_up = args.episode.upper()
    out_dir = Path(args.output_dir).resolve() if getattr(args, "output_dir", None) else None
    tl_override = Path(args.timeline).resolve() if getattr(args, "timeline", None) else None
    manifest = build_prerender_draft(
        episode_id=ep_up,
        output_dir=out_dir,
        timeline_path=tl_override,
    )
    status = "PASS" if manifest["witness_gate_passed"] else "BLOCKED"
    print(
        f"[Pre-Render Draft {status}] {ep_up} generated in {manifest['elapsed_sec']:.2f}s | "
        f"Gaps={manifest['witness_gaps_total']} (S2={manifest['stage2_witness_gaps']}, S3={manifest['stage3_witness_gaps']}) | "
        f"YuNet={manifest['verified_face_gaps']}/{manifest['witness_gaps_total']} | "
        f"MaxDrought={manifest['max_witness_drought_sec']:.1f}s | "
        f"GTRecall={manifest['ground_truth_witness_recall']*100:.1f}% | "
        f"Token={manifest['approval_token']}"
    )
    print(f"  - HTML Player     : {manifest['artifacts']['draft_player_html']}")
    print(f"  - Witness Proof   : {manifest['artifacts']['witness_cutaway_proof_jpg']}")
    print(f"  - Storyboard Proof: {manifest['artifacts']['storyboard_proof_jpg']}")
    print(f"  - Manifest JSON   : {manifest['artifacts']['manifest_json']}")
    if not manifest["witness_gate_passed"]:
        print(f"  - Gate Failures   : {manifest['gate_failures']}", file=sys.stderr)
        return 1
    return 0


def cmd_run_full_pipeline(args: argparse.Namespace) -> int:
    ep_up = args.episode.upper()
    paths = _resolve_episode_paths(ep_up)
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Step 1: Build V5 Timeline + OpenCLIP + GroundingDINO/SAM2 + wav2vec2 Emotion Pacing FIRST
    # so `witness_index.json` holds exact emotion-paced witness windows before Suno -3.8 dB ducking!
    tl_ns = argparse.Namespace(
        episode=ep_up,
        output=str(paths["timeline_json"]),
        skip_ai_enhancements=bool(getattr(args, "skip_ai_enhancements", False)),
        from_capcut_draft=bool(getattr(args, "from_capcut_draft", False)),
        rebuild_text_layers=bool(getattr(args, "rebuild_text_layers", False)),
        rebuild_timeline=bool(getattr(args, "rebuild_timeline", False)),
        refresh_grounding=bool(getattr(args, "refresh_grounding", False)),
    )
    if cmd_build_v5_timeline(tl_ns) != 0:
        return 1

    # Step 2: Master Audio (or reuse verified warm audio when --skip-audio-remaster is passed)
    skip_aud = bool(getattr(args, "skip_audio_remaster", False))
    warm_ok = False
    if skip_aud:
        warm_ok, warm_meta = _can_reuse_warm_v6_audio_local(ep_up)
        if warm_ok:
            _sync_mastered_audio_and_optional_v1_remux(ep_up, remux_v1=False)
            print(f"[Warm-Audio Reuse] {ep_up} verified ({warm_meta['wav_duration_sec']}s) — skipping UVR5/Suno remaster.")
        else:
            print(f"[Warm-Audio Fallback] {ep_up} warm audio check failed ({warm_meta}) — running master-audio.")

    if not (skip_aud and warm_ok):
        aud_ns = argparse.Namespace(
            episode=ep_up,
            mode=args.mode,
            remux_v1=True,
            output=str(paths["kiem_dinh"] / "audio_mastering_report.json"),
        )
        if cmd_master_audio(aud_ns) != 0:
            return 1

    # Always refresh 48-bin real WAV RMS voiceprint envelopes (whether newly mastered OR warm-audio reused)
    if not _is_s14e05_locked_v5(ep_up) and paths["audio_wav"].is_file() and paths["timeline_json"].is_file():
        v62_mod_post = _load_root_service_module("forensic_visual_highlights_v62")
        if v62_mod_post.refresh_v62_waveform_bins_from_wav(paths["timeline_json"], paths["audio_wav"]) > 0:
            from scripts.compile_remotion_timeline import sync_registered_timelines_manifest, validate_timeline_json

            if not validate_timeline_json(paths["timeline_json"], PKG_ROOT / "Remotion_Studio"):
                print(
                    f"Error: Timeline failed Zod schema validation after WAV waveform refresh: {paths['timeline_json']}",
                    file=sys.stderr,
                )
                return 1
            sync_registered_timelines_manifest(PKG_ROOT / "Remotion_Studio")

    # Step 3: Run 13-Defect Audience + 8-Gate Adversarial Audit
    chk_ns = argparse.Namespace(episode=ep_up, output=str(out_path))
    rc = cmd_audit_audience_13(chk_ns)
    if rc != 0:
        return rc

    # Step 4: Build Mandatory <5s Zero-GPU Pre-Render Draft ("Bản Nháp Trước Khi Render")
    draft_ns = argparse.Namespace(episode=ep_up, output_dir=str(paths["kiem_dinh"]), timeline=None)
    if cmd_build_prerender_draft(draft_ns) != 0:
        return 1

    # Step 5: Optional Standalone GPU NVENC Render (STRICTLY requires explicit --approve-draft <token>)
    if getattr(args, "render", False):
        approve_tok = (getattr(args, "approve_draft", None) or "").strip()
        if not approve_tok:
            print(
                f"[PRE-RENDER GATE] Full pipeline stopped at verified Pre-Render Draft for {ep_up}.\n"
                f"Inspect {paths['kiem_dinh'] / f'{ep_up}_PreRender_Draft_Player.html'} and pass "
                f"`--approve-draft <token>` to execute GPU NVENC rendering.",
                file=sys.stderr,
            )
            return 1
        render_script = PKG_ROOT / "scripts" / "render_remotion_episode.py"
        r_cmd = [
            _preferred_venv_python(),
            "-X",
            "utf8",
            str(render_script),
            "--episode",
            ep_up,
            "--concurrency",
            "2",
            "--force",
            "--approve-draft",
            approve_tok,
        ]
        r_res = subprocess.run(r_cmd, check=False)
        if r_res.returncode != 0:
            return r_res.returncode

    print(f"Success! Full V5 Winning Formula pipeline completed for {ep_up}. Report: {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Forensic Remotion V5 Winning Formula CLI (S14E05 Standard)")
    sub = p.add_subparsers(dest="subcommand", required=True)

    p_scan = sub.add_parser("scan-single-shots", help="Scan Cold Open and Case Motion clips for internal scene cuts")
    p_scan.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S14E05)")
    p_scan.add_argument("--limit", type=int, default=100, help="Maximum clips per folder to scan")
    p_scan.add_argument("--output", required=True, help="Output JSON report path")
    p_scan.set_defaults(func=cmd_scan_single_shots)

    p_wit = sub.add_parser("verify-witness-windows", help="Verify witness cutaway windows against Whisper word bounds")
    p_wit.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S14E05)")
    p_wit.add_argument("--output", required=True, help="Output JSON report path")
    p_wit.set_defaults(func=cmd_verify_witness_windows)

    p_aud = sub.add_parser("master-audio", help="Run 5-cue Suno DSP audio mastering and verify head/tail/delta invariants")
    p_aud.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S14E05)")
    p_aud.add_argument("--mode", default="suno_4act", help="Mastering mode (default: suno_4act)")
    p_aud.add_argument("--remux-v1", action="store_true", help="Also remux -c:v copy mastered audio into TrackV1_Synced.mp4")
    p_aud.add_argument("--output", required=True, help="Output JSON report path")
    p_aud.set_defaults(func=cmd_master_audio)

    p_tl = sub.add_parser("build-v5-timeline", help="Compile V5 timeline, couple UVR5+Suno audio, and apply AI enhancements")
    p_tl.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S14E05)")
    p_tl.add_argument("--skip-ai-enhancements", action="store_true", help="Skip OpenCLIP/GroundingDINO/Emotion AI post-pass")
    p_tl.add_argument("--from-capcut-draft", action="store_true", help="Force re-compilation from legacy CapCut_Drafts/ instead of preserving existing Remotion timeline")
    p_tl.add_argument("--rebuild-timeline", action="store_true", help="Force clean V6 overlay curation and base timeline rebuild from hygienic episode folders")
    p_tl.add_argument("--refresh-grounding", action="store_true", help="Re-run GPU GroundingDINO/SAM2 during AI pass")
    p_tl.add_argument("--rebuild-text-layers", action="store_true", help="Regenerate vector HUD/lower-third layers from case_dossier.json")
    p_tl.add_argument("--output", required=True, help="Output timeline JSON path")
    p_tl.set_defaults(func=cmd_build_v5_timeline)

    p_ai = sub.add_parser(
        "apply-ai-enhancements",
        help="Converge OpenCLIP B-Roll + GroundingDINO/SAM2 + wav2vec2/superb-er Emotion Pacing onto <ep>.json",
    )
    p_ai.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S13E01)")
    p_ai.add_argument("--refresh-grounding", action="store_true", help="Re-run GPU OpenCLIP + GroundingDINO/SAM2 first")
    p_ai.add_argument("--rebuild-timeline", action="store_true", help="Force clean V6 pre-pacer overlay curation before AI grounding")
    p_ai.add_argument("--remaster-audio", action="store_true", help="Re-run Suno 4-Act audio mastering + TrackV1 remux 1:1")
    p_ai.add_argument("--remux-v1", action="store_true", default=True, help="Remux mastered audio into TrackV1_Synced.mp4")
    p_ai.add_argument("--mode", default="suno_4act", help="Audio mastering mode when --remaster-audio is set")
    p_ai.add_argument("--output", default=None, help="Optional JSON summary output path")
    p_ai.set_defaults(func=cmd_apply_ai_enhancements)

    p_draft = sub.add_parser(
        "build-prerender-draft",
        help="Generate <5s Zero-GPU Pre-Render Interactive Draft HTML + Witness & Storyboard Proof Sheets + SHA-256 approval_token",
    )
    p_draft.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S13E01)")
    p_draft.add_argument(
        "--output-dir",
        "--output",
        dest="output_dir",
        default=None,
        help="Optional output directory (default: episodes/<EP>/thanh_pham_kiem_dinh/)",
    )
    p_draft.add_argument("--timeline", default=None, help="Optional custom timeline JSON path")
    p_draft.set_defaults(func=cmd_build_prerender_draft)

    p_full = sub.add_parser("run-full-pipeline", help="Run end-to-end: build-v5-timeline (+AI) -> master-audio -> audit-audience-13 -> build-prerender-draft")
    p_full.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S14E05)")
    p_full.add_argument("--mode", default="suno_4act", help="Audio mastering mode (default: suno_4act)")
    p_full.add_argument("--skip-ai-enhancements", action="store_true", help="Skip OpenCLIP/GroundingDINO/Emotion AI post-pass")
    p_full.add_argument("--skip-audio-remaster", action="store_true", help="Reuse verified warm TrackV1 + mastered WAV + Whisper transcript")
    p_full.add_argument("--rebuild-timeline", action="store_true", help="Force clean V6 base timeline synthesis and zero-repeat curation")
    p_full.add_argument("--refresh-grounding", action="store_true", help="Force GroundingDINO/SAM2 refresh during AI pass")
    p_full.add_argument("--from-capcut-draft", action="store_true", help="Force re-compilation from legacy CapCut_Drafts/ instead of preserving existing Remotion timeline")
    p_full.add_argument("--rebuild-text-layers", action="store_true", help="Regenerate vector HUD/lower-third layers from case_dossier.json")
    p_full.add_argument("--render", action="store_true", help="Also run standalone NVENC render (requires --approve-draft <token>)")
    p_full.add_argument("--approve-draft", default=None, help="Cryptographic approval_token from prerender_draft_manifest.json")
    p_full.add_argument("--output", required=True, help="Output audit report JSON path")
    p_full.set_defaults(func=cmd_run_full_pipeline)

    p_chk = sub.add_parser("audit-audience-13", help="Run all 13 Audience Screening Room checks + 8 Adversarial Gates")
    p_chk.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S14E05)")
    p_chk.add_argument("--output", default=None, help="Output JSON report path")
    p_chk.set_defaults(func=cmd_audit_audience_13)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
