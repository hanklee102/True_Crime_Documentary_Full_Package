#!/usr/bin/env python3
"""
V4 Mobile-Bold AI-8K Thumbnail Compositor & YuNet+SFace Biometric Verifier.

Supports:
  1. `--audit-sources`: Pre-flight check of `nan_nhan/` & `hung_thu/` portraits against
     broadcast `.mp4` video and Whisper transcript (`ref_in_vid_sim >= 0.35`) to catch
     common-name web-scrape false positives, fake aliases, and witness swaps BEFORE AI generation.
  2. `--composite`: Strips bottom-right `✦` watermarks, reframes distant suspect faces
     (`< 44%` height -> `~51%` close-up), applies 35mm documentary grain & midtone floor (`>= 78` luma),
     renders `45–50px` glyph-ink-centered crimson hooks + `2026` gold + `0.83x` `FORENSIC | FILES`,
     and syncs `thanh_pham_kiem_dinh/`, `ho_so_tai_lieu/`, and `youtube_packaging.json`.
  3. `--verify-sface`: Post-flight `YuNet + SFace` cosine similarity check (`>= 0.363`) between
     rendered thumbnail Suspect face and verified reference / broadcast video.
  4. `--proof-sheet <path>`: Exports labeled multi-column V4 Mobile-Bold proof sheets.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

for _env_k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_env_k, "2")
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

cv2.setNumThreads(2)
if sys.platform == "win32":
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
    except Exception:
        pass

PKG_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PKG_ROOT / "channel_branding_niedergrayson"))

from build_true_crime_ctr_thumbnail import (
    FONT_ARIAL_BLACK,
    FONT_IMPACT,
    FONT_SEGOE_BOLD,
    YUNET_MODEL_PATH,
    _get_brand_overlays_npz,
    _load_font,
    _strip_gemini_star_bgr,
    derive_psychological_hook,
    select_best_portraits,
)

SFACE_MODEL_PATH = next(YUNET_MODEL_PATH.parent.glob("*sface*.onnx"))


def parse_episode_spec(spec: str) -> List[str]:
    out: List[str] = []
    for part in [s.strip() for s in spec.split(",") if s.strip()]:
        m = re.match(r"^(S\d{2})E(\d{2})\.\.(?:S\d{2}E)?(\d{2})$", part, flags=re.IGNORECASE)
        if m:
            s_pfx, a, b = m.group(1).upper(), int(m.group(2)), int(m.group(3))
            out.extend(f"{s_pfx}E{i:02d}" for i in range(a, b + 1))
        else:
            out.append(part.upper())
    return out


def find_episode_broadcast_mp4(ep: str) -> Optional[Path]:
    ep_dir = PKG_ROOT / "episodes" / ep
    synced = ep_dir / "video_xuat" / f"Forensic_Files_{ep}_TrackV1_Synced.mp4"
    if synced.is_file() and synced.stat().st_size > 15_000_000:
        return synced
    m = re.match(r"^S(\d{2})E(\d{2})$", ep)
    if m:
        sn, en = int(m.group(1)), int(m.group(2))
        dl_hd = PKG_ROOT / "Forensic_Files_iOS27_App" / "downloads"
        cands = list(dl_hd.glob(f"*Season {sn}*Episode {en:02d}*.mp4")) + list(dl_hd.glob(f"*Season {sn}*Episode {en} *.mp4"))
        big = [p for p in cands if p.is_file() and p.stat().st_size > 15_000_000]
        if big:
            return big[0]
    dl_root = [p for p in (PKG_ROOT / "downloads").glob(f"*{ep}*.mp4") if p.is_file() and p.stat().st_size > 15_000_000]
    return dl_root[0] if dl_root else None


def build_mobile_bold_hook_rgba(hook_txt: str) -> Tuple[Image.Image, Image.Image]:
    font_sz = 50 if len(hook_txt) <= 16 else 45
    f_tape = _load_font([FONT_IMPACT, FONT_ARIAL_BLACK], font_sz)
    glyph_tmp = Image.new("L", (1100, 150), 0)
    ImageDraw.Draw(glyph_tmp).text((36, 36), hook_txt.upper(), font=f_tape, fill=255)
    gy_nz, gx_nz = np.where(np.array(glyph_tmp) > 32)
    gx0, gx1 = int(gx_nz.min()), int(gx_nz.max())
    gy0, gy1 = int(gy_nz.min()), int(gy_nz.max())
    gw, gh = gx1 - gx0 + 1, gy1 - gy0 + 1
    glyph_crop = glyph_tmp.crop((gx0, gy0, gx1 + 1, gy1 + 1))

    pad_x, pad_y = 26, 14
    box_w, box_h = gw + 2 * pad_x, gh + 2 * pad_y
    bx0, by0 = 16, 16
    tape_layer = Image.new("RGBA", (box_w + 32, box_h + 32), (0, 0, 0, 0))
    td = ImageDraw.Draw(tape_layer)
    td.rounded_rectangle(
        [bx0, by0, bx0 + box_w - 1, by0 + box_h - 1],
        radius=7,
        fill=(220, 14, 26, 255),
        outline=(255, 255, 255, 130),
        width=2,
    )
    tape_layer.paste(Image.new("RGBA", (gw, gh), (255, 255, 255, 255)), (bx0 + pad_x, by0 + pad_y), glyph_crop)
    rot_tape = tape_layer.rotate(1.4, resample=Image.Resampling.BICUBIC, expand=True)
    tape_sh = Image.new("RGBA", rot_tape.size, (0, 0, 0, 0))
    tape_sh.putalpha(rot_tape.split()[3].point(lambda a: int(a * 0.88)))
    tape_sh = tape_sh.filter(ImageFilter.GaussianBlur(9))
    return rot_tape, tape_sh


def composite_compact_branding(canvas_rgba: Image.Image) -> Image.Image:
    ov = _get_brand_overlays_npz()
    if ov is None:
        return canvas_rgba
    arr = np.array(canvas_rgba.convert("RGB"), dtype=np.float32)

    a_tr = ov["tr_alpha"][..., None]
    a_tr_sh = ov["tr_shadow"][..., None]
    arr[0:175, 930:1280] = (1.0 - a_tr_sh) * arr[0:175, 930:1280]
    arr[0:175, 930:1280] = a_tr * ov["tr_rgb"] + (1.0 - a_tr) * arr[0:175, 930:1280]

    lg_rgb = cv2.resize(ov["logo_rgb"].astype(np.float32), (726, 162), interpolation=cv2.INTER_AREA)
    lg_a = cv2.resize(ov["glyph_mask"].astype(np.float32), (726, 162), interpolation=cv2.INTER_AREA)[..., None]
    lg_sh = cv2.resize(ov["logo_shadow"].astype(np.float32), (726, 162), interpolation=cv2.INTER_AREA)[..., None]
    y0, y1, x0, x1 = 546, 546 + 162, 34, 34 + 726
    arr[y0:y1, x0:x1] = (1.0 - lg_sh) * arr[y0:y1, x0:x1]
    arr[y0:y1, x0:x1] = lg_a * lg_rgb + (1.0 - lg_a) * arr[y0:y1, x0:x1]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")


def reframe_small_suspect_face(bgr_1280: np.ndarray, rf: Tuple[float, float, float, float], is_split: bool) -> np.ndarray:
    fx0, fy0, fx1, fy1 = rf
    fh = fy1 - fy0
    if fh >= 315.0:
        return bgr_1280
    target_fh = 365.0 if not is_split else 355.0
    z = min(1.52, target_fh / max(120.0, fh))
    H, W = bgr_1280.shape[:2]
    nw, nh = int(round(W * z)), int(round(H * z))
    big = cv2.resize(bgr_1280, (nw, nh), interpolation=cv2.INTER_LANCZOS4)
    fcx = 0.5 * (fx0 + fx1) * z
    fcy = (fy0 + 0.42 * fh) * z
    target_cx = 875.0 if not is_split else 955.0
    sx0 = max(0, min(nw - W, int(round(fcx - target_cx))))
    sy0 = max(0, min(nh - H, int(round(fcy - 248.0))))
    zoomed_full = big[sy0 : sy0 + H, sx0 : sx0 + W]

    xx = np.arange(W, dtype=np.float32)[None, :]
    seam_x0, seam_x1 = (555.0, 635.0) if is_split else (505.0, 605.0)
    t = np.clip((xx - seam_x0) / (seam_x1 - seam_x0), 0.0, 1.0)
    w_right = (t * t * (3.0 - 2.0 * t))[..., None]
    return np.clip(bgr_1280.astype(np.float32) * (1.0 - w_right) + zoomed_full.astype(np.float32) * w_right, 0, 255).astype(np.uint8)


def apply_authentic_35mm_texture(bgr: np.ndarray, seed: int) -> np.ndarray:
    out = bgr.astype(np.float32)
    m0 = float(np.mean(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)))
    if m0 < 78.0:
        gam = max(0.70, math.log(83.0 / 255.0) / math.log(max(26.0, m0) / 255.0))
        out = ((out / 255.0) ** gam) * 255.0
    grain = np.random.default_rng(seed).normal(0.0, 2.35, size=(out.shape[0], out.shape[1], 1)).astype(np.float32)
    return np.clip(out + grain, 0, 255).astype(np.uint8)


def _extract_sface_embs(bgr: Optional[np.ndarray], det1280, sface):
    if bgr is None:
        return []
    im = cv2.resize(bgr, (1280, 720))
    _, fl = det1280.detect(im)
    out = []
    if fl is not None:
        for f in fl:
            if float(f[14]) >= 0.48 and f[2] >= 34 and f[3] >= 40:
                out.append((f.copy(), sface.feature(sface.alignCrop(im, f))))
    return out


def _max_video_sim(target_embs, mp4: Optional[Path], det640, sface) -> float:
    if not target_embs or mp4 is None:
        return -1.0
    cap = cv2.VideoCapture(str(mp4))
    fps = cap.get(cv2.CAP_PROP_FPS) or 29.97
    dur = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 36000) / fps
    sample_ts = list(np.linspace(max(60, dur * 0.60), max(120, dur - 20), 34)) + list(np.linspace(20, 180, 10))
    best = -1.0
    for t in sample_ts:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
        ok, fr = cap.read()
        if not ok or fr is None:
            continue
        sub = cv2.resize(fr, (640, 360))
        _, vf = det640.detect(sub)
        if vf is None:
            continue
        for f in vf:
            if float(f[14]) >= 0.58 and f[2] >= 26 and f[3] >= 32:
                ve = sface.feature(sface.alignCrop(sub, f))
                for _, te in target_embs:
                    best = max(best, float(sface.match(te, ve, cv2.FaceRecognizerSF_FR_COSINE)))
    cap.release()
    return best


def main() -> int:
    ap = argparse.ArgumentParser(description="V4 Mobile-Bold AI-8K Thumbnail Compositor & SFace Biometric Verifier")
    ap.add_argument("--episodes", required=True, help="Comma/range episode spec, e.g. S13E01..S13E20 or S14E07,S14E12")
    ap.add_argument("--audit-sources", action="store_true", help="Verify nan_nhan/ & hung_thu/ portraits against broadcast MP4")
    ap.add_argument("--composite", action="store_true", help="Composite AI base image into V4 Mobile-Bold 1280x720 thumbnail")
    ap.add_argument("--base-dir", default=None, help="Directory containing clean AI base images (ai_<ep>_base_clean*.jpg)")
    ap.add_argument("--hook", default=None, help="Optional explicit crimson hook override (for single episode)")
    ap.add_argument("--archetype", default="auto", choices=["auto", "corkboard", "split", "lab_frame", "dusk_scene"])
    ap.add_argument("--verify-sface", action="store_true", help="Verify final thumbnail Suspect SFace similarity (>= 0.363)")
    ap.add_argument("--proof-sheet", default=None, help="Optional output JPEG path for multi-episode proof sheet")
    args = ap.parse_args()

    eps = parse_episode_spec(args.episodes)
    det1280 = cv2.FaceDetectorYN.create(str(YUNET_MODEL_PATH), "", (1280, 720), 0.46, 0.3, 5000)
    det640 = cv2.FaceDetectorYN.create(str(YUNET_MODEL_PATH), "", (640, 360), 0.50, 0.3, 5000)
    sface = cv2.FaceRecognizerSF.create(str(SFACE_MODEL_PATH), "")

    base_dir = Path(args.base_dir) if args.base_dir else None
    failures = 0

    for idx, ep in enumerate(eps, 1):
        ep_low = ep.lower()
        ep_dir = PKG_ROOT / "episodes" / ep
        if not ep_dir.is_dir():
            print(f"[SKIP] Missing episode directory: {ep_dir}")
            continue

        if args.audit_sources:
            vic, sus = select_best_portraits(ep_dir)
            mp4 = find_episode_broadcast_mp4(ep)
            sus_embs = _extract_sface_embs(cv2.imread(str(sus["path"])), det1280, sface) if sus else []
            vid_sim = _max_video_sim(sus_embs, mp4, det640, sface)
            status = "PASS" if (vid_sim < 0 or vid_sim >= 0.35) else "WARN_SCRAPE_MISMATCH"
            print(f"[SOURCE-AUDIT] {ep} | status={status} | ref_in_video={vid_sim:.3f} | sus={Path(sus['path']).name if sus else 'NONE'}")

        if args.composite:
            cands = []
            if base_dir and base_dir.is_dir():
                cands.extend(sorted(base_dir.glob(f"*ai_{ep_low}*base*.*"), key=lambda p: p.stat().st_mtime, reverse=True))
            local_base = ep_dir / "ho_so_tai_lieu" / f"{ep_low}_ai_base_clean.jpg"
            if local_base.is_file():
                cands.append(local_base)
            if not cands:
                print(f"[ERROR] No AI base found for {ep}")
                failures += 1
                continue
            base_p = cands[0]
            pkg_fp = ep_dir / "ho_so_tai_lieu" / "youtube_packaging.json"
            pkg_d = json.loads(pkg_fp.read_text(encoding="utf-8")) if pkg_fp.is_file() else {}
            hook_txt = args.hook or pkg_d.get("thumbnail_hook") or derive_psychological_hook(ep_dir)[1]
            is_split = args.archetype == "split" or "split" in str(pkg_d.get("thumbnail_archetype", ""))

            bgr_1280 = cv2.resize(_strip_gemini_star_bgr(cv2.imread(str(base_p))), (1280, 720), interpolation=cv2.INTER_LANCZOS4)
            _, fl_raw = det1280.detect(bgr_1280)
            rfs = [
                (float(f[0]), float(f[1]), float(f[0] + f[2]), float(f[1] + f[3]))
                for f in (fl_raw if fl_raw is not None else [])
                if float(f[14]) >= 0.50 and f[2] >= 36 and f[3] >= 42 and (f[0] + 0.5 * f[2]) >= 530
            ]
            if rfs:
                bgr_1280 = reframe_small_suspect_face(bgr_1280, max(rfs, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])), is_split)
            bgr_1280 = apply_authentic_35mm_texture(bgr_1280, seed=2026 + idx)

            _, fl2_raw = det1280.detect(bgr_1280)
            fl2 = [
                (float(f[0]), float(f[1]), float(f[0] + f[2]), float(f[1] + f[3]))
                for f in (fl2_raw if fl2_raw is not None else [])
                if float(f[14]) >= 0.50 and f[2] >= 36 and f[3] >= 42
            ]
            lf2 = [b for b in fl2 if 0.5 * (b[0] + b[2]) < 530]
            rf2 = [b for b in fl2 if 0.5 * (b[0] + b[2]) >= 530]

            yy, xx = np.mgrid[0:720, 0:1280].astype(np.float32)
            bot_c = (np.clip((yy - 548.0) / 165.0, 0.0, 1.0) ** 1.25) * np.clip((800.0 - xx) / 180.0, 0.0, 1.0) * 0.36
            tr_luma = float(np.mean(cv2.cvtColor(bgr_1280[12:118, 1020:1268], cv2.COLOR_BGR2GRAY)))
            tr_c = np.exp(-(((xx - 1152.0) / 165.0) ** 2 + ((yy - 62.0) / 88.0) ** 2)) * 0.42 if tr_luma > 145.0 else 0.0
            bgr_f = bgr_1280.astype(np.float32) * (1.0 - np.clip(bot_c + tr_c, 0.0, 0.65)[..., None])
            canvas = Image.fromarray(cv2.cvtColor(np.clip(bgr_f, 0, 255).astype(np.uint8), cv2.COLOR_BGR2RGB)).convert("RGBA")

            rot_tape, tape_sh = build_mobile_bold_hook_rgba(hook_txt)
            bw, _ = rot_tape.size
            tx, ty = 36, 444
            if is_split or (lf2 and max(lf2, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))[3] > 438.0):
                lf_x1 = max(lf2, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))[2] if lf2 else 420.0
                rf_x0 = max(rf2, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))[0] if rf2 else 745.0
                tx = max(310, min(610, int(round(0.5 * (lf_x1 + rf_x0) - 0.5 * bw))))
                ty = 442

            canvas.alpha_composite(tape_sh, dest=(tx + 5, ty + 7))
            canvas.alpha_composite(rot_tape, dest=(tx, ty))
            canvas = composite_compact_branding(canvas)

            out_audit = ep_dir / "thanh_pham_kiem_dinh" / f"{ep_low}_youtube_thumbnail_1280x720.jpg"
            out_dossier = ep_dir / "ho_so_tai_lieu" / f"{ep_low}_youtube_thumbnail_1280x720.jpg"
            out_audit.parent.mkdir(parents=True, exist_ok=True)
            out_dossier.parent.mkdir(parents=True, exist_ok=True)
            canvas.convert("RGB").save(str(out_audit), "JPEG", quality=95, optimize=True)
            shutil.copy2(out_audit, out_dossier)
            if pkg_fp.is_file():
                pkg_d["thumbnail_path"] = str(out_audit)
                pkg_d["thumbnail_hook"] = hook_txt
                pkg_d["thumbnail_style"] = "ai_8k_bespoke_cinematic_v4_mobile_bold"
                pkg_fp.write_text(json.dumps(pkg_d, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[COMPOSITED V4] {ep} -> {out_audit.name} (hook={hook_txt!r})")

        if args.verify_sface:
            tp = ep_dir / "thanh_pham_kiem_dinh" / f"{ep_low}_youtube_thumbnail_1280x720.jpg"
            th_embs = _extract_sface_embs(cv2.imread(str(tp)), det1280, sface)
            rf_embs = [x for x in th_embs if (x[0][0] + 0.5 * x[0][2]) >= 530]
            th_sus = max(rf_embs, key=lambda x: x[0][2] * x[0][3]) if rf_embs else None
            sus_h = round(float(th_sus[0][3]) / 720.0 * 100.0, 1) if th_sus else 0.0

            ref_sim = -1.0
            for rp in sorted((ep_dir / "hung_thu").glob("*.*")):
                if rp.suffix.lower() in (".jpg", ".jpeg", ".png") and not rp.name.startswith("_"):
                    for _, re_emb in _extract_sface_embs(cv2.imread(str(rp)), det1280, sface):
                        if th_sus is not None:
                            ref_sim = max(ref_sim, float(sface.match(th_sus[1], re_emb, cv2.FaceRecognizerSF_FR_COSINE)))
            mp4 = find_episode_broadcast_mp4(ep)
            vid_sim = _max_video_sim([th_sus] if th_sus else [], mp4, det640, sface)
            best_sim = max(ref_sim, vid_sim)
            verdict = "PASS" if best_sim >= 0.363 else "FAIL_DRIFT"
            if verdict != "PASS":
                failures += 1
            print(f"[SFACE-AUDIT] {ep} | {verdict:10s} | best_sim={best_sim:.3f} (folder={ref_sim:.3f}, video={vid_sim:.3f}) | susH={sus_h:.1f}%")

    if args.proof_sheet:
        f_lbl = _load_font([FONT_SEGOE_BOLD, FONT_ARIAL_BLACK], 16)
        ready = [
            ep
            for ep in eps
            if (PKG_ROOT / "episodes" / ep / "thanh_pham_kiem_dinh" / f"{ep.lower()}_youtube_thumbnail_1280x720.jpg").is_file()
        ]
        if ready:
            cols = 4 if len(ready) <= 24 else 5
            cw, ch, pad, hdr = (480, 270, 12, 28) if cols == 4 else (420, 236, 12, 28)
            rows_n = (len(ready) + cols - 1) // cols
            sh = Image.new("RGB", (cols * (cw + pad) + pad, rows_n * (ch + hdr + pad) + pad), (18, 20, 26))
            dr = ImageDraw.Draw(sh)
            for i, ep in enumerate(ready):
                r, c = divmod(i, cols)
                x, y = pad + c * (cw + pad), pad + r * (ch + hdr + pad)
                tp = PKG_ROOT / "episodes" / ep / "thanh_pham_kiem_dinh" / f"{ep.lower()}_youtube_thumbnail_1280x720.jpg"
                pk_f = PKG_ROOT / "episodes" / ep / "ho_so_tai_lieu" / "youtube_packaging.json"
                hk = json.loads(pk_f.read_text(encoding="utf-8")).get("thumbnail_hook", "") if pk_f.is_file() else ""
                sh.paste(Image.open(tp).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS), (x, y + hdr))
                dr.text((x + 4, y + 4), f"{ep} · V4 Mobile · {hk}", fill=(120, 255, 165), font=f_lbl)
            out_ps = Path(args.proof_sheet)
            out_ps.parent.mkdir(parents=True, exist_ok=True)
            sh.save(out_ps, "JPEG", quality=93)
            print(f"[PROOF-SHEET] Saved {len(ready)} episodes -> {out_ps}")

    return 1 if failures > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
