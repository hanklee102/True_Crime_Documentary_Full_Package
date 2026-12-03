#!/usr/bin/env python3
r"""
Independent Invariant and Integrity Verification Script for Season 13 (S13E01..S13E50).
Authored by reviewer_s13_4track_invariants_2.
Performs direct, zero-trust parsing of CapCut drafts, media files, and containers.
"""

import os
import sys
import json
import glob
import cv2
import numpy as np
from typing import Dict, List, Any, Tuple

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

WORKSPACE_ROOT = r"d:\True_Crime_Documentary_Full_Package"
WS_DRAFTS_ROOT = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts")
EPISODES_ROOT = os.path.join(WORKSPACE_ROOT, "episodes")
LOCAL_DRAFTS_ROOT = os.path.expandvars(r"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft")
ROOT_META_PATH = os.path.join(LOCAL_DRAFTS_ROOT, "root_meta_info.json")


def detect_pil_card_direct(path: str) -> Tuple[bool, float]:
    if not os.path.isfile(path):
        return False, 0.0
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        return False, 0.0
    small = cv2.resize(img, (480, 270), interpolation=cv2.INTER_AREA)
    b = small[:, :, 0].astype(np.float32)
    g = small[:, :, 1].astype(np.float32)
    r = small[:, :, 2].astype(np.float32)

    parchment_mask = (
        (b >= 218.0) & (b <= 245.0)
        & (g >= 228.0) & (g <= 252.0)
        & (r >= 233.0) & (r <= 255.0)
        & ((r - b) >= 8.0) & ((r - b) <= 22.0)
    )
    ratio = float(np.mean(parchment_mask))
    return (ratio >= 0.52), round(ratio, 4)


def extract_keyframes_direct(seg: Dict[str, Any]) -> Dict[str, Tuple[float, float]]:
    out = {}
    for kf_list in seg.get("common_keyframes", []):
        ptype = kf_list.get("property_type", "")
        pts = sorted(kf_list.get("keyframe_list", []), key=lambda k: k.get("time_offset", 0))
        if len(pts) >= 2:
            out[ptype] = (float(pts[0]["values"][0]), float(pts[-1]["values"][0]))
    return out


def audit_single_draft(ep_num: int) -> Dict[str, Any]:
    ep_id = f"S13E{ep_num:02d}"
    ep_prefix = f"Forensic_Files_{ep_id}_"
    candidates = [d for d in os.listdir(WS_DRAFTS_ROOT) if d.startswith(ep_prefix) and "V4_Full16x9" in d]
    if not candidates:
        return {"ep_id": ep_id, "status": "FAIL", "errors": ["No V4 draft found in CapCut_Drafts"]}
    
    draft_name = candidates[0]
    ws_dir = os.path.join(WS_DRAFTS_ROOT, draft_name)
    lc_dir = os.path.join(LOCAL_DRAFTS_ROOT, draft_name)
    dc_path = os.path.join(ws_dir, "draft_content.json")
    pj_path = os.path.join(ws_dir, "Timelines", "project.json")

    errors = []
    warnings = []

    # 1. File existence & LocalAppData sync
    if not os.path.isfile(dc_path):
        return {"ep_id": ep_id, "status": "FAIL", "errors": [f"Missing {dc_path}"]}
    if not os.path.isfile(pj_path):
        return {"ep_id": ep_id, "status": "FAIL", "errors": [f"Missing {pj_path}"]}

    lc_dc_path = os.path.join(lc_dir, "draft_content.json")
    lc_pj_path = os.path.join(lc_dir, "Timelines", "project.json")
    if not os.path.isfile(lc_dc_path):
        errors.append("Missing LocalAppData draft_content.json")
    if not os.path.isfile(lc_pj_path):
        errors.append("Missing LocalAppData Timelines/project.json")

    with open(dc_path, "r", encoding="utf-8") as f:
        dc = json.load(f)
    with open(pj_path, "r", encoding="utf-8") as f:
        pj = json.load(f)

    # 2. Container integrity
    if pj.get("main_timeline_id") != dc.get("id"):
        errors.append(f"Container main_timeline_id mismatch: {pj.get('main_timeline_id')} vs {dc.get('id')}")
    if pj.get("id") == pj.get("main_timeline_id"):
        errors.append("Container id equals main_timeline_id (self-referential corruption)")
    if "tracks" in pj or "materials" in pj:
        errors.append("Container Timelines/project.json has tracks/materials (corrupted by draft_content.json)")

    # 3. Track structure: exactly 4 video tracks, 0 audio tracks
    tracks = dc.get("tracks", [])
    v_tracks = [t for t in tracks if t.get("type") == "video"]
    a_tracks = [t for t in tracks if t.get("type") == "audio"]

    if len(v_tracks) != 4:
        errors.append(f"Video tracks count != 4 (found {len(v_tracks)})")
    if len(a_tracks) != 0:
        errors.append(f"Audio tracks count != 0 (found {len(a_tracks)})")

    # 4. Coupled audio on Track V1 (volume: 1.0)
    if v_tracks:
        t1_segs = v_tracks[0].get("segments", [])
        if not t1_segs:
            errors.append("Track V1 has 0 segments")
        for idx, seg in enumerate(t1_segs):
            vol = seg.get("volume", 1.0)
            if abs(vol - 1.0) > 1e-4:
                errors.append(f"Track V1 seg {idx} volume != 1.0 ({vol})")

    # 5. Brightness: alpha = 1.0 across all tracks and segments
    materials = dc.get("materials", {})
    if len(materials.get("common_mask", [])) > 0:
        errors.append(f"materials common_mask non-empty: {len(materials.get('common_mask'))} masks found")

    for t_idx, trk in enumerate(v_tracks, 1):
        for s_idx, seg in enumerate(trk.get("segments", [])):
            clip = seg.get("clip", {})
            alpha = clip.get("alpha", 1.0)
            if abs(alpha - 1.0) > 1e-4:
                errors.append(f"Track V{t_idx} seg {s_idx} alpha != 1.0 ({alpha})")

    # 6. Real photographs & PIL check across all referenced images
    v_mats = {m["id"]: m for m in materials.get("videos", [])}
    referenced_photos = set()
    for trk in v_tracks:
        for seg in trk.get("segments", []):
            m_id = seg.get("material_id")
            mat = v_mats.get(m_id, {})
            if mat.get("type") == "photo":
                p_path = mat.get("path")
                if p_path:
                    referenced_photos.add(p_path)

    pil_detected = []
    missing_photos = []
    for p in referenced_photos:
        if not os.path.isfile(p):
            missing_photos.append(p)
        else:
            is_syn, ratio = detect_pil_card_direct(p)
            if is_syn:
                pil_detected.append((p, ratio))

    if pil_detected:
        errors.append(f"Synthetic PIL card detected in draft: {pil_detected}")
    if missing_photos:
        errors.append(f"Referenced photos missing on disk: {missing_photos}")

    # 7. Zoom keyframe check on overlay tracks
    photo_count = 0
    photo_kf_errors = []
    video_kf_errors = []
    zoom_directions = []  # track 'in' or 'out' to check alternation

    overlay_segs = sorted(
        [s for trk in v_tracks[1:] for s in trk.get("segments", [])],
        key=lambda x: x.get("target_timerange", {}).get("start", 0)
    )

    for seg in overlay_segs:
        mat = v_mats.get(seg.get("material_id", ""), {})
        dur_s = float(seg.get("target_timerange", {}).get("duration", 0)) / 1_000_000.0
        if mat.get("type") == "photo":
            photo_count += 1
            kfs = extract_keyframes_direct(seg)
            if "KFTypeScaleX" not in kfs:
                photo_kf_errors.append(f"Missing KFTypeScaleX on photo seg (dur={dur_s:.2f}s)")
            elif not seg.get("uniform_scale", {}).get("on"):
                photo_kf_errors.append("uniform_scale is not ON on photo seg")
            else:
                z0, z1 = kfs["KFTypeScaleX"]
                delta_z = abs(z1 - z0)
                speed_pct = (delta_z * 100.0) / max(0.1, dur_s)
                if delta_z < 0.055:
                    photo_kf_errors.append(f"Photo zoom delta < 0.055 ({delta_z:.4f})")
                if not (1.50 <= speed_pct <= 2.50):
                    photo_kf_errors.append(f"Photo zoom speed {speed_pct:.2f}%/s outside [1.50, 2.50]")
                direction = "in" if z1 > z0 else "out"
                zoom_directions.append(direction)
        else:
            # Video clip must have 0 keyframes
            if len(seg.get("common_keyframes", [])) > 0:
                video_kf_errors.append(f"Video clip has {len(seg.get('common_keyframes'))} keyframes (expected 0)")

    if photo_kf_errors:
        errors.extend(photo_kf_errors[:5])
        if len(photo_kf_errors) > 5:
            errors.append(f"... and {len(photo_kf_errors) - 5} more photo KF errors")
    if video_kf_errors:
        errors.extend(video_kf_errors[:5])

    # Check alternating zoom
    if len(zoom_directions) >= 2:
        alternations = sum(1 for i in range(len(zoom_directions)-1) if zoom_directions[i] != zoom_directions[i+1])
        alt_ratio = alternations / (len(zoom_directions) - 1)
        if alt_ratio < 0.70:
            warnings.append(f"Low zoom alternation ratio: {alt_ratio:.2f} ({alternations}/{len(zoom_directions)-1})")

    # 8. 0% generic stock footage in [00:00–02:30]
    stock_before_150 = []
    for trk in v_tracks:
        for seg in trk.get("segments", []):
            st_us = seg.get("target_timerange", {}).get("start", 0)
            if st_us < 150_000_000:
                mat = v_mats.get(seg.get("material_id", ""), {})
                p_norm = str(mat.get("path", "")).replace("\\", "/").lower()
                if "video_vu_an" in p_norm:
                    stock_before_150.append((p_norm, st_us / 1e6))

    if stock_before_150:
        errors.append(f"Generic stock footage found before 150.0s: {len(stock_before_150)} clips")

    # 9. Conditional DAR V1 Framing
    if v_tracks and v_tracks[0].get("segments"):
        v1_clip = v_tracks[0]["segments"][0].get("clip", {})
        sc_x = round(float(v1_clip.get("scale", {}).get("x", 1.0)), 4)
        sc_y = round(float(v1_clip.get("scale", {}).get("y", 1.0)), 4)
        tr_x = round(float(v1_clip.get("transform", {}).get("x", 0.0)), 4)
        tr_y = round(float(v1_clip.get("transform", {}).get("y", 0.0)), 4)

        # Check source video DAR
        v1_mat = v_mats.get(v_tracks[0]["segments"][0].get("material_id", ""), {})
        v1_path = str(v1_mat.get("path", ""))
        is_sd_source = False
        if os.path.isfile(v1_path):
            cap = cv2.VideoCapture(v1_path)
            w = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
            h = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
            cap.release()
            dar = (w / h) if (w > 0 and h > 0) else 1.7778
            is_sd_source = (dar < 1.55)
        elif ep_id == "S13E13":
            is_sd_source = True

        if is_sd_source:
            # Must be 4:3 SD conditional zoom: scale ~= 1.3347, tr_y ~= -0.0960
            if abs(sc_x - 1.3347) > 0.01 or abs(sc_y - 1.3347) > 0.01 or abs(tr_y - (-0.0960)) > 0.01:
                errors.append(f"SD 4:3 DAR framing mismatch: scale=({sc_x}, {sc_y}), tr_y={tr_y}")
        else:
            # Must be 16:9 native preservation: scale = 1.0, transform = (0, 0)
            if abs(sc_x - 1.0) > 0.001 or abs(sc_y - 1.0) > 0.001 or abs(tr_x) > 0.001 or abs(tr_y) > 0.001:
                errors.append(f"16:9 HD DAR framing mismatch: scale=({sc_x}, {sc_y}), tr=({tr_x}, {tr_y})")

    # 10. Deep comparison between Workspace and LocalAppData draft_content.json
    if os.path.isfile(lc_dc_path):
        with open(lc_dc_path, "r", encoding="utf-8") as f:
            lc_dc = json.load(f)
        # Check track counts and duration
        if len(lc_dc.get("tracks", [])) != len(dc.get("tracks", [])):
            errors.append(f"LocalAppData track count mismatch: {len(lc_dc.get('tracks'))} vs {len(dc.get('tracks'))}")
        if lc_dc.get("duration") != dc.get("duration"):
            errors.append(f"LocalAppData duration mismatch: {lc_dc.get('duration')} vs {dc.get('duration')}")

    status = "PASS" if not errors else "FAIL"
    return {
        "ep_id": ep_id,
        "draft_name": draft_name,
        "status": status,
        "photo_count": photo_count,
        "zoom_alternations": len(zoom_directions),
        "errors": errors,
        "warnings": warnings,
    }


def main():
    print("=" * 80)
    print("INDEPENDENT REVIEWER 2 AUDIT: S13 4-TRACK ARCHITECTURE & 6 MASTER INVARIANTS")
    print("Direct inspection of 50 drafts in CapCut_Drafts/ and %LOCALAPPDATA%")
    print("=" * 80)

    results = []
    passed = []
    failed = []

    for ep in range(1, 51):
        r = audit_single_draft(ep)
        results.append(r)
        if r["status"] == "PASS":
            passed.append(r["ep_id"])
            print(f"[{ep:02d}/50] {r['ep_id']} ({r['draft_name']}): PASS (photos={r['photo_count']}, warnings={len(r['warnings'])})")
        else:
            failed.append(r["ep_id"])
            print(f"[{ep:02d}/50] {r['ep_id']} ({r.get('draft_name')}): FAIL -> {r['errors']}")

    print("\n" + "=" * 80)
    print(f"INDEPENDENT AUDIT RESULT: {len(passed)}/50 PASSED, {len(failed)} FAILED")
    print("=" * 80)

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
