#!/usr/bin/env python3
"""
scripts/compile_remotion_timeline.py
====================================
Universal Manifest Compiler for Forensic Files Remastered Documentary Pipeline.

Translates CapCut PC v140.0.0 drafts (draft_content.json) or canonical episode
manifests (visual_script.json / overlay_manifest.json) into Remotion 4.0
timeline JSON specifications (e.g. Remotion_Studio/public/timelines/s14e05.json).

Enforces:
1. Microsecond timing translation: t_sec = us / 1,000,000.0 (30 fps frame boundaries).
2. 4-Track hierarchy & Z-index layering:
   - Track 0 (Tầng 1): mainTrack with Conditional DAR (scale=1.0 for 16:9 HD, trimBeforeSec=40.0)
   - Track 1 (Tầng 2): Cold Open & Case Video (trackIndex: 2)
   - Track 2 (Tầng 3): Forensic Science Exhibits & Context Photos (trackIndex: 3)
   - Track 3 (Tầng 4): Victim/Perpetrator Portraits & Courtroom B-Roll (trackIndex: 4)
3. Ken Burns keyframes translation:
   - Alternating ~2.0%/s zoom (zoom-in vs zoom-out) preserving CapCut common_keyframes
4. Stage 1 native transitions:
   - Sets transitionFrames: 15 (0.5s at 30 fps) for cuts in Stage 1 [0s - 20s]
5. Strict schema validation against Remotion_Studio/src/schema.ts via Zod.
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))


def get_repo_root() -> Path:
    """Returns absolute path to the repository root."""
    return WORKSPACE_ROOT


def to_public_media_path(raw_path: str, repo_root: Path) -> str:
    """
    Converts an absolute or relative filesystem path into a Remotion `media/*` path
    served by the HTTP 206 Range media streamer on 127.0.0.1:3123.
    """
    if not raw_path:
        return ""
    norm = raw_path.replace("\\", "/").strip()
    if norm.startswith("media/") or norm.startswith("http://") or norm.startswith("https://"):
        return norm

    # Remove absolute drive and package roots
    root_str = str(repo_root).replace("\\", "/") + "/"
    if norm.startswith(root_str):
        norm = norm[len(root_str):]
    else:
        # Regex strip Windows drive roots like D:/True_Crime_Documentary_Full_Package/
        norm = re.sub(r"^[a-zA-Z]:/[^/]*/True_Crime_Documentary_Full_Package/", "", norm)
        norm = re.sub(r"^[a-zA-Z]:/True_Crime_Documentary_Full_Package/", "", norm)

    # Route to appropriate media bucket mount
    if "Forensic_Files_iOS27_App/downloads/" in norm:
        sub = norm.split("Forensic_Files_iOS27_App/downloads/")[1]
        return f"media/downloads/{sub}"
    if "Forensic_Files_iOS27_App/assets/broll_cache/" in norm:
        sub = norm.split("Forensic_Files_iOS27_App/assets/broll_cache/")[1]
        return f"media/broll_cache/{sub}"
    if "Forensic_Files_iOS27_App/assets/templates/" in norm:
        sub = norm.split("Forensic_Files_iOS27_App/assets/templates/")[1]
        return f"media/templates/{sub}"
    if "Forensic_Files_iOS27_App/assets/storyblocks_pack/" in norm:
        sub = norm.split("Forensic_Files_iOS27_App/assets/storyblocks_pack/")[1]
        return f"media/storyblocks_pack/{sub}"
    if "Forensic_Files_iOS27_App/assets/" in norm:
        sub = norm.split("Forensic_Files_iOS27_App/assets/")[1]
        return f"media/assets/{sub}"
    if "Video_Vu_An/" in norm:
        sub = norm.split("Video_Vu_An/")[1]
        return f"media/video_vu_an/{sub}"
    if "episodes/" in norm:
        sub = norm.split("episodes/")[1]
        return f"media/episodes/{sub}"
    if "assets/" in norm:
        sub = norm.split("assets/")[1]
        return f"media/shared_assets/{sub}"

    # Default fallback
    return f"media/{norm.lstrip('/')}"


def _is_s14e05_locked_v5(episode: str, repo_root: Path) -> bool:
    ep_up = str(episode or "").strip().upper()
    if ep_up != "S14E05":
        return False
    if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1":
        return False
    return not (repo_root / "episodes" / "S14E05" / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json").is_file()


def determine_ken_burns(segment: dict, is_image: bool, alt_index: int) -> str:
    """
    Translates CapCut keyframes or applies alternating ~2.0%/s Ken Burns zoom.
    """
    common_kfs = segment.get("common_keyframes", [])
    for kf_group in common_kfs:
        prop = kf_group.get("property_type")
        kf_list = kf_group.get("keyframe_list", [])
        if prop == "KFTypeScaleX" and len(kf_list) >= 2:
            start_val = kf_list[0].get("values", [1.0])[0]
            end_val = kf_list[-1].get("values", [1.0])[0]
            if end_val > start_val + 0.01:
                return "zoom-in"
            elif end_val < start_val - 0.01:
                return "zoom-out"

        if prop == "KFTypePositionX" and len(kf_list) >= 2:
            start_x = kf_list[0].get("values", [0.0])[0]
            end_x = kf_list[-1].get("values", [0.0])[0]
            if end_x < start_x - 0.01:
                return "pan-left"
            elif end_x > start_x + 0.01:
                return "pan-right"

    if is_image:
        return "zoom-in" if alt_index % 2 == 0 else "zoom-out"

    return "none"


def determine_source_method(public_path: str) -> str:
    """Categorizes the provenance of the asset."""
    if "video_vu_an" in public_path.lower():
        return "Video_Vu_An Storyblocks HD"
    if "cold_open" in public_path.lower():
        return "Authentic Cold Open Clip"
    if any(k in public_path.lower() for k in ["nan_nhan", "hung_thu", "boi_canh", "chung_cu_phap_y", "public_case_photos"]):
        return "Authentic Case Photo"
    return "B-Roll"


def find_capcut_draft(episode: str, repo_root: Path, draft_dir_override: str = None) -> Path:
    """Finds the CapCut draft_content.json for the specified episode."""
    if draft_dir_override:
        p = Path(draft_dir_override)
        if p.is_file() and p.name == "draft_content.json":
            return p
        if (p / "draft_content.json").is_file():
            return p / "draft_content.json"
        raise FileNotFoundError(f"Specified draft directory does not contain draft_content.json: {draft_dir_override}")

    drafts_root = repo_root / "CapCut_Drafts"
    # Prefer V4 drafts first
    candidates = list(drafts_root.glob(f"*{episode}*V4*")) + list(drafts_root.glob(f"*{episode}*"))
    for cand in candidates:
        draft_file = cand / "draft_content.json"
        if draft_file.is_file():
            return draft_file

    raise FileNotFoundError(f"Could not locate CapCut draft for episode {episode} in {drafts_root}")


def compile_timeline_from_capcut_draft(
    episode: str,
    draft_file: Path,
    repo_root: Path,
    fps: int = 30,
) -> dict:
    """
    Compiles CapCut PC draft_content.json into Remotion timeline JSON.
    """
    with open(draft_file, "r", encoding="utf-8") as f:
        draft = json.load(f)

    materials = draft.get("materials", {})
    videos_map = {v["id"]: v for v in materials.get("videos", [])}
    transitions_map = {t["id"]: t for t in materials.get("transitions", [])}
    tracks = draft.get("tracks", [])

    if len(tracks) < 1:
        raise ValueError(f"Draft {draft_file} contains no tracks")

    # 1. Track 0: Main broadcast track (Tầng 1)
    track_0 = tracks[0]
    seg_0 = track_0["segments"][0] if track_0.get("segments") else {}
    mat_0_id = seg_0.get("material_id")
    mat_0 = videos_map.get(mat_0_id, {})
    raw_video_path = mat_0.get("path", "")
    video_src = to_public_media_path(raw_video_path, repo_root)

    # Trim before sec (e.g. 40.0s for S14E05 broadcast bumper elimination)
    source_timerange = seg_0.get("source_timerange", {})
    trim_before_sec = round(source_timerange.get("start", 40_000_000) / 1_000_000.0, 3)

    target_timerange = seg_0.get("target_timerange", {})
    duration_sec = round(target_timerange.get("duration", 1_197_040_000) / 1_000_000.0, 3)

    # Mastered Audio resolution (Requirement R1, R7 & Milestone 2)
    audio_src = None
    ep_audio_wav = repo_root / "episodes" / episode / "audio" / "audio_mastered_isolated_vocals.wav"
    ep_mastered_wav = repo_root / "episodes" / episode / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav"
    suno_mixed_wav = repo_root / "assets" / "suno_audio_library" / "stems_cache" / f"{episode}_suno_mixed_full.wav"
    suno_vocals_wav = repo_root / "assets" / "suno_audio_library" / "stems_cache" / f"{episode}_vocals_full.wav"

    target_audio = None
    if ep_mastered_wav.is_file():
        audio_src = to_public_media_path(str(ep_mastered_wav), repo_root)
        target_audio = ep_mastered_wav
    elif ep_audio_wav.is_file():
        audio_src = to_public_media_path(str(ep_audio_wav), repo_root)
        target_audio = ep_audio_wav
    elif suno_mixed_wav.is_file():
        audio_src = to_public_media_path(str(suno_mixed_wav), repo_root)
        target_audio = suno_mixed_wav
    elif suno_vocals_wav.is_file():
        audio_src = to_public_media_path(str(suno_vocals_wav), repo_root)
        target_audio = suno_vocals_wav

    if target_audio and target_audio.is_file():
        try:
            import wave
            with wave.open(str(target_audio), "rb") as wf:
                duration_sec = round(wf.getnframes() / float(wf.getframerate()), 3)
        except Exception:
            if episode.upper() == "S14E05":
                duration_sec = 1166.100
    elif episode.upper() == "S14E05":
        duration_sec = 1166.10

    # Determine Conditional DAR
    # S14 is 16:9 HD -> scale=1.0, transX=0.0, transY=0.0
    # Earlier SD seasons (S01-S12) -> scale=1.3347, transX=0.0, transY=-0.096
    is_sd_season = bool(re.search(r"S0[1-9]|S1[0-2]", episode, re.IGNORECASE))
    scale = 1.3347458 if is_sd_season else 1.0
    trans_x = 0.0
    trans_y = -0.0960452 if is_sd_season else 0.0

    main_track = {
        "videoSrc": video_src,
        "trimBeforeSec": trim_before_sec,
        "part1DurationSec": duration_sec,
        "volume": 1.0,
        "playbackRate": 1.0,
        "scale": scale,
        "transX": trans_x,
        "transY": trans_y,
        "rotationDeg": 0.0,
        "tailImageSrc": "media/templates/static_tail_skyscraper.jpg",
        "tailAudioSegments": [],
    }
    if audio_src:
        main_track["audioSrc"] = audio_src

    # 2. Tracks 1..3: Overlay tracks (Tầng 2..4)
    # Track 1 -> trackIndex: 2 (Cold Open / B-roll)
    # Track 2 -> trackIndex: 3 (Forensic Exhibits / Context Photos)
    # Track 3 -> trackIndex: 4 (Portraits / Witnesses / Courtroom)
    track_mapping = [
        (1, 2, "Tầng 2 (Cold Open Clips)"),
        (2, 3, "Tầng 3 (Forensics & Context)"),
        (3, 4, "Tầng 4 (Portraits & Courtroom B-roll)"),
    ]

    raw_overlays = []
    photo_alt_counter = 0

    for capcut_tr_idx, remotion_tr_idx, tr_desc in track_mapping:
        if capcut_tr_idx >= len(tracks):
            continue
        track = tracks[capcut_tr_idx]
        segments = track.get("segments", [])

        for seg in segments:
            mat_id = seg.get("material_id")
            mat = videos_map.get(mat_id, {})
            raw_path = mat.get("path", "")
            if not raw_path:
                continue

            pub_src = to_public_media_path(raw_path, repo_root)
            tgt_tr = seg.get("target_timerange", {})
            src_tr = seg.get("source_timerange", {})

            start_sec = round(tgt_tr.get("start", 0) / 1_000_000.0, 3)
            dur_sec = round(tgt_tr.get("duration", 0) / 1_000_000.0, 3)
            end_sec = round(start_sec + dur_sec, 3)

            if dur_sec <= 0:
                continue

            is_photo = (
                mat.get("type") == "photo"
                or raw_path.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
            )
            media_type = "IMAGE" if is_photo else "VIDEO"

            # Trim before frames for video
            trim_sec = round(src_tr.get("start", 0) / 1_000_000.0, 3) if not is_photo else 0.0

            # Ken Burns animation
            kb = determine_ken_burns(seg, is_photo, photo_alt_counter)
            if is_photo:
                photo_alt_counter += 1

            # Transitions: check extra_material_refs for transitions
            trans_frames = 0
            extra_refs = seg.get("extra_material_refs", [])
            for ref_id in extra_refs:
                if ref_id in transitions_map:
                    tr_mat = transitions_map[ref_id]
                    tr_dur_us = tr_mat.get("duration", 500_000)
                    trans_frames = max(1, round((tr_dur_us / 1_000_000.0) * fps))
                    break

            # Stage 1 [0s - 30s] transition rule (strictly 0 for start_sec >= 30.0; 4-frame 1-way fade-in in Stage 1)
            if start_sec >= 30.0:
                trans_frames = 0
            else:
                trans_frames = 4

            # Apply R3 & R4 corrections for locked legacy S14E05 only
            if _is_s14e05_locked_v5(episode, repo_root):
                if "cold_open_v4_full16x9_01_02470_02496" in raw_path:
                    pub_src = "media/broll_cache/cold_open_case_clips/Medical_Detectives_-Forensic_Files-_in_HD_-_Season_14-_Episode_5_-_A_Squire-s_Riches/cold_open_v4_full16x9_01_00095_00121_1080p.mp4"
                    label = "cold_open_v4_full16x9_01_00095_00121_1080p.mp4"
                elif start_sec < 16.0 and "s14e05_case_03" in raw_path:
                    pub_src = "media/broll_cache/public_case_photos_s14e05/s14e05_case_07_lake_county_sheriff_patrol_cruiser.jpg"
                    label = "s14e05_case_07_lake_county_sheriff_patrol_cruiser.jpg"
                elif "detectives-team-reviews-documents" in raw_path:
                    pub_src = "media/broll_cache/public_case_photos_s14e05/s14e05_case_31_odontology_dental_cast_exhibit.jpg"
                    media_type = "IMAGE"
                    remotion_tr_idx = 3
                    is_photo = True
                    kb = "zoom-in"
                    label = "s14e05_case_31_odontology_dental_cast_exhibit.jpg"
                elif "police-detective-throws-file" in raw_path:
                    pub_src = "media/broll_cache/public_case_photos_s14e05/s14e05_case_32_charred_wallet_evidence_marker_exhibit.jpg"
                    media_type = "IMAGE"
                    remotion_tr_idx = 3
                    is_photo = True
                    kb = "zoom-out"
                    label = "s14e05_case_32_charred_wallet_evidence_marker_exhibit.jpg"
                elif "the-detectives-work-together" in raw_path:
                    pub_src = "media/broll_cache/cold_open_case_clips/Medical_Detectives_-Forensic_Files-_in_HD_-_Season_14-_Episode_5_-_A_Squire-s_Riches/cold_open_v4_full16x9_13_04390_04418_1080p.mp4"
                    media_type = "VIDEO"
                    remotion_tr_idx = 2
                    is_photo = False
                    kb = "none"
                    label = "cold_open_v4_full16x9_13_04390_04418_1080p.mp4"
                elif "hand-in-white-gloves-cleaning-computer-keyboard" in raw_path:
                    pub_src = "media/broll_cache/public_case_photos_s14e05/s14e05_case_16_computer_hard_drive_digital_forensics.jpg"
                    media_type = "IMAGE"
                    remotion_tr_idx = 3
                    is_photo = True
                    kb = "zoom-in"
                    label = "s14e05_case_16_computer_hard_drive_digital_forensics.jpg"
                elif "police-inspector-reviewing-proof" in raw_path:
                    pub_src = "media/broll_cache/cold_open_case_clips/Medical_Detectives_-Forensic_Files-_in_HD_-_Season_14-_Episode_5_-_A_Squire-s_Riches/cold_open_v4_full16x9_08_04790_04815_1080p.mp4"
                    media_type = "VIDEO"
                    remotion_tr_idx = 2
                    is_photo = False
                    kb = "none"
                    label = "cold_open_v4_full16x9_08_04790_04815_1080p.mp4"

            source_method = determine_source_method(pub_src)
            label = mat.get("material_name") or Path(raw_path).stem

            # Enforce strict CapCut V4 4-layer provenance separation on new episodes:
            # Tầng 3 = 100% photos (IMAGE), Tầng 2 = <150.0s Cold Open/Stage-2 video, Tầng 4 = >=150.0s B-Roll video
            effective_tr_idx = remotion_tr_idx
            if not _is_s14e05_locked_v5(episode, repo_root):
                if media_type == "IMAGE":
                    effective_tr_idx = 3
                elif start_sec < 150.0:
                    effective_tr_idx = 2
                else:
                    effective_tr_idx = 4

            raw_overlays.append({
                "startSec": start_sec,
                "endSec": end_sec,
                "type": media_type,
                "src": pub_src,
                "sourceMethod": source_method,
                "label": label,
                "trimBeforeSec": trim_sec,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": kb,
                "transitionFrames": trans_frames,
                "trackIndex": effective_tr_idx,
                "enabled": True,
            })

    # Milestone 2 locked V5 S14E05 Specific Enrichments
    if _is_s14e05_locked_v5(episode, repo_root):
        # 1. Dual-Layer Guarantee Witness Cutaways (0 black frames)
        raw_overlays.extend([
            {
                "startSec": 22.60,
                "endSec": 25.40,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/witness_cutaway_01.mp4",
                "sourceMethod": "Witness Cutaway (Dual-Layer Guarantee)",
                "label": "witness_cutaway_01.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
            {
                "startSec": 33.80,
                "endSec": 36.60,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/witness_cutaway_02.mp4",
                "sourceMethod": "Witness Cutaway (Dual-Layer Guarantee)",
                "label": "witness_cutaway_02.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
            {
                "startSec": 49.80,
                "endSec": 52.60,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/witness_cutaway_03.mp4",
                "sourceMethod": "Witness Cutaway (Dual-Layer Guarantee)",
                "label": "witness_cutaway_03.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
        ])

        # 2. Forensic Explanatory HUD Overlays (with dynamic ~2.0%/s Ken Burns zoom & transitionFrames=0)
        raw_overlays.extend([
            {
                "startSec": 426.0,
                "endSec": 435.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/chung_cu_phap_y/hud_01_forensic_odontology_match.png",
                "sourceMethod": "Forensic Explanatory HUD",
                "label": "hud_01_forensic_odontology_match.png",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-in",
                "zoomStart": 1.0,
                "zoomEnd": 1.18,
                "transitionFrames": 0,
                "trackIndex": 4,
                "enabled": True,
            },
            {
                "startSec": 518.0,
                "endSec": 529.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/chung_cu_phap_y/hud_02_home_depot_credit_card_trail.png",
                "sourceMethod": "Forensic Explanatory HUD",
                "label": "hud_02_home_depot_credit_card_trail.png",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-out",
                "zoomStart": 1.22,
                "zoomEnd": 1.0,
                "transitionFrames": 0,
                "trackIndex": 4,
                "enabled": True,
            },
            {
                "startSec": 601.0,
                "endSec": 611.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/chung_cu_phap_y/hud_03_life_insurance_fraud_motive.png",
                "sourceMethod": "Forensic Explanatory HUD",
                "label": "hud_03_life_insurance_fraud_motive.png",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-in",
                "zoomStart": 1.0,
                "zoomEnd": 1.20,
                "transitionFrames": 0,
                "trackIndex": 4,
                "enabled": True,
            },
        ])

        # 3. Storyblocks Macro B-Roll Clips (all placed at startSec >= 150.0s)
        raw_overlays.extend([
            {
                "startSec": 171.0,
                "endSec": 178.0,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/broll_sb_smoldering_fire_1080p.mp4",
                "sourceMethod": "Storyblocks Cinematic Macro B-Roll",
                "label": "broll_sb_smoldering_fire_1080p.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
            {
                "startSec": 204.0,
                "endSec": 211.0,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/broll_sb_burned_car_arson_1080p.mp4",
                "sourceMethod": "Storyblocks Cinematic Macro B-Roll",
                "label": "broll_sb_burned_car_arson_1080p.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
            {
                "startSec": 685.0,
                "endSec": 695.0,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/broll_sb_police_flashing_lights_1080p.mp4",
                "sourceMethod": "Storyblocks Cinematic Macro B-Roll",
                "label": "broll_sb_police_flashing_lights_1080p.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
            {
                "startSec": 414.0,
                "endSec": 421.0,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/broll_sb_dental_xray_jaw_1080p.mp4",
                "sourceMethod": "Storyblocks Cinematic Macro B-Roll",
                "label": "broll_sb_dental_xray_jaw_1080p.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
            {
                "startSec": 508.0,
                "endSec": 514.0,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/broll_sb_contract_signature_1080p.mp4",
                "sourceMethod": "Storyblocks Cinematic Macro B-Roll",
                "label": "broll_sb_contract_signature_1080p.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
            {
                "startSec": 590.0,
                "endSec": 597.0,
                "type": "VIDEO",
                "src": "media/episodes/S14E05/cold_open/broll_sb_insurance_policy_cabinet_1080p.mp4",
                "sourceMethod": "Storyblocks Cinematic Macro B-Roll",
                "label": "broll_sb_insurance_policy_cabinet_1080p.mp4",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "none",
                "transitionFrames": 0,
                "trackIndex": 2,
                "enabled": True,
            },
        ])

        # 4. Authentic Archival News Photos
        raw_overlays.extend([
            {
                "startSec": 142.0,
                "endSec": 148.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/boi_canh/news_headline_01_garage_fire_death.jpg",
                "sourceMethod": "Authentic Archival News Photo",
                "label": "news_headline_01_garage_fire_death.jpg",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-in",
                "transitionFrames": 0,
                "trackIndex": 3,
                "enabled": True,
            },
            {
                "startSec": 192.0,
                "endSec": 198.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/boi_canh/news_headline_02_identity_theft_probe.jpg",
                "sourceMethod": "Authentic Archival News Photo",
                "label": "news_headline_02_identity_theft_probe.jpg",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-out",
                "transitionFrames": 0,
                "trackIndex": 3,
                "enabled": True,
            },
            {
                "startSec": 272.0,
                "endSec": 278.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/boi_canh/archival_photo_ari_squire_home_lake_barrington.jpg",
                "sourceMethod": "Authentic Archival Case Photo",
                "label": "archival_photo_ari_squire_home_lake_barrington.jpg",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-in",
                "transitionFrames": 0,
                "trackIndex": 3,
                "enabled": True,
            },
            {
                "startSec": 477.0,
                "endSec": 483.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/boi_canh/archival_news_photo_justin_newman_memorial.jpg",
                "sourceMethod": "Authentic Archival News Photo",
                "label": "archival_news_photo_justin_newman_memorial.jpg",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-out",
                "transitionFrames": 0,
                "trackIndex": 3,
                "enabled": True,
            },
            {
                "startSec": 736.0,
                "endSec": 742.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/boi_canh/archival_photo_eureka_motel_standoff.jpg",
                "sourceMethod": "Authentic Archival Case Photo",
                "label": "archival_photo_eureka_motel_standoff.jpg",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-in",
                "transitionFrames": 0,
                "trackIndex": 3,
                "enabled": True,
            },
            {
                "startSec": 807.0,
                "endSec": 813.0,
                "type": "IMAGE",
                "src": "media/episodes/S14E05/chung_cu_phap_y/archival_news_headline_body_switch_unraveled.jpg",
                "sourceMethod": "Authentic Archival News Headline",
                "label": "archival_news_headline_body_switch_unraveled.jpg",
                "trimBeforeSec": 0.0,
                "scale": 1.0,
                "rotationDeg": 0.0,
                "opacity": 1.0,
                "kenBurns": "zoom-out",
                "transitionFrames": 0,
                "trackIndex": 3,
                "enabled": True,
            },
        ])

    # Auto-conform any non-browser-compatible overlay video (HEVC 4:2:2 10-bit, ProRes, VP9, AV1, >1080p)
    # in-place via h264_nvenc (yuv420p) BEFORE probing physical 30fps durations
    try:
        from scripts.conform_broll_browser_h264 import ensure_files_browser_h264
    except ImportError:
        from conform_broll_browser_h264 import ensure_files_browser_h264  # type: ignore[no-redef]

    candidate_video_paths = []
    for item in raw_overlays:
        if item.get("type") == "VIDEO":
            dp = resolve_public_media_to_disk(item.get("src", ""), repo_root)
            if dp and os.path.isfile(dp):
                candidate_video_paths.append(dp)
    if candidate_video_paths:
        conform_res = ensure_files_browser_h264(candidate_video_paths, workers=2, keep_audio=False)
        if conform_res.get("failed", 0) > 0:
            raise RuntimeError(
                f"Failed to conform {conform_res['failed']} non-browser overlay video(s): {conform_res.get('failures')}"
            )

    # Filter and clamp overlays to duration_sec and physical video clip duration
    dur_cache: dict[str, float] = {}
    clamped_overlays = []
    for item in raw_overlays:
        if item["startSec"] >= duration_sec:
            continue
        if item["endSec"] > duration_sec:
            item["endSec"] = duration_sec
        if item.get("type") == "VIDEO":
            disk_p = resolve_public_media_to_disk(item.get("src", ""), repo_root)
            if disk_p and os.path.isfile(disk_p):
                if disk_p not in dur_cache:
                    dur_cache[disk_p] = _probe_video_duration_sec(disk_p)
                phys_dur = dur_cache[disk_p]
                if phys_dur > 0.2:
                    req_dur = float(item["endSec"]) - float(item["startSec"])
                    trim_b = float(item.get("trimBeforeSec") or 0.0)
                    if trim_b + req_dur > phys_dur - 0.033:
                        max_trim = max(0.0, round(phys_dur - req_dur - 0.033, 3))
                        item["trimBeforeSec"] = max_trim
                        if item["trimBeforeSec"] + req_dur > phys_dur - 0.01:
                            item["endSec"] = round(item["startSec"] + max(0.2, phys_dur - 0.033), 3)
        if item["endSec"] > item["startSec"] + 0.05:
            clamped_overlays.append(item)

    # Sort overlays by startSec, then trackIndex
    clamped_overlays.sort(key=lambda o: (o["startSec"], o["trackIndex"]))

    # Assign sequential 1-based slot numbers & preserve any verified V6/V6.2 grounding fields from overlay_manifest.json
    om_hi_by_src: dict[str, dict[str, Any]] = {}
    if not _is_s14e05_locked_v5(episode, repo_root):
        om_path = repo_root / "episodes" / episode.upper() / "ho_so_tai_lieu" / "overlay_manifest.json"
        if om_path.is_file():
            try:
                om_data = json.loads(om_path.read_text(encoding="utf-8"))
                om_slots = om_data.get("slots") if isinstance(om_data, dict) else om_data
                if isinstance(om_slots, list):
                    for om_s in om_slots:
                        if not isinstance(om_s, dict):
                            continue
                        mp = str(om_s.get("media_path") or om_s.get("path") or "").strip()
                        if mp:
                            om_hi_by_src[Path(mp).name.lower()] = om_s
            except Exception:
                om_hi_by_src = {}

    overlays = []
    for idx, item in enumerate(clamped_overlays, start=1):
        item["slot"] = idx
        item["id"] = f"slot-{idx:03d}"
        if item.get("type") == "IMAGE" and om_hi_by_src:
            src_low = str(item.get("src") or "").replace("\\", "/").lower()
            is_port = ("/nan_nhan/" in src_low) or ("/hung_thu/" in src_low)
            om_match = om_hi_by_src.get(Path(src_low).name)
            if om_match and not is_port and isinstance(om_match.get("document_highlights"), list) and om_match["document_highlights"]:
                item["documentHighlights"] = om_match["document_highlights"]
                item["parallaxIntensity"] = 0.06
                item["enableMicroDof"] = False
            if om_match and om_match.get("focal_origin") and "focalOrigin" not in item:
                item["focalOrigin"] = str(om_match["focal_origin"])
        overlays.append(item)

    # Text Layers (Lower-thirds, forensic titles)
    if episode.upper() == "S13E01" or _is_s14e05_locked_v5(episode, repo_root):
        text_layers = [
            {
                "id": f"lower-third-{episode.lower()}",
                "text": f"FORENSIC FILES: {episode.upper()}",
                "subtext": "Remastered 1080p Full-Bleed Edition",
                "startSec": 4.0,
                "endSec": 10.0,
                "position": "bottom-left",
                "stylePreset": "forensic-lower-third",
                "fontSize": 32,
                "color": "#FFFFFF",
                "backgroundColor": "rgba(8, 14, 26, 0.92)",
                "opacity": 1.0,
                "enabled": True,
            }
        ]
    else:
        text_layers = [
            {
                "id": f"lower-third-{episode.lower()}",
                "badge": "CASE ARCHIVE",
                "text": "FORENSIC CASE DOSSIER",
                "subtext": "Archival Criminalistics Investigation · 1080p",
                "startSec": 4.0,
                "endSec": 10.0,
                "position": "bottom-left",
                "stylePreset": "forensic-lower-third",
                "fontSize": 32,
                "color": "#FFFFFF",
                "backgroundColor": "rgba(8, 14, 26, 0.92)",
                "opacity": 1.0,
                "enabled": True,
            }
        ]

    # Global Effects
    global_effects = {
        "brightness": 1.0,
        "contrast": 1.0,
        "saturation": 1.0,
        "vignetteIntensity": 0.0,
        "filmGrainIntensity": 0.024,
        "globalZoom": 1.0,
        "globalTiltDeg": 0.0,
        "showDebugHud": False,
    }

    comp_id = f"ForensicFiles-{episode.upper()}"
    title = f"Forensic Files - {episode.upper()} (Remastered 1080p)"

    return {
        "compositionId": comp_id,
        "title": title,
        "fps": fps,
        "width": 1920,
        "height": 1080,
        "durationSec": duration_sec,
        "timelineFile": f"timelines/{episode.lower()}.json",
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "mainTrack": main_track,
        "vocalIsolationSegments": [],
        "overlays": overlays,
        "textLayers": text_layers,
        "overrides": [],
        "globalEffects": global_effects,
    }


def resolve_public_media_to_disk(pub_src: str, repo_root: Path) -> str:
    """Resolves a Remotion `media/*` path back to its physical file path on disk."""
    clean = (pub_src or "").replace("\\", "/").lstrip("/")
    if not clean:
        return ""
    pub_cand = repo_root / "Remotion_Studio" / "public" / clean
    if pub_cand.is_file():
        return str(pub_cand)
    mappings = [
        ("media/episodes/", repo_root / "episodes"),
        ("media/video_vu_an/", repo_root / "Video_Vu_An"),
        ("media/downloads/", repo_root / "Forensic_Files_iOS27_App" / "downloads"),
        ("media/broll_cache/", repo_root / "Forensic_Files_iOS27_App" / "assets" / "broll_cache"),
        ("media/templates/", repo_root / "Forensic_Files_iOS27_App" / "assets" / "templates"),
        ("media/storyblocks_pack/", repo_root / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack"),
        ("media/assets/", repo_root / "Forensic_Files_iOS27_App" / "assets"),
        ("media/assets/", repo_root / "assets"),
        ("media/shared_assets/", repo_root / "assets"),
    ]
    for prefix, base_dir in mappings:
        if clean.startswith(prefix):
            cand = base_dir / clean[len(prefix):]
            if cand.is_file():
                return str(cand)
    if clean.startswith("media/episodes/"):
        parts = clean[len("media/episodes/"):].split("/")
        if len(parts) >= 3 and parts[1].lower() == "audio":
            alt_cand = repo_root / "episodes" / parts[0] / "thanh_pham_kiem_dinh" / "/".join(parts[2:])
            if alt_cand.is_file():
                return str(alt_cand)
    raw_cand = Path(pub_src)
    return str(raw_cand) if raw_cand.is_file() else ""


def sync_registered_timelines_manifest(studio_root: Path) -> list[str]:
    """Synchronizes Remotion_Studio/src/registered_timelines.json atomically from public/timelines/*.json."""
    import time
    import uuid

    tl_dir = studio_root / "public" / "timelines"
    found: set[str] = set()
    if tl_dir.is_dir():
        for fn in tl_dir.iterdir():
            if fn.is_file() and fn.name.lower().endswith(".json"):
                m = re.match(r"^s(\d+)e(\d+)\.json$", fn.name, re.IGNORECASE)
                if m:
                    found.add(f"S{int(m.group(1)):02d}E{int(m.group(2)):02d}")
    sorted_ids = sorted(found)
    manifest_path = studio_root / "src" / "registered_timelines.json"
    next_raw = json.dumps(sorted_ids, indent=2) + "\n"
    try:
        prev_raw = manifest_path.read_text(encoding="utf-8") if manifest_path.is_file() else ""
    except OSError:
        prev_raw = ""
    if prev_raw != next_raw:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = manifest_path.with_name(f"{manifest_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp_path.write_text(next_raw, encoding="utf-8")
            for attempt in range(5):
                try:
                    os.replace(str(tmp_path), str(manifest_path))
                    break
                except OSError:
                    if attempt == 4:
                        raise
                    time.sleep(0.05 * (attempt + 1))
        finally:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
    return sorted_ids


def _probe_video_duration_sec(video_path: str) -> float:
    """Fast OpenCV physical video duration probe (with thread cap = 2)."""
    try:
        import cv2
        cv2.setNumThreads(2)
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.0
        try:
            fc = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
            fps_v = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            return round(fc / fps_v, 3) if (fc > 0 and fps_v > 0) else 0.0
        finally:
            cap.release()
    except Exception:
        return 0.0


def validate_timeline_json(timeline_path: Path, studio_root: Path) -> bool:
    """
    Validates the compiled timeline JSON against Remotion_Studio/src/schema.ts
    using Node.js ESM with native TypeScript type stripping.
    """
    abs_json = str(timeline_path.resolve()).replace("\\", "/")
    node_script = f"""
Promise.all([import("./src/schema.ts"), import("node:fs")]).then(([schemaMod, fsMod]) => {{
  const raw = fsMod.readFileSync({json.dumps(abs_json)}, "utf-8");
  const data = JSON.parse(raw);
  const validated = schemaMod.ForensicTimelineSchema.parse(data);
  const enabledTexts = (validated.textLayers || []).filter((l) => l.enabled).length;
  console.log(
    "SCHEMA VALIDATION SUCCESS: Validated composition " +
      validated.compositionId +
      " (" +
      validated.overlays.length +
      " overlays, " +
      enabledTexts +
      " enabled textLayers)"
  );
  process.exit(0);
}}).catch((err) => {{
  console.error("SCHEMA VALIDATION ERROR:", err);
  process.exit(1);
}});
"""
    cmd = ["node", "--input-type=module", "--experimental-strip-types", "-e", node_script]
    res = subprocess.run(cmd, cwd=str(studio_root), capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[ERROR] Schema validation failed for {timeline_path}:", file=sys.stderr)
        print(res.stdout, file=sys.stderr)
        print(res.stderr, file=sys.stderr)
        return False

    print(f"[OK] {res.stdout.strip()}")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Compile CapCut draft or visual script to Remotion timeline JSON."
    )
    parser.add_argument(
        "--episode",
        type=str,
        default="S14E05",
        help="Episode ID (e.g. S14E05, S13E26). Default: S14E05",
    )
    parser.add_argument(
        "--draft-dir",
        type=str,
        default=None,
        help="Optional path to CapCut draft folder or draft_content.json.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Optional path to output timeline JSON. Default: Remotion_Studio/public/timelines/<episode>.json",
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=30,
        help="Timeline framerate. Default: 30",
    )
    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="Skip Zod schema validation.",
    )
    parser.add_argument(
        "--apply-ai-enhancements",
        action="store_true",
        help="Run OpenCLIP B-Roll + GroundingDINO/SAM2 + wav2vec2/superb-er Emotion Pacing post-pass.",
    )

    args = parser.parse_args()
    if args.fps <= 0:
        parser.error("--fps must be a positive integer greater than 0")

    repo_root = get_repo_root()
    studio_root = repo_root / "Remotion_Studio"
    episode = args.episode.upper()

    try:
        print(f"[INFO] Compiling Remotion timeline for episode {episode}...")
        draft_file = find_capcut_draft(episode, repo_root, args.draft_dir)
        print(f"[INFO] Using CapCut draft: {draft_file}")

        timeline_data = compile_timeline_from_capcut_draft(
            episode=episode,
            draft_file=draft_file,
            repo_root=repo_root,
            fps=args.fps,
        )

        # Determine output file path
        if args.output:
            out_file = Path(args.output).resolve()
        else:
            out_file = studio_root / "public" / "timelines" / f"{episode.lower()}.json"

        # Preserve any existing non-destructive Browser Studio overrides[] & vocalIsolationSegments[] across re-compiles
        if out_file.is_file():
            try:
                prev_tl = json.loads(out_file.read_text(encoding="utf-8"))
                if isinstance(prev_tl, dict):
                    if isinstance(prev_tl.get("overrides"), list) and prev_tl["overrides"]:
                        timeline_data["overrides"] = prev_tl["overrides"]
                    if isinstance(prev_tl.get("vocalIsolationSegments"), list) and prev_tl["vocalIsolationSegments"]:
                        timeline_data["vocalIsolationSegments"] = prev_tl["vocalIsolationSegments"]
            except Exception:
                pass

        out_file.parent.mkdir(parents=True, exist_ok=True)
        import importlib.util as _il_crt
        _g_fp = repo_root / "core" / "services" / "workflow_runtime_guards.py"
        _g_spec = _il_crt.spec_from_file_location("_root_workflow_runtime_guards", str(_g_fp))
        if _g_spec and _g_spec.loader:
            _g_mod = sys.modules.get("_root_workflow_runtime_guards") or _il_crt.module_from_spec(_g_spec)
            if "_root_workflow_runtime_guards" not in sys.modules:
                sys.modules["_root_workflow_runtime_guards"] = _g_mod
                _g_spec.loader.exec_module(_g_mod)
            _g_mod.atomic_write_json(out_file, timeline_data, indent=2, write_sha256=False)
        else:
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(timeline_data, f, indent=2, ensure_ascii=False)

        if out_file.parent.resolve() == (studio_root / "public" / "timelines").resolve():
            sync_registered_timelines_manifest(studio_root)

        print(f"[INFO] Successfully written timeline JSON: {out_file}")
        print(f"       - Duration: {timeline_data['durationSec']}s")
        print(f"       - Total Overlays: {len(timeline_data['overlays'])}")
        track_counts = {}
        for o in timeline_data["overlays"]:
            ti = o.get("trackIndex", 2)
            track_counts[ti] = track_counts.get(ti, 0) + 1
        print(f"       - Tracks breakdown: {track_counts}")
        kb_counts = {}
        for o in timeline_data["overlays"]:
            kb = o.get("kenBurns", "none")
            kb_counts[kb] = kb_counts.get(kb, 0) + 1
        print(f"       - Ken Burns breakdown: {kb_counts}")
        trans_count = sum(1 for o in timeline_data["overlays"] if o.get("transitionFrames", 0) > 0)
        print(f"       - Transitions count: {trans_count}")

        if args.apply_ai_enhancements and not _is_s14e05_locked_v5(episode, repo_root):
            v5_cli = repo_root / ".agents" / "skills" / "forensic-remotion-v5-winning-formula" / "scripts" / "remotion_v5_winning_formula_cli.py"
            if v5_cli.is_file():
                py_bin = str(repo_root / ".venv" / "Scripts" / "python.exe") if (repo_root / ".venv" / "Scripts" / "python.exe").is_file() else sys.executable
                ai_res = subprocess.run(
                    [py_bin, "-X", "utf8", str(v5_cli), "apply-ai-enhancements", "--episode-id", episode],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if ai_res.returncode != 0:
                    print(f"[ERROR] AI enhancement pass failed:\n{ai_res.stderr or ai_res.stdout}", file=sys.stderr)
                    sys.exit(1)

        if not args.no_validate:
            print("[INFO] Validating against Remotion_Studio/src/schema.ts...")
            valid = validate_timeline_json(out_file, studio_root)
            if not valid:
                sys.exit(1)

        print(f"[DONE] Milestone 1 timeline compilation complete for {episode}!")
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as err:
        print(f"[ERROR] Compilation failed: {err}", file=sys.stderr)
        sys.exit(1)
    except Exception as err:
        print(f"[FATAL] Unexpected compiler error: {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
