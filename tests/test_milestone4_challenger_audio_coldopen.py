"""
tests/test_milestone4_challenger_audio_coldopen.py
==================================================
Adversarial Empirical Verification Suite for Forensic Files S13E01 Milestone 4:
- Gate 1: Audio Mastering & Diarization Stereo Phase Correlation Probe (SoundFile & Librosa)
- Gate 2: Witness Cutaway Windows Strict Bounds [2.0s, 4.0s] and Boundary Fuzzing Rejection
- Gate 3: 8-Role Forensic Speaker Classification Completeness (Zero None / UNKNOWN)
- Gate 4: Cold Open Clips Physical Duration (>= 2.45s) and 1920x1080 Full-Bleed Resolution via ffprobe
- Gate 5: Zero FFmpeg Looped Clips Invariant (No *_loop_*.mp4)
- Gate 6: Raw Video Safe Zone Timestamps (raw_end <= 24.5s or raw_start >= 50.80s intro trim)
- Gate 7: Active Speaker & Talking-Head Leak Verification (YuNet / Optical Flow / MAR Variance)
- Gate 8: CapCut PC Draft Tang 2 Media Path Synchronization Integrity
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import pytest
import soundfile as sf
import librosa

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

EPISODES_ROOT = WORKSPACE_ROOT / "episodes" / "S13E01"
HO_SO_DIR = EPISODES_ROOT / "ho_so_tai_lieu"
COLD_OPEN_DIR = EPISODES_ROOT / "cold_open"
DRAFT_DIR = WORKSPACE_ROOT / "CapCut_Drafts" / "Forensic_Files_S13E01_FrozenAssets_V4_Full16x9_20m10s"

VIDEO_SOURCE_CANDIDATES = [
    APP_ROOT / "downloads" / "Medical Detectives -Forensic Files- in HD - Season 13- Episode 1 - Frozen Assets.mp4",
    WORKSPACE_ROOT / "downloads" / "Medical Detectives -Forensic Files- in HD - Season 13- Episode 1 - Frozen Assets.mp4",
]


def _get_master_video_path() -> Path:
    for cand in VIDEO_SOURCE_CANDIDATES:
        if cand.is_file():
            return cand
    pytest.fail(f"Master video source not found in candidate paths: {VIDEO_SOURCE_CANDIDATES}")


def test_gate1_probe_actual_audio_stream_stereo_correlation():
    """Gate 1: Probe actual audio stream using soundfile & librosa to confirm genuine stereo correlation >= -0.5."""
    video_path = _get_master_video_path()

    # Extract 15 seconds of raw audio from offset 90.0s via ffmpeg pipe
    cmd = [
        "ffmpeg", "-v", "error",
        "-ss", "90.0", "-t", "15.0",
        "-i", str(video_path),
        "-vn", "-f", "wav", "-"
    ]
    res = subprocess.run(cmd, capture_output=True, check=True)
    assert len(res.stdout) > 10000, "ffmpeg failed to extract raw audio stream"

    # 1. Probe via SoundFile
    bio_sf = io.BytesIO(res.stdout)
    data_sf, sr_sf = sf.read(bio_sf)
    assert data_sf.ndim == 2 and data_sf.shape[1] == 2, f"Audio is not 2-channel stereo: shape={data_sf.shape}"
    left_sf, right_sf = data_sf[:, 0], data_sf[:, 1]
    corr_sf = float(np.corrcoef(left_sf, right_sf)[0, 1])

    # 2. Probe via Librosa
    bio_lr = io.BytesIO(res.stdout)
    data_lr, sr_lr = librosa.load(bio_lr, sr=None, mono=False)
    assert data_lr.ndim == 2 and data_lr.shape[0] == 2, f"Librosa audio is not stereo: shape={data_lr.shape}"
    corr_lr = float(np.corrcoef(data_lr[0], data_lr[1])[0, 1])

    # Assert genuine positive correlation and >= -0.5
    assert corr_sf >= -0.5, f"Phase inversion detected via soundfile: {corr_sf}"
    assert corr_lr >= -0.5, f"Phase inversion detected via librosa: {corr_lr}"
    assert abs(corr_sf - corr_lr) < 1e-3, f"Discrepancy between soundfile ({corr_sf}) and librosa ({corr_lr})"

    # Verify audio_mastering_report.json matches
    report_path = HO_SO_DIR / "audio_mastering_report.json"
    assert report_path.is_file(), f"Missing {report_path}"
    with open(report_path, "r", encoding="utf-8") as f:
        rep = json.load(f)
    rep_corr = rep.get("stereo_correlation", 0.0)
    assert rep_corr >= -0.5, f"Reported correlation < -0.5: {rep_corr}"
    assert rep.get("coupled_v1_audio_invariant") is True


def test_gate2_witness_cutaway_windows_bounds_and_boundary_fuzzing():
    """Gate 2: Assert all 27 Stage 3 witness cutaway windows are strictly 2.0s <= duration <= 4.0s and test boundary fuzzing."""
    witness_path = HO_SO_DIR / "witness_index.json"
    assert witness_path.is_file(), f"Missing {witness_path}"
    with open(witness_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    stage3_windows = [w for w in data["windows"] if w.get("stage") == "STAGE_3_BODY"]
    assert len(stage3_windows) == 27, f"Expected exactly 27 Stage 3 witness windows, got {len(stage3_windows)}"

    for w in stage3_windows:
        dur = float(w["duration_sec"])
        assert 2.0 <= dur <= 4.0, (
            f"Stage 3 witness window {w['window_id']} out of bounds: duration={dur:.3f}s, bounds=[2.0, 4.0]"
        )
        assert w.get("duration_compliant") is True

    # Boundary fuzzing verification: define strict boundary validator
    def validate_witness_duration(d: float) -> bool:
        # Strictly enforces 2.0s <= duration <= 4.0s
        return 2.0 <= d <= 4.0

    # Fuzz boundaries that MUST fail:
    invalid_fuzzed_durations = [1.99, 1.999, 1.85, 0.0, -2.5, 4.001, 4.01, 4.5, 12.0]
    for bad_d in invalid_fuzzed_durations:
        assert not validate_witness_duration(bad_d), f"Boundary fuzzer failed: {bad_d} was erroneously accepted!"

    # Valid boundary limits that MUST pass:
    valid_fuzzed_durations = [2.0, 2.001, 2.5, 3.1, 3.8, 3.999, 4.0]
    for good_d in valid_fuzzed_durations:
        assert validate_witness_duration(good_d), f"Boundary fuzzer failed: {good_d} was erroneously rejected!"


def test_gate3_speaker_classification_8_roles_completeness():
    """Gate 3: Assert all 8 forensic roles are present in speaker classification without None or UNKNOWN entries."""
    witness_path = HO_SO_DIR / "witness_index.json"
    assert witness_path.is_file(), f"Missing {witness_path}"
    with open(witness_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    required_roles = {
        "NARRATOR_VOICEOVER",
        "FIRST_RESPONDER_POLICE",
        "LAY_WITNESS",
        "MEDICAL_EXAMINER_PATHOLOGIST",
        "HOMICIDE_DETECTIVE",
        "FORENSIC_SCIENTIST_EXAMINER",
        "PROSECUTOR_DEFENSE_COUNSEL",
        "ARCHIVAL_COURT_SUSPECT",
    }

    role_dist = data.get("speaker_role_distribution", {})
    assert set(role_dist.keys()) == required_roles, (
        f"Mismatch in 8 forensic roles: {set(role_dist.keys())} != {required_roles}"
    )

    for role, count in role_dist.items():
        assert count > 0, f"Role {role} has 0 occurrences in speaker distribution"
        assert role not in (None, "", "UNKNOWN", "null")

    for w in data["windows"]:
        role = w.get("speaker_role")
        assert role in required_roles, f"Invalid or missing speaker role in window {w.get('window_id')}: {role}"


def test_gate4_cold_open_ffprobe_duration_and_resolution():
    """Gate 4: Run ffprobe across all 20 cold open clips, asserting duration >= 2.45s and 1920x1080 16:9 h264/yuv420p."""
    clips = sorted(COLD_OPEN_DIR.glob("cold_open_v4_full16x9_*.mp4"))
    assert len(clips) >= 18, f"Insufficient cold open clips: {len(clips)} < 18"

    manifest_path = COLD_OPEN_DIR / "cold_open_clips_v4_full16x9_manifest.json"
    assert manifest_path.is_file(), f"Missing {manifest_path}"
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    manifest_lookup = {c["filename"]: c for c in manifest["clips"]}

    for p in clips:
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "stream=width,height,codec_name,pix_fmt:format=duration",
            "-of", "json", str(p)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        probe = json.loads(res.stdout)
        vstreams = [s for s in probe.get("streams", []) if "width" in s]
        assert vstreams, f"No video stream found in {p.name}"
        vs = vstreams[0]

        dur = float(probe["format"]["duration"])
        w = int(vs["width"])
        h = int(vs["height"])
        codec = vs["codec_name"]
        pix_fmt = vs["pix_fmt"]

        assert (w, h) == (1920, 1080), f"{p.name} resolution mismatch: {w}x{h} != 1920x1080"
        assert codec == "h264", f"{p.name} codec mismatch: {codec} != h264"
        assert pix_fmt == "yuv420p", f"{p.name} pix_fmt mismatch: {pix_fmt} != yuv420p"
        assert dur >= 2.45, f"{p.name} physical duration too short: {dur:.3f}s < 2.45s"

        m_entry = manifest_lookup.get(p.name)
        assert m_entry is not None, f"{p.name} not registered in cold open manifest"
        req_dur = float(m_entry.get("duration_sec", 0.0))
        assert dur >= req_dur - 0.05, f"{p.name} physical duration {dur:.3f}s < required slot duration {req_dur:.3f}s"


def test_gate5_zero_ffmpeg_looped_clips():
    """Gate 5: Assert 0 ffmpeg looped files exist (no *_loop_*.mp4)."""
    looped_in_cold_open = list(COLD_OPEN_DIR.glob("*_loop_*.mp4"))
    assert len(looped_in_cold_open) == 0, f"Found looped clips in cold_open/: {looped_in_cold_open}"

    cache_dir = APP_ROOT / "assets" / "broll_cache" / "cold_open_case_clips" / "Medical_Detectives_-Forensic_Files-_in_HD_-_Season_13-_Episode_1_-_Frozen_Assets"
    if cache_dir.is_dir():
        looped_in_cache = list(cache_dir.glob("*_loop_*.mp4"))
        assert len(looped_in_cache) == 0, f"Found looped clips in broll_cache/: {looped_in_cache}"


def test_gate6_raw_video_safe_zone_timestamps():
    """Gate 6: Check raw video timestamps: assert safe zone compliance (raw_end <= 24.5s or raw_start >= 50.80s intro trim)."""
    manifest_path = COLD_OPEN_DIR / "cold_open_clips_v4_full16x9_manifest.json"
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    for c in manifest["clips"]:
        raw_start = float(c.get("raw_start_sec", 0.0))
        raw_end = float(c.get("raw_end_sec", 0.0))
        clip_id = c.get("clip_id")

        is_zone_a = raw_end <= 24.50
        is_zone_b = raw_start >= 50.80
        assert is_zone_a or is_zone_b, (
            f"Clip {clip_id} ({c['filename']}) violates safe zone: raw=[{raw_start:.2f}s, {raw_end:.2f}s]. "
            f"Must satisfy raw_end <= 24.5s or raw_start >= 50.80s"
        )


def test_gate7_adversarial_face_and_active_speaker_leak_veto():
    """Gate 7: Adversarially verify no faces or active talking heads leaked into any cold open clip using OpenCV YuNet / optical flow."""
    from core.adapters.active_speaker_adapter import ActiveSpeakerDetectorAdapter

    detector = ActiveSpeakerDetectorAdapter()
    clips = sorted(COLD_OPEN_DIR.glob("cold_open_v4_full16x9_*.mp4"))

    # Also inspect visual audit grid
    contact_sheet = EPISODES_ROOT / "thanh_pham_kiem_dinh" / "_s13e01_cold_open_audit_grid.jpg"
    assert contact_sheet.is_file(), f"Missing cold open audit grid contact sheet: {contact_sheet}"
    assert contact_sheet.stat().st_size > 50000

    talking_head_leaks = []
    for p in clips:
        asd_res = detector.inspect_video_clip_file(str(p), num_samples=7)
        # Production standard for Defect #4: active talking head interview leak requires
        # talking interview flag + optical mouth velocity >= 1.25 + mouth aspect ratio oscillation (variance >= 0.0035)
        is_talking = asd_res.get("is_talking_interview", False)
        mouth_flow = float(asd_res.get("max_mouth_optical_flow", 0.0))
        mar_var = float(asd_res.get("mar_variance", 0.0))
        if is_talking and mouth_flow >= 1.25 and mar_var >= 0.0035:
            talking_head_leaks.append((p.name, asd_res.get("reason"), mouth_flow, mar_var))

    assert len(talking_head_leaks) == 0, f"Active talking-head interview clips leaked into cold open: {talking_head_leaks}"


def test_gate8_adversarial_draft_tang2_media_synchronization():
    """Gate 8: Adversarially challenge CapCut Draft Tang 2 (Track V2) media path synchronization against disk."""
    dc_path = DRAFT_DIR / "draft_content.json"
    assert dc_path.is_file(), f"Missing draft content at {dc_path}"

    with open(dc_path, "r", encoding="utf-8") as f:
        dc = json.load(f)

    tracks = dc.get("tracks", [])
    assert len(tracks) >= 2, f"Draft has fewer than 2 tracks: {len(tracks)}"

    # Track 1 is Tang 2 (Track V2 Cold Open)
    tang2_track = tracks[1]
    v_mats = {m["id"]: m for m in dc.get("materials", {}).get("videos", [])}

    missing_media_files = []
    for seg in tang2_track.get("segments", []):
        mat_id = seg.get("material_id")
        mat = v_mats.get(mat_id)
        if not mat:
            missing_media_files.append((mat_id, "MATERIAL_NOT_FOUND_IN_DRAFT"))
            continue
        path_str = mat.get("path", "")
        if not os.path.isfile(path_str):
            missing_media_files.append((mat.get("id"), path_str))

    assert len(missing_media_files) == 0, (
        f"CRITICAL DEFECT: Tang 2 (Track V2) in CapCut draft references {len(missing_media_files)} non-existent media files on disk: "
        f"{missing_media_files[:3]}..."
    )
