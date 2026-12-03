#!/usr/bin/env python3
"""
Empirical Verification Test Suite for Milestone 4 - Challenger 2:
Forensic Files S14E05 Technical Remediation Verification

Verifies:
1. Marathon Prohibition: Single episode duration ~20 min (1166.10s), 0% 2-hour marathon.
2. First 150 Seconds Provenance: 0% generic stock in [00:00-02:30], all authentic case visuals.
3. De-duplication: 0 duplicate clips Hook vs Act 1, station intro 02470_02496 absent.
4. Canonical Folders & Face Biometrics: >= 2 real human faces each in nan_nhan/ & hung_thu/, 0 non-faces.
5. Multi-Timeline Container: Timelines/project.json intact container, never overwritten with draft_content.json.
6. Black Frame Check on Deliverable: 0 black frame windows detected in opening 150s.
7. Supreme Gatekeeper 8-Gate Audit: 8/8 Quantitative Gates PASS with 0 remediation tickets.
"""

import json
import os
import subprocess
import pytest
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
EPISODE_ID = "S14E05"
VIDEO_DELIVERABLE = WORKSPACE_ROOT / "episodes" / EPISODE_ID / "video_xuat" / "Forensic_Files_S14E05_Remotion_NVENC.mp4"
TIMELINE_JSON = WORKSPACE_ROOT / "Remotion_Studio" / "public" / "timelines" / "s14e05.json"
VISUAL_SCRIPT = WORKSPACE_ROOT / "episodes" / EPISODE_ID / "ho_so_tai_lieu" / "visual_script.json"
OVERLAY_MANIFEST = WORKSPACE_ROOT / "episodes" / EPISODE_ID / "ho_so_tai_lieu" / "overlay_manifest.json"
PROJECT_JSON = WORKSPACE_ROOT / "CapCut_Drafts" / "Forensic_Files_S14E05_ASquiresRiches_V4_Full16x9_20m41s" / "Timelines" / "project.json"
DRAFT_CONTENT = WORKSPACE_ROOT / "CapCut_Drafts" / "Forensic_Files_S14E05_ASquiresRiches_V4_Full16x9_20m41s" / "draft_content.json"
NAN_NHAN_DIR = WORKSPACE_ROOT / "episodes" / EPISODE_ID / "nan_nhan"
HUNG_THU_DIR = WORKSPACE_ROOT / "episodes" / EPISODE_ID / "hung_thu"
BOI_CANH_DIR = WORKSPACE_ROOT / "episodes" / EPISODE_ID / "boi_canh"

MEDIA_BUCKETS = {
    "video_vu_an": WORKSPACE_ROOT / "Video_Vu_An",
    "downloads": WORKSPACE_ROOT / "Forensic_Files_iOS27_App" / "downloads",
    "broll_cache": WORKSPACE_ROOT / "Forensic_Files_iOS27_App" / "assets" / "broll_cache",
    "templates": WORKSPACE_ROOT / "Forensic_Files_iOS27_App" / "assets" / "templates",
    "storyblocks_pack": WORKSPACE_ROOT / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack",
    "shared_audio": WORKSPACE_ROOT / "CapCut_Drafts" / "Shared_Resources" / "audio",
    "episodes": WORKSPACE_ROOT / "episodes",
    "assets": WORKSPACE_ROOT / "Forensic_Files_iOS27_App" / "assets",
    "shared_assets": WORKSPACE_ROOT / "assets",
}


def resolve_media_to_disk(src: str) -> Path:
    """Mirrors Remotion core_editor.mjs resolvePublicMediaToDisk."""
    clean = src.replace("\\", "/").lstrip("/")
    if clean.startswith("media/"):
        parts = clean[len("media/"):].split("/")
        bucket = parts[0]
        if bucket in MEDIA_BUCKETS:
            return MEDIA_BUCKETS[bucket].joinpath(*parts[1:])
    return WORKSPACE_ROOT / "Remotion_Studio" / "public" / clean


# ==============================================================================
# 1. Marathon Prohibition Verification
# ==============================================================================
def test_marathon_prohibition_and_single_episode_duration():
    """Verify video deliverable exists, is ~20 minutes (1166.10s), and is NOT a 2-hour marathon."""
    assert VIDEO_DELIVERABLE.is_file(), f"Deliverable video missing: {VIDEO_DELIVERABLE}"
    file_size = VIDEO_DELIVERABLE.stat().st_size
    assert file_size > 500_000_000, f"Deliverable file size unexpectedly small: {file_size} bytes"
    # A 2-hour marathon is typically > 4 GB. S14E05 single episode is ~865 MB.
    assert file_size < 2_000_000_000, f"File size suggests multi-episode or marathon concatenation: {file_size} bytes"

    # FFprobe stream analysis
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration,size,bit_rate:stream=codec_type,codec_name,width,height,r_frame_rate,duration,time_base",
        "-of", "json",
        str(VIDEO_DELIVERABLE)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    probe = json.loads(res.stdout)

    # Format duration
    format_dur = float(probe["format"]["duration"])
    # Target: 1166.10s (~19m 26s). Must be within 1160s - 1175s.
    assert 1160.0 <= format_dur <= 1175.0, f"Video format duration {format_dur}s out of ~20m single episode range!"
    # Marathon check: must be far less than 1 hour (3600s) and 2 hours (7200s)
    assert format_dur < 1800.0, f"Marathon prohibition violation: duration {format_dur}s >= 30m!"

    video_streams = [s for s in probe["streams"] if s["codec_type"] == "video"]
    audio_streams = [s for s in probe["streams"] if s["codec_type"] == "audio"]
    assert len(video_streams) == 1, f"Expected exactly 1 video stream, got {len(video_streams)}"
    assert len(audio_streams) == 1, f"Expected exactly 1 audio stream, got {len(audio_streams)}"

    v_stream = video_streams[0]
    a_stream = audio_streams[0]

    assert v_stream["width"] == 1920, f"Expected 1920 width, got {v_stream['width']}"
    assert v_stream["height"] == 1080, f"Expected 1080 height, got {v_stream['height']}"
    assert v_stream["r_frame_rate"] == "30/1", f"Expected 30 fps, got {v_stream['r_frame_rate']}"
    assert v_stream["time_base"] == "1/15360", f"Expected 15360 timescale, got {v_stream['time_base']}"

    v_dur = float(v_stream["duration"])
    a_dur = float(a_stream["duration"])
    assert 1165.5 <= v_dur <= 1166.5, f"Video stream duration {v_dur}s not close to 1166.10s"
    assert 1165.5 <= a_dur <= 1166.5, f"Audio stream duration {a_dur}s not close to 1166.10s"
    # AV sync delta within 1 frame (33.3ms)
    av_delta = abs(v_dur - a_dur)
    assert av_delta < 0.033, f"Audio-video duration mismatch: {av_delta:.4f}s >= 0.033s"


# ==============================================================================
# 2. First 150 Seconds Provenance Verification [00:00 - 02:30]
# ==============================================================================
def test_first_150_seconds_provenance_zero_generic_stock():
    """Verify that [00:00 - 02:30] contains 0% generic stock and all visuals are authentic case clips/photos."""
    assert TIMELINE_JSON.is_file(), f"Timeline JSON missing: {TIMELINE_JSON}"
    with open(TIMELINE_JSON, "r", encoding="utf-8") as f:
        timeline = json.load(f)

    overlays = timeline.get("overlays", [])
    opening_overlays = [o for o in overlays if o.get("startSec", 0.0) < 150.0]

    assert len(opening_overlays) > 0, "No opening overlays found in timeline"

    storyblocks_in_opening = []
    generic_stock_in_opening = []
    non_case_assets = []
    missing_disk_assets = []

    valid_case_prefixes = (
        "cold_open_v4_",
        "cold_open_",
        "witness_cutaway_",
        "public_case_photos_s14e05",
        "cold_open_case_clips",
        "media/episodes/S14E05/nan_nhan/",
        "media/episodes/S14E05/hung_thu/",
        "media/episodes/S14E05/boi_canh/",
        "media/episodes/S14E05/chung_cu_phap_y/",
        "media/episodes/S14E05/nhan_chung_dieu_tra/",
        "media/episodes/S14E05/cold_open/",
        "episodes/S14E05/",
    )

    for o in opening_overlays:
        src = o.get("src", "")
        start = o.get("startSec", 0.0)
        end = o.get("endSec", 0.0)

        # Check for Storyblocks tokens
        if "broll_sb_" in src.lower() or "-sbv-" in src.lower() or "storyblocks" in src.lower():
            storyblocks_in_opening.append({"slot_id": o.get("id"), "start": start, "end": end, "src": src})

        # Check for generic stock video keywords
        if "stock" in src.lower() or "shutterstock" in src.lower() or "pond5" in src.lower() or "getty" in src.lower():
            generic_stock_in_opening.append({"slot_id": o.get("id"), "start": start, "end": end, "src": src})

        # Check that src maps to authentic case footage or photos
        is_case_asset = any(p in src for p in valid_case_prefixes) or src.startswith("media/episodes/S14E05/")
        if not is_case_asset:
            non_case_assets.append({"slot_id": o.get("id"), "start": start, "end": end, "src": src})

        # Verify disk existence
        disk_file = resolve_media_to_disk(src)
        if not disk_file.is_file():
            missing_disk_assets.append({"slot_id": o.get("id"), "src": src, "resolved": str(disk_file)})

    assert len(storyblocks_in_opening) == 0, f"Found Storyblocks clips in [00:00-02:30]: {storyblocks_in_opening}"
    assert len(generic_stock_in_opening) == 0, f"Found generic stock clips in [00:00-02:30]: {generic_stock_in_opening}"
    assert len(non_case_assets) == 0, f"Found non-case assets in opening: {non_case_assets}"
    assert len(missing_disk_assets) == 0, f"Found missing assets in opening: {missing_disk_assets}"

    # Verify that the 3 relocated Storyblocks clips actually appear at >= 150.0s
    sb_overlays = [o for o in overlays if "broll_sb_" in o.get("src", "").lower()]
    assert len(sb_overlays) >= 3, f"Expected at least 3 Storyblocks B-roll clips in timeline, found {len(sb_overlays)}"
    for sb in sb_overlays:
        assert sb["startSec"] >= 150.0, f"Storyblocks clip {sb.get('src')} starts before 150s: {sb['startSec']}s"


# ==============================================================================
# 3. De-duplication: Teaser Hook (00:01.0) vs Act 1 (00:16.5) & Intro Absence
# ==============================================================================
def test_no_asset_repeats_between_hook_and_act1_and_station_intro_absent():
    """Verify Teaser Hook and Act 1 opening do NOT share duplicate clips, and 02470_02496 is completely absent."""
    with open(TIMELINE_JSON, "r", encoding="utf-8") as f:
        timeline = json.load(f)

    overlays = timeline.get("overlays", [])

    # Find overlay playing at Hook (00:01.0)
    hook_overlays = [o for o in overlays if o["startSec"] <= 1.0 < o["endSec"]]
    # Find overlay playing at Act 1 opening (00:16.5)
    act1_overlays = [o for o in overlays if o["startSec"] <= 16.5 < o["endSec"]]

    assert len(hook_overlays) > 0, "No overlay active at Hook 00:01.0"
    assert len(act1_overlays) > 0, "No overlay active at Act 1 00:16.5"

    hook_clip = hook_overlays[0]
    act1_clip = act1_overlays[0]

    # Verify they are different clips
    assert hook_clip["src"] != act1_clip["src"], (
        f"Duplicate clip between Teaser Hook and Act 1 opening! Both use: {hook_clip['src']}"
    )

    # Verify station intro clip 02470_02496 is absent from timeline
    intro_slug = "02470_02496"
    all_srcs = [o.get("src", "") for o in overlays]
    found_intro_in_timeline = [s for s in all_srcs if intro_slug in s]
    assert len(found_intro_in_timeline) == 0, f"Station intro {intro_slug} found in timeline: {found_intro_in_timeline}"

    # Also search visual_script.json if it exists
    if VISUAL_SCRIPT.is_file():
        with open(VISUAL_SCRIPT, "r", encoding="utf-8") as f:
            v_content = f.read()
        assert intro_slug not in v_content, f"Station intro {intro_slug} found in visual_script.json!"

    # Also search overlay_manifest.json if it exists
    if OVERLAY_MANIFEST.is_file():
        with open(OVERLAY_MANIFEST, "r", encoding="utf-8") as f:
            om_content = f.read()
        assert intro_slug not in om_content, f"Station intro {intro_slug} found in overlay_manifest.json!"

    # Check for intra-opening clip repeats (no clip repeated in first 150 seconds)
    opening_srcs = [o["src"] for o in overlays if o["startSec"] < 150.0 and o.get("type") == "VIDEO"]
    seen_srcs = set()
    repeats = []
    for s in opening_srcs:
        if s in seen_srcs:
            repeats.append(s)
        seen_srcs.add(s)
    assert len(repeats) == 0, f"Duplicate video clips found within first 150s: {repeats}"


# ==============================================================================
# 4. Canonical Folders & Face Biometrics Verification
# ==============================================================================
def test_canonical_folders_and_face_biometrics():
    """Verify nan_nhan/ and hung_thu/ contain >= 2 real human faces each and 0 non-face photos."""
    assert NAN_NHAN_DIR.is_dir(), f"nan_nhan directory missing: {NAN_NHAN_DIR}"
    assert HUNG_THU_DIR.is_dir(), f"hung_thu directory missing: {HUNG_THU_DIR}"
    assert BOI_CANH_DIR.is_dir(), f"boi_canh directory missing: {BOI_CANH_DIR}"

    nan_files = [f for f in NAN_NHAN_DIR.glob("*.jpg") if not f.name.startswith("_")]
    hung_files = [f for f in HUNG_THU_DIR.glob("*.jpg") if not f.name.startswith("_")]

    assert len(nan_files) >= 2, f"nan_nhan quota violation: {len(nan_files)} < 2"
    assert len(hung_files) >= 2, f"hung_thu quota violation: {len(hung_files)} < 2"

    # Confirm memorial photo is in boi_canh and NOT in nan_nhan
    memorial_file_nan = NAN_NHAN_DIR / "archival_news_photo_justin_newman_memorial.jpg"
    memorial_file_boi = BOI_CANH_DIR / "archival_news_photo_justin_newman_memorial.jpg"
    assert not memorial_file_nan.is_file(), f"Memorial photo still present in nan_nhan: {memorial_file_nan}"
    assert memorial_file_boi.is_file(), f"Memorial photo missing from boi_canh: {memorial_file_boi}"

    # Confirm motel standoff photo is in boi_canh and NOT in hung_thu
    standoff_file_hung = HUNG_THU_DIR / "archival_photo_eureka_motel_standoff.jpg"
    standoff_file_boi = BOI_CANH_DIR / "archival_photo_eureka_motel_standoff.jpg"
    assert not standoff_file_hung.is_file(), f"Motel standoff photo still present in hung_thu: {standoff_file_hung}"
    assert standoff_file_boi.is_file(), f"Motel standoff photo missing from boi_canh: {standoff_file_boi}"

    # Run face detection on every portrait in nan_nhan and hung_thu via PortraitIdentityVerifier
    import sys
    APP_ROOT = str(WORKSPACE_ROOT / "Forensic_Files_iOS27_App")
    if APP_ROOT not in sys.path:
        sys.path.insert(0, APP_ROOT)

    from core.adapters.portrait_identity_verifier import PortraitIdentityVerifier
    verifier = PortraitIdentityVerifier.instance()

    nan_audit = verifier.audit_portrait_subfolder(NAN_NHAN_DIR)
    assert nan_audit.get("passed") is True, f"nan_audit failed: {nan_audit}"
    assert len(nan_audit.get("violations", [])) == 0, f"nan_nhan face violations: {nan_audit.get('violations')}"
    assert nan_audit.get("file_count", 0) >= 2, f"nan_nhan file count < 2: {nan_audit}"
    for f_info in nan_audit.get("files", []):
        assert f_info["human_face_count"] >= 1, f"0 human faces in {f_info['filename']}"
        assert not f_info["statue_flag"], f"Stone statue / non-human detected in {f_info['filename']}"

    hung_audit = verifier.audit_portrait_subfolder(HUNG_THU_DIR)
    assert hung_audit.get("passed") is True, f"hung_audit failed: {hung_audit}"
    assert len(hung_audit.get("violations", [])) == 0, f"hung_thu face violations: {hung_audit.get('violations')}"
    assert hung_audit.get("file_count", 0) >= 2, f"hung_thu file count < 2: {hung_audit}"
    for f_info in hung_audit.get("files", []):
        assert f_info["human_face_count"] >= 1, f"0 human faces in {f_info['filename']}"
        assert not f_info["statue_flag"], f"Stone statue / non-human detected in {f_info['filename']}"

    # Cross-folder identity non-collision check
    cross_res = verifier.verify_cross_folder_non_identity(
        NAN_NHAN_DIR,
        HUNG_THU_DIR,
        max_allowed_cosine=0.28,
        valid_items_a=nan_audit.get("_valid_face_items"),
        valid_items_b=hung_audit.get("_valid_face_items"),
    )
    assert len(cross_res.get("violations", [])) == 0, f"Victim-suspect facial collision detected: {cross_res}"


# ==============================================================================
# 5. Multi-Timeline Container Integrity Verification
# ==============================================================================
def test_multi_timeline_container_integrity():
    """Verify Timelines/project.json is intact as a Multi-Timeline container and was NEVER overwritten."""
    assert PROJECT_JSON.is_file(), f"Timelines/project.json missing: {PROJECT_JSON}"
    assert DRAFT_CONTENT.is_file(), f"draft_content.json missing: {DRAFT_CONTENT}"

    with open(PROJECT_JSON, "r", encoding="utf-8") as f:
        proj_data = json.load(f)

    # Must contain Multi-Timeline container keys
    assert "config" in proj_data, "Missing 'config' key in project.json"
    assert "main_timeline_id" in proj_data, "Missing 'main_timeline_id' key in project.json"
    assert "timelines" in proj_data, "Missing 'timelines' key in project.json"
    assert isinstance(proj_data["timelines"], list), "'timelines' in project.json must be a list"
    assert len(proj_data["timelines"]) >= 1, "'timelines' list must contain at least 1 timeline entry"

    # Must NOT contain draft_content.json signatures
    forbidden_keys = ["canvas_config", "tracks", "materials", "free_render_index_mode_on"]
    for k in forbidden_keys:
        assert k not in proj_data, f"project.json was corrupted or overwritten with draft_content.json! Found key '{k}'"

    # Compare with draft_content.json
    with open(DRAFT_CONTENT, "r", encoding="utf-8") as f:
        draft_data = json.load(f)

    assert "tracks" in draft_data, "draft_content.json missing 'tracks'"
    assert proj_data.get("id") != draft_data.get("id") or "main_timeline_id" not in draft_data, (
        "project.json and draft_content.json have duplicate structures!"
    )


# ==============================================================================
# 6. Black Frame Detection on Rendered Video Opening [00:00 - 02:30]
# ==============================================================================
def test_no_black_frames_in_first_150_seconds():
    """Verify FFmpeg blackdetect finds exactly 0 black frame windows in the opening 150 seconds."""
    cmd = [
        "ffmpeg",
        "-ss", "0",
        "-t", "150",
        "-i", str(VIDEO_DELIVERABLE),
        "-vf", "blackdetect=d=0.1:pix_th=0.00",
        "-f", "null",
        "-"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    stderr = res.stderr
    black_starts = [line for line in stderr.splitlines() if "black_start:" in line]
    assert len(black_starts) == 0, f"Detected black frame windows in opening 150s: {black_starts}"


# ==============================================================================
# 7. Supreme Gatekeeper 8-Gate Audit Verification
# ==============================================================================
def test_supreme_gatekeeper_8gate_adversarial_audit_pass():
    """Verify that all 8 quantitative production gates pass with 0 remediation tickets."""
    import sys
    WORKSPACE_STR = str(WORKSPACE_ROOT)
    if WORKSPACE_STR not in sys.path:
        sys.path.insert(0, WORKSPACE_STR)
    from scripts.audit_episode_adversarial import run_8gate_adversarial_audit

    audit_res = run_8gate_adversarial_audit(EPISODE_ID, engine="remotion")
    assert audit_res.get("final_verdict") == "PASS", f"Audit verdict not PASS: {audit_res.get('final_verdict')}"
    assert audit_res.get("binary_veto_exercised") is False, "Binary veto exercised!"
    assert len(audit_res.get("remediation_tickets", [])) == 0, (
        f"Remediation tickets remaining: {audit_res.get('remediation_tickets')}"
    )

    gate_verdicts = audit_res.get("gate_verdicts", {})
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
    for gate_name in expected_gates:
        assert gate_name in gate_verdicts, f"Missing gate {gate_name} in audit results"
        assert gate_verdicts[gate_name].get("status") == "PASS", f"Gate {gate_name} failed: {gate_verdicts[gate_name]}"
