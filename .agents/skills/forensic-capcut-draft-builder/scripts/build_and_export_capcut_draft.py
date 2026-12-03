#!/usr/bin/env python3
"""
CLI Tool for `.agents/skills/forensic-capcut-draft-builder`:
Audits or rebuilds 4-layer CapCut PC v140.0.0 drafts (`Tầng 1..4`) and generates
complete `@AmericanMonster-h7y` YouTube Competitor Packaging (`youtube_packaging.json`
+ `1280x720` 3-badge Thumbnail).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import sys
from typing import Any, Dict, List, Optional

from PIL import Image

WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
APP_ROOT = os.path.join(WORKSPACE_ROOT, "Forensic_Files_iOS27_App")
BRAND_ROOT = os.path.join(WORKSPACE_ROOT, "channel_branding_niedergrayson")
for p in (APP_ROOT, BRAND_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from core.adapters.episode_path_resolver import EpisodePathResolver  # noqa: E402
from core.services.capcut_composition_service import (  # noqa: E402
    CapCutCompositionService,
    resolve_episode_draft_names,
)
from core.services.capcut_export_manager import CapCutExportManager  # noqa: E402
from core.services.schemas import normalize_episode_id, utc_now_iso  # noqa: E402

COMPETITOR_22_TAGS: List[str] = [
    "Forensic Files",
    "Forensic Files full episodes",
    "Forensic Files 2026",
    "Forensic Files true crime",
    "Forensic Files documentary",
    "true crime",
    "true crime documentary",
    "forensic investigation",
    "forensic evidence",
    "criminal investigation",
    "murder investigation",
    "real murder cases",
    "cold cases",
    "criminal forensics",
    "true crime stories",
    "famous murder cases",
    "forensic detective",
    "investigation documentary",
    "true crime series",
    "medical investigation",
    "crime TV shows",
    "Forensic Files episodes",
]

EPISODE_HOOK_TITLES: Dict[str, str] = {
    "s11e27": "The Fatal Bitemark Alibi",
    "s13e01": "Frozen Assets In The Basement",
    "s14e01": "The Fatal Footprint Clue",
    "s14e02": "The Silent Basement Trap",
    "s14e03": "The Fatal Staircase Alibi",
    "s14e04": "The Lethal Love Triangle",
    "s14e05": "The Deadly Insurance Double",
    "s14e06": "The Hidden Attic Trap",
    "s14e10": "The Fatal Cigarette Butt Clue",
    "s14e11": "The Tampa Bay Boat Murders",
    "s14e12": "The Clear Lake Quadruple Murder",
    "s14e13": "The College Apartment Strangulation",
    "s14e14": "The Online Dating Serial Killer",
    "s14e15": "The Concord Bike Trail Murder",
}

EPISODE_TIMING_CONFIGS: Dict[str, Dict[str, float]] = {
    "s11e27": {"intro_trim_sec": 52.60, "target_duration_sec": 1213.48},
    "s13e01": {"intro_trim_sec": 50.80, "target_duration_sec": 1210.00},
    "s14e02": {"intro_trim_sec": 36.00, "target_duration_sec": 1198.00},
}


def _derive_case_hook(norm_id: str, dossier: Dict[str, Any]) -> str:
    if norm_id in EPISODE_HOOK_TITLES:
        return EPISODE_HOOK_TITLES[norm_id]
    cname = str(dossier.get("case_name", "")).strip()
    if cname:
        short = cname.split("(")[0].strip()
        return short[:42]
    return f"The {norm_id.upper()} Forensic Breakthrough"


def build_youtube_packaging(episode_id: str) -> Dict[str, Any]:
    norm_id = normalize_episode_id(episode_id)
    resolver = EpisodePathResolver(prefer_canonical=True)
    resolver.ensure_episode_structure(norm_id)

    ho_so_dir = resolver.get_subfolder_str(norm_id, "ho_so_tai_lieu")
    audit_dir = resolver.get_subfolder_str(norm_id, "thanh_pham_kiem_dinh")
    nan_nhan_dir = resolver.get_subfolder_str(norm_id, "nan_nhan")
    os.makedirs(ho_so_dir, exist_ok=True)
    os.makedirs(audit_dir, exist_ok=True)

    dossier_path = os.path.join(ho_so_dir, "case_dossier.json")
    dossier: Dict[str, Any] = {}
    if os.path.isfile(dossier_path):
        with open(dossier_path, "r", encoding="utf-8") as f:
            dossier = json.load(f)

    hook = _derive_case_hook(norm_id, dossier)
    title = f"Forensic Files 2026 FULL EPISODE 💀 {hook} 🆘 True Crime Documentary"

    victim = dossier.get("victim", {})
    v_desc = (
        victim[0].get("description")
        if isinstance(victim, list) and victim
        else (victim.get("description") if isinstance(victim, dict) else "A forensic investigation uncovers the decisive scientific clue.")
    )
    jurisdiction = dossier.get("jurisdiction", "United States")
    ev_list = dossier.get("key_evidence", [])
    ev_summary = "; ".join(ev_list[:3]) if ev_list else "advanced forensic laboratory analysis"

    hashtags = "#ForensicFiles #ForensicFiles2026 #TrueCrime #TrueCrimeDocumentary #ColdCaseFiles #CrimeDocumentary"
    description = (
        f"{title}\n\n"
        f"In {jurisdiction}, {v_desc} Investigators and forensic scientists Piece together the truth through {ev_summary}.\n\n"
        f"{hashtags}"
    )

    thumb_path = os.path.join(audit_dir, f"{norm_id}_youtube_thumbnail_1280x720.jpg")
    slug_thumb_name = f"{norm_id}_frozen_assets_youtube_thumbnail_1280x720.jpg" if norm_id == "s13e01" else f"{norm_id}_youtube_thumbnail_1280x720.jpg"
    ho_so_thumb_path = os.path.join(ho_so_dir, slug_thumb_name)
    nan_files = sorted(
        f for f in glob.glob(os.path.join(nan_nhan_dir, "*.jpg"))
        if not os.path.basename(f).startswith("_")
    )
    if nan_files:
        from build_american_monster_thumbnail import render_american_monster_thumbnail

        portrait_pref = [
            f for f in nan_files
            if any(k in os.path.basename(f).lower() for k in ("portrait", "headshot", "smiling", "family"))
            and not any(bad in os.path.basename(f).lower() for bad in ("grave", "cemetery", "headstone", "tombstone"))
        ]
        chosen_portrait = portrait_pref[0] if portrait_pref else nan_files[0]
        pil_img = Image.open(chosen_portrait).convert("RGB")
        render_american_monster_thumbnail(pil_img, thumb_path)
        shutil.copy2(thumb_path, ho_so_thumb_path)
    else:
        chosen_portrait = None

    tags_csv = ", ".join(COMPETITOR_22_TAGS)
    packaging = {
        "schema_version": "1.0.0",
        "episode_id": norm_id.upper(),
        "generated_at": utc_now_iso(),
        "title": title,
        "description": description,
        "hashtags": hashtags,
        "tags": COMPETITOR_22_TAGS,
        "tags_count": len(COMPETITOR_22_TAGS),
        "tags_char_length": len(tags_csv),
        "thumbnail_path": thumb_path if os.path.isfile(thumb_path) else None,
        "base_portrait_used": chosen_portrait,
    }

    pkg_path = os.path.join(ho_so_dir, "youtube_packaging.json")
    with open(pkg_path, "w", encoding="utf-8") as f:
        json.dump(packaging, f, indent=2, ensure_ascii=False)
    packaging["packaging_path"] = pkg_path
    return packaging


def rebuild_draft_if_requested(episode_id: str) -> Optional[Dict[str, Any]]:
    norm_id = normalize_episode_id(episode_id)
    resolver = EpisodePathResolver(prefer_canonical=True)
    ho_so_dir = resolver.get_subfolder_str(norm_id, "ho_so_tai_lieu")

    manifest_cands = (
        glob.glob(os.path.join(ho_so_dir, "overlay_manifest.json"))
        + glob.glob(os.path.join(ho_so_dir, "*slot_manifest*.json"))
        + glob.glob(os.path.join(APP_ROOT, "assets", "broll_cache", norm_id, "*manifest*.json"))
    )
    if not manifest_cands:
        return None

    with open(manifest_cands[0], "r", encoding="utf-8") as f:
        m_data = json.load(f)
    slots = m_data.get("slots", m_data) if isinstance(m_data, dict) else m_data

    dl_dir = os.path.join(APP_ROOT, "downloads")
    vid_cands = sorted(
        glob.glob(os.path.join(dl_dir, f"*{norm_id.upper()}*.mp4"))
        + glob.glob(os.path.join(dl_dir, f"*{norm_id}*.mp4"))
    )
    if not vid_cands:
        import re
        m = re.search(r"s?(\d{1,2})[ex_-](\d{1,2})", norm_id.lower())
        if m:
            s_num = int(m.group(1))
            e_num = int(m.group(2))
            for mp4_file in glob.glob(os.path.join(dl_dir, "*.mp4")):
                fn = os.path.basename(mp4_file)
                pat = re.compile(rf"Season\s*{s_num}\D+Episode\s*{e_num}\D", re.IGNORECASE)
                if pat.search(fn):
                    vid_cands.append(mp4_file)
                    break
    if not vid_cands:
        return None

    comp = CapCutCompositionService()
    timing = EPISODE_TIMING_CONFIGS.get(norm_id, {})
    return comp.compose_draft(
        episode_id=norm_id,
        episode_video_path=vid_cands[0],
        slot_manifest=slots,
        target_duration_sec=timing.get("target_duration_sec", 1213.48),
        intro_trim_sec=timing.get("intro_trim_sec", 52.6),
    )


def audit_capcut_draft_and_packaging(episode_id: str) -> Dict[str, Any]:
    norm_id = normalize_episode_id(episode_id)
    resolver = EpisodePathResolver(prefer_canonical=True)
    ho_so_dir = resolver.get_subfolder_str(norm_id, "ho_so_tai_lieu")
    audit_dir = resolver.get_subfolder_str(norm_id, "thanh_pham_kiem_dinh")

    draft_name, v4_name = resolve_episode_draft_names(norm_id)
    active_draft = v4_name if (v4_name and os.path.isdir(os.path.join(WORKSPACE_ROOT, "CapCut_Drafts", v4_name))) else draft_name
    ws_folder = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts", active_draft)

    issues: List[str] = []
    req_files = (
        os.path.join(ws_folder, "draft_content.json"),
        os.path.join(ws_folder, "draft_info.json"),
        os.path.join(ws_folder, "draft_meta_info.json"),
        os.path.join(ws_folder, "Timelines", "project.json"),
    )
    missing = [os.path.basename(p) for p in req_files if not os.path.isfile(p)]
    if missing:
        issues.append(f"Missing CapCut draft project files in {ws_folder}: {missing}")
        return {
            "episode_id": norm_id.upper(),
            "status": "FAIL",
            "draft_name": active_draft,
            "issues": issues,
        }

    with open(req_files[0], "r", encoding="utf-8") as f:
        content = json.load(f)

    with open(req_files[3], "r", encoding="utf-8") as f:
        tl_project = json.load(f)

    main_tl_id = tl_project.get("main_timeline_id", "")
    if not main_tl_id or "timelines" not in tl_project or not isinstance(tl_project.get("timelines"), list):
        issues.append("Timelines/project.json is corrupted (missing main_timeline_id or timelines array)")
    else:
        sub_tl_dc = os.path.join(ws_folder, "Timelines", main_tl_id, "draft_content.json")
        if not os.path.isfile(sub_tl_dc):
            issues.append(f"Missing sub-timeline draft_content.json at Timelines/{main_tl_id}/draft_content.json")

    new_ver = str(content.get("new_version", ""))
    ver_num = int(content.get("version", 0))
    tracks = content.get("tracks", [])
    v_mats = {m["id"]: m for m in content.get("materials", {}).get("videos", [])}

    if new_ver not in ("140.0.0", "191.0.0") or ver_num != 360000:
        issues.append(f"CapCut version mismatch: new_version={new_ver}, version={ver_num}")

    video_tracks = [t for t in tracks if t.get("type") == "video"]
    audio_tracks = [t for t in tracks if t.get("type") == "audio"]
    if len(video_tracks) != 4:
        issues.append(f"Expected 4 video tracks (Tang 1..4), found {len(video_tracks)}")
    if len(audio_tracks) != 0:
        issues.append(f"Expected 0 separate audio tracks, found {len(audio_tracks)}")

    # Check YouTube packaging
    pkg_path = os.path.join(ho_so_dir, "youtube_packaging.json")
    thumb_path = os.path.join(audit_dir, f"{norm_id}_youtube_thumbnail_1280x720.jpg")
    pkg_valid = False
    if os.path.isfile(pkg_path) and os.path.isfile(thumb_path):
        with open(pkg_path, "r", encoding="utf-8") as f:
            pkg = json.load(f)
        title_str = str(pkg.get("title", ""))
        desc_str = str(pkg.get("description", ""))
        tags_list = pkg.get("tags", [])
        with Image.open(thumb_path) as im:
            tw, th = im.size
        pkg_valid = (
            title_str.startswith("Forensic Files 2026 FULL EPISODE 💀")
            and title_str.endswith("🆘 True Crime Documentary")
            and desc_str.startswith(title_str)
            and len(tags_list) == 22
            and (tw, th) == (1280, 720)
        )
        if not pkg_valid:
            issues.append("YouTube packaging failed @AmericanMonster-h7y formula validation")
    else:
        issues.append("Missing youtube_packaging.json or 1280x720 thumbnail")

    exp_mgr = CapCutExportManager(resolver)
    exp_mgr.route_all_exported_videos(remove_older_duplicates=True)
    export_video_dir = str(resolver.get_export_dir(norm_id))
    primary_exported_video = resolver.resolve_primary_exported_video(norm_id)

    return {
        "episode_id": norm_id.upper(),
        "status": "PASS" if not issues else "FAIL",
        "draft_name": active_draft,
        "draft_folder": ws_folder,
        "schema_version": new_ver,
        "video_tracks_count": len(video_tracks),
        "audio_tracks_count": len(audio_tracks),
        "track_segment_counts": {f"Tang_{i+1}": len(t.get("segments", [])) for i, t in enumerate(video_tracks)},
        "youtube_packaging_valid": pkg_valid,
        "youtube_packaging_path": pkg_path if os.path.isfile(pkg_path) else None,
        "youtube_thumbnail_path": thumb_path if os.path.isfile(thumb_path) else None,
        "export_video_dir": export_video_dir,
        "exported_video_path": str(primary_exported_video) if primary_exported_video else None,
        "materials_videos_count": len(v_mats),
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build, export, and audit 4-layer CapCut draft & YouTube packaging")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument("--rebuild-draft", action="store_true", help="Rebuild CapCut draft from slot manifest")
    parser.add_argument("--build-packaging", action="store_true", help="Generate youtube_packaging.json and 1280x720 thumbnail")
    parser.add_argument("--audit", action="store_true", help="Audit CapCut V4 draft and YouTube packaging")
    args = parser.parse_args()

    if args.rebuild_draft:
        rebuild_draft_if_requested(args.episode)
    if args.build_packaging or not os.path.isfile(
        os.path.join(
            EpisodePathResolver(prefer_canonical=True).get_subfolder_str(normalize_episode_id(args.episode), "ho_so_tai_lieu"),
            "youtube_packaging.json",
        )
    ):
        build_youtube_packaging(args.episode)

    res = audit_capcut_draft_and_packaging(args.episode)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
