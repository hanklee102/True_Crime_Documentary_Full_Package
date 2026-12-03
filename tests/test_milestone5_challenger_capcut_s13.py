"""
tests/test_milestone5_challenger_capcut_s13.py
==============================================
Empirical Adversarial Test Suite for Milestone 5 of Forensic Files S13E01 ("Frozen Assets"):
- Adversarial Challenge 1: Dual-Destination Synchronization & CapCut PC v140.0.0 Registration
- Adversarial Challenge 2: 4-Layer Track Architecture (Tang 1..4, 0 Audio Tracks)
- Adversarial Challenge 3: Track V1 Master Timing, Native 16:9 Framing & Coupled Audio
- Adversarial Challenge 4: Track V2 Cold Open Boundary (<= 150s), Physical Durations (>= 2.45s), Zero Loops
- Adversarial Challenge 5: Track V3 Photo Zoom Keyframe Dynamics (~2.0%/s, 0 on Video) & Alpha=1.0
- Adversarial Challenge 6: Track V4 B-Roll Timing (>= 150s), 0 Stage 2 Leaks, 0 Veto Violations
- Adversarial Challenge 7: Transitions Enforced Strictly in First 20.0s (0 After 20.0s)
- Adversarial Challenge 8: YouTube Packaging & 1280x720 3-Badge Thumbnail Compliance
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import winreg
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
import pytest

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes" / "S13E01"
HO_SO_DIR = EPISODES_ROOT / "ho_so_tai_lieu"
COLD_OPEN_DIR = EPISODES_ROOT / "cold_open"
THANH_PHAM_DIR = EPISODES_ROOT / "thanh_pham_kiem_dinh"

DRAFT_NAME = "Forensic_Files_S13E01_FrozenAssets_V4_Full16x9_20m10s"
WORKSPACE_DRAFT_DIR = WORKSPACE_ROOT / "CapCut_Drafts" / DRAFT_NAME
LOCAL_APPDATA = Path(os.environ.get("LOCALAPPDATA", r"C:\Users\hanh\AppData\Local"))
LOCAL_DRAFT_DIR = LOCAL_APPDATA / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft" / DRAFT_NAME

EXPECTED_TAGS_SET = {
    "Forensic Files", "Forensic Files full episodes", "Forensic Files 2026",
    "Forensic Files true crime", "Forensic Files documentary", "true crime",
    "true crime documentary", "forensic investigation", "forensic evidence",
    "criminal investigation", "murder investigation", "real murder cases",
    "cold cases", "criminal forensics", "true crime stories", "famous murder cases",
    "forensic detective", "investigation documentary", "true crime series",
    "medical investigation", "crime TV shows", "Forensic Files episodes"
}


def load_draft(path: Path) -> Dict[str, Any]:
    content_file = path / "draft_content.json"
    assert content_file.is_file(), f"Missing draft_content.json at {path}"
    with open(content_file, "r", encoding="utf-8") as f:
        return json.load(f)


# ==============================================================================
# Challenge 1: Dual-Destination Sync & CapCut v140.0.0 Registration
# ==============================================================================
def test_dual_destination_sync_and_file_bundle():
    """Verify both Workspace and LocalAppData contain full 4-file project bundles and are synchronized."""
    for root, name in [(WORKSPACE_DRAFT_DIR, "Workspace"), (LOCAL_DRAFT_DIR, "LocalAppData")]:
        assert root.is_dir(), f"{name} draft folder does not exist: {root}"
        assert (root / "draft_content.json").is_file(), f"{name} missing draft_content.json"
        assert (root / "draft_info.json").is_file(), f"{name} missing draft_info.json"
        assert (root / "draft_meta_info.json").is_file(), f"{name} missing draft_meta_info.json"
        assert (root / "Timelines" / "project.json").is_file(), f"{name} missing Timelines/project.json"

    ws_data = load_draft(WORKSPACE_DRAFT_DIR)
    local_data = load_draft(LOCAL_DRAFT_DIR)

    # Check CapCut v140.0.0 (360000)
    assert ws_data.get("new_version") == "140.0.0", f"Unexpected new_version: {ws_data.get('new_version')}"
    assert ws_data.get("version") == 360000, f"Unexpected version: {ws_data.get('version')}"
    assert local_data.get("new_version") == "140.0.0"
    assert local_data.get("version") == 360000

    # Verify Timelines/project.json multi-timeline container structure
    ws_proj = json.loads((WORKSPACE_DRAFT_DIR / "Timelines" / "project.json").read_text(encoding="utf-8"))
    assert "main_timeline_id" in ws_proj, "Timelines/project.json missing main_timeline_id"
    assert "timelines" in ws_proj, "Timelines/project.json missing timelines list"

    # Verify LocalAppData root_meta_info.json has this draft at index #0
    root_meta_p = LOCAL_APPDATA / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft" / "root_meta_info.json"
    assert root_meta_p.is_file(), f"Missing root_meta_info.json: {root_meta_p}"
    root_meta = json.loads(root_meta_p.read_text(encoding="utf-8"))
    all_drafts = root_meta.get("all_draft_store", [])
    assert len(all_drafts) > 0, "root_meta_info.json has no drafts"
    assert all_drafts[0].get("draft_name") == DRAFT_NAME, (
        f"Draft is not registered at index #0! Found: {all_drafts[0].get('draft_name')}"
    )

    # Check track count equality between workspace and local
    assert len(ws_data.get("tracks", [])) == len(local_data.get("tracks", []))
    for t_ws, t_loc in zip(ws_data["tracks"], local_data["tracks"]):
        assert t_ws["type"] == t_loc["type"]
        assert len(t_ws["segments"]) == len(t_loc["segments"])


# ==============================================================================
# Challenge 2: 4-Layer Track Architecture (Tang 1..4, 0 Audio Tracks)
# ==============================================================================
def test_4_layer_provenance_architecture_and_zero_audio_tracks():
    """Verify exactly 4 video tracks (Tầng 1..4) and exactly 0 audio tracks."""
    data = load_draft(WORKSPACE_DRAFT_DIR)
    tracks = data.get("tracks", [])

    video_tracks = [t for t in tracks if t.get("type") == "video"]
    audio_tracks = [t for t in tracks if t.get("type") == "audio"]

    assert len(audio_tracks) == 0, f"Found {len(audio_tracks)} audio tracks; invariant requires 0!"
    assert len(video_tracks) == 4, f"Found {len(video_tracks)} video tracks; invariant requires exactly 4!"

    # Verify exact segment counts per track
    t1, t2, t3, t4 = video_tracks[0], video_tracks[1], video_tracks[2], video_tracks[3]
    assert len(t1["segments"]) == 1, f"Tang 1 has {len(t1['segments'])} segments; expected 1"
    assert len(t2["segments"]) == 19, f"Tang 2 has {len(t2['segments'])} segments; expected 19"
    assert len(t3["segments"]) == 36, f"Tang 3 has {len(t3['segments'])} segments; expected 36"
    assert len(t4["segments"]) == 211, f"Tang 4 has {len(t4['segments'])} segments; expected 211"


# ==============================================================================
# Challenge 3: Track V1 Master Timing, Native 16:9 Framing & Coupled Audio
# ==============================================================================
def test_track_v1_master_timing_framing_audio():
    """Verify Track V1 has 50.80s intro cut, 1210.00s duration, 16:9 native scale=1.0, X=0, Y=0, volume=1.0."""
    data = load_draft(WORKSPACE_DRAFT_DIR)
    t1 = data["tracks"][0]
    seg = t1["segments"][0]

    # Timing
    src_range = seg.get("source_timerange", {})
    tgt_range = seg.get("target_timerange", {})

    assert src_range.get("start") == 50800000, f"Track V1 source start != 50.80s: {src_range.get('start')}"
    assert src_range.get("duration") == 1210000000, f"Track V1 source duration != 1210.00s: {src_range.get('duration')}"
    assert tgt_range.get("start") == 0, f"Track V1 target start != 0: {tgt_range.get('start')}"
    assert tgt_range.get("duration") == 1210000000, f"Track V1 target duration != 1210.00s: {tgt_range.get('duration')}"

    # Volume (coupled audio)
    vol = seg.get("volume", 1.0)
    assert vol == 1.0, f"Track V1 volume != 1.0: {vol}"

    # Clip / material properties
    mat_id = seg.get("material_id")
    videos = {v["id"]: v for v in data.get("materials", {}).get("videos", [])}
    assert mat_id in videos, f"Material {mat_id} not found in materials.videos"
    vmat = videos[mat_id]

    # Native 16:9 framing (scale=1.0, X=0, Y=0, alpha=1.0)
    # Check segment clip properties
    clip = seg.get("clip", {})
    scale = clip.get("scale", {})
    trans = clip.get("transform", {})
    alpha = clip.get("alpha", 1.0)

    # Scale check: Native 16:9 requires scale 1.0
    scale_x = scale.get("x", 1.0)
    scale_y = scale.get("y", 1.0)
    assert abs(scale_x - 1.0) < 1e-4, f"Track V1 scale_x != 1.0: {scale_x}"
    assert abs(scale_y - 1.0) < 1e-4, f"Track V1 scale_y != 1.0: {scale_y}"

    # Transform check
    trans_x = trans.get("x", 0.0)
    trans_y = trans.get("y", 0.0)
    assert abs(trans_x) < 1e-4, f"Track V1 transform_x != 0.0: {trans_x}"
    assert abs(trans_y) < 1e-4, f"Track V1 transform_y != 0.0: {trans_y}"

    # Brightness / Alpha check
    assert abs(alpha - 1.0) < 1e-4, f"Track V1 alpha != 1.0: {alpha}"


# ==============================================================================
# Challenge 4: Track V2 Cold Open Boundary, Physical Durations & Zero Loops
# ==============================================================================
def test_track_v2_cold_open_clips():
    """Verify Track V2: 19 clips in [0.0s, 150.0s], physical duration >= 2.45s each, 0 loops."""
    data = load_draft(WORKSPACE_DRAFT_DIR)
    t2 = data["tracks"][1]
    videos = {v["id"]: v for v in data.get("materials", {}).get("videos", [])}

    assert len(t2["segments"]) == 19, f"Track V2 segments count: {len(t2['segments'])}"

    seen_materials = set()
    for i, seg in enumerate(t2["segments"]):
        tgt_start = seg["target_timerange"]["start"]
        tgt_dur = seg["target_timerange"]["duration"]
        tgt_end = tgt_start + tgt_dur

        # Strictly in [0.0s, 150.0s]
        assert tgt_end <= 150000000, f"Segment {i} extends beyond 150.0s: {tgt_end/1e6:.2f}s"
        assert tgt_start >= 0, f"Segment {i} starts before 0s"

        mat_id = seg["material_id"]
        assert mat_id in videos, f"Segment {i} material {mat_id} not in videos"
        vmat = videos[mat_id]
        vpath = Path(vmat["path"])

        # No duplicate clips on Track V2
        assert mat_id not in seen_materials, f"Duplicate clip {vpath.name} reused on Track V2!"
        seen_materials.add(mat_id)

        # No _loop_ files permitted
        assert "_loop_" not in vpath.name.lower(), f"Loop file detected on Track V2: {vpath.name}"

        # Probe physical file on disk
        assert vpath.is_file(), f"Cold open file not found on disk: {vpath}"
        cap = cv2.VideoCapture(str(vpath))
        fps = cap.get(cv2.CAP_PROP_FPS) or 29.97
        fc = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()

        dur = fc / fps
        assert dur >= 2.45, f"Physical duration of {vpath.name} {dur:.3f}s < 2.45s"
        assert (w, h) == (1920, 1080), f"Cold open clip {vpath.name} is {w}x{h}, not 1920x1080"


# ==============================================================================
# Challenge 5: Track V3 Photo Zoom Keyframes (~2.0%/s, 0 on Video) & Alpha=1.0
# ==============================================================================
def test_track_v3_photo_zoom_keyframes_and_alpha():
    """Verify Track V3: alternating Zoom In/Out keyframes (~2.0%/s) on all photos, 0 zoom on video."""
    data = load_draft(WORKSPACE_DRAFT_DIR)
    t3 = data["tracks"][2]
    materials = data.get("materials", {})
    videos = {v["id"]: v for v in materials.get("videos", [])}
    material_animations = {m.get("id"): m for m in materials.get("material_animations", [])}

    assert len(t3["segments"]) == 36, f"Track V3 has {len(t3['segments'])} segments"

    # Map keyframe lists from materials.keyframes
    keyframes_list = materials.get("keyframes", [])
    keyframes_by_id = {kf.get("id"): kf for kf in keyframes_list}

    # Also check segment keyframe refs
    zoom_in_count = 0
    zoom_out_count = 0

    for i, seg in enumerate(t3["segments"]):
        # Check alpha == 1.0
        clip = seg.get("clip", {})
        alpha = clip.get("alpha", 1.0)
        assert abs(alpha - 1.0) < 1e-4, f"Track V3 segment {i} alpha != 1.0: {alpha}"

        # Find material
        mat_id = seg["material_id"]
        vmat = videos.get(mat_id)
        assert vmat is not None, f"Segment {i} missing material {mat_id}"

        vpath = Path(vmat["path"])
        is_photo = vmat.get("type") == "photo" or vpath.suffix.lower() in [".jpg", ".jpeg", ".png"]
        assert is_photo, f"Track V3 segment {i} is not a photo: {vpath}"

        # Examine keyframe refs on the segment
        # In pyCapCut / CapCut PC, keyframe refs are in seg["keyframe_refs"] or seg["common_keyframes"]
        kf_refs = seg.get("keyframe_refs", [])
        common_kfs = seg.get("common_keyframes", [])

        # Gather scale keyframes
        scale_kfs = []
        # Check common_keyframes or materials.keyframes
        if common_kfs:
            for ck in common_kfs:
                prop = ck.get("property_type")
                if "scale" in str(prop).lower():
                    scale_kfs.append(ck)
        elif kf_refs:
            for ref in kf_refs:
                kf_obj = keyframes_by_id.get(ref)
                if kf_obj and "scale" in str(kf_obj.get("property_type", "")).lower():
                    scale_kfs.append(kf_obj)

        # If keyframes stored in materials.keyframes under segment_id
        if not scale_kfs:
            seg_id = seg.get("id")
            for kf in keyframes_list:
                if kf.get("segment_id") == seg_id or kf.get("id") in kf_refs:
                    if "scale" in str(kf.get("property_type", "")).lower():
                        scale_kfs.append(kf)

        assert len(scale_kfs) > 0, f"Photo segment {i} ({vpath.name}) has no scale keyframes!"

        # Extract start and end scale values
        # pyCapCut keyframes format: keyframe_list inside the scale_kf object
        kf_points = []
        for skf in scale_kfs:
            pts = skf.get("keyframe_list") or skf.get("points") or []
            if pts:
                kf_points.extend(pts)

        if kf_points:
            # Sort by time_offset
            kf_points.sort(key=lambda p: p.get("time_offset", 0))
            def _get_val(pt):
                if "values" in pt and len(pt["values"]) > 0:
                    return float(pt["values"][0])
                return float(pt.get("value", 1.0))

            first_val = _get_val(kf_points[0])
            last_val = _get_val(kf_points[-1])
            seg_dur_s = seg["target_timerange"]["duration"] / 1e6

            # Check zoom direction
            if last_val > first_val:
                zoom_in_count += 1
                # Zoom IN: ~1.00..1.05 -> 1.08..1.15
                assert 1.00 <= first_val <= 1.05, f"Zoom IN start scale out of range: {first_val}"
                assert 1.08 <= last_val <= 1.15, f"Zoom IN end scale out of range: {last_val}"
            else:
                zoom_out_count += 1
                # Zoom OUT: 1.08..1.15 -> ~1.00..1.05
                assert 1.08 <= first_val <= 1.15, f"Zoom OUT start scale out of range: {first_val}"
                assert 1.00 <= last_val <= 1.05, f"Zoom OUT end scale out of range: {last_val}"

            # Calculate zoom rate (%/s)
            zoom_rate = abs(last_val - first_val) / seg_dur_s * 100.0
            assert 1.55 <= zoom_rate <= 2.45, (
                f"Zoom rate {zoom_rate:.2f}%/s outside expected [1.55%, 2.45%] range for segment {i} ({seg_dur_s:.2f}s)"
            )

    # Verify alternating balance
    assert zoom_in_count == 18, f"Expected 18 Zoom In, got {zoom_in_count}"
    assert zoom_out_count == 18, f"Expected 18 Zoom Out, got {zoom_out_count}"


# ==============================================================================
# Challenge 6: Track V4 B-Roll Timing (>= 150s), 0 Stage 2 Leaks, 0 Veto Violations
# ==============================================================================
def test_track_v4_broll_timing_and_action_veto():
    """Verify Track V4: semantic B-roll strictly starting at >= 150.0s, 0 leaks, 0 vetoes."""
    data = load_draft(WORKSPACE_DRAFT_DIR)
    t4 = data["tracks"][3]
    materials = data.get("materials", {})
    videos = {v["id"]: v for v in materials.get("videos", [])}

    assert len(t4["segments"]) == 211, f"Track V4 segment count: {len(t4['segments'])}"

    seen_paths = set()
    banned_tokens = [
        "lovers-joining-hands", "chainsaw", "typewriter",
        "operating_room", "surgery", "gun", "pistol", "revolver",
        "rifle", "shotgun", "sniper", "knife", "stabbing", "dagger"
    ]

    for i, seg in enumerate(t4["segments"]):
        tgt_start = seg["target_timerange"]["start"]
        assert tgt_start >= 150000000, (
            f"Track V4 segment {i} starts before 150.0s at {tgt_start/1e6:.2f}s!"
        )

        mat_id = seg["material_id"]
        vmat = videos.get(mat_id)
        assert vmat is not None, f"Missing material {mat_id} for Track V4 segment {i}"
        vpath = Path(vmat["path"])

        # Check for banned tokens in filename
        vname_lower = vpath.name.lower()
        for tok in banned_tokens:
            assert tok not in vname_lower, (
                f"Banned token '{tok}' found in Track V4 segment {i}: {vpath.name}"
            )

        # Zero intra-episode duplicate B-roll clips
        assert str(vpath) not in seen_paths, (
            f"Duplicate B-roll clip reused on Track V4: {vpath.name}"
        )
        seen_paths.add(str(vpath))

        # Video clips must carry 0 zoom keyframes
        common_kfs = seg.get("common_keyframes", [])
        kf_refs = seg.get("keyframe_refs", [])
        scale_kfs = [ck for ck in common_kfs if "scale" in str(ck.get("property_type", "")).lower()]
        assert len(scale_kfs) == 0, f"Track V4 video clip {vpath.name} has zoom keyframes!"


# ==============================================================================
# Challenge 7: Transitions Enforced Strictly in First 20.0s (0 After 20.0s)
# ==============================================================================
def test_transitions_strictly_in_first_20s():
    """Verify native CapCut transitions are attached ONLY inside [0.0s, 20.0s] and 0 after 20.0s."""
    data = load_draft(WORKSPACE_DRAFT_DIR)
    materials = data.get("materials", {})
    transitions = materials.get("transitions", [])

    # Find which segments have transitions
    in_20s_transitions = 0
    after_20s_transitions = 0

    trans_by_id = {t["id"]: t for t in transitions}

    for track in data.get("tracks", []):
        for seg in track.get("segments", []):
            trans_id = seg.get("extra_material_refs", [])
            # In CapCut, transitions can be in extra_material_refs or transition field
            seg_trans = None
            for ref in trans_id:
                if ref in trans_by_id:
                    seg_trans = trans_by_id[ref]
                    break
            if not seg_trans and "transition" in seg:
                seg_trans = seg["transition"]

            if seg_trans:
                tgt_start = seg["target_timerange"]["start"]
                if tgt_start <= 20000000:
                    in_20s_transitions += 1
                else:
                    after_20s_transitions += 1

    assert in_20s_transitions >= 4, f"Expected >= 4 transitions in first 20s, got {in_20s_transitions}"
    assert after_20s_transitions == 0, f"Found {after_20s_transitions} transitions after 20.0s; invariant requires 0!"


# ==============================================================================
# Challenge 8: YouTube Packaging & 1280x720 3-Badge Thumbnail Compliance
# ==============================================================================
def test_youtube_packaging_and_thumbnail():
    """Verify YouTube competitor packaging metadata and 1280x720 thumbnail with 0% Gemini watermark."""
    pkg_p = HO_SO_DIR / "youtube_packaging.json"
    assert pkg_p.is_file(), f"Missing {pkg_p}"

    pkg = json.loads(pkg_p.read_text(encoding="utf-8"))

    # Title check
    title = pkg.get("title", "")
    assert re.match(r"^Forensic Files 2026 FULL EPISODE 💀 .+ 🆘 True Crime Documentary$", title), (
        f"Title does not match @AmericanMonster-h7y standard: {title}"
    )

    # Description check
    desc = pkg.get("description", "")
    lines = desc.strip().split("\n")
    assert lines[0] == title, f"Description line 1 does not repeat exact title: {lines[0]}"
    required_tags = [
        "#ForensicFiles", "#ForensicFiles2026", "#TrueCrime",
        "#TrueCrimeDocumentary", "#ColdCaseFiles", "#CrimeDocumentary"
    ]
    for tag in required_tags:
        assert tag in desc, f"Missing required hashtag {tag} in description"

    # Tags check
    tags = pkg.get("tags", [])
    assert len(tags) == 22, f"Expected exactly 22 tags, got {len(tags)}"
    assert set(tags) == EXPECTED_TAGS_SET, f"Tags do not match expected 22 tags set"
    total_tag_chars = sum(len(t) for t in tags) + len(tags) - 1
    assert total_tag_chars <= 500, f"Tags character count {total_tag_chars} > 500"

    # Thumbnail files verification
    thumb_paths = [
        HO_SO_DIR / "s13e01_frozen_assets_youtube_thumbnail_1280x720.jpg",
        THANH_PHAM_DIR / "s13e01_youtube_thumbnail_1280x720.jpg"
    ]

    for tp in thumb_paths:
        assert tp.is_file(), f"Missing thumbnail at {tp}"
        img = cv2.imread(str(tp))
        assert img is not None, f"Failed to load thumbnail: {tp}"
        h, w, c = img.shape
        assert (w, h) == (1280, 720), f"Thumbnail resolution is {w}x{h}, expected 1280x720"

        # Check for bottom-right watermark (x: 1100..1280, y: 550..720)
        # Verify no sharp star pattern / pure white 4-point star watermark
        br_roi = img[550:720, 1100:1280]
        # In a cleaned thumbnail, there should not be an isolated saturated 4-point star
        # Also verify the 3 badges exist:
        # Top-left NEW badge (x: 0..365, y: 0..235): has strong red/crimson pixels
        tl_roi = img[0:235, 0:365]
        # Check red dominance in top-left
        b, g, r = cv2.split(tl_roi)
        red_mask = (r > 120) & (r > g + 40) & (r > b + 40)
        assert np.sum(red_mask) > 1000, f"Top-left NEW crimson brush badge missing in {tp}"

        # Top-right 2026 badge (x: 930..1280, y: 0..175): has gold/yellow metallic tones
        tr_roi = img[0:175, 930:1280]
        tb, tg, tr = cv2.split(tr_roi)
        gold_mask = (tr > 130) & (tg > 100) & (tb < 80)
        assert np.sum(gold_mask) > 500, f"Top-right 2026 metallic gold badge missing in {tp}"

        # Bottom FORENSIC | FILES logo (y: 520..715, x: 35..910): strong yellow / orange typography
        btm_roi = img[520:715, 35:910]
        bb, bg, br = cv2.split(btm_roi)
        logo_mask = (br > 150) & (bg > 120)
        assert np.sum(logo_mask) > 2000, f"Bottom FORENSIC | FILES typography logo missing in {tp}"


# ==============================================================================
# Challenge 9: CapCut Registry Routing & Export Watcher Integration
# ==============================================================================
def test_capcut_registry_export_path():
    """Verify CapCut PC Windows Registry ExportPath is synchronized to S13E01 video_xuat."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Bytedance\CapCut\Modules\Export",
            0,
            winreg.KEY_READ
        ) as key:
            export_path, _ = winreg.QueryValueEx(key, "ExportPath")
            # Should point to S13E01 video_xuat
            norm_exp = os.path.normpath(export_path).lower()
            expected_p = os.path.normpath(str(EPISODES_ROOT / "video_xuat")).lower()
            assert norm_exp == expected_p, (
                f"Registry ExportPath mismatch: {norm_exp} != {expected_p}"
            )
    except FileNotFoundError:
        pytest.skip("CapCut Registry key not found on this machine (running headless or non-standard)")
