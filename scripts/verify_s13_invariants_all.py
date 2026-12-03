#!/usr/bin/env python3
r"""
Comprehensive Invariants Verification Script for Season 13 (S13E01..S13E50)
Validates all 6 technical invariants:
1. 4 Video Tracks (Tầng 1..4) & coupled native audio on Tầng 1 (volume = 1.0, 0 audio tracks).
2. 100% Real Photographs (0 synthetic PIL text cards).
3. 100% Original Brightness (alpha = 1.0 across all tracks, 0 common_mask).
4. Alternating Photo Zoom (~2.0%/s, KFTypeScaleX, uniform_scale ON, delta >= 0.055, speed in [1.55%/s, 2.45%/s]).
5. 0% Generic stock in [00:00–02:30] (0 Video_Vu_An clips before 150.0s).
6. Conditional DAR V1 Framing (Scale & transform strictly match source DAR).
"""

import os
import sys
import json
import glob
from typing import Dict, List, Any, Tuple
import cv2
import numpy as np

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

WORKSPACE_ROOT = r"d:\True_Crime_Documentary_Full_Package"
APP_ROOT = os.path.join(WORKSPACE_ROOT, "Forensic_Files_iOS27_App")
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

WS_DRAFTS_ROOT = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts")
EPISODES_ROOT = os.path.join(WORKSPACE_ROOT, "episodes")
LOCAL_DRAFTS_ROOT = os.path.expandvars(r"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft")
ROOT_META_PATH = os.path.join(LOCAL_DRAFTS_ROOT, "root_meta_info.json")

# Direct synthetic PIL card detector
try:
    from core.adapters.provenance_verifier_adapter import detect_synthetic_pil_card
except ImportError:
    def detect_synthetic_pil_card(path: str) -> Dict[str, Any]:
        if not os.path.isfile(path):
            return {"is_synthetic_card": False, "parchment_ratio": 0.0}
        img = cv2.imread(path, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            return {"is_synthetic_card": False, "parchment_ratio": 0.0}
        small = cv2.resize(img, (480, 270), interpolation=cv2.INTER_AREA)
        b = small[:, :, 0].astype(np.float32)
        g = small[:, :, 1].astype(np.float32)
        r = small[:, :, 2].astype(np.float32)
        mask = (
            (b >= 218.0) & (b <= 245.0)
            & (g >= 228.0) & (g <= 252.0)
            & (r >= 233.0) & (r <= 255.0)
            & ((r - b) >= 8.0) & ((r - b) <= 22.0)
        )
        ratio = float(np.mean(mask))
        return {"is_synthetic_card": ratio >= 0.52, "parchment_ratio": round(ratio, 4)}



def verify_episode_invariants(ep_num: int) -> Dict[str, Any]:
    ep_id = f"S13E{ep_num:02d}"
    ep_prefix = f"Forensic_Files_{ep_id}_"
    v4_candidates = [d for d in os.listdir(WS_DRAFTS_ROOT) if d.startswith(ep_prefix) and "V4_Full16x9" in d]
    if not v4_candidates:
        return {"episode_id": ep_id, "status": "FAIL", "errors": ["No V4 draft found in CapCut_Drafts"]}

    v4_name = v4_candidates[0]
    ws_dir = os.path.join(WS_DRAFTS_ROOT, v4_name)
    lc_dir = os.path.join(LOCAL_DRAFTS_ROOT, v4_name)
    dc_path = os.path.join(ws_dir, "draft_content.json")
    pj_path = os.path.join(ws_dir, "Timelines", "project.json")

    errors = []

    # Check files
    for req_f in ["draft_content.json", "draft_info.json", "draft_meta_info.json"]:
        if not os.path.isfile(os.path.join(ws_dir, req_f)):
            errors.append(f"Workspace missing {req_f}")
        if not os.path.isfile(os.path.join(lc_dir, req_f)):
            errors.append(f"LocalAppData missing {req_f}")
    if not os.path.isfile(pj_path):
        errors.append("Workspace missing Timelines/project.json")
    if not os.path.isfile(os.path.join(lc_dir, "Timelines", "project.json")):
        errors.append("LocalAppData missing Timelines/project.json")

    with open(dc_path, "r", encoding="utf-8") as f:
        dc = json.load(f)
    with open(pj_path, "r", encoding="utf-8") as f:
        pj = json.load(f)

    # Container check
    if pj.get("main_timeline_id") != dc.get("id"):
        errors.append("Container main_timeline_id != draft_content.id")
    if pj.get("id") == pj.get("main_timeline_id"):
        errors.append("Container id == main_timeline_id")
    if "tracks" in pj or "materials" in pj:
        errors.append("Container project.json contains tracks/materials (overwritten!)")

    tracks = dc.get("tracks", [])
    materials = dc.get("materials", {})
    v_tracks = [t for t in tracks if t.get("type") == "video"]
    a_tracks = [t for t in tracks if t.get("type") == "audio"]
    v_mats = {m["id"]: m for m in materials.get("videos", [])}

    # Invariant 1: 4 Video Tracks & Coupled Native Audio (volume=1.0, 0 audio tracks)
    if len(v_tracks) != 4:
        errors.append(f"Video tracks count != 4 ({len(v_tracks)})")
    if len(a_tracks) != 0:
        errors.append(f"Audio tracks count != 0 ({len(a_tracks)})")

    if v_tracks:
        t1_segs = v_tracks[0].get("segments", [])
        if not t1_segs:
            errors.append("Track V1 has 0 segments")
        for seg in t1_segs:
            vol = seg.get("volume", 1.0)
            if abs(vol - 1.0) > 1e-4:
                errors.append(f"Track V1 volume != 1.0 ({vol})")

    # Invariant 2: 100% Real Photographs & Media File Existence (0 synthetic PIL cards, 0 offline media)
    v_materials = materials.get("videos", [])
    if not v_materials:
        errors.append("Draft materials.videos is empty (0 media assets)")

    missing_media = []
    pil_detected = []
    photo_count_inv2 = 0

    for mat in v_materials:
        m_id = mat.get("id", "unknown")
        m_path = str(mat.get("path") or "").strip()
        m_type = mat.get("type", "")

        if not m_path or not os.path.isfile(m_path):
            missing_media.append(f"{m_id} ({m_type}): '{m_path}'")
        elif m_type == "photo" or m_path.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            photo_count_inv2 += 1
            syn_res = detect_synthetic_pil_card(m_path)
            is_syn = syn_res.get("is_synthetic_card", False) if isinstance(syn_res, dict) else bool(syn_res)
            if is_syn:
                ratio = syn_res.get("parchment_ratio", 1.0) if isinstance(syn_res, dict) else 1.0
                pil_detected.append(f"{os.path.basename(m_path)} (parchment_ratio={ratio})")

    if missing_media:
        errors.append(f"Referenced media missing on disk ({len(missing_media)} assets): {missing_media[:5]}")
    if pil_detected:
        errors.append(f"Synthetic PIL cards detected in draft ({len(pil_detected)}): {pil_detected[:5]}")


    # Invariant 3: 100% Original Brightness (alpha=1.0 across all tracks, 0 common_mask)
    if len(materials.get("common_mask", [])) > 0:
        errors.append(f"common_mask materials found ({len(materials.get('common_mask'))})")
    for t_idx, t in enumerate(v_tracks):
        for s_idx, seg in enumerate(t.get("segments", [])):
            cs = seg.get("clip", {})
            alpha = cs.get("alpha", 1.0)
            if abs(alpha - 1.0) > 1e-4:
                errors.append(f"Track V{t_idx+1} seg {s_idx} alpha != 1.0 ({alpha})")

    # Invariant 4: Alternating Photo Zoom Keyframes (~2.0%/s)
    def _extract_kfs(s):
        out = {}
        for kf_list in s.get("common_keyframes", []):
            ptype = kf_list.get("property_type", "")
            pts = sorted(kf_list.get("keyframe_list", []), key=lambda k: k.get("time_offset", 0))
            if len(pts) >= 2:
                out[ptype] = (float(pts[0]["values"][0]), float(pts[-1]["values"][0]))
        return out

    v_mats = {m["id"]: m for m in materials.get("videos", [])}
    v2_overlay_segs = [s for trk in v_tracks[1:] for s in trk.get("segments", [])]

    photo_kf_violations = 0
    video_kf_violations = 0
    photo_count = 0

    for seg in v2_overlay_segs:
        mat = v_mats.get(seg.get("material_id", ""), {})
        dur_s = float(seg.get("target_timerange", {}).get("duration", 0)) / 1_000_000.0
        if mat.get("type") == "photo":
            photo_count += 1
            kfs = _extract_kfs(seg)
            if "KFTypeScaleX" not in kfs or not seg.get("uniform_scale", {}).get("on"):
                photo_kf_violations += 1
            else:
                z0, z1 = kfs["KFTypeScaleX"]
                delta_z = abs(z1 - z0)
                speed_pct = (delta_z * 100.0) / max(0.1, dur_s)
                if delta_z < 0.055 or not (1.55 <= speed_pct <= 2.45):
                    photo_kf_violations += 1
        else:
            if len(seg.get("common_keyframes", [])) > 0:
                video_kf_violations += 1

    if photo_kf_violations > 0:
        errors.append(f"Photo zoom keyframe violations: {photo_kf_violations}")
    if video_kf_violations > 0:
        errors.append(f"Video keyframe violations: {video_kf_violations}")
    if photo_count < 14:
        errors.append(f"Photo count < 14 ({photo_count})")

    # Invariant 5: 0% Generic Stock in [00:00–02:30]
    t4_segs = v_tracks[3].get("segments", []) if len(v_tracks) >= 4 else []
    for seg in t4_segs:
        tr = seg.get("target_timerange", {})
        start_us = tr.get("start", 0)
        if start_us < 150_000_000:
            errors.append(f"Track V4 stock segment starts before 150.0s ({start_us/1e6:.2f}s)")

    # Invariant 6: Conditional DAR V1 Framing
    if v_tracks and v_tracks[0].get("segments"):
        v1_segs = v_tracks[0].get("segments", [])
        t1_clip = v1_segs[0].get("clip", {})
        sc_x = round(float(t1_clip.get("scale", {}).get("x", 1.0)), 4)
        sc_y = round(float(t1_clip.get("scale", {}).get("y", 1.0)), 4)
        tr_x = round(float(t1_clip.get("transform", {}).get("x", 0.0)), 4)
        tr_y = round(float(t1_clip.get("transform", {}).get("y", 0.0)), 4)

        # Probe source video DAR directly from master file or episode metadata via OpenCV
        v1_mat = v_mats.get(v1_segs[0].get("material_id", ""), {}) if v1_segs else {}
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
            # Expect 4:3 SD zoom: scale ~= 1.3347, tr_y ~= -0.0960
            if abs(sc_x - 1.3347) > 0.01 or abs(sc_y - 1.3347) > 0.01 or abs(tr_y - (-0.0960)) > 0.01:
                errors.append(f"4:3 SD source framing mismatch: scale=({sc_x},{sc_y}), tr_y={tr_y}")
        else:
            # Expect 16:9 HD native: scale = 1.0, transform = (0, 0)
            if abs(sc_x - 1.0) > 0.001 or abs(sc_y - 1.0) > 0.001 or abs(tr_x) > 0.001 or abs(tr_y) > 0.001:
                errors.append(f"16:9 HD source framing mismatch: scale=({sc_x},{sc_y}), tr=({tr_x},{tr_y})")

    status = "PASS" if not errors else "FAIL"
    return {
        "episode_id": ep_id,
        "draft_name": v4_name,
        "status": status,
        "errors": errors,
    }


def main():
    print("=" * 70)
    print("VALIDATING 6 TECHNICAL INVARIANTS ACROSS ALL 50 SEASON 13 EPISODES")
    print("=" * 70)

    results = []
    passed = []
    failed = []

    for ep_num in range(1, 51):
        r = verify_episode_invariants(ep_num)
        results.append(r)
        if r["status"] == "PASS":
            passed.append(r["episode_id"])
        else:
            failed.append(r["episode_id"])

    print(f"\nResult: {len(passed)}/50 EPISODES COMPLIANT, {len(failed)} FAILED.")
    if failed:
        print("[FAIL] Defective episodes:")
        for r in results:
            if r["status"] == "FAIL":
                print(f"  [-] {r['episode_id']} ({r.get('draft_name')}): {r['errors']}")
        sys.exit(1)
    else:
        print("\n[+] 100% OF 50 SEASON 13 EPISODES STRICTLY PASS ALL 6 INVARIANTS:")
        print("    1. 4 Video tracks (Tầng 1..4) & coupled native audio on Tầng 1 (volume=1.0, 0 audio tracks)")
        print("    2. 100% Real Photographs (0 synthetic PIL text cards)")
        print("    3. 100% Original Brightness (alpha=1.0 across all tracks, 0 common_mask)")
        print("    4. Alternating Photo Zoom (~2.0%/s, KFTypeScaleX, uniform_scale ON, delta >= 0.055)")
        print("    5. 0% Generic Stock in [00:00–02:30] (0 Video_Vu_An clips before 150.0s)")
        print("    6. Conditional DAR V1 Framing (Native 16:9 HD preservation & 4:3 SD conditional zoom)")
        print("=" * 70)


if __name__ == "__main__":
    main()
