#!/usr/bin/env python3
"""
CLI Helper for Skill #4: forensic-broll-footage-matcher
Audits and repairs episode slot manifests and CapCut V4 Track V4 (BROLL_VIDEO)
segments for Action-Level Ontology Veto, 0% Stage 1-2 stock, 0 intra-episode
repeats, and Stage 3 / Act 3 sustained holding durations.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
BROLL_CACHE = APP_ROOT / "assets" / "broll_cache"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes"
CAPCUT_DRAFTS = WORKSPACE_ROOT / "CapCut_Drafts"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.adapters.episode_path_resolver import EpisodePathResolver
from core.adapters.spacy_chunker_adapter import has_word_boundary_match

DEFAULT_BANNED_TERMS = (
    "gun",
    "guns",
    "pistol",
    "handgun",
    "revolver",
    "rifle",
    "shotgun",
    "sniper",
    "bullet",
    "bullets",
    "cartridge",
    "knife",
    "knives",
    "stabbing",
    "dagger",
    "machete",
    "transport accident",
    "accident scene",
    "car crash",
    "car accident",
    "road accident",
    "paranormal",
    "psycho",
    "spooky",
    "operating room",
    "lovers",
)


def load_allowed_mechanisms(ep_id: str) -> List[str]:
    dossier_p = EPISODES_ROOT / ep_id / "ho_so_tai_lieu" / "case_dossier.json"
    if not dossier_p.is_file():
        return []
    try:
        text = dossier_p.read_text(encoding="utf-8").lower()
    except Exception:
        return []
    allowed: List[str] = []
    if any(k in text for k in ("gun", "pistol", "rifle", "shotgun", "shooting", "bullet", "pellet")):
        allowed.extend(["gun", "guns", "pistol", "handgun", "revolver", "rifle", "shotgun", "bullet", "bullets"])
    if any(k in text for k in ("knife", "stab", "stabbing", "blade")):
        allowed.extend(["knife", "knives", "stabbing", "dagger"])
    if any(k in text for k in ("car crash", "traffic collision", "vehicular", "hit and run")):
        allowed.extend(["transport accident", "accident scene", "car crash", "car accident", "road accident"])
    return allowed


def fix_stage2_stock_in_manifests(episode_id: str) -> List[str]:
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    dossier_dir = EPISODES_ROOT / ep_id / "ho_so_tai_lieu"
    fixed_logs: List[str] = []

    manifest_candidates = list(dossier_dir.glob("*_slot_manifest.json")) + list(
        BROLL_CACHE.glob(f"*{ep_id[-2:]}*_slot_manifest.json")
    )
    seen_paths = set()
    for mf in manifest_candidates:
        if not mf.is_file() or str(mf.resolve()) in seen_paths:
            continue
        seen_paths.add(str(mf.resolve()))
        try:
            slots = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(slots, list):
            continue
        changed = False
        for s in slots:
            st = float(s.get("start_sec", s.get("start", 0.0)) or 0.0)
            en = float(s.get("end_sec", s.get("end", st)) or st)
            cls = s.get("classification", "")
            if st < 150.0 and cls in ("BROLL_VIDEO", "BROLL_IMAGE"):
                s["classification"] = "ORIGINAL_CASE_REVEAL"
                s["role"] = "ORIGINAL_REVEAL"
                s["media_path"] = ""
                changed = True
                fixed_logs.append(f"{mf.name}: converted {cls} at {st:.1f}s..{en:.1f}s -> ORIGINAL_CASE_REVEAL")
        if changed:
            mf.write_text(json.dumps(slots, indent=2, ensure_ascii=False), encoding="utf-8")
    return fixed_logs


def find_v4_draft_json(episode_id: str) -> Optional[Path]:
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    matches = sorted(CAPCUT_DRAFTS.glob(f"*{ep_id}*V4*/draft_content.json"))
    if not matches:
        matches = sorted(CAPCUT_DRAFTS.glob(f"*{ep_id}*/draft_content.json"))
    return matches[0] if matches else None


def audit_broll_and_timeline(episode_id: str) -> Dict[str, Any]:
    resolver = EpisodePathResolver()
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    resolver.ensure_episode_structure(ep_id)

    allowed_terms = set(load_allowed_mechanisms(ep_id))
    active_banned_terms = tuple(t for t in DEFAULT_BANNED_TERMS if t not in allowed_terms)

    violations: List[str] = []
    draft_json_p = find_v4_draft_json(ep_id)
    draft_stats: Dict[str, Any] = {"draft_path": str(draft_json_p) if draft_json_p else None}

    if draft_json_p and draft_json_p.is_file():
        data = json.loads(draft_json_p.read_text(encoding="utf-8"))
        tracks = data.get("tracks", [])
        materials = data.get("materials", {})
        mat_by_id = {m["id"]: m for m in materials.get("videos", []) + materials.get("images", [])}

        stage12_stock_leaks = []
        stage3_flash_cuts = []
        act3_micro_cuts = []
        banned_hits = []
        broll_counts: Counter[str] = Counter()
        cold_open_counts: Counter[str] = Counter()
        cold_open_loops: List[Tuple[float, str]] = []

        for trk_idx in range(1, len(tracks)):
            for seg in tracks[trk_idx].get("segments", []):
                st_s = seg["target_timerange"]["start"] / 1e6
                du_s = seg["target_timerange"]["duration"] / 1e6
                mat = mat_by_id.get(seg.get("material_id", ""), {})
                mpath = str(mat.get("path", "")).replace("\\", "/")
                bname = os.path.basename(mpath)

                if st_s < 149.5 and "/video_vu_an/" in mpath.lower():
                    stage12_stock_leaks.append((round(st_s, 2), bname))
                if st_s >= 150.0 and du_s < 2.18:
                    stage3_flash_cuts.append((trk_idx, round(st_s, 2), round(du_s, 2), bname))
                if st_s >= 750.0 and du_s < 3.78:
                    act3_micro_cuts.append((trk_idx, round(st_s, 2), round(du_s, 2), bname))

                if trk_idx == 1 or "cold_open" in bname.lower():
                    if "_loop_" in bname.lower() or "rendered_image_videos" in mpath.lower():
                        cold_open_loops.append((round(st_s, 2), bname))
                    co_canon = bname.split("_loop_")[0]
                    cold_open_counts[co_canon] += 1

                if trk_idx == 3 or "/video_vu_an/" in mpath.lower():
                    canon = bname.split("_loop_")[0]
                    broll_counts[canon] += 1
                    norm_label = bname.lower().replace("_", " ").replace("-", " ")
                    hits = [t for t in active_banned_terms if has_word_boundary_match(t, norm_label)]
                    if hits:
                        banned_hits.append((round(st_s, 2), bname, hits))

        duplicates = {k: c for k, c in broll_counts.items() if c > 1}
        co_duplicates = {k: c for k, c in cold_open_counts.items() if c > 1}
        draft_stats.update(
            {
                "video_track_count": len([t for t in tracks if t.get("type") == "video"]),
                "cold_open_unique_clips": len(cold_open_counts),
                "duplicate_cold_open_clips": len(co_duplicates),
                "looped_cold_open_clips": len(cold_open_loops),
                "broll_unique_clips": len(broll_counts),
                "stage12_stock_leaks": len(stage12_stock_leaks),
                "stage3_flash_cuts": len(stage3_flash_cuts),
                "act3_micro_cuts": len(act3_micro_cuts),
                "banned_broll_hits": len(banned_hits),
                "duplicate_broll_clips": len(duplicates),
            }
        )

        if stage12_stock_leaks:
            violations.append(f"Generic stock leaked into Opening [0..150s]: {stage12_stock_leaks[:5]}")
        if cold_open_loops:
            violations.append(f"Looped short clips on Track V2 (Cold Open): {cold_open_loops[:5]}")
        if co_duplicates:
            violations.append(f"Repeated COLD_OPEN_CASE_VIDEO clips on Track V2: {co_duplicates}")
        if stage3_flash_cuts:
            violations.append(f"Stage 3 flash-cuts (<2.2s): {stage3_flash_cuts[:5]}")
        if act3_micro_cuts:
            violations.append(f"Act 3 micro-cuts (<3.8s): {act3_micro_cuts[:5]}")
        if banned_hits:
            violations.append(f"Banned weapon/accident/surgical/horror B-roll: {banned_hits[:5]}")
        if duplicates:
            violations.append(f"Repeated BROLL_VIDEO clips inside episode: {duplicates}")

    return {
        "episode_id": ep_id,
        "draft_audit": draft_stats,
        "violations": violations,
        "passed": len(violations) == 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Forensic B-Roll Footage Matcher & Auditor CLI")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument("--fix-stage2-stock", action="store_true", help="Fix BROLL_VIDEO leaks in [0..150s]")
    parser.add_argument("--audit", action="store_true", help="Audit B-Roll & timeline compliance")
    args = parser.parse_args()

    if args.fix_stage2_stock:
        fixes = fix_stage2_stock_in_manifests(args.episode)
        for line in fixes:
            print(f"[FIXED] {line}")

    rep = audit_broll_and_timeline(args.episode)
    print(json.dumps(rep, indent=2))
    if not rep["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
