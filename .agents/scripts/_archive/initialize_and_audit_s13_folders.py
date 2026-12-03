"""
initialize_and_audit_s13_folders.py
===================================
Milestone 2 Scaffolding & Verification:
Initializes the canonical 9-folder structure for all 50 episodes of Season 13
(S13E01 through S13E50) under episodes/ using EpisodePathResolver.

Enforces Rule 7 from AGENTS.md:
Standardized 9 subfolders per episode:
- nan_nhan/
- hung_thu/
- boi_canh/
- chung_cu_phap_y/
- nhan_chung_dieu_tra/
- cold_open/
- ho_so_tai_lieu/
- thanh_pham_kiem_dinh/
- video_xuat/

Validates all 50 folders (450 subfolders total) using EpisodePathResolver
and generates episodes/s13_folder_verification_audit.json.
"""

from __future__ import annotations

import datetime
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

# Ensure Forensic_Files_iOS27_App is in sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = SCRIPT_DIR.parent
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes"
AUDIT_JSON_PATH = EPISODES_ROOT / "s13_folder_verification_audit.json"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.adapters.episode_path_resolver import (
    SUBFOLDERS,
    EpisodePathResolver,
    normalize_episode_code,
)


def scaffold_and_audit_s13(
    start_ep: int = 1,
    end_ep: int = 50,
    workspace_root: Path = WORKSPACE_ROOT,
) -> Dict[str, Any]:
    resolver = EpisodePathResolver(workspace_root=workspace_root, prefer_canonical=True)

    expected_subfolders = list(SUBFOLDERS)
    episodes_data: Dict[str, Any] = {}

    total_episodes_planned = end_ep - start_ep + 1
    total_episodes_verified = 0
    total_subfolders_expected = total_episodes_planned * len(expected_subfolders)
    total_subfolders_verified = 0
    total_missing_subfolders = 0

    print(f"======================================================================")
    print(f"Initializing Season 13 Canonical 9-Folder Tree ({total_episodes_planned} episodes)")
    print(f"Episodes: S13E{start_ep:02d} -> S13E{end_ep:02d}")
    print(f"Target Root: {workspace_root / 'episodes'}")
    print(f"Subfolders per episode: {len(expected_subfolders)} {expected_subfolders}")
    print(f"======================================================================\n")

    for ep_num in range(start_ep, end_ep + 1):
        ep_code = f"S13E{ep_num:02d}"
        ep_up, ep_low = normalize_episode_code(ep_code)
        assert ep_up == ep_code, f"Normalization mismatch for {ep_code}: {ep_up}"

        # 1. Initialize canonical structure via EpisodePathResolver
        ep_root = resolver.ensure_episode_structure(ep_code)

        # 2. Verify root folder exists
        root_exists = ep_root.exists() and ep_root.is_dir()
        if not root_exists:
            print(f"[-] FAILED: Root folder does not exist for {ep_code}: {ep_root}")

        # 3. Verify subfolders
        subfolder_status: Dict[str, Dict[str, Any]] = {}
        missing_subs: List[str] = []
        found_subs: List[str] = []

        # Find all actual child directories
        actual_dirs = [d.name for d in ep_root.iterdir() if d.is_dir()]

        for sub in expected_subfolders:
            sub_path = ep_root / sub
            resolved_sub = resolver.get_subfolder(ep_code, sub)
            resolved_str = resolver.get_subfolder_str(ep_code, sub)

            exists = sub_path.exists() and sub_path.is_dir()
            path_match = resolved_sub == sub_path and resolved_str == str(sub_path)

            if exists:
                total_subfolders_verified += 1
                found_subs.append(sub)
            else:
                total_missing_subfolders += 1
                missing_subs.append(sub)

            subfolder_status[sub] = {
                "status": "EXISTS" if exists else "MISSING",
                "path": str(sub_path),
                "resolved_match": path_match,
            }

        # Check export directory method
        export_dir = resolver.get_export_dir(ep_code)
        export_dir_match = export_dir == (ep_root / "video_xuat") and export_dir.is_dir()

        # Check case insensitivity
        root_from_lower = resolver.get_episode_root(ep_low)
        case_insensitive_match = root_from_lower == ep_root

        # Check normalized ID
        normalized_check = resolver.normalize_episode_id(ep_code) == ep_up

        extra_subs = [d for d in actual_dirs if d not in expected_subfolders]

        ep_passed = (
            root_exists
            and len(missing_subs) == 0
            and export_dir_match
            and case_insensitive_match
            and normalized_check
            and len(extra_subs) == 0
        )

        if ep_passed:
            total_episodes_verified += 1

        episodes_data[ep_code] = {
            "episode_id": ep_code,
            "canonical_path": str(ep_root),
            "status": "VERIFIED" if ep_passed else "FAILED",
            "root_exists": root_exists,
            "subfolders_count": len(found_subs),
            "subfolders_expected": len(expected_subfolders),
            "subfolders": subfolder_status,
            "missing_subfolders": missing_subs,
            "extra_subfolders": extra_subs,
            "resolver_checks": {
                "root_matches": resolver.get_episode_root(ep_code) == ep_root,
                "root_str_matches": resolver.get_episode_root_str(ep_code) == str(ep_root),
                "export_dir_matches": export_dir_match,
                "case_insensitive_match": case_insensitive_match,
                "normalized_id_match": normalized_check,
            },
        }

    all_passed = (
        total_episodes_verified == total_episodes_planned
        and total_subfolders_verified == total_subfolders_expected
        and total_missing_subfolders == 0
    )

    audit_report: Dict[str, Any] = {
        "success": all_passed,
        "season": 13,
        "total_episodes_planned": total_episodes_planned,
        "total_episodes_verified": total_episodes_verified,
        "total_subfolders_expected": total_subfolders_expected,
        "total_subfolders_verified": total_subfolders_verified,
        "missing_subfolders_count": total_missing_subfolders,
        "audit_timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "standard_subfolders": list(expected_subfolders),
        "episodes": episodes_data,
    }

    # Write audit JSON manifest
    AUDIT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(AUDIT_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(audit_report, f, indent=2, ensure_ascii=False)

    print(f"[+] Audit report written to: {AUDIT_JSON_PATH}")
    print(f"    - Total Episodes Planned: {total_episodes_planned}")
    print(f"    - Total Episodes Verified: {total_episodes_verified}")
    print(f"    - Total Subfolders Expected: {total_subfolders_expected}")
    print(f"    - Total Subfolders Verified: {total_subfolders_verified}")
    print(f"    - Missing Subfolders: {total_missing_subfolders}")
    print(f"    - Verification Status: {'ALL PASSED' if all_passed else 'FAILURES DETECTED'}")

    return audit_report


if __name__ == "__main__":
    report = scaffold_and_audit_s13()
    if not report.get("success"):
        sys.exit(1)
    sys.exit(0)
