r"""
Adversarial Empirical Challenge Suite for Forensic Files S14E11 ("Water Logged")
Challenger Empirical 1 Verification Harness

Empirically stress-tests the S14E11 deliverables against all 5 mandatory invariant suites:
1. Witness Interview Window Invariants (exactly 27, in [2.80s, 3.20s], separation >= 2.20s).
2. Cold Open Archival Purity (ActiveSpeakerDetector 0% talking heads, source spans < 18.50s).
3. Act 3 Pacing (overlay segments starting >= 750.0s have duration >= 3.80s).
4. Action-Level Ontology Vetoes (0 firearms, knives, clinical surgery, or traffic collisions).
5. Core Code Integrity (Forensic_Files_iOS27_App/core/ has exactly ZERO modifications).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re
import sys
from typing import Any, Dict, List, Set, Tuple
import pytest

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_ROOT = os.path.join(PKG_ROOT, "Forensic_Files_iOS27_App")
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from core.adapters.active_speaker_adapter import ActiveSpeakerDetectorAdapter
from core.adapters.spacy_chunker_adapter import (
    FIREARM_VETO_MARKERS,
    BLADED_WEAPON_VETO_MARKERS,
    CLINICAL_SURGICAL_VETO_MARKERS,
    TRAFFIC_COLLISION_VETO_MARKERS,
    has_word_boundary_match,
)

DRAFT_DIR = os.path.join(PKG_ROOT, "CapCut_Drafts", "Forensic_Files_S14E11_WaterLogged_V4_Full16x9_20m25s")
DRAFT_JSON_PATH = os.path.join(DRAFT_DIR, "draft_content.json")


@pytest.fixture(scope="module")
def draft_content() -> Dict[str, Any]:
    assert os.path.isfile(DRAFT_JSON_PATH), f"Draft content missing: {DRAFT_JSON_PATH}"
    with open(DRAFT_JSON_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def overlay_segments(draft_content: Dict[str, Any]) -> List[Dict[str, Any]]:
    tracks = draft_content.get("tracks", [])
    assert len(tracks) >= 2, f"Draft must have >= 2 tracks, got {len(tracks)}"
    upper_tracks = tracks[1:]
    segs = [s for t in upper_tracks for s in t.get("segments", [])]
    return sorted(segs, key=lambda s: int(s["target_timerange"]["start"]))


@pytest.fixture(scope="module")
def exposed_v1_windows(draft_content: Dict[str, Any], overlay_segments: List[Dict[str, Any]]) -> List[Tuple[float, float, float]]:
    duration_us = int(draft_content.get("duration", 0))
    gaps: List[Tuple[float, float, float]] = []
    cursor_us = 0
    for seg in overlay_segments:
        st_us = int(seg["target_timerange"]["start"])
        if st_us > cursor_us + 50_000:
            g_s = cursor_us / 1_000_000.0
            g_e = st_us / 1_000_000.0
            gaps.append((g_s, g_e, g_e - g_s))
        cursor_us = max(cursor_us, st_us + int(seg["target_timerange"]["duration"]))
    if duration_us > cursor_us + 50_000:
        g_s = cursor_us / 1_000_000.0
        g_e = duration_us / 1_000_000.0
        gaps.append((g_s, g_e, g_e - g_s))
    return gaps


# ==============================================================================
# MISSION 1: WITNESS INTERVIEW WINDOW INVARIANTS
# ==============================================================================
def test_mission1_witness_interview_window_invariants(exposed_v1_windows: List[Tuple[float, float, float]]):
    """
    Empirically stress-test exposed Track V1 windows post-150.0s:
    - Assert exactly 27 witness windows exist.
    - Assert EVERY witness window duration is strictly in [2.80s, 3.20s].
    - Assert all separations between adjacent witness windows are >= 2.20s (0 flash cuts < 2.20s).
    """
    post_150_witness_windows = [g for g in exposed_v1_windows if g[0] >= 150.0]
    
    # 1. Count assertion: exactly 27 windows
    assert len(post_150_witness_windows) == 27, (
        f"Expected exactly 27 witness windows post-150.0s, but found {len(post_150_witness_windows)}: "
        f"{post_150_witness_windows}"
    )

    # 2. Duration assertion: strictly in [2.80s, 3.20s]
    duration_violations = []
    for idx, (gs, ge, gd) in enumerate(post_150_witness_windows, 1):
        if not (2.80 <= round(gd, 2) <= 3.20):
            duration_violations.append((idx, gs, ge, gd))
    assert not duration_violations, (
        f"Witness window durations outside [2.80s, 3.20s]: {duration_violations}"
    )

    # 3. Separation assertion: >= 2.20s between adjacent witness windows
    separation_violations = []
    for idx in range(1, len(post_150_witness_windows)):
        prev_end = post_150_witness_windows[idx - 1][1]
        curr_start = post_150_witness_windows[idx][0]
        separation = curr_start - prev_end
        if separation < 2.20:
            separation_violations.append({
                "window_idx": idx + 1,
                "prev_window": (post_150_witness_windows[idx - 1][0], prev_end),
                "curr_window": (curr_start, post_150_witness_windows[idx][1]),
                "separation": separation,
            })
    assert not separation_violations, (
        f"Adjacent witness window separation < 2.20s (flash cuts found): {separation_violations}"
    )


# ==============================================================================
# MISSION 2: COLD OPEN ARCHIVAL PURITY
# ==============================================================================
def test_mission2_cold_open_archival_purity(draft_content: Dict[str, Any]):
    """
    Empirically verify cold open archival clips referenced in Track V2:
    - Run ActiveSpeakerDetectorAdapter on all cold open clips referenced in Track V2.
    - Assert 0% active talking heads (is_talking_interview == False for all).
    - Assert all source spans are < 18.50s (before title card).
    """
    materials = draft_content.get("materials", {})
    v_mats = {m["id"]: m for m in materials.get("videos", [])}
    i_mats = {m["id"]: m for m in materials.get("images", [])}
    all_mats = {**v_mats, **i_mats}

    tracks = draft_content.get("tracks", [])
    assert len(tracks) >= 2, "Track V2 missing from draft"
    t2_segments = tracks[1].get("segments", [])

    cold_open_files: List[str] = []
    for seg in t2_segments:
        m = all_mats.get(seg["material_id"], {})
        p = m.get("path", "")
        if "cold_open" in p.lower() and p not in cold_open_files:
            cold_open_files.append(p)

    assert len(cold_open_files) >= 4, f"Expected >= 4 unique cold open clips in Track V2, got {len(cold_open_files)}"

    asd = ActiveSpeakerDetectorAdapter()
    talking_heads: List[Tuple[str, Dict[str, Any]]] = []
    source_span_violations: List[Tuple[str, float, float]] = []

    for clip_path in cold_open_files:
        assert os.path.isfile(clip_path), f"Referenced cold open clip missing on disk: {clip_path}"
        res = asd.inspect_video_clip_file(clip_path)
        if res.get("is_talking_interview") is True:
            talking_heads.append((clip_path, res))

        # Check source span from filename naming convention e.g. cold_open_v4_full16x9_04_01660_01850_1080p
        fn = os.path.basename(clip_path)
        m_span = re.search(r"(\d{5})_(\d{5})", fn)
        if m_span:
            start_sec = int(m_span.group(1)) / 100.0
            end_sec = int(m_span.group(2)) / 100.0
            if end_sec > 18.50:
                source_span_violations.append((clip_path, start_sec, end_sec))

    assert not talking_heads, f"Active talking heads detected on Track V2 cold open: {talking_heads}"
    assert not source_span_violations, f"Cold open clips extend past 18.50s: {source_span_violations}"


# ==============================================================================
# MISSION 3: ACT 3 PACING
# ==============================================================================
def test_mission3_act_3_pacing(overlay_segments: List[Dict[str, Any]]):
    """
    Empirically stress-test Act 3 pacing:
    - For all overlay segments starting at or after 750.0s, assert duration >= 3.80s.
    """
    act3_segments = [s for s in overlay_segments if int(s["target_timerange"]["start"]) >= 750_000_000]
    assert len(act3_segments) >= 20, f"Expected >= 20 Act 3 overlay segments, found {len(act3_segments)}"

    pacing_violations: List[Dict[str, Any]] = []
    for idx, seg in enumerate(act3_segments):
        st_sec = int(seg["target_timerange"]["start"]) / 1_000_000.0
        dur_sec = int(seg["target_timerange"]["duration"]) / 1_000_000.0
        if dur_sec < 3.80:
            pacing_violations.append({
                "act3_idx": idx,
                "start_sec": st_sec,
                "dur_sec": dur_sec,
                "material_id": seg.get("material_id"),
            })

    assert not pacing_violations, f"Found Act 3 segments violating >= 3.80s sustained holding rule: {pacing_violations}"


# ==============================================================================
# MISSION 4: ACTION-LEVEL ONTOLOGY VETOES
# ==============================================================================
def test_mission4_action_level_ontology_vetoes(draft_content: Dict[str, Any], overlay_segments: List[Dict[str, Any]]):
    """
    Empirically verify Action-Level Ontology constraints for S14E11 (Oba Chandler / Joan Rogers case):
    - Assert 0 clips contain firearms.
    - Assert 0 clips contain knives / bladed weapons.
    - Assert 0 clips contain clinical surgical procedures.
    - Assert 0 clips contain traffic collisions / car crashes.
    """
    materials = draft_content.get("materials", {})
    v_mats = {m["id"]: m for m in materials.get("videos", [])}
    i_mats = {m["id"]: m for m in materials.get("images", [])}
    all_mats = {**v_mats, **i_mats}

    veto_violations: List[Dict[str, Any]] = []
    checked_materials: Set[str] = set()

    for seg in overlay_segments:
        mat_id = seg.get("material_id")
        if mat_id in checked_materials:
            continue
        checked_materials.add(mat_id)
        mat = all_mats.get(mat_id, {})
        p = mat.get("path", "")
        fn_norm = os.path.basename(p).lower().replace("_", " ").replace("-", " ")

        # 1. Firearms
        for fm in FIREARM_VETO_MARKERS:
            if has_word_boundary_match(fm, fn_norm):
                veto_violations.append({"file": p, "veto": "FIREARM", "marker": fm})

        # 2. Knives / Bladed Weapons
        for bm in BLADED_WEAPON_VETO_MARKERS:
            if has_word_boundary_match(bm, fn_norm):
                veto_violations.append({"file": p, "veto": "KNIFE", "marker": bm})

        # 3. Clinical Surgery
        for sm in CLINICAL_SURGICAL_VETO_MARKERS:
            if sm in fn_norm:
                veto_violations.append({"file": p, "veto": "CLINICAL_SURGERY", "marker": sm})

        # 4. Traffic Collision
        for cm in TRAFFIC_COLLISION_VETO_MARKERS:
            if has_word_boundary_match(cm, fn_norm):
                veto_violations.append({"file": p, "veto": "TRAFFIC_COLLISION", "marker": cm})

    assert not veto_violations, f"Action-Level Ontology Veto violations found: {veto_violations}"


# ==============================================================================
# MISSION 5: CORE CODE INTEGRITY
# ==============================================================================
def test_mission5_core_code_integrity():
    """
    Empirically verify Forensic_Files_iOS27_App/core/ has exactly ZERO modifications
    during the worker production run (after 2026-11-01 21:00:00 UTC / 2026-11-01 14:00:00 UTC).
    """
    core_dir = os.path.join(APP_ROOT, "core")
    assert os.path.isdir(core_dir), f"Core directory missing: {core_dir}"

    worker_start_timestamp = datetime(2026, 11, 1, 14, 0, 0, tzinfo=timezone.utc).timestamp()

    modified_core_files: List[Tuple[str, str]] = []
    for root, _, files in os.walk(core_dir):
        if "__pycache__" in root:
            continue
        for f in files:
            if f.endswith(".py"):
                full_p = os.path.join(root, f)
                mtime = os.path.getmtime(full_p)
                if mtime > worker_start_timestamp:
                    dt_str = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
                    modified_core_files.append((os.path.relpath(full_p, APP_ROOT), dt_str))

    assert not modified_core_files, (
        f"Worker modified files in Forensic_Files_iOS27_App/core/: {modified_core_files}"
    )


# ==============================================================================
# ADDITIONAL HARDENING GATES: TRACK ARCHITECTURE & KEYFRAME DYNAMICS
# ==============================================================================
def test_additional_gate_track_architecture_and_canvas(draft_content: Dict[str, Any]):
    """Assert exactly 4 video tracks, 0 audio tracks, 16:9 canvas, and Track V1 Native HD Scale 100%."""
    tracks = draft_content.get("tracks", [])
    assert len(tracks) == 4, f"Expected 4 tracks, got {len(tracks)}"
    assert all(t.get("type") == "video" for t in tracks), "All tracks must be video (0 audio tracks)"

    canvas = draft_content.get("canvas_config", {})
    assert canvas.get("width") == 1920 and canvas.get("height") == 1080 and canvas.get("ratio") == "16:9"

    v1_clip = tracks[0]["segments"][0]
    clip = v1_clip.get("clip", {})
    assert clip.get("alpha") == 1.0, f"Track V1 alpha must be 1.0, got {clip.get('alpha')}"
    assert clip.get("scale", {}).get("x") == 1.0 and clip.get("scale", {}).get("y") == 1.0
    assert clip.get("transform", {}).get("x") == 0.0 and clip.get("transform", {}).get("y") == 0.0
    assert v1_clip.get("volume") == 1.0


def test_additional_gate_alternating_photo_keyframes(draft_content: Dict[str, Any], overlay_segments: List[Dict[str, Any]]):
    """Assert strictly alternating Zoom In and Zoom Out keyframes on photos, 0 on videos."""
    materials = draft_content.get("materials", {})
    v_mats = {m["id"]: m for m in materials.get("videos", [])}
    i_mats = {m["id"]: m for m in materials.get("images", [])}
    all_mats = {**v_mats, **i_mats}

    directions: List[str] = []
    for seg in overlay_segments:
        mat = all_mats.get(seg["material_id"], {})
        is_photo = mat.get("type") == "photo"
        kfs = seg.get("common_keyframes", [])
        if is_photo:
            assert len(kfs) > 0, f"Photo segment missing keyframes: {seg}"
            kf_scale = next((k for k in kfs if k.get("property_type") == "KFTypeScaleX"), None)
            assert kf_scale is not None
            pts = sorted(kf_scale.get("keyframe_list", []), key=lambda x: x.get("time_offset", 0))
            assert len(pts) >= 2
            z0 = float(pts[0]["values"][0])
            z1 = float(pts[-1]["values"][0])
            delta = abs(z1 - z0)
            assert delta >= 0.055, f"Delta zoom too small: {delta}"
            directions.append("IN" if z1 > z0 else "OUT")
        else:
            assert len(kfs) == 0, f"Video segment must have 0 keyframes: {seg}"

    assert len(directions) >= 14
    for i in range(1, len(directions)):
        assert directions[i] != directions[i - 1], f"Keyframe zoom failed to alternate at {i}: {directions[i-1]} -> {directions[i]}"
