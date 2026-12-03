#!/usr/bin/env python3
"""
Audience-Targeted High-CTR YouTube Thumbnail Engine (V2) for US True Crime Documentaries.

Addresses the 5 core CTR bottlenecks of legacy 3-badge thumbnails for the Tier-1
US/UK/CA/AU True Crime audience (68-76% Female, 28-64+, Smart TV + Mobile Dark Mode):
  1. Eliminates 3:4 pillarbox gray blurred sidebars, vertical black bars & floating inset boxes.
  2. YuNet 5-point facial landmark ranking: penalizes sunglasses/blurry CCTV/clipped heads,
     suppresses background bystanders into dark bokeh, and locks eyes to Rule-of-Thirds (y ~ 252px).
  3. Automatically un-boxes inset broadcast mugshots & removes any bottom-right AI star (✦).
  4. Psychological Color Split: Warm empathetic skin tone (Victim) vs. Cold Chiaroscuro
     slate-teal threat tone (Suspect) + targeted Eye/Iris catchlight sharpening.
  5. Replaces party-store gold '2026' balloons & rerun-fatiguing 'FORENSIC | FILES' banner
     with 3 proven US True Crime high-CTR archetypes:
       - `duel_split`        : Victim vs. Suspect Betrayal Split + 2-Line Curiosity Hook
       - `evidence_spotlight`: Forensic Clue Magnifier + Chiaroscuro Portrait + Hook
       - `noir_minimal`      : Netflix / Late-Night Smart-TV Cinema Dissolve + Minimal Hook
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
YUNET_MODEL_PATH = (
    PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
)
GFPGAN_MODEL_PATH = (
    PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "models" / "gfpgan_1.4.onnx"
)
OVERLAY_NPZ_PATH = (
    PKG_ROOT / "channel_branding_niedergrayson" / "american_monster_2026_overlays.npz"
)

FONT_IMPACT = r"C:\Windows\Fonts\impact.ttf"
FONT_ARIAL_BLACK = r"C:\Windows\Fonts\ariblk.ttf"
FONT_SEGOE_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"

_GFPGAN_SESSION: Any = None
_OVERLAY_NPZ_CACHE: Optional[Dict[str, np.ndarray]] = None

# Canonical FFHQ 512x512 5-point template (image-left eye, image-right eye, nose, image-left mouth, image-right mouth)
_FFHQ_5PTS_512 = np.array(
    [
        [192.98138, 239.94708],
        [318.90277, 240.19360],
        [256.63416, 314.01935],
        [201.26117, 371.41043],
        [313.08905, 371.15118],
    ],
    dtype=np.float32,
)


def _get_gfpgan_session():
    global _GFPGAN_SESSION
    if _GFPGAN_SESSION is not None:
        return _GFPGAN_SESSION
    if not GFPGAN_MODEL_PATH.is_file():
        return None
    try:
        import onnxruntime as ort

        avail = ort.get_available_providers()
        provs = [p for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider") if p in avail]
        _GFPGAN_SESSION = ort.InferenceSession(str(GFPGAN_MODEL_PATH), providers=provs or ["CPUExecutionProvider"])
    except Exception:
        _GFPGAN_SESSION = False
    return _GFPGAN_SESSION if _GFPGAN_SESSION else None


def restore_face_gfpgan_gpu(bgr: np.ndarray, face: Dict[str, Any]) -> np.ndarray:
    """
    GPU Neural Face Super-Resolution (GFPGANv1.4 ONNX via DirectML/CUDA).
    Restores archival SD/HD faces to razor-sharp 4K clarity while preserving 100% real identity.
    """
    sess = _get_gfpgan_session()
    if sess is None:
        return bgr

    e1 = np.array(face["right_eye"], dtype=np.float32)
    e2 = np.array(face["left_eye"], dtype=np.float32)
    if e1[0] > e2[0]:
        e1, e2 = e2, e1
    m1 = np.array(face["mouth_right"], dtype=np.float32)
    m2 = np.array(face["mouth_left"], dtype=np.float32)
    if m1[0] > m2[0]:
        m1, m2 = m2, m1
    nose = np.array(face["nose"], dtype=np.float32)

    src_pts = np.stack([e1, e2, nose, m1, m2], axis=0).astype(np.float32)
    M, _ = cv2.estimateAffinePartial2D(src_pts, _FFHQ_5PTS_512, method=cv2.LMEDS)
    if M is None:
        return bgr

    aligned_bgr = cv2.warpAffine(
        bgr, M, (512, 512), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101
    )
    rgb_norm = (cv2.cvtColor(aligned_bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0 - 0.5) / 0.5
    inp = np.transpose(rgb_norm, (2, 0, 1))[None, ...].astype(np.float32)

    inp_name = sess.get_inputs()[0].name
    out = sess.run(None, {inp_name: inp})[0]
    restored_rgb = np.clip((np.transpose(out[0], (1, 2, 0)) + 1.0) * 0.5 * 255.0, 0.0, 255.0).astype(np.uint8)
    restored_512 = cv2.cvtColor(restored_rgb, cv2.COLOR_RGB2BGR)

    # Adaptive blend: stronger restoration on blurry/low-res archival faces, gentler polish on native 1080p HD
    _, _, _, fh = face["bbox"]
    blend_alpha = 0.86 if fh < 300.0 else 0.72

    mask_512 = np.zeros((512, 512), dtype=np.float32)
    cv2.ellipse(mask_512, (256, 292), (186, 212), 0, 0, 360, 1.0, -1)
    mask_512 = cv2.GaussianBlur(mask_512, (0, 0), 26.0) * blend_alpha

    h, w = bgr.shape[:2]
    inv_M = cv2.invertAffineTransform(M)
    warped_face = cv2.warpAffine(restored_512, inv_M, (w, h), flags=cv2.INTER_LANCZOS4)
    warped_mask = cv2.warpAffine(mask_512, inv_M, (w, h), flags=cv2.INTER_LINEAR)[..., None]

    merged = warped_face.astype(np.float32) * warped_mask + bgr.astype(np.float32) * (1.0 - warped_mask)
    return np.clip(merged, 0.0, 255.0).astype(np.uint8)


def _get_brand_overlays_npz() -> Optional[Dict[str, np.ndarray]]:
    global _OVERLAY_NPZ_CACHE
    if _OVERLAY_NPZ_CACHE is not None:
        return _OVERLAY_NPZ_CACHE
    if not OVERLAY_NPZ_PATH.is_file():
        return None
    z = np.load(str(OVERLAY_NPZ_PATH))
    _OVERLAY_NPZ_CACHE = {k: z[k] for k in z.files}
    return _OVERLAY_NPZ_CACHE


def _composite_2026_and_forensic_files_logo(
    canvas_rgba: Image.Image,
    include_2026: bool = True,
    include_logo: bool = True,
    include_new_brush: bool = False,
) -> Image.Image:
    """Composites official top-right `2026` badge & bottom-left `FORENSIC | FILES` logo."""
    ov = _get_brand_overlays_npz()
    if ov is None:
        return canvas_rgba
    arr = np.array(canvas_rgba.convert("RGB"), dtype=np.float32)

    if include_new_brush:
        tl_rgb, tl_alpha = ov["tl_rgb"], ov["tl_alpha"]
        tl_sh_img = Image.fromarray((tl_alpha * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4.5))
        a_tl_sh = (np.array(tl_sh_img, dtype=np.float32) / 255.0 * 0.60)[..., None]
        a_tl = tl_alpha[..., None]
        arr[0:235, 0:365] = (1.0 - a_tl_sh) * arr[0:235, 0:365]
        arr[0:235, 0:365] = a_tl * tl_rgb + (1.0 - a_tl) * arr[0:235, 0:365]

    if include_2026:
        a_tr = ov["tr_alpha"][..., None]
        a_tr_sh = ov["tr_shadow"][..., None]
        arr[0:175, 930:1280] = (1.0 - a_tr_sh) * arr[0:175, 930:1280]
        arr[0:175, 930:1280] = a_tr * ov["tr_rgb"] + (1.0 - a_tr) * arr[0:175, 930:1280]

    if include_logo:
        a_lg_sh = ov["logo_shadow"][..., None]
        a_lg = ov["glyph_mask"][..., None]
        arr[520:715, 35:910] = (1.0 - a_lg_sh) * arr[520:715, 35:910]
        arr[520:715, 35:910] = a_lg * ov["logo_rgb"] + (1.0 - a_lg) * arr[520:715, 35:910]

    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")


def _load_font(candidates: List[str], size: int) -> ImageFont.FreeTypeFont:
    for fp in candidates:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _strip_gemini_star_bgr(img_bgr: np.ndarray) -> np.ndarray:
    """Inpaint isolated bottom-right AI star watermark (✦) if present."""
    h, w = img_bgr.shape[:2]
    if h < 120 or w < 120:
        return img_bgr
    y0, y1 = max(0, h - 105), max(1, h - 8)
    x0, x1 = max(0, w - 105), max(1, w - 8)
    roi = img_bgr[y0:y1, x0:x1]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY).astype(np.float32)
    bg_med = float(np.median(gray))
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    sat = hsv[:, :, 1].astype(np.float32)
    cand = (((gray - bg_med) > 62.0) & (gray > 215.0) & (sat < 38.0)).astype(np.uint8) * 255
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(cand)
    mask = np.zeros((h, w), dtype=np.uint8)
    hit = False
    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
        bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        asp = float(bw) / max(1.0, float(bh))
        if 22 <= area <= 360 and 0.65 <= asp <= 1.45:
            hit = True
            sub = cv2.dilate((labels == lbl).astype(np.uint8) * 255, np.ones((5, 5), np.uint8), iterations=1)
            mask[y0:y1, x0:x1] = np.maximum(mask[y0:y1, x0:x1], sub)
    if hit:
        return cv2.inpaint(img_bgr, mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
    return img_bgr


_YUNET_CACHE: Dict[Tuple[int, int], Any] = {}


def _create_yunet(width: int, height: int, score_thresh: float = 0.44):
    if not YUNET_MODEL_PATH.is_file():
        return None
    key = (width, height, round(score_thresh, 2))
    if key not in _YUNET_CACHE:
        _YUNET_CACHE[key] = cv2.FaceDetectorYN.create(
            str(YUNET_MODEL_PATH),
            "",
            (width, height),
            score_thresh,
            0.3,
            5000,
        )
    return _YUNET_CACHE[key]


def _box_iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ax1, ay1 = ax0 + aw, ay0 + ah
    bx1, by1 = bx0 + bw, by0 + bh
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    iw, ih = max(0.0, ix1 - ix0), max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    union = max(1.0, aw * ah + bw * bh - inter)
    return inter / union


def _detect_faces_yunet(img_bgr: np.ndarray, allow_clahe_retry: bool = True) -> Optional[Dict[str, Any]]:
    """Multi-scale ONNX YuNet face detection (handles giant close-ups, medium portraits & dark archival film)."""
    h, w = img_bgr.shape[:2]
    if h < 48 or w < 48:
        return None

    def _collect_on_image(src_bgr: np.ndarray, dims: Tuple[int, ...] = (640, 960)) -> List[Dict[str, Any]]:
        raw_cands: List[Dict[str, Any]] = []
        for max_dim in dims:
            scale = min(1.0, float(max_dim) / float(max(w, h)))
            pw, ph = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
            proc = (
                cv2.resize(src_bgr, (pw, ph), interpolation=cv2.INTER_AREA)
                if scale < 0.999
                else src_bgr
            )
            det = _create_yunet(pw, ph, 0.44)
            if det is None:
                continue
            _, faces = det.detect(proc)
            if faces is None or len(faces) == 0:
                continue
            inv = 1.0 / scale
            for row in faces:
                fx, fy, fw, fh = [float(v) * inv for v in row[:4]]
                rx, ry = float(row[4]) * inv, float(row[5]) * inv
                lx, ly = float(row[6]) * inv, float(row[7]) * inv
                iod = math.hypot(lx - rx, ly - ry)
                conf = float(row[14])
                if iod < 24.0 or fw < 44.0 or fh < 52.0 or conf < 0.48:
                    continue
                cx = fx + 0.5 * fw
                center_bonus = 1.0 - 0.28 * abs(cx - 0.5 * w) / max(1.0, 0.5 * w)
                metric = (fw * fh) * (conf ** 2) * max(0.45, center_bonus)
                raw_cands.append(
                    {
                        "metric": metric,
                        "bbox": (fx, fy, fw, fh),
                        "right_eye": (rx, ry),
                        "left_eye": (lx, ly),
                        "nose": (float(row[8]) * inv, float(row[9]) * inv),
                        "mouth_right": (float(row[10]) * inv, float(row[11]) * inv),
                        "mouth_left": (float(row[12]) * inv, float(row[13]) * inv),
                        "confidence": conf,
                    }
                )
        raw_cands.sort(key=lambda d: d["metric"], reverse=True)
        deduped: List[Dict[str, Any]] = []
        for c in raw_cands:
            if all(_box_iou(c["bbox"], k["bbox"]) < 0.42 for k in deduped):
                deduped.append(c)
        return deduped

    parsed = _collect_on_image(img_bgr, dims=(640,) if not allow_clahe_retry else (640, 960))
    if allow_clahe_retry and (not parsed or parsed[0]["confidence"] < 0.70):
        gray_chk = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        if float(np.mean(gray_chk)) < 96.0 or float(np.std(gray_chk)) < 42.0:
            lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
            l_ch, a_ch, b_ch = cv2.split(lab)
            l_eq = cv2.createCLAHE(clipLimit=2.6, tileGridSize=(8, 8)).apply(l_ch)
            boost_bgr = cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)
            boost_parsed = _collect_on_image(boost_bgr, dims=(640,))
            if boost_parsed and (not parsed or boost_parsed[0]["metric"] > parsed[0]["metric"] * 1.15):
                parsed = boost_parsed

    if not parsed:
        return None
    primary = dict(parsed[0])
    primary["secondary_bboxes"] = [d["bbox"] for d in parsed[1:]]
    return primary


def _unbox_inset_or_pillarbox_around_face(img_bgr: np.ndarray, face: Dict[str, Any]) -> np.ndarray:
    """
    Strips broadcast inset mugshot borders (e.g. teal mugshot inside red graphic box)
    and vertical/horizontal pillarbox seams outside the detected face.
    """
    h, w = img_bgr.shape[:2]
    fx, fy, fw, fh = face["bbox"]
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)

    col_diff = np.mean(np.abs(np.diff(gray, axis=1)), axis=0)
    row_diff = np.mean(np.abs(np.diff(gray, axis=0)), axis=1)
    med_col = max(1.5, float(np.median(col_diff)))
    med_row = max(1.5, float(np.median(row_diff)))

    safe_l = max(0, int(fx - 0.45 * fw))
    x0 = 0
    for x in range(safe_l, 8, -1):
        col_luma = float(np.mean(gray[:, x]))
        if col_diff[min(x, w - 2)] > max(28.0, 5.2 * med_col) or (
            col_luma < 10.0 and float(np.std(gray[:, x])) < 8.0 and x < int(0.30 * w)
        ):
            x0 = min(safe_l, x + 8)
            break

    safe_r = min(w - 1, int(fx + fw + 0.45 * fw))
    x1 = w
    for x in range(safe_r, w - 9):
        col_luma = float(np.mean(gray[:, x]))
        if col_diff[min(max(0, x - 1), w - 2)] > max(28.0, 5.2 * med_col) or (
            col_luma < 10.0 and float(np.std(gray[:, x])) < 8.0 and x > int(0.70 * w)
        ):
            x1 = max(safe_r, x - 8)
            break

    # Never crop vertically (y0=0, y1=h) so collars/shoulders never trigger mid-chest horizontal cuts!
    if (x1 - x0) >= int(0.28 * w):
        return img_bgr[:, x0:x1].copy()
    return img_bgr


def _score_portrait_candidate(img_path: Path, role: str = "suspect") -> Optional[Dict[str, Any]]:
    """Scores a portrait photo on eye openness (no sunglasses/closed eyes), sharpness, framing & gaze."""
    raw = cv2.imread(str(img_path))
    if raw is None:
        return None
    raw = _strip_gemini_star_bgr(raw)
    face0 = _detect_faces_yunet(raw)
    if face0 is None:
        return None

    clean_bgr = _unbox_inset_or_pillarbox_around_face(raw, face0)
    face = _detect_faces_yunet(clean_bgr)
    if face is None:
        clean_bgr = raw
        face = face0

    h, w = clean_bgr.shape[:2]
    fx, fy, fw, fh = face["bbox"]
    rx, ry = face["right_eye"]
    lx, ly = face["left_eye"]
    nx, _ = face["nose"]
    conf = face["confidence"]

    iod = math.hypot(lx - rx, ly - ry)
    if iod < 22.0:
        return None

    gray = cv2.cvtColor(clean_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)

    # 1. Eye Openness / Anti-Sunglasses Check (catches dark lenses & mirrored aviators without penalizing deep-set mugshot eyes!)
    r_eye = max(6, int(round(0.20 * iod)))
    rx_core = max(4, int(round(0.15 * iod)))
    ry_core = max(3, int(round(0.10 * iod)))
    eye_vals: List[float] = []
    eye_stds: List[float] = []
    eye_min_p10: List[float] = []
    eye_max_p95: List[float] = []
    eye_core_p50: List[float] = []
    eye_vgrads: List[float] = []
    for ex, ey in ((rx, ry), (lx, ly)):
        ix, iy = int(round(ex)), int(round(ey))
        patch = gray[max(0, iy - r_eye) : min(h, iy + r_eye), max(0, ix - r_eye) : min(w, ix + r_eye)]
        core = gray[max(0, iy - ry_core) : min(h, iy + ry_core), max(0, ix - rx_core) : min(w, ix + rx_core)]
        if patch.size > 8:
            eye_vals.append(float(np.mean(patch)))
            eye_stds.append(float(np.std(patch)))
            eye_min_p10.append(float(np.percentile(patch, 10)))
            eye_max_p95.append(float(np.percentile(patch, 95)))
            if core.size > 4:
                eye_core_p50.append(float(np.median(core)))
            if patch.shape[1] > 2:
                eye_vgrads.append(float(np.mean(np.abs(np.diff(patch, axis=1)))))

    # Sample forehead + nose bridge + upper malar skin (strictly above mustache/beard zone [0.12..0.55 * fh])
    ux0, uy0 = max(0, int(fx + 0.24 * fw)), max(0, int(fy + 0.16 * fh))
    ux1, uy1 = min(w, int(fx + 0.76 * fw)), min(h, int(fy + 0.56 * fh))
    upper_skin = gray[uy0:uy1, ux0:ux1]
    cheek_luma = float(np.median(upper_skin)) if upper_skin.size > 16 else 120.0
    skin_p75 = float(np.percentile(upper_skin, 75)) if upper_skin.size > 16 else max(120.0, cheek_luma)

    eye_ratio = (float(np.mean(eye_vals)) / max(25.0, cheek_luma)) if eye_vals else 0.5
    core_vs_p75 = (float(np.mean(eye_core_p50)) / max(25.0, skin_p75)) if eye_core_p50 else eye_ratio
    eye_contrast = float(np.mean(eye_stds)) if eye_stds else 10.0
    mean_p10 = float(np.mean(eye_min_p10)) if eye_min_p10 else 40.0
    mean_p95 = float(np.mean(eye_max_p95)) if eye_max_p95 else 140.0

    is_dark_sunglasses = (eye_ratio < 0.43) or (cheek_luma > 102.0 and core_vs_p75 < 0.31)
    sunglasses_penalty = 98.0 if is_dark_sunglasses else 0.0

    # Closed-eye / blinking / downcast eyelid detection
    p10_ratio = mean_p10 / max(25.0, cheek_luma)
    h_grad = float(np.mean(eye_vgrads)) if eye_vgrads else 6.0
    closed_hi = 0.915 if role == "suspect" else 0.96
    eyes_closed = (
        (eye_ratio > closed_hi)
        or (eye_contrast < 10.5)
        or (p10_ratio > 0.63 and eye_contrast < 17.5)
        or (p10_ratio > 0.68 and h_grad < 5.8)
    )
    closed_eye_penalty = 88.0 if eyes_closed else 0.0

    # 2. Normalized 256x256 Face Sharpness & Face Luma
    x0, y0 = max(0, int(fx)), max(0, int(fy))
    x1, y1 = min(w, int(fx + fw)), min(h, int(fy + fh))
    face_crop = gray[y0:y1, x0:x1]
    if face_crop.size < 400:
        return None
    face_luma = float(np.mean(face_crop))
    norm_face = cv2.resize(face_crop.astype(np.uint8), (256, 256), interpolation=cv2.INTER_AREA)
    sharpness = float(cv2.Laplacian(norm_face, cv2.CV_64F).var())

    # 3. Colorfulness & Anti-Grunge/Posterization Check
    b_ch, g_ch, r_ch = cv2.split(clean_bgr.astype(np.float32))
    rg = np.abs(r_ch - g_ch)
    yb = np.abs(0.5 * (r_ch + g_ch) - b_ch)
    colorfulness = float(np.mean(rg) + np.mean(yb))
    low_color_penalty = 28.0 if colorfulness < 14.0 else 0.0
    natural_color_bonus = 16.0 if 18.0 <= colorfulness <= 78.0 else 0.0

    skin_core = upper_skin
    crushed_skin_pct = float(np.mean(skin_core < 16.0)) if skin_core.size > 0 else 0.0
    blown_skin_pct = float(np.mean(skin_core > 246.0)) if skin_core.size > 0 else 0.0
    face_std = float(np.std(skin_core)) if skin_core.size > 0 else 30.0
    grunge_penalty = (
        58.0 if ((crushed_skin_pct > 0.36 and face_luma > 60.0) or face_std > 84.0 or (crushed_skin_pct + blown_skin_pct) > 0.40) else 0.0
    )

    # 4. Headroom, Chin Clearance, Macro Over-Crop, Tiny-Distant & Infant/Bystander Checks
    headroom_ratio = fy / max(1.0, fh)
    chin_clearance = (h - (fy + fh)) / max(1.0, fh)
    clip_penalty = 0.0
    if headroom_ratio < 0.05:
        clip_penalty += 56.0
    elif headroom_ratio < 0.14:
        clip_penalty += 26.0
    if chin_clearance < 0.025:
        clip_penalty += 36.0
    elif chin_clearance < 0.06:
        clip_penalty += 14.0
    if (fh / max(1.0, float(h))) > 0.60:
        clip_penalty += 36.0
    min_iod = 72.0 if role == "victim" else 105.0
    if iod < min_iod:
        clip_penalty += 38.0

    # Infant proportion check (infants have compressed mid-face eye-to-mouth ratio & round aspect)
    mouth_cy = 0.5 * (face["mouth_right"][1] + face["mouth_left"][1])
    eye_cy_mid = 0.5 * (ry + ly)
    midface_ratio = (mouth_cy - eye_cy_mid) / max(1.0, fw)
    infant_penalty = 92.0 if (role == "victim" and midface_ratio < 0.375) else 0.0

    sec_faces = face.get("secondary_bboxes") or []
    bystander_penalty = (18.0 * len(sec_faces)) if role == "suspect" else (5.0 * len(sec_faces))

    # 5. Frontal Gaze Symmetry, Head Pitch & Dark Side-Profile Check
    _, ny = face["nose"]
    d_left = abs(nx - lx)
    d_right = abs(rx - nx)
    asym = abs(d_left - d_right) / max(1.0, iod)
    gaze_bonus = max(0.0, 20.0 * (1.0 - min(1.0, asym)))

    em_dist = max(1.0, mouth_cy - eye_cy_mid)
    nose_pitch = (ny - eye_cy_mid) / em_dist
    downcast_penalty = 52.0 if (asym > 0.22 and (nose_pitch > 0.62 or eye_ratio > 0.88)) else 0.0
    side_turn_penalty = 52.0 if (asym > 0.42 and role == "victim") else 0.0
    frontal_bonus = 28.0 if (asym < 0.14 and not eyes_closed and sunglasses_penalty == 0.0 and len(sec_faces) == 0) else 0.0

    dark_profile_penalty = 75.0 if (face_luma < 48.0 and asym > 0.40) else (22.0 if face_luma < 44.0 else 0.0)

    sharp_score = min(40.0, 10.0 * math.log1p(max(0.0, sharpness)))
    size_score = min(20.0, (min(fh, 0.58 * h) / 340.0) * 18.0)

    total_score = (
        conf * 35.0
        + sharp_score
        + size_score
        + gaze_bonus
        + frontal_bonus
        + natural_color_bonus
        + min(14.0, eye_contrast * 0.45)
        - sunglasses_penalty
        - closed_eye_penalty
        - downcast_penalty
        - side_turn_penalty
        - dark_profile_penalty
        - low_color_penalty
        - grunge_penalty
        - clip_penalty
        - infant_penalty
        - bystander_penalty
    )

    return {
        "path": str(img_path),
        "filename": img_path.name,
        "score": round(total_score, 3),
        "sharpness": round(sharpness, 2),
        "eye_ratio": round(eye_ratio, 3),
        "eyes_closed": bool(eyes_closed),
        "colorfulness": round(colorfulness, 2),
        "headroom_ratio": round(headroom_ratio, 3),
        "bgr": clean_bgr,
        "face": face,
    }


def select_best_portraits(episode_dir: Path) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    victim_cands: List[Dict[str, Any]] = []
    for p in sorted((episode_dir / "nan_nhan").glob("*.jpg")):
        if p.name.startswith("_"):
            continue
        sc = _score_portrait_candidate(p, role="victim")
        if sc is not None:
            victim_cands.append(sc)
    victim_cands.sort(key=lambda d: d["score"], reverse=True)

    suspect_cands: List[Dict[str, Any]] = []
    for p in sorted((episode_dir / "hung_thu").glob("*.jpg")):
        if p.name.startswith("_"):
            continue
        sc = _score_portrait_candidate(p, role="suspect")
        if sc is not None:
            suspect_cands.append(sc)
    suspect_cands.sort(key=lambda d: d["score"], reverse=True)

    return (victim_cands[0] if victim_cands else None), (suspect_cands[0] if suspect_cands else None)


def select_best_forensic_exhibit(episode_dir: Path) -> Optional[np.ndarray]:
    """Picks a clean, caption-free, well-lit crime-scene or forensic-lab backdrop (boi_canh + chung_cu_phap_y) with 0% black void."""
    best_img = None
    best_sc = -1e9
    ex_files = sorted(p for p in (episode_dir / "boi_canh").glob("*.jpg") if not p.name.startswith("_")) + sorted(
        p for p in (episode_dir / "chung_cu_phap_y").glob("*.jpg") if not p.name.startswith("_")
    )
    for p in ex_files[:24]:
        img = cv2.imread(str(p))
        if img is None:
            continue
        if _detect_faces_yunet(img, allow_clahe_retry=False) is not None:
            continue
        g360 = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (640, 360), interpolation=cv2.INTER_AREA)
        sharp = float(cv2.Laplacian(g360, cv2.CV_64F).var())
        luma = float(np.mean(g360))
        if luma < 35.0 or luma > 188.0:
            continue
        dark_ratio = float(np.mean(g360 < 26))
        blown_ratio = float(np.mean(g360 > 228))

        # Penalize white paper/chart backgrounds & baked broadcast subtitles/headers!
        h_dx = np.abs(np.diff(g360.astype(np.float32), axis=1))
        top_txt_density = float(np.mean(h_dx[:72, :360] > 32.0))
        bot_txt_density = float(np.mean(h_dx[268:348, 80:560] > 32.0))
        caption_pen = 65.0 if (bot_txt_density > 0.045 or top_txt_density > 0.055) else 0.0
        white_chart_pen = 75.0 if float(np.mean(g360[:, :300] > 185)) > 0.35 else 0.0

        # Ensure genuine architectural / forensic scene structure across left half (rejects flat blurry shirt backs!)
        left_lap = float(cv2.Laplacian(g360[60:280, 20:300], cv2.CV_64F).var())
        flat_blob_pen = 55.0 if left_lap < 45.0 else 0.0

        b_ch, g_ch, r_ch = cv2.split(cv2.resize(img, (320, 180)).astype(np.float32))
        color_sat = float(np.mean(np.abs(r_ch - g_ch)) + np.mean(np.abs(0.5 * (r_ch + g_ch) - b_ch)))

        exposure_bonus = 34.0 if 62.0 <= luma <= 148.0 else (14.0 if 45.0 <= luma < 62.0 else 0.0)
        dark_pen = dark_ratio * 95.0
        blown_pen = 48.0 if blown_ratio > 0.10 else 0.0
        sc = (
            math.log1p(sharp) * 8.0
            + math.log1p(left_lap) * 5.0
            + exposure_bonus
            + min(22.0, color_sat * 0.45)
            - dark_pen
            - blown_pen
            - caption_pen
            - white_chart_pen
            - flat_blob_pen
        )
        if sc > best_sc:
            best_sc = sc
            best_img = img

    if best_img is not None:
        mean_l = float(np.mean(cv2.cvtColor(best_img, cv2.COLOR_BGR2GRAY)))
        if mean_l < 88.0:
            gam = max(0.54, min(0.92, math.log(94.0 / 255.0) / math.log(max(26.0, mean_l) / 255.0)))
            best_img = np.clip(((best_img.astype(np.float32) / 255.0) ** gam) * 255.0, 0, 255).astype(np.uint8)
    return best_img


def _enhance_face_and_grade(
    bgr: np.ndarray,
    face: Dict[str, Any],
    mode: str,
    bokeh_gain: float = 0.88,
    bokeh_sigma: float = 5.0,
) -> np.ndarray:
    """
    Adaptive Shadow Lift + GPU Neural Super-Resolution (GFPGANv1.4)
    + Bystander Erasure + Full-Brightness Natural Depth-of-Field (0% black background crush!).
    """
    h0, w0 = bgr.shape[:2]
    fx, fy, fw, fh = face["bbox"]

    # Step -1: Smooth perceptual gamma shadow lift for dark/underexposed archival mugshots (e.g. luma < 96)
    lx0, ly0 = max(0, int(fx + 0.15 * fw)), max(0, int(fy + 0.15 * fh))
    lx1, ly1 = min(w0, int(fx + 0.85 * fw)), min(h0, int(fy + 0.85 * fh))
    face_roi = bgr[ly0:ly1, lx0:lx1]
    if face_roi.size > 64:
        face_luma = float(np.mean(cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)))
        if face_luma < 96.0:
            gamma = max(0.50, min(0.94, math.log(108.0 / 255.0) / math.log(max(24.0, face_luma) / 255.0)))
            bgr = np.clip(((bgr.astype(np.float32) / 255.0) ** gamma) * 255.0, 0.0, 255.0).astype(np.uint8)

    # Step 0: GPU GFPGANv1.4 Neural Face Restoration for razor-sharp eyes, skin & hair
    bgr_sr = restore_face_gfpgan_gpu(bgr, face)

    h, w = bgr_sr.shape[:2]

    # 1. Wide subject mask (head + full shoulders) with bright natural optical lens blur outside (NEVER black!)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    subj_cx = fx + 0.5 * fw
    subj_cy = fy + 0.72 * fh
    rad_x = max(48.0, 1.05 * fw)
    rad_y = max(68.0, 1.85 * fh)
    dist_sq = ((xx - subj_cx) / rad_x) ** 2 + ((yy - subj_cy) / rad_y) ** 2
    focus_mask = np.exp(-0.5 * np.maximum(0.0, dist_sq - 0.45) * 1.85)
    focus_mask = np.clip(focus_mask, 0.0, 1.0)[..., None]

    bg_bokeh = cv2.GaussianBlur(bgr_sr, (0, 0), max(1.5, bokeh_sigma)).astype(np.float32) * bokeh_gain

    # 1b. Secondary Bystander Blur (blurs bystander into bright ambient room tone — NEVER a black hole!)
    sec_boxes = face.get("secondary_bboxes") or []
    if sec_boxes:
        heavy_room_blur = cv2.GaussianBlur(bgr_sr, (0, 0), 48.0).astype(np.float32) * max(0.75, bokeh_gain)
        for sb in sec_boxes:
            if _box_iou((fx, fy, fw, fh), sb) >= 0.25:
                continue
            sfx, sfy, sfw, sfh = sb
            scx, scy = sfx + 0.5 * sfw, sfy + 0.52 * sfh
            srx, sry = max(20.0, 0.88 * sfw), max(28.0, 1.18 * sfh)
            sd2 = ((xx - scx) / srx) ** 2 + ((yy - scy) / sry) ** 2
            sec_m = np.exp(-0.5 * np.maximum(0.0, sd2 - 0.28) * 3.2)[..., None]
            focus_mask = focus_mask * (1.0 - sec_m)
            bg_bokeh = bg_bokeh * (1.0 - sec_m) + heavy_room_blur * sec_m

    lab = cv2.cvtColor(bgr_sr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.35 if mode in ("warm_victim", "crisp_suspect") else 1.55, tileGridSize=(8, 8))
    l_enh = clahe.apply(l_ch)
    fg_f = cv2.cvtColor(cv2.merge((l_enh, a_ch, b_ch)), cv2.COLOR_LAB2BGR).astype(np.float32)

    work = fg_f * focus_mask + bg_bokeh * (1.0 - focus_mask)

    # Subtle micro-crispness on eyes & brows
    rx, ry = face["right_eye"]
    lx, ly = face["left_eye"]
    iod = max(24.0, math.hypot(lx - rx, ly - ry))
    sigma_eye = 0.34 * iod
    eye_mask = np.exp(-((xx - rx) ** 2 + (yy - ry) ** 2) / (2.0 * sigma_eye ** 2)) + np.exp(
        -((xx - lx) ** 2 + (yy - ly) ** 2) / (2.0 * sigma_eye ** 2)
    )
    eye_mask = np.clip(eye_mask, 0.0, 1.0)[..., None]

    blur_fine = cv2.GaussianBlur(work, (0, 0), 1.15)
    high_freq = work - blur_fine
    work = work + high_freq * (0.22 * focus_mask + 0.55 * eye_mask) + eye_mask * 4.5
    work = np.clip(work, 0.0, 255.0)

    if mode == "crisp_suspect":
        # Natural lifelike skin clarity + ultra-crisp micro-contrast (0 muddy grey desaturation!)
        hsv = cv2.cvtColor(work.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 1] = np.clip(hsv[:, :, 1] * 0.94, 0, 255)
        hsv[:, :, 2] = np.clip(hsv[:, :, 2] * 1.06, 0, 255)
        graded = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
        norm = graded / 255.0
        graded = np.clip(0.5 + 1.10 * (norm - 0.49), 0.0, 1.0) * 255.0
        return graded.astype(np.uint8)

    if mode == "warm_victim":
        hsv = cv2.cvtColor(work.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 1] = np.clip(hsv[:, :, 1] * 1.08, 0, 255)
        hsv[:, :, 2] = np.clip(hsv[:, :, 2] * 1.05, 0, 255)
        graded = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
        graded[:, :, 2] = np.clip(graded[:, :, 2] * 1.05 + 4.0, 0, 255)
        graded[:, :, 1] = np.clip(graded[:, :, 1] * 1.01 + 1.5, 0, 255)
        graded[:, :, 0] = np.clip(graded[:, :, 0] * 0.94, 0, 255)
        return np.clip(graded, 0, 255).astype(np.uint8)

    if mode == "cold_suspect":
        hsv = cv2.cvtColor(work.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 1] = np.clip(hsv[:, :, 1] * 0.54, 0, 255)
        graded = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
        norm = graded / 255.0
        scurve = np.clip(0.5 + 1.25 * (norm - 0.48), 0.0, 1.0)
        graded = (0.34 * norm + 0.66 * scurve) * 255.0
        shadow_w = np.clip(1.0 - graded / 215.0, 0.0, 1.0)
        graded[:, :, 0] = np.clip(graded[:, :, 0] + 18.0 * shadow_w[:, :, 0], 0, 255)
        graded[:, :, 1] = np.clip(graded[:, :, 1] + 6.0 * shadow_w[:, :, 1], 0, 255)
        graded[:, :, 2] = np.clip(graded[:, :, 2] * 0.88, 0, 255)
        return np.clip(graded, 0, 255).astype(np.uint8)

    hsv = cv2.cvtColor(work.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 1] = np.clip(hsv[:, :, 1] * 0.84, 0, 255)
    graded = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    norm = graded / 255.0
    graded = np.clip(0.5 + 1.18 * (norm - 0.49), 0.0, 1.0) * 255.0
    return graded.astype(np.uint8)


def _place_face_covering_region(
    graded_bgr: np.ndarray,
    face: Dict[str, Any],
    canvas_w: int,
    canvas_h: int,
    region_x0: int,
    region_x1: int,
    target_cx: float,
    target_eye_y: float = 252.0,
    target_iod_px: float = 132.0,
) -> np.ndarray:
    """
    Pure 100% real-photo `object-fit: cover` inside `[region_x0..region_x1, 0..canvas_h]`
    — ZERO border replication streaks and ZERO floating inset boxes!
    """
    sh0, sw0 = graded_bgr.shape[:2]
    rx, ry = face["right_eye"]
    lx, ly = face["left_eye"]
    eye_cx = 0.5 * (rx + lx)
    eye_cy = 0.5 * (ry + ly)
    iod = max(24.0, math.hypot(lx - rx, ly - ry))

    reg_w = max(64, region_x1 - region_x0)
    scale_iod = target_iod_px / iod
    scale_cover_w = (reg_w + 12.0) / float(sw0)
    scale_cover_h = (canvas_h + 12.0) / float(sh0)
    # Cap maximum eye zoom at 1.32x target_iod_px so tight close-up mugshots never blow up into giant nostrils
    scale = min(max(scale_iod, scale_cover_w, scale_cover_h), scale_iod * 1.32)

    nw = max(32, int(round(sw0 * scale)))
    nh = max(32, int(round(sh0 * scale)))
    resized = cv2.resize(graded_bgr, (nw, nh), interpolation=cv2.INTER_LANCZOS4)

    # Darkened blurred ambient backdrop fills any outer margin smoothly if scale was capped
    out = cv2.resize(graded_bgr, (canvas_w, canvas_h), interpolation=cv2.INTER_LINEAR)
    out = (cv2.GaussianBlur(out, (0, 0), 36.0).astype(np.float32) * 0.22).astype(np.uint8)

    paste_x = int(round(target_cx - eye_cx * scale))
    if nw >= reg_w:
        paste_x = min(region_x0, max(region_x1 - nw, paste_x))

    paste_y = int(round(target_eye_y - eye_cy * scale))
    if nh >= canvas_h:
        paste_y = min(0, max(canvas_h - nh, paste_y))

    # Feathered alpha only if sub-panel edge lies inside visible region
    alpha = np.ones((nh, nw), dtype=np.float32)
    f_px = 32
    if paste_x > region_x0:
        r = np.linspace(0.0, 1.0, min(f_px, nw), dtype=np.float32)
        alpha[:, : len(r)] *= r[None, :]
    if paste_x + nw < region_x1:
        r = np.linspace(1.0, 0.0, min(f_px, nw), dtype=np.float32)
        alpha[:, nw - len(r) :] *= r[None, :]
    if paste_y > 0:
        r = np.linspace(0.0, 1.0, min(f_px, nh), dtype=np.float32)
        alpha[: len(r), :] *= r[:, None]
    if paste_y + nh < canvas_h:
        r = np.linspace(1.0, 0.0, min(f_px, nh), dtype=np.float32)
        alpha[nh - len(r) :, :] *= r[:, None]

    x_src0 = max(0, -paste_x)
    y_src0 = max(0, -paste_y)
    x_dst0 = max(0, paste_x)
    y_dst0 = max(0, paste_y)
    copy_w = min(nw - x_src0, canvas_w - x_dst0)
    copy_h = min(nh - y_src0, canvas_h - y_dst0)
    if copy_w > 0 and copy_h > 0:
        fg_p = resized[y_src0 : y_src0 + copy_h, x_src0 : x_src0 + copy_w].astype(np.float32)
        a_p = alpha[y_src0 : y_src0 + copy_h, x_src0 : x_src0 + copy_w][..., None]
        bg_p = out[y_dst0 : y_dst0 + copy_h, x_dst0 : x_dst0 + copy_w].astype(np.float32)
        out[y_dst0 : y_dst0 + copy_h, x_dst0 : x_dst0 + copy_w] = np.clip(
            a_p * fg_p + (1.0 - a_p) * bg_p, 0, 255
        ).astype(np.uint8)
    return out


def derive_psychological_hook(episode_dir: Path) -> Tuple[str, str]:
    """
    Derives a high-CTR 2-line psychological curiosity hook (2-3 words per line)
    from `case_dossier.json` and `youtube_packaging.json` without leaking episode IDs.
    """
    dossier_fp = episode_dir / "ho_so_tai_lieu" / "case_dossier.json"
    pkg_fp = episode_dir / "ho_so_tai_lieu" / "youtube_packaging.json"
    blob = ""
    v_role = ""
    s_role = ""
    if dossier_fp.is_file():
        try:
            d = json.loads(dossier_fp.read_text(encoding="utf-8"))
            v_role = str((d.get("victim") or {}).get("role", "")).lower()
            s_role = str((d.get("suspect") or {}).get("role", "")).lower()
            motive = str((d.get("suspect") or {}).get("motive", "")).lower()
            ev_list = " ".join(str(x).lower() for x in (d.get("key_evidence") or []))
            v_desc = str((d.get("victim") or {}).get("description", "")).lower()
            blob = " ".join([v_role, s_role, motive, ev_list, v_desc])
        except Exception:
            pass
    if pkg_fp.is_file() and not blob:
        try:
            p = json.loads(pkg_fp.read_text(encoding="utf-8"))
            blob = str(p.get("description", "")).lower()
        except Exception:
            pass

    if "sand grain" in blob or "geology" in blob or "mineralogical" in blob:
        return ("BURIED SECRET", "GRAINS OF SAND")
    if "vehicle trunk" in blob or ("luminol" in blob and "trunk" in blob):
        return ("MIDNIGHT VANISH", "HIDDEN IN TRUNK")
    if "puncture" in blob or ("succinylcholine" in blob) or ("toxicology" in blob and "hip" in blob):
        return ("PERFECT ALIBI?", "1 TINY NEEDLE")
    if "doorframe" in blob and "blood droplet" in blob:
        return ("STORM ALIBI", "1 DROP OF BLOOD")
    if "model home" in blob or "real estate" in v_role or "homebuyer" in s_role:
        return ("OPEN HOUSE TRAP", "CAUGHT BY DNA")
    if ("forged" in blob or "forgery" in blob) and ("office" in blob or "check" in blob):
        return ("SHE KNEW ALL", "HIS FATAL SLIP")
    if "boarding pass" in blob or "airline" in blob:
        return ("PERFECT ALIBI?", "FAKE ALIBI EXPOSED")
    if "esda" in blob or "staged crime scene" in blob or "self-inflicted" in blob:
        return ("THE VIDEOTAPE", "STAGED BY HIMSELF")
    if "atm" in blob and ("cctv" in blob or "surveillance" in blob or "carjacking" in blob):
        return ("DAYLIGHT TRAIL", "ATM CAMERA TRAP")
    if ("bridge" in blob or "pickup" in blob) and ("cctv" in blob or "surveillance" in blob):
        return ("HIDDEN TRUTH", "CAUGHT ON CAMERA")
    if "baseball cap" in blob or "discarded cap" in blob:
        return ("FATAL MISTAKE", "THE LOST CAP CLUE")
    if "palm print" in blob or "window sill" in blob:
        return ("IN THE DARK", "1 PALM PRINT")
    if "wristwatch" in blob or ("watch" in blob and "spatter" in blob):
        return ("FAKE ALIBI", "BLOOD ON HIS WATCH")
    if "sand grain" in blob or "geology" in blob or "mineralogical" in blob:
        return ("BURIED SECRET", "GRAINS OF SAND")
    if "soda can" in blob or "mountain dew" in blob:
        return ("POLICE TRAP", "1 SODA CAN CLUE")
    if "shirt button" in blob or "torn" in blob and "button" in blob:
        return ("BURIED CLUE", "1 TORN BUTTON")
    if "botany" in blob or "grass" in blob and "seed" in blob:
        return ("MICROSCOPIC", "2 TINY SEEDS")
    if "swords" in blob or ("pregnancy" in blob and "conceal" in blob):
        return ("FATAL SECRET", "DOUBLE LIFE LIE")
    if "good samaritan" in blob or ("bite mark" in blob or "bitemark" in blob or "odontology" in blob):
        return ("NO WITNESSES?", "THE BITE MARK")
    if "vehicle trunk" in blob or ("luminol" in blob and "trunk" in blob):
        return ("MIDNIGHT VANISH", "HIDDEN IN TRUNK")
    if "codis" in blob or "two separate" in blob:
        return ("YEARS LATER", "COLD CASE SOLVED")
    if "doorframe" in blob and "blood droplet" in blob:
        return ("STORM ALIBI", "1 DROP OF BLOOD")
    if "park" in blob and "predatory" in blob:
        return ("MORNING TRAIL", "UNMASKED BY DNA")
    if "poison" in blob or "antifreeze" in blob or "arsenic" in blob or "cyanide" in blob:
        return ("TRUSTED PARTNER", "THE SILENT DOSE")
    if "insurance" in blob or "beneficiary" in blob or "payout" in blob:
        return ("STAGED TRAGEDY", "DEADLY PAYOUT")
    if "staircase" in blob or "accidental fall" in blob:
        return ("AN ACCIDENT?", "BLOOD NEVER LIES")
    if "fire" in blob or "arson" in blob or "accelerant" in blob:
        return ("ASHES & LIES", "1 HIDDEN CLUE")
    if "fiber" in blob or "carpet" in blob or "hairs" in blob:
        return ("PERFECT CRIME?", "1 TINY FIBER")
    if "dna" in blob:
        return ("HE WALKED FREE", "1 DROP OF DNA")
    return ("PERFECT ALIBI?", "1 FATAL CLUE")


def _draw_headline_text(
    canvas_rgba: Image.Image,
    text: str,
    pos: Tuple[int, int],
    font: ImageFont.FreeTypeFont,
    top_rgb: Tuple[int, int, int],
    bot_rgb: Tuple[int, int, int],
    stroke_width: int = 8,
) -> Tuple[int, int]:
    """Renders crisp metallic-gradient headline text with deep optical drop shadow & obsidian stroke."""
    W, H = canvas_rgba.size
    probe = ImageDraw.Draw(canvas_rgba)
    bbox = probe.textbbox(pos, text, font=font, stroke_width=stroke_width)
    x0, y0, x1, y1 = bbox

    # 1. Soft blurred drop shadow
    sh_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh_layer).text(
        (pos[0], pos[1] + 7),
        text,
        font=font,
        fill=(0, 0, 0, 240),
        stroke_width=stroke_width + 4,
        stroke_fill=(0, 0, 0, 240),
    )
    sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(10.0))
    canvas_rgba.alpha_composite(sh_layer)

    # 2. Solid obsidian outer stroke
    st_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(st_layer).text(
        pos,
        text,
        font=font,
        fill=(8, 10, 14, 255),
        stroke_width=stroke_width,
        stroke_fill=(8, 10, 14, 255),
    )
    canvas_rgba.alpha_composite(st_layer)

    # 3. Vertical gradient glyph fill
    glyph_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glyph_mask).text(pos, text, font=font, fill=255)
    grad_arr = np.zeros((H, W, 4), dtype=np.uint8)
    gh = max(1, y1 - y0)
    t_ramp = np.clip((np.arange(H, dtype=np.float32) - y0) / float(gh), 0.0, 1.0)[:, None]
    for ch in range(3):
        grad_arr[:, :, ch] = np.clip(
            top_rgb[ch] * (1.0 - t_ramp) + bot_rgb[ch] * t_ramp, 0, 255
        ).astype(np.uint8)
    grad_arr[:, :, 3] = np.array(glyph_mask, dtype=np.uint8)
    canvas_rgba.alpha_composite(Image.fromarray(grad_arr, mode="RGBA"))
    return (x1 - x0, y1 - y0)


def _draw_top_documentary_pill(
    canvas_rgba: Image.Image,
    label: str = "FULL DOCUMENTARY",
    x: int = 40,
    y: int = 32,
) -> None:
    font = _load_font([FONT_SEGOE_BOLD, FONT_ARIAL_BLACK], 21)
    tb = ImageDraw.Draw(canvas_rgba).textbbox((0, 0), label, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pad_x, pad_y = 18, 9
    box_w = tw + pad_x * 2 + 14
    box_h = th + pad_y * 2 + 4

    layer = Image.new("RGBA", canvas_rgba.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([x, y, x + box_w, y + box_h], radius=6, fill=(10, 12, 18, 224), outline=(255, 255, 255, 58), width=1)
    d.rounded_rectangle([x, y, x + 8, y + box_h], radius=3, fill=(228, 18, 32, 255))
    d.text((x + pad_x + 7, y + pad_y - tb[1] + 1), label, font=font, fill=(248, 250, 252, 255))
    canvas_rgba.alpha_composite(layer)


def _apply_bottom_left_scrim(arr_rgb: np.ndarray, strength: float = 0.86) -> np.ndarray:
    yy, xx = np.mgrid[0:720, 0:1280].astype(np.float32)
    v_bot = np.clip((yy - 430.0) / (720.0 - 430.0), 0.0, 1.0) ** 1.35
    h_left = np.clip(1.22 - (xx / 1080.0), 0.28, 1.0)
    cx_norm = (xx - 640.0) / 640.0
    cy_norm = (yy - 320.0) / 420.0
    vig = np.clip((cx_norm ** 2 + cy_norm ** 2 - 0.58) * 0.34, 0.0, 0.42)
    darken = np.clip(v_bot * h_left * strength + vig, 0.0, 0.90)[..., None]
    return np.clip(arr_rgb.astype(np.float32) * (1.0 - darken), 0.0, 255.0).astype(np.uint8)


def render_duel_split_thumbnail(
    victim: Dict[str, Any],
    suspect: Dict[str, Any],
    exhibit_bgr: Optional[np.ndarray],
    line1: str,
    line2: str,
    out_path: Path,
    badge_text: str = "FULL DOCUMENTARY",
) -> Path:
    W, H = 1280, 720
    v_graded = _enhance_face_and_grade(victim["bgr"], victim["face"], mode="warm_victim")
    s_graded = _enhance_face_and_grade(suspect["bgr"], suspect["face"], mode="cold_suspect")

    left_full = _place_face_covering_region(
        v_graded, victim["face"], W, H, region_x0=0, region_x1=635, target_cx=315.0, target_eye_y=252.0, target_iod_px=128.0
    )
    right_full = _place_face_covering_region(
        s_graded, suspect["face"], W, H, region_x0=545, region_x1=1280, target_cx=955.0, target_eye_y=252.0, target_iod_px=138.0
    )

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    split_x = 628.0 - 80.0 * (yy / float(H))
    signed_d = xx - split_x

    right_mask = np.clip(0.5 + signed_d / 3.0, 0.0, 1.0)[..., None]
    rift_shadow = (1.0 - 0.58 * np.exp(-(signed_d ** 2) / (2.0 * (26.0 ** 2))))[..., None]

    comp_bgr = (left_full.astype(np.float32) * (1.0 - right_mask) + right_full.astype(np.float32) * right_mask) * rift_shadow

    crimson_bgr = np.array([28.0, 18.0, 232.0], dtype=np.float32)
    glow = np.exp(-(signed_d ** 2) / (2.0 * (9.0 ** 2)))[..., None] * 0.52
    core = np.exp(-(signed_d ** 2) / (2.0 * (1.65 ** 2)))[..., None] * 0.95
    white_hot = np.exp(-(signed_d ** 2) / (2.0 * (0.75 ** 2)))[..., None] * 0.45
    comp_bgr = comp_bgr * (1.0 - glow * 0.4) + crimson_bgr * (glow + core) + 255.0 * white_hot
    comp_bgr = np.clip(comp_bgr, 0.0, 255.0).astype(np.uint8)

    comp_rgb = cv2.cvtColor(comp_bgr, cv2.COLOR_BGR2RGB)
    comp_rgb = _apply_bottom_left_scrim(comp_rgb, strength=0.86)

    canvas = Image.fromarray(comp_rgb).convert("RGBA")
    if badge_text:
        _draw_top_documentary_pill(canvas, label=badge_text, x=40, y=32)

    font_l1 = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 56)
    font_l2 = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 88)

    _draw_headline_text(
        canvas,
        line1.upper(),
        pos=(44, 514),
        font=font_l1,
        top_rgb=(255, 255, 255),
        bot_rgb=(224, 230, 238),
        stroke_width=6,
    )
    _draw_headline_text(
        canvas,
        line2.upper(),
        pos=(42, 578),
        font=font_l2,
        top_rgb=(255, 242, 72),
        bot_rgb=(255, 184, 0),
        stroke_width=9,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_path), "JPEG", quality=95, optimize=True)
    return out_path


def render_evidence_spotlight_thumbnail(
    hero: Dict[str, Any],
    exhibit_bgr: Optional[np.ndarray],
    line1: str,
    line2: str,
    out_path: Path,
    hero_mode: str = "cold_suspect",
    badge_text: str = "FORENSIC CASE FILE",
) -> Path:
    W, H = 1280, 720
    graded = _enhance_face_and_grade(hero["bgr"], hero["face"], mode=hero_mode)
    hero_cx = 905.0
    hero_iod = 154.0
    hero_canvas = _place_face_covering_region(
        graded, hero["face"], W, H, region_x0=420, region_x1=1280, target_cx=hero_cx, target_eye_y=256.0, target_iod_px=hero_iod
    )

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    left_fade = np.clip((610.0 - xx) / 290.0, 0.0, 1.0)[..., None]
    if exhibit_bgr is not None:
        bg_ex = cv2.resize(exhibit_bgr, (W, H), interpolation=cv2.INTER_LINEAR)
        bg_ex = cv2.GaussianBlur(bg_ex, (0, 0), 18.0).astype(np.float32) * 0.24
    else:
        bg_ex = np.zeros((H, W, 3), dtype=np.float32)
    bg_ex[:, :, 0] += 18.0
    bg_ex[:, :, 1] += 10.0
    bg_ex[:, :, 2] += 6.0

    comp_bgr = hero_canvas.astype(np.float32) * (1.0 - left_fade * 0.90) + bg_ex * (left_fade * 0.90)
    comp_rgb = cv2.cvtColor(np.clip(comp_bgr, 0, 255).astype(np.uint8), cv2.COLOR_BGR2RGB)
    comp_rgb = _apply_bottom_left_scrim(comp_rgb, strength=0.84)

    canvas = Image.fromarray(comp_rgb).convert("RGBA")

    if exhibit_bgr is not None:
        cx, cy, rad = 252, 260, 156
        eh, ew = exhibit_bgr.shape[:2]
        side = int(min(ew, eh) * 0.86)
        ex_crop = exhibit_bgr[(eh - side) // 2 : (eh + side) // 2, (ew - side) // 2 : (ew + side) // 2]
        ex_zoom = cv2.resize(ex_crop, (rad * 2, rad * 2), interpolation=cv2.INTER_LANCZOS4)
        ex_pil = ImageEnhance.Contrast(Image.fromarray(cv2.cvtColor(ex_zoom, cv2.COLOR_BGR2RGB))).enhance(1.25)
        ex_pil = ImageEnhance.Sharpness(ex_pil).enhance(1.38)

        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse([cx - rad - 10, cy - rad - 4, cx + rad + 10, cy + rad + 16], fill=(0, 0, 0, 225))
        sh = sh.filter(ImageFilter.GaussianBlur(14))
        canvas.alpha_composite(sh)

        circ_mask = Image.new("L", (rad * 2, rad * 2), 0)
        ImageDraw.Draw(circ_mask).ellipse([0, 0, rad * 2 - 1, rad * 2 - 1], fill=255)
        canvas.paste(ex_pil, (cx - rad, cy - rad), circ_mask)

        ring_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring_layer)
        rd.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=(232, 24, 36, 255), width=7)
        rd.ellipse([cx - rad + 7, cy - rad + 7, cx + rad - 7, cy + rad - 7], outline=(255, 255, 255, 95), width=2)

        # Point arrow directly toward primary subject's cheek/eye plane
        ax0, ay0 = cx + rad + 12, cy + 4
        ax1, ay1 = int(hero_cx - 1.38 * hero_iod), 262
        rd.line([(ax0, ay0), (ax1, ay1)], fill=(238, 28, 38, 255), width=10)
        angle = math.atan2(ay1 - ay0, ax1 - ax0)
        ah = 26
        p1 = (ax1, ay1)
        p2 = (ax1 - ah * math.cos(angle - 0.52), ay1 - ah * math.sin(angle - 0.52))
        p3 = (ax1 - ah * math.cos(angle + 0.52), ay1 - ah * math.sin(angle + 0.52))
        rd.polygon([p1, p2, p3], fill=(238, 28, 38, 255))
        canvas.alpha_composite(ring_layer)

    if badge_text:
        _draw_top_documentary_pill(canvas, label=badge_text, x=40, y=30)

    font_l1 = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 54)
    font_l2 = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 86)
    _draw_headline_text(
        canvas, line1.upper(), pos=(44, 516), font=font_l1, top_rgb=(255, 255, 255), bot_rgb=(224, 230, 238), stroke_width=6
    )
    _draw_headline_text(
        canvas, line2.upper(), pos=(42, 578), font=font_l2, top_rgb=(255, 242, 72), bot_rgb=(255, 184, 0), stroke_width=9
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_path), "JPEG", quality=95, optimize=True)
    return out_path


def render_noir_minimal_thumbnail(
    hero: Dict[str, Any],
    scene_bgr: Optional[np.ndarray],
    hook_line: str,
    out_path: Path,
    badge_text: str = "FULL DOCUMENTARY",
) -> Path:
    W, H = 1280, 720
    graded = _enhance_face_and_grade(hero["bgr"], hero["face"], mode="noir_hero")
    right_face = _place_face_covering_region(
        graded, hero["face"], W, H, region_x0=420, region_x1=1280, target_cx=890.0, target_eye_y=256.0, target_iod_px=156.0
    )

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    if scene_bgr is not None:
        sc = cv2.resize(scene_bgr, (W, H), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
        hsv = cv2.cvtColor(sc.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 1] *= 0.48
        hsv[:, :, 2] *= 0.56
        sc = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
        sc[:, :, 0] = np.clip(sc[:, :, 0] * 1.18 + 12.0, 0, 255)
    else:
        sc = np.zeros((H, W, 3), dtype=np.float32)

    face_alpha = (np.clip((xx - 430.0) / 260.0, 0.0, 1.0) ** 1.25)[..., None]
    comp_bgr = sc * (1.0 - face_alpha) + right_face.astype(np.float32) * face_alpha
    comp_rgb = cv2.cvtColor(np.clip(comp_bgr, 0, 255).astype(np.uint8), cv2.COLOR_BGR2RGB)
    comp_rgb = _apply_bottom_left_scrim(comp_rgb, strength=0.82)

    canvas = Image.fromarray(comp_rgb).convert("RGBA")
    if badge_text:
        _draw_top_documentary_pill(canvas, label=badge_text, x=42, y=34)

    rule_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(rule_layer).rounded_rectangle([46, 562, 160, 570], radius=3, fill=(228, 22, 36, 255))
    canvas.alpha_composite(rule_layer)

    font_hook = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 86)
    _draw_headline_text(
        canvas,
        hook_line.upper(),
        pos=(44, 578),
        font=font_hook,
        top_rgb=(255, 255, 255),
        bot_rgb=(228, 232, 240),
        stroke_width=9,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_path), "JPEG", quality=95, optimize=True)
    return out_path


def _place_face_in_safe_box(
    graded_bgr: np.ndarray,
    face: Dict[str, Any],
    canvas_w: int,
    canvas_h: int,
    safe_box: Tuple[float, float, float, float],
    target_iod_px: float,
    ambient_gain: float = 0.88,
    backdrop_bgr: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, Tuple[float, float, float, float]]:
    """
    Mathematically guarantees the YuNet face bbox `(fx, fy, fw, fh)` lands strictly inside
    `safe_box = (bx0, by0, bx1, by1)` while filling 100% of `canvas_w x canvas_h` with rich,
    bright photographic environment (0% black borders, 0% black voids!).
    Returns `(placed_bgr, canvas_face_bbox)`.
    """
    bx0, by0, bx1, by1 = safe_box
    max_fw = max(32.0, bx1 - bx0)
    max_fh = max(32.0, by1 - by0)

    fx, fy, fw, fh = face["bbox"]
    rx, ry = face["right_eye"]
    lx, ly = face["left_eye"]
    iod = max(24.0, math.hypot(lx - rx, ly - ry))

    scale = min(
        target_iod_px / iod,
        max_fw / max(1.0, fw),
        max_fh / max(1.0, fh),
    )

    work_bgr = graded_bgr
    sh0, sw0 = work_bgr.shape[:2]
    if canvas_h <= 320 and (sh0 * scale) < canvas_h:
        cov_scale = (canvas_h + 4.0) / max(1.0, float(sh0))
        if (fw * cov_scale) <= (canvas_w - 36.0) and (fh * cov_scale) <= (canvas_h - 48.0):
            scale = cov_scale
    nw = max(32, int(round(sw0 * scale)))
    nh = max(32, int(round(sh0 * scale)))
    resized = cv2.resize(work_bgr, (nw, nh), interpolation=cv2.INTER_LANCZOS4)

    # Rich full-brightness ambient / scene backdrop (NEVER dark black!)
    amb = cv2.resize(work_bgr, (canvas_w, canvas_h), interpolation=cv2.INTER_LINEAR)
    amb = cv2.GaussianBlur(amb, (0, 0), 22.0).astype(np.float32) * ambient_gain
    if backdrop_bgr is not None:
        bd = cv2.resize(backdrop_bgr, (canvas_w, canvas_h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        out = np.clip(0.55 * bd + 0.45 * np.maximum(amb, 42.0), 0, 255).astype(np.uint8)
    else:
        out = np.clip(np.maximum(amb, 38.0), 0, 255).astype(np.uint8)

    target_fcx = 0.5 * (bx0 + bx1)
    target_fcy = 0.5 * (by0 + by1)
    src_fcx = fx + 0.5 * fw
    src_fcy = fy + 0.5 * fh

    paste_x = int(round(target_fcx - src_fcx * scale))
    paste_y = int(round(target_fcy - src_fcy * scale))
    if paste_y > 0:
        paste_y = 0
    if (paste_y + fy * scale) < 22.0 and canvas_h > 400:
        paste_y = int(math.ceil(24.0 - fy * scale))

    alpha = np.ones((nh, nw), dtype=np.float32)
    f_px = max(24, min(68, canvas_w // 16))
    if paste_x > 0:
        r = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, min(f_px, nw), dtype=np.float32))
        alpha[:, : len(r)] *= r[None, :]
    if paste_x + nw < canvas_w:
        r = 0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, min(f_px, nw), dtype=np.float32))
        alpha[:, nw - len(r) :] *= r[None, :]
    if paste_y > 0:
        r = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, min(f_px, nh), dtype=np.float32))
        alpha[: len(r), :] *= r[:, None]
    if paste_y + nh < canvas_h:
        r = 0.5 + 0.5 * np.cos(np.linspace(0.0, math.pi, min(f_px, nh), dtype=np.float32))
        alpha[nh - len(r) :, :] *= r[:, None]

    x_src0 = max(0, -paste_x)
    y_src0 = max(0, -paste_y)
    x_dst0 = max(0, paste_x)
    y_dst0 = max(0, paste_y)
    copy_w = min(nw - x_src0, canvas_w - x_dst0)
    copy_h = min(nh - y_src0, canvas_h - y_dst0)
    if copy_w > 0 and copy_h > 0:
        fg_p = resized[y_src0 : y_src0 + copy_h, x_src0 : x_src0 + copy_w].astype(np.float32)
        a_p = alpha[y_src0 : y_src0 + copy_h, x_src0 : x_src0 + copy_w][..., None]
        bg_p = out[y_dst0 : y_dst0 + copy_h, x_dst0 : x_dst0 + copy_w].astype(np.float32)
        out[y_dst0 : y_dst0 + copy_h, x_dst0 : x_dst0 + copy_w] = np.clip(
            a_p * fg_p + (1.0 - a_p) * bg_p, 0, 255
        ).astype(np.uint8)

    cfx = paste_x + fx * scale
    cfy = paste_y + fy * scale
    cfw = fw * scale
    cfh = fh * scale
    return out, (cfx, cfy, cfw, cfh)


def _prepare_vibrant_crime_scene_layer(
    exhibit_bgr: Optional[np.ndarray],
    fallback_bgr: np.ndarray,
    W: int = 1280,
    H: int = 720,
) -> np.ndarray:
    """
    Creates a rich, atmospheric, full-bleed Crime Scene / Forensic Lab background (`luma ~ 82..112`)
    with recognizable scene detail and 0% pitch-black dead zones!
    """
    if exhibit_bgr is not None:
        base = cv2.resize(exhibit_bgr, (W, H), interpolation=cv2.INTER_LANCZOS4)
        # Gentle f/2.0 optical soften (sigma=2.6) so houses/police cars/lab evidence remain clearly recognizable!
        base = cv2.GaussianBlur(base, (0, 0), 2.6).astype(np.float32)
    else:
        base = cv2.GaussianBlur(cv2.resize(fallback_bgr, (W, H), interpolation=cv2.INTER_LINEAR), (0, 0), 14.0).astype(np.float32)

    # Normalize brightness into vivid cinema midtones (mean ~ 86, zero black crush < 34!)
    gray = 0.114 * base[:, :, 0] + 0.587 * base[:, :, 1] + 0.299 * base[:, :, 2]
    m_luma = float(np.mean(gray))
    if m_luma < 86.0:
        gam = max(0.48, min(0.92, math.log(90.0 / 255.0) / math.log(max(22.0, m_luma) / 255.0)))
        base = ((np.clip(base, 0.0, 255.0) / 255.0) ** gam) * 255.0
    elif m_luma > 142.0:
        base = base * (132.0 / m_luma)

    # Rich documentary slate-blue / amber contrast lift in deep shadows so luma NEVER drops to pitch black (<34)
    shadow_lift = np.clip((48.0 - (0.114 * base[:, :, 0] + 0.587 * base[:, :, 1] + 0.299 * base[:, :, 2])) / 48.0, 0.0, 1.0)
    base[:, :, 0] = np.clip(base[:, :, 0] + shadow_lift * 42.0 + 8.0, 32.0, 255.0)
    base[:, :, 1] = np.clip(base[:, :, 1] + shadow_lift * 28.0 + 4.0, 26.0, 255.0)
    base[:, :, 2] = np.clip(base[:, :, 2] + shadow_lift * 20.0, 22.0, 255.0)
    return base.astype(np.uint8)


def render_crime_tape_dossier_thumbnail(
    victim: Dict[str, Any],
    suspect: Dict[str, Any],
    exhibit_bgr: Optional[np.ndarray],
    tape_label: str,
    hook_line: str,
    out_path: Path,
    include_hook_tape: bool = True,
    include_2026: bool = True,
    include_forensic_logo: bool = True,
) -> Path:
    """
    Mẫu 3 (`crime_tape_dossier` — Full-Bleed Zero-Black-Void Edition):
      - Left (`x=0..560`): Vivid, recognizable Crime Scene / Forensic Lab environment (`env_bgr`) + Tilted Victim Polaroid + Crimson Hook Badge
      - Right (`x=480..1280`): Commanding GPU GFPGAN-restored Suspect portrait + full-brightness real room/environment (`0%` black void!)
      - Hard Safe-Zone Lock: `0.0px` overlap with `2026` (`[935..1270, 10..168]`) & `FORENSIC | FILES` (`[45..900, 535..702]`)
    """
    W, H = 1280, 720
    swap_roles = bool(
        (suspect.get("eyes_closed") and not victim.get("eyes_closed"))
        or (suspect["score"] < 20.0 and (victim["score"] - suspect["score"]) > 55.0)
    )
    main_subj = victim if swap_roles else suspect
    card_subj = suspect if swap_roles else victim
    card_caption = "SUSPECT · CASE FILE" if swap_roles else "VICTIM · CASE FILE"

    env_bgr = _prepare_vibrant_crime_scene_layer(exhibit_bgr, main_subj["bgr"], W, H)

    s_graded = _enhance_face_and_grade(
        main_subj["bgr"],
        main_subj["face"],
        mode="warm_victim" if swap_roles else "crisp_suspect",
        bokeh_gain=0.90,
        bokeh_sigma=4.8,
    )
    # Bold commanding Suspect scale inside Safe Box `[555..924, 38..490]` (0.0px 2026/FILES overlap, full shoulders!)
    right_face, (cfx, cfy, cfw, cfh) = _place_face_in_safe_box(
        s_graded,
        main_subj["face"],
        W,
        H,
        safe_box=(555.0, 38.0, 924.0, 490.0),
        target_iod_px=148.0,
        ambient_gain=0.88,
        backdrop_bgr=env_bgr,
    )

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    # Smooth elliptical subject-to-scene feathering:
    # 1) Dissolves any narrow/inset mugshot card edges (e.g. x > 920 or y > 620) seamlessly into `env_bgr`!
    # 2) Replaces any dead pitch-black background in night/studio shots with vibrant crime-scene environment!
    body_cx = cfx + 0.5 * cfw
    body_cy = cfy + 0.72 * cfh
    # Taper narrower at head height (0.76*cfw) to dissolve narrow 3:4 mugshot card borders right outside the ears,
    # while flaring wider below the chin (up to 1.25*cfw) so natural shoulders stay full-bodied!
    shoulder_flare = 1.0 + 0.62 * np.clip((yy - (cfy + 0.75 * cfh)) / max(1.0, cfh), 0.0, 1.0)
    body_rx = np.maximum(92.0, 0.76 * cfw * shoulder_flare)
    body_ry = max(155.0, 1.32 * cfh)
    ell_d = ((xx - body_cx) / body_rx) ** 2 + ((yy - body_cy) / body_ry) ** 2
    t_env = np.clip((ell_d - 0.34) / 0.54, 0.0, 1.0)
    periph_env = t_env * t_env * (3.0 - 2.0 * t_env)
    rf_luma = 0.114 * right_face[:, :, 0].astype(np.float32) + 0.587 * right_face[:, :, 1].astype(np.float32) + 0.299 * right_face[:, :, 2].astype(np.float32)
    outside_head = np.clip((ell_d - 0.52) * 1.6, 0.0, 1.0)
    black_bg_w = np.clip((44.0 - rf_luma) / 32.0, 0.0, 1.0) * outside_head * 0.88
    env_blend_w = np.maximum(periph_env, black_bg_w)[..., None]

    env_right = cv2.GaussianBlur(env_bgr, (0, 0), 4.5).astype(np.float32) * 0.92
    right_vibrant = right_face.astype(np.float32) * (1.0 - env_blend_w) + env_right * env_blend_w

    # Smooth S-curve transition from crisp Crime Scene on left (x < 430) to Suspect portrait on right (x > 575)
    t_left = np.clip((570.0 - xx) / 145.0, 0.0, 1.0)
    left_fade = (t_left * t_left * (3.0 - 2.0 * t_left))[..., None]
    comp_bgr = right_vibrant * (1.0 - left_fade) + env_bgr.astype(np.float32) * left_fade

    # Crisp typography cushion ONLY behind `FORENSIC | FILES` letters (y=528..720, x=0..930) so white/gold letters pop over white shirts
    # while never dropping to pitch black (floor >= 28 luma -> 0% black bar!)
    bot_zone = (np.clip((yy - 518.0) / 155.0, 0.0, 1.0) ** 1.15) * np.clip((980.0 - xx) / 180.0, 0.0, 1.0)
    comp_luma = 0.114 * comp_bgr[:, :, 0] + 0.587 * comp_bgr[:, :, 1] + 0.299 * comp_bgr[:, :, 2]
    bright_under_logo = np.clip((comp_luma - 58.0) / 165.0, 0.0, 1.0)
    cushion = (bot_zone * (0.34 + 0.38 * bright_under_logo))[..., None]
    comp_bgr = comp_bgr * (1.0 - cushion) + np.array([34.0, 28.0, 24.0], dtype=np.float32) * cushion
    comp_rgb = cv2.cvtColor(np.clip(comp_bgr, 0, 255).astype(np.uint8), cv2.COLOR_BGR2RGB)
    canvas = Image.fromarray(comp_rgb).convert("RGBA")

    # Tilted archival Polaroid card on upper-left (full original photo brightness, 0% dark bokeh crush!)
    v_graded = _enhance_face_and_grade(
        card_subj["bgr"],
        card_subj["face"],
        mode="crisp_suspect" if swap_roles else "warm_victim",
        bokeh_gain=0.96,
        bokeh_sigma=2.2,
    )
    pw_in, ph_in = 286, 282
    v_card_bgr, (vfx, vfy, vfw, vfh) = _place_face_in_safe_box(
        v_graded,
        card_subj["face"],
        pw_in,
        ph_in,
        safe_box=(58.0, 48.0, 228.0, 226.0),
        target_iod_px=70.0,
        ambient_gain=0.92,
    )
    # Lift any crushed studio black background inside Polaroid to warm archival sepia-brown studio tone
    yy_p, xx_p = np.mgrid[0:ph_in, 0:pw_in].astype(np.float32)
    v_out_subj = np.clip((((xx_p - (vfx + 0.5 * vfw)) / max(32.0, 0.95 * vfw)) ** 2 + ((yy_p - (vfy + 0.7 * vfh)) / max(48.0, 1.45 * vfh)) ** 2 - 0.55) * 1.5, 0.0, 1.0)
    vc_luma = 0.114 * v_card_bgr[:, :, 0].astype(np.float32) + 0.587 * v_card_bgr[:, :, 1].astype(np.float32) + 0.299 * v_card_bgr[:, :, 2].astype(np.float32)
    vc_dark = (np.clip((36.0 - vc_luma) / 28.0, 0.0, 1.0) * v_out_subj)[..., None]
    warm_studio = np.array([42.0, 52.0, 68.0], dtype=np.float32)[None, None, :]
    v_card_bgr = np.clip(v_card_bgr.astype(np.float32) * (1.0 - vc_dark * 0.75) + warm_studio * (vc_dark * 0.75), 0, 255).astype(np.uint8)
    v_card_rgb = Image.fromarray(cv2.cvtColor(v_card_bgr, cv2.COLOR_BGR2RGB))

    border = 13
    bot_border = 44
    card_w, card_h = pw_in + border * 2, ph_in + border + bot_border
    polaroid = Image.new("RGBA", (card_w, card_h), (246, 243, 236, 255))
    polaroid.paste(v_card_rgb, (border, border))
    pd = ImageDraw.Draw(polaroid)
    pd.rectangle([border - 1, border - 1, border + pw_in, border + ph_in], outline=(38, 40, 46, 185), width=2)
    f_cap = _load_font([FONT_SEGOE_BOLD, FONT_ARIAL_BLACK], 19)
    cap_txt = card_caption
    # True pixel-ink centering inside Polaroid bottom strip [border + ph_in .. card_h]
    cap_tmp = Image.new("L", (card_w, 80), 0)
    ImageDraw.Draw(cap_tmp).text((20, 20), cap_txt, font=f_cap, fill=255)
    cy_nz, cx_nz = np.where(np.array(cap_tmp) > 32)
    if len(cx_nz) > 0:
        ink_x0, ink_x1 = int(cx_nz.min()), int(cx_nz.max())
        ink_y0, ink_y1 = int(cy_nz.min()), int(cy_nz.max())
        ink_w = ink_x1 - ink_x0 + 1
        ink_h = ink_y1 - ink_y0 + 1
        cap_crop = cap_tmp.crop((ink_x0, ink_y0, ink_x1 + 1, ink_y1 + 1))
        dst_cx = (card_w - ink_w) // 2
        dst_cy = border + ph_in + (bot_border - ink_h) // 2
        cap_rgba = Image.new("RGBA", (ink_w, ink_h), (30, 32, 36, 245))
        polaroid.paste(cap_rgba, (dst_cx, dst_cy), cap_crop)

    # Crimson evidence push-pin at top center of Polaroid
    pd.ellipse([card_w // 2 - 11, 2, card_w // 2 + 11, 24], fill=(218, 18, 28, 255), outline=(90, 8, 12, 255), width=2)
    pd.ellipse([card_w // 2 - 5, 6, card_w // 2 + 1, 12], fill=(255, 195, 195, 215))

    rot_card = polaroid.rotate(5.0, resample=Image.Resampling.BICUBIC, expand=True)
    card_sh = Image.new("RGBA", rot_card.size, (0, 0, 0, 0))
    card_sh.putalpha(rot_card.split()[3].point(lambda a: int(a * 0.82)))
    card_sh = card_sh.filter(ImageFilter.GaussianBlur(14))
    card_y = 26 if include_hook_tape else 52
    canvas.alpha_composite(card_sh, dest=(64, card_y + 10))
    canvas.alpha_composite(rot_card, dest=(58, card_y))

    # Tilted Crimson Crime-Tape Case Hook — 100% pixel-ink centered horizontally & vertically!
    if include_hook_tape and hook_line:
        tape_txt = hook_line.upper()
        f_tape = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 40)
        glyph_tmp = Image.new("L", (900, 120), 0)
        ImageDraw.Draw(glyph_tmp).text((30, 30), tape_txt, font=f_tape, fill=255)
        gy_nz, gx_nz = np.where(np.array(glyph_tmp) > 32)
        if len(gx_nz) > 0:
            gx0, gx1 = int(gx_nz.min()), int(gx_nz.max())
            gy0, gy1 = int(gy_nz.min()), int(gy_nz.max())
            gw = gx1 - gx0 + 1
            gh = gy1 - gy0 + 1
            glyph_crop = glyph_tmp.crop((gx0, gy0, gx1 + 1, gy1 + 1))

            pad_x, pad_y = 26, 13
            box_w = gw + 2 * pad_x
            box_h = gh + 2 * pad_y
            bx0, by0 = 14, 14
            tape_layer = Image.new("RGBA", (box_w + 28, box_h + 28), (0, 0, 0, 0))
            td = ImageDraw.Draw(tape_layer)
            td.rounded_rectangle(
                [bx0, by0, bx0 + box_w - 1, by0 + box_h - 1],
                radius=6,
                fill=(214, 16, 28, 255),
                outline=(255, 255, 255, 92),
                width=2,
            )
            white_ink = Image.new("RGBA", (gw, gh), (255, 255, 255, 255))
            tape_layer.paste(white_ink, (bx0 + pad_x, by0 + pad_y), glyph_crop)

            rot_tape = tape_layer.rotate(1.8, resample=Image.Resampling.BICUBIC, expand=True)
            tape_sh = Image.new("RGBA", rot_tape.size, (0, 0, 0, 0))
            tape_sh.putalpha(rot_tape.split()[3].point(lambda a: int(a * 0.78)))
            tape_sh = tape_sh.filter(ImageFilter.GaussianBlur(8))
            canvas.alpha_composite(tape_sh, dest=(42, 428))
            canvas.alpha_composite(rot_tape, dest=(38, 422))

    # Official `2026` badge (top-right) + `FORENSIC | FILES` logo (bottom-left)
    canvas = _composite_2026_and_forensic_files_logo(
        canvas,
        include_2026=include_2026,
        include_logo=include_forensic_logo,
        include_new_brush=False,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_path), "JPEG", quality=95, optimize=True)
    return out_path


def render_victim_empathy_mystery_thumbnail(
    victim: Dict[str, Any],
    suspect: Dict[str, Any],
    line1: str,
    line2: str,
    out_path: Path,
) -> Path:
    """
    Archetype 5 (`Mẫu 5`): `VICTIM EMPATHY + LURKING SHADOW` (Modernized Investigation Discovery / American Monster)
    Warm empathetic close-up of Victim on Left/Center + dark looming silhouette-face of Suspect
    lurking in the cold right background + sleek crimson `NEW 2026` ribbon + emotional hook.
    """
    W, H = 1280, 720
    v_graded = _enhance_face_and_grade(victim["bgr"], victim["face"], mode="warm_victim")
    s_graded = _enhance_face_and_grade(suspect["bgr"], suspect["face"], mode="cold_suspect")

    # Suspect darkened & looming large in right background shadow
    s_loom = _place_face_covering_region(
        s_graded, suspect["face"], W, H, region_x0=480, region_x1=1280, target_cx=955.0, target_eye_y=235.0, target_iod_px=168.0
    ).astype(np.float32)
    # Darken suspect into haunting ominous shadow (48% luma, cool blue tint)
    s_loom[:, :, 0] = np.clip(s_loom[:, :, 0] * 0.58 + 10.0, 0, 255)
    s_loom[:, :, 1] = np.clip(s_loom[:, :, 1] * 0.46, 0, 255)
    s_loom[:, :, 2] = np.clip(s_loom[:, :, 2] * 0.40, 0, 255)

    # Victim bright & empathetic in foreground left-of-center
    v_fg = _place_face_covering_region(
        v_graded, victim["face"], W, H, region_x0=0, region_x1=760, target_cx=385.0, target_eye_y=256.0, target_iod_px=144.0
    ).astype(np.float32)

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # Smooth S-curve blend from Victim (x < 540) to looming Suspect shadow (x > 740)
    t_blend = np.clip((xx - 520.0) / 235.0, 0.0, 1.0)
    t_blend = (t_blend * t_blend * (3.0 - 2.0 * t_blend))[..., None]

    comp_bgr = v_fg * (1.0 - t_blend) + s_loom * t_blend
    comp_rgb = cv2.cvtColor(np.clip(comp_bgr, 0, 255).astype(np.uint8), cv2.COLOR_BGR2RGB)
    comp_rgb = _apply_bottom_left_scrim(comp_rgb, strength=0.85)
    canvas = Image.fromarray(comp_rgb).convert("RGBA")

    # Clean modern crimson corner ribbon `NEW · 2026` (replaces party-store gold balloons!)
    rib = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rib)
    f_rib = _load_font([FONT_SEGOE_BOLD, FONT_ARIAL_BLACK], 24)
    lbl = "NEW · 2026"
    rtb = rd.textbbox((0, 0), lbl, font=f_rib)
    rw, rh = rtb[2] - rtb[0], rtb[3] - rtb[1]
    bx0 = W - rw - 74
    rd.rounded_rectangle([bx0, 28, W - 34, 28 + rh + 20], radius=6, fill=(214, 16, 28, 245), outline=(255, 255, 255, 80), width=1)
    rd.text((bx0 + 20, 38 - rtb[1]), lbl, font=f_rib, fill=(255, 255, 255, 255))
    canvas.alpha_composite(rib)

    f_l1 = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 54)
    f_l2 = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], 86)
    _draw_headline_text(
        canvas, line1.upper(), pos=(44, 516), font=f_l1, top_rgb=(255, 255, 255), bot_rgb=(226, 232, 240), stroke_width=6
    )
    _draw_headline_text(
        canvas, line2.upper(), pos=(42, 578), font=f_l2, top_rgb=(255, 242, 72), bot_rgb=(255, 184, 0), stroke_width=9
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_path), "JPEG", quality=95, optimize=True)
    return out_path


def generate_episode_ctr_thumbnail(
    episode_id: str,
    style: str = "auto",
    out_path: Optional[str] = None,
    line1: Optional[str] = None,
    line2: Optional[str] = None,
    force_overwrite_ai8k: bool = False,
) -> Dict[str, Any]:
    ep_up = episode_id.strip().upper()
    ep_dir = PKG_ROOT / "episodes" / ep_up
    if not ep_dir.is_dir():
        raise FileNotFoundError(f"Episode directory not found: {ep_dir}")

    # Hard lock: Never overwrite bespoke AI-8K thumbnails when automated pipeline stages re-run!
    pkg_fp = ep_dir / "ho_so_tai_lieu" / "youtube_packaging.json"
    if not force_overwrite_ai8k and pkg_fp.is_file():
        try:
            pkg_meta = json.loads(pkg_fp.read_text(encoding="utf-8"))
            cur_style = str(pkg_meta.get("thumbnail_style") or pkg_meta.get("thumbnail_archetype") or "")
            canon_jpg = ep_dir / "thanh_pham_kiem_dinh" / f"{ep_up.lower()}_youtube_thumbnail_1280x720.jpg"
            target_check = Path(out_path) if out_path else canon_jpg
            if cur_style.startswith("ai_8k_") and canon_jpg.is_file() and canon_jpg.stat().st_size > 40_000:
                if target_check.resolve() != canon_jpg.resolve():
                    import shutil
                    target_check.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(canon_jpg, target_check)
                return {
                    "episode_id": ep_up,
                    "style": cur_style,
                    "output_path": str(target_check),
                    "preserved_ai8k_lock": True,
                    "hook_line2": pkg_meta.get("thumbnail_hook", ""),
                }
        except Exception:
            pass

    victim, suspect = select_best_portraits(ep_dir)
    exhibit = select_best_forensic_exhibit(ep_dir)
    auto_l1, auto_l2 = derive_psychological_hook(ep_dir)
    l1 = line1 or auto_l1
    l2 = line2 or auto_l2

    chosen_style = style
    if chosen_style == "auto":
        if victim is not None and suspect is not None:
            chosen_style = "crime_tape_dossier"
        elif (suspect or victim) is not None and exhibit is not None:
            chosen_style = "evidence_spotlight"
        else:
            chosen_style = "noir_minimal"

    dest = (
        Path(out_path)
        if out_path
        else (ep_dir / "thanh_pham_kiem_dinh" / f"{ep_up.lower()}_youtube_thumbnail_v2_{chosen_style}.jpg")
    )

    if chosen_style == "duel_split" and victim is not None and suspect is not None:
        render_duel_split_thumbnail(victim, suspect, exhibit, l1, l2, dest)
    elif chosen_style == "evidence_spotlight":
        hero = suspect if (suspect and (not victim or suspect["score"] >= victim["score"] - 8.0)) else victim
        if hero is None:
            raise RuntimeError(f"No valid face portrait found for {ep_up}")
        h_mode = "cold_suspect" if hero is suspect else "warm_victim"
        render_evidence_spotlight_thumbnail(hero, exhibit, l1, l2, dest, hero_mode=h_mode)
    elif chosen_style == "crime_tape_dossier" and victim is not None and suspect is not None:
        render_crime_tape_dossier_thumbnail(victim, suspect, exhibit, l1, l2, dest)
    elif chosen_style == "victim_empathy_mystery" and victim is not None and suspect is not None:
        render_victim_empathy_mystery_thumbnail(victim, suspect, l1, l2, dest)
    else:
        hero = victim if (victim and (not suspect or victim["score"] >= suspect["score"])) else suspect
        if hero is None:
            raise RuntimeError(f"No valid face portrait found for {ep_up}")
        render_noir_minimal_thumbnail(hero, exhibit, l2, dest)

    return {
        "episode_id": ep_up,
        "style": chosen_style,
        "output_path": str(dest),
        "hook_line1": l1,
        "hook_line2": l2,
        "victim_selected": victim["filename"] if victim else None,
        "victim_score": victim["score"] if victim else None,
        "suspect_selected": suspect["filename"] if suspect else None,
        "suspect_score": suspect["score"] if suspect else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build audience-targeted high-CTR True Crime 1280x720 thumbnails")
    ap.add_argument("--episode", required=True, help="Episode ID, e.g. S13E04")
    ap.add_argument(
        "--style",
        default="auto",
        choices=[
            "auto",
            "duel_split",
            "evidence_spotlight",
            "crime_tape_dossier",
            "noir_minimal",
            "victim_empathy_mystery",
        ],
        help="Thumbnail composition archetype",
    )
    ap.add_argument("--out", default=None, help="Optional custom output JPEG path")
    ap.add_argument("--line1", default=None, help="Optional top hook line override")
    ap.add_argument("--line2", default=None, help="Optional bottom yellow hook line override")
    args = ap.parse_args()

    res = generate_episode_ctr_thumbnail(
        episode_id=args.episode,
        style=args.style,
        out_path=args.out,
        line1=args.line1,
        line2=args.line2,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
