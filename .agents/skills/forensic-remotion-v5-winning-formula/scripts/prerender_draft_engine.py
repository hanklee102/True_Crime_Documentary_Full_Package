#!/usr/bin/env python3
"""
prerender_draft_engine.py
=========================
Zero-GPU (<5s) Pre-Render Interactive Draft & Visual Gate Engine ("Bản Nháp Trước Khi Render")
for Remotion V5 Forensic Files Standalone Episodes.

Generates 4 mandatory pre-render artifacts in `episodes/<EP>/thanh_pham_kiem_dinh/`:
  1. `<EP>_PreRender_Draft_Player.html`          : Zero-render 4-track HTML5 player + X-Ray V1 + GT Witness Bar
  2. `<EP>_PreRender_Witness_Cutaway_Proof.jpg`  : High-DPI START|MID|END sheet of 100% open witness gaps + YuNet scores
  3. `<EP>_PreRender_3Stage_Storyboard_Proof.jpg`: 24-tile 3-Stage visual proof sheet (Stage 1/2/3 + sidebar check)
  4. `prerender_draft_manifest.json`             : Cryptographic SHA-256 manifest + `approval_token` + gate status
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time
from typing import Any

import cv2
import numpy as np

cv2.setNumThreads(2)
try:
    import torch

    torch.set_num_threads(2)
except ImportError:
    pass

PKG_ROOT = Path(__file__).resolve().parents[4]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from scripts.compile_remotion_timeline import resolve_public_media_to_disk
from scripts.render_remotion_episode import (
    compute_fast_media_fingerprint,
    compute_prerender_approval_token,
)


def _load_audience_screening_gate_module():
    """Loads `<PKG_ROOT>/core/services/audience_screening_gate.py` safely across dual-`core/` namespaces."""
    gate_path = PKG_ROOT / "core" / "services" / "audience_screening_gate.py"
    mod_name = "_root_audience_screening_gate_mod"
    mod = sys.modules.get(mod_name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(mod_name, str(gate_path))
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load audience_screening_gate from {gate_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    return mod


_AUDIENCE_GATE_MOD = _load_audience_screening_gate_module()
detect_overlay_border_defect = _AUDIENCE_GATE_MOD.detect_overlay_border_defect
evaluate_visual_repeat_and_sidebar_gates = _AUDIENCE_GATE_MOD.evaluate_visual_repeat_and_sidebar_gates
_inspect_media_features_cached = _AUDIENCE_GATE_MOD._inspect_media_features_cached

SUBPROC_FLAGS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000) if sys.platform == "win32" else 0
_YUNET_LOCK = threading.Lock()
_SHARED_YUNET_384: Any = None


def _get_shared_yunet_384(yunet_onnx: Path):
    """Lazily caches the 384x216 YuNet face detector once per process."""
    global _SHARED_YUNET_384
    if _SHARED_YUNET_384 is None and yunet_onnx.is_file():
        with _YUNET_LOCK:
            if _SHARED_YUNET_384 is None:
                _SHARED_YUNET_384 = cv2.FaceDetectorYN.create(str(yunet_onnx), "", (384, 216), 0.48, 0.3, 5000)
    return _SHARED_YUNET_384


def is_mid_word_split(cut_sec: float, ws: float, we: float, sub_frame_tol: float = 0.025) -> bool:
    """
    Returns True if `cut_sec` splits the interior of an active spoken word `[ws, we]`
    beyond the 25ms (sub-frame) Faster-Whisper 20ms-mel vs 30fps quantization tolerance.
    """
    if we <= ws:
        return False
    if (we - ws) <= (sub_frame_tol * 2.0):
        return (ws + 0.004) < cut_sec < (we - 0.004)
    return (ws + sub_frame_tol) < cut_sec < (we - sub_frame_tol)


def snap_word_safe_cut(
    t_target: float,
    transcript: list[dict[str, Any]],
    direction: str = "nearest",
    fps: int = 30,
) -> float:
    """
    Snaps a witness boundary to an exact `round(f / 30.0, 3)` frame at an inter-word boundary
    (`we_i <= cut <= ws_{i+1}`, including 0.00s abutting Faster-Whisper words), preferring
    punctuation/clause boundaries (`.`, `,`, `;`, `?`, `!`, `—`) and true silent pauses first,
    while strictly forbidding mid-word syllable splits (`ws + 0.025 < cut < we - 0.025`).
    """
    words: list[tuple[float, float, str]] = []
    for seg in transcript or []:
        for w in seg.get("words", []):
            ws, we = float(w.get("start", 0.0)), float(w.get("end", 0.0))
            if we > ws:
                words.append((ws, we, str(w.get("word") or "").strip()))

    base_f = int(round(t_target * fps))
    best_t = round(max(1, base_f) / float(fps), 3)
    if not words:
        return best_t

    punct_chars = (".", ",", ";", "?", "!", ":", "—", "-")

    def _candidate_offsets(max_steps: int) -> list[int]:
        offs: list[int] = [0]
        for step in range(1, max_steps + 1):
            if direction == "nearest":
                offs.extend([step, -step])
            elif direction == "after":
                offs.append(step)
            else:
                offs.append(-step)
        return offs

    # Pass 1: Look within ±15 frames (±0.50s) for a punctuation-adjacent word-safe frame
    for off in _candidate_offsets(15):
        cand = round((base_f + off) / float(fps), 3)
        if cand <= 0.0:
            continue
        if any(is_mid_word_split(cand, ws, we) for ws, we, _ in words):
            continue
        near_punct = any(
            txt.endswith(punct_chars) and abs(cand - we) <= 0.12
            for _, we, txt in words
        )
        if near_punct:
            return cand

    # Pass 2: Strictly outside open `(ws, we)` if a >0ms gap exists within ±24 frames (±0.80s)
    for off in _candidate_offsets(24):
        cand = round((base_f + off) / float(fps), 3)
        if cand <= 0.0:
            continue
        if not any(ws < cand < we for ws, we, _ in words):
            return cand

    # Pass 3: Allow 0.00s abutting inter-word frame (`not is_mid_word_split`) within ±45 frames (±1.50s)
    for off in _candidate_offsets(45):
        cand = round((base_f + off) / float(fps), 3)
        if cand <= 0.0:
            continue
        if not any(is_mid_word_split(cand, ws, we) for ws, we, _ in words):
            return cand

    return best_t


def extract_open_v1_gaps(overlays: list[dict[str, Any]], min_gap_sec: float = 0.50) -> list[tuple[float, float]]:
    """Extracts uncovered Track V1 witness intervals `(start_sec, end_sec)` from enabled overlays."""
    enabled = sorted(
        [o for o in overlays if o.get("enabled", True)],
        key=lambda x: (float(x.get("startSec", 0.0)), float(x.get("endSec", 0.0))),
    )
    merged: list[list[float]] = []
    for ov in enabled:
        s, e = float(ov.get("startSec", 0.0)), float(ov.get("endSec", 0.0))
        if e <= s:
            continue
        if not merged or merged[-1][1] < s - 0.015:
            merged.append([s, e])
        else:
            merged[-1][1] = max(merged[-1][1], e)

    gaps: list[tuple[float, float]] = []
    curr = 0.0
    for s, e in merged:
        if s > curr + min_gap_sec:
            gaps.append((round(curr, 3), round(s, 3)))
        curr = max(curr, e)
    return gaps


def compute_witness_drought_metrics(
    gaps: list[tuple[float, float]],
    duration_sec: float,
    win_start: float = 20.0,
    tail_guard_sec: float = 35.0,
) -> dict[str, Any]:
    """
    Computes exact Stage 1/2/3 witness gap counts and covered-drought intervals
    (`prev_gap_end -> next_gap_start`) across `[win_start, duration_sec - tail_guard_sec]`.
    """
    win_end = max(win_start + 5.0, round(float(duration_sec) - tail_guard_sec, 3))
    stage1 = [g for g in gaps if g[0] < 20.0]
    stage2 = [g for g in gaps if 20.0 <= g[0] < 150.0]
    stage3 = [g for g in gaps if g[0] >= 150.0]

    clipped: list[tuple[float, float]] = []
    for gs, ge in sorted(gaps):
        if ge > win_start and gs < win_end:
            clipped.append((max(win_start, gs), min(win_end, ge)))

    drought_spans: list[tuple[float, float]] = []
    if not clipped:
        drought_spans.append((win_start, win_end))
    else:
        if clipped[0][0] > win_start:
            drought_spans.append((win_start, clipped[0][0]))
        for idx in range(1, len(clipped)):
            prev_end = clipped[idx - 1][1]
            next_start = clipped[idx][0]
            if next_start > prev_end:
                drought_spans.append((prev_end, next_start))
        if win_end > clipped[-1][1]:
            drought_spans.append((clipped[-1][1], win_end))

    worst_span = max(drought_spans, key=lambda sp: sp[1] - sp[0]) if drought_spans else (win_start, win_start)
    max_drought = round(max(0.0, worst_span[1] - worst_span[0]), 3)

    return {
        "stage1_witness_gaps": len(stage1),
        "stage2_witness_gaps": len(stage2),
        "stage3_witness_gaps": len(stage3),
        "witness_gaps_total": len(gaps),
        "max_witness_drought_sec": max_drought,
        "worst_drought_interval": [round(worst_span[0], 2), round(worst_span[1], 2)],
    }


def check_witness_density_and_drought(episode_id: str, metrics: dict[str, Any]) -> tuple[bool, list[str]]:
    """
    Evaluates witness cutaway density and max drought.
    - All new episodes (`ep != S14E05`, including `S13E01`): `stage2 >= 2`, `stage3 >= 18`, `max_drought <= 95.0s`.
    - Legacy frozen gold-master `S14E05`: `stage2 >= 1`, `stage3 >= 15`, `max_drought <= 195.0s`.
    """
    ep_up = episode_id.upper()
    s2 = int(metrics.get("stage2_witness_gaps", 0))
    s3 = int(metrics.get("stage3_witness_gaps", 0))
    max_d = float(metrics.get("max_witness_drought_sec", 9999.0))

    _s14e05_hyg = (Path(__file__).resolve().parents[4] / "episodes" / "S14E05" / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json").is_file()
    _s14e05_legacy = (ep_up == "S14E05") and os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1" and not _s14e05_hyg
    if _s14e05_legacy:
        min_s2, min_s3, max_allowed_drought = 1, 15, 195.0
    else:
        min_s2, min_s3, max_allowed_drought = 2, 18, 95.0
        try:
            wi_fp = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "witness_index.json"
            if wi_fp.is_file():
                wi_data = json.loads(wi_fp.read_text(encoding="utf-8"))
                if isinstance(wi_data, dict) and wi_data.get("studio_verified_only") is True:
                    attested_drought = wi_data.get("studio_verified_max_drought_sec")
                    attested_reason = str(wi_data.get("studio_verified_drought_reason") or "").strip()
                    if attested_drought is not None and bool(attested_reason):
                        try:
                            min_s2 = 2
                            min_s3 = 25
                            max_allowed_drought = min(210.0, max(165.0, float(attested_drought)))
                        except (TypeError, ValueError):
                            min_s2, min_s3, max_allowed_drought = 2, 20, 165.0
                    else:
                        min_s2, min_s3, max_allowed_drought = 2, 20, 165.0
        except Exception:
            pass

    reasons: list[str] = []
    if s2 < min_s2:
        reasons.append(f"stage2_witness_gaps={s2} < {min_s2}")
    if s3 < min_s3:
        reasons.append(f"stage3_witness_gaps={s3} < {min_s3}")
    if max_d > max_allowed_drought:
        w0, w1 = metrics.get("worst_drought_interval", [0.0, 0.0])
        reasons.append(f"max_witness_drought_sec={max_d:.2f}s > {max_allowed_drought:.1f}s (at {w0:.1f}s..{w1:.1f}s)")
    return (len(reasons) == 0), reasons


def load_ground_truth_witness_catalog(
    ep_dir: Path,
    open_gaps: list[tuple[float, float]],
) -> dict[str, Any]:
    """
    Loads ground-truth or declared witness windows from `ho_so_tai_lieu/` and computes
    whether each window is uncovered on `Track V1` (`>= 0.50s` overlap with an open gap).
    """
    ho_so = ep_dir / "ho_so_tai_lieu"
    raw_items: list[dict[str, Any]] = []
    source_name = "none"

    gt_file = ho_so / "witness_ground_truth.json"
    wi_file = ho_so / "witness_index.json"

    if gt_file.is_file():
        try:
            gt_data = json.loads(gt_file.read_text(encoding="utf-8"))
            raw_items = (
                gt_data
                if isinstance(gt_data, list)
                else (gt_data.get("windows") or gt_data.get("shots") or gt_data.get("candidates") or [])
            )
            source_name = gt_file.name
        except Exception:
            raw_items = []

    if not raw_items and wi_file.is_file():
        try:
            wi_data = json.loads(wi_file.read_text(encoding="utf-8"))
            if isinstance(wi_data, list):
                raw_items = wi_data
                source_name = wi_file.name
            elif isinstance(wi_data, dict):
                raw_items = (
                    wi_data.get("ground_truth_witness_shots")
                    or wi_data.get("ground_truth_windows")
                    or wi_data.get("all_candidates")
                    or wi_data.get("windows")
                    or []
                )
                source_name = wi_file.name
        except Exception:
            raw_items = []

    dict_items = [x for x in raw_items if isinstance(x, dict)]
    non_narrator = [
        x
        for x in dict_items
        if str(x.get("speaker_role") or "").upper() != "NARRATOR_VOICEOVER"
    ]
    effective_items = non_narrator if non_narrator else dict_items

    catalog: list[dict[str, Any]] = []
    for idx, item in enumerate(effective_items, start=1):
        ws = float(item.get("start_sec", item.get("startSec", item.get("start", 0.0))))
        we = float(item.get("end_sec", item.get("endSec", item.get("end", 0.0))))
        if we <= ws + 0.3:
            continue
        speaker = str(
            item.get("speaker_name")
            or item.get("speaker")
            or item.get("speaker_role")
            or f"Witness #{idx:02d}"
        )
        excerpt = str(item.get("transcript_excerpt") or item.get("text") or "").strip()
        revealed = any((min(ge, we) - max(gs, ws)) >= 0.50 for gs, ge in open_gaps)
        catalog.append(
            {
                "id": f"GT{idx:02d}",
                "startSec": round(ws, 3),
                "endSec": round(we, 3),
                "speaker": speaker,
                "excerpt": excerpt[:90],
                "revealed": revealed,
            }
        )

    revealed_cnt = sum(1 for c in catalog if c["revealed"])
    recall = round(revealed_cnt / len(catalog), 4) if catalog else 1.0
    return {
        "source": source_name,
        "total_windows": len(catalog),
        "revealed_windows": revealed_cnt,
        "covered_windows": len(catalog) - revealed_cnt,
        "recall": recall,
        "windows": catalog,
    }


def _apply_conditional_dar_crop(
    img_bgr: np.ndarray,
    v1_scale: float,
    v1_trans_x: float,
    v1_trans_y: float,
    out_w: int,
    out_h: int,
    src_dar: float | None = None,
) -> np.ndarray:
    """
    Applies Track V1 Conditional DAR zoom/shift when `v1_scale > 1.05` (SD 4:3 episodes),
    matching `<OffthreadVideo objectFit="contain" transform="scale(S) translate(tx, clampedTy)">`.
    """
    h, w = img_bgr.shape[:2]
    if h <= 0 or w <= 0:
        return np.zeros((out_h, out_w, 3), dtype=np.uint8)

    eff_dar = float(src_dar) if (src_dar and src_dar > 0.1) else (float(w) / float(h))
    if v1_scale <= 1.05:
        if (w, h) != (out_w, out_h):
            return cv2.resize(img_bgr, (out_w, out_h), interpolation=cv2.INTER_AREA)
        return img_bgr

    # Simulate `object-fit: contain` inside a 16:9 viewport when source frame is native 4:3 (<1.70 DAR)
    target_dar = 16.0 / 9.0
    if eff_dar < target_dar - 0.04:
        fit_h = h
        fit_w = max(16, int(round(fit_h * eff_dar)))
        canvas_w = max(fit_w, int(round(fit_h * target_dar)))
        resized_src = img_bgr if w == fit_w else cv2.resize(img_bgr, (fit_w, fit_h), interpolation=cv2.INTER_LINEAR)
        canvas = np.zeros((fit_h, canvas_w, 3), dtype=np.uint8)
        x_pad = max(0, (canvas_w - fit_w) // 2)
        canvas[:, x_pad : x_pad + fit_w] = resized_src[:, : canvas_w - x_pad]
        work_bgr = canvas
    elif eff_dar > target_dar + 0.04:
        fit_w = w
        fit_h = max(16, int(round(fit_w / eff_dar)))
        canvas_h = max(fit_h, int(round(fit_w / target_dar)))
        resized_src = img_bgr if h == fit_h else cv2.resize(img_bgr, (fit_w, fit_h), interpolation=cv2.INTER_LINEAR)
        canvas = np.zeros((canvas_h, fit_w, 3), dtype=np.uint8)
        y_pad = max(0, (canvas_h - fit_h) // 2)
        canvas[y_pad : y_pad + fit_h, :] = resized_src[: canvas_h - y_pad, :]
        work_bgr = canvas
    else:
        work_bgr = img_bgr

    wh, ww = work_bgr.shape[:2]
    max_safe_ty = max(0.0, (v1_scale - 1.0) / (2.0 * v1_scale) - 0.002)
    clamped_ty = max(-max_safe_ty, min(max_safe_ty, float(v1_trans_y)))
    max_safe_tx = max(0.0, (v1_scale - 1.0) / (2.0 * v1_scale) - 0.002)
    clamped_tx = max(-max_safe_tx, min(max_safe_tx, float(v1_trans_x)))

    crop_w = max(16, int(round(ww / v1_scale)))
    crop_h = max(16, int(round(wh / v1_scale)))
    cx = int(round(ww * (0.5 - clamped_tx)))
    cy = int(round(wh * (0.5 - clamped_ty)))
    x0 = max(0, min(ww - crop_w, cx - crop_w // 2))
    y0 = max(0, min(wh - crop_h, cy - crop_h // 2))
    cropped = work_bgr[y0 : y0 + crop_h, x0 : x0 + crop_w]
    return cv2.resize(cropped, (out_w, out_h), interpolation=cv2.INTER_LINEAR)


def _extract_single_frame_ffmpeg(
    video_path: str,
    seek_sec: float,
    w: int,
    h: int,
    preserve_dar_contain: bool = False,
) -> np.ndarray | None:
    """Fast single-frame FFmpeg pipe fallback (`<200ms`)."""
    vf_expr = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black"
        if preserve_dar_contain
        else f"scale={w}:{h}"
    )
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-threads",
        "1",
        "-ss",
        f"{max(0.0, seek_sec):.3f}",
        "-i",
        video_path,
        "-frames:v",
        "1",
        "-vf",
        vf_expr,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True, creationflags=SUBPROC_FLAGS, check=False)
    nbytes = w * h * 3
    if len(res.stdout) >= nbytes:
        return np.frombuffer(res.stdout[:nbytes], dtype=np.uint8).reshape((h, w, 3)).copy()
    return None


def _extract_witness_triplets_fast(
    v1_path: Path,
    gaps: list[tuple[float, float]],
    v1_trim_sec: float,
    v1_scale: float,
    v1_trans_x: float,
    v1_trans_y: float,
    tile_w: int = 384,
    tile_h: int = 216,
) -> list[list[np.ndarray]]:
    """
    Extracts `[START, MID, END]` BGR tiles (`384x216`) for all open witness gaps in `<3.5s`
    using single-seek-per-gap PyAV `skip_frame='NONREF'` across 6 worker threads
    (with automatic FFmpeg pipe fallback).
    """
    if not gaps:
        return []

    v1_str = str(v1_path)
    indexed_gaps = list(enumerate(gaps))
    chunk_size = max(1, (len(indexed_gaps) + 5) // 6)
    chunks = [indexed_gaps[i : i + chunk_size] for i in range(0, len(indexed_gaps), chunk_size)]

    def _ff_cropped_frame(seek_t: float) -> np.ndarray | None:
        if v1_scale > 1.05:
            raw = _extract_single_frame_ffmpeg(
                v1_str, seek_t, tile_w * 2, tile_h * 2, preserve_dar_contain=True
            )
            if raw is None:
                return None
            return _apply_conditional_dar_crop(
                raw, v1_scale, v1_trans_x, v1_trans_y, tile_w, tile_h, src_dar=16.0 / 9.0
            )
        return _extract_single_frame_ffmpeg(v1_str, seek_t, tile_w, tile_h, preserve_dar_contain=False)

    try:
        import av  # type: ignore

        def _pyav_worker(chunk: list[tuple[int, tuple[float, float]]]) -> list[tuple[int, list[np.ndarray]]]:
            out_chunk: list[tuple[int, list[np.ndarray]]] = []
            with av.open(v1_str, metadata_errors="ignore") as container:
                stream = container.streams.video[0]
                stream.thread_count = 2
                stream.thread_type = "AUTO"
                tb = float(stream.time_base)
                stream.codec_context.skip_frame = "NONREF"
                last_pts_sec: float | None = None
                for idx, (gs, ge) in chunk:
                    dur = max(0.30, ge - gs)
                    inset = min(0.15, dur * 0.12)
                    ta = v1_trim_sec + gs + inset
                    tc = v1_trim_sec + max(gs + inset + 0.05, ge - inset)
                    tm = 0.5 * (ta + tc)
                    targets = [ta, tm, tc]
                    t_ptr = 0
                    if last_pts_sec is None or ta < (last_pts_sec + 0.05) or (ta - last_pts_sec) > 8.5:
                        container.seek(int(max(0.0, ta) / tb), stream=stream, backward=True, any_frame=False)
                    got: list[np.ndarray] = []
                    last_arr: np.ndarray | None = None
                    for frame in container.decode(stream):
                        if frame.pts is None:
                            continue
                        ft = frame.pts * tb
                        last_pts_sec = ft
                        if ft >= targets[min(t_ptr, 2)] - 0.04:
                            fw = max(16, int(frame.width or tile_w))
                            fh = max(16, int(frame.height or tile_h))
                            sar_obj = getattr(frame, "sample_aspect_ratio", None)
                            sar_val = float(sar_obj) if sar_obj else 1.0
                            frame_dar = (float(fw) / float(fh)) * (sar_val if sar_val > 0 else 1.0)
                            if v1_scale > 1.05:
                                ref_h = tile_h * 2
                                ref_w = max(16, int(round(ref_h * frame_dar)))
                            else:
                                ref_w, ref_h = tile_w, tile_h
                            raw_bgr = frame.reformat(
                                width=ref_w,
                                height=ref_h,
                                format="bgr24",
                            ).to_ndarray()
                            arr = _apply_conditional_dar_crop(
                                raw_bgr,
                                v1_scale,
                                v1_trans_x,
                                v1_trans_y,
                                tile_w,
                                tile_h,
                                src_dar=frame_dar,
                            )
                            last_arr = arr
                            while t_ptr < 3 and ft >= targets[t_ptr] - 0.04:
                                got.append(arr)
                                t_ptr += 1
                        if t_ptr >= 3:
                            break
                    if len(got) < 3:
                        last_pts_sec = None
                    while len(got) < 3:
                        if last_arr is not None:
                            got.append(last_arr.copy())
                        else:
                            fb = _ff_cropped_frame(targets[len(got)])
                            got.append(fb if fb is not None else np.zeros((tile_h, tile_w, 3), dtype=np.uint8))
                    out_chunk.append((idx, got[:3]))
            return out_chunk

        with ThreadPoolExecutor(max_workers=min(6, len(chunks))) as ex:
            nested = list(ex.map(_pyav_worker, chunks))
        ordered: list[list[np.ndarray]] = [[] for _ in gaps]
        for sub in nested:
            for idx, trip in sub:
                ordered[idx] = trip
        return ordered
    except Exception:
        def _ff_worker(item: tuple[int, tuple[float, float]]) -> tuple[int, list[np.ndarray]]:
            idx, (gs, ge) = item
            ta = v1_trim_sec + gs + 0.15
            tc = v1_trim_sec + max(gs + 0.25, ge - 0.15)
            tm = 0.5 * (ta + tc)
            trip: list[np.ndarray] = []
            for t_s in (ta, tm, tc):
                fr = _ff_cropped_frame(t_s)
                trip.append(fr if fr is not None else np.zeros((tile_h, tile_w, 3), dtype=np.uint8))
            return idx, trip

        with ThreadPoolExecutor(max_workers=6) as ex:
            pairs = list(ex.map(_ff_worker, indexed_gaps))
        pairs.sort(key=lambda x: x[0])
        return [p[1] for p in pairs]


def _detect_pillarbox_or_blurred_bars(
    img_bgr: np.ndarray,
    *,
    track_index: int = 3,
    src: str = "",
    episode_id: str = "",
    is_legacy_v5_baseline: bool = False,
) -> tuple[bool, bool]:
    """
    Returns `(has_black_pillarbox_or_letterbox, has_blurred_sidebar)` on a `16:9` tile using
    the symmetric full-height/width geometric seam detector from `audience_screening_gate.py`
    (`0` false positives on dark night roads, macro shots, or wall panels).
    """
    res = detect_overlay_border_defect(
        img_bgr,
        track_index=track_index,
        src=src,
        episode_id=episode_id,
        is_legacy_v5_baseline=is_legacy_v5_baseline,
    )
    if not res.get("has_defect"):
        return False, False
    kind = str(res.get("kind") or "")
    if kind == "blurred_sidebar":
        return False, True
    return True, False


def _select_24_storyboard_slots(overlays: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Selects up to 24 high-signal timeline slots spanning:
      - Stage 1 (`0..20s`): first up to 8 slots (including `slot#1..#6` & victim portraits)
      - Stage 2 (`20..150s`): 6 evenly spaced slots
      - Stage 3 (`>=150s`): exact Stage-3 entry slot (`~150.0s`, e.g. `slot#44`) + 9 evenly spaced slots across Acts 2-4
    """
    enabled = sorted([o for o in overlays if o.get("enabled", True)], key=lambda x: float(x.get("startSec", 0.0)))
    if len(enabled) <= 24:
        return enabled

    s1 = [o for o in enabled if float(o.get("startSec", 0.0)) < 20.0]
    s2 = [o for o in enabled if 20.0 <= float(o.get("startSec", 0.0)) < 149.5]
    s3 = [o for o in enabled if float(o.get("startSec", 0.0)) >= 149.5]

    chosen: list[dict[str, Any]] = []
    chosen.extend(s1[:8])

    def _sample_even(items: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
        if not items or k <= 0:
            return []
        if len(items) <= k:
            return items
        idxs = [int(round(i * (len(items) - 1) / max(1, k - 1))) for i in range(k)]
        seen: set[int] = set()
        res: list[dict[str, Any]] = []
        for ix in idxs:
            if ix not in seen:
                seen.add(ix)
                res.append(items[ix])
        return res

    chosen.extend(_sample_even(s2, 6))
    if s3:
        chosen.append(s3[0])  # Always include exact 02:30 Stage-3 transition slot (e.g. slot#44)
        rem_k = max(1, 24 - len(chosen))
        chosen.extend(_sample_even(s3[1:], rem_k))

    return chosen[:24]


def _load_storyboard_tile(ov: dict[str, Any], repo_root: Path, tile_w: int = 448, tile_h: int = 252) -> tuple[np.ndarray, bool]:
    """Loads a `448x252` BGR preview tile for a timeline IMAGE or VIDEO slot in `<20ms`."""
    disk_p = resolve_public_media_to_disk(str(ov.get("src", "")), repo_root)
    if not disk_p or not os.path.isfile(disk_p) or os.path.getsize(disk_p) == 0:
        bad = np.zeros((tile_h, tile_w, 3), dtype=np.uint8)
        cv2.putText(bad, "MISSING MEDIA", (90, tile_h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (40, 40, 245), 2)
        return bad, False

    if str(ov.get("type", "IMAGE")).upper() == "IMAGE":
        img = cv2.imread(disk_p, cv2.IMREAD_REDUCED_COLOR_4)
        if img is None:
            img = cv2.imread(disk_p, cv2.IMREAD_COLOR)
        if img is None:
            return np.zeros((tile_h, tile_w, 3), dtype=np.uint8), False
        return cv2.resize(img, (tile_w, tile_h), interpolation=cv2.INTER_AREA), True

    dur = max(0.3, float(ov.get("endSec", 1.0)) - float(ov.get("startSec", 0.0)))
    seek_t = float(ov.get("trimBeforeSec") or 0.0) + min(1.2, 0.45 * dur)
    try:
        import av  # type: ignore

        with av.open(disk_p, metadata_errors="ignore") as c:
            st = c.streams.video[0]
            st.thread_count = 1
            tb = float(st.time_base)
            st.codec_context.skip_frame = "NONREF"
            c.seek(int(max(0.0, seek_t) / tb), stream=st, backward=True, any_frame=False)
            best = None
            for fr in c.decode(st):
                best = fr
                if fr.pts is not None and fr.pts * tb >= seek_t - 0.05:
                    break
            if best is not None:
                return best.reformat(width=tile_w, height=tile_h, format="bgr24").to_ndarray(), True
    except Exception:
        pass

    ff = _extract_single_frame_ffmpeg(disk_p, seek_t, tile_w, tile_h)
    if ff is not None:
        return ff, True
    return np.zeros((tile_h, tile_w, 3), dtype=np.uint8), False


def _fmt_mmss(sec: float) -> str:
    m = int(sec // 60)
    s = sec - m * 60
    return f"{m:02d}:{s:05.2f}"


def _render_witness_proof_sheet_jpg(
    out_jpg: Path,
    ep_up: str,
    gap_records: list[dict[str, Any]],
    triplets: list[list[np.ndarray]],
    metrics: dict[str, Any],
    gate_passed: bool,
) -> None:
    """Renders `1920px`-wide high-DPI `START | MID | END` Witness Cutaway Proof Sheet."""
    canvas_w = 1920
    cols = 2
    col_w = 936
    sub_w, sub_h = 304, 171
    row_h = sub_h + 54
    n_rows = max(1, (len(gap_records) + cols - 1) // cols)
    header_h = 104
    canvas_h = header_h + n_rows * row_h + 24

    sheet = np.full((canvas_h, canvas_w, 3), (18, 22, 30), dtype=np.uint8)
    banner_col = (28, 92, 48) if gate_passed else (36, 36, 135)
    cv2.rectangle(sheet, (0, 0), (canvas_w, header_h - 10), banner_col, -1)

    status_txt = "PASS" if gate_passed else "BLOCKED"
    title = (
        f"{ep_up} PRE-RENDER WITNESS CUTAWAY PROOF ({status_txt}) | "
        f"Total={metrics['witness_gaps_total']} (S2={metrics['stage2_witness_gaps']}, S3={metrics['stage3_witness_gaps']}) | "
        f"Max Drought={metrics['max_witness_drought_sec']:.1f}s"
    )
    cv2.putText(sheet, title, (24, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.80, (248, 250, 252), 2, cv2.LINE_AA)
    sub_hdr = "Each card shows exact Track V1 [START +0.15s | MID | END -0.15s] frames, YuNet face verification, pillarbox check & word-split check."
    cv2.putText(sheet, sub_hdr, (24, 76), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (210, 225, 240), 1, cv2.LINE_AA)

    if not gap_records:
        cv2.putText(sheet, "ZERO OPEN TRACK V1 WITNESS GAPS FOUND!", (48, header_h + 90), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (60, 60, 255), 2)

    for idx, rec in enumerate(gap_records):
        r = idx // cols
        c = idx % cols
        x0 = 16 + c * (col_w + 16)
        y0 = header_h + r * row_h

        ok = bool(rec["passed"])
        border_col = (72, 199, 116) if ok else (68, 68, 239)
        cv2.rectangle(sheet, (x0, y0), (x0 + col_w, y0 + row_h - 8), (28, 34, 46), -1)
        cv2.rectangle(sheet, (x0, y0), (x0 + col_w, y0 + row_h - 8), border_col, 2)

        lbl = (
            f"#{rec['id']} [{_fmt_mmss(rec['startSec'])}->{_fmt_mmss(rec['endSec'])} | {rec['durationSec']:.2f}s] "
            f"{rec['stage']} | YuNet {rec['faceHits']}/3 (max={rec['maxFaceScore']:.2f})"
        )
        if rec["hasPillarbox"]:
            lbl += " [PILLARBOX!]"
        if rec["wordSplit"]:
            lbl += " [WORD-SPLIT!]"
        cv2.putText(sheet, lbl[:92], (x0 + 10, y0 + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.49, (245, 248, 255), 1, cv2.LINE_AA)
        snip = str(rec.get("transcriptSnippet") or "").strip()
        if snip:
            cv2.putText(sheet, snip[:105], (x0 + 10, y0 + 41), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (175, 195, 218), 1, cv2.LINE_AA)

        trip = triplets[idx] if idx < len(triplets) else []
        for k, tag in enumerate(("START", "MID", "END")):
            fx = x0 + 8 + k * (sub_w + 4)
            fy = y0 + 47
            if k < len(trip) and trip[k] is not None:
                tile = cv2.resize(trip[k], (sub_w, sub_h), interpolation=cv2.INTER_AREA)
                sheet[fy : fy + sub_h, fx : fx + sub_w] = tile
            cv2.rectangle(sheet, (fx, fy), (fx + 58, fy + 20), (12, 16, 24), -1)
            sc = rec["faceScores"][k] if k < len(rec["faceScores"]) else 0.0
            tag_col = (110, 240, 145) if sc >= 0.50 else (90, 110, 250)
            cv2.putText(sheet, f"{tag}", (fx + 5, fy + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.40, tag_col, 1, cv2.LINE_AA)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_jpg), sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 88])


def _render_storyboard_proof_sheet_jpg(
    out_jpg: Path,
    ep_up: str,
    sampled_slots: list[dict[str, Any]],
    tiles: list[tuple[np.ndarray, bool]],
    sidebar_flags: list[tuple[bool, bool]],
) -> None:
    """Renders `1920px`-wide 4-column 3-Stage Storyboard Proof Sheet (`Stage 1 / Stage 2 / Stage 3`)."""
    canvas_w = 1920
    cols = 4
    tile_w, tile_h = 448, 252
    card_w = 464
    card_h = tile_h + 58
    n_rows = max(1, (len(sampled_slots) + cols - 1) // cols)
    header_h = 92
    canvas_h = header_h + n_rows * card_h + 20

    sheet = np.full((canvas_h, canvas_w, 3), (15, 19, 27), dtype=np.uint8)
    cv2.rectangle(sheet, (0, 0), (canvas_w, header_h - 10), (42, 62, 98), -1)
    cv2.putText(
        sheet,
        f"{ep_up} PRE-RENDER 3-STAGE STORYBOARD PROOF (Stage 1 [00:00-00:20] | Stage 2 [00:20-02:30] | Stage 3 [02:30-End])",
        (24, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.76,
        (248, 250, 252),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        sheet,
        "Verifies 16:9 full-bleed framing (0 pillarbox/blurred sidebars), 0 duplicate Cold Open shots, and clean Stage-3 transition at 02:30.",
        (24, 70),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.54,
        (205, 220, 240),
        1,
        cv2.LINE_AA,
    )

    for idx, ov in enumerate(sampled_slots):
        r = idx // cols
        c = idx % cols
        x0 = 14 + c * (card_w + 12)
        y0 = header_h + r * card_h

        has_pb, has_blur = sidebar_flags[idx] if idx < len(sidebar_flags) else (False, False)
        img_tile, ok_media = tiles[idx] if idx < len(tiles) else (np.zeros((tile_h, tile_w, 3), dtype=np.uint8), False)
        warn = (not ok_media) or has_pb or has_blur

        b_col = (64, 72, 242) if warn else (72, 148, 218)
        cv2.rectangle(sheet, (x0, y0), (x0 + card_w, y0 + card_h - 8), (26, 32, 44), -1)
        cv2.rectangle(sheet, (x0, y0), (x0 + card_w, y0 + card_h - 8), b_col, 2)

        s_sec = float(ov.get("startSec", 0.0))
        stg = "S1" if s_sec < 20.0 else ("S2" if s_sec < 150.0 else "S3")
        t_idx = int(ov.get("trackIndex") or 2)
        top_txt = f"#{ov.get('slot', idx+1):03d} [{_fmt_mmss(s_sec)}] {stg} Tang-{t_idx} {ov.get('type', '')}"
        if has_pb or has_blur:
            top_txt += " [SIDEBAR!]"
        cv2.putText(sheet, top_txt[:52], (x0 + 8, y0 + 21), cv2.FONT_HERSHEY_SIMPLEX, 0.47, (245, 248, 255), 1, cv2.LINE_AA)
        fn = os.path.basename(str(ov.get("src") or ov.get("label") or ""))
        cv2.putText(sheet, fn[:56], (x0 + 8, y0 + 41), cv2.FONT_HERSHEY_SIMPLEX, 0.41, (172, 192, 215), 1, cv2.LINE_AA)

        fy = y0 + 48
        fx = x0 + 8
        sheet[fy : fy + tile_h, fx : fx + tile_w] = cv2.resize(img_tile, (tile_w, tile_h), interpolation=cv2.INTER_AREA)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_jpg), sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 88])


def _to_file_uri_safe(rel_or_abs: str) -> str:
    dp = resolve_public_media_to_disk(str(rel_or_abs or ""), PKG_ROOT)
    if dp and os.path.isfile(dp):
        try:
            return Path(dp).resolve().as_uri()
        except Exception:
            return ""
    return ""


def compute_wav_waveform_peaks(wav_path: Path, bins: int = 2400) -> list[float]:
    """
    Computes `bins` normalized `[0..1]` peak amplitude bars from a 16/24/32-bit RIFF WAVE file
    in `<15ms` via strided chunk seeks (`0` full-file RAM decode).
    """
    num_bins = max(64, min(8000, int(bins or 2400)))
    if not wav_path.is_file():
        return [0.0] * num_bins
    try:
        file_size = wav_path.stat().st_size
        if file_size < 64:
            return [0.0] * num_bins
        with wav_path.open("rb") as f:
            hdr = f.read(min(65536, file_size))
            if len(hdr) < 44 or hdr[:4] != b"RIFF" or hdr[8:12] != b"WAVE":
                return [0.0] * num_bins
            offset = 12
            audio_fmt = 1
            channels = 2
            bits_per_sample = 16
            block_align = 4
            data_offset = 44
            data_size = max(0, file_size - 44)
            while offset + 8 <= len(hdr):
                cid = hdr[offset : offset + 4]
                csize = struct.unpack_from("<I", hdr, offset + 4)[0]
                bstart = offset + 8
                if cid == b"fmt " and bstart + 16 <= len(hdr):
                    audio_fmt, channels, _sr, _br, block_align, bits_per_sample = struct.unpack_from(
                        "<HHIIHH", hdr, bstart
                    )
                    channels = max(1, int(channels))
                    block_align = max(1, int(block_align))
                elif cid == b"data":
                    data_offset = bstart
                    data_size = min(csize or (file_size - bstart), file_size - bstart)
                    break
                offset = bstart + csize + (csize % 2)

            total_frames = max(1, data_size // block_align)
            win_frames = min(256, max(16, total_frames // num_bins))
            win_bytes = win_frames * block_align
            raw_peaks = np.zeros(num_bins, dtype=np.float32)

            for i in range(num_bins):
                s_frame = min(max(0, total_frames - win_frames), (i * total_frames) // num_bins)
                f.seek(data_offset + s_frame * block_align)
                buf = f.read(win_bytes)
                if not buf:
                    continue
                if audio_fmt == 3 and bits_per_sample == 32:
                    arr = np.frombuffer(buf[: (len(buf) // 4) * 4], dtype=np.float32)
                    raw_peaks[i] = float(np.max(np.abs(arr))) if arr.size else 0.0
                elif bits_per_sample == 24:
                    n3 = (len(buf) // 3) * 3
                    if n3 >= 3:
                        b = np.frombuffer(buf[:n3], dtype=np.uint8).reshape(-1, 3)
                        v = (
                            b[:, 0].astype(np.int32)
                            | (b[:, 1].astype(np.int32) << 8)
                            | (b[:, 2].astype(np.int8).astype(np.int32) << 16)
                        )
                        raw_peaks[i] = float(np.max(np.abs(v))) / 8388608.0
                elif bits_per_sample == 16:
                    arr16 = np.frombuffer(buf[: (len(buf) // 2) * 2], dtype=np.int16)
                    raw_peaks[i] = (float(np.max(np.abs(arr16.astype(np.int32)))) / 32768.0) if arr16.size else 0.0
                elif bits_per_sample == 32:
                    arr32 = np.frombuffer(buf[: (len(buf) // 4) * 4], dtype=np.int32)
                    raw_peaks[i] = (float(np.max(np.abs(arr32.astype(np.float64)))) / 2147483648.0) if arr32.size else 0.0

            gmax = max(1e-6, float(np.max(raw_peaks)))
            return [round(min(1.0, float(v / gmax)), 3) for v in raw_peaks]
    except Exception:
        return [0.0] * num_bins


def _load_witness_emotion_candidates(ep_dir: Path, tl: dict[str, Any]) -> list[dict[str, Any]]:
    """Loads emotion/prosody metadata from `tl['witnessWindows']` and `ho_so_tai_lieu/witness_index*.json`."""
    candidates: list[dict[str, Any]] = []
    if isinstance(tl.get("witnessWindows"), list):
        candidates.extend([x for x in tl["witnessWindows"] if isinstance(x, dict)])

    ho_so = ep_dir / "ho_so_tai_lieu"
    for fname in ("witness_index.json", "witness_index_verified.json"):
        fpath = ho_so / fname
        if not fpath.is_file():
            continue
        try:
            raw = json.loads(fpath.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                candidates.extend([x for x in raw if isinstance(x, dict)])
            elif isinstance(raw, dict):
                for key in ("verified_windows", "selected_windows", "windows", "all_candidates"):
                    sub = raw.get(key)
                    if isinstance(sub, list):
                        candidates.extend([x for x in sub if isinstance(x, dict)])
        except Exception:
            continue
    return candidates


def _match_witness_emotion_meta(
    gs: float,
    ge: float,
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    best_ov = 0.0
    best_item: dict[str, Any] | None = None
    for item in candidates:
        ws = float(item.get("start_sec", item.get("startSec", item.get("start", -1.0))))
        we = float(item.get("end_sec", item.get("endSec", item.get("end", -1.0))))
        ov = min(ge, we) - max(gs, ws)
        if ov >= 0.40 and ov > best_ov:
            best_ov = ov
            best_item = item
    if not best_item:
        return {"emotionHold": False, "emotionScore": 0.0, "emotionLabel": "", "speaker": ""}

    raw_score = best_item.get("emotionScore", best_item.get("emotion_score", 0.0))
    try:
        emo_score = round(float(raw_score or 0.0), 3)
    except Exception:
        emo_score = 0.0
    emo_hold = bool(
        best_item.get("emotionHold")
        is True
        or best_item.get("emotion_hold")
        is True
        or emo_score >= 0.62
    )
    emo_lbl = str(
        best_item.get("emotionLabel")
        or best_item.get("emotion_label")
        or ("EMOTION HOLD" if emo_hold else "")
    ).strip()
    speaker = str(
        best_item.get("speaker_name")
        or best_item.get("speaker")
        or best_item.get("speaker_role")
        or ""
    ).strip()
    return {
        "emotionHold": emo_hold,
        "emotionScore": emo_score,
        "emotionLabel": emo_lbl,
        "speaker": speaker,
    }


def _compute_fallback_tension_curve(
    dur_sec: float,
    gap_records: list[dict[str, Any]],
    waveform_peaks: list[float] | None,
    bins: int = 240,
) -> list[float]:
    """Computes a smooth 240-point [0..1] narrative tension curve when `tl['narrativeTensionCurve']` is absent."""
    n = max(32, int(bins or 240))
    peaks = waveform_peaks or []
    p_len = len(peaks)
    raw = np.zeros(n, dtype=np.float32)
    for i in range(n):
        t = ((i + 0.5) / n) * max(1.0, dur_sec)
        prog = t / max(1.0, dur_sec)
        # 4-Act structural baseline (Cold Open hook -> Act 1 investigation -> Act 2 twist -> Act 3/4 climax -> resolution)
        if t < 25.0:
            base = 0.62
        elif t < 150.0:
            base = 0.46
        elif prog < 0.62:
            base = 0.38 + 0.24 * ((prog - 0.12) / 0.50)
        elif prog < 0.88:
            base = 0.64 + 0.22 * ((prog - 0.62) / 0.26)
        else:
            base = 0.52
        if p_len > 0:
            i0 = int(i * p_len / n)
            i1 = max(i0 + 1, int((i + 1) * p_len / n))
            energy = float(np.mean(peaks[i0:min(p_len, i1)]))
        else:
            energy = 0.45
        emo_boost = 0.0
        for g in gap_records:
            if float(g["startSec"]) - 3.0 <= t <= float(g["endSec"]) + 3.0:
                emo_boost = max(emo_boost, 0.22 if g.get("emotionHold") else 0.09)
        raw[i] = min(1.0, max(0.08, 0.58 * base + 0.30 * energy + emo_boost))
    kernel = np.array([0.15, 0.25, 0.20, 0.25, 0.15], dtype=np.float32)
    smoothed = np.convolve(np.pad(raw, (2, 2), mode="edge"), kernel, mode="valid")
    return [round(float(np.clip(v, 0.05, 1.0)), 4) for v in smoothed]


def _js_round(val: float) -> int:
    """Matches JavaScript `Math.round(x)` (`Math.floor(x + 0.5)`) for 0.0px TSX↔HTML5 integer parity."""
    return int(math.floor(float(val) + 0.5))


def compute_map_pill_rect(px: float, py: float, text_len: int, prefer_below: bool) -> dict[str, int]:
    """Deterministic map callout pill placement (100% integer lockstep with ForensicDocumentaryComposition.tsx)."""
    w = min(196, max(88, _js_round(text_len * 5.8 + 18)))
    h = 18
    rx = max(6, min(414 - w, _js_round(px - w / 2.0)))
    can_above = py >= 34
    can_below = py <= 112
    if prefer_below:
        ry = _js_round(py + 10) if can_below else max(6, _js_round(py - 26))
    else:
        ry = _js_round(py - 26) if can_above else min(122, _js_round(py + 10))
    tx = _js_round(rx + w / 2.0)
    ty = ry + 12
    return {"rx": rx, "ry": ry, "w": w, "h": h, "tx": tx, "ty": ty}


def _map_pills_overlap(a: dict[str, int], b: dict[str, int]) -> bool:
    return (
        a["rx"] < b["rx"] + b["w"] + 4
        and b["rx"] < a["rx"] + a["w"] + 4
        and abs(a["ry"] - b["ry"]) < 20
    )


def resolve_dynamic_map_pills(
    ox: float,
    oy: float,
    orig_len: int,
    dx: float,
    dy: float,
    dest_len: int,
) -> tuple[dict[str, int], dict[str, int]]:
    """Resolves non-overlapping, viewport-clamped Origin & Dest callout pill rects inside 420x146."""
    orig_prefer_below = (oy > dy) if (abs(oy - dy) < 28 and abs(ox - dx) < 190) else False
    dest_prefer_below = False
    orig_pill = compute_map_pill_rect(ox, oy, orig_len, orig_prefer_below)
    dest_pill = compute_map_pill_rect(dx, dy, dest_len, dest_prefer_below)
    if _map_pills_overlap(orig_pill, dest_pill):
        dest_prefer_below = not dest_prefer_below
        dest_pill = compute_map_pill_rect(dx, dy, dest_len, dest_prefer_below)
    if _map_pills_overlap(orig_pill, dest_pill):
        orig_pill = compute_map_pill_rect(ox, oy, orig_len, not orig_prefer_below)
    if _map_pills_overlap(orig_pill, dest_pill):
        if oy <= dy:
            ry1 = max(6, min(100, _js_round(oy - 26)))
            ry2 = min(122, max(ry1 + 22, _js_round(dy + 10)))
            ry1 = max(6, min(ry1, ry2 - 22))
            orig_pill = {**orig_pill, "ry": ry1, "ty": ry1 + 12}
            dest_pill = {**dest_pill, "ry": ry2, "ty": ry2 + 12}
        else:
            ry2 = max(6, min(100, _js_round(dy - 26)))
            ry1 = min(122, max(ry2 + 22, _js_round(oy + 10)))
            ry2 = max(6, min(ry2, ry1 - 22))
            dest_pill = {**dest_pill, "ry": ry2, "ty": ry2 + 12}
            orig_pill = {**orig_pill, "ry": ry1, "ty": ry1 + 12}
    return orig_pill, dest_pill


def _render_interactive_draft_html(
    out_html: Path,
    ep_up: str,
    tl: dict[str, Any],
    gap_records: list[dict[str, Any]],
    gt_catalog: dict[str, Any],
    manifest: dict[str, Any],
    waveform_peaks: list[float] | None = None,
) -> None:
    """Writes standalone zero-GPU `<EP>_PreRender_Draft_Player.html` with classic CapCut V4 4-Layer NLE layout."""
    mt = tl.get("mainTrack", {})
    ge = tl.get("globalEffects", {})
    audio_rel = str(
        mt.get("audioSrc")
        or f"media/episodes/{ep_up}/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav"
    ).lstrip("/")
    v1_rel = str(
        mt.get("videoSrc")
        or f"media/episodes/{ep_up}/video_xuat/Forensic_Files_{ep_up}_TrackV1_Synced.mp4"
    ).lstrip("/")

    enabled_overlays = [o for o in tl.get("overlays", []) if o.get("enabled", True)]
    enabled_texts = [t for t in tl.get("textLayers", []) if t.get("enabled", True)]
    dur_val = float(tl.get("durationSec", 1180.467))

    raw_tension = tl.get("narrativeTensionCurve")
    if isinstance(raw_tension, list) and len(raw_tension) >= 8:
        tension_curve = [round(max(0.0, min(1.0, float(v))), 4) for v in raw_tension]
    else:
        tension_curve = _compute_fallback_tension_curve(dur_val, gap_records, waveform_peaks, bins=240)

    file_fallback_map: dict[str, str] = {}
    media_candidates = [
        v1_rel,
        audio_rel,
        *[str(o.get("src") or "") for o in enabled_overlays],
        *[str(o.get("depthMapSrc") or "") for o in enabled_overlays if o.get("depthMapSrc")],
    ]
    for candidate_rel in media_candidates:
        clean_key = str(candidate_rel or "").replace("\\", "/").lstrip("/")
        if clean_key and clean_key not in file_fallback_map:
            f_uri = _to_file_uri_safe(clean_key)
            if f_uri:
                file_fallback_map[clean_key] = f_uri

    draft_payload = {
        "episode": ep_up,
        "compositionId": tl.get("compositionId", f"ForensicFiles-{ep_up}"),
        "title": tl.get("title", f"Forensic Files - {ep_up}"),
        "durationSec": dur_val,
        "fps": int(tl.get("fps", 30)),
        "mediaOrigin": "http://127.0.0.1:3123",
        "studioUrl": f"http://localhost:3000/{tl.get('compositionId', f'ForensicFiles-{ep_up}')}",
        "audioUri": audio_rel,
        "v1Uri": v1_rel,
        "fileFallbackMap": file_fallback_map,
        "v1Trim": float(mt.get("trimBeforeSec") or 0.0),
        "v1Scale": float(mt.get("scale") or 1.0),
        "v1TransX": float(mt.get("transX") or 0.0),
        "v1TransY": float(mt.get("transY") or 0.0),
        "v1Rot": float(mt.get("rotationDeg") or 0.0),
        "filmGrain": float(ge.get("filmGrainIntensity") if ge.get("filmGrainIntensity") is not None else 0.024),
        "overlays": enabled_overlays,
        "textLayers": enabled_texts,
        "overrides": tl.get("overrides", []),
        "witnessGaps": gap_records,
        "gtWitnesses": gt_catalog.get("windows", []),
        "waveformPeaks": waveform_peaks or [],
        "narrativeTensionCurve": tension_curve,
        "manifest": manifest,
    }
    json_blob = json.dumps(draft_payload, ensure_ascii=False).replace("</", "<\\/")

    if ep_up.upper() == "S13E01":
        legacy_map_svg_js = """(() => {
          const rtSvg = showRt
            ? `<path d="M 304 42 L 220 45 L 212 97 L 106 101" fill="none" stroke="rgba(244,63,94,0.28)" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" pathLength="1" stroke-dasharray="1" stroke-dashoffset="${dashOff}"/>
               <path d="M 304 42 L 220 45 L 212 97 L 106 101" fill="none" stroke="#FBBF24" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" pathLength="1" stroke-dasharray="1" stroke-dashoffset="${dashOff}"/>`
            : '';
          const destPinSvg = (showRt && rtProg > 0.65)
            ? `<circle cx="106" cy="101" r="${(12 * pulseRing).toFixed(2)}" fill="none" stroke="#E11D48" stroke-width="2" opacity="${pulseAlpha.toFixed(3)}"/>
               <circle cx="106" cy="101" r="7" fill="#E11D48" stroke="#FFFFFF" stroke-width="2"/>`
            : '';
          const destPillOp = Math.min(1, Math.max(0, (rtProg - 0.5) * 2)).toFixed(3);
          const destPillSvg = (showRt && mm.destLabel)
            ? `<g opacity="${destPillOp}"><rect x="12" y="116" width="216" height="20" rx="4" fill="rgba(8,14,26,0.92)" stroke="rgba(244,63,94,0.72)"/><text x="19" y="129.5" fill="#FDA4AF" font-size="10.5" font-family="Consolas,monospace" font-weight="800">${escSvgText(String(mm.destLabel).slice(0,28).toUpperCase())}</text></g>`
            : '';
          const distPillSvg = mm.distanceLabel
            ? `<g><rect x="262" y="116" width="148" height="20" rx="4" fill="rgba(8,14,26,0.90)" stroke="rgba(251,191,36,0.58)"/><text x="270" y="129.5" fill="#FDE047" font-size="10.5" font-family="Consolas,monospace" font-weight="800">${escSvgText(String(mm.distanceLabel).slice(0,20).toUpperCase())}</text></g>`
            : '';
          const origCol = showRt ? '#38BDF8' : '#E11D48';
          const corrText = escSvgText(String(mm.corridorLabel || 'CASE SECTOR').slice(0, 22).toUpperCase());
          const origText = escSvgText(String(mm.originLabel || 'PRIMARY CRIME SCENE').slice(0, 28).toUpperCase());
          return `<path d="M 148 -4 C 138 34, 118 62, 104 94 C 92 118, 80 132, 68 152" fill="none" stroke="rgba(14,165,233,0.28)" stroke-width="22" stroke-linecap="round"/>
            <path d="M 148 -4 C 138 34, 118 62, 104 94 C 92 118, 80 132, 68 152" fill="none" stroke="rgba(56,189,248,0.62)" stroke-width="2.2" stroke-dasharray="5 4"/>
            <path d="M 232 -4 L 208 150 M 14 54 L 408 42 M 22 104 L 396 92" fill="none" stroke="rgba(148,163,184,0.25)" stroke-width="2"/>
            <line x1="84" y1="102" x2="126" y2="100" stroke="#94A3B8" stroke-width="4.5"/>
            ${rtSvg}
            <circle cx="304" cy="42" r="${(11 * pulseRing).toFixed(2)}" fill="none" stroke="${origCol}" stroke-width="1.8" opacity="${pulseAlpha.toFixed(3)}"/>
            <circle cx="304" cy="42" r="6.5" fill="${origCol}" stroke="#FFFFFF" stroke-width="2"/>
            ${destPinSvg}
            <text x="16" y="23" fill="#7DD3FC" font-size="9.5" font-family="Consolas,monospace" font-weight="700" letter-spacing="1">${corrText}</text>
            <rect x="196" y="14" width="214" height="19" rx="4" fill="rgba(8,14,26,0.90)" stroke="rgba(56,189,248,0.55)"/>
            <text x="203" y="27" fill="#F8FAFC" font-size="10.5" font-family="Consolas,monospace" font-weight="800">${origText}</text>
            ${destPillSvg}
            ${distPillSvg}`;
        })()"""
    else:
        legacy_map_svg_js = """(() => {
          const origCol = showRt ? '#38BDF8' : '#E11D48';
          const corrText = escSvgText(String(mm.corridorLabel || 'CASE SECTOR').slice(0, 22).toUpperCase());
          const origText = escSvgText(String(mm.originLabel || 'PRIMARY CRIME SCENE').slice(0, 28).toUpperCase());
          return `<path d="M 24 114 L 396 38 M 48 34 L 372 118" fill="none" stroke="rgba(148,163,184,0.25)" stroke-width="1.8"/>
            <circle cx="210" cy="73" r="${(11 * pulseRing).toFixed(2)}" fill="none" stroke="${origCol}" stroke-width="1.8" opacity="${pulseAlpha.toFixed(3)}"/>
            <circle cx="210" cy="73" r="6.5" fill="${origCol}" stroke="#FFFFFF" stroke-width="2"/>
            <text x="16" y="23" fill="#7DD3FC" font-size="9.5" font-family="Consolas,monospace" font-weight="700" letter-spacing="1">${corrText}</text>
            <rect x="196" y="14" width="214" height="19" rx="4" fill="rgba(8,14,26,0.90)" stroke="rgba(56,189,248,0.55)"/>
            <text x="203" y="27" fill="#F8FAFC" font-size="10.5" font-family="Consolas,monospace" font-weight="800">${origText}</text>`;
        })()"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{ep_up} — CapCut-Style Pre-Render Draft ("Bản Nháp Trước Khi Render")</title>
<style>
  :root {{
    --bg: #0b0e14; --panel: #121824; --panel2: #0e131d; --border: #243044; --txt: #f1f5f9; --muted: #94a3b8;
    --ok: #22c55e; --bad: #ef4444; --warn: #f59e0b; --acc: #38bdf8;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--txt); }}
  header {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    padding: 10px 18px; background: var(--panel); border-bottom: 1px solid var(--border);
  }}
  .badge {{ padding: 4px 10px; border-radius: 6px; font-weight: 700; font-size: 11.5px; letter-spacing: 0.04em; }}
  .badge-ok {{ background: rgba(34,197,94,0.18); color: #4ade80; border: 1px solid rgba(34,197,94,0.45); }}
  .badge-bad {{ background: rgba(239,68,68,0.18); color: #f87171; border: 1px solid rgba(239,68,68,0.45); }}
  .badge-warn {{ background: rgba(245,158,11,0.18); color: #fbbf24; border: 1px solid rgba(245,158,11,0.45); }}
  .btn {{
    background: #1b2436; color: var(--txt); border: 1px solid var(--border); border-radius: 6px;
    padding: 5px 11px; cursor: pointer; font-size: 12.5px; font-weight: 600; text-decoration: none; display: inline-flex; align-items: center; gap: 5px;
  }}
  .btn:hover {{ background: #29364f; }}
  .btn-primary {{ background: #0284c7; border-color: #38bdf8; color: #fff; }}
  .btn-active {{ background: #0369a1; border-color: #7dd3fc; color: #fff; }}
  .btn-warn-active {{ background: #b45309; border-color: #fbbf24; color: #fff; }}
  .btn-xs {{ padding: 3px 8px; font-size: 11.5px; border-radius: 5px; }}
  .workspace-top {{
    max-width: 1660px; margin: 0 auto; padding: 12px 18px 8px;
    display: grid; grid-template-columns: minmax(0, 1fr) 410px; gap: 14px; align-items: start;
  }}
  @media (max-width: 1180px) {{ .workspace-top {{ grid-template-columns: 1fr; }} }}
  .stage-wrap {{
    position: relative; width: 100%; max-height: 54vh; aspect-ratio: 16 / 9; margin: 0 auto; background: #000;
    border-radius: 9px; overflow: hidden; border: 1px solid var(--border); box-shadow: 0 12px 30px rgba(0,0,0,0.5);
  }}
  #v1 {{ position: absolute; inset: 0; width: 100%; height: 100%; z-index: 10; background: #000; }}
  .ov-layer {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: hidden; display: none; isolation: isolate; }}
  .ov-layer img, .ov-layer video {{ width: 100%; height: 100%; object-fit: cover; will-change: transform, opacity; }}
  #hudLayer {{ position: absolute; inset: 0; z-index: 55; pointer-events: none; }}
  #outroCurtain {{ position: absolute; inset: 0; background: #000; opacity: 0; pointer-events: none; z-index: 90; }}
  #statusOverlay {{
    margin-top: 6px; background: rgba(9,13,22,0.92); color: #cbd5e1;
    border: 1px solid rgba(148,163,184,0.28); padding: 5px 10px; border-radius: 6px; font-family: Consolas, monospace; font-size: 11.5px;
  }}
  .controls {{
    margin-top: 8px; padding: 8px 12px; background: var(--panel); border: 1px solid var(--border);
    border-radius: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 7px;
  }}
  .side-stack {{ display: flex; flex-direction: column; gap: 9px; }}
  .side-card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }}
  .pill-grid {{ display: flex; flex-wrap: wrap; gap: 5px; max-height: 175px; overflow-y: auto; margin-top: 6px; }}
  .w-pill {{
    font-size: 10.5px; font-family: Consolas, monospace; padding: 3px 7px; border-radius: 5px; cursor: pointer;
    border: 1px solid rgba(34,197,94,0.45); background: rgba(34,197,94,0.12); color: #86efac;
  }}
  .w-pill.bad {{ border-color: rgba(239,68,68,0.55); background: rgba(239,68,68,0.16); color: #fca5a5; }}
  .w-pill.selected {{ outline: 2px solid #facc15; background: rgba(250,204,21,0.22); color: #fef08a; }}
  .w-pill:hover {{ filter: brightness(1.2); }}
  pre.cmd {{
    background: #070a12; border: 1px solid var(--border); padding: 7px 9px; border-radius: 6px;
    font-size: 10.5px; overflow-x: auto; color: #bae6fd; white-space: pre-wrap; word-break: break-all; margin: 6px 0 0;
  }}

  /* Classic CapCut Multi-Track NLE Bottom Dock */
  .nle-dock {{
    max-width: 1660px; margin: 4px auto 24px; padding: 0 18px;
  }}
  .nle-panel {{
    background: var(--panel2); border: 1px solid var(--border); border-radius: 9px; overflow: hidden;
    box-shadow: 0 10px 28px rgba(0,0,0,0.42);
  }}
  .nle-toolbar {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    padding: 8px 12px; background: #141c2b; border-bottom: 1px solid var(--border);
  }}
  .legend-chip {{
    display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: #cbd5e1;
    background: rgba(15,23,42,0.75); border: 1px solid #26334d; padding: 2px 8px; border-radius: 5px;
  }}
  .dot {{ width: 8px; height: 8px; border-radius: 2px; display: inline-block; }}
  .nle-grid {{
    display: grid; grid-template-columns: 256px minmax(0, 1fr);
  }}
  @media (max-width: 860px) {{ .nle-grid {{ grid-template-columns: 170px minmax(0, 1fr); }} }}
  .nle-headers {{
    background: #111826; border-right: 1px solid var(--border); z-index: 20; user-select: none;
  }}
  .hdr-ruler {{
    height: 26px; display: flex; align-items: center; justify-content: space-between;
    padding: 0 10px; font-size: 10.5px; font-family: Consolas, monospace; color: var(--muted);
    border-bottom: 1px solid #1f2a3d; background: #0d131f;
  }}
  .hdr-row {{
    height: 31px; display: flex; align-items: center; justify-content: space-between; gap: 6px;
    padding: 0 10px; font-size: 11.5px; font-weight: 600; color: #e2e8f0; border-bottom: 1px solid #1a2334;
    white-space: nowrap; overflow: hidden;
  }}
  .hdr-row.v1-row {{ height: 35px; background: rgba(14,116,144,0.10); }}
  .hdr-row.wave-row {{ height: 42px; background: rgba(8,47,73,0.22); color: #bae6fd; }}
  .hdr-row.gt-row {{ height: 18px; font-size: 10px; color: var(--muted); background: #0b101a; border-bottom: none; }}
  .btn-approve {{ background: #15803d; border-color: #4ade80; color: #f0fdf4; }}
  .btn-approve:hover {{ background: #16a34a; }}
  .btn-refresh {{ background: #1e293b; border-color: #38bdf8; color: #bae6fd; }}
  .btn-refresh.dirty {{ background: #b45309; border-color: #fbbf24; color: #fffbeb; animation: pulseWarn 1.6s infinite; }}
  @keyframes pulseWarn {{ 0%,100% {{ box-shadow: 0 0 0 rgba(251,191,36,0); }} 50% {{ box-shadow: 0 0 12px rgba(251,191,36,0.55); }} }}
  .w-pill.emo {{ border-color: rgba(244,63,94,0.75); background: rgba(244,63,94,0.18); color: #fecdd3; }}
  .emo-tag {{
    font-size: 8.5px; font-weight: 800; padding: 0 4px; border-radius: 3px;
    background: #e11d48; color: #fff; margin-left: 4px; letter-spacing: 0.04em;
  }}
  .cnt-pill {{
    font-family: Consolas, monospace; font-size: 10px; padding: 1px 6px; border-radius: 4px;
    background: #1e293b; color: #cbd5e1; border: 1px solid #334155;
  }}
  .nle-scroll {{
    overflow-x: auto; overflow-y: hidden; position: relative; background: #090d15;
  }}
  .nle-canvas {{
    position: relative; min-width: 100%; user-select: none;
  }}
  .tl-ruler {{
    position: relative; height: 26px; background: #0d131f; border-bottom: 1px solid #1f2a3d; cursor: pointer; overflow: hidden;
  }}
  .ruler-tick {{
    position: absolute; top: 0; bottom: 0; border-left: 1px solid #28354c;
    font-family: Consolas, monospace; font-size: 10px; color: #94a3b8; padding: 2px 0 0 4px; pointer-events: none;
  }}
  .ruler-tick.minor {{ border-left-color: #1a2333; top: 15px; }}
  .stage-marker {{
    position: absolute; top: 0; bottom: 0; border-left: 1px dashed rgba(250,204,21,0.55); z-index: 12; pointer-events: none;
  }}
  .stage-marker span {{
    position: absolute; top: 13px; left: 3px; font-size: 9px; font-weight: 700; color: #fde047;
    background: rgba(15,23,42,0.90); padding: 0 4px; border-radius: 3px; white-space: nowrap;
  }}
  .zoom-compact .clip-seg {{ color: transparent; padding: 0; }}
  .zoom-compact .trim-handle {{ pointer-events: none !important; opacity: 0 !important; }}
  .nle-lane {{
    position: relative; height: 31px; border-bottom: 1px solid #161f30; cursor: pointer; overflow: hidden;
  }}
  .nle-lane.v1-lane {{
    height: 35px;
    background: repeating-linear-gradient(90deg, rgba(30,58,138,0.28) 0px, rgba(30,58,138,0.28) 12px, rgba(15,23,42,0.42) 12px, rgba(15,23,42,0.42) 14px);
  }}
  .nle-lane.wave-lane {{
    height: 42px; background: #070b13; border-bottom: 1px solid #162032;
  }}
  #waveformCanvas {{
    position: absolute; inset: 0; width: 100%; height: 100%; display: block; pointer-events: none;
  }}
  .nle-lane.gt-lane {{ height: 18px; background: #080c14; border-bottom: none; }}
  .v1-base-bar {{
    position: absolute; inset: 3px 0; background: linear-gradient(180deg, #1d4ed8 0%, #1e3a8a 68%, #0f766e 69%, #115e59 100%);
    border-top: 1px solid rgba(96,165,250,0.55); border-bottom: 1px solid rgba(45,212,191,0.55);
    opacity: 0.72; pointer-events: none; display: flex; align-items: center; padding-left: 8px;
    font-size: 10.5px; font-weight: 600; color: #dbeafe; white-space: nowrap; overflow: hidden;
  }}
  .clip-seg {{
    position: absolute; top: 3px; bottom: 3px; border-radius: 4px; overflow: hidden;
    display: flex; align-items: center; padding: 0 7px; font-size: 10px; font-weight: 600;
    white-space: nowrap; text-overflow: ellipsis; box-sizing: border-box;
  }}
  .clip-seg.hud {{ background: linear-gradient(180deg, #d97706, #92400e); border: 1px solid #fbbf24; color: #fef3c7; }}
  .clip-seg.t4 {{ background: linear-gradient(180deg, #0284c7, #075985); border: 1px solid #38bdf8; color: #e0f2fe; cursor: pointer; }}
  .clip-seg.t3 {{ background: linear-gradient(180deg, #7c3aed, #4c1d95); border: 1px solid #c4b5fd; color: #f3e8ff; }}
  .clip-seg.t2 {{ background: linear-gradient(180deg, #0d9488, #115e59); border: 1px solid #2dd4bf; color: #ccfbf1; }}
  .clip-seg.wit {{
    top: 2px; bottom: 2px; background: linear-gradient(180deg, #16a34a, #14532d);
    border: 1.5px solid #4ade80; color: #f0fdf4; z-index: 6; cursor: pointer;
    box-shadow: 0 0 10px rgba(34,197,94,0.45);
  }}
  .clip-seg.wit.emo {{
    background: linear-gradient(180deg, #e11d48, #881337);
    border-color: #fda4af; box-shadow: 0 0 11px rgba(244,63,94,0.55);
  }}
  .clip-seg.wit.bad {{ background: linear-gradient(180deg, #dc2626, #7f1d1d); border-color: #f87171; }}
  .clip-seg.wit.selected {{ outline: 2px solid #facc15; box-shadow: 0 0 14px rgba(250,204,21,0.85); z-index: 9; }}
  .trim-handle {{
    position: absolute; top: 0; bottom: 0; width: 7px; cursor: ew-resize; z-index: 15;
    opacity: 0; transition: opacity 0.12s, background 0.12s;
    background: rgba(250, 204, 21, 0.72);
  }}
  .trim-handle.left {{ left: 0; border-right: 1px solid #fef08a; }}
  .trim-handle.right {{ right: 0; border-left: 1px solid #fef08a; }}
  .clip-seg:hover .trim-handle, .trim-ready .clip-seg .trim-handle {{ opacity: 0.75; }}
  .trim-handle:hover {{ opacity: 1 !important; background: #facc15; width: 8px; }}
  #trimTooltip {{
    position: fixed; display: none; z-index: 9999; pointer-events: none;
    background: rgba(9, 13, 22, 0.96); color: #fef08a; border: 1px solid #facc15;
    padding: 4px 9px; border-radius: 5px; font-family: Consolas, monospace; font-size: 11px;
    box-shadow: 0 6px 18px rgba(0,0,0,0.65);
  }}
  .reticle-wrap {{
    position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; display: none;
  }}
  .doc-hi-ink-wrap {{
    position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; display: none;
    mix-blend-mode: multiply;
  }}
  .doc-hi-chrome-wrap {{
    position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; display: none;
  }}
  .vhi-pill {{
    display: inline-flex; align-items: center; gap: 4px; padding: 3px 8px; border-radius: 5px;
    font-family: Consolas, monospace; font-size: 11px; font-weight: 700; cursor: pointer;
    border: 1px solid #334155; background: #0f172a; color: #f8fafc; transition: filter 0.12s, transform 0.1s;
  }}
  .vhi-pill:hover {{ filter: brightness(1.18); transform: translateY(-1px); }}
  .vhi-pill.hi-doc {{ border-color: rgba(250,204,21,0.72); background: rgba(250,204,21,0.16); color: #fef08a; }}
  .vhi-pill.hi-map {{ border-color: rgba(56,189,248,0.72); background: rgba(14,165,233,0.16); color: #bae6fd; }}
  .vhi-pill.hi-wav {{ border-color: rgba(52,211,153,0.72); background: rgba(16,185,129,0.16); color: #a7f3d0; }}
  .fg-depth-plane {{
    position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; pointer-events: none; display: none;
    -webkit-mask-size: 100% 100%; mask-size: 100% 100%; -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat;
  }}
  .flash-plane {{
    position: absolute; inset: 0; width: 100%; height: 100%; background: #fffdf5; opacity: 0; pointer-events: none; display: none;
  }}
  .clip-seg.t4 {{ cursor: pointer; }}
  .clip-seg.t4:hover {{ filter: brightness(1.16); box-shadow: 0 0 8px rgba(56,189,248,0.45); }}
  #brollPickerModal {{
    position: fixed; inset: 0; z-index: 9990; background: rgba(4, 8, 15, 0.80); backdrop-filter: blur(4px);
    display: none; align-items: center; justify-content: center; padding: 18px;
  }}
  .picker-card-shell {{
    width: 100%; max-width: 1040px; max-height: 88vh; overflow-y: auto; background: #0f1624;
    border: 1px solid #2b3c58; border-radius: 11px; padding: 16px 18px; box-shadow: 0 24px 60px rgba(0,0,0,0.75);
  }}
  .picker-grid {{
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-top: 12px;
  }}
  @media (max-width: 920px) {{ .picker-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
  .alt-card {{
    background: #151e30; border: 1px solid #293852; border-radius: 8px; overflow: hidden; display: flex; flex-direction: column;
  }}
  .alt-card:hover {{ border-color: #38bdf8; }}
  .alt-vid-wrap {{ position: relative; width: 100%; aspect-ratio: 16 / 9; background: #000; }}
  .alt-vid-wrap video {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
  .alt-meta {{ padding: 8px 10px; font-size: 11px; display: flex; flex-direction: column; gap: 5px; flex: 1; justify-content: space-between; }}
  .alt-badges {{ display: flex; flex-wrap: wrap; gap: 4px; font-family: Consolas, monospace; font-size: 10px; }}
  .alt-pill {{ background: #0b1220; border: 1px solid #283750; padding: 1px 6px; border-radius: 4px; color: #bae6fd; }}
  .clip-seg.gt {{ top: 3px; bottom: 3px; border-radius: 2px; padding: 0; }}
  .wit-guide {{
    position: absolute; top: 26px; bottom: 18px; background: rgba(34,197,94,0.06);
    border-left: 1px dotted rgba(74,222,128,0.22); border-right: 1px dotted rgba(74,222,128,0.22);
    pointer-events: none; z-index: 1;
  }}
  #tlPlayhead {{
    position: absolute; top: 0; bottom: 0; width: 2px; background: #ef4444; z-index: 35; pointer-events: none;
    box-shadow: 0 0 6px rgba(239,68,68,0.8);
  }}
  #tlPlayhead::before {{
    content: ""; position: absolute; top: 0; left: -5px; width: 12px; height: 11px;
    background: #ef4444; clip-path: polygon(0 0, 100% 0, 100% 55%, 50% 100%, 0 55%);
  }}
</style>
</head>
<body>
<header>
  <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
    <strong id="hdrTitle" style="font-size:15.5px;"></strong>
    <span id="gateBadge" class="badge"></span>
    <span id="apiBadge" class="badge" style="background:#1e293b;color:#cbd5e1;">Checking :3123...</span>
  </div>
  <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
    <button class="btn btn-approve" id="copyApproveBtn" type="button">Duyệt &amp; Copy Lệnh Render MP4</button>
    <button class="btn btn-refresh" id="refreshTokenBtn" type="button">Làm Mới Token Sau Khi Kéo Sửa</button>
    <a id="studioLink" class="btn btn-primary" target="_blank" rel="noopener">Open Live Remotion Studio (:3000)</a>
  </div>
</header>

<div class="workspace-top">
  <div>
    <div class="stage-wrap" id="stageWrap">
      <video id="v1" playsinline muted preload="auto"></video>
      <div id="ovUnder" class="ov-layer" style="z-index:20;"><img id="ovUnderImg" alt=""/><img id="ovUnderFg" class="fg-depth-plane" alt=""/><video id="ovUnderVid" playsinline muted preload="auto"></video><div id="ovUnderHiInk" class="doc-hi-ink-wrap"></div><div id="ovUnderHiChrome" class="doc-hi-chrome-wrap"></div><div id="ovUnderReticle" class="reticle-wrap"></div><div id="ovUnderFlash" class="flash-plane"></div></div>
      <div id="ovTop" class="ov-layer" style="z-index:35;"><img id="ovTopImg" alt=""/><img id="ovTopFg" class="fg-depth-plane" alt=""/><video id="ovTopVid" playsinline muted preload="auto"></video><div id="ovTopHiInk" class="doc-hi-ink-wrap"></div><div id="ovTopHiChrome" class="doc-hi-chrome-wrap"></div><div id="ovTopReticle" class="reticle-wrap"></div><div id="ovTopFlash" class="flash-plane"></div></div>
      <div id="hudLayer"></div>
      <div id="outroCurtain"></div>
    </div>
    <div id="statusOverlay">00:00.00 | Frame 0 | Initializing...</div>
    <audio id="masterAudio" preload="auto"></audio>

    <div class="controls">
      <button class="btn btn-primary" id="playBtn">Play [Space]</button>
      <button class="btn btn-xs" id="prevCutBtn" title="Jump to previous cut boundary (+1ms epsilon)">[ Prev Cut</button>
      <button class="btn btn-xs" id="nextCutBtn" title="Jump to next cut boundary (+1ms epsilon)">Next Cut ]</button>
      <button class="btn" id="prevWitBtn">&laquo; Prev Witness</button>
      <button class="btn" id="nextWitBtn">Next Witness &raquo;</button>
      <button class="btn" id="xrayBtn">X-Ray Track V1 [X]: OFF</button>
      <input type="range" id="scrubber" min="0" max="1200" step="0.033" value="0" style="flex:1;min-width:140px;" />
      <span id="timeReadout" style="font-family:Consolas,monospace;font-size:12.5px;">00:00.00 / 20:00.00</span>
    </div>
  </div>

  <div class="side-stack">
    <div class="side-card">
      <div style="font-weight:700;font-size:13.5px;margin-bottom:4px;">Pre-Render Gate &amp; CapCut V4 Layer Audit</div>
      <div id="metricsList" style="font-size:12px;line-height:1.58;color:#cbd5e1;"></div>
    </div>
    <div class="side-card" id="visualHighlightsCard" style="border-color:rgba(250,204,21,0.45);background:linear-gradient(180deg, rgba(250,204,21,0.07), rgba(15,22,36,0.96));">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <span style="font-weight:800;font-size:13.5px;color:#fef08a;">&#9998; Hiệu Ứng Thị Giác V6.2 (<span id="visHiCountLbl">0</span>)</span>
        <span style="font-size:10.5px;color:#fde047;font-family:Consolas,monospace;">1-Click Jump</span>
      </div>
      <div style="font-size:11px;color:#cbd5e1;margin-top:2px;">Bấm để nhảy thẳng tới giây có <b>Vệt bút dạ quang</b>, <b>Bản đồ vụ án</b>, <b>Sóng âm</b>:</div>
      <div class="pill-grid" id="visHiPillGrid" style="max-height:118px;margin-top:6px;"></div>
    </div>
    <div class="side-card">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <span style="font-weight:700;font-size:13.5px;">Witness Cutaway Jump Pills (<span id="witCountLbl">0</span>)</span>
        <span style="font-size:10.5px;color:#86efac;font-family:Consolas,monospace;">Direct Face Seek (+0.20s)</span>
      </div>
      <div style="font-size:11px;color:var(--muted);margin-top:2px;">Click `#W` to inspect witness face (`♥ EMO` = Emotion Hold); click `Text/HUD` to nudge chyron; click `Tầng 4` B-Roll to Swap:</div>
      <div class="pill-grid" id="pillGrid"></div>
    </div>
    <div class="side-card" id="overrideInspectorCard">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
        <span style="font-weight:700;font-size:13px;">Non-Destructive Override Studio (`overrides[]`)</span>
        <span id="overrideCountBadge" style="font-size:10.5px;color:#38bdf8;font-family:Consolas,monospace;">0 active</span>
      </div>
      <div style="display:grid;grid-template-columns:96px 1fr;gap:5px;margin-top:6px;">
        <select id="overrideTypeSel" style="background:#0b1220;color:#e2e8f0;border:1px solid #283750;border-radius:5px;padding:4px 6px;font-size:11.5px;">
          <option value="text">Text/Chyron</option>
          <option value="overlay">Overlay</option>
          <option value="reticle">Reticle</option>
          <option value="highlight">Highlighter</option>
        </select>
        <select id="overrideIdSel" style="background:#0b1220;color:#e2e8f0;border:1px solid #283750;border-radius:5px;padding:4px 6px;font-size:11.5px;"></select>
      </div>
      <div style="display:grid;grid-template-columns:repeat(3, 1fr) auto;gap:5px;margin-top:5px;align-items:center;">
        <label style="font-size:10.5px;color:#94a3b8;">dX(px) <input id="overrideDx" type="number" min="-960" max="960" step="2" value="0" style="width:100%;background:#0b1220;color:#f8fafc;border:1px solid #283750;border-radius:4px;padding:3px 5px;font-size:11.5px;"/></label>
        <label style="font-size:10.5px;color:#94a3b8;">dY(px) <input id="overrideDy" type="number" min="-540" max="540" step="2" value="0" style="width:100%;background:#0b1220;color:#f8fafc;border:1px solid #283750;border-radius:4px;padding:3px 5px;font-size:11.5px;"/></label>
        <label style="font-size:10.5px;color:#94a3b8;">Scale <input id="overrideScale" type="number" min="0.25" max="3.0" step="0.05" value="1.00" style="width:100%;background:#0b1220;color:#f8fafc;border:1px solid #283750;border-radius:4px;padding:3px 5px;font-size:11.5px;"/></label>
        <label style="font-size:10.5px;color:#cbd5e1;display:flex;align-items:center;gap:4px;padding-top:12px;"><input id="overrideEnabledChk" type="checkbox" checked />On</label>
      </div>
      <div style="margin-top:5px;">
        <input id="overrideTextInp" type="text" placeholder="Optional headline/label override (Text/Reticle/Highlighter)..." style="width:100%;background:#0b1220;color:#f8fafc;border:1px solid #283750;border-radius:4px;padding:4px 7px;font-size:11.5px;" />
      </div>
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-top:6px;">
        <button class="btn btn-xs btn-primary" id="saveOverrideBtn" type="button">Save Override + Seal Token</button>
        <button class="btn btn-xs" id="resetOverrideBtn" type="button">Reset Target</button>
        <span id="overrideStatusLbl" style="font-size:10.5px;color:#94a3b8;font-family:Consolas,monospace;">Ready</span>
      </div>
    </div>
    <div class="side-card">
      <div style="font-weight:700;font-size:13px;">Cryptographic Render Approval</div>
      <div id="approvalBox" style="font-size:11.5px;color:var(--muted);margin-top:3px;"></div>
      <pre class="cmd" id="approvalCmd"></pre>
    </div>
  </div>
</div>

<section class="nle-dock">
  <div class="nle-panel">
    <div class="nle-toolbar">
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <strong style="font-size:12.5px;color:#f8fafc;margin-right:4px;">CapCut V4 4-Layer Timeline</strong>
        <span class="legend-chip"><span class="dot" style="background:#f59e0b;"></span>Text/HUD (<b id="cntHud">0</b>)</span>
        <span class="legend-chip"><span class="dot" style="background:#38bdf8;"></span>Tầng 4 B-Roll &ge;02:30 (<b id="cntT4">0</b>)</span>
        <span class="legend-chip"><span class="dot" style="background:#a78bfa;"></span>Tầng 3 Photos 100% (<b id="cntT3">0</b>)</span>
        <span class="legend-chip"><span class="dot" style="background:#2dd4bf;"></span>Tầng 2 Cold Open &lt;02:30 (<b id="cntT2">0</b>)</span>
        <span class="legend-chip"><span class="dot" style="background:#22c55e;"></span>Tầng 1 Gốc + #W (<b id="cntW">0</b>)</span>
        <span class="legend-chip"><span class="dot" style="background:#f43f5e;"></span>Emotion Hold (<b id="cntEmo">0</b>)</span>
      </div>
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <button class="btn btn-xs btn-active" id="waveToggleBtn" type="button">Waveform: ON</button>
        <button class="btn btn-xs btn-active" id="tensionToggleBtn" type="button">Tension: ON</button>
        <span style="font-size:11.5px;color:var(--muted);">Zoom (Ctrl+Wheel):</span>
        <button class="btn btn-xs btn-active zoom-btn" data-zoom="1" id="zoomBtn1">Fit</button>
        <button class="btn btn-xs zoom-btn" data-zoom="2" id="zoomBtn2">2x</button>
        <button class="btn btn-xs zoom-btn" data-zoom="5" id="zoomBtn5">5x</button>
        <button class="btn btn-xs zoom-btn" data-zoom="10" id="zoomBtn10">10x</button>
        <button class="btn btn-xs zoom-btn" data-zoom="20" id="zoomBtn20">20x</button>
        <input type="range" id="zoomSlider" min="1" max="25" step="0.5" value="1" style="width:92px;" />
        <span id="zoomReadout" style="font-family:Consolas,monospace;font-size:11.5px;min-width:36px;">1.0x</span>
        <button class="btn btn-xs btn-active" id="followBtn">Follow: ON</button>
      </div>
    </div>

    <div class="nle-grid">
      <div class="nle-headers">
        <div class="hdr-ruler"><span>TRACK / LAYER</span><span>CLIPS</span></div>
        <div class="hdr-row"><span>Text / HUD — Thẻ Thông Tin</span><span class="cnt-pill" id="hdrCntHud">0</span></div>
        <div class="hdr-row"><span>Tầng 4 — B-Roll Minh Họa (02:30–End)</span><span class="cnt-pill" id="hdrCntT4">0</span></div>
        <div class="hdr-row"><span>Tầng 3 — Ảnh Thật Vụ Án (100% Photos)</span><span class="cnt-pill" id="hdrCntT3">0</span></div>
        <div class="hdr-row"><span>Tầng 2 — Video Vụ Án Mở Đầu (00:00–02:30)</span><span class="cnt-pill" id="hdrCntT2">0</span></div>
        <div class="hdr-row v1-row"><span>Tầng 1 — Video Gốc &amp; Nhân Chứng (Track V1)</span><span class="cnt-pill" id="hdrCntV1">V1+AUD</span></div>
        <div class="hdr-row wave-row" id="hdrRowWave"><span>Audio Waveform + Tension Curve</span><span class="cnt-pill" id="hdrCntWave">2400</span></div>
        <div class="hdr-row gt-row"><span>GT Witness Audit (Grn=Open / Red=Covered)</span><span id="hdrCntGt">0</span></div>
      </div>

      <div class="nle-scroll" id="tlScrollWrap">
        <div class="nle-canvas" id="tlCanvas">
          <div class="tl-ruler" id="tlRuler"></div>
          <div class="nle-lane" data-track="hud" id="laneHud"></div>
          <div class="nle-lane" data-track="4" id="laneT4"></div>
          <div class="nle-lane" data-track="3" id="laneT3"></div>
          <div class="nle-lane" data-track="2" id="laneT2"></div>
          <div class="nle-lane v1-lane" data-track="1" id="laneT1">
            <div class="v1-base-bar" id="v1BaseBar"></div>
          </div>
          <div class="nle-lane wave-lane" data-track="wave" id="laneWave">
            <canvas id="waveformCanvas"></canvas>
          </div>
          <div class="nle-lane gt-lane" data-track="gt" id="laneGt"></div>
          <div id="tlPlayhead"></div>
        </div>
      </div>
    </div>
  </div>
  <div id="trimTooltip"></div>
</section>

<div id="brollPickerModal">
  <div class="picker-card-shell">
    <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid #24324a;padding-bottom:10px;">
      <div>
        <div id="pickerHdrTitle" style="font-weight:800;font-size:14.5px;color:#f8fafc;">Top-6 OpenCLIP B-Roll Picker</div>
        <div id="pickerHdrSub" style="font-size:11.5px;color:#94a3b8;margin-top:2px;"></div>
      </div>
      <button class="btn btn-xs" id="pickerCloseBtn" type="button">Đóng [Esc]</button>
    </div>
    <div id="pickerTranscriptBox" style="margin-top:9px;padding:7px 10px;background:#0a101b;border-left:3px solid #38bdf8;border-radius:5px;font-size:11.5px;color:#cbd5e1;"></div>
    <div id="pickerBody" class="picker-grid"></div>
  </div>
</div>

<script>
const D = {json_blob};
const SEEK_INSIDE_FRAME = 0.001;
let useLocalFileFallback = false;
D.overrides = Array.isArray(D.overrides) ? D.overrides : [];
const overrideMap = new Map();

function syncOverrideMapFromList() {{
  overrideMap.clear();
  (Array.isArray(D.overrides) ? D.overrides : []).forEach((ov) => {{
    if (ov && ov.targetType && ov.targetId) {{
      overrideMap.set(`${{ov.targetType}}:${{ov.targetId}}`, ov);
    }}
  }});
  const badgeEl = document.getElementById('overrideCountBadge');
  if (badgeEl) badgeEl.textContent = `${{overrideMap.size}} active`;
}}
function normalizeSlotIdVariants(targetId) {{
  const raw = String(targetId || '').trim();
  if (!raw) return [];
  const out = [raw];
  const m = raw.match(/^(?:slot-|ov-)?0*(\\d+)$/i);
  if (m) {{
    const num = String(parseInt(m[1], 10));
    const pad = num.padStart(3, '0');
    [`slot-${{pad}}`, `ov-${{pad}}`, num].forEach((cand) => {{
      if (!out.includes(cand)) out.push(cand);
    }});
  }}
  return out;
}}
function getOverride(targetType, targetId) {{
  const ids = normalizeSlotIdVariants(targetId);
  for (let i = 0; i < ids.length; i++) {{
    const hit = overrideMap.get(`${{targetType}}:${{ids[i]}}`);
    if (hit) return hit;
  }}
  if (targetType === 'highlight') {{
    for (let i = 0; i < ids.length; i++) {{
      const fb = overrideMap.get(`reticle:${{ids[i]}}`);
      if (fb) return fb;
    }}
  }}
  return null;
}}

function cleanRelPath(rel) {{
  return String(rel || '').replace(/\\\\/g, '/').replace(/^\\/+/, '');
}}
function fileFallbackUrl(rel) {{
  const key = cleanRelPath(rel);
  return (D.fileFallbackMap && D.fileFallbackMap[key]) ? D.fileFallbackMap[key] : '';
}}
function mediaUrl(rel) {{
  const key = cleanRelPath(rel);
  if (useLocalFileFallback) {{
    const fb = fileFallbackUrl(key);
    if (fb) return fb;
  }}
  return `${{D.mediaOrigin}}/${{key.split('/').map(encodeURIComponent).join('/')}}`;
}}
function attachFallbackOnError(el) {{
  el.addEventListener('error', () => {{
    const rel = el.dataset.relSrc || '';
    const fb = fileFallbackUrl(rel);
    if (fb && el.src !== fb) {{
      el.src = fb;
    }}
  }});
}}
function setMediaSource(el, rel) {{
  const key = cleanRelPath(rel);
  el.dataset.relSrc = key;
  const target = mediaUrl(key);
  if (el.src !== target) {{
    el.src = target;
  }}
}}

const fmt = (s) => {{
  const m = Math.floor(s / 60);
  const sec = (s % 60).toFixed(2).padStart(5, '0');
  return `${{String(m).padStart(2, '0')}}:${{sec}}`;
}};
const fmtRuler = (s) => {{
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${{String(m).padStart(2, '0')}}:${{String(sec).padStart(2, '0')}}`;
}};

// Precompute chronological cut rank & Stage-1 chronological zIndex (100% parity with ForensicDocumentaryComposition.tsx)
function refreshChronoRanks() {{
  D.overlays.slice()
    .sort((a, b) => (a.startSec - b.startSec) || ((a.slot ?? 0) - (b.slot ?? 0)))
    .forEach((o, idx) => {{ o._chronoRank = idx; }});
}}
refreshChronoRanks();

function computeOverlayVisualZ(o) {{
  const rank = o._chronoRank ?? 0;
  if (o.startSec < 25.0) {{
    return 200 + rank;
  }}
  if ((o.transitionFrames || 0) > 0) {{
    return 450 + rank;
  }}
  if (o.transitionPreset === 'act-optical-dissolve' && (o.transitionDurationFrames || 6) > 0) {{
    return 480 + rank;
  }}
  return (o.trackIndex ?? 2) * 100 + (rank % 100);
}}

function witnessFaceTargetSec(g) {{
  return Math.min(g.endSec - 0.10, g.startSec + Math.min(0.20, Math.max(0.08, g.durationSec * 0.20)));
}}

const v1 = document.getElementById('v1');
const aud = document.getElementById('masterAudio');
const playBtn = document.getElementById('playBtn');
const xrayBtn = document.getElementById('xrayBtn');
const scrubber = document.getElementById('scrubber');
const hudLayer = document.getElementById('hudLayer');
const statusOverlay = document.getElementById('statusOverlay');
const outroCurtain = document.getElementById('outroCurtain');
const tlScrollWrap = document.getElementById('tlScrollWrap');
const tlCanvas = document.getElementById('tlCanvas');
const tlRuler = document.getElementById('tlRuler');
const tlPlayhead = document.getElementById('tlPlayhead');
const zoomSlider = document.getElementById('zoomSlider');
const zoomReadout = document.getElementById('zoomReadout');
const followBtn = document.getElementById('followBtn');
const waveToggleBtn = document.getElementById('waveToggleBtn');
const tensionToggleBtn = document.getElementById('tensionToggleBtn');
const hdrRowWave = document.getElementById('hdrRowWave');
const laneWave = document.getElementById('laneWave');
const waveformCanvas = document.getElementById('waveformCanvas');
const trimTooltip = document.getElementById('trimTooltip');
const copyApproveBtn = document.getElementById('copyApproveBtn');
const refreshTokenBtn = document.getElementById('refreshTokenBtn');
const brollPickerModal = document.getElementById('brollPickerModal');
const pickerCloseBtn = document.getElementById('pickerCloseBtn');
const pickerBody = document.getElementById('pickerBody');

attachFallbackOnError(v1);
attachFallbackOnError(aud);
attachFallbackOnError(document.getElementById('ovUnderImg'));
attachFallbackOnError(document.getElementById('ovUnderFg'));
attachFallbackOnError(document.getElementById('ovUnderVid'));
attachFallbackOnError(document.getElementById('ovTopImg'));
attachFallbackOnError(document.getElementById('ovTopFg'));
attachFallbackOnError(document.getElementById('ovTopVid'));

document.getElementById('hdrTitle').textContent = `${{D.episode}} — ${{D.title}}`;
document.getElementById('studioLink').href = D.studioUrl;
scrubber.max = String(D.durationSec);
document.getElementById('v1BaseBar').textContent = `Track V1 — ${{D.episode}} Synced Broadcast Master + Coupled Mastered Audio (${{fmtRuler(D.durationSec)}})`;

setMediaSource(v1, D.v1Uri);
v1.style.objectFit = D.v1Scale > 1.05 ? 'contain' : 'cover';
const clampedV1TransY = D.v1Scale > 1.05
  ? (() => {{
      const maxSafeTy = Math.max(0, (D.v1Scale - 1.0) / (2.0 * D.v1Scale) - 0.002);
      return Math.max(-maxSafeTy, Math.min(maxSafeTy, Number(D.v1TransY) || 0));
    }})()
  : (Number(D.v1TransY) || 0);
v1.style.transform = `scale(${{D.v1Scale}}) translate(${{(Number(D.v1TransX) || 0) * 100}}%, ${{clampedV1TransY * 100}}%) rotate(${{D.v1Rot}}deg)`;
setMediaSource(aud, D.audioUri);

let M = D.manifest;
let isTimelineDirty = false;
let apiOnline = false;
let waveformVisible = true;
let tensionVisible = true;
const gateBadge = document.getElementById('gateBadge');
const appBox = document.getElementById('approvalBox');
const appCmd = document.getElementById('approvalCmd');

function currentRenderCommand() {{
  if (isTimelineDirty) {{
    return `# TIMELINE MODIFIED — Click "Làm Mới Token Sau Khi Kéo Sửa" to issue fresh SHA-256 token`;
  }}
  if (M.witness_gate_passed && M.approval_token) {{
    return `.venv\\\\Scripts\\\\python.exe scripts/render_remotion_episode.py --episode-id ${{D.episode}} --concurrency 2 --approve-draft ${{M.approval_token}}`;
  }}
  return `# LOCKED (token withheld: gate_failures=${{JSON.stringify(M.gate_failures || [])}})`;
}}

function renderApprovalAndBadges() {{
  if (isTimelineDirty) {{
    gateBadge.className = 'badge badge-warn';
    gateBadge.textContent = 'MODIFIED — CLICK REFRESH APPROVAL';
    refreshTokenBtn.classList.add('dirty');
    appBox.innerHTML = `<span style="color:#fbbf24;">Timeline trimmed live on disk (:3000 synced).</span> Click <b>Làm Mới Token Sau Khi Kéo Sửa</b> to seal the updated timeline SHA-256:`;
  }} else {{
    refreshTokenBtn.classList.remove('dirty');
    gateBadge.className = 'badge ' + (M.witness_gate_passed ? 'badge-ok' : 'badge-bad');
    gateBadge.textContent = M.witness_gate_passed ? 'PRE-RENDER GATE: PASS' : 'PRE-RENDER GATE: BLOCKED';
    if (M.witness_gate_passed) {{
      appBox.innerHTML = `<span style="color:#4ade80;">Draft verified.</span> Run NVENC render only after inspecting this CapCut-style draft:`;
    }} else {{
      appBox.innerHTML = `<span style="color:#f87171;">Render locked until gate failures above are fixed and draft is rebuilt.</span>`;
    }}
  }}
  appCmd.textContent = currentRenderCommand();
}}

function copyTextSafe(txt) {{
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    return navigator.clipboard.writeText(txt).catch(() => fallbackExecCopy(txt));
  }}
  return Promise.resolve(fallbackExecCopy(txt));
}}
function fallbackExecCopy(txt) {{
  const ta = document.createElement('textarea');
  ta.value = txt;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  try {{ document.execCommand('copy'); }} catch (e) {{}}
  document.body.removeChild(ta);
}}

async function triggerDraftRebuild() {{
  const origTxt = refreshTokenBtn.textContent;
  refreshTokenBtn.disabled = true;
  refreshTokenBtn.textContent = 'Đang Cấp Lại Token...';
  try {{
    const r = await fetch(`${{D.mediaOrigin}}/api/draft/${{encodeURIComponent(D.episode)}}/rebuild`, {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: '{{}}'
    }});
    const data = await r.json();
    if (!r.ok || data.error) throw new Error(data.error || `HTTP ${{r.status}}`);
    if (data.manifest) {{
      M = data.manifest;
      D.manifest = data.manifest;
      if (Array.isArray(data.manifest.witness_gaps)) {{
        D.witnessGaps = data.manifest.witness_gaps;
      }}
    }}
    if (Array.isArray(data.overlays)) D.overlays = data.overlays;
    if (Array.isArray(data.textLayers)) D.textLayers = data.textLayers;
    if (Array.isArray(data.overrides)) {{
      D.overrides = data.overrides;
      syncOverrideMapFromList();
    }}
    layerState.under.slot = -1;
    layerState.under.depthKey = '';
    layerState.top.slot = -1;
    layerState.top.depthKey = '';
    isTimelineDirty = false;
    renderApprovalAndBadges();
    rebuildAllNleLanes();
    drawWaveformCanvas();
    syncFrame();
    refreshTokenBtn.textContent = 'Token Đã Làm Mới ✓';
    setTimeout(() => {{ refreshTokenBtn.textContent = origTxt; }}, 2000);
    return data;
  }} catch (err) {{
    alert(`Không thể làm mới token qua :3123: ${{err.message || err}}`);
    refreshTokenBtn.textContent = origTxt;
    return null;
  }} finally {{
    refreshTokenBtn.disabled = false;
  }}
}}

refreshTokenBtn.onclick = () => {{ triggerDraftRebuild(); }};

copyApproveBtn.onclick = async () => {{
  if (isTimelineDirty && apiOnline) {{
    const rebuilt = await triggerDraftRebuild();
    if (!rebuilt) return;
  }}
  if (!M.witness_gate_passed || !M.approval_token) {{
    alert('Pre-Render Gate đang BLOCKED — vui lòng kiểm tra lỗi Gate trước khi copy lệnh Render!');
    return;
  }}
  const cmd = currentRenderCommand();
  await copyTextSafe(cmd);
  const orig = copyApproveBtn.textContent;
  copyApproveBtn.textContent = 'Đã Copy Lệnh Render MP4! ✓';
  setTimeout(() => {{ copyApproveBtn.textContent = orig; }}, 2200);
}};

fetch(`${{D.mediaOrigin}}/api/health`).then(r => r.json()).then(h => {{
  apiOnline = true;
  const b = document.getElementById('apiBadge');
  b.className = 'badge badge-ok';
  b.textContent = `:3123 Media+Trim OK | Studio :3000 ${{h.studioRunning ? 'UP' : 'OFF'}}`;
  if (!Array.isArray(D.waveformPeaks) || !D.waveformPeaks.length) {{
    fetch(`${{D.mediaOrigin}}/api/timelines/${{encodeURIComponent(D.compositionId)}}/waveform?bins=2400`)
      .then(wr => wr.json())
      .then(wd => {{
        if (Array.isArray(wd.peaks) && wd.peaks.length) {{
          D.waveformPeaks = wd.peaks;
          drawWaveformCanvas();
        }}
      }}).catch(() => {{}});
  }}
}}).catch(() => {{
  apiOnline = false;
  useLocalFileFallback = true;
  const b = document.getElementById('apiBadge');
  b.className = 'badge badge-warn';
  b.textContent = ':3123 Offline — Local Disk (file:///) Fallback Active';
  layerState.under.slot = -1;
  layerState.under.depthKey = '';
  layerState.top.slot = -1;
  layerState.top.depthKey = '';
  setMediaSource(v1, D.v1Uri);
  setMediaSource(aud, D.audioUri);
  syncFrame();
}});

const pillById = new Map();
const witSegById = new Map();
let selectedWitnessId = '';

function highlightWitnessSelection(wId) {{
  selectedWitnessId = wId || '';
  pillById.forEach((el, id) => el.classList.toggle('selected', id === selectedWitnessId));
  witSegById.forEach((el, id) => el.classList.toggle('selected', id === selectedWitnessId));
}}

function shortName(src, fallback) {{
  const s = cleanRelPath(src);
  if (!s) return fallback || '';
  const base = s.split('/').pop() || fallback || '';
  return base.replace(/\\.(mp4|jpg|jpeg|png|webp|mov)$/i, '');
}}

function drawWaveformCanvas() {{
  if (!waveformCanvas || !waveformVisible) return;
  const peaks = Array.isArray(D.waveformPeaks) ? D.waveformPeaks : [];
  document.getElementById('hdrCntWave').textContent = String(peaks.length || 0);
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const cssW = Math.max(320, laneWave.clientWidth || tlCanvas.scrollWidth || 1200);
  const cssH = Math.max(28, laneWave.clientHeight || 42);
  const targetW = Math.min(8192, Math.round(cssW * dpr));
  const targetH = Math.round(cssH * dpr);
  if (waveformCanvas.width !== targetW || waveformCanvas.height !== targetH) {{
    waveformCanvas.width = targetW;
    waveformCanvas.height = targetH;
  }}
  const ctx = waveformCanvas.getContext('2d');
  if (!ctx) return;
  ctx.clearRect(0, 0, targetW, targetH);

  // Shade Witness -3.8 dB ducking zones (amber) & Emotion-Hold windows (rose)
  D.witnessGaps.forEach((g) => {{
    const x0 = (g.startSec / D.durationSec) * targetW;
    const w = Math.max(1.5, ((g.endSec - g.startSec) / D.durationSec) * targetW);
    if (g.emotionHold) {{
      ctx.fillStyle = 'rgba(244, 63, 94, 0.22)';
      ctx.fillRect(x0, 0, w, targetH);
      ctx.fillStyle = '#fb7185';
      ctx.fillRect(x0, 0, w, Math.max(2, Math.round(2.5 * dpr)));
    }} else {{
      ctx.fillStyle = 'rgba(245, 158, 11, 0.16)';
      ctx.fillRect(x0, 0, w, targetH);
    }}
  }});

  // Center baseline
  const midY = targetH * 0.5;
  ctx.fillStyle = 'rgba(148, 163, 184, 0.22)';
  ctx.fillRect(0, Math.round(midY), targetW, 1);

  if (peaks.length) {{
    const n = peaks.length;
    const barStep = targetW / n;
    const barW = Math.max(1, barStep * 0.78);
    const maxHalf = targetH * 0.44;

    for (let i = 0; i < n; i++) {{
      const sec = ((i + 0.5) / n) * D.durationSec;
      const amp = Math.max(0.03, Math.min(1.0, Number(peaks[i]) || 0));
      const halfH = Math.max(1, amp * maxHalf);
      const activeGap = D.witnessGaps.find((g) => sec >= g.startSec && sec <= g.endSec);
      if (activeGap && activeGap.emotionHold) {{
        ctx.fillStyle = tensionVisible ? 'rgba(251, 113, 133, 0.72)' : '#fb7185';
      }} else if (activeGap) {{
        ctx.fillStyle = tensionVisible ? 'rgba(251, 191, 36, 0.72)' : '#fbbf24';
      }} else {{
        ctx.fillStyle = tensionVisible ? 'rgba(56, 189, 248, 0.52)' : '#38bdf8';
      }}
      const x = i * barStep;
      ctx.fillRect(x, midY - halfH, barW, halfH * 2);
    }}
  }}

  // V6 Narrative Tension Curve Overlay (Prosody + Music Swell + Act Climax [0..1])
  const tension = Array.isArray(D.narrativeTensionCurve) ? D.narrativeTensionCurve : [];
  if (tensionVisible && tension.length >= 2) {{
    const tn = tension.length;
    const padY = targetH * 0.10;
    const usableH = targetH - padY * 2;
    ctx.save();
    ctx.setLineDash([Math.round(4 * dpr), Math.round(4 * dpr)]);
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.28)';
    ctx.lineWidth = Math.max(1, dpr);
    const hiY = padY + usableH * (1 - 0.72);
    ctx.beginPath();
    ctx.moveTo(0, hiY);
    ctx.lineTo(targetW, hiY);
    ctx.stroke();
    ctx.setLineDash([]);

    const grad = ctx.createLinearGradient(0, 0, targetW, 0);
    grad.addColorStop(0, '#38bdf8');
    grad.addColorStop(0.45, '#f59e0b');
    grad.addColorStop(0.82, '#f43f5e');
    grad.addColorStop(1, '#fbbf24');

    ctx.beginPath();
    for (let i = 0; i < tn; i++) {{
      const x = (i / Math.max(1, tn - 1)) * targetW;
      const val = Math.max(0, Math.min(1, Number(tension[i]) || 0));
      const y = padY + usableH * (1 - val);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }}
    ctx.strokeStyle = grad;
    ctx.lineWidth = Math.max(1.8, 1.9 * dpr);
    ctx.shadowColor = 'rgba(244, 63, 94, 0.55)';
    ctx.shadowBlur = Math.round(4 * dpr);
    ctx.stroke();
    ctx.restore();
  }}
}}

waveToggleBtn.onclick = () => {{
  waveformVisible = !waveformVisible;
  waveToggleBtn.classList.toggle('btn-active', waveformVisible);
  waveToggleBtn.textContent = `Waveform: ${{waveformVisible ? 'ON' : 'OFF'}}`;
  hdrRowWave.style.display = waveformVisible ? 'flex' : 'none';
  laneWave.style.display = waveformVisible ? 'block' : 'none';
  if (waveformVisible) requestAnimationFrame(drawWaveformCanvas);
}};
tensionToggleBtn.onclick = () => {{
  tensionVisible = !tensionVisible;
  tensionToggleBtn.classList.toggle('btn-active', tensionVisible);
  tensionToggleBtn.textContent = `Tension: ${{tensionVisible ? 'ON' : 'OFF'}}`;
  if (!waveformVisible && tensionVisible) {{
    waveToggleBtn.click();
  }} else {{
    requestAnimationFrame(drawWaveformCanvas);
  }}
}};
window.addEventListener('resize', () => requestAnimationFrame(drawWaveformCanvas));

// V6 1-Click Top-6 OpenCLIP B-Roll Picker Modal (:3123 /slot-alternatives + /swap-slot)
function closeBrollPicker() {{
  if (!brollPickerModal) return;
  brollPickerModal.querySelectorAll('video').forEach((v) => {{ try {{ v.pause(); }} catch (e) {{}} }});
  brollPickerModal.style.display = 'none';
}}
pickerCloseBtn.onclick = closeBrollPicker;
brollPickerModal.addEventListener('click', (ev) => {{
  if (ev.target === brollPickerModal) closeBrollPicker();
}});

async function openBrollPicker(ov) {{
  if (!ov || !brollPickerModal) return;
  seekTo(Math.min(ov.endSec - 0.05, ov.startSec + 0.25));
  const dur = Math.max(0.1, ov.endSec - ov.startSec);
  document.getElementById('pickerHdrTitle').textContent = `Tầng 4 B-Roll Slot #${{ov.slot}} [${{fmt(ov.startSec)}} – ${{fmt(ov.endSec)}} | ${{dur.toFixed(2)}}s]`;
  document.getElementById('pickerHdrSub').textContent = `Đang dùng: ${{shortName(ov.src, ov.label)}} — Chọn 1 trong Top-6 OpenCLIP B-Roll tương thích H.264 bên dưới:`;
  document.getElementById('pickerTranscriptBox').textContent = ov.label || 'Đang tải ngữ cảnh lời thoại & Top-6 OpenCLIP...';
  pickerBody.innerHTML = `<div style="grid-column:1/-1;padding:18px;color:#94a3b8;font-size:12.5px;">Đang truy vấn Top-6 OpenCLIP B-Roll từ :3123...</div>`;
  brollPickerModal.style.display = 'flex';

  if (!apiOnline) {{
    pickerBody.innerHTML = `<div style="grid-column:1/-1;padding:18px;color:#fbbf24;font-size:12.5px;">Server :3123 đang offline — khởi động lại Remotion API (:3123) để duyệt và tráo nóng Top-6 OpenCLIP B-Roll!</div>`;
    return;
  }}

  try {{
    const url = `${{D.mediaOrigin}}/api/timelines/${{encodeURIComponent(D.compositionId)}}/slot-alternatives?slot=${{encodeURIComponent(ov.id || ov.slot)}}&limit=6`;
    const r = await fetch(url);
    const data = await r.json();
    if (!r.ok || data.error) throw new Error(data.error || `HTTP ${{r.status}}`);
    document.getElementById('pickerTranscriptBox').textContent = `Lời thoại tại slot: "${{data.transcriptContext || ov.label || ''}}" (Nguồn: ${{data.sourceArtifact || 'openclip'}})`;
    const alts = Array.isArray(data.alternatives) ? data.alternatives : [];
    if (!alts.length) {{
      pickerBody.innerHTML = `<div style="grid-column:1/-1;padding:18px;color:#94a3b8;">Không tìm thấy ứng viên B-Roll thay thế đủ độ dài (&ge; ${{dur.toFixed(2)}}s).</div>`;
      return;
    }}
    pickerBody.innerHTML = '';
    alts.forEach((cand, idx) => {{
      const card = document.createElement('div');
      card.className = 'alt-card';
      const vWrap = document.createElement('div');
      vWrap.className = 'alt-vid-wrap';
      const vid = document.createElement('video');
      vid.muted = true;
      vid.loop = true;
      vid.playsInline = true;
      vid.preload = 'metadata';
      vid.src = cand.previewUrl || mediaUrl(cand.src);
      card.addEventListener('mouseenter', () => {{ vid.play().catch(() => {{}}); }});
      card.addEventListener('mouseleave', () => {{ vid.pause(); }});
      vWrap.appendChild(vid);
      card.appendChild(vWrap);

      const meta = document.createElement('div');
      meta.className = 'alt-meta';
      const cctHtml = cand.cctK ? `<span class="alt-pill">${{cand.cctK}}K</span>` : '';
      const durHtml = cand.durationSec ? `<span class="alt-pill">${{Number(cand.durationSec).toFixed(1)}}s</span>` : '';
      const flowHtml = cand.motionFlowPxS ? `<span class="alt-pill">Flow ${{cand.motionFlowPxS}}</span>` : '';
      meta.innerHTML = `
        <div>
          <div style="font-weight:700;color:#e2e8f0;word-break:break-word;margin-bottom:4px;">#${{idx + 1}} ${{shortName(cand.src, cand.filename)}}</div>
          <div class="alt-badges">
            <span class="alt-pill" style="color:#4ade80;border-color:rgba(74,222,128,0.4);">Sim ${{Number(cand.netScore || 0).toFixed(3)}}</span>
            ${{cctHtml}}${{durHtml}}${{flowHtml}}
          </div>
        </div>
      `;
      const actBtn = document.createElement('button');
      actBtn.type = 'button';
      if (cand.inUseOnTimeline) {{
        actBtn.className = 'btn btn-xs';
        actBtn.disabled = true;
        actBtn.style.opacity = '0.5';
        actBtn.textContent = 'Đang Dùng Ở Slot Khác';
      }} else {{
        actBtn.className = 'btn btn-xs btn-primary';
        actBtn.textContent = 'Thay B-Roll Này ✓';
        actBtn.onclick = async () => {{
          actBtn.disabled = true;
          actBtn.textContent = 'Đang Tráo Clip...';
          try {{
            const sr = await fetch(`${{D.mediaOrigin}}/api/timelines/${{encodeURIComponent(D.compositionId)}}/swap-slot`, {{
              method: 'POST',
              headers: {{ 'Content-Type': 'application/json' }},
              body: JSON.stringify({{ slotOrId: ov.id || ov.slot, newSrc: cand.src, trimBeforeSec: 0 }}),
            }});
            const sRes = await sr.json();
            if (!sr.ok || sRes.error) throw new Error(sRes.error || `HTTP ${{sr.status}}`);
            const targetIdx = D.overlays.findIndex((x) => x.id === ov.id || Number(x.slot) === Number(ov.slot));
            if (targetIdx >= 0 && sRes.updatedSlot) {{
              D.overlays[targetIdx] = sRes.updatedSlot;
            }}
            if (Array.isArray(sRes.textLayers)) {{
              D.textLayers = sRes.textLayers;
            }}
            isTimelineDirty = true;
            layerState.under.slot = -1;
            layerState.under.depthKey = '';
            layerState.top.slot = -1;
            layerState.top.depthKey = '';
            renderApprovalAndBadges();
            rebuildAllNleLanes();
            syncFrame();
            closeBrollPicker();
          }} catch (swapErr) {{
            alert(`Không thể thay B-Roll: ${{swapErr.message || swapErr}}`);
            actBtn.disabled = false;
            actBtn.textContent = 'Thay B-Roll Này ✓';
          }}
        }};
      }}
      meta.appendChild(actBtn);
      card.appendChild(meta);
      pickerBody.appendChild(card);
    }});
  }} catch (err) {{
    pickerBody.innerHTML = `<div style="grid-column:1/-1;padding:18px;color:#f87171;">Lỗi tải Top-6 OpenCLIP: ${{err.message || err}}</div>`;
  }}
}}

// Interactive Mouse Drag-to-Trim Engine (1/30s frame snap + live :3123 disk write & :3000 HMR)
let activeTrimDrag = null;
let suppressNextHandleClick = false;

function attachTrimHandles(segEl, cfg) {{
  ['left', 'right'].forEach((side) => {{
    const h = document.createElement('div');
    h.className = `trim-handle ${{side}}`;
    h.dataset.edge = side === 'left' ? 'start' : 'end';
    h.title = `Drag to trim ${{cfg.label}} ${{side === 'left' ? 'IN (start)' : 'OUT (end)'}} [1/30s frame snap]`;
    h.addEventListener('mousedown', (ev) => startTrimDrag(ev, segEl, cfg, side === 'left' ? 'start' : 'end'));
    h.addEventListener('click', (ev) => {{
      if (suppressNextHandleClick) {{
        suppressNextHandleClick = false;
        ev.stopPropagation();
      }}
    }});
    segEl.appendChild(h);
  }});
}}

function snapFrameSec(sec) {{
  return Math.round(sec * D.fps) / D.fps;
}}

function startTrimDrag(ev, segEl, cfg, edge) {{
  ev.preventDefault();
  ev.stopPropagation();
  const rect = tlCanvas.getBoundingClientRect();
  activeTrimDrag = {{
    segEl,
    cfg,
    edge,
    origStart: cfg.startSec,
    origEnd: cfg.endSec,
    previewSec: edge === 'start' ? cfg.startSec : cfg.endSec,
    canvasLeft: rect.left,
    canvasWidth: Math.max(1, rect.width),
    moved: false,
  }};
  document.body.style.cursor = 'ew-resize';
  trimTooltip.style.display = 'block';
  updateTrimTooltip(ev.clientX, ev.clientY, activeTrimDrag.previewSec);
}}

function updateTrimTooltip(clientX, clientY, newSec) {{
  if (!activeTrimDrag) return;
  const d = activeTrimDrag;
  const s = d.edge === 'start' ? newSec : d.origStart;
  const e = d.edge === 'end' ? newSec : d.origEnd;
  const dur = Math.max(0.05, e - s);
  const delta = newSec - (d.edge === 'start' ? d.origStart : d.origEnd);
  const sign = delta >= 0 ? '+' : '';
  trimTooltip.textContent = `${{d.cfg.label}} [${{d.edge.toUpperCase()}}] → ${{fmt(newSec)}} (${{sign}}${{delta.toFixed(2)}}s | dur=${{dur.toFixed(2)}}s)`;
  trimTooltip.style.left = `${{Math.min(window.innerWidth - 290, Math.max(8, clientX + 12))}}px`;
  trimTooltip.style.top = `${{Math.max(8, clientY - 34)}}px`;
}}

window.addEventListener('mousemove', (ev) => {{
  if (!activeTrimDrag) return;
  const rect = tlCanvas.getBoundingClientRect();
  const pct = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
  const minSpan = activeTrimDrag.cfg.targetType === 'witness_gap' ? 1.50 : 0.40;
  const maxSpan = activeTrimDrag.cfg.targetType === 'witness_gap' ? 4.85 : D.durationSec;
  let snapped = snapFrameSec(pct * D.durationSec);
  if (activeTrimDrag.edge === 'start') {{
    snapped = Math.max(0, Math.min(activeTrimDrag.origEnd - minSpan, Math.max(activeTrimDrag.origEnd - maxSpan, snapped)));
    activeTrimDrag.segEl.style.left = `${{(snapped / D.durationSec) * 100}}%`;
    activeTrimDrag.segEl.style.width = `${{Math.max(0.09, ((activeTrimDrag.origEnd - snapped) / D.durationSec) * 100)}}%`;
  }} else {{
    snapped = Math.min(D.durationSec, Math.max(activeTrimDrag.origStart + minSpan, Math.min(activeTrimDrag.origStart + maxSpan, snapped)));
    activeTrimDrag.segEl.style.width = `${{Math.max(0.09, ((snapped - activeTrimDrag.origStart) / D.durationSec) * 100)}}%`;
  }}
  activeTrimDrag.previewSec = snapped;
  activeTrimDrag.moved = Math.abs(snapped - (activeTrimDrag.edge === 'start' ? activeTrimDrag.origStart : activeTrimDrag.origEnd)) >= (0.5 / D.fps);
  updateTrimTooltip(ev.clientX, ev.clientY, snapped);
  seekToCutBoundary(snapped);
}});

window.addEventListener('mouseup', async () => {{
  if (!activeTrimDrag) return;
  const drag = activeTrimDrag;
  activeTrimDrag = null;
  document.body.style.cursor = '';
  trimTooltip.style.display = 'none';
  if (!drag.moved) {{
    return;
  }}
  suppressNextHandleClick = true;
  setTimeout(() => {{ suppressNextHandleClick = false; }}, 120);
  if (!apiOnline) {{
    alert('Server :3123 đang offline — không thể ghi trực tiếp vào timeline JSON!');
    rebuildAllNleLanes();
    return;
  }}
  try {{
    const resp = await fetch(`${{D.mediaOrigin}}/api/timelines/${{encodeURIComponent(D.compositionId)}}/trim-edge`, {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{
        targetType: drag.cfg.targetType,
        idOrIndex: drag.cfg.idOrIndex,
        edge: drag.edge,
        newTimeSec: drag.previewSec,
      }}),
    }});
    const res = await resp.json();
    if (!resp.ok || res.error) throw new Error(res.error || `HTTP ${{resp.status}}`);

    if (Array.isArray(res.overlays)) {{
      res.overlays.forEach((o) => {{
        const key = cleanRelPath(o.src);
        if (key && !(D.fileFallbackMap && D.fileFallbackMap[key])) {{
          D.fileFallbackMap = D.fileFallbackMap || {{}};
        }}
      }});
      D.overlays = res.overlays;
    }}
    if (Array.isArray(res.textLayers)) {{
      D.textLayers = res.textLayers;
    }}
    if (Array.isArray(res.witnessGaps)) {{
      const prevMeta = D.witnessGaps.slice();
      D.witnessGaps = res.witnessGaps.map((ng, idx) => {{
        const wid = `W${{String(ng.index || idx + 1).padStart(2, '0')}}`;
        const match = prevMeta.find((pg) => Math.abs(pg.startSec - ng.startSec) < 1.2 || Math.abs(pg.endSec - ng.endSec) < 1.2) || {{}};
        const isEmo = Boolean(match.emotionHold);
        const maxAllow = isEmo ? 4.85 : 4.05;
        const durOk = ng.durationSec >= 1.95 && ng.durationSec <= maxAllow;
        return {{
          id: wid,
          index: ng.index || idx + 1,
          startSec: ng.startSec,
          endSec: ng.endSec,
          durationSec: ng.durationSec,
          stage: ng.startSec < 20.0 ? 'STAGE_1' : (ng.startSec < 150.0 ? 'STAGE_2' : 'STAGE_3'),
          emotionHold: isEmo,
          emotionScore: match.emotionScore || 0,
          emotionLabel: match.emotionLabel || '',
          speaker: match.speaker || '',
          faceVerified: match.faceVerified !== false,
          transcriptSnippet: match.transcriptSnippet || '',
          passed: durOk && (match.faceVerified !== false),
        }};
      }});
    }}
    isTimelineDirty = true;
    layerState.under.slot = -1;
    layerState.under.depthKey = '';
    layerState.top.slot = -1;
    layerState.top.depthKey = '';
    renderApprovalAndBadges();
    rebuildAllNleLanes();
    drawWaveformCanvas();
    seekToCutBoundary(drag.previewSec);
  }} catch (err) {{
    alert(`Trim lỗi: ${{err.message || err}}`);
    rebuildAllNleLanes();
  }}
}});

function rebuildAllNleLanes() {{
  refreshChronoRanks();
  const t2Clips = D.overlays.filter(o => {{ const ti = o.trackIndex ?? 2; return (ti === 3 ? 3 : (ti >= 4 ? 4 : 2)) === 2; }});
  const t3Clips = D.overlays.filter(o => (o.trackIndex ?? 2) === 3);
  const t4Clips = D.overlays.filter(o => (o.trackIndex ?? 2) >= 4);
  const emoCount = D.witnessGaps.filter(g => g.emotionHold).length;
  const calloutCount = D.overlays.filter(o => o.type === 'IMAGE' && o.evidenceCallout).length;
  const docHiSlots = D.overlays.filter(o => o.type === 'IMAGE' && Array.isArray(o.documentHighlights) && o.documentHighlights.length > 0);
  const mapLayers = D.textLayers.filter(l => l.enabled !== false && l.stylePreset === 'crime-scene-map');
  const waveLayers = D.textLayers.filter(l => l.enabled !== false && l.stylePreset === 'forensic-waveform');
  const depthCount = D.overlays.filter(o => o.type === 'IMAGE' && o.depthMapSrc).length;
  const microTransCount = D.overlays.filter(o => o.transitionPreset && o.transitionPreset !== 'none').length;
  const tensionBins = Array.isArray(D.narrativeTensionCurve) ? D.narrativeTensionCurve.length : 0;

  document.getElementById('cntHud').textContent = String(D.textLayers.length);
  document.getElementById('cntT4').textContent = String(t4Clips.length);
  document.getElementById('cntT3').textContent = String(t3Clips.length);
  document.getElementById('cntT2').textContent = String(t2Clips.length);
  document.getElementById('cntW').textContent = String(D.witnessGaps.length);
  document.getElementById('cntEmo').textContent = String(emoCount);
  document.getElementById('hdrCntHud').textContent = String(D.textLayers.length);
  document.getElementById('hdrCntT4').textContent = String(t4Clips.length);
  document.getElementById('hdrCntT3').textContent = String(t3Clips.length);
  document.getElementById('hdrCntT2').textContent = String(t2Clips.length);
  document.getElementById('hdrCntV1').textContent = `${{D.witnessGaps.length}} #W`;
  document.getElementById('hdrCntGt').textContent = `${{M.ground_truth_revealed}}/${{M.ground_truth_total}}`;
  document.getElementById('witCountLbl').textContent = String(D.witnessGaps.length);

  document.getElementById('metricsList').innerHTML = [
    `<div>CapCut Layers: <b>T2=${{t2Clips.length}}</b> (&lt;2:30 Vid) &bull; <b>T3=${{t3Clips.length}}</b> (100% Photo, <b>${{calloutCount}}</b> Reticles, <b>${{docHiSlots.length}}</b> Highlighter) &bull; <b>T4=${{t4Clips.length}}</b> (&ge;2:30 Vid)</div>`,
    `<div>V6.2 Visuals: <b>2.5D=${{depthCount}}</b> &bull; <b>Highlighter=${{docHiSlots.length}}</b> &bull; <b>Map=${{mapLayers.length}}</b> &bull; <b>Waveform=${{waveLayers.length}}</b></div>`,
    `<div>Open Witness Gaps: <b>${{D.witnessGaps.length}}</b> (Emotion Hold: <b>${{emoCount}}</b>) &bull; YuNet: <b>${{M.verified_face_gaps}}/${{M.witness_gaps_total}}</b></div>`,
    `<div>Max Witness Drought: <b>${{M.max_witness_drought_sec}}s</b> &bull; Word Splits: <b>${{M.witness_split_gaps}}</b></div>`,
    `<div>GT Witness Recall: <b>${{(M.ground_truth_witness_recall * 100).toFixed(1)}}%</b> (${{M.ground_truth_revealed}}/${{M.ground_truth_total}}) &bull; Missing Media: <b>${{M.missing_media_count}}</b></div>`,
    M.visual_hygiene_metrics ? `<div>Visual Hygiene: <b>EarlyDup=${{M.visual_hygiene_metrics.early_path_repeat_count + M.visual_hygiene_metrics.early_phash_repeat_count}}</b> &bull; <b>T2Dup=${{M.visual_hygiene_metrics.tang2_video_repeat_count}}</b> &bull; <b>Sidebar=${{M.visual_hygiene_metrics.sidebar_or_letterbox_count}}</b> &bull; <b>Junk=${{M.visual_hygiene_metrics.legacy_junk_asset_count}}</b></div>` : '',
    M.gate_failures && M.gate_failures.length ? `<div style="color:#f87171;margin-top:4px;">Blocked: ${{M.gate_failures.join('; ')}}</div>` : ''
  ].join('');

  const visHiGrid = document.getElementById('visHiPillGrid');
  const visHiCountLbl = document.getElementById('visHiCountLbl');
  if (visHiGrid && visHiCountLbl) {{
    const hiItems = [];
    docHiSlots.forEach((o, idx) => {{
      const firstLbl = (o.documentHighlights[0] && o.documentHighlights[0].label) ? o.documentHighlights[0].label : shortName(o.src, o.label);
      const oid = o.id || `slot-${{String(o.slot).padStart(3, '0')}}`;
      hiItems.push({{
        cls: 'hi-doc',
        targetType: 'highlight',
        targetId: oid,
        startSec: o.startSec,
        endSec: o.endSec,
        seekSec: Math.min(o.endSec - 0.35, o.startSec + Math.max(1.35, (o.endSec - o.startSec) * 0.48)),
        label: `&#9998; Dạ quang #${{idx + 1}} [${{fmt(o.startSec)}}]`,
        tip: `Vệt bút dạ quang #${{idx + 1}} (Slot #${{o.slot}}) [${{fmt(o.startSec)}} -> ${{fmt(o.endSec)}}]: ${{firstLbl}} (Click to inspect & nudge in Override Studio)`,
      }});
    }});
    mapLayers.forEach((l, idx) => {{
      hiItems.push({{
        cls: 'hi-map',
        targetType: 'text',
        targetId: l.id,
        startSec: l.startSec,
        endSec: l.endSec,
        seekSec: Math.min(l.endSec - 0.35, l.startSec + Math.max(1.20, (l.endSec - l.startSec) * 0.42)),
        label: `&#9678; Bản đồ #${{idx + 1}} [${{fmt(l.startSec)}}]`,
        tip: `Bản đồ vụ án #${{idx + 1}} [${{fmt(l.startSec)}} -> ${{fmt(l.endSec)}}]: ${{l.text}} (Click to inspect & nudge in Override Studio)`,
      }});
    }});
    waveLayers.forEach((l, idx) => {{
      hiItems.push({{
        cls: 'hi-wav',
        targetType: 'text',
        targetId: l.id,
        startSec: l.startSec,
        endSec: l.endSec,
        seekSec: Math.min(l.endSec - 0.35, l.startSec + Math.max(1.20, (l.endSec - l.startSec) * 0.40)),
        label: `&#9835; Sóng âm #${{idx + 1}} [${{fmt(l.startSec)}}]`,
        tip: `Sóng âm điều tra #${{idx + 1}} [${{fmt(l.startSec)}} -> ${{fmt(l.endSec)}}]: ${{l.text}} (Click to inspect & nudge in Override Studio)`,
      }});
    }});
    hiItems.sort((a, b) => a.startSec - b.startSec);
    visHiCountLbl.textContent = String(hiItems.length);
    visHiGrid.innerHTML = '';
    hiItems.forEach((it) => {{
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `vhi-pill ${{it.cls}}`;
      btn.innerHTML = it.label;
      btn.title = it.tip;
      btn.onclick = () => {{
        highlightWitnessSelection('');
        if (currentZoom < 5.0) setTimelineZoom(5.0, it.seekSec);
        selectTargetInOverrideInspector(it.targetType, it.targetId, it.seekSec);
      }};
      visHiGrid.appendChild(btn);
    }});
  }}

  const pillGrid = document.getElementById('pillGrid');
  pillGrid.innerHTML = '';
  pillById.clear();
  D.witnessGaps.forEach((g) => {{
    const b = document.createElement('button');
    b.className = 'w-pill' + (g.passed ? '' : ' bad') + (g.emotionHold ? ' emo' : '') + (g.id === selectedWitnessId ? ' selected' : '');
    b.dataset.wid = g.id;
    b.innerHTML = `#${{g.id}} ${{fmt(g.startSec)}} (${{g.durationSec.toFixed(1)}}s)${{g.emotionHold ? '<span class="emo-tag">&hearts; EMO</span>' : ''}}`;
    b.title = `${{g.id}} [${{fmt(g.startSec)}} -> ${{fmt(g.endSec)}}]${{g.emotionHold ? ' [EMOTION HOLD <=4.85s]' : ''}} ${{g.transcriptSnippet || ''}}`;
    b.onclick = () => jumpToWitnessGap(g);
    pillGrid.appendChild(b);
    pillById.set(g.id, b);
  }});

  const laneHud = document.getElementById('laneHud');
  laneHud.innerHTML = '';
  D.textLayers.forEach((l) => {{
    const el = document.createElement('div');
    el.className = 'clip-seg hud';
    el.style.cursor = 'pointer';
    el.style.left = `${{(l.startSec / D.durationSec) * 100}}%`;
    el.style.width = `${{Math.max(0.18, ((l.endSec - l.startSec) / D.durationSec) * 100)}}%`;
    const ovEntry = getOverride('text', l.id);
    const effText = (ovEntry && ovEntry.text) ? ovEntry.text : l.text;
    const lbl = `[${{l.badge || l.stylePreset || 'HUD'}}] ${{effText}}`;
    el.textContent = lbl;
    el.title = `${{lbl}} [${{fmt(l.startSec)}} - ${{fmt(l.endSec)}}] (Click to inspect & nudge in Override Studio)`;
    if (ovEntry && ovEntry.enabled === false) el.style.opacity = '0.35';
    el.addEventListener('click', (ev) => {{
      ev.stopPropagation();
      selectTargetInOverrideInspector('text', l.id, l.startSec);
    }});
    laneHud.appendChild(el);
  }});

  function populateOverlayLane(laneEl, clips, clsName) {{
    laneEl.innerHTML = '';
    clips.forEach((o) => {{
      const el = document.createElement('div');
      el.className = `clip-seg ${{clsName}}`;
      const dur = Math.max(0.05, o.endSec - o.startSec);
      el.style.left = `${{(o.startSec / D.durationSec) * 100}}%`;
      el.style.width = `${{Math.max(0.09, (dur / D.durationSec) * 100)}}%`;
      const depthBadge = o.depthMapSrc ? '◈ ' : '';
      const hiBadge = (Array.isArray(o.documentHighlights) && o.documentHighlights.length) ? '✎ ' : '';
      const callBadge = (!hiBadge && o.evidenceCallout) ? '⌖ ' : '';
      const transBadge = (o.transitionPreset && o.transitionPreset !== 'none') ? '✦ ' : '';
      const nameStr = `#${{String(o.slot).padStart(3, '0')}} ${{depthBadge}}${{hiBadge}}${{callBadge}}${{transBadge}}${{shortName(o.src, o.label)}} (${{dur.toFixed(1)}}s)`;
      const span = document.createElement('span');
      span.textContent = nameStr;
      span.style.pointerEvents = 'none';
      el.appendChild(span);
      const swapHint = clsName === 't4' ? ' | Click to Swap Top-6 OpenCLIP B-Roll' : ' | Click to Seek & Inspect Override';
      el.title = `Tầng ${{o.trackIndex ?? 2}} ${{nameStr}} [${{fmt(o.startSec)}} - ${{fmt(o.endSec)}}] (Drag edges to trim${{swapHint}})`;
      if (clsName === 't4') {{
        el.addEventListener('click', (ev) => {{
          if (activeTrimDrag) return;
          ev.stopPropagation();
          openBrollPicker(o);
        }});
      }} else {{
        el.style.cursor = 'pointer';
        el.addEventListener('click', (ev) => {{
          if (activeTrimDrag) return;
          ev.stopPropagation();
          const hasHi = Array.isArray(o.documentHighlights) && o.documentHighlights.length > 0;
          selectTargetInOverrideInspector(hasHi ? 'highlight' : (o.evidenceCallout ? 'reticle' : 'overlay'), o.id || `slot-${{String(o.slot).padStart(3, '0')}}`, o.startSec);
        }});
      }}
      attachTrimHandles(el, {{
        targetType: 'overlay',
        idOrIndex: o.id || o.slot,
        startSec: o.startSec,
        endSec: o.endSec,
        label: `Tầng ${{o.trackIndex ?? 2}} #${{o.slot}}`,
      }});
      laneEl.appendChild(el);
    }});
  }}
  populateOverlayLane(document.getElementById('laneT4'), t4Clips, 't4');
  populateOverlayLane(document.getElementById('laneT3'), t3Clips, 't3');
  populateOverlayLane(document.getElementById('laneT2'), t2Clips, 't2');

  tlCanvas.querySelectorAll('.wit-guide').forEach((n) => n.remove());
  const laneT1 = document.getElementById('laneT1');
  laneT1.querySelectorAll('.clip-seg.wit').forEach((n) => n.remove());
  witSegById.clear();

  D.witnessGaps.forEach((g) => {{
    const guide = document.createElement('div');
    guide.className = 'wit-guide';
    guide.style.left = `${{(g.startSec / D.durationSec) * 100}}%`;
    guide.style.width = `${{Math.max(0.12, ((g.endSec - g.startSec) / D.durationSec) * 100)}}%`;
    tlCanvas.appendChild(guide);

    const el = document.createElement('div');
    el.className = 'clip-seg wit' + (g.passed ? '' : ' bad') + (g.emotionHold ? ' emo' : '') + (g.id === selectedWitnessId ? ' selected' : '');
    el.dataset.wid = g.id;
    el.style.left = `${{(g.startSec / D.durationSec) * 100}}%`;
    el.style.width = `${{Math.max(0.16, ((g.endSec - g.startSec) / D.durationSec) * 100)}}%`;
    const span = document.createElement('span');
    span.textContent = `#${{g.id}}${{g.emotionHold ? ' ♥' : ''}} (${{g.durationSec.toFixed(1)}}s)`;
    span.style.pointerEvents = 'none';
    el.appendChild(span);
    el.title = `#${{g.id}} OPEN WITNESS CUTAWAY${{g.emotionHold ? ' [EMOTION HOLD]' : ''}} [${{fmt(g.startSec)}} - ${{fmt(g.endSec)}}] ${{g.transcriptSnippet || ''}}`;
    el.addEventListener('click', (ev) => {{
      ev.stopPropagation();
      jumpToWitnessGap(g);
    }});
    attachTrimHandles(el, {{
      targetType: 'witness_gap',
      idOrIndex: g.id,
      startSec: g.startSec,
      endSec: g.endSec,
      label: `Witness #${{g.id}}`,
    }});
    laneT1.appendChild(el);
    witSegById.set(g.id, el);
  }});

  const laneGt = document.getElementById('laneGt');
  laneGt.innerHTML = '';
  D.gtWitnesses.forEach((w) => {{
    const el = document.createElement('div');
    el.className = 'clip-seg gt';
    el.style.left = `${{(w.startSec / D.durationSec) * 100}}%`;
    el.style.width = `${{Math.max(0.14, ((w.endSec - w.startSec) / D.durationSec) * 100)}}%`;
    el.style.background = w.revealed ? '#16a34a' : '#dc2626';
    el.title = `${{w.id}} ${{w.speaker || ''}} [${{fmt(w.startSec)}}-${{fmt(w.endSec)}}] ${{w.revealed ? 'OPEN' : 'COVERED BY OVERLAY'}}`;
    laneGt.appendChild(el);
  }});
}}

renderApprovalAndBadges();
rebuildAllNleLanes();

// Stage 1 -> Stage 2 (00:20) & Stage 2 -> Stage 3 (02:30) CapCut boundary guides
[
  {{ sec: 20.0, label: '00:20 Stage 2' }},
  {{ sec: 150.0, label: '02:30 Stage 3 (B-Roll)' }}
].forEach((mk) => {{
  if (mk.sec < D.durationSec) {{
    const mEl = document.createElement('div');
    mEl.className = 'stage-marker';
    mEl.style.left = `${{(mk.sec / D.durationSec) * 100}}%`;
    mEl.innerHTML = `<span>${{mk.label}}</span>`;
    tlCanvas.appendChild(mEl);
  }}
}});

// Zoom & Timecode Ruler Engine
let currentZoom = 1.0;
let autoFollow = true;

function renderRulerTicks(zoom) {{
  tlRuler.innerHTML = '';
  let majorStep = 120;
  let minorStep = 30;
  if (zoom >= 16) {{ majorStep = 5; minorStep = 1; }}
  else if (zoom >= 8) {{ majorStep = 15; minorStep = 5; }}
  else if (zoom >= 4) {{ majorStep = 30; minorStep = 10; }}
  else if (zoom >= 2) {{ majorStep = 60; minorStep = 15; }}

  for (let s = 0; s <= D.durationSec; s += minorStep) {{
    const isMajor = (s % majorStep) === 0;
    const tk = document.createElement('div');
    tk.className = 'ruler-tick' + (isMajor ? '' : ' minor');
    tk.style.left = `${{(s / D.durationSec) * 100}}%`;
    if (isMajor) tk.textContent = fmtRuler(s);
    tlRuler.appendChild(tk);
  }}
}}

function setTimelineZoom(newZoom, anchorSec) {{
  const z = Math.max(1.0, Math.min(25.0, Number(newZoom) || 1.0));
  const focusSec = (anchorSec !== undefined && anchorSec !== null) ? anchorSec : (aud.currentTime || 0);
  currentZoom = z;
  tlCanvas.style.width = `${{(z * 100).toFixed(1)}}%`;
  tlCanvas.classList.toggle('zoom-compact', z < 2.5);
  tlCanvas.classList.toggle('trim-ready', z >= 2.0);
  zoomSlider.value = String(z);
  zoomReadout.textContent = `${{z.toFixed(1)}}x`;
  document.querySelectorAll('.zoom-btn').forEach((b) => {{
    b.classList.toggle('btn-active', Math.abs(Number(b.dataset.zoom) - z) < 0.08);
  }});
  renderRulerTicks(z);
  requestAnimationFrame(() => {{
    const totalW = tlCanvas.scrollWidth;
    const viewW = tlScrollWrap.clientWidth;
    if (totalW > viewW) {{
      const targetX = (focusSec / D.durationSec) * totalW - viewW * 0.42;
      tlScrollWrap.scrollLeft = Math.max(0, Math.min(totalW - viewW, targetX));
    }} else {{
      tlScrollWrap.scrollLeft = 0;
    }}
    drawWaveformCanvas();
  }});
}}

document.querySelectorAll('.zoom-btn').forEach((b) => {{
  b.onclick = () => setTimelineZoom(Number(b.dataset.zoom), aud.currentTime || 0);
}});
zoomSlider.oninput = () => setTimelineZoom(Number(zoomSlider.value), aud.currentTime || 0);
followBtn.onclick = () => {{
  autoFollow = !autoFollow;
  followBtn.classList.toggle('btn-active', autoFollow);
  followBtn.textContent = `Follow: ${{autoFollow ? 'ON' : 'OFF'}}`;
}};
tlScrollWrap.addEventListener('wheel', (ev) => {{
  if (ev.ctrlKey || ev.metaKey) {{
    ev.preventDefault();
    const rect = tlCanvas.getBoundingClientRect();
    const pct = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
    const factor = ev.deltaY < 0 ? 1.28 : 0.78;
    setTimelineZoom(currentZoom * factor, pct * D.durationSec);
  }}
}}, {{ passive: false }});

function scrubFromPointerEvent(ev) {{
  if (activeTrimDrag) return;
  const rect = tlCanvas.getBoundingClientRect();
  const pct = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
  highlightWitnessSelection('');
  seekTo(pct * D.durationSec);
}}
let isDraggingTimeline = false;
tlRuler.addEventListener('mousedown', (ev) => {{ if (!activeTrimDrag) {{ isDraggingTimeline = true; scrubFromPointerEvent(ev); }} }});
document.querySelectorAll('.nle-lane').forEach((lane) => {{
  lane.addEventListener('click', (ev) => scrubFromPointerEvent(ev));
}});
window.addEventListener('mousemove', (ev) => {{ if (isDraggingTimeline && !activeTrimDrag) scrubFromPointerEvent(ev); }});
window.addEventListener('mouseup', () => {{ isDraggingTimeline = false; }});

setTimelineZoom(1.0, 0);

let xrayMode = false;
const layerState = {{
  under: {{ box: document.getElementById('ovUnder'), img: document.getElementById('ovUnderImg'), fg: document.getElementById('ovUnderFg'), vid: document.getElementById('ovUnderVid'), flash: document.getElementById('ovUnderFlash'), hiInk: document.getElementById('ovUnderHiInk'), hiChrome: document.getElementById('ovUnderHiChrome'), reticle: document.getElementById('ovUnderReticle'), slot: -1, depthKey: '' }},
  top:   {{ box: document.getElementById('ovTop'),   img: document.getElementById('ovTopImg'),   fg: document.getElementById('ovTopFg'),   vid: document.getElementById('ovTopVid'),   flash: document.getElementById('ovTopFlash'),   hiInk: document.getElementById('ovTopHiInk'),   hiChrome: document.getElementById('ovTopHiChrome'),   reticle: document.getElementById('ovTopReticle'),   slot: -1, depthKey: '' }}
}};

function isPortraitSrc(src) {{
  const s = String(src || '').toLowerCase();
  return s.includes('/nan_nhan/') || s.includes('/hung_thu/');
}}

function parseOriginFractions(originStr) {{
  const parts = String(originStr || 'center center').trim().split(/\\s+/);
  const parseTok = (tok, isY) => {{
    if (!tok) return 0.5;
    const low = tok.toLowerCase();
    if (low === 'center') return 0.5;
    if (low === 'left' || low === 'top') return 0.0;
    if (low === 'right' || low === 'bottom') return 1.0;
    if (low.endsWith('%')) {{
      const n = parseFloat(low.slice(0, -1));
      if (!Number.isNaN(n)) return Math.max(0, Math.min(1, n / 100));
    }}
    const px = parseFloat(low);
    if (!Number.isNaN(px)) {{
      return Math.max(0, Math.min(1, px / (isY ? 1080 : 1920)));
    }}
    return 0.5;
  }};
  return [parseTok(parts[0], false), parseTok(parts[1] ?? parts[0], true)];
}}

function interpolatePerceptualScale(ease, zs, ze) {{
  if (zs <= 0.01 || ze <= 0.01) return zs + (ze - zs) * ease;
  return zs * Math.pow(ze / zs, ease);
}}

function computeOverscanTransformPct(rawTx, rawTy, baseScale, oxFrac, oyFrac, rotDeg) {{
  let safeScale = Math.max(1.0, baseScale);
  if (Math.abs(rawTx) > 0.2 || Math.abs(rawTy) > 0.2) {{
    const minDenomX = Math.max(0.08, rawTx >= 0 ? oxFrac : 1.0 - oxFrac);
    const minDenomY = Math.max(0.08, rawTy >= 0 ? oyFrac : 1.0 - oyFrac);
    const reqScaleX = 1.0 + (Math.abs(rawTx) + 2) / (1920 * minDenomX);
    const reqScaleY = 1.0 + (Math.abs(rawTy) + 2) / (1080 * minDenomY);
    safeScale = Math.max(safeScale, reqScaleX, reqScaleY);
  }}
  const maxPosPanX = Math.max(0, oxFrac * 1920 * (safeScale - 1.0));
  const maxNegPanX = Math.max(0, (1.0 - oxFrac) * 1920 * (safeScale - 1.0));
  const maxPosPanY = Math.max(0, oyFrac * 1080 * (safeScale - 1.0));
  const maxNegPanY = Math.max(0, (1.0 - oyFrac) * 1080 * (safeScale - 1.0));
  const clampedTx = Math.max(-maxNegPanX, Math.min(maxPosPanX, rawTx));
  const clampedTy = Math.max(-maxNegPanY, Math.min(maxPosPanY, rawTy));
  const txPct = (clampedTx / 1920) * 100;
  const tyPct = (clampedTy / 1080) * 100;
  return `translate(${{txPct.toFixed(4)}}%, ${{tyPct.toFixed(4)}}%) scale(${{safeScale.toFixed(5)}}) rotate(${{rotDeg || 0}}deg)`;
}}

function buildSlotFilterCss(o, extraBrightness, extraBlurPx) {{
  const g = o && o.colorGrade ? o.colorGrade : null;
  const parts = [];
  const exBr = extraBrightness === undefined ? 1.0 : extraBrightness;
  const br = Math.max(1.0, Number(g && g.brightness !== undefined ? g.brightness : 1.0) || 1.0) * exBr;
  const ct = g ? Math.max(0.85, Math.min(1.25, Number(g.contrast) || 1.0)) : 1.0;
  const sat = g ? Math.max(0.70, Math.min(1.30, Number(g.saturate) || 1.0)) : 1.0;
  const sep = g ? Math.max(0, Math.min(0.18, Number(g.sepia) || 0)) : 0;
  const hue = g ? Math.max(-18, Math.min(18, Number(g.hueRotateDeg) || 0)) : 0;
  if (Math.abs(br - 1) > 0.002) parts.push(`brightness(${{br.toFixed(3)}})`);
  if (Math.abs(ct - 1) > 0.002) parts.push(`contrast(${{ct.toFixed(3)}})`);
  if (Math.abs(sat - 1) > 0.002) parts.push(`saturate(${{sat.toFixed(3)}})`);
  if (sep > 0.002) parts.push(`sepia(${{sep.toFixed(3)}})`);
  if (Math.abs(hue) > 0.05) parts.push(`hue-rotate(${{hue.toFixed(2)}}deg)`);
  if (extraBlurPx > 0.02) parts.push(`blur(${{extraBlurPx.toFixed(2)}}px)`);
  return parts.length ? parts.join(' ') : 'none';
}}

function computeOverlayKinematics(o, t, ovOverride, shutterScale) {{
  const safeDurF = Math.max(1, Math.round((o.endSec - o.startSec) * D.fps));
  const localF = Math.max(0, Math.min(safeDurF, (t - o.startSec) * D.fps));
  const p = localF / safeDurF;
  const ease = 0.5 - 0.5 * Math.cos(Math.PI * p);

  let kbScale = 1.0;
  let kbTranslateX = 0;
  let kbTranslateY = 0;

  if (o.kenBurns === 'pan-left') {{
    kbScale = 1.06;
    kbTranslateX = 25 - 50 * ease;
  }} else if (o.kenBurns === 'pan-right') {{
    kbScale = 1.06;
    kbTranslateX = -25 + 50 * ease;
  }} else if (o.kenBurns === 'zoom-in') {{
    kbScale = interpolatePerceptualScale(ease, o.zoomStart ?? 1.0, o.zoomEnd ?? 1.08);
  }} else if (o.kenBurns === 'zoom-out') {{
    kbScale = interpolatePerceptualScale(ease, o.zoomStart ?? 1.08, o.zoomEnd ?? 1.0);
  }}

  if (o.zoomStart !== undefined || o.zoomEnd !== undefined) {{
    const zs = o.zoomStart ?? (o.kenBurns === 'zoom-out' ? 1.08 : 1.0);
    const ze = o.zoomEnd ?? (o.kenBurns === 'zoom-in' ? 1.08 : zs);
    kbScale = interpolatePerceptualScale(ease, zs, ze);
  }}

  if (o.panXStart !== undefined || o.panXEnd !== undefined) {{
    const x0 = o.panXStart ?? 0, x1 = o.panXEnd ?? 0;
    kbTranslateX = x0 + (x1 - x0) * ease;
  }}
  if (o.panYStart !== undefined || o.panYEnd !== undefined) {{
    const y0 = o.panYStart ?? 0, y1 = o.panYEnd ?? 0;
    kbTranslateY = y0 + (y1 - y0) * ease;
  }}

  const origin = o.focalOrigin || (isPortraitSrc(o.src) ? 'center 28%' : 'center center');
  const [oxFrac, oyFrac] = parseOriginFractions(origin);
  const ovDx = ovOverride ? (Number(ovOverride.offsetX) || 0) : 0;
  const ovDy = ovOverride ? (Number(ovOverride.offsetY) || 0) : 0;
  const ovScale = ovOverride && Number.isFinite(Number(ovOverride.scale)) ? Number(ovOverride.scale) : 1.0;

  const rawTx = kbTranslateX + ovDx;
  const rawTy = kbTranslateY + ovDy;
  const baseTargetScale = (o.scale ?? 1.0) * kbScale * (shutterScale || 1.0) * ovScale;
  const finalRotate = o.rotationDeg ?? 0.0;
  const transform = computeOverscanTransformPct(rawTx, rawTy, baseTargetScale, oxFrac, oyFrac, finalRotate);

  return {{
    origin,
    oxFrac,
    oyFrac,
    rawTx,
    rawTy,
    baseTargetScale,
    finalRotate,
    ease,
    safeDurF,
    localF,
    transform,
  }};
}}

function renderDocumentHighlights(hiInkEl, hiChromeEl, ov, kb, t) {{
  if (!hiInkEl || !hiChromeEl) return false;
  const ovId = ov ? (ov.id || `slot-${{String(ov.slot).padStart(3, '0')}}`) : '';
  const hiOv = ov ? getOverride('highlight', ovId) : null;
  const boxes = (ov && ov.type === 'IMAGE' && !isPortraitSrc(ov.src) && !(hiOv && hiOv.enabled === false) && Array.isArray(ov.documentHighlights))
    ? ov.documentHighlights
    : [];
  if (!boxes.length) {{
    hiInkEl.style.display = 'none';
    hiInkEl.innerHTML = '';
    hiChromeEl.style.display = 'none';
    hiChromeEl.innerHTML = '';
    return false;
  }}
  const localSec = Math.max(0, t - ov.startSec);
  const clipDur = Math.max(0.4, ov.endSec - ov.startSec);
  const fadeOut = Math.max(0, Math.min(1, (clipDur - localSec) / 0.25));
  let inkHtml = '';
  let chromeHtml = '';
  let activeLbl = boxes[0].label || 'DOCUMENT EXHIBIT';

  boxes.forEach((b, idx) => {{
    const startSecLocal = Math.min(clipDur - 0.25, Math.max(0.06, clipDur * (Number(b.delayFrac) || 0.08) + idx * 0.33));
    const rawSweep = Math.max(0, Math.min(1, (localSec - startSecLocal) / 0.52));
    const sweep = 1 - Math.pow(1 - rawSweep, 3);
    if (sweep <= 0.01 || fadeOut <= 0.01) return;
    if (sweep > 0.25 && b.label) activeLbl = b.label;
    const lx = (Number(b.x) || 0) * 100;
    const ty = (Number(b.y) || 0) * 100;
    const bw = (Number(b.w) || 0.25) * 100;
    const bh = (Number(b.h) || 0.05) * 100;
    const rot = Number(b.rotDeg) || 0;
    const col = b.color || 'rgba(250, 204, 21, 0.58)';
    const ulCol = b.underlineColor || '#F43F5E';
    inkHtml += `<div style="position:absolute;left:${{lx.toFixed(2)}}%;top:${{ty.toFixed(2)}}%;width:${{bw.toFixed(2)}}%;height:${{bh.toFixed(2)}}%;background:${{col}};border-radius:3px;transform-origin:left center;transform:rotate(${{rot.toFixed(2)}}deg) scaleX(${{sweep.toFixed(4)}});opacity:${{fadeOut.toFixed(3)}};"></div>`;
    chromeHtml += `<div style="position:absolute;left:${{lx.toFixed(2)}}%;top:${{ty.toFixed(2)}}%;width:${{bw.toFixed(2)}}%;height:${{bh.toFixed(2)}}%;border-left:3.5px solid #f59e0b;border-bottom:2px solid ${{ulCol}};transform-origin:left center;transform:rotate(${{rot.toFixed(2)}}deg) scaleX(${{sweep.toFixed(4)}});opacity:${{(fadeOut * 0.96).toFixed(3)}};"></div>`;
  }});

  if (inkHtml) {{
    const first = boxes[0];
    const badgeLeft = Math.max(3, Math.min(60, (Number(first.x) || 0.1) * 100));
    const badgeTop = Math.max(3.5, (Number(first.y) || 0.16) * 100 - 5.4);
    const effLbl = (hiOv && hiOv.text) ? hiOv.text : activeLbl;
    const effBadge = (hiOv && hiOv.badge) ? hiOv.badge : 'OCR HIGHLIGHT';
    chromeHtml += `<div style="position:absolute;left:${{badgeLeft.toFixed(2)}}%;top:${{badgeTop.toFixed(2)}}%;background:rgba(8,14,26,0.94);border:1px solid rgba(250,204,21,0.75);border-left:3.5px solid #facc15;padding:2px 9px;border-radius:4px;font-family:Consolas,monospace;font-size:10px;font-weight:800;color:#f8fafc;white-space:nowrap;box-shadow:0 6px 18px rgba(0,0,0,0.65);opacity:${{fadeOut.toFixed(2)}};">&#9998; ${{String(effBadge).toUpperCase()}} &middot; ${{String(effLbl).toUpperCase()}}</div>`;
  }}

  const firstB = boxes[0];
  const hlOrigin = `${{(((Number(firstB.x) || 0) + (Number(firstB.w) || 0.25) * 0.5) * 100).toFixed(2)}}% ${{(((Number(firstB.y) || 0) + (Number(firstB.h) || 0.05) * 0.5) * 100).toFixed(2)}}%`;
  const hlDxPct = hiOv ? ((Number(hiOv.offsetX) || 0) / 1920) * 100 : 0;
  const hlDyPct = hiOv ? ((Number(hiOv.offsetY) || 0) / 1080) * 100 : 0;
  const hlSc = hiOv && Number.isFinite(Number(hiOv.scale)) ? Number(hiOv.scale) : 1.0;
  const hasHlNudge = Math.abs(hlDxPct) > 0.002 || Math.abs(hlDyPct) > 0.002 || Math.abs(hlSc - 1.0) > 0.001;
  const wrapStart = hasHlNudge
    ? `<div style="position:absolute;inset:0;transform-origin:${{hlOrigin}};transform:translate(${{hlDxPct.toFixed(3)}}%, ${{hlDyPct.toFixed(3)}}%) scale(${{hlSc.toFixed(4)}});">`
    : '';
  const wrapEnd = hasHlNudge ? '</div>' : '';

  hiInkEl.style.display = 'block';
  hiInkEl.style.transformOrigin = kb.origin;
  hiInkEl.style.transform = kb.transform;
  hiInkEl.innerHTML = wrapStart + inkHtml + wrapEnd;

  hiChromeEl.style.display = 'block';
  hiChromeEl.style.transformOrigin = kb.origin;
  hiChromeEl.style.transform = kb.transform;
  hiChromeEl.innerHTML = wrapStart + chromeHtml + wrapEnd;
  return true;
}}

function renderEvidenceReticle(reticleEl, ov, kb, t) {{
  if (!reticleEl) return;
  if (ov && Array.isArray(ov.documentHighlights) && ov.documentHighlights.length > 0) {{
    reticleEl.style.display = 'none';
    reticleEl.innerHTML = '';
    return;
  }}
  const ovId = ov ? (ov.id || `slot-${{String(ov.slot).padStart(3, '0')}}`) : '';
  const retOv = ov ? getOverride('reticle', ovId) : null;
  const c = ov && ov.type === 'IMAGE' && !isPortraitSrc(ov.src) && !(retOv && retOv.enabled === false) ? ov.evidenceCallout : null;
  if (!c) {{
    reticleEl.style.display = 'none';
    reticleEl.innerHTML = '';
    return;
  }}
  const localSec = Math.max(0, t - ov.startSec);
  const clipDur = Math.max(0.2, ov.endSec - ov.startSec);
  const fadeIn = Math.min(1, Math.max(0, (localSec - 0.14) / 0.25));
  const fadeOut = Math.min(1, Math.max(0, (clipDur - localSec) / 0.20));
  const op = Math.max(0, Math.min(1, fadeIn, fadeOut));
  const rScale = retOv && Number.isFinite(Number(retOv.scale)) ? Number(retOv.scale) : 1.0;
  const rDxPct = retOv ? ((Number(retOv.offsetX) || 0) / 1920) * 100 : 0;
  const rDyPct = retOv ? ((Number(retOv.offsetY) || 0) / 1080) * 100 : 0;
  const bw = Math.max(0.08, Math.min(0.62, (Number(c.w) || 0.22) * rScale));
  const bh = Math.max(0.08, Math.min(0.62, (Number(c.h) || 0.22) * rScale));
  const leftPct = Math.max(2, Math.min(98 - bw * 100, ((Number(c.cx) || 0.5) - bw / 2) * 100 + rDxPct));
  const topPct = Math.max(4, Math.min(96 - bh * 100, ((Number(c.cy) || 0.5) - bh / 2) * 100 + rDyPct));
  const placeBelow = topPct < 14;
  const lbl = String((retOv && retOv.text) ? retOv.text : (c.label || 'FORENSIC EXHIBIT')).toUpperCase();

  reticleEl.style.display = 'block';
  reticleEl.style.transformOrigin = kb.origin;
  reticleEl.style.transform = kb.transform;
  reticleEl.innerHTML = `<div style="position:absolute;left:${{leftPct.toFixed(2)}}%;top:${{topPct.toFixed(2)}}%;width:${{(bw * 100).toFixed(2)}}%;height:${{(bh * 100).toFixed(2)}}%;opacity:${{op.toFixed(2)}};border:1px solid rgba(56,189,248,0.28);box-shadow:0 0 14px rgba(14,165,233,0.22);">
    <div style="position:absolute;top:-1px;left:-1px;width:14px;height:14px;border-top:2.5px solid #38bdf8;border-left:2.5px solid #38bdf8;"></div>
    <div style="position:absolute;top:-1px;right:-1px;width:14px;height:14px;border-top:2.5px solid #38bdf8;border-right:2.5px solid #38bdf8;"></div>
    <div style="position:absolute;bottom:-1px;left:-1px;width:14px;height:14px;border-bottom:2.5px solid #38bdf8;border-left:2.5px solid #38bdf8;"></div>
    <div style="position:absolute;bottom:-1px;right:-1px;width:14px;height:14px;border-bottom:2.5px solid #38bdf8;border-right:2.5px solid #38bdf8;"></div>
    <div style="position:absolute;left:0;${{placeBelow ? 'bottom:-22px;' : 'top:-22px;'}}background:rgba(8,14,26,0.92);border:1px solid rgba(56,189,248,0.65);border-left:3px solid #38bdf8;padding:1px 7px;border-radius:3px;font-family:Consolas,monospace;font-size:10px;font-weight:700;color:#f8fafc;white-space:nowrap;">&#8982; ${{lbl}}</div>
  </div>`;
}}

function renderOverlayTarget(st, ov, zOrder, t, opacityMult, playing) {{
  const ovId = ov ? (ov.id || `slot-${{String(ov.slot).padStart(3, '0')}}`) : '';
  const ovOverride = ov ? getOverride('overlay', ovId) : null;
  if (!ov || (ovOverride && ovOverride.enabled === false)) {{
    st.box.style.display = 'none';
    st.box.style.clipPath = 'none';
    st.box.style.transform = 'none';
    if (!st.vid.paused) st.vid.pause();
    if (st.fg) st.fg.style.display = 'none';
    if (st.flash) {{ st.flash.style.display = 'none'; st.flash.style.opacity = '0'; }}
    if (st.hiInk) {{ st.hiInk.style.display = 'none'; st.hiInk.innerHTML = ''; }}
    if (st.hiChrome) {{ st.hiChrome.style.display = 'none'; st.hiChrome.innerHTML = ''; }}
    if (st.reticle) {{ st.reticle.style.display = 'none'; st.reticle.innerHTML = ''; }}
    st.slot = -1;
    st.depthKey = '';
    return;
  }}
  st.box.style.display = 'block';
  st.box.style.zIndex = String(zOrder);
  st.box.style.transform = 'none';

  const localSec = Math.max(0, t - ov.startSec);
  const safeDurF = Math.max(1, Math.round((ov.endSec - ov.startSec) * D.fps));
  const localF = Math.max(0, Math.min(safeDurF, localSec * D.fps));
  const fadeSec = (ov.transitionFrames || 0) / D.fps;
  const preset = ov.transitionPreset || 'none';
  let op = ov.opacity ?? 1.0;
  let flashOp = 0;
  let shutterScale = 1.0;
  let extraBrightness = 1.0;

  if (fadeSec > 0 && localSec < fadeSec && safeDurF > (ov.transitionFrames || 0)) {{
    op *= Math.max(0, Math.min(1, localSec / fadeSec));
  }} else if (preset === 'act-optical-dissolve') {{
    const durF = Math.min(Math.max(1, safeDurF - 1), Math.max(2, Number(ov.transitionDurationFrames) || 6));
    if (safeDurF > durF && localF < durF) {{
      const u = localF / durF;
      const quad = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
      op *= Math.max(0, Math.min(1, quad));
      extraBrightness = 1.10 - 0.10 * u;
    }}
  }} else if (preset === 'evidence-flashbulb') {{
    const durF = Math.min(Math.max(1, safeDurF - 1), Math.max(2, Number(ov.transitionDurationFrames) || 4));
    if (localF < durF) {{
      const u = localF / durF;
      const outCubic = 1 - Math.pow(1 - u, 3);
      const outQuad = 1 - (1 - u) * (1 - u);
      shutterScale = 1.026 - 0.026 * outCubic;
      extraBrightness = 1.18 - 0.18 * u;
      flashOp = 0.42 * (1 - outQuad);
    }}
  }} else if (preset === 'crime-shutter') {{
    const durF = Math.min(Math.max(1, safeDurF - 1), Math.max(2, Number(ov.transitionDurationFrames) || 3));
    if (localF < durF) {{
      const u = localF / durF;
      const outCubic = 1 - Math.pow(1 - u, 3);
      const outQuad = 1 - (1 - u) * (1 - u);
      shutterScale = 1.016 - 0.016 * outCubic;
      extraBrightness = 1.08 - 0.08 * u;
      flashOp = 0.26 * (1 - outQuad);
    }}
  }}

  st.box.style.opacity = String((xrayMode ? 0.24 : 1.0) * op * opacityMult);
  st.box.style.clipPath = 'none';
  if (st.flash) {{
    if (flashOp > 0.01) {{
      st.flash.style.display = 'block';
      st.flash.style.opacity = flashOp.toFixed(3);
    }} else {{
      st.flash.style.display = 'none';
      st.flash.style.opacity = '0';
    }}
  }}

  const kin = computeOverlayKinematics(ov, t, ovOverride, shutterScale);

  if (ov.type === 'IMAGE') {{
    st.vid.style.display = 'none';
    if (!st.vid.paused) st.vid.pause();
    st.img.style.display = 'block';
    const pInt = Math.max(0, Math.min(0.65, Number(ov.parallaxIntensity ?? 0.32)));
    const rawHasDocHi = !isPortraitSrc(ov.src) && Array.isArray(ov.documentHighlights) && ov.documentHighlights.length > 0;
    const hasDepth = Boolean(ov.depthMapSrc) && pInt > 0.02 && !rawHasDocHi;
    if (st.slot !== ov.slot) {{
      setMediaSource(st.img, ov.src);
      if (hasDepth && st.fg) setMediaSource(st.fg, ov.src);
      st.slot = ov.slot;
    }}
    if (hasDepth && st.fg) {{
      const gentleDriftX = (Math.abs(kin.rawTx) < 0.25 && Math.abs(kin.rawTy) < 0.25)
        ? (-9 * pInt + 18 * pInt * kin.ease)
        : 0;
      const dofBlur = (ov.enableMicroDof && !isPortraitSrc(ov.src))
        ? (1.3 - (1.3 - 0.35) * Math.min(1, kin.localF / Math.min(24, kin.safeDurF)))
        : 0;
      const bgPanFactor = 1.0 - 0.85 * pInt;
      const fgPanFactor = 1.0 + 0.85 * pInt;
      const bgScaleTarget = (1.0 + (kin.baseTargetScale - 1.0) * Math.max(0.55, 1.0 - 0.65 * pInt)) * (dofBlur > 0.03 ? 1.015 : 1.0);
      const fgScaleTarget = 1.0 + (kin.baseTargetScale - 1.0) * (1.0 + 0.5 * pInt);
      const bgTransform = computeOverscanTransformPct(
        kin.rawTx * bgPanFactor - gentleDriftX * 0.6,
        kin.rawTy * bgPanFactor,
        bgScaleTarget,
        kin.oxFrac,
        kin.oyFrac,
        kin.finalRotate
      );
      const fgTransform = computeOverscanTransformPct(
        kin.rawTx * fgPanFactor + gentleDriftX,
        kin.rawTy * fgPanFactor,
        fgScaleTarget,
        kin.oxFrac,
        kin.oyFrac,
        kin.finalRotate
      );
      st.img.style.transformOrigin = kin.origin;
      st.img.style.transform = bgTransform;
      st.img.style.filter = buildSlotFilterCss(ov, extraBrightness, dofBlur);

      st.fg.style.display = 'block';
      setMediaSource(st.fg, ov.src);
      const dUrl = mediaUrl(ov.depthMapSrc);
      if (st.depthKey !== dUrl) {{
        const maskVal = `url("${{dUrl}}")`;
        st.fg.style.webkitMaskImage = maskVal;
        st.fg.style.maskImage = maskVal;
        st.depthKey = dUrl;
      }}
      st.fg.style.transformOrigin = kin.origin;
      st.fg.style.transform = fgTransform;
      st.fg.style.filter = buildSlotFilterCss(ov, extraBrightness, 0);

      const retKb = {{ origin: kin.origin, transform: ov.reticlePlane === 'background' ? bgTransform : fgTransform }};
      renderDocumentHighlights(st.hiInk, st.hiChrome, ov, {{ origin: kin.origin, transform: bgTransform }}, t);
      renderEvidenceReticle(st.reticle, ov, retKb, t);
    }} else {{
      if (st.fg) st.fg.style.display = 'none';
      st.img.style.transformOrigin = kin.origin;
      st.img.style.transform = kin.transform;
      st.img.style.filter = buildSlotFilterCss(ov, extraBrightness, 0);
      renderDocumentHighlights(st.hiInk, st.hiChrome, ov, kin, t);
      renderEvidenceReticle(st.reticle, ov, kin, t);
    }}
  }} else {{
    st.img.style.display = 'none';
    if (st.fg) st.fg.style.display = 'none';
    if (st.hiInk) {{ st.hiInk.style.display = 'none'; st.hiInk.innerHTML = ''; }}
    if (st.hiChrome) {{ st.hiChrome.style.display = 'none'; st.hiChrome.innerHTML = ''; }}
    if (st.reticle) {{ st.reticle.style.display = 'none'; st.reticle.innerHTML = ''; }}
    st.vid.style.display = 'block';
    const clipT = (ov.trimBeforeSec || 0) + localSec;
    if (st.slot !== ov.slot) {{
      setMediaSource(st.vid, ov.src);
      st.vid.currentTime = clipT;
      st.slot = ov.slot;
    }} else if (Math.abs(st.vid.currentTime - clipT) > 0.16) {{
      st.vid.currentTime = clipT;
    }}
    if (playing && st.vid.paused) st.vid.play().catch(() => {{}});
    if (!playing && !st.vid.paused) st.vid.pause();
    st.vid.style.transformOrigin = kin.origin;
    st.vid.style.transform = kin.transform;
    st.vid.style.filter = buildSlotFilterCss(ov, extraBrightness, 0);
  }}
}}

function hudLayoutCss(pos, dxPct, dyPct, sc) {{
  let boxCss = '';
  const tfParts = [];
  switch (pos) {{
    case 'top-left':
      boxCss = 'top:32px;left:38px;';
      break;
    case 'top-right':
      boxCss = 'top:32px;right:38px;';
      break;
    case 'bottom-right':
      boxCss = 'bottom:44px;right:38px;';
      break;
    case 'bottom-center':
      boxCss = 'bottom:40px;left:50%;';
      tfParts.push('translateX(-50%)');
      break;
    case 'center':
      boxCss = 'top:50%;left:50%;text-align:center;';
      tfParts.push('translate(-50%,-50%)');
      break;
    default:
      boxCss = 'bottom:44px;left:38px;';
      break;
  }}
  if (Math.abs(dxPct) > 0.002 || Math.abs(dyPct) > 0.002) {{
    tfParts.push(`translate(${{dxPct.toFixed(2)}}%, ${{dyPct.toFixed(2)}}%)`);
  }}
  if (Math.abs(sc - 1.0) > 0.001) {{
    tfParts.push(`scale(${{sc.toFixed(3)}})`);
  }}
  if (tfParts.length) {{
    boxCss += `transform:${{tfParts.join(' ')}};`;
  }}
  return boxCss;
}}

function escSvgText(val) {{
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}}

function computeMapPillRect(px, py, textLen, preferBelow) {{
  const w = Math.min(196, Math.max(88, Math.round(textLen * 5.8 + 18)));
  const h = 18;
  const rx = Math.max(6, Math.min(414 - w, Math.round(px - w / 2)));
  const canAbove = py >= 34;
  const canBelow = py <= 112;
  const ry = preferBelow
    ? (canBelow ? Math.round(py + 10) : Math.max(6, Math.round(py - 26)))
    : (canAbove ? Math.round(py - 26) : Math.min(122, Math.round(py + 10)));
  const tx = Math.round(rx + w / 2);
  const ty = ry + 12;
  return {{ rx, ry, w, h, tx, ty }};
}}

function mapPillsOverlap(a, b) {{
  return a.rx < b.rx + b.w + 4 && b.rx < a.rx + a.w + 4 && Math.abs(a.ry - b.ry) < 20;
}}

function resolveDynamicMapPills(ox, oy, origLen, dx, dy, destLen) {{
  const origPreferBelow = (Math.abs(oy - dy) < 28 && Math.abs(ox - dx) < 190)
    ? (oy > dy ? true : false)
    : false;
  let destPreferBelow = false;
  let origPill = computeMapPillRect(ox, oy, origLen, origPreferBelow);
  let destPill = computeMapPillRect(dx, dy, destLen, destPreferBelow);
  if (mapPillsOverlap(origPill, destPill)) {{
    destPreferBelow = !destPreferBelow;
    destPill = computeMapPillRect(dx, dy, destLen, destPreferBelow);
  }}
  if (mapPillsOverlap(origPill, destPill)) {{
    origPill = computeMapPillRect(ox, oy, origLen, !origPreferBelow);
  }}
  if (mapPillsOverlap(origPill, destPill)) {{
    if (oy <= dy) {{
      let ry1 = Math.max(6, Math.min(100, Math.round(oy - 26)));
      const ry2 = Math.min(122, Math.max(ry1 + 22, Math.round(dy + 10)));
      ry1 = Math.max(6, Math.min(ry1, ry2 - 22));
      origPill = {{ ...origPill, ry: ry1, ty: ry1 + 12 }};
      destPill = {{ ...destPill, ry: ry2, ty: ry2 + 12 }};
    }} else {{
      let ry2 = Math.max(6, Math.min(100, Math.round(dy - 26)));
      const ry1 = Math.min(122, Math.max(ry2 + 22, Math.round(oy + 10)));
      ry2 = Math.max(6, Math.min(ry2, ry1 - 22));
      destPill = {{ ...destPill, ry: ry2, ty: ry2 + 12 }};
      origPill = {{ ...origPill, ry: ry1, ty: ry1 + 12 }};
    }}
  }}
  return {{ origPill, destPill }};
}}

function buildProgressiveRouteDashArray(routePct) {{
  const pct = Math.max(0, Math.min(100, routePct));
  if (pct <= 0.2) return '0 200';
  const dash = 3.2;
  const gap = 2.2;
  const segs = [];
  let pos = 0;
  while (pos < pct - 1e-4) {{
    const dLen = Math.min(dash, pct - pos);
    segs.push(dLen.toFixed(2));
    pos += dLen;
    if (pos < pct - 1e-4) {{
      const gLen = Math.min(gap, pct - pos);
      if (pos + gLen >= pct - 1e-4) {{
        segs.push('200');
        return segs.join(' ');
      }}
      segs.push(gLen.toFixed(2));
      pos += gLen;
    }} else {{
      segs.push('200');
      return segs.join(' ');
    }}
  }}
  if (segs.length % 2 === 1) segs.push('200');
  return segs.join(' ');
}}

function stripOnstageEpPrefix(lbl) {{
  return String(lbl || '')
    .replace(/^(?:cold_open_)?s\\d{{1,2}}[-_.]?e\\d{{1,2}}[-_.]?/i, '')
    .replace(/\\bS\\d{{1,2}}[-·._]?E\\d{{1,2}}\\b/gi, '')
    .trim();
}}

function renderHuds(t) {{
  const active = D.textLayers.filter(l => {{
    if (!(t >= l.startSec && t < l.endSec)) return false;
    const ov = getOverride('text', l.id);
    return !(ov && ov.enabled === false);
  }});
  if (!active.length) {{ hudLayer.innerHTML = ''; return; }}
  hudLayer.innerHTML = active.map((l) => {{
    const ov = getOverride('text', l.id);
    const effText = (ov && ov.text) ? ov.text : l.text;
    const effSub = (ov && ov.subtext !== undefined && ov.subtext !== '') ? ov.subtext : l.subtext;
    const effBadge = (ov && ov.badge !== undefined && ov.badge !== '') ? ov.badge : l.badge;
    const dxPct = ov ? ((Number(ov.offsetX) || 0) / 1920) * 100 : 0;
    const dyPct = ov ? ((Number(ov.offsetY) || 0) / 1080) * 100 : 0;
    const sc = ov && Number.isFinite(Number(ov.scale)) ? Number(ov.scale) : 1.0;
    const fade = 8 / D.fps;
    const opIn = Math.min(1, (t - l.startSec) / fade);
    const opOut = Math.min(1, (l.endSec - t) / fade);
    const op = Math.max(0, Math.min(1, opIn, opOut)) * (l.opacity ?? 1);
    const preset = l.stylePreset || 'forensic-lower-third';
    if (preset === 'act-chapter-stamp') {{
      const actNum = l.actNumber || 1;
      const prog = Math.max(0.06, Math.min(1, Number(l.actProgress) || (actNum / 4)));
      const subHtml = effSub ? `<div style="font-size:11px;color:#cbd5e1;margin-top:2px;font-family:Consolas,monospace;">${{effSub}}</div>` : '';
      return `<div style="position:absolute;${{hudLayoutCss(l.position || 'top-left', dxPct, dyPct, sc)}}opacity:${{op.toFixed(2)}};background:rgba(8,14,26,0.92);border:1px solid rgba(253,164,175,0.48);border-left:4px solid #fda4af;padding:9px 14px;border-radius:5px;max-width:44%;box-shadow:0 8px 24px rgba(0,0,0,0.5);">
        <div style="font-size:9.5px;font-weight:800;letter-spacing:0.16em;color:#fda4af;font-family:Consolas,monospace;">${{effBadge || `ACT 0${{actNum}} // DOSSIER`}}</div>
        <div style="font-weight:800;font-size:15px;color:#f8fafc;margin-top:2px;">${{effText}}</div>${{subHtml}}
        <div style="margin-top:6px;height:3px;background:rgba(148,163,184,0.24);border-radius:2px;overflow:hidden;"><div style="width:${{(prog * 100).toFixed(1)}}%;height:100%;background:linear-gradient(90deg,#fda4af,#38bdf8);"></div></div>
      </div>`;
    }}
    if (preset === 'evidence-chain-badge') {{
      const chainLines = Array.isArray(l.lines) && l.lines.length
        ? `<div style="margin-top:4px;font-size:11px;color:#cbd5e1;font-family:Consolas,monospace;">${{l.lines.map(x => `<span>&#9656; ${{x}}</span>`).join(' &nbsp;')}}</div>`
        : (effSub ? `<div style="margin-top:3px;font-size:11px;color:#cbd5e1;font-family:Consolas,monospace;">${{effSub}}</div>` : '');
      return `<div style="position:absolute;${{hudLayoutCss(l.position || 'top-right', dxPct, dyPct, sc)}}opacity:${{op.toFixed(2)}};background:rgba(8,14,26,0.92);border:1px solid rgba(52,211,153,0.5);border-left:3.5px solid #34d399;padding:8px 13px;border-radius:5px;max-width:44%;box-shadow:0 8px 22px rgba(0,0,0,0.48);">
        <div style="font-size:9.5px;font-weight:800;letter-spacing:0.14em;color:#34d399;font-family:Consolas,monospace;">${{effBadge || 'CHAIN OF CUSTODY'}}</div>
        <div style="font-weight:700;font-size:13.5px;color:#f8fafc;margin-top:2px;">${{effText}}</div>${{chainLines}}
      </div>`;
    }}
    if (preset === 'witness-chyron') {{
      const roleHtml = effSub ? `<div style="font-size:11.5px;color:#cbd5e1;margin-top:2px;">${{effSub}}</div>` : '';
      return `<div style="position:absolute;${{hudLayoutCss(l.position || 'bottom-left', dxPct, dyPct, sc)}}opacity:${{op.toFixed(2)}};background:rgba(8,14,26,0.92);border-left:3.5px solid #38bdf8;border-bottom:1px solid rgba(56,189,248,0.35);padding:9px 15px;border-radius:5px;max-width:46%;box-shadow:0 8px 24px rgba(0,0,0,0.5);">
        <div style="font-size:9.5px;font-weight:800;letter-spacing:0.14em;color:#38bdf8;font-family:Consolas,monospace;">${{effBadge || 'WITNESS TESTIMONY'}}</div>
        <div style="font-weight:800;font-size:15px;color:#f8fafc;margin-top:2px;">${{effText}}</div>${{roleHtml}}
      </div>`;
    }}
    if (preset === 'crime-scene-map') {{
      const mm = l.mapMeta || {{ originLabel: 'PRIMARY CRIME SCENE', showRoute: false }};
      const isDynamicMap = Boolean((Array.isArray(mm.roadPaths) && mm.roadPaths.length > 0) || mm.routePath);
      const showRt = Boolean(mm.showRoute && mm.destLabel);
      const localS = Math.max(0, t - l.startSec);
      const durS = Math.max(0.5, l.endSec - l.startSec);
      const fpsVal = D.fps || 30;
      const localF = Math.max(0, localS * fpsVal);
      const durF = Math.max(15, Math.round(durS * fpsVal));
      const rtDrawEndF = Math.max(12, Math.min(48, Math.round(durF * 0.42)));
      const rawLinProg = localF <= 6 ? 0 : Math.min(1, (localF - 6) / Math.max(1, rtDrawEndF - 6));
      const easedProg = 1 - Math.pow(1 - rawLinProg, 3);
      const rtProg = showRt ? easedProg : 0;
      const dynRtProg = isDynamicMap ? easedProg : 0;
      const routePct = Math.max(0, Math.min(100, dynRtProg * 100));
      const dashOff = (1 - rtProg).toFixed(4);
      const pulseRing = 1.0 + 0.55 * ((localF % 36) / 36);
      const pulseAlpha = 0.78 * (1.0 - ((localF % 36) / 36));
      const scanY = Math.round(((localF / 30) * 38) % 146);

      const legacyHeadlineTok = '\\x4cOVES PARK \\u00b7 \\x52OCK RIVER SECTOR';
      const legacyDestTok = 'RECOVERY \\u00b7 \\x52OCK RIVER';
      const rawMapHeadline = String(effText || mm.sectorTitle || '').trim();
      const resolvedMapHeadline = isDynamicMap
        ? (!rawMapHeadline || rawMapHeadline.toUpperCase() === legacyHeadlineTok ? 'CRIME SCENE · GEOSPATIAL SECTOR' : rawMapHeadline)
        : effText;
      const rawCoords = String(mm.coords || '').trim();
      const resolvedCoords = isDynamicMap
        ? (!rawCoords || rawCoords === '42.34°N · 89.05°W' ? 'GEOSPATIAL TRACE' : rawCoords)
        : (mm.coords || 'SECTOR GRID · VERIFIED');

      const subHtml = effSub ? `<div style="font-size:10.5px;color:#cbd5e1;margin-bottom:6px;">${{effSub}}</div>` : '';
      const gridSvg = [52, 104, 156, 208, 260, 312, 364]
        .map(gx => `<line x1="${{gx}}" y1="0" x2="${{gx}}" y2="146" stroke="rgba(56,189,248,0.10)" stroke-width="1"/>`).join('')
        + [36, 73, 110]
          .map(gy => `<line x1="0" y1="${{gy}}" x2="420" y2="${{gy}}" stroke="rgba(56,189,248,0.10)" stroke-width="1"/>`).join('');

      let innerMapSvg = '';
      let footerStripHtml = '';
      if (isDynamicMap) {{
        const ox = Array.isArray(mm.originXY) && mm.originXY.length === 2 ? Number(mm.originXY[0]) : 78;
        const oy = Array.isArray(mm.originXY) && mm.originXY.length === 2 ? Number(mm.originXY[1]) : 98;
        const dx = Array.isArray(mm.destXY) && mm.destXY.length === 2 ? Number(mm.destXY[0]) : 334;
        const dy = Array.isArray(mm.destXY) && mm.destXY.length === 2 ? Number(mm.destXY[1]) : 46;
        const routeD = mm.routePath || `M ${{ox}} ${{oy}} L ${{dx}} ${{dy}}`;
        const hasBridge = Array.isArray(mm.bridgeLine) && mm.bridgeLine.length === 4 && mm.bridgeLine.every(n => typeof n === 'number' && Number.isFinite(n));
        const perimR = Number(mm.perimeterRadius) || 0;

        const rawOrigLbl = String(mm.originLabel || '').trim();
        const dynOriginLabel = (!rawOrigLbl || rawOrigLbl.toUpperCase() === 'ORIGIN · RESIDENCE' ? 'POINT A · ORIGIN' : rawOrigLbl).slice(0, 28).toUpperCase();
        const rawDestLbl = String(mm.destLabel || '').trim();
        const dynDestLabel = (!rawDestLbl || rawDestLbl.toUpperCase() === legacyDestTok ? 'POINT B · PRIMARY SCENE' : rawDestLbl).slice(0, 28).toUpperCase();
        const rawCorrLbl = String(mm.corridorLabel || '').trim();
        const dynCorridorLabel = (!rawCorrLbl || rawCorrLbl.toUpperCase() === 'IL-251 / RIVER BANK' ? 'ARTERIAL CORRIDOR' : rawCorrLbl).slice(0, 26).toUpperCase();

        const pills = resolveDynamicMapPills(ox, oy, dynOriginLabel.length, dx, dy, dynDestLabel.length);
        const oP = pills.origPill;
        const dP = pills.destPill;

        const secSvg = (Array.isArray(mm.secondaryPaths) ? mm.secondaryPaths : [])
          .map(d => `<path d="${{escSvgText(d)}}" fill="none" stroke="rgba(148, 163, 184, 0.18)" stroke-width="1.0"/>`).join('');
        const watSvg = (Array.isArray(mm.waterPaths) ? mm.waterPaths : [])
          .map(d => `<path d="${{escSvgText(d)}}" fill="none" stroke="rgba(56, 189, 248, 0.22)" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/><path d="${{escSvgText(d)}}" fill="none" stroke="rgba(125, 211, 252, 0.48)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>`).join('');
        const rdSvg = (Array.isArray(mm.roadPaths) ? mm.roadPaths : [])
          .map(d => `<path d="${{escSvgText(d)}}" fill="none" stroke="rgba(148, 163, 184, 0.42)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>`).join('');
        const bridgeSvg = hasBridge
          ? `<line x1="${{mm.bridgeLine[0]}}" y1="${{mm.bridgeLine[1]}}" x2="${{mm.bridgeLine[2]}}" y2="${{mm.bridgeLine[3]}}" stroke="rgba(250, 204, 21, 0.65)" stroke-width="3.2" stroke-linecap="round"/>`
          : '';
        const perimSvg = perimR > 0
          ? `<circle cx="${{dx}}" cy="${{dy}}" r="${{perimR}}" fill="rgba(239, 68, 68, 0.08)" stroke="rgba(248, 113, 113, 0.44)" stroke-width="1.2" stroke-dasharray="4 3"/>`
          : '';
        const routeTraceSvg = routePct > 0.2
          ? `<path d="${{escSvgText(routeD)}}" pathLength="100" fill="none" stroke="rgba(244, 63, 94, 0.30)" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="${{routePct.toFixed(2)}} 200"/>
             <path d="${{escSvgText(routeD)}}" pathLength="100" fill="none" stroke="#F43F5E" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="${{buildProgressiveRouteDashArray(routePct)}}"/>`
          : '';

        innerMapSvg = `<line x1="0" y1="${{scanY}}" x2="420" y2="${{scanY}}" stroke="rgba(56, 189, 248, 0.16)" stroke-width="1.2"/>
          ${{secSvg}}${{watSvg}}${{rdSvg}}${{bridgeSvg}}${{perimSvg}}${{routeTraceSvg}}
          <circle cx="${{ox}}" cy="${{oy}}" r="${{(10.5 * pulseRing).toFixed(2)}}" fill="none" stroke="#FBBF24" stroke-width="1.6" opacity="${{pulseAlpha.toFixed(3)}}"/>
          <circle cx="${{ox}}" cy="${{oy}}" r="5.5" fill="#F59E0B" stroke="#FFFFFF" stroke-width="1.8"/>
          <circle cx="${{dx}}" cy="${{dy}}" r="${{(11.5 * pulseRing).toFixed(2)}}" fill="none" stroke="#E11D48" stroke-width="1.8" opacity="${{pulseAlpha.toFixed(3)}}"/>
          <circle cx="${{dx}}" cy="${{dy}}" r="6" fill="#E11D48" stroke="#FFFFFF" stroke-width="1.8"/>
          <rect x="${{oP.rx}}" y="${{oP.ry}}" width="${{oP.w}}" height="${{oP.h}}" rx="4" fill="rgba(8, 14, 26, 0.92)" stroke="rgba(251, 191, 36, 0.72)" stroke-width="1.1"/>
          <text x="${{oP.tx}}" y="${{oP.ty}}" text-anchor="middle" fill="#FEF08A" font-size="9.5" font-family="Consolas, monospace" font-weight="800">${{escSvgText(dynOriginLabel)}}</text>
          <rect x="${{dP.rx}}" y="${{dP.ry}}" width="${{dP.w}}" height="${{dP.h}}" rx="4" fill="rgba(8, 14, 26, 0.92)" stroke="rgba(244, 63, 94, 0.78)" stroke-width="1.1"/>
          <text x="${{dP.tx}}" y="${{dP.ty}}" text-anchor="middle" fill="#FDA4AF" font-size="9.5" font-family="Consolas, monospace" font-weight="800">${{escSvgText(dynDestLabel)}}</text>`;

        const distFooter = mm.distanceLabel
          ? `<span style="color:#fde047;font-weight:800;">${{escSvgText(String(mm.distanceLabel).slice(0, 22).toUpperCase())}}</span>`
          : '';
        footerStripHtml = `<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-top:5px;font-family:Consolas,monospace;font-size:9px;font-weight:700;letter-spacing:0.05em;">
          <span style="color:#7dd3fc;">&#9656; ${{escSvgText(dynCorridorLabel)}}</span>${{distFooter}}
        </div>`;
      }} else {{
        innerMapSvg = {legacy_map_svg_js};
      }}

      return `<div data-hud-preset="crime-scene-map" style="position:absolute;${{hudLayoutCss(l.position || 'top-right', dxPct, dyPct, sc)}}opacity:${{op.toFixed(2)}};background:rgba(8,14,26,0.94);border:1px solid rgba(56,189,248,0.54);border-left:4px solid #38bdf8;padding:10px 13px;border-radius:8px;width:36%;max-width:392px;box-shadow:0 12px 32px rgba(0,0,0,0.68);">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">
          <span style="background:rgba(14,165,233,0.22);border:1px solid rgba(56,189,248,0.7);color:#38bdf8;font-family:Consolas,monospace;font-size:9px;font-weight:800;padding:1px 6px;border-radius:3px;">${{effBadge || 'GEOSPATIAL CASE MAP'}}</span>
          <span style="font-family:Consolas,monospace;font-size:9px;color:#cbd5e1;">${{escSvgText(resolvedCoords)}}</span>
        </div>
        <div style="font-weight:800;font-size:13px;color:#f8fafc;text-transform:uppercase;margin-bottom:2px;">${{escSvgText(resolvedMapHeadline)}}</div>${{subHtml}}
        <div style="width:100%;aspect-ratio:420/146;background:#050a14;border:1px solid rgba(56,189,248,0.34);border-radius:6px;overflow:hidden;">
          <svg viewBox="0 0 420 146" width="100%" height="100%" style="display:block;">
            ${{gridSvg}}
            ${{innerMapSvg}}
          </svg>
        </div>${{footerStripHtml}}
      </div>`;
    }}
    if (preset === 'forensic-waveform') {{
      const bins = (Array.isArray(l.waveformBins) && l.waveformBins.length >= 8) ? l.waveformBins : Array.from({{ length: 48 }}, (_, i) => 0.3 + 0.5 * Math.abs(Math.sin(i * 0.5)));
      const nb = bins.length;
      const prog = Math.max(0, Math.min(1, (t - l.startSec) / Math.max(0.2, l.endSec - l.startSec)));
      const actIdx = prog * (nb - 1);
      const step = 412 / nb;
      const bw = Math.max(3, step * 0.66);
      const barsSvg = bins.map((ampRaw, idx) => {{
        const bx = idx * step + (step - bw) * 0.5;
        const dist = Math.abs(idx - actIdx);
        const amp = Math.max(0.08, Math.min(1.0, Number(ampRaw) || 0.2));
        const hh = Math.max(2.5, amp * 23);
        const col = dist < 1.3 ? '#fde047' : (idx <= actIdx + 0.4 ? '#34d399' : 'rgba(148,163,184,0.34)');
        return `<rect x="${{bx.toFixed(1)}}" y="${{(26 - hh).toFixed(1)}}" width="${{bw.toFixed(1)}}" height="${{(hh * 2).toFixed(1)}}" rx="1.2" fill="${{col}}"/>`;
      }}).join('');
      const subHtml = effSub ? `<div style="font-size:10.5px;color:#cbd5e1;margin-bottom:5px;">${{effSub}}</div>` : '';
      return `<div style="position:absolute;${{hudLayoutCss(l.position || 'top-right', dxPct, dyPct, sc)}}opacity:${{op.toFixed(2)}};background:rgba(8,14,26,0.94);border:1px solid rgba(52,211,153,0.52);border-left:4px solid #34d399;padding:10px 13px;border-radius:8px;width:36%;max-width:392px;box-shadow:0 12px 32px rgba(0,0,0,0.68);">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">
          <span style="background:rgba(16,185,129,0.20);border:1px solid rgba(52,211,153,0.68);color:#34d399;font-family:Consolas,monospace;font-size:9px;font-weight:800;padding:1px 6px;border-radius:3px;">&#9679; ${{effBadge || 'VOICEPRINT AUDIO LOG'}}</span>
          <span style="font-family:Consolas,monospace;font-size:9.5px;font-weight:800;color:#6ee7b7;">TC ${{fmt(t)}}</span>
        </div>
        <div style="font-weight:800;font-size:13px;color:#f8fafc;margin-bottom:2px;">${{effText}}</div>${{subHtml}}
        <div style="width:100%;height:46px;background:#050a14;border:1px solid rgba(52,211,153,0.30);border-radius:5px;padding:3px 5px;box-sizing:border-box;">
          <svg viewBox="0 0 412 52" width="100%" height="100%" style="display:block;">
            <line x1="0" y1="26" x2="412" y2="26" stroke="rgba(148,163,184,0.24)"/>
            ${{barsSvg}}
            <line x1="${{(prog * 412).toFixed(1)}}" y1="2" x2="${{(prog * 412).toFixed(1)}}" y2="50" stroke="#fde047" stroke-width="1.8"/>
          </svg>
        </div>
      </div>`;
    }}
    const badgeHtml = effBadge ? `<div style="font-size:10px;font-weight:800;letter-spacing:0.12em;color:#38bdf8;margin-bottom:3px;">${{effBadge}}</div>` : '';
    const linesHtml = Array.isArray(l.lines) && l.lines.length
      ? `<div style="margin-top:5px;font-size:12px;color:#cbd5e1;font-family:Consolas,monospace;">${{l.lines.map(x => `<div>&bull; ${{x}}</div>`).join('')}}</div>`
      : '';
    const subHtml = effSub ? `<div style="font-size:12px;color:#cbd5e1;margin-top:2px;">${{effSub}}</div>` : '';
    return `<div style="position:absolute;${{hudLayoutCss(l.position, dxPct, dyPct, sc)}}opacity:${{op.toFixed(2)}};background:${{l.backgroundColor || 'rgba(8,14,26,0.92)'}};border-left:3px solid #38bdf8;padding:10px 15px;border-radius:6px;max-width:46%;box-shadow:0 8px 24px rgba(0,0,0,0.45);">
      ${{badgeHtml}}<div style="font-weight:700;font-size:15px;color:${{l.color || '#f8fafc'}};">${{effText}}</div>${{subHtml}}${{linesHtml}}
    </div>`;
  }}).join('');
}}

let currentTimeSec = 0;

function syncFrame() {{
  const playing = !aud.paused;
  if (playing && !Number.isNaN(aud.currentTime)) {{
    currentTimeSec = aud.currentTime;
  }}
  const t = currentTimeSec;
  scrubber.value = String(t);
  document.getElementById('timeReadout').textContent = `${{fmt(t)}} / ${{fmt(D.durationSec)}}`;
  const pct = (t / D.durationSec) * 100;
  tlPlayhead.style.left = `${{pct}}%`;

  if (autoFollow && currentZoom > 1.02) {{
    const totalW = tlCanvas.scrollWidth;
    const viewW = tlScrollWrap.clientWidth;
    const phX = (t / D.durationSec) * totalW;
    if (phX < tlScrollWrap.scrollLeft + viewW * 0.08 || phX > tlScrollWrap.scrollLeft + viewW * 0.88) {{
      tlScrollWrap.scrollLeft = Math.max(0, Math.min(totalW - viewW, phX - viewW * 0.35));
    }}
  }}

  const targetV1 = t + D.v1Trim;
  if (Math.abs(v1.currentTime - targetV1) > 0.12) v1.currentTime = targetV1;
  if (playing && v1.paused) v1.play().catch(() => {{}});
  if (!playing && !v1.paused) v1.pause();

  const matches = D.overlays.filter(o => t >= o.startSec && t < o.endSec)
    .sort((a, b) => computeOverlayVisualZ(a) - computeOverlayVisualZ(b));
  const topOv = matches.length ? matches[matches.length - 1] : null;
  const needsUnder = topOv && (
    (topOv.transitionFrames || 0) > 0 ||
    (topOv.transitionPreset === 'act-optical-dissolve' && (topOv.transitionDurationFrames || 6) > 0)
  );
  const underOv = matches.length >= 2 && needsUnder ? matches[matches.length - 2] : null;

  renderOverlayTarget(layerState.under, underOv, 22, t, 1.0, playing);
  renderOverlayTarget(layerState.top, topOv, 36, t, 1.0, playing);
  renderHuds(t);

  const rem = D.durationSec - t;
  outroCurtain.style.opacity = rem <= 1.5 ? String(Math.max(0, Math.min(1, 1 - rem / 1.5))) : '0';

  const frame = Math.round(t * D.fps);
  const activeWit = !topOv ? D.witnessGaps.find(g => t >= g.startSec && t <= g.endSec) : null;
  const depthTag = (topOv && topOv.depthMapSrc) ? ' [2.5D]' : '';
  const srcDesc = topOv
    ? `Tầng ${{topOv.trackIndex ?? 2}} Slot #${{topOv.slot}} [${{topOv.type}}]${{depthTag}} ${{stripOnstageEpPrefix(topOv.label)}}`
    : activeWit
      ? `Tầng 1 OPEN WITNESS #${{activeWit.id}} (${{activeWit.durationSec.toFixed(2)}}s)`
      : `Tầng 1 Track V1 Master`;
  statusOverlay.textContent = `${{fmt(t)}} | Frame ${{frame}} | ${{srcDesc}}${{xrayMode ? ' | [X-RAY ON]' : ''}}`;
  if (playing) requestAnimationFrame(syncFrame);
}}

function seekTo(sec) {{
  const clamped = Math.max(0, Math.min(D.durationSec - 0.002, sec));
  currentTimeSec = clamped;
  try {{ aud.currentTime = clamped; }} catch (e) {{}}
  try {{ v1.currentTime = clamped + D.v1Trim; }} catch (e) {{}}
  syncFrame();
}}

function seekToCutBoundary(boundarySec) {{
  const safeSec = Math.max(0, Math.min(D.durationSec - 0.002, snapFrameSec(boundarySec) + SEEK_INSIDE_FRAME));
  seekTo(safeSec);
}}

function collectSortedCutBoundaries() {{
  const pts = new Set([0]);
  D.overlays.forEach((o) => {{
    pts.add(Number(o.startSec.toFixed(3)));
    pts.add(Number(o.endSec.toFixed(3)));
  }});
  D.witnessGaps.forEach((g) => {{
    pts.add(Number(g.startSec.toFixed(3)));
    pts.add(Number(g.endSec.toFixed(3)));
  }});
  return Array.from(pts).filter((v) => v >= 0 && v < D.durationSec - 0.02).sort((a, b) => a - b);
}}

function jumpCutDirection(dir) {{
  const cuts = collectSortedCutBoundaries();
  if (!cuts.length) return;
  const cur = currentTimeSec;
  if (dir > 0) {{
    const nxt = cuts.find((c) => c > cur + 0.018);
    if (nxt !== undefined) seekToCutBoundary(nxt);
  }} else {{
    const prev = [...cuts].reverse().find((c) => c < cur - 0.04);
    if (prev !== undefined) seekToCutBoundary(prev);
  }}
}}

// Non-Destructive Browser Override Studio (`overrides[]` -> :3123 + live SHA-256 token refresh)
const overrideTypeSel = document.getElementById('overrideTypeSel');
const overrideIdSel = document.getElementById('overrideIdSel');
const overrideDx = document.getElementById('overrideDx');
const overrideDy = document.getElementById('overrideDy');
const overrideScale = document.getElementById('overrideScale');
const overrideEnabledChk = document.getElementById('overrideEnabledChk');
const overrideTextInp = document.getElementById('overrideTextInp');
const saveOverrideBtn = document.getElementById('saveOverrideBtn');
const resetOverrideBtn = document.getElementById('resetOverrideBtn');
const overrideStatusLbl = document.getElementById('overrideStatusLbl');

function populateOverrideTargetDropdown(keepId) {{
  const tType = overrideTypeSel.value || 'text';
  overrideIdSel.innerHTML = '';
  if (tType === 'text') {{
    D.textLayers.forEach((l) => {{
      const opt = document.createElement('option');
      opt.value = l.id;
      opt.textContent = `${{fmt(l.startSec)}} [${{l.stylePreset}}] ${{l.text.slice(0, 28)}}`;
      overrideIdSel.appendChild(opt);
    }});
  }} else if (tType === 'highlight') {{
    D.overlays.filter((o) => o.type === 'IMAGE' && Array.isArray(o.documentHighlights) && o.documentHighlights.length > 0).forEach((o) => {{
      const oid = o.id || `slot-${{String(o.slot).padStart(3, '0')}}`;
      const firstLbl = (o.documentHighlights[0] && o.documentHighlights[0].label) ? o.documentHighlights[0].label : shortName(o.src, o.label);
      const opt = document.createElement('option');
      opt.value = oid;
      opt.textContent = `${{fmt(o.startSec)}} #${{o.slot}} [Highlighter] ${{firstLbl.slice(0, 26)}}`;
      overrideIdSel.appendChild(opt);
    }});
  }} else if (tType === 'reticle') {{
    D.overlays.filter((o) => o.type === 'IMAGE' && o.evidenceCallout && !(Array.isArray(o.documentHighlights) && o.documentHighlights.length > 0)).forEach((o) => {{
      const oid = o.id || `slot-${{String(o.slot).padStart(3, '0')}}`;
      const opt = document.createElement('option');
      opt.value = oid;
      opt.textContent = `${{fmt(o.startSec)}} #${{o.slot}} ${{o.evidenceCallout.label || shortName(o.src, o.label)}}`;
      overrideIdSel.appendChild(opt);
    }});
  }} else {{
    D.overlays.forEach((o) => {{
      const oid = o.id || `slot-${{String(o.slot).padStart(3, '0')}}`;
      const opt = document.createElement('option');
      opt.value = oid;
      opt.textContent = `${{fmt(o.startSec)}} T${{o.trackIndex ?? 2}} #${{o.slot}} ${{shortName(o.src, o.label).slice(0, 24)}}`;
      overrideIdSel.appendChild(opt);
    }});
  }}
  if (keepId) {{
    const keepVariants = normalizeSlotIdVariants(keepId);
    const matchedOpt = Array.from(overrideIdSel.options).find((o) => keepVariants.includes(o.value));
    if (matchedOpt) overrideIdSel.value = matchedOpt.value;
  }}
  loadSelectedOverrideIntoInputs();
}}

function loadSelectedOverrideIntoInputs() {{
  const tType = overrideTypeSel.value || 'text';
  const tId = overrideIdSel.value || '';
  const ex = getOverride(tType, tId);
  overrideDx.value = String(ex ? (Number(ex.offsetX) || 0) : 0);
  overrideDy.value = String(ex ? (Number(ex.offsetY) || 0) : 0);
  overrideScale.value = Number(ex && ex.scale !== undefined ? ex.scale : 1.0).toFixed(2);
  overrideEnabledChk.checked = !(ex && ex.enabled === false);
  overrideTextInp.value = ex && ex.text ? ex.text : '';
}}

function selectTargetInOverrideInspector(tType, tId, seekSec) {{
  overrideTypeSel.value = tType;
  populateOverrideTargetDropdown(tId);
  if (seekSec !== undefined && seekSec !== null) {{
    seekToCutBoundary(seekSec);
  }}
}}

function applyLiveOverridePreviewFromInputs() {{
  const tType = overrideTypeSel.value || 'text';
  const tId = overrideIdSel.value || '';
  if (!tId) return null;
  const variants = normalizeSlotIdVariants(tId);
  const idx = D.overrides.findIndex((x) => x.targetType === tType && variants.includes(String(x.targetId)));
  const prev = idx >= 0 ? D.overrides[idx] : null;
  const entry = {{
    targetType: tType,
    targetId: tId,
    offsetX: Math.max(-960, Math.min(960, Number(overrideDx.value) || 0)),
    offsetY: Math.max(-540, Math.min(540, Number(overrideDy.value) || 0)),
    scale: Math.max(0.25, Math.min(3.0, Number(overrideScale.value) || 1.0)),
    enabled: Boolean(overrideEnabledChk.checked),
  }};
  if (prev && prev.subtext) entry.subtext = prev.subtext;
  if (prev && prev.badge) entry.badge = prev.badge;
  const txtTrim = overrideTextInp.value.trim();
  if (txtTrim) entry.text = txtTrim;
  if (idx >= 0) D.overrides[idx] = entry;
  else D.overrides.push(entry);
  syncOverrideMapFromList();
  layerState.under.slot = -1;
  layerState.under.depthKey = '';
  layerState.top.slot = -1;
  layerState.top.depthKey = '';
  syncFrame();
  return entry;
}}

overrideTypeSel.addEventListener('change', () => populateOverrideTargetDropdown(''));
overrideIdSel.addEventListener('change', () => {{
  loadSelectedOverrideIntoInputs();
  const tType = overrideTypeSel.value;
  const tId = overrideIdSel.value;
  if (tType === 'text') {{
    const lyr = D.textLayers.find((x) => x.id === tId);
    if (lyr) seekToCutBoundary(lyr.startSec);
  }} else {{
    const variants = normalizeSlotIdVariants(tId);
    const ov = D.overlays.find((x) => variants.includes(x.id || `slot-${{String(x.slot).padStart(3, '0')}}`));
    if (ov) seekToCutBoundary(ov.startSec);
  }}
}});
[overrideDx, overrideDy, overrideScale, overrideEnabledChk, overrideTextInp].forEach((inp) => {{
  inp.addEventListener('input', () => {{
    applyLiveOverridePreviewFromInputs();
    overrideStatusLbl.textContent = 'Preview (unsaved)';
  }});
}});

saveOverrideBtn.onclick = async () => {{
  const entry = applyLiveOverridePreviewFromInputs();
  if (!entry) return;
  saveOverrideBtn.disabled = true;
  overrideStatusLbl.textContent = 'Saving...';
  try {{
    if (!apiOnline) throw new Error(':3123 API offline');
    const apiEntry = {{ ...entry, text: entry.text ? entry.text : null }};
    const r = await fetch(`${{D.mediaOrigin}}/api/timelines/${{encodeURIComponent(D.compositionId)}}/overrides`, {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ ...apiEntry, overrides: [apiEntry], merge: true, rebuildDraft: true }}),
    }});
    const data = await r.json();
    if (!r.ok || data.error) throw new Error(data.error || `HTTP ${{r.status}}`);
    if (Array.isArray(data.overrides)) {{
      D.overrides = data.overrides;
      syncOverrideMapFromList();
    }}
    const nextManifest = data.manifest || (data.draft && data.draft.manifest) || null;
    if (nextManifest && nextManifest.approval_token) {{
      M = nextManifest;
      D.manifest = nextManifest;
      isTimelineDirty = false;
      renderApprovalAndBadges();
    }} else {{
      await triggerDraftRebuild();
    }}
    rebuildAllNleLanes();
    syncFrame();
    overrideStatusLbl.textContent = 'Saved + Sealed ✓';
  }} catch (err) {{
    isTimelineDirty = true;
    renderApprovalAndBadges();
    overrideStatusLbl.textContent = `Local only (${{err.message || err}})`;
  }} finally {{
    saveOverrideBtn.disabled = false;
  }}
}};

resetOverrideBtn.onclick = async () => {{
  const tType = overrideTypeSel.value || 'text';
  const tId = overrideIdSel.value || '';
  if (!tId) return;
  const variants = normalizeSlotIdVariants(tId);
  D.overrides = D.overrides.filter((x) => !(x.targetType === tType && variants.includes(String(x.targetId))));
  syncOverrideMapFromList();
  loadSelectedOverrideIntoInputs();
  layerState.under.slot = -1;
  layerState.under.depthKey = '';
  layerState.top.slot = -1;
  layerState.top.depthKey = '';
  rebuildAllNleLanes();
  syncFrame();
  if (!apiOnline) {{
    overrideStatusLbl.textContent = 'Reset locally';
    return;
  }}
  try {{
    overrideStatusLbl.textContent = 'Clearing...';
    const qs = `targetType=${{encodeURIComponent(tType)}}&targetId=${{encodeURIComponent(tId)}}&rebuildDraft=true`;
    const r = await fetch(`${{D.mediaOrigin}}/api/timelines/${{encodeURIComponent(D.compositionId)}}/overrides?${{qs}}`, {{
      method: 'DELETE',
    }});
    const data = await r.json().catch(() => ({{}}));
    if (Array.isArray(data.overrides)) {{
      D.overrides = data.overrides;
      syncOverrideMapFromList();
    }}
    const nextManifest = data.manifest || (data.draft && data.draft.manifest) || null;
    if (nextManifest && nextManifest.approval_token) {{
      M = nextManifest;
      D.manifest = nextManifest;
      isTimelineDirty = false;
      renderApprovalAndBadges();
    }} else {{
      await triggerDraftRebuild();
    }}
    overrideStatusLbl.textContent = 'Cleared ✓';
  }} catch (err) {{
    overrideStatusLbl.textContent = 'Cleared locally';
  }}
}};

syncOverrideMapFromList();
populateOverrideTargetDropdown('');

function jumpToWitnessGap(g) {{
  if (!g) return;
  const targetSec = witnessFaceTargetSec(g);
  highlightWitnessSelection(g.id);
  if (currentZoom < 5.0) {{
    setTimelineZoom(5.0, targetSec);
  }} else {{
    const totalW = tlCanvas.scrollWidth;
    const viewW = tlScrollWrap.clientWidth;
    if (totalW > viewW) {{
      tlScrollWrap.scrollLeft = Math.max(0, Math.min(totalW - viewW, (targetSec / D.durationSec) * totalW - viewW * 0.42));
    }}
  }}
  seekTo(targetSec);
}}

playBtn.onclick = () => {{
  if (aud.paused) {{
    aud.currentTime = currentTimeSec;
    aud.play().catch(() => {{}});
    playBtn.textContent = 'Pause [Space]';
    requestAnimationFrame(syncFrame);
  }} else {{
    aud.pause();
    v1.pause();
    playBtn.textContent = 'Play [Space]';
    syncFrame();
  }}
}};
xrayBtn.onclick = () => {{
  xrayMode = !xrayMode;
  xrayBtn.className = 'btn' + (xrayMode ? ' btn-warn-active' : '');
  xrayBtn.textContent = `X-Ray Track V1 [X]: ${{xrayMode ? 'ON' : 'OFF'}}`;
  syncFrame();
}};
scrubber.oninput = () => {{
  highlightWitnessSelection('');
  seekTo(Number(scrubber.value));
}};
document.getElementById('prevCutBtn').onclick = () => jumpCutDirection(-1);
document.getElementById('nextCutBtn').onclick = () => jumpCutDirection(1);
document.getElementById('prevWitBtn').onclick = () => {{
  const cur = currentTimeSec;
  const prev = [...D.witnessGaps].reverse().find(g => g.startSec < cur - 0.35);
  if (prev) jumpToWitnessGap(prev);
}};
document.getElementById('nextWitBtn').onclick = () => {{
  const cur = currentTimeSec;
  const nxt = D.witnessGaps.find(g => g.startSec > cur + 0.05);
  if (nxt) jumpToWitnessGap(nxt);
}};
window.addEventListener('keydown', (e) => {{
  if (e.key === 'Escape' && brollPickerModal && brollPickerModal.style.display !== 'none') {{
    closeBrollPicker();
    return;
  }}
  if (e.target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
  if (e.code === 'Space') {{ e.preventDefault(); playBtn.click(); }}
  else if (e.key === 'x' || e.key === 'X') {{ xrayBtn.click(); }}
  else if (e.key === '[') {{ e.preventDefault(); jumpCutDirection(-1); }}
  else if (e.key === ']') {{ e.preventDefault(); jumpCutDirection(1); }}
  else if (e.key === '=' || e.key === '+') {{ setTimelineZoom(currentZoom * 1.4, currentTimeSec); }}
  else if (e.key === '-' || e.key === '_') {{ setTimelineZoom(currentZoom / 1.4, currentTimeSec); }}
  else if (e.code === 'ArrowRight') {{
    const nextT = e.shiftKey ? (currentTimeSec + 5) : (snapFrameSec(currentTimeSec - SEEK_INSIDE_FRAME + (1 / D.fps)) + SEEK_INSIDE_FRAME);
    seekTo(nextT);
  }}
  else if (e.code === 'ArrowLeft') {{
    const prevT = e.shiftKey ? (currentTimeSec - 5) : (snapFrameSec(currentTimeSec - SEEK_INSIDE_FRAME - (1 / D.fps)) + SEEK_INSIDE_FRAME);
    seekTo(prevT);
  }}
}});
v1.addEventListener('loadeddata', syncFrame, {{ once: true }});
syncFrame();
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")


def build_prerender_draft(
    episode_id: str,
    output_dir: Path | None = None,
    timeline_path: Path | None = None,
) -> dict[str, Any]:
    """
    Executes the complete Zero-GPU Pre-Render Draft pipeline (`<5s` target) and writes:
      1. `<EP>_PreRender_Draft_Player.html`
      2. `<EP>_PreRender_Witness_Cutaway_Proof.jpg`
      3. `<EP>_PreRender_3Stage_Storyboard_Proof.jpg`
      4. `prerender_draft_manifest.json`
    """
    t0 = time.perf_counter()
    ep_up = episode_id.upper()
    ep_low = episode_id.lower()
    ep_dir = PKG_ROOT / "episodes" / ep_up
    out_dir = Path(output_dir).resolve() if output_dir else (ep_dir / "thanh_pham_kiem_dinh").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    tl_file = (
        Path(timeline_path).resolve()
        if timeline_path
        else (PKG_ROOT / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json").resolve()
    )
    if not tl_file.is_file():
        raise FileNotFoundError(f"Timeline JSON not found for Pre-Render Draft: {tl_file}")

    tl_bytes = tl_file.read_bytes()
    tl_sha256 = hashlib.sha256(tl_bytes).hexdigest()
    tl = json.loads(tl_bytes.decode("utf-8"))
    dur_sec = float(tl.get("durationSec", 1180.467))
    mt = tl.get("mainTrack", {})
    overlays = [o for o in tl.get("overlays", []) if o.get("enabled", True)]

    v1_disk_str = resolve_public_media_to_disk(str(mt.get("videoSrc") or ""), PKG_ROOT)
    v1_path = (
        Path(v1_disk_str)
        if v1_disk_str and os.path.isfile(v1_disk_str)
        else (ep_dir / "video_xuat" / f"Forensic_Files_{ep_up}_TrackV1_Synced.mp4")
    )
    aud_disk_str = resolve_public_media_to_disk(str(mt.get("audioSrc") or ""), PKG_ROOT)
    aud_path = (
        Path(aud_disk_str)
        if aud_disk_str and os.path.isfile(aud_disk_str)
        else (ep_dir / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav")
    )

    tr_path = ep_dir / "ho_so_tai_lieu" / f"{ep_low}_whisper_transcript.json"
    transcript: list[dict[str, Any]] = []
    if tr_path.is_file():
        raw_tr = json.loads(tr_path.read_text(encoding="utf-8"))
        transcript = raw_tr.get("segments", []) if isinstance(raw_tr, dict) else raw_tr

    # Check missing media & browser-compatible H.264/yuv420p codec across all enabled overlays
    from scripts.conform_broll_browser_h264 import (
        is_browser_compatible_h264,
        probe_video_stream,
        transcode_in_place_nvenc,
    )

    def _fast_probe_video_stream(vp: Path) -> dict[str, Any]:
        """In-process PyAV container header read (`<0.5ms`/file vs `45ms` `ffprobe.exe` spawn)."""
        try:
            import av  # type: ignore

            with av.open(str(vp), metadata_errors="ignore") as container:
                if container.streams.video:
                    st = container.streams.video[0]
                    cc = st.codec_context
                    pix_fmt = str(cc.pix_fmt or getattr(cc, "format", None) and cc.format.name or "")
                    if cc.name and pix_fmt and cc.width and cc.height:
                        return {
                            "codec_name": str(cc.name),
                            "pix_fmt": pix_fmt,
                            "width": int(cc.width),
                            "height": int(cc.height),
                        }
        except Exception:
            pass
        return probe_video_stream(vp)

    missing_media: list[str] = []
    conformed_browser_videos = 0
    unconformable_videos: list[str] = []
    checked_video_paths: dict[str, tuple[str, int, dict[str, Any]]] = {}
    if not v1_path.is_file() or v1_path.stat().st_size == 0:
        missing_media.append(f"mainTrack.videoSrc ({v1_path})")
    if not aud_path.is_file() or aud_path.stat().st_size == 0:
        missing_media.append(f"mainTrack.audioSrc ({aud_path})")
    for ov in overlays:
        dp = resolve_public_media_to_disk(str(ov.get("src") or ""), PKG_ROOT)
        if not dp or not os.path.isfile(dp) or os.path.getsize(dp) == 0:
            missing_media.append(f"slot#{ov.get('slot')}:{ov.get('src')}")
            continue
        depth_rel = str(ov.get("depthMapSrc") or "").strip()
        if depth_rel:
            depth_dp = resolve_public_media_to_disk(depth_rel, PKG_ROOT)
            if not depth_dp or not os.path.isfile(depth_dp) or os.path.getsize(depth_dp) == 0:
                missing_media.append(f"slot#{ov.get('slot')}:depthMapSrc:{depth_rel}")
        if str(ov.get("type") or "").upper() == "VIDEO":
            dp_norm = os.path.normcase(os.path.abspath(dp))
            if dp_norm not in checked_video_paths:
                checked_video_paths[dp_norm] = (dp, int(ov.get("slot") or 0), ov)

    open_gaps = extract_open_v1_gaps(overlays, min_gap_sec=0.50)
    drought_metrics = compute_witness_drought_metrics(open_gaps, dur_sec)
    gt_catalog = load_ground_truth_witness_catalog(ep_dir, open_gaps)
    sampled_slots = _select_24_storyboard_slots(overlays)

    # Extract witness triplets & visual hygiene (which also probes H.264 stream headers in one pass!) concurrently
    v1_trim = float(mt.get("trimBeforeSec") or 0.0)
    v1_scale = float(mt.get("scale") or 1.0)
    v1_tx = float(mt.get("transX") or 0.0)
    v1_ty = float(mt.get("transY") or 0.0)

    with ThreadPoolExecutor(max_workers=2) as outer_ex:
        fut_wit = outer_ex.submit(
            _extract_witness_triplets_fast,
            v1_path,
            open_gaps,
            v1_trim,
            v1_scale,
            v1_tx,
            v1_ty,
            384,
            216,
        )
        fut_hygiene = outer_ex.submit(
            evaluate_visual_repeat_and_sidebar_gates,
            ep_up,
            tl,
            repo_root=PKG_ROOT,
            episode_dir=ep_dir,
            scan_episode_folders=ep_dir.is_dir(),
        )
        triplets = fut_wit.result()
        visual_hygiene = fut_hygiene.result()

    if checked_video_paths:
        for dp_raw, slot_num, sample_ov in checked_video_paths.values():
            cached_v_info = _inspect_media_features_cached(sample_ov, PKG_ROOT).get("video_info") or {}
            v_info = cached_v_info if cached_v_info.get("codec_name") else _fast_probe_video_stream(Path(dp_raw))
            if not is_browser_compatible_h264(v_info):
                ok_cf, _ = transcode_in_place_nvenc(Path(dp_raw), keep_audio=False)
                if ok_cf:
                    conformed_browser_videos += 1
                else:
                    unconformable_videos.append(f"slot#{slot_num}:{dp_raw}")

    # Reuse already-decoded 448x252 tiles from `_inspect_media_features_cached` (zero duplicate video/JPEG decodes!)
    story_tiles: list[tuple[np.ndarray, bool]] = []
    for s_ov in sampled_slots:
        cached_tile = _inspect_media_features_cached(s_ov, PKG_ROOT).get("tile")
        if cached_tile is not None and cached_tile.size > 0:
            story_tiles.append((cached_tile, True))
        else:
            story_tiles.append(_load_storyboard_tile(s_ov, PKG_ROOT, 448, 252))

    # YuNet biometric verification on START | MID | END of every open witness gap
    yunet_onnx = PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
    det = _get_shared_yunet_384(yunet_onnx)

    gap_records: list[dict[str, Any]] = []
    verified_face_gaps = 0
    pillarbox_gaps = 0
    split_gaps = 0
    emotion_candidates = _load_witness_emotion_candidates(ep_dir, tl)

    for idx, (gs, ge) in enumerate(open_gaps, start=1):
        dur = round(ge - gs, 3)
        stage_lbl = "S1" if gs < 20.0 else ("S2" if gs < 150.0 else "S3")
        scores: list[float] = []
        has_pb = False
        trip = triplets[idx - 1] if idx - 1 < len(triplets) else []
        for fr in trip:
            sc = 0.0
            if det is not None and fr is not None and fr.size > 0:
                with _YUNET_LOCK:
                    _, faces = det.detect(fr)
                if faces is not None and len(faces) > 0:
                    sc = float(np.max(faces[:, -1]))
            scores.append(round(sc, 3))
            pb_f, _ = _detect_pillarbox_or_blurred_bars(fr)
            if pb_f:
                has_pb = True

        hits = sum(1 for sc in scores if sc >= 0.50)
        max_sc = max(scores) if scores else 0.0
        face_ok = (hits >= 2) or (hits >= 1 and max_sc >= 0.72)

        has_split = False
        snip_parts: list[str] = []
        for seg in transcript:
            seg_s = float(seg.get("start", 0.0))
            seg_e = float(seg.get("end", 0.0))
            if seg_e >= gs and seg_s <= ge:
                txt = str(seg.get("text") or "").strip()
                if txt:
                    snip_parts.append(txt)
            for w in seg.get("words", []):
                ws, we = float(w.get("start", 0.0)), float(w.get("end", 0.0))
                if is_mid_word_split(gs, ws, we) or is_mid_word_split(ge, ws, we):
                    has_split = True

        emo_meta = _match_witness_emotion_meta(gs, ge, emotion_candidates)
        adj_emo = any(
            bool(o.get("emotionHold"))
            and (abs(float(o.get("endSec", 0.0)) - gs) <= 0.08 or abs(float(o.get("startSec", 0.0)) - ge) <= 0.08)
            for o in overlays
        )
        is_emotion_hold = bool(emo_meta["emotionHold"] or adj_emo)
        max_wit_dur = 4.85 if is_emotion_hold else 4.05
        dur_ok = (1.95 <= dur <= max_wit_dur) if gs >= 20.0 else (1.80 <= dur <= max_wit_dur)
        gap_pass = face_ok and (not has_pb) and (not has_split) and dur_ok
        if face_ok and not has_pb:
            verified_face_gaps += 1
        if has_pb:
            pillarbox_gaps += 1
        if has_split:
            split_gaps += 1

        gap_records.append(
            {
                "id": f"W{idx:02d}",
                "index": idx,
                "stage": stage_lbl,
                "startSec": gs,
                "endSec": ge,
                "durationSec": dur,
                "faceHits": hits,
                "maxFaceScore": round(max_sc, 3),
                "faceScores": scores,
                "hasPillarbox": has_pb,
                "wordSplit": has_split,
                "durationOk": dur_ok,
                "emotionHold": is_emotion_hold,
                "emotionScore": emo_meta["emotionScore"],
                "emotionLabel": emo_meta["emotionLabel"],
                "speaker": emo_meta["speaker"],
                "passed": gap_pass,
                "transcriptSnippet": " ".join(snip_parts)[:110],
            }
        )

    raw_tension_curve = tl.get("narrativeTensionCurve")
    is_v6_tl = bool(
        (isinstance(raw_tension_curve, list) and len(raw_tension_curve) >= 8)
        or any(o.get("depthMapSrc") or o.get("evidenceCallout") for o in overlays)
    )
    sidebar_flags = [
        _detect_pillarbox_or_blurred_bars(
            tile,
            track_index=int(slot_ov.get("trackIndex") or 3),
            src=str(slot_ov.get("src") or ""),
            episode_id=ep_up,
            is_legacy_v5_baseline=(not is_v6_tl and ep_up == "S14E05"),
        )
        for (tile, _), slot_ov in zip(story_tiles, sampled_slots)
    ]
    story_sidebar_count = sum(1 for pb, bl in sidebar_flags if pb or bl)

    density_ok, density_reasons = check_witness_density_and_drought(ep_up, drought_metrics)
    gate_failures: list[str] = []
    if missing_media:
        gate_failures.append(f"missing_media={len(missing_media)}")
    if unconformable_videos:
        gate_failures.append(f"unconformable_browser_videos={len(unconformable_videos)}")
    if not open_gaps:
        gate_failures.append("zero_open_witness_gaps")
    if verified_face_gaps < len(open_gaps):
        gate_failures.append(f"unverified_or_pillarbox_witness_gaps={len(open_gaps) - verified_face_gaps}")
    if split_gaps > 0:
        gate_failures.append(f"witness_word_splits={split_gaps}")
    invalid_dur = sum(1 for g in gap_records if not g["durationOk"])
    if invalid_dur > 0:
        gate_failures.append(f"witness_duration_out_of_bounds={invalid_dur}")
    if not density_ok:
        gate_failures.extend(density_reasons)
    _s14e05_hyg_gt = (Path(__file__).resolve().parents[4] / "episodes" / "S14E05" / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json").is_file()
    _s14e05_legacy_gt = (ep_up == "S14E05") and os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1" and not _s14e05_hyg_gt
    if not _s14e05_legacy_gt and gt_catalog["total_windows"] >= 15 and gt_catalog["recall"] < 0.45:
        gate_failures.append(
            f"ground_truth_witness_recall={gt_catalog['recall']:.2f} < 0.45 "
            f"({gt_catalog['revealed_windows']}/{gt_catalog['total_windows']})"
        )
    if story_sidebar_count > 0 and visual_hygiene["metrics"]["sidebar_or_letterbox_count"] == 0:
        gate_failures.append(f"storyboard_sidebar_slots={story_sidebar_count}")
    if not visual_hygiene["passed"]:
        gate_failures.extend(visual_hygiene["gate_failures"])

    witness_gate_passed = len(gate_failures) == 0

    wit_jpg = out_dir / f"{ep_up}_PreRender_Witness_Cutaway_Proof.jpg"
    story_jpg = out_dir / f"{ep_up}_PreRender_3Stage_Storyboard_Proof.jpg"
    html_path = out_dir / f"{ep_up}_PreRender_Draft_Player.html"
    manifest_path = out_dir / "prerender_draft_manifest.json"

    audio_fp = compute_fast_media_fingerprint(aud_path)
    v1_fp = compute_fast_media_fingerprint(v1_path)
    raw_approval_token = compute_prerender_approval_token(ep_up, tl_sha256, audio_fp, v1_fp)
    approval_token = raw_approval_token if witness_gate_passed else None

    with ThreadPoolExecutor(max_workers=3) as art_ex:
        fut_wave = art_ex.submit(compute_wav_waveform_peaks, aud_path, 2400)
        fut_wjpg = art_ex.submit(
            _render_witness_proof_sheet_jpg,
            wit_jpg,
            ep_up,
            gap_records,
            triplets,
            drought_metrics,
            witness_gate_passed,
        )
        fut_sjpg = art_ex.submit(
            _render_storyboard_proof_sheet_jpg,
            story_jpg,
            ep_up,
            sampled_slots,
            story_tiles,
            sidebar_flags,
        )
        waveform_peaks = fut_wave.result()
        fut_wjpg.result()
        fut_sjpg.result()

    elapsed_sec = round(time.perf_counter() - t0, 3)
    emotion_hold_count = sum(1 for g in gap_records if g.get("emotionHold"))
    evidence_callout_count = sum(1 for o in overlays if o.get("evidenceCallout"))
    depth_parallax_count = sum(1 for o in overlays if o.get("depthMapSrc"))
    micro_transition_count = sum(
        1 for o in overlays if str(o.get("transitionPreset") or "none") not in ("", "none")
    )
    raw_tension = tl.get("narrativeTensionCurve")
    tension_bins_count = len(raw_tension) if isinstance(raw_tension, list) and len(raw_tension) >= 8 else 600
    manifest: dict[str, Any] = {
        "schema_version": "1.2.0",
        "episode": ep_up,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": elapsed_sec,
        "passed": witness_gate_passed,
        "witness_gate_passed": witness_gate_passed,
        "gate_failures": gate_failures,
        "approval_token": approval_token,
        "visual_hygiene_gates": visual_hygiene["gates"],
        "visual_hygiene_metrics": visual_hygiene["metrics"],
        "visual_hygiene_offending": visual_hygiene["offending"],
        "timeline_path": str(tl_file),
        "timeline_sha256": tl_sha256,
        "audio_path": str(aud_path),
        "audio_fingerprint": audio_fp,
        "v1_path": str(v1_path),
        "v1_fingerprint": v1_fp,
        "missing_media_count": len(missing_media),
        "missing_media_samples": missing_media[:10],
        "conformed_browser_videos": conformed_browser_videos,
        "witness_gaps_total": drought_metrics["witness_gaps_total"],
        "stage1_witness_gaps": drought_metrics["stage1_witness_gaps"],
        "stage2_witness_gaps": drought_metrics["stage2_witness_gaps"],
        "stage3_witness_gaps": drought_metrics["stage3_witness_gaps"],
        "emotion_hold_witness_gaps": emotion_hold_count,
        "evidence_callout_slots": evidence_callout_count,
        "depth_parallax_slots": depth_parallax_count,
        "micro_transition_slots": micro_transition_count,
        "narrative_tension_bins": tension_bins_count,
        "verified_face_gaps": verified_face_gaps,
        "pillarbox_witness_gaps": pillarbox_gaps,
        "witness_split_gaps": split_gaps,
        "max_witness_drought_sec": drought_metrics["max_witness_drought_sec"],
        "worst_drought_interval": drought_metrics["worst_drought_interval"],
        "ground_truth_source": gt_catalog["source"],
        "ground_truth_total": gt_catalog["total_windows"],
        "ground_truth_revealed": gt_catalog["revealed_windows"],
        "ground_truth_witness_recall": gt_catalog["recall"],
        "storyboard_sidebar_warnings": story_sidebar_count,
        "waveform_bins": len(waveform_peaks),
        "artifacts": {
            "draft_player_html": str(html_path),
            "witness_cutaway_proof_jpg": str(wit_jpg),
            "storyboard_proof_jpg": str(story_jpg),
            "manifest_json": str(manifest_path),
        },
        "witness_gaps": gap_records,
    }

    _render_interactive_draft_html(
        html_path,
        ep_up,
        tl,
        gap_records,
        gt_catalog,
        manifest,
        waveform_peaks=waveform_peaks,
    )
    manifest["elapsed_sec"] = round(time.perf_counter() - t0, 3)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest
