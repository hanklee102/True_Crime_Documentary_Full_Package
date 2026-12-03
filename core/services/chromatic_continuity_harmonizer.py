"""
core/services/chromatic_continuity_harmonizer.py
================================================
Wave 2 V6 Deliverable: Gate-4-Safe Adjacent-Cut Chromatic Continuity Harmonizer.

Harmonizes color temperature (McCamy CCT in Kelvin), HSV saturation, and midtone contrast
across all chronological cuts (`Tầng 2/3/4` overlays + `Track V1` `#W` witness windows)
toward the native broadcast Kodak/Rec.709 palette (`~5,200 K`, `S ≈ 0.31`) using exact
W3C CSS Filter Effects (`contrast`, `saturate`, `sepia`, `hue-rotate`) pixel matrix optimization.

Hard Master Invariants (AGENTS.md Rule #4 & Gate 4/6):
- `brightness` is HARD-LOCKED at `1.0` (`>= 1.0`, never emitted `< 1.0`).
- `opacity` is HARD-LOCKED at `1.0` (`0` `sleep_graded` slots, `0` darkening LUTs).
- Skin-tone safety clamp on `nan_nhan/` & `hung_thu/` portraits and authentic broadcast clips.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import av
import cv2
import numpy as np
from PIL import Image
import torch

torch.set_num_threads(2)
cv2.setNumThreads(2)

PKG_ROOT = Path(__file__).resolve().parents[2]

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

_SEPIA_FULL = np.array(
    [
        [0.393, 0.769, 0.189],
        [0.349, 0.686, 0.168],
        [0.272, 0.534, 0.131],
    ],
    dtype=np.float32,
)


def build_w3c_saturate_matrix(s: float) -> np.ndarray:
    s_f = float(s)
    return np.array(
        [
            [0.213 + 0.787 * s_f, 0.715 - 0.715 * s_f, 0.072 - 0.072 * s_f],
            [0.213 - 0.213 * s_f, 0.715 + 0.285 * s_f, 0.072 - 0.072 * s_f],
            [0.213 - 0.213 * s_f, 0.715 - 0.715 * s_f, 0.072 + 0.928 * s_f],
        ],
        dtype=np.float32,
    )


def build_w3c_sepia_matrix(p: float) -> np.ndarray:
    p_f = float(np.clip(p, 0.0, 1.0))
    return ((1.0 - p_f) * np.eye(3, dtype=np.float32)) + (p_f * _SEPIA_FULL)


def build_w3c_hue_rotate_matrix(deg: float) -> np.ndarray:
    rad = math.radians(float(deg))
    c = math.cos(rad)
    s = math.sin(rad)
    return np.array(
        [
            [0.213 + 0.787 * c - 0.213 * s, 0.715 - 0.715 * c - 0.715 * s, 0.072 - 0.072 * c + 0.928 * s],
            [0.213 - 0.213 * c + 0.143 * s, 0.715 + 0.285 * c + 0.140 * s, 0.072 - 0.072 * c - 0.283 * s],
            [0.213 - 0.213 * c - 0.787 * s, 0.715 - 0.715 * c + 0.715 * s, 0.072 + 0.928 * c + 0.072 * s],
        ],
        dtype=np.float32,
    )


def apply_w3c_css_color_grade_float(
    rgb01: np.ndarray,
    *,
    contrast: float = 1.0,
    saturate: float = 1.0,
    sepia: float = 0.0,
    hue_rotate_deg: float = 0.0,
) -> np.ndarray:
    """
    Applies exact W3C CSS `filter: brightness(1.0) contrast(c) saturate(s) sepia(p) hue-rotate(h deg)`
    in sRGB [0..1] float32 space (`rgb01` shape `(..., 3)`).
    """
    out = rgb01
    if abs(contrast - 1.0) > 1e-4:
        out = np.clip((out - 0.5) * float(contrast) + 0.5, 0.0, 1.0)

    m = np.eye(3, dtype=np.float32)
    if abs(saturate - 1.0) > 1e-4:
        m = build_w3c_saturate_matrix(saturate) @ m
    if sepia > 1e-4:
        m = build_w3c_sepia_matrix(sepia) @ m
    if abs(hue_rotate_deg) > 1e-3:
        m = build_w3c_hue_rotate_matrix(hue_rotate_deg) @ m

    if not np.allclose(m, np.eye(3, dtype=np.float32), atol=1e-4):
        out = np.clip(out @ m.T, 0.0, 1.0)
    return out


def compute_rgb01_colorimetry(rgb01: np.ndarray) -> Dict[str, float]:
    """
    Computes McCamy CCT (Kelvin), Rec.709 mean luma (0..255), RMS contrast,
    crushed-black %, and HSV mean saturation from float32 sRGB `[0..1]` array `(H, W, 3)` or `(N, 3)`.
    """
    flat = rgb01.reshape(-1, 3).astype(np.float32)
    lin = np.where(flat <= 0.04045, flat / 12.92, ((flat + 0.055) / 1.055) ** 2.4)
    r, g, b = lin[:, 0], lin[:, 1], lin[:, 2]

    X = float(np.mean(0.4124564 * r + 0.3575761 * g + 0.1804375 * b))
    Y = float(np.mean(0.2126729 * r + 0.7151522 * g + 0.0721750 * b))
    Z = float(np.mean(0.0193339 * r + 0.1191920 * g + 0.9503041 * b))
    denom = X + Y + Z
    if denom > 1e-6:
        x_chr = X / denom
        y_chr = Y / denom
    else:
        x_chr, y_chr = 0.3127, 0.3290

    denom_mc = 0.1858 - y_chr
    n = (x_chr - 0.3320) / denom_mc if abs(denom_mc) > 1e-5 else 0.0
    cct = 449.0 * (n**3) + 3525.0 * (n**2) + 6823.3 * n + 5520.33
    cct = float(np.clip(cct, 2000.0, 12000.0))

    luma_255 = (flat @ _LUMA_WEIGHTS) * 255.0
    mean_luma = float(np.mean(luma_255))
    rms_contrast = float(np.std(luma_255) / 255.0)
    crushed_black_pct = float(np.mean(luma_255 < 16.0) * 100.0)

    cmax = np.max(flat, axis=1)
    cmin = np.min(flat, axis=1)
    sat = np.where(cmax > 1e-4, (cmax - cmin) / np.maximum(cmax, 1e-4), 0.0)
    mean_sat = float(np.mean(sat))

    return {
        "cct_k": round(cct, 1),
        "mean_luma": round(mean_luma, 2),
        "rms_contrast": round(rms_contrast, 4),
        "crushed_black_pct": round(crushed_black_pct, 2),
        "mean_sat": round(mean_sat, 4),
    }


def compute_rgb_u8_colorimetry(rgb_u8: np.ndarray) -> Dict[str, float]:
    """Convenience wrapper accepting uint8 RGB `(H, W, 3)`."""
    rgb01 = rgb_u8.astype(np.float32) / 255.0
    base = compute_rgb01_colorimetry(rgb01)
    lab = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2LAB).astype(np.float32)
    base["lab_a"] = round(float(np.mean(lab[..., 1]) - 128.0), 2)
    base["lab_b"] = round(float(np.mean(lab[..., 2]) - 128.0), 2)
    return base


_GLOBAL_THUMB_CACHE: Dict[Tuple[str, int, bool, float], Optional[np.ndarray]] = {}


def _sample_single_rgb_thumb(
    disk_path: Optional[Path],
    is_image: bool,
    target_sec: float = 0.0,
    size: Tuple[int, int] = (96, 54),
    *,
    exact_timestamp: bool = False,
) -> Optional[np.ndarray]:
    """Decodes a lightweight `96x54` sRGB `[0..1]` thumbnail with mtime-keyed RAM cache."""
    if disk_path is None or not disk_path.is_file():
        return None
    try:
        mtime_ns = int(disk_path.stat().st_mtime_ns)
    except OSError:
        return None
    cache_key = (str(disk_path), mtime_ns, is_image, 0.0 if not exact_timestamp else round(target_sec, 1))
    if cache_key in _GLOBAL_THUMB_CACHE:
        return _GLOBAL_THUMB_CACHE[cache_key]

    try:
        if is_image:
            with Image.open(disk_path) as im:
                arr = np.asarray(im.convert("RGB").resize(size, Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
            _GLOBAL_THUMB_CACHE[cache_key] = arr
            return arr

        with av.open(str(disk_path)) as container:
            vstreams = container.streams.video
            if not vstreams:
                return None
            stream = vstreams[0]
            stream.thread_type = "AUTO"
            tb = float(stream.time_base) if stream.time_base is not None else (1.0 / 30.0)
            dur = float(stream.duration * stream.time_base) if stream.duration and stream.time_base else 0.0
            if dur <= 0.0 and container.duration:
                dur = float(container.duration) / 1_000_000.0
            seek_sec = min(max(0.0, target_sec), max(0.0, dur - 0.15)) if dur > 0.2 else max(0.0, target_sec)
            if seek_sec > 0.1 and stream.time_base is not None:
                container.seek(int(seek_sec / max(tb, 1e-9)), stream=stream, any_frame=False, backward=True)
            best_arr: Optional[np.ndarray] = None
            for frame in container.decode(stream):
                f_sec = float(frame.pts * tb) if frame.pts is not None else seek_sec
                if not exact_timestamp or f_sec >= seek_sec - 0.06:
                    rgb = frame.to_ndarray(format="rgb24")
                    small = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
                    best_arr = small.astype(np.float32) / 255.0
                    break
            _GLOBAL_THUMB_CACHE[cache_key] = best_arr
            return best_arr
    except Exception:
        return None


def _sample_v1_witness_thumbs_batch(
    v1_disk: Optional[Path],
    timestamps_sec: Sequence[float],
    size: Tuple[int, int] = (96, 54),
) -> List[Optional[np.ndarray]]:
    """Single-container sequential sampler for `Track V1` witness timestamps (`~15x` faster than per-shot opens)."""
    if not timestamps_sec:
        return []
    if v1_disk is None or not v1_disk.is_file():
        return [None for _ in timestamps_sec]
    try:
        mtime_ns = int(v1_disk.stat().st_mtime_ns)
    except OSError:
        return [None for _ in timestamps_sec]

    out: List[Optional[np.ndarray]] = [None for _ in timestamps_sec]
    missing: List[Tuple[int, float]] = []
    for i, ts in enumerate(timestamps_sec):
        ck = (str(v1_disk), mtime_ns, False, round(float(ts), 1))
        if ck in _GLOBAL_THUMB_CACHE:
            out[i] = _GLOBAL_THUMB_CACHE[ck]
        else:
            missing.append((i, float(ts)))

    if not missing:
        return out

    missing.sort(key=lambda x: x[1])
    try:
        with av.open(str(v1_disk)) as container:
            vstreams = container.streams.video
            if not vstreams:
                return out
            stream = vstreams[0]
            stream.thread_type = "AUTO"
            tb = float(stream.time_base) if stream.time_base is not None else (1.0 / 30.0)
            cur_decoded_t = -999.0

            for idx_m, target_t in missing:
                if target_t < cur_decoded_t - 0.05 or (target_t - cur_decoded_t) > 4.0:
                    container.seek(int(max(0.0, target_t) / max(tb, 1e-9)), stream=stream, any_frame=False, backward=True)
                got: Optional[np.ndarray] = None
                for frame in container.decode(stream):
                    f_sec = float(frame.pts * tb) if frame.pts is not None else target_t
                    cur_decoded_t = f_sec
                    if f_sec >= target_t - 0.06:
                        rgb = frame.to_ndarray(format="rgb24")
                        got = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
                        break
                out[idx_m] = got
                ck = (str(v1_disk), mtime_ns, False, round(target_t, 1))
                _GLOBAL_THUMB_CACHE[ck] = got
    except Exception:
        pass
    return out


def _build_candidate_grid(skin_safe: bool) -> List[Tuple[float, float, float, float]]:
    """
    Returns `(contrast, saturate, sepia, hue_rotate_deg)` candidates.
    `brightness == 1.0` is strictly invariant (`0` darkening).
    """
    grid: List[Tuple[float, float, float, float]] = [(1.0, 1.0, 0.0, 0.0)]
    if skin_safe:
        sats = (0.82, 0.90, 0.96, 1.0, 1.06, 1.12)
        sepias = (0.0, 0.04, 0.07)
        hues = (-4.0, -2.0, 0.0, 2.0, 4.0)
        contrasts = (0.98, 1.0, 1.03)
    else:
        sats = (0.38, 0.50, 0.62, 0.74, 0.85, 0.94, 1.0, 1.08, 1.18, 1.28)
        sepias = (0.0, 0.05, 0.10, 0.16, 0.22)
        hues = (-10.0, -5.0, 0.0, 5.0, 10.0)
        contrasts = (0.96, 1.0, 1.04)

    for s in sats:
        for p in sepias:
            for h in hues:
                # Prune redundant high-sepia + positive-sat combos that over-warm
                if p >= 0.15 and s > 1.05:
                    continue
                for c in contrasts:
                    if c != 1.0 and abs(h) not in (0.0, 5.0):
                        continue
                    cand = (round(c, 3), round(s, 3), round(p, 3), round(h, 2))
                    if cand not in grid:
                        grid.append(cand)
    return grid


_SKIN_GRID = _build_candidate_grid(skin_safe=True)
_STOCK_GRID = _build_candidate_grid(skin_safe=False)


class ChromaticContinuityHarmonizer:
    """
    Computes Gate-4-safe per-slot `colorGrade` (`contrast`, `saturate`, `sepia`, `hueRotateDeg`)
    at `100%` `brightness = 1.0` & `opacity = 1.0` to eliminate jarring CCT & saturation whiplash.
    """

    def __init__(self, pkg_root: Path = PKG_ROOT) -> None:
        self.pkg_root = Path(pkg_root).resolve()

    @staticmethod
    def _measure_cut_shocks(states: Sequence[Dict[str, float]]) -> Dict[str, Any]:
        if len(states) < 2:
            return {
                "total_cuts": 0,
                "delta_cct_gt_1500k": 0,
                "delta_cct_gt_2500k": 0,
                "delta_cct_gt_4000k": 0,
                "delta_sat_gt_025": 0,
                "median_delta_cct": 0.0,
                "median_delta_sat": 0.0,
            }
        d_ccts = [abs(states[i + 1]["cct_k"] - states[i]["cct_k"]) for i in range(len(states) - 1)]
        d_sats = [abs(states[i + 1]["mean_sat"] - states[i]["mean_sat"]) for i in range(len(states) - 1)]
        return {
            "total_cuts": len(d_ccts),
            "delta_cct_gt_1500k": sum(1 for v in d_ccts if v > 1500.0),
            "delta_cct_gt_2500k": sum(1 for v in d_ccts if v > 2500.0),
            "delta_cct_gt_4000k": sum(1 for v in d_ccts if v > 4000.0),
            "delta_sat_gt_025": sum(1 for v in d_sats if v > 0.25),
            "median_delta_cct": round(float(np.median(d_ccts)), 1),
            "median_delta_sat": round(float(np.median(d_sats)), 4),
        }

    def harmonize_timeline(
        self,
        timeline: Dict[str, Any],
        resolve_src_fn,
    ) -> Dict[str, Any]:
        """
        Evaluates all chronological overlays + `Track V1` uncovered witness gaps in `timeline`,
        solves optimal W3C `colorGrade` parameters per overlay slot (`brightness == 1.0` locked),
        and returns full before/after cut continuity telemetry + per-slot `colorGrade` map.
        """
        overlays = sorted(
            [ov for ov in (timeline.get("overlays") or []) if ov.get("enabled", True)],
            key=lambda o: (float(o.get("startSec", 0.0)), int(o.get("slot", 0))),
        )
        main_track = timeline.get("mainTrack") or {}
        v1_disk = resolve_src_fn(str(main_track.get("videoSrc") or ""), pkg_root=self.pkg_root)
        v1_trim = float(main_track.get("trimBeforeSec", 0.0))

        # Pre-plan witness gap timestamps and overlay decode jobs, then decode in parallel (<3s cold, <0.05s warm!)
        witness_plan: List[Tuple[int, float, float, float]] = []
        cursor_scan = 0.0
        w_cnt = 0
        for ov in overlays:
            s_sec = float(ov.get("startSec", 0.0))
            e_sec = float(ov.get("endSec", 0.0))
            if s_sec > cursor_scan + 0.05:
                w_cnt += 1
                mid_w = 0.5 * (cursor_scan + s_sec)
                witness_plan.append((w_cnt, cursor_scan, s_sec, v1_trim + mid_w))
            cursor_scan = max(cursor_scan, e_sec)

        witness_thumbs = _sample_v1_witness_thumbs_batch(v1_disk, [p[3] for p in witness_plan])
        witness_thumb_map = {p[0]: th for p, th in zip(witness_plan, witness_thumbs)}

        ov_jobs: List[Tuple[Optional[Path], bool, float]] = []
        for ov in overlays:
            src_str = str(ov.get("src") or "")
            is_img = str(ov.get("type") or "").upper() == "IMAGE"
            disk_fp = resolve_src_fn(src_str, pkg_root=self.pkg_root)
            dur = max(0.2, float(ov.get("endSec", 0.0)) - float(ov.get("startSec", 0.0)))
            mid_clip = 0.0 if is_img else (float(ov.get("trimBeforeSec", 0.0)) + 0.5 * dur)
            ov_jobs.append((disk_fp, is_img, mid_clip))

        with ThreadPoolExecutor(max_workers=4) as pool:
            ov_thumbs = list(
                pool.map(lambda j: _sample_single_rgb_thumb(j[0], j[1], j[2], exact_timestamp=False), ov_jobs)
            )

        # Build chronological sequence (witness gaps + overlays)
        chrono: List[Dict[str, Any]] = []
        cursor = 0.0
        w_idx = 0

        for ov_i, ov in enumerate(overlays):
            s_sec = float(ov.get("startSec", 0.0))
            e_sec = float(ov.get("endSec", 0.0))
            if s_sec > cursor + 0.05:
                w_idx += 1
                rgb01_w = witness_thumb_map.get(w_idx)
                if rgb01_w is None:
                    rgb01_w = np.full((54, 96, 3), [0.28, 0.27, 0.25], dtype=np.float32)
                chrono.append(
                    {
                        "is_witness": True,
                        "id": f"W{w_idx:02d}",
                        "slot": -w_idx,
                        "startSec": round(cursor, 3),
                        "endSec": round(s_sec, 3),
                        "skin_safe": True,
                        "rgb01": rgb01_w,
                        "raw_metrics": compute_rgb01_colorimetry(rgb01_w),
                    }
                )

            src_str = str(ov.get("src") or "")
            src_low = src_str.replace("\\", "/").lower()
            is_img = str(ov.get("type") or "").upper() == "IMAGE"
            rgb01 = ov_thumbs[ov_i]
            if rgb01 is None:
                rgb01 = np.full((54, 96, 3), 0.27, dtype=np.float32)

            is_portrait = ("/nan_nhan/" in src_low) or ("/hung_thu/" in src_low)
            is_auth_case = ("/episodes/" in src_low) and not is_img
            skin_safe = bool(is_portrait or is_auth_case)

            chrono.append(
                {
                    "is_witness": False,
                    "ov_ref": ov,
                    "id": str(ov.get("id") or f"slot-{ov.get('slot', 0)}"),
                    "slot": int(ov.get("slot", 0)),
                    "src": src_str,
                    "type": "IMAGE" if is_img else "VIDEO",
                    "trackIndex": int(ov.get("trackIndex", 2)),
                    "startSec": round(s_sec, 3),
                    "endSec": round(e_sec, 3),
                    "skin_safe": skin_safe,
                    "rgb01": rgb01,
                    "raw_metrics": compute_rgb01_colorimetry(rgb01),
                }
            )
            cursor = max(cursor, e_sec)

        # Broadcast witness reference palette
        wit_metrics = [
            c["raw_metrics"]
            for c in chrono
            if c["is_witness"] and c["raw_metrics"]["mean_luma"] >= 18.0
        ]
        ref_cct = float(np.median([m["cct_k"] for m in wit_metrics])) if wit_metrics else 5200.0
        ref_cct = float(np.clip(ref_cct, 4700.0, 5600.0))
        ref_sat = float(np.median([m["mean_sat"] for m in wit_metrics])) if wit_metrics else 0.31
        ref_sat = float(np.clip(ref_sat, 0.24, 0.36))
        ref_contrast = float(np.median([m["rms_contrast"] for m in wit_metrics])) if wit_metrics else 0.19

        raw_states = [dict(c["raw_metrics"]) for c in chrono]
        before_shocks = self._measure_cut_shocks(raw_states)

        # Precompute candidate post-filter metrics per non-witness segment (fast 96x54 float32 matmul)
        cand_Options: List[List[Tuple[Tuple[float, float, float, float], Dict[str, float]]]] = []
        for c in chrono:
            if c["is_witness"]:
                cand_Options.append([((1.0, 1.0, 0.0, 0.0), dict(c["raw_metrics"]))])
                continue
            grid = _SKIN_GRID if c["skin_safe"] else _STOCK_GRID
            flat_px = c["rgb01"].reshape(-1, 3)
            # Subsample 4x for ultra-fast candidate screening (~1,296 pixels)
            sub_px = flat_px[::4]
            raw_luma = c["raw_metrics"]["mean_luma"]
            opts: List[Tuple[Tuple[float, float, float, float], Dict[str, float]]] = []
            for params in grid:
                con, sat, sep, hue = params
                graded = apply_w3c_css_color_grade_float(
                    sub_px,
                    contrast=con,
                    saturate=sat,
                    sepia=sep,
                    hue_rotate_deg=hue,
                )
                m_post = compute_rgb01_colorimetry(graded)
                # Never allow grading to darken a healthy >=20 luma clip below 20.0
                if raw_luma >= 20.0 and m_post["mean_luma"] < 20.0:
                    continue
                opts.append((params, m_post))
            if not opts:
                opts.append(((1.0, 1.0, 0.0, 0.0), dict(c["raw_metrics"])))
            cand_Options.append(opts)

        # 3-pass Gauss-Seidel temporal dynamic programming over chronological cuts
        chosen_params: List[Tuple[float, float, float, float]] = [
            (1.0, 1.0, 0.0, 0.0) for _ in chrono
        ]
        cur_states: List[Dict[str, float]] = [dict(c["raw_metrics"]) for c in chrono]

        for _sweep in range(3):
            for idx, c in enumerate(chrono):
                if c["is_witness"]:
                    continue
                prev_m = cur_states[idx - 1] if idx > 0 else None
                next_m = cur_states[idx + 1] if idx + 1 < len(chrono) else None

                best_cost = float("inf")
                best_p = chosen_params[idx]
                best_m = cur_states[idx]

                for params, m_post in cand_Options[idx]:
                    con, sat, sep, hue = params
                    cct = m_post["cct_k"]
                    msat = m_post["mean_sat"]
                    mcon = m_post["rms_contrast"]

                    # Global broadcast anchor cost
                    cost = (
                        0.45 * (abs(cct - ref_cct) / 1000.0)
                        + 2.40 * abs(msat - ref_sat)
                        + 0.80 * abs(mcon - ref_contrast)
                    )
                    # Heavy adjacent-cut jump smoothness cost (penalizing >2000K & >0.22 sat cliffs)
                    for nb in (prev_m, next_m):
                        if nb is None:
                            continue
                        dc = abs(cct - nb["cct_k"])
                        ds = abs(msat - nb["mean_sat"])
                        cost += 0.65 * (dc / 1000.0) + 2.80 * ds
                        if dc > 2200.0:
                            cost += 1.60 * ((dc - 2200.0) / 1000.0) ** 2
                        if ds > 0.22:
                            cost += 8.0 * ((ds - 0.22) ** 2)

                    # Mild regularization to preserve authentic detail unless needed
                    reg = (
                        0.45 * abs(sat - 1.0)
                        + 1.30 * sep
                        + 0.018 * abs(hue)
                        + 1.20 * abs(con - 1.0)
                    )
                    total_c = cost + reg
                    if total_c < best_cost:
                        best_cost = total_c
                        best_p = params
                        best_m = m_post

                chosen_params[idx] = best_p
                cur_states[idx] = best_m

        after_shocks = self._measure_cut_shocks(cur_states)

        slot_grades: List[Dict[str, Any]] = []
        by_slot_id: Dict[str, Dict[str, float]] = {}
        by_slot_index: Dict[int, Dict[str, float]] = {}

        for idx, c in enumerate(chrono):
            if c["is_witness"]:
                continue
            con, sat, sep, hue = chosen_params[idx]
            grade_obj = {
                "contrast": round(float(con), 4),
                "saturate": round(float(sat), 4),
                "sepia": round(float(sep), 4),
                "hueRotateDeg": round(float(hue), 2),
            }
            by_slot_id[str(c["id"])] = grade_obj
            by_slot_index[int(c["slot"])] = grade_obj
            slot_grades.append(
                {
                    "slot": int(c["slot"]),
                    "id": str(c["id"]),
                    "trackIndex": int(c["trackIndex"]),
                    "type": str(c["type"]),
                    "startSec": c["startSec"],
                    "endSec": c["endSec"],
                    "brightness": 1.0,
                    "opacity": 1.0,
                    "colorGrade": grade_obj,
                    "before": raw_states[idx],
                    "after": cur_states[idx],
                }
            )

        return {
            "schema_version": "1.0.0",
            "brightness_locked": 1.0,
            "opacity_locked": 1.0,
            "sleep_graded_slots": 0,
            "witness_reference_palette": {
                "target_cct_k": round(ref_cct, 1),
                "target_sat": round(ref_sat, 4),
                "target_rms_contrast": round(ref_contrast, 4),
            },
            "cut_continuity_before": before_shocks,
            "cut_continuity_after": after_shocks,
            "cct_2500k_shock_reduction_pct": round(
                100.0
                * (before_shocks["delta_cct_gt_2500k"] - after_shocks["delta_cct_gt_2500k"])
                / max(1, before_shocks["delta_cct_gt_2500k"]),
                1,
            ),
            "sat_025_shock_reduction_pct": round(
                100.0
                * (before_shocks["delta_sat_gt_025"] - after_shocks["delta_sat_gt_025"])
                / max(1, before_shocks["delta_sat_gt_025"]),
                1,
            ),
            "by_slot_id": by_slot_id,
            "by_slot_index": {str(k): v for k, v in by_slot_index.items()},
            "slots": slot_grades,
        }
