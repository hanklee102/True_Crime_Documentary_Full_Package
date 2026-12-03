#!/usr/bin/env python3
"""
CLI Tool for `.agents/skills/forensic-portrait-enhancer`:
Audits, enhances, strips bottom-right AI/Gemini star watermarks (✦) in `nan_nhan/`
and `hung_thu/`, and renders 1280x720 @AmericanMonster-h7y 3-badge thumbnails.
"""

from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

cv2.setNumThreads(2)

WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
APP_ROOT = os.path.join(WORKSPACE_ROOT, "Forensic_Files_iOS27_App")
BRAND_ROOT = os.path.join(WORKSPACE_ROOT, "channel_branding_niedergrayson")
for p in (WORKSPACE_ROOT, APP_ROOT, BRAND_ROOT):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)


def _load_portrait_restorer_module():
    fp = os.path.join(WORKSPACE_ROOT, "core", "services", "portrait_restorer.py")
    spec = importlib.util.spec_from_file_location("core.services.portrait_restorer", fp)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load portrait_restorer from {fp}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["core.services.portrait_restorer"] = mod
    spec.loader.exec_module(mod)
    return mod


try:
    from core.adapters.active_speaker_adapter import ActiveSpeakerDetectorAdapter  # noqa: E402
    from core.adapters.episode_path_resolver import EpisodePathResolver  # noqa: E402
    from core.adapters.provenance_verifier_adapter import detect_synthetic_pil_card  # noqa: E402
    from core.services.schemas import normalize_episode_id  # noqa: E402

    _ASD_DETECTOR: Any = ActiveSpeakerDetectorAdapter()
except ModuleNotFoundError:
    _ASD_DETECTOR = None

    def normalize_episode_id(ep: str) -> str:
        return ep.strip().upper()

    def detect_synthetic_pil_card(fpath: str) -> Dict[str, Any]:
        img = cv2.imread(fpath)
        if img is None:
            return {"is_synthetic_card": True}
        sigma = float(np.std(img.astype(np.float32)))
        return {"is_synthetic_card": sigma < 6.0, "sigma_color": round(sigma, 2)}

    class EpisodePathResolver:  # type: ignore[no-redef]
        def __init__(self, prefer_canonical: bool = True) -> None:
            self.prefer_canonical = prefer_canonical

        def ensure_episode_structure(self, ep_id: str) -> None:
            for sub in ("nan_nhan", "hung_thu", "thanh_pham_kiem_dinh"):
                os.makedirs(os.path.join(WORKSPACE_ROOT, "episodes", ep_id.upper(), sub), exist_ok=True)

        def get_subfolder_str(self, ep_id: str, sub: str) -> str:
            return os.path.join(WORKSPACE_ROOT, "episodes", ep_id.upper(), sub)

INANIMATE_PORTRAIT_TOKENS = (
    "cemetery",
    "grave",
    "gravestone",
    "headstone",
    "tombstone",
    "memorial_stone",
    "prison_exterior",
    "facility_exterior",
    "cellblock_exterior",
)


def _detect_gemini_star_watermark(img_bgr: np.ndarray) -> Tuple[bool, float, np.ndarray]:
    """
    Scans bottom-right corner [h-105:h-8, w-105:w-8] for an isolated bright symmetric
    4-point star AI watermark (✦). Returns (detected, score, binary_mask).
    """
    h, w = img_bgr.shape[:2]
    y0, y1 = max(0, h - 105), max(1, h - 8)
    x0, x1 = max(0, w - 105), max(1, w - 8)
    roi = img_bgr[y0:y1, x0:x1]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY).astype(np.float32)
    bg_median = float(np.median(gray))
    bright_delta = gray - bg_median
    # A Gemini star watermark is a small concentrated bright cluster (area 25..420 px)
    # with low saturation and high local contrast in the bottom-right corner
    hsv_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    sat = hsv_roi[:, :, 1].astype(np.float32)
    star_cand = ((bright_delta > 62.0) & (gray > 215.0) & (sat < 38.0)).astype(np.uint8) * 255

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(star_cand)
    full_mask = np.zeros((h, w), dtype=np.uint8)
    detected = False
    score = 0.0
    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
        bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        aspect = float(bw) / max(1.0, float(bh))
        if 22 <= area <= 360 and 0.65 <= aspect <= 1.45:
            detected = True
            score = max(score, round(area / 360.0, 4))
            sub_m = (labels == lbl).astype(np.uint8) * 255
            sub_m = cv2.dilate(sub_m, np.ones((5, 5), np.uint8), iterations=1)
            full_mask[y0:y1, x0:x1] = np.maximum(full_mask[y0:y1, x0:x1], sub_m)

    return detected, score, full_mask


def strip_watermark_if_present(img_path: str) -> bool:
    img = cv2.imread(img_path)
    if img is None:
        return False
    detected, _, mask = _detect_gemini_star_watermark(img)
    if not detected:
        return False
    cleaned = cv2.inpaint(img, mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA)
    cv2.imwrite(img_path, cleaned, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    return True


def enhance_portrait_clarity(img_path: str) -> bool:
    img = cv2.imread(img_path)
    if img is None:
        return False
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.4, tileGridSize=(8, 8))
    l_enh = clahe.apply(l_ch)
    merged = cv2.merge((l_enh, a_ch, b_ch))
    bgr = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)
    blur = cv2.GaussianBlur(bgr, (0, 0), 1.2)
    sharp = cv2.addWeighted(bgr, 1.18, blur, -0.18, 0)
    cv2.imwrite(img_path, sharp, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    return True


def _detect_faces_cascade(img_bgr: np.ndarray) -> Tuple[int, float]:
    h, w = img_bgr.shape[:2]
    total_area = float(max(1, h * w))
    boxes: List[Tuple[int, int, int, int]] = (
        _ASD_DETECTOR._detect_faces_in_frame(img_bgr) if _ASD_DETECTOR is not None else []
    )
    if not boxes and hasattr(cv2, "CascadeClassifier"):
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)
        for xml_name in (
            "haarcascade_frontalface_default.xml",
            "haarcascade_frontalface_alt2.xml",
            "haarcascade_profileface.xml",
        ):
            xml_path = os.path.join(getattr(cv2, "data", type("", (), {"haarcascades": ""})).haarcascades, xml_name)
            if os.path.isfile(xml_path):
                cas = cv2.CascadeClassifier(xml_path)
                det = cas.detectMultiScale(gray, scaleFactor=1.08, minNeighbors=4, minSize=(48, 48))
                if len(det) > 0:
                    for (x, y, bw, bh) in det:
                        boxes.append((int(x), int(y), int(bw), int(bh)))
                    break
    if not boxes:
        return 0, 0.0
    max_area = max(bw * bh for (_, _, bw, bh) in boxes)
    return len(boxes), round(float(max_area) / total_area, 4)


def audit_and_process_portraits(
    episode_id: str,
    strip_wm: bool = False,
    enhance: bool = False,
    restore_ai: bool = False,
    model_path: Optional[str] = None,
    fidelity_weight: float = 0.78,
    min_sface_sim: float = 0.70,
    sharpness_threshold: float = 115.0,
    dry_run: bool = False,
    build_thumbnail: bool = False,
) -> Dict[str, Any]:
    norm_id = normalize_episode_id(episode_id)
    if norm_id.upper() == "S13E01" and (strip_wm or enhance or restore_ai) and not dry_run:
        if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1":
            raise RuntimeError(
                "S13E01 is permanently locked. Pass --dry-run or set FORENSIC_ALLOW_LOCKED_MUTATION=1 to mutate."
            )

    restorer = None
    if restore_ai:
        pr_mod = _load_portrait_restorer_module()
        restorer = pr_mod.ConditionalFaceRestorer(
            model_path=model_path,
            fidelity_weight=fidelity_weight,
            sharpness_threshold=sharpness_threshold,
            min_sface_sim=min_sface_sim,
        )

    resolver = EpisodePathResolver(prefer_canonical=True)
    resolver.ensure_episode_structure(norm_id)

    nan_nhan_dir = resolver.get_subfolder_str(norm_id, "nan_nhan")
    hung_thu_dir = resolver.get_subfolder_str(norm_id, "hung_thu")
    audit_dir = resolver.get_subfolder_str(norm_id, "thanh_pham_kiem_dinh")
    os.makedirs(audit_dir, exist_ok=True)

    issues: List[str] = []
    folder_summaries: Dict[str, Any] = {}

    for role_key, folder in (("nan_nhan", nan_nhan_dir), ("hung_thu", hung_thu_dir)):
        files = sorted(
            f for f in glob.glob(os.path.join(folder, "*.jpg"))
            if not os.path.basename(f).startswith("_") and not f.lower().endswith(".orig.bak.jpg")
        )
        items: List[Dict[str, Any]] = []
        valid_portraits = 0
        for fpath in files:
            fname = os.path.basename(fpath)
            low_name = fname.lower()
            if strip_wm and not dry_run:
                strip_watermark_if_present(fpath)
            restoration_report: Optional[Dict[str, Any]] = None
            if restorer is not None:
                res_m = restorer.restore_image(fpath, dry_run=dry_run)
                restoration_report = res_m.to_dict()
                if res_m.status in ("VETOED_IDENTITY_DRIFT", "NEEDS_MODEL_WEIGHTS", "ERROR"):
                    issues.append(f"[{role_key}] AI restore {res_m.status} on '{fname}': {res_m.reason}")
            elif enhance and not dry_run:
                enhance_portrait_clarity(fpath)

            img = cv2.imread(fpath)
            if img is None:
                issues.append(f"[{role_key}] Unreadable image: {fname}")
                continue

            h, w = img.shape[:2]
            left_mean = float(np.mean(img[:, :24]))
            right_mean = float(np.mean(img[:, w - 24 :]))
            luma_mean = float(np.mean(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)))
            wm_detected, wm_score, _ = _detect_gemini_star_watermark(img)
            syn_res = detect_synthetic_pil_card(fpath)
            is_syn = bool(syn_res.get("is_synthetic_card", False))
            face_cnt, face_ratio = _detect_faces_cascade(img)
            inanimate_tok = any(tok in low_name for tok in INANIMATE_PORTRAIT_TOKENS)

            geom_ok = (w == 1920 and h == 1080 and left_mean >= 8.0 and right_mean >= 8.0)
            file_ok = geom_ok and not is_syn and (20.0 <= luma_mean <= 240.0) and not wm_detected
            is_face_portrait = file_ok and (not inanimate_tok or face_cnt >= 1)
            if is_face_portrait:
                valid_portraits += 1
            if not file_ok:
                issues.append(
                    f"[{role_key}] Invalid image geometry/quality '{fname}' (geom={w}x{h}, left={left_mean:.1f}, right={right_mean:.1f}, wm={wm_detected})"
                )

            items.append(
                {
                    "filename": fname,
                    "resolution": f"{w}x{h}",
                    "left_strip_mean": round(left_mean, 2),
                    "right_strip_mean": round(right_mean, 2),
                    "mean_luminance": round(luma_mean, 2),
                    "haar_face_count": face_cnt,
                    "haar_face_area_ratio": face_ratio,
                    "watermark_detected": wm_detected,
                    "watermark_score": wm_score,
                    "is_synthetic_card": is_syn,
                    "valid_portrait": is_face_portrait,
                    "ai_restoration": restoration_report,
                }
            )

        if valid_portraits < 2:
            issues.append(f"[{role_key}] Requires >= 2 valid human portraits, found {valid_portraits}")

        folder_summaries[role_key] = {
            "folder": folder,
            "total_files": len(files),
            "valid_portraits": valid_portraits,
            "items": items,
        }

    thumbnail_path = None
    if build_thumbnail:
        from build_true_crime_ctr_thumbnail import generate_episode_ctr_thumbnail

        out_thumb = os.path.join(audit_dir, f"{norm_id}_youtube_thumbnail_1280x720.jpg")
        try:
            ctr_res = generate_episode_ctr_thumbnail(
                episode_id=norm_id.upper(),
                style="crime_tape_dossier",
                out_path=out_thumb,
            )
            thumbnail_path = ctr_res["output_path"]
        except Exception:
            from build_american_monster_thumbnail import render_american_monster_thumbnail

            nan_files = sorted(
                f for f in glob.glob(os.path.join(nan_nhan_dir, "*.jpg"))
                if not os.path.basename(f).startswith("_")
            )
            if nan_files:
                base_portrait_path = nan_files[0]
                strip_watermark_if_present(base_portrait_path)
                pil_img = Image.open(base_portrait_path).convert("RGB")
                thumbnail_path = render_american_monster_thumbnail(pil_img, out_thumb)

    return {
        "episode_id": norm_id.upper(),
        "status": "PASS" if not issues else "FAIL",
        "nan_nhan_valid_portraits": folder_summaries["nan_nhan"]["valid_portraits"],
        "hung_thu_valid_portraits": folder_summaries["hung_thu"]["valid_portraits"],
        "youtube_thumbnail_1280x720": thumbnail_path,
        "folders": folder_summaries,
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit, enhance, AI-restore, strip watermarks, and build thumbnail from portraits")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument("--strip-watermark", action="store_true", help="Inpaint bottom-right Gemini ✦ watermarks")
    parser.add_argument("--enhance", action="store_true", help="Apply legacy CLAHE & unsharp portrait clarity enhancement")
    parser.add_argument(
        "--restore-ai",
        action="store_true",
        help="Run Conditional AI Face Restoration (CodeFormer/GFPGAN ONNX DirectML) with SFace >= 0.70 identity lock",
    )
    parser.add_argument("--model-path", default=None, help="Explicit path to codeformer.onnx or GFPGANv1.4.onnx")
    parser.add_argument("--fidelity", type=float, default=0.78, help="CodeFormer fidelity weight w (default: 0.78)")
    parser.add_argument("--sface-min", type=float, default=0.70, help="Minimum SFace cosine similarity lock (default: 0.70)")
    parser.add_argument("--sharpness-threshold", type=float, default=115.0, help="Skip AI if face Laplacian >= threshold")
    parser.add_argument("--dry-run", action="store_true", help="Audit/simulate without modifying image files on disk")
    parser.add_argument("--build-thumbnail", action="store_true", help="Render 1280x720 @AmericanMonster-h7y 3-badge thumbnail")
    parser.add_argument("--audit", action="store_true", help="Audit nan_nhan/ and hung_thu/ portraits")
    args = parser.parse_args()

    res = audit_and_process_portraits(
        args.episode,
        strip_wm=args.strip_watermark,
        enhance=args.enhance,
        restore_ai=args.restore_ai,
        model_path=args.model_path,
        fidelity_weight=args.fidelity,
        min_sface_sim=args.sface_min,
        sharpness_threshold=args.sharpness_threshold,
        dry_run=args.dry_run,
        build_thumbnail=args.build_thumbnail,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
