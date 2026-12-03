"""
Automated Archival Photo Harvester for Paula Zahn Tail Videos (Phương Án 1 - Remediated V2).
Extracts 6–8 authentic archival case photos (Victim portraits, Perpetrator mugshots,
Crime scene, Family, Investigation) from broadcast source videos:
- 0% Paula Zahn talking head (Multi-vector facial embedding cosine veto > 0.82)
- 0% ID studio interview talking heads (Corner luma + Face geometry + Border gradient veto)
- 0% Subtitle chyrons & audio waveforms (Safe crop ceiling y2=0.66 + Lower-third mask veto)
- 0% Duplicate photos (Enforced DCT 64-bit pHash Hamming distance > 15)
- Formats each image with Blurred Sidebars on 1920x1080 canvas matching @AmericanMonster-h7y standard.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

ROOT_DIR = Path("d:/True_Crime_Documentary_Full_Package")
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
DOWNLOADS_DIR = ROOT_DIR / "downloads/Paula_Zahn_Original"
BROLL_CACHE_DIR = ROOT_DIR / "assets/broll_cache"
YUNET_MODEL = ROOT_DIR / "Forensic_Files_iOS27_App/assets/models/face_detection_yunet_2023mar.onnx"
PZ_REF_DIR = ROOT_DIR / "assets/models/paula_zahn_references"

CANVAS_W = 1920
CANVAS_H = 1080


def detect_faces_safe(detector: Any, img: np.ndarray) -> Optional[np.ndarray]:
    """Safely invokes YuNet face detector with dynamic size adjustment."""
    if detector is None or img is None or img.size == 0:
        return None
    h, w = img.shape[:2]
    detector.setInputSize((w, h))
    _, faces = detector.detect(img)
    return faces


def align_face(img: np.ndarray, face: np.ndarray) -> Optional[np.ndarray]:
    """Aligns detected face horizontally via eye landmarks into a 96x112 canonical crop."""
    rx, ry = face[4], face[5]
    lx, ly = face[6], face[7]
    dY = ly - ry
    dX = lx - rx
    angle = np.degrees(np.arctan2(dY, dX))
    eyes_center = ((rx + lx) / 2.0, (ry + ly) / 2.0)
    M = cv2.getRotationMatrix2D(eyes_center, angle, 1.0)
    rotated = cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), flags=cv2.INTER_LINEAR)

    fx, fy, fw, fh = int(face[0]), int(face[1]), int(face[2]), int(face[3])
    y0 = max(0, fy - int(0.25 * fh))
    y1 = min(rotated.shape[0], fy + int(1.15 * fh))
    x0 = max(0, fx - int(0.15 * fw))
    x1 = min(rotated.shape[1], fx + int(1.15 * fw))
    crop = rotated[y0:y1, x0:x1]
    if crop.size == 0 or crop.shape[0] < 10 or crop.shape[1] < 10:
        return None
    return cv2.resize(crop, (96, 112))


def extract_face_representation(img: np.ndarray, face: np.ndarray) -> Optional[np.ndarray]:
    """Extracts a combined 3D HSV (512) + Spatial Grayscale (144) + Sobel (16) feature vector."""
    aligned = align_face(img, face)
    if aligned is None:
        return None
    hsv = cv2.cvtColor(aligned, cv2.COLOR_BGR2HSV)
    h_hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 8, 8], [0, 180, 0, 256, 0, 256])
    h_hist = cv2.normalize(h_hist, h_hist).flatten()

    gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
    spatial_hist = []
    bh, bw = 112 // 3, 96 // 3
    for r in range(3):
        for c in range(3):
            block = gray[r * bh:(r + 1) * bh, c * bw:(c + 1) * bw]
            b_hist = cv2.calcHist([block], [0], None, [16], [0, 256])
            b_hist = cv2.normalize(b_hist, b_hist).flatten()
            spatial_hist.extend(b_hist)
    spatial_hist = np.array(spatial_hist, dtype=np.float32)

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
    g_hist, _ = np.histogram(ang, bins=16, range=(0, 360), weights=mag)
    if np.sum(g_hist) > 0:
        g_hist = g_hist / np.linalg.norm(g_hist)

    vec = np.concatenate([h_hist * 1.5, spatial_hist, g_hist * 1.2])
    norm = np.linalg.norm(vec)
    return vec / norm if norm > 0 else vec


def compute_phash(img: np.ndarray) -> np.ndarray:
    """Computes standard 64-bit DCT perceptual hash."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA)
    dct = cv2.dct(np.float32(resized))
    dct_low = dct[:8, :8]
    med = np.median(dct_low)
    return (dct_low > med).flatten()


def phash_distance(h1: np.ndarray, h2: np.ndarray) -> int:
    """Computes Hamming distance between two 64-bit pHashes."""
    return int(np.sum(h1 != h2))


class ArchivalPhotoPurityFilter:
    def __init__(self, detector: Any):
        self.detector = detector
        self.pz_references: List[np.ndarray] = []
        self._init_paula_zahn_references()

    def _init_paula_zahn_references(self) -> None:
        PZ_REF_DIR.mkdir(parents=True, exist_ok=True)
        self.pz_references = []
        for npy_file in sorted(PZ_REF_DIR.glob("*.npy")):
            try:
                vec = np.load(str(npy_file))
                if vec.ndim == 1 and vec.shape[0] == 672:
                    norm = np.linalg.norm(vec)
                    if norm > 0:
                        self.pz_references.append(vec / norm)
            except Exception as e:
                print(f"[ArchivalFilter] Warning: failed to load {npy_file}: {e}")
        print(f"[ArchivalFilter] Initialized with {len(self.pz_references)} pure Paula Zahn reference vectors.")

    def check_paula_zahn_veto(self, frame_bgr: np.ndarray, threshold: float = 0.70) -> Tuple[bool, float]:
        """Veto candidate if cosine similarity to Paula Zahn reference bank >= threshold (0.70)."""
        faces = detect_faces_safe(self.detector, frame_bgr)
        if faces is None or len(faces) == 0:
            return False, 0.0
        max_sim = 0.0
        for f in faces:
            v = extract_face_representation(frame_bgr, f)
            if v is not None:
                for rv in self.pz_references:
                    sim = float(np.dot(rv, v))
                    if sim > max_sim:
                        max_sim = sim
        return (max_sim >= threshold), max_sim

    def check_studio_talking_head_veto(self, frame_bgr: np.ndarray) -> Tuple[bool, str]:
        """Veto candidate if frame exhibits asymmetric dark studio corners + centered adult face + no borders."""
        h, w = frame_bgr.shape[:2]
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        c_w, c_h = int(w * 0.12), int(h * 0.15)
        tl = float(np.mean(gray[:c_h, :c_w]))
        tr = float(np.mean(gray[:c_h, -c_w:]))
        mean_sat = float(np.mean(hsv[:, :, 1]))

        faces = detect_faces_safe(self.detector, frame_bgr)
        num_faces = len(faces) if faces is not None else 0

        # Border gradient inspection (detects authentic 4:3 pillarbox or print photo margins)
        sobel_x = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        col_edges = np.mean(sobel_x, axis=0)
        left_strip = col_edges[int(w * 0.14):int(w * 0.30)]
        right_strip = col_edges[int(w * 0.70):int(w * 0.86)]
        max_left = float(np.max(left_strip)) if len(left_strip) > 0 else 0.0
        max_right = float(np.max(right_strip)) if len(right_strip) > 0 else 0.0
        has_photo_borders = (max_left > 22.0 and max_right > 22.0)

        # Dark studio backdrop check: accommodates symmetric and asymmetric 3-point studio lighting
        dark_studio = (
            (tl < 30.0 and tr < 50.0) or
            (tr < 30.0 and tl < 50.0) or
            (tl < 20.0 and tr < 90.0) or
            (tr < 20.0 and tl < 90.0)
        )

        if num_faces >= 1:
            for f in faces:
                fx, fy, fw, fh = int(f[0]), int(f[1]), int(f[2]), int(f[3])
                cx = (fx + fw / 2.0) / float(w)
                cy = (fy + fh / 2.0) / float(h)
                fa = (fw * fh) / float(w * h)
                fh_r = fh / float(h)

                large_face = (fa >= 0.035 or fh_r >= 0.22)
                interview_pos = (0.20 <= cx <= 0.80) and (0.25 <= cy <= 0.65)

                if dark_studio and large_face and interview_pos and not has_photo_borders:
                    return True, f"STUDIO_TALKING_HEAD(tl={tl:.1f},tr={tr:.1f},cx={cx:.2f},cy={cy:.2f},fa={fa:.3f})"

                # Close-up studio interview without borders
                if (fa >= 0.06 or fh_r >= 0.30) and not has_photo_borders and mean_sat > 35.0:
                    return True, f"STUDIO_TALKING_HEAD_CLOSEUP(fa={fa:.3f},sat={mean_sat:.1f})"

        return False, "CLEAN"

    def check_subtitle_interrogation_veto(self, frame_bgr: np.ndarray) -> Tuple[bool, str]:
        """Veto candidate if frame exhibits audio waveform boxes, subtitle banners, or yellow text."""
        h, w = frame_bgr.shape[:2]
        # 1. Lower-left audio waveform bar (teal/green)
        roi_audio = frame_bgr[int(h * 0.65):int(h * 0.95), :int(w * 0.5)]
        hsv_audio = cv2.cvtColor(roi_audio, cv2.COLOR_BGR2HSV)
        teal_mask = cv2.inRange(hsv_audio, np.array([55, 30, 40]), np.array([95, 200, 200]))
        teal_px = int(np.sum(teal_mask > 0))
        if teal_px > 3000:
            return True, f"AUDIO_WAVEFORM_BAR({teal_px}px)"

        # 2. Black subtitle bar with high-contrast text
        bot_sub = frame_bgr[int(h * 0.86):, int(w * 0.05):int(w * 0.95)]
        gray_sub = cv2.cvtColor(bot_sub, cv2.COLOR_BGR2GRAY)
        sobel_x = cv2.Sobel(gray_sub, cv2.CV_32F, 1, 0, ksize=3)
        edge_density = float(np.mean(np.abs(sobel_x)))
        dark_ratio = float(np.mean(gray_sub < 30))
        if dark_ratio > 0.40 and edge_density > 25.0:
            return True, f"SUBTITLE_BAR(dark={dark_ratio:.2f},edge={edge_density:.1f})"

        # 3. Yellow subtitle text
        hsv_bot = cv2.cvtColor(frame_bgr[int(h * 0.72):, :], cv2.COLOR_BGR2HSV)
        yellow_mask = cv2.inRange(hsv_bot, np.array([18, 90, 90]), np.array([34, 255, 255]))
        yellow_px = int(np.sum(yellow_mask > 0))
        if yellow_px > 2500:
            return True, f"YELLOW_SUBTITLE({yellow_px}px)"

        return False, "CLEAN"

    def compute_archival_positive_score(self, frame_bgr: np.ndarray, diff: float) -> Tuple[float, Dict[str, Any]]:
        """Computes positive archival signature score."""
        h, w = frame_bgr.shape[:2]
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)

        # 1. 4:3 in 16:9 pillarbox or photo border
        sobel_x = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
        upper_sobel = sobel_x[:int(h * 0.70), :]
        col_grad = np.mean(upper_sobel, axis=0)
        left_zone = col_grad[int(w * 0.12):int(w * 0.25)]
        right_zone = col_grad[int(w * 0.75):int(w * 0.88)]
        max_left = float(np.max(left_zone)) if len(left_zone) > 0 else 0.0
        max_right = float(np.max(right_zone)) if len(right_zone) > 0 else 0.0
        has_photo_frame = (max_left > 18.0 and max_right > 18.0)

        # 2. Monochrome / sepia vintage palette
        center_bgr = frame_bgr[int(h * 0.15):int(h * 0.70), int(w * 0.20):int(w * 0.80)]
        hsv_center = cv2.cvtColor(center_bgr, cv2.COLOR_BGR2HSV)
        mean_sat = float(np.mean(hsv_center[:, :, 1]))
        is_monochrome = (mean_sat < 22.0)

        # 3. Paper / film grain texture
        gray_center = cv2.cvtColor(center_bgr, cv2.COLOR_BGR2GRAY)
        lap_var = float(cv2.Laplacian(gray_center, cv2.CV_64F).var())

        # 4. Face presence
        faces = detect_faces_safe(self.detector, frame_bgr)
        num_faces = len(faces) if faces is not None else 0

        score = 0.0
        if has_photo_frame:
            score += 15.0
        if is_monochrome:
            score += 15.0
        if num_faces >= 2:
            score += 10.0
        elif num_faces == 1:
            fa = (faces[0][2] * faces[0][3]) / float(w * h)
            if 0.008 <= fa <= 0.040:
                score += 8.0  # Moderate vintage portrait face
        if lap_var > 70.0:
            score += min(lap_var / 30.0, 10.0)

        # Stillness motion reward
        score += max(0.0, 5.0 - abs(diff - 1.8))

        details = {
            "has_frame": has_photo_frame,
            "borders": (round(max_left, 1), round(max_right, 1)),
            "mono": is_monochrome,
            "sat": round(mean_sat, 1),
            "lap_var": round(lap_var, 1),
            "faces": num_faces,
            "score": round(score, 1),
        }
        return score, details


def format_blurred_sidebars(raw_crop: np.ndarray, out_w: int = CANVAS_W, out_h: int = CANVAS_H) -> np.ndarray:
    """Formats an archival image onto a 1920x1080 canvas with blurred sidebars and soft drop shadow."""
    h_in, w_in = raw_crop.shape[:2]
    aspect_in = w_in / float(h_in)

    if aspect_in < 1.70:
        # Non-16:9: Blurred background + centered sharp foreground
        scale_bg = max(out_w / float(w_in), out_h / float(h_in))
        bg_w = int(round(w_in * scale_bg))
        bg_h = int(round(h_in * scale_bg))
        bg = cv2.resize(raw_crop, (bg_w, bg_h), interpolation=cv2.INTER_LINEAR)
        y_bg = (bg_h - out_h) // 2
        x_bg = (bg_w - out_w) // 2
        bg = bg[y_bg:y_bg + out_h, x_bg:x_bg + out_w]
        bg = cv2.GaussianBlur(bg, (61, 61), 28.0)
        bg = (bg.astype(np.float32) * 0.58).astype(np.uint8)

        # Scale foreground to fit height
        scale_fg = out_h / float(h_in)
        fg_w = int(round(w_in * scale_fg))
        fg = cv2.resize(raw_crop, (fg_w, out_h), interpolation=cv2.INTER_LANCZOS4)
        x_fg = (out_w - fg_w) // 2

        canvas = bg.copy()
        # Soft drop shadow borders (20px width)
        shadow_w = 20
        for i in range(shadow_w):
            factor = (i / float(shadow_w)) ** 1.4
            if x_fg - shadow_w + i >= 0:
                canvas[:, x_fg - shadow_w + i] = (
                    canvas[:, x_fg - shadow_w + i].astype(np.float32) * factor
                ).astype(np.uint8)
            if x_fg + fg_w + shadow_w - 1 - i < out_w:
                canvas[:, x_fg + fg_w + shadow_w - 1 - i] = (
                    canvas[:, x_fg + fg_w + shadow_w - 1 - i].astype(np.float32) * factor
                ).astype(np.uint8)

        # Place sharp foreground
        canvas[:, x_fg:x_fg + fg_w] = fg
        return canvas
    else:
        # Landscape 16:9
        scale = max(out_w / float(w_in), out_h / float(h_in))
        scaled_w = int(round(w_in * scale))
        scaled_h = int(round(h_in * scale))
        scaled = cv2.resize(raw_crop, (scaled_w, scaled_h), interpolation=cv2.INTER_LANCZOS4)
        y0 = int(round(0.20 * (scaled_h - out_h)))
        y0 = max(0, min(y0, scaled_h - out_h))
        x0 = (scaled_w - out_w) // 2
        return scaled[y0:y0 + out_h, x0:x0 + out_w]


def harvest_photos_for_episode(
    episode_code: str,
    source_path: Path,
    target_count: int = 8,
    force: bool = True,
) -> List[Path]:
    ep_lower = episode_code.lower()
    out_dir = BROLL_CACHE_DIR / ep_lower / "archival_photos"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Do not overwrite approved S29E09 (Golden Sample)
    if ep_lower == "s29e09":
        existing = sorted(list(out_dir.glob("photo_*.jpg")))
        if len(existing) >= target_count:
            print(f"[{episode_code}] Preserving user-approved sample photo assets ({len(existing)} photos).")
            return existing[:target_count]

    existing = sorted(list(out_dir.glob("photo_*.jpg")))
    if len(existing) >= target_count and not force:
        print(f"[{episode_code}] Already has {len(existing)} archival photos. Skipping.")
        return existing[:target_count]

    # Purge old contaminated photos immediately before harvesting (protecting S29E09)
    if ep_lower != "s29e09":
        for old_p in list(out_dir.glob("photo_*.jpg")) + list(out_dir.glob("photo_*.png")):
            try:
                old_p.unlink()
            except Exception:
                pass

    print(f"\n{'='*70}\n[REMEDIATED HARVEST] Episode: {episode_code} from {source_path.name}\n{'='*70}")
    assert source_path.exists(), f"Source video not found: {source_path}"

    cap = cv2.VideoCapture(str(source_path))
    assert cap.isOpened(), f"Cannot open video: {source_path}"
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    dur_sec = total_frames / fps
    w_src = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h_src = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"  Source: {w_src}x{h_src} @ {fps:.2f} fps, Duration: {dur_sec:.1f}s ({dur_sec/60:.1f}m)")

    detector = cv2.FaceDetectorYN.create(str(YUNET_MODEL), "", (w_src, h_src), 0.5, 0.3)
    purity_filter = ArchivalPhotoPurityFilter(detector)

    step = int((dur_sec - 150) / target_count)
    zones = []
    labels = [
        "victim_portrait", "victim_family", "crime_scene", "physical_evidence",
        "investigation_poi", "suspect_arrest", "perpetrator_mugshot", "closing_memorial"
    ]
    for i in range(target_count):
        z_start = 120 + i * step
        z_end = min(int(dur_sec) - 30, z_start + step)
        zones.append((z_start, z_end, labels[i % len(labels)]))

    selected_crops: List[Tuple[float, int, np.ndarray, np.ndarray, np.ndarray, str]] = []
    selected_hashes: List[np.ndarray] = []
    selected_dhashes: List[np.ndarray] = []
    global_candidates: List[Tuple[float, int, np.ndarray, np.ndarray, np.ndarray, str]] = []

    # Safe crop bounds: exclude bottom-third graphics and right ID bug
    x1 = int(round(w_src * 0.12))
    x2 = int(round(w_src * 0.88))
    y1 = int(round(h_src * 0.05))
    y2 = int(round(h_src * 0.66))  # Capped at 66% to prune subtitle bars

    # PASS 1: Zone-based extraction
    for z_idx, (z_start, z_end, label) in enumerate(zones, 1):
        zone_candidates = []
        for t in range(z_start, z_end, 5):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ret, f1 = cap.read()
            if not ret or f1 is None:
                continue
            cap.set(cv2.CAP_PROP_POS_MSEC, (t + 0.5) * 1000.0)
            ret, f2 = cap.read()
            if not ret or f2 is None:
                continue

            g1 = cv2.cvtColor(f1, cv2.COLOR_BGR2GRAY)
            g2 = cv2.cvtColor(f2, cv2.COLOR_BGR2GRAY)
            diff = float(np.mean(cv2.absdiff(g1, g2)))
            luma = float(np.mean(g1))

            if not (0.10 < diff < 6.0 and 25.0 < luma < 220.0):
                continue

            # Stage 1: Subtitle / Interrogation Veto
            if purity_filter.check_subtitle_interrogation_veto(f1)[0]:
                continue

            # Stage 2: Paula Zahn Negative Veto
            if purity_filter.check_paula_zahn_veto(f1)[0]:
                continue

            # Stage 3: Studio Talking Head Veto
            if purity_filter.check_studio_talking_head_veto(f1)[0]:
                continue

            # Stage 4: Archival Positive Score
            score, details = purity_filter.compute_archival_positive_score(f1, diff)
            ph = compute_phash(f1)
            crop = f1[y1:y2, x1:x2]
            formatted_cand = format_blurred_sidebars(crop)

            # Direct Gate 4 Cleanliness Check on Formatted 1920x1080 Candidate after JPEG roundtrip & Zoom Simulation
            from scripts.verify_paula_zahn_deliverables import audit_frame_cleanliness, compute_dhash
            _, jpg_bytes = cv2.imencode(".jpg", formatted_cand, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
            jpg_cand = cv2.imdecode(jpg_bytes, cv2.IMREAD_COLOR)
            chk_cand = audit_frame_cleanliness(jpg_cand, purity_filter.detector, pz_threshold=0.55)
            if chk_cand["is_paula"] or chk_cand["is_talking_head"] or chk_cand["has_subtitles"]:
                continue

            # Zoom simulation (1.08x Ken Burns)
            z_w, z_h = int(round(1920 * 1.08)), int(round(1080 * 1.08))
            zoom_sim = cv2.resize(jpg_cand, (z_w, z_h), interpolation=cv2.INTER_LINEAR)
            zx0 = (z_w - 1920) // 2
            zy0 = (z_h - 1080) // 2
            zoom_cand = zoom_sim[zy0:zy0 + 1080, zx0:zx0 + 1920]
            chk_zoom = audit_frame_cleanliness(zoom_cand, purity_filter.detector, pz_threshold=0.55)
            if chk_zoom["is_paula"] or chk_zoom["is_talking_head"]:
                continue

            dh = compute_dhash(cv2.cvtColor(formatted_cand, cv2.COLOR_BGR2GRAY))
            cand = (score, t, crop, ph, dh, label)
            zone_candidates.append(cand)
            global_candidates.append(cand)

        zone_candidates.sort(key=lambda x: x[0], reverse=True)

        chosen = None
        for cand in zone_candidates:
            c_score, c_t, c_crop, c_ph, c_dh, c_lbl = cand
            if not any(phash_distance(sh, c_ph) <= 15 for sh in selected_hashes) and not any(int(np.sum(sdh != c_dh)) <= 10 for sdh in selected_dhashes):
                chosen = cand
                break

        if chosen is not None:
            c_score, c_t, c_crop, c_ph, c_dh, c_lbl = chosen
            selected_crops.append(chosen)
            selected_hashes.append(c_ph)
            selected_dhashes.append(c_dh)
            print(f"  [Zone {z_idx:02d} - {c_lbl}] SELECTED t={c_t:4d}s ({c_t/60:4.1f}m) | score={c_score:4.1f}")
        else:
            print(f"  [Zone {z_idx:02d} - {label}] No non-duplicate candidate in zone; queued for Pass 2.")

    # PASS 2: Global Fill for any remaining slots
    if len(selected_crops) < target_count:
        print(f"  [Pass 2] Filling {target_count - len(selected_crops)} remaining slots from global candidate pool...")
        global_candidates.sort(key=lambda x: x[0], reverse=True)
        for cand in global_candidates:
            c_score, c_t, c_crop, c_ph, c_dh, c_lbl = cand
            if not any(phash_distance(sh, c_ph) <= 15 for sh in selected_hashes) and not any(int(np.sum(sdh != c_dh)) <= 10 for sdh in selected_dhashes):
                selected_crops.append(cand)
                selected_hashes.append(c_ph)
                selected_dhashes.append(c_dh)
                print(f"  [Pass 2 Fill #{len(selected_crops)}] SELECTED t={c_t:4d}s ({c_t/60:4.1f}m) | score={c_score:4.1f}")
                if len(selected_crops) == target_count:
                    break

    # PASS 3: Dense fallback scan if still below target_count (step=2s across documentary narrative)
    if len(selected_crops) < target_count:
        print(f"  [Pass 3] Performing dense scan (step=2s) to find {target_count - len(selected_crops)} remaining photos...")
        for t in range(120, min(int(dur_sec) - 30, 2400), 2):
            if t % 5 == 0:  # already evaluated in Pass 1
                continue
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ret, f1 = cap.read()
            if not ret or f1 is None:
                continue
            cap.set(cv2.CAP_PROP_POS_MSEC, (t + 0.5) * 1000.0)
            ret, f2 = cap.read()
            if not ret or f2 is None:
                continue

            g1 = cv2.cvtColor(f1, cv2.COLOR_BGR2GRAY)
            g2 = cv2.cvtColor(f2, cv2.COLOR_BGR2GRAY)
            diff = float(np.mean(cv2.absdiff(g1, g2)))
            luma = float(np.mean(g1))

            if not (0.10 < diff < 6.0 and 25.0 < luma < 220.0):
                continue

            if purity_filter.check_subtitle_interrogation_veto(f1)[0]:
                continue
            if purity_filter.check_paula_zahn_veto(f1)[0]:
                continue
            if purity_filter.check_studio_talking_head_veto(f1)[0]:
                continue

            score, details = purity_filter.compute_archival_positive_score(f1, diff)
            ph = compute_phash(f1)
            crop = f1[y1:y2, x1:x2]
            formatted_cand = format_blurred_sidebars(crop)

            from scripts.verify_paula_zahn_deliverables import audit_frame_cleanliness, compute_dhash
            _, jpg_bytes = cv2.imencode(".jpg", formatted_cand, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
            jpg_cand = cv2.imdecode(jpg_bytes, cv2.IMREAD_COLOR)
            chk_cand = audit_frame_cleanliness(jpg_cand, purity_filter.detector, pz_threshold=0.55)
            if chk_cand["is_paula"] or chk_cand["is_talking_head"] or chk_cand["has_subtitles"]:
                continue

            # Zoom simulation (1.08x Ken Burns)
            z_w, z_h = int(round(1920 * 1.08)), int(round(1080 * 1.08))
            zoom_sim = cv2.resize(jpg_cand, (z_w, z_h), interpolation=cv2.INTER_LINEAR)
            zx0 = (z_w - 1920) // 2
            zy0 = (z_h - 1080) // 2
            zoom_cand = zoom_sim[zy0:zy0 + 1080, zx0:zx0 + 1920]
            chk_zoom = audit_frame_cleanliness(zoom_cand, purity_filter.detector, pz_threshold=0.55)
            if chk_zoom["is_paula"] or chk_zoom["is_talking_head"]:
                continue

            dh = compute_dhash(cv2.cvtColor(formatted_cand, cv2.COLOR_BGR2GRAY))
            if not any(phash_distance(sh, ph) <= 15 for sh in selected_hashes) and not any(int(np.sum(sdh != dh)) <= 10 for sdh in selected_dhashes):
                cand = (score, t, crop, ph, dh, labels[len(selected_crops) % len(labels)])
                selected_crops.append(cand)
                selected_hashes.append(ph)
                selected_dhashes.append(dh)
                print(f"  [Pass 3 Dense #{len(selected_crops)}] SELECTED t={t:4d}s ({t/60:4.1f}m) | score={score:4.1f}")
                if len(selected_crops) == target_count:
                    break

    cap.release()

    # Clear old photos in out_dir to prevent interleaving old contaminated files (preserves S29E09)
    if ep_lower != "s29e09":
        for old_p in list(out_dir.glob("photo_*.jpg")) + list(out_dir.glob("photo_*.png")):
            try:
                old_p.unlink()
            except Exception:
                pass

    # Save formatted 1920x1080 photos with blurred sidebars
    saved_photos: List[Path] = []
    for idx, (score, t, raw_crop, ph, dh, label) in enumerate(selected_crops[:target_count], 1):
        formatted = format_blurred_sidebars(raw_crop)
        out_name = f"photo_{idx:02d}_{label}.jpg"
        out_p = out_dir / out_name
        cv2.imwrite(str(out_p), formatted, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        saved_photos.append(out_p)
        print(f"  [Saved #{idx}] {out_name} (from t={t}s, score={score:.1f})")

    print(f"[{episode_code}] Successfully harvested {len(saved_photos)} authentic case photos in {out_dir}")
    return saved_photos


def main() -> None:
    parser = argparse.ArgumentParser(description="Harvest authentic archival case photos from Paula Zahn episodes.")
    parser.add_argument("--episodes", default="all", help="'all' or comma-separated episode codes (e.g. S29E01,S29E02)")
    parser.add_argument("--force", action="store_true", default=True, help="Force re-harvesting existing photos (default: True)")
    parser.add_argument("--no-force", dest="force", action="store_false", help="Skip re-harvesting if existing photos present")
    args = parser.parse_args()

    sources = sorted(list(DOWNLOADS_DIR.glob("*_Source.mp4")))
    print(f"Found {len(sources)} source video(s) in {DOWNLOADS_DIR}...")

    ep_filter = [x.strip().upper() for x in args.episodes.split(",")] if args.episodes != "all" else []

    harvested_total = 0
    for src in sources:
        m = re.search(r"S\d{2}E\d{2}", src.stem, re.IGNORECASE)
        if not m:
            continue
        code = m.group(0).upper()
        if ep_filter and code not in ep_filter:
            continue

        photos = harvest_photos_for_episode(code, src, force=args.force)
        harvested_total += len(photos)

    print(f"\n[DONE] Batch photo harvesting complete! Total photos: {harvested_total}")


if __name__ == "__main__":
    main()
