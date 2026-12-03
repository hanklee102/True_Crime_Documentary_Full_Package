r"""
Adversarial Empirical Challenge Suite for Forensic Files S13E01 ("Frozen Assets")
Milestone 6 Challenger 1 Verification Harness

Empirically challenges and stress-tests the 8 Quantitative Production Gates:
1. Zero synthetic text cards across all 40 case photos in boi_canh/, chung_cu_phap_y/,
   nhan_chung_dieu_tra/, nan_nhan/, hung_thu/ (1080p, pHash > 10, 0 PIL cards).
2. Track V1 framing: native 16:9 HD scale 1.0, transform (0,0), volume 1.0, alpha 1.0.
3. Pacing: 6 transitions in [0..20s] and 0 after 20.0s; 0% generic stock in [0..150s].
4. Witness cutaways: probe all 27 uncovered Track V1 windows after 150s, ensuring every
   single window is strictly 2.0s–4.0s (1.95s <= d <= 4.05s) and separation >= 2.2s.
5. Alternating photo zoom: probe all 36 photo segments on Track V3 for balanced
   In/Out zoom keyframes at ~2.0%/s (0.0155 <= rate <= 0.0245); 0 keyframes on video.
6. Strict Boolean AND across all 8 gates: Verdict = \bigwedge_{i=1}^8 Gate_i.
7. YouTube packaging & thumbnail invariants (@AmericanMonster-h7y standard).
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Set, Tuple

import cv2
import numpy as np
from PIL import Image
import pytest

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_ROOT = os.path.join(PKG_ROOT, "Forensic_Files_iOS27_App")
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from core.adapters.provenance_verifier_adapter import (
    detect_synthetic_pil_card,
    measure_physical_consistency_metrics,
)

EPISODE_ID = "S13E01"
EPISODE_DIR = os.path.join(PKG_ROOT, "episodes", EPISODE_ID)
DRAFT_NAME = "Forensic_Files_S13E01_FrozenAssets_V4_Full16x9_20m10s"
WORKSPACE_DRAFT_DIR = os.path.join(PKG_ROOT, "CapCut_Drafts", DRAFT_NAME)
WORKSPACE_DRAFT_JSON = os.path.join(WORKSPACE_DRAFT_DIR, "draft_content.json")

LOCAL_APPDATA = os.environ.get("LOCALAPPDATA", "")
LOCAL_DRAFT_JSON = os.path.join(
    LOCAL_APPDATA,
    "CapCut",
    "User Data",
    "Projects",
    "com.lveditor.draft",
    DRAFT_NAME,
    "draft_content.json",
)


def compute_dhash_64(img_bgr: np.ndarray) -> int:
    """Computes standard 64-bit difference hash."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    val = 0
    for b in diff.flatten():
        val = (val << 1) | int(b)
    return val


def hamming_distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


# ==============================================================================
# FIXTURES
# ==============================================================================
@pytest.fixture(scope="module")
def draft_content() -> Dict[str, Any]:
    assert os.path.isfile(WORKSPACE_DRAFT_JSON), f"Workspace draft content missing: {WORKSPACE_DRAFT_JSON}"
    with open(WORKSPACE_DRAFT_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def local_draft_content() -> Dict[str, Any]:
    assert os.path.isfile(LOCAL_DRAFT_JSON), f"Local AppData draft content missing: {LOCAL_DRAFT_JSON}"
    with open(LOCAL_DRAFT_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def all_case_photos() -> List[str]:
    photo_dirs = [
        os.path.join(EPISODE_DIR, "nan_nhan"),
        os.path.join(EPISODE_DIR, "hung_thu"),
        os.path.join(EPISODE_DIR, "boi_canh"),
        os.path.join(EPISODE_DIR, "chung_cu_phap_y"),
        os.path.join(EPISODE_DIR, "nhan_chung_dieu_tra"),
    ]
    photos = []
    for d in photo_dirs:
        assert os.path.isdir(d), f"Case photo directory missing: {d}"
        for ext in ("*.jpg", "*.jpeg", "*.png"):
            photos.extend(glob.glob(os.path.join(d, ext)))
    return sorted(photos)


# ==============================================================================
# GATE 1: EMPIRICAL PHOTO AUDIT & ZERO SYNTHETIC CARDS
# ==============================================================================
def test_gate1_all_40_case_photos_purity(all_case_photos: List[str]):
    """
    Empirically audit all 40 case photos across the 5 canonical subfolders:
    - Assert exactly 40 case photos exist.
    - Assert each photo is valid 1920x1080 (16:9).
    - Assert 0 synthetic PIL cards (detect_synthetic_pil_card is False).
    - Assert physical consistency (sigma_color >= 6.0, kappa_grad <= 15.0).
    - Assert all pairwise dHash distances > 10 (zero duplicates/near-duplicates).
    """
    assert len(all_case_photos) == 40, (
        f"Expected exactly 40 case photos across 5 subfolders, found {len(all_case_photos)}"
    )

    hashes: List[Tuple[str, int]] = []
    synthetic_detected = []
    dimension_violations = []
    consistency_violations = []

    for photo_path in all_case_photos:
        assert os.path.isfile(photo_path), f"Photo file not found: {photo_path}"
        assert os.path.getsize(photo_path) > 20_000, f"Suspiciously small photo: {photo_path}"

        img_bgr = cv2.imread(photo_path)
        assert img_bgr is not None, f"Failed to decode image with OpenCV: {photo_path}"
        h, w = img_bgr.shape[:2]
        if (w, h) != (1920, 1080):
            dimension_violations.append((photo_path, w, h))

        # Check synthetic card
        res = detect_synthetic_pil_card(photo_path)
        if isinstance(res, dict) and res.get("is_synthetic_card", False):
            synthetic_detected.append((photo_path, res))
        elif isinstance(res, bool) and res:
            synthetic_detected.append((photo_path, res))

        # Measure physical consistency
        metrics = measure_physical_consistency_metrics(img_bgr)
        sigma = metrics.get("sigma_color", 0.0)
        kappa = metrics.get("kappa_grad", 99.0)
        if sigma < 6.0 or kappa > 15.0:
            consistency_violations.append((photo_path, sigma, kappa))

        # Collect hash
        hval = compute_dhash_64(img_bgr)
        hashes.append((photo_path, hval))

    assert not dimension_violations, f"Found photos not 1920x1080: {dimension_violations}"
    assert not synthetic_detected, f"Detected synthetic PIL text cards: {synthetic_detected}"
    assert not consistency_violations, f"Physical consistency violations: {consistency_violations}"

    # Pairwise hash check
    min_dist = 999
    min_pair = None
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            d = hamming_distance(hashes[i][1], hashes[j][1])
            if d < min_dist:
                min_dist = d
                min_pair = (hashes[i][0], hashes[j][0])

    assert min_dist > 10, f"Pairwise dHash collision <= 10: dist={min_dist} for pair {min_pair}"


# ==============================================================================
# GATE 2: TRACK V1 FRAMING & COUPLED AUDIO ON DISK
# ==============================================================================
def test_gate2_track_v1_native_framing_and_coupled_audio(
    draft_content: Dict[str, Any], local_draft_content: Dict[str, Any]
):
    """
    Empirically inspect Track V1 framing in both Workspace and Local AppData drafts:
    - 4 video tracks (Tầng 1..4), 0 audio tracks.
    - Track V1 scale == 1.0 (Native 16:9 HD, no 133% zoom).
    - Track V1 position == (0, 0), alpha == 1.0.
    - Track V1 volume == 1.0 (coupled native audio).
    - Post-logo cut applied at ~50.80s.
    """
    for label, draft in [("workspace", draft_content), ("local_appdata", local_draft_content)]:
        tracks = draft.get("tracks", [])
        video_tracks = [t for t in tracks if t.get("type") == "video"]
        audio_tracks = [t for t in tracks if t.get("type") == "audio"]

        assert len(video_tracks) == 4, f"[{label}] Expected 4 video tracks, got {len(video_tracks)}"
        assert len(audio_tracks) == 0, f"[{label}] Expected 0 audio tracks, got {len(audio_tracks)}"

        # Check Track V1 segment
        v1_track = video_tracks[0]
        v1_segs = v1_track.get("segments", [])
        assert len(v1_segs) == 1, f"[{label}] Track V1 should have exactly 1 continuous segment"
        v1_seg = v1_segs[0]

        # Target duration
        v1_dur_s = int(v1_seg["target_timerange"]["duration"]) / 1_000_000.0
        assert 1200.0 <= v1_dur_s <= 1220.0, f"[{label}] Expected ~1210s story duration, got {v1_dur_s}"

        # Source start (post-logo cut)
        v1_src_start_s = int(v1_seg["source_timerange"]["start"]) / 1_000_000.0
        assert 50.0 <= v1_src_start_s <= 51.5, f"[{label}] Expected post-logo cut at ~50.8s, got {v1_src_start_s}"

        # Find material
        mat_id = v1_seg.get("material_id")
        videos = draft.get("materials", {}).get("videos", [])
        vmat = next((m for m in videos if m.get("id") == mat_id), None)
        assert vmat is not None, f"[{label}] Material not found for Track V1: {mat_id}"

        # Verify Native 16:9 Transform
        scale_x = float(vmat.get("scale_x", 1.0))
        scale_y = float(vmat.get("scale_y", 1.0))
        assert abs(scale_x - 1.0) < 1e-4, f"[{label}] Track V1 scale_x should be 1.0, got {scale_x}"
        assert abs(scale_y - 1.0) < 1e-4, f"[{label}] Track V1 scale_y should be 1.0, got {scale_y}"

        pos_x = float(vmat.get("transform_x", 0.0))
        pos_y = float(vmat.get("transform_y", 0.0))
        assert abs(pos_x) < 1e-4, f"[{label}] Track V1 transform_x should be 0.0, got {pos_x}"
        assert abs(pos_y) < 1e-4, f"[{label}] Track V1 transform_y should be 0.0, got {pos_y}"

        alpha = float(vmat.get("alpha", 1.0))
        assert abs(alpha - 1.0) < 1e-4, f"[{label}] Track V1 alpha should be 1.0, got {alpha}"

        # Volume
        v1_volume = float(v1_seg.get("volume", 1.0))
        assert abs(v1_volume - 1.0) < 1e-4, f"[{label}] Track V1 volume should be 1.0, got {v1_volume}"


# ==============================================================================
# GATE 3: PACING & TRANSITIONS BOUNDARIES
# ==============================================================================
def test_gate3_timeline_pacing_and_transitions(draft_content: Dict[str, Any]):
    """
    Empirically verify transitions and pacing:
    - Exactly 6 transitions in [0.0s, 20.0s].
    - Exactly 0 transitions after 20.0s.
    - Zero Video_Vu_An generic stock in [0.0s, 150.0s].
    """
    materials = draft_content.get("materials", {})
    transitions = materials.get("transitions", [])
    tracks = draft_content.get("tracks", [])

    # Map transition locations by segments
    in_20s = 0
    after_20s = 0

    for track in tracks:
        for seg in track.get("segments", []):
            st_s = int(seg["target_timerange"]["start"]) / 1_000_000.0
            dur_s = int(seg["target_timerange"]["duration"]) / 1_000_000.0
            end_s = st_s + dur_s

            trans_id = seg.get("extra_material_refs", [])
            # Also check if transition object exists in materials
            for t_item in transitions:
                if t_item.get("id") in trans_id:
                    if end_s <= 20.5:
                        in_20s += 1
                    else:
                        after_20s += 1

    assert in_20s == 6, f"Expected exactly 6 transitions in first 20s, found {in_20s}"
    assert after_20s == 0, f"Expected 0 transitions after 20.0s, found {after_20s}"

    # Check 0% stock Video_Vu_An in first 150s
    upper_tracks = [t for t in tracks if t.get("type") == "video"][1:]
    videos_mat = {m["id"]: m.get("path", "") for m in materials.get("videos", [])}

    for t_idx, track in enumerate(upper_tracks, 2):
        for seg in track.get("segments", []):
            st_s = int(seg["target_timerange"]["start"]) / 1_000_000.0
            if st_s < 150.0:
                mat_path = videos_mat.get(seg.get("material_id", ""), "")
                assert "Video_Vu_An" not in mat_path, (
                    f"Found Video_Vu_An stock asset in [0..150s] on Track V{t_idx}: {mat_path} at {st_s:.2f}s"
                )


# ==============================================================================
# GATE 3 & 4: WITNESS CUTAWAYS PROBE
# ==============================================================================
def test_gate3_witness_cutaway_windows_probe(draft_content: Dict[str, Any]):
    """
    Empirically probe uncovered Track V1 windows in post-opening stage (150.0s - 1210.0s):
    - Assert exactly 27 uncovered windows exist.
    - Assert every window duration is strictly within [1.95s, 4.05s].
    - Assert all separations between adjacent witness cuts are >= 2.20s.
    """
    tracks = draft_content.get("tracks", [])
    video_tracks = [t for t in tracks if t.get("type") == "video"]
    upper_tracks = video_tracks[1:]

    # Collect all overlay spans
    overlay_spans: List[Tuple[float, float]] = []
    for track in upper_tracks:
        for seg in track.get("segments", []):
            st = int(seg["target_timerange"]["start"]) / 1_000_000.0
            dur = int(seg["target_timerange"]["duration"]) / 1_000_000.0
            overlay_spans.append((st, st + dur))

    overlay_spans.sort(key=lambda x: x[0])

    # Merge overlapping spans
    merged: List[Tuple[float, float]] = []
    for s, e in overlay_spans:
        if not merged:
            merged.append((s, e))
        else:
            prev_s, prev_e = merged[-1]
            if s <= prev_e + 0.05:  # 50ms tolerance
                merged[-1] = (prev_s, max(prev_e, e))
            else:
                merged.append((s, e))

    # Identify uncovered windows after 150.0s
    total_dur_s = int(draft_content.get("duration", 1210_000_000)) / 1_000_000.0
    witness_windows: List[Tuple[float, float, float]] = []

    cursor = 0.0
    for s, e in merged:
        if s > cursor + 0.05:
            gap_start = cursor
            gap_end = s
            gap_dur = gap_end - gap_start
            if gap_start >= 150.0:
                witness_windows.append((gap_start, gap_end, gap_dur))
        cursor = max(cursor, e)

    if cursor < total_dur_s - 0.05:
        gap_start = cursor
        gap_end = total_dur_s
        gap_dur = gap_end - gap_start
        if gap_start >= 150.0:
            witness_windows.append((gap_start, gap_end, gap_dur))

    # Assert exactly 27 windows
    assert len(witness_windows) == 27, (
        f"Expected exactly 27 witness windows post-150s, found {len(witness_windows)}: {witness_windows}"
    )

    # Probe duration bounds [1.95s, 4.05s]
    duration_violations = []
    for idx, (ws, we, wd) in enumerate(witness_windows, 1):
        if not (1.95 <= wd <= 4.05):
            duration_violations.append((idx, ws, we, wd))

    assert not duration_violations, f"Witness window duration violations: {duration_violations}"

    # Probe separation >= 2.20s
    separation_violations = []
    for i in range(len(witness_windows) - 1):
        curr_end = witness_windows[i][1]
        next_start = witness_windows[i + 1][0]
        sep = next_start - curr_end
        if sep < 2.20:
            separation_violations.append((i + 1, curr_end, next_start, sep))

    assert not separation_violations, f"Separation between witness windows < 2.20s: {separation_violations}"


def _extract_keyframes(seg: dict[str, Any]) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for kf_list in seg.get("common_keyframes", []):
        ptype = kf_list.get("property_type", "")
        pts = sorted(kf_list.get("keyframe_list", []), key=lambda k: k.get("time_offset", 0))
        if len(pts) >= 2:
            out[ptype] = (float(pts[0]["values"][0]), float(pts[-1]["values"][0]))
    return out


# ==============================================================================
# GATE 5: ALTERNATING PHOTO ZOOM KEYFRAMES & ZERO VIDEO ZOOM
# ==============================================================================
def test_gate5_alternating_photo_zoom_dynamics(draft_content: Dict[str, Any]):
    """
    Empirically probe all photo segments on Track V3 (Tầng 3):
    - Assert exactly 36 photo segments exist.
    - Assert 100% of photo segments have keyframes KFTypeScaleX.
    - Assert zoom rate is within [1.55%/s, 2.45%/s] (~2.0%/s).
    - Assert balanced alternating directions (18 Zoom IN, 18 Zoom OUT).
    - Assert 0 keyframes on 100% of video clips (Tầng 2 & Tầng 4).
    """
    tracks = draft_content.get("tracks", [])
    video_tracks = [t for t in tracks if t.get("type") == "video"]
    t3 = video_tracks[2]  # Track V3

    photo_segs = t3.get("segments", [])
    assert len(photo_segs) == 36, f"Expected 36 photo segments on Track V3, got {len(photo_segs)}"

    zoom_in_count = 0
    zoom_out_count = 0
    rate_violations = []

    for idx, seg in enumerate(photo_segs, 1):
        dur_s = int(seg["target_timerange"]["duration"]) / 1_000_000.0
        kfs = _extract_keyframes(seg)
        assert "KFTypeScaleX" in kfs, f"Photo segment #{idx} missing KFTypeScaleX: {seg}"

        start_val, end_val = kfs["KFTypeScaleX"]
        delta = end_val - start_val
        rate = abs(delta) / max(0.1, dur_s)

        if not (0.0155 <= rate <= 0.0245):
            rate_violations.append((idx, dur_s, start_val, end_val, rate))

        if delta > 0:
            zoom_in_count += 1
        else:
            zoom_out_count += 1

    assert not rate_violations, f"Zoom rate violations outside [1.55%/s, 2.45%/s]: {rate_violations}"
    assert zoom_in_count == 18, f"Expected 18 Zoom IN segments, got {zoom_in_count}"
    assert zoom_out_count == 18, f"Expected 18 Zoom OUT segments, got {zoom_out_count}"

    # Assert 0 zoom keyframes on video tracks (Tầng 2 & Tầng 4)
    t2 = video_tracks[1]
    t4 = video_tracks[3]
    video_keyframe_violations = []

    for t_idx, track in [(2, t2), (4, t4)]:
        for s_idx, seg in enumerate(track.get("segments", []), 1):
            kfs = _extract_keyframes(seg)
            if "KFTypeScaleX" in kfs or "KFTypeScaleY" in kfs:
                video_keyframe_violations.append((t_idx, s_idx, kfs))

    assert not video_keyframe_violations, f"Video segments have zoom keyframes: {video_keyframe_violations}"


# ==============================================================================
# GATE 6, 7, 8: STRICT BOOLEAN AND ACROSS ALL 8 PRODUCTION GATES
# ==============================================================================
def test_strict_boolean_and_across_all_8_production_gates():
    """
    Assert strict Boolean AND across all 8 Quantitative Production Gates:
    $$\text{Verdict} = \bigwedge_{i=1}^8 \text{Gate}_i$$
    """
    report_path = os.path.join(EPISODE_DIR, "thanh_pham_kiem_dinh", "extended_8gate_audit_report.json")
    assert os.path.isfile(report_path), f"Extended 8-gate audit report missing: {report_path}"

    with open(report_path, "r", encoding="utf-8") as f:
        rep = json.load(f)

    assert rep.get("episode_id") == "S13E01"
    assert rep.get("binary_veto_exercised") is False
    assert rep.get("remediation_tickets") == []

    gate_verdicts = rep.get("gate_verdicts", {})
    expected_gates = [
        "gate_1_provenance",
        "gate_2_framing_and_audio",
        "gate_3_pacing_and_timeline",
        "gate_4_semantic_alignment",
        "gate_5_motion_dynamics",
        "gate_6_draft_integrity",
        "gate_7_canonical_8_folder_tree",
        "gate_8_youtube_packaging_and_seal",
    ]

    boolean_and_result = True
    gate_statuses = {}

    for gate in expected_gates:
        assert gate in gate_verdicts, f"Missing {gate} in extended_8gate_audit_report.json"
        st = gate_verdicts[gate].get("status")
        gate_statuses[gate] = st
        if st != "PASS":
            boolean_and_result = False

    assert boolean_and_result is True, f"Boolean AND across 8 gates failed: {gate_statuses}"
    assert rep.get("final_verdict") == "PASS", f"Final verdict is not PASS: {rep.get('final_verdict')}"


def test_youtube_packaging_and_thumbnail_integrity():
    """
    Empirically verify YouTube Competitor Packaging and Thumbnail:
    - youtube_packaging.json schema and @AmericanMonster-h7y formula.
    - 1280x720 3-badge thumbnail at canonical paths.
    """
    pkg_path = os.path.join(EPISODE_DIR, "ho_so_tai_lieu", "youtube_packaging.json")
    assert os.path.isfile(pkg_path), f"Missing youtube_packaging.json: {pkg_path}"
    with open(pkg_path, "r", encoding="utf-8") as f:
        pkg = json.load(f)

    title = pkg.get("title", "")
    assert "Forensic Files 2026 FULL EPISODE 💀" in title
    assert "🆘 True Crime Documentary" in title

    desc = pkg.get("description", "")
    assert desc.startswith(title), "Description line 1 must repeat exact Title"

    tags = pkg.get("tags", [])
    assert len(tags) == 22, f"Expected exactly 22 competitor tags, got {len(tags)}"

    thumb_paths = [
        os.path.join(EPISODE_DIR, "ho_so_tai_lieu", "s13e01_frozen_assets_youtube_thumbnail_1280x720.jpg"),
        os.path.join(EPISODE_DIR, "thanh_pham_kiem_dinh", "s13e01_youtube_thumbnail_1280x720.jpg"),
    ]
    for thumb_path in thumb_paths:
        assert os.path.isfile(thumb_path), f"Thumbnail missing: {thumb_path}"
        assert os.path.getsize(thumb_path) >= 200_000, f"Thumbnail file too small: {thumb_path}"

        img = Image.open(thumb_path)
        assert img.size == (1280, 720), f"Expected thumbnail 1280x720, got {img.size} for {thumb_path}"
