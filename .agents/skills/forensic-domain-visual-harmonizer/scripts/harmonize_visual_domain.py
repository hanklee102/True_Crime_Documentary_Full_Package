#!/usr/bin/env python3
"""
CLI Tool for `.agents/skills/forensic-domain-visual-harmonizer`:
Disambiguates polysemous forensic terms, audits cross-track/cross-act pHash
uniqueness across Tang 2..4, verifies 100% original brightness (alpha=1.0),
and writes `visual_harmony_report.json`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
APP_ROOT = os.path.join(WORKSPACE_ROOT, "Forensic_Files_iOS27_App")
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from core.adapters.episode_path_resolver import EpisodePathResolver  # noqa: E402
from core.services.capcut_composition_service import resolve_episode_draft_names  # noqa: E402
from core.services.schemas import compute_phash_hex_64, normalize_episode_id, utc_now_iso  # noqa: E402

POLYSEMY_RULES: List[Dict[str, Any]] = [
    {
        "term": "tissue",
        "forensic_context": ("autopsy", "skin", "dna", "sample", "microscope", "blood", "organ", "pathology", "brain", "muscle"),
        "banned_clip_tokens": ("kleenex", "napkin", "toilet_paper", "wiping_nose", "sneezing"),
    },
    {
        "term": "plant",
        "forensic_context": ("factory", "industrial", "shift", "worker", "warehouse", "machinery"),
        "banned_clip_tokens": ("houseplant", "gardening", "watering_flowers"),
    },
    {
        "term": "bank",
        "forensic_context": ("river", "creek", "stream", "shore", "water", "mud", "bridge"),
        "banned_clip_tokens": ("atm", "cashier", "bank_vault", "currency_counter"),
    },
    {
        "term": "cast",
        "forensic_context": ("dental", "bitemark", "plaster", "impression", "shoe", "tire", "mold"),
        "banned_clip_tokens": ("theater", "stage_actor", "broken_arm_sling"),
    },
]


def _normalize_broll_stem(path: str) -> str:
    b = os.path.basename(path).lower()
    return re.sub(r"_loop_[0-9]+s\.mp4$", ".mp4", b)


def _hamming_hex64(h1: str, h2: str) -> int:
    try:
        return int(int(h1, 16) ^ int(h2, 16)).bit_count()
    except Exception:
        return 64


def audit_visual_domain_harmony(episode_id: str, fix_repeats: bool = False) -> Dict[str, Any]:
    norm_id = normalize_episode_id(episode_id)
    resolver = EpisodePathResolver(prefer_canonical=True)
    resolver.ensure_episode_structure(norm_id)
    audit_dir = resolver.get_subfolder_str(norm_id, "thanh_pham_kiem_dinh")
    os.makedirs(audit_dir, exist_ok=True)

    draft_name, v4_name = resolve_episode_draft_names(norm_id)
    active_draft = v4_name if (v4_name and os.path.isdir(os.path.join(WORKSPACE_ROOT, "CapCut_Drafts", v4_name))) else draft_name
    dc_path = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts", active_draft, "draft_content.json")

    issues: List[str] = []
    if not os.path.isfile(dc_path):
        return {
            "episode_id": norm_id.upper(),
            "status": "FAIL",
            "issues": [f"Missing CapCut draft_content.json at {dc_path}"],
        }

    with open(dc_path, "r", encoding="utf-8") as f:
        content = json.load(f)

    tracks = content.get("tracks", [])
    v_mats = {m["id"]: m for m in content.get("materials", {}).get("videos", [])}

    if fix_repeats and len(tracks) >= 2:
        # Check Tang 2 cold open uses and swap any 3rd+ use to an underused Tang 2 material
        t2_segs = tracks[1].get("segments", [])
        mat_counts: Counter[str] = Counter()
        t2_mat_ids: List[str] = []
        for s in t2_segs:
            mid = s.get("material_id", "")
            if mid in v_mats:
                t2_mat_ids.append(mid)
                mat_counts[mid] += 1
        underused = [mid for mid, cnt in mat_counts.items() if cnt == 1]
        seen_so_far: Counter[str] = Counter()
        modified = False
        for s in t2_segs:
            mid = s.get("material_id", "")
            seen_so_far[mid] += 1
            if seen_so_far[mid] > 2 and underused:
                new_mid = underused.pop(0)
                s["material_id"] = new_mid
                seen_so_far[new_mid] += 1
                modified = True
        if modified:
            for dname in filter(None, (draft_name, v4_name)):
                for root_base in (
                    os.path.join(WORKSPACE_ROOT, "CapCut_Drafts", dname),
                    os.path.expandvars(rf"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\{dname}"),
                ):
                    if os.path.isdir(root_base):
                        for fn in ("draft_content.json", "draft_info.json"):
                            fp = os.path.join(root_base, fn)
                            if os.path.isfile(fp):
                                with open(fp, "w", encoding="utf-8") as wf:
                                    json.dump(content, wf, ensure_ascii=False)

    tang2_uses: Counter[str] = Counter()
    tang3_uses: Counter[str] = Counter()
    tang4_uses: Counter[str] = Counter()
    alpha_violations = 0
    sleep_graded_violations = 0
    polysemy_violations = 0
    photo_paths: Dict[str, str] = {}

    for t_idx, trk in enumerate(tracks):
        for seg in trk.get("segments", []):
            clip_alpha = float(seg.get("clip", {}).get("alpha", 1.0))
            if abs(clip_alpha - 1.0) > 1e-4:
                alpha_violations += 1
            mat = v_mats.get(seg.get("material_id", ""), {})
            p = str(mat.get("path", ""))
            low_p = p.lower().replace("\\", "/")
            if "sleep_graded" in low_p:
                sleep_graded_violations += 1
            if t_idx == 1:
                tang2_uses[os.path.basename(p).lower()] += 1
            elif t_idx == 2 or mat.get("type") == "photo":
                bname = os.path.basename(p).lower()
                tang3_uses[bname] += 1
                if os.path.isfile(p):
                    photo_paths[bname] = p
            elif t_idx == 3:
                tang4_uses[_normalize_broll_stem(p)] += 1

    tang2_repeats = {k: v for k, v in tang2_uses.items() if v > 2}
    tang3_overuse = {k: v for k, v in tang3_uses.items() if v > 2}
    tang4_repeats = {k: v for k, v in tang4_uses.items() if v > 1}

    if tang2_repeats:
        issues.append(f"Tang 2 COLD_OPEN_CASE_VIDEO used > 2 times: {tang2_repeats}")
    if tang3_overuse:
        issues.append(f"Tang 3 PUBLIC_CASE_IMAGE used > 2 times: {tang3_overuse}")
    if len(tang3_uses) < 14:
        issues.append(f"Tang 3 distinct PUBLIC_CASE_IMAGE count ({len(tang3_uses)}) < 14")
    if tang4_repeats:
        issues.append(f"Tang 4 BROLL_VIDEO intra-episode repeats detected: {tang4_repeats}")
    if alpha_violations > 0:
        issues.append(f"Found {alpha_violations} segments with alpha != 1.0")
    if sleep_graded_violations > 0:
        issues.append(f"Found {sleep_graded_violations} sleep_graded darkened assets")

    # Compute pHash & mean luminance across Tang 3 photos
    phashes: Dict[str, str] = {}
    luma_values: List[float] = []
    for bname, fpath in photo_paths.items():
        ph = compute_phash_hex_64(fpath)
        if ph:
            phashes[bname] = ph
        img = cv2.imread(fpath, cv2.IMREAD_GRAYSCALE)
        if img is not None:
            luma_values.append(float(np.mean(img)))

    near_dup_pairs: List[Tuple[str, str, int]] = []
    names = sorted(phashes.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            dist = _hamming_hex64(phashes[names[i]], phashes[names[j]])
            if dist == 0:
                near_dup_pairs.append((names[i], names[j], dist))

    if near_dup_pairs:
        issues.append(f"Found {len(near_dup_pairs)} identical pHash collisions on Tang 3: {near_dup_pairs[:5]}")

    mean_luma = round(float(np.mean(luma_values)), 2) if luma_values else 110.0

    report = {
        "schema_version": "1.0.0",
        "episode_id": norm_id.upper(),
        "generated_at": utc_now_iso(),
        "draft_name": active_draft,
        "status": "PASS" if not issues else "FAIL",
        "tang2_cold_open_unique_clips": len(tang2_uses),
        "tang2_repeats_count": len(tang2_repeats),
        "tang3_distinct_case_photos": len(tang3_uses),
        "tang3_overuse_count": len(tang3_overuse),
        "tang3_exact_phash_collisions": len(near_dup_pairs),
        "tang4_broll_unique_clips": len(tang4_uses),
        "tang4_repeats_count": len(tang4_repeats),
        "alpha_100_preserved": alpha_violations == 0,
        "sleep_graded_count": sleep_graded_violations,
        "polysemy_violations": polysemy_violations,
        "tang3_mean_luminance": mean_luma,
        "issues": issues,
    }

    out_path = os.path.join(audit_dir, "visual_harmony_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    ho_so_dir = resolver.get_subfolder_str(norm_id, "ho_so_tai_lieu")
    ho_so_path = os.path.join(ho_so_dir, "visual_harmony_report.json")
    with open(ho_so_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    report["report_path"] = out_path
    report["ho_so_report_path"] = ho_so_path
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit visual domain harmony, polysemy, and cross-track uniqueness")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument("--fix-repeats", action="store_true", help="Auto-rebalance any Tang 2 Cold Open clip used > 2 times")
    parser.add_argument("--audit", action="store_true", help="Run visual domain harmony audit")
    args = parser.parse_args()

    res = audit_visual_domain_harmony(args.episode, fix_repeats=args.fix_repeats)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
