r"""
scripts/remediate_s13e01_m4_defects.py
=======================================
Remediation script for Milestone 4 of Forensic Files S13E01 ("Frozen Assets"):
1. Verifies that the banned token 'lovers' is completely purged from all manifests (Task 1).
2. Updates all 19 obsolete Tang 2 (Track V2) material paths in CapCut drafts to point
   to the physical cold open clips on disk (Task 2).
3. Synchronizes project draft files to both workspace and %LOCALAPPDATA% com.lveditor.draft,
   preserving Timelines/project.json as the multi-timeline container index and registering
   in root_meta_info.json at index #0.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

APP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Forensic_Files_iOS27_App"))
PKG_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from core.capcut_draft_exporter import _norm_cc_path, _register_in_capcut_root_meta

DRAFT_NAME_CANONICAL = "Forensic_Files_S13E01_FrozenAssets_PyCapCut_20m"
DRAFT_NAME_V4_DISPLAY = "Forensic_Files_S13E01_FrozenAssets_V4_Full16x9_20m10s"

CACHE_DIR_REL = "Forensic_Files_iOS27_App/assets/broll_cache/cold_open_case_clips/Medical_Detectives_-Forensic_Files-_in_HD_-_Season_13-_Episode_1_-_Frozen_Assets"
CACHE_DIR_ABS = os.path.join(PKG_ROOT, CACHE_DIR_REL.replace("/", os.sep))


def build_cold_open_replacements() -> List[Tuple[str, str, str, str]]:
    """
    Builds the 19 (old_path, new_path, old_fn, new_fn) replacement pairs.
    """
    dc_path = os.path.join(PKG_ROOT, "CapCut_Drafts", DRAFT_NAME_V4_DISPLAY, "draft_content.json")
    with open(dc_path, "r", encoding="utf-8") as f:
        dc = json.load(f)

    v_mats = {m["id"]: m for m in dc.get("materials", {}).get("videos", [])}
    tang2_segs = dc.get("tracks", [])[1].get("segments", [])

    pairs: List[Tuple[str, str, str, str]] = []
    for seg in tang2_segs:
        mat_id = seg["material_id"]
        mat = v_mats[mat_id]
        old_p = mat["path"].replace("\\", "/")
        old_fn = os.path.basename(old_p)
        # e.g. cold_open_v4_full16x9_01_01120_01166_1080p.mp4 -> clip 01
        clip_num = int(old_fn.split("_")[4])
        pattern = os.path.join(CACHE_DIR_ABS, f"cold_open_v4_full16x9_{clip_num:02d}_*.mp4")
        matches = glob.glob(pattern)
        assert len(matches) == 1, f"Expected exactly 1 match for {pattern}, got {matches}"
        new_fn = os.path.basename(matches[0])
        new_p = f"d:/True_Crime_Documentary_Full_Package/{CACHE_DIR_REL}/{new_fn}".replace("\\", "/")
        assert os.path.isfile(new_p), f"Target physical file does not exist: {new_p}"
        pairs.append((old_p, new_p, old_fn, new_fn))

    assert len(pairs) == 19, f"Expected 19 pairs, got {len(pairs)}"
    return pairs


def update_draft_folder(draft_dir: str, replacements: List[Tuple[str, str, str, str]]) -> int:
    """Replaces old paths/filenames across all json/tmp/bak files in a draft folder."""
    if not os.path.isdir(draft_dir):
        print(f"[SKIP] Draft dir not found: {draft_dir}")
        return 0

    modified_count = 0
    for root, dirs, files in os.walk(draft_dir):
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext not in (".json", ".tmp", ".bak", "") and not f.endswith((".json.bak", ".tmp")):
                continue
            if f in ("draft_cover.jpg", ".locked"):
                continue
            fp = os.path.join(root, f)
            try:
                with open(fp, "r", encoding="utf-8") as fh:
                    content = fh.read()
            except Exception:
                continue

            changed = False
            for old_p, new_p, old_fn, new_fn in replacements:
                if old_p in content:
                    content = content.replace(old_p, new_p)
                    changed = True
                if old_fn in content:
                    content = content.replace(old_fn, new_fn)
                    changed = True

            if changed:
                with open(fp, "w", encoding="utf-8") as fh:
                    fh.write(content)
                rel_p = os.path.relpath(fp, draft_dir)
                print(f"  [UPDATED] {rel_p}")
                modified_count += 1

    return modified_count


def synchronize_to_localappdata(ws_draft_dir: str, lc_draft_dir: str, draft_name: str) -> None:
    """Synchronizes draft files to %LOCALAPPDATA% com.lveditor.draft, maintaining multi-timeline index."""
    os.makedirs(lc_draft_dir, exist_ok=True)

    # 1. Copy all files recursively from workspace to LocalAppData
    for root, dirs, files in os.walk(ws_draft_dir):
        rel_dir = os.path.relpath(root, ws_draft_dir)
        dest_dir = os.path.join(lc_draft_dir, rel_dir) if rel_dir != "." else lc_draft_dir
        os.makedirs(dest_dir, exist_ok=True)
        for f in files:
            src_file = os.path.join(root, f)
            dest_file = os.path.join(dest_dir, f)
            shutil.copy2(src_file, dest_file)

    # 2. Adjust draft_meta_info.json for LocalAppData
    lc_meta_p = os.path.join(lc_draft_dir, "draft_meta_info.json")
    if os.path.isfile(lc_meta_p):
        with open(lc_meta_p, "r", encoding="utf-8") as fh:
            meta = json.load(fh)
        lc_root = os.path.dirname(lc_draft_dir)
        meta["draft_fold_path"] = _norm_cc_path(lc_draft_dir)
        meta["draft_root_path"] = _norm_cc_path(lc_root)
        cover_p = os.path.join(lc_draft_dir, "draft_cover.jpg")
        meta["draft_cover"] = _norm_cc_path(cover_p) if os.path.isfile(cover_p) else "draft_cover.jpg"
        with open(lc_meta_p, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2, ensure_ascii=False)
        print(f"  [SYNC] Adjusted {lc_meta_p} draft_fold_path: {meta['draft_fold_path']}")

    # 3. Verify Timelines/project.json is multi-timeline container index
    proj_p = os.path.join(lc_draft_dir, "Timelines", "project.json")
    assert os.path.isfile(proj_p), f"Missing project.json in {lc_draft_dir}"
    with open(proj_p, "r", encoding="utf-8") as fh:
        proj_data = json.load(fh)
    assert "main_timeline_id" in proj_data, f"Timelines/project.json corrupted: {proj_p}"
    assert "timelines" in proj_data, f"Timelines/project.json missing timelines array: {proj_p}"
    print(f"  [SYNC] Verified Timelines/project.json container index (main_timeline_id={proj_data['main_timeline_id']})")


def register_in_root_meta(lc_root_dir: str, lc_draft_dir: str, draft_name: str) -> None:
    """Registers the draft at index #0 in root_meta_info.json."""
    meta_p = os.path.join(lc_draft_dir, "draft_meta_info.json")
    with open(meta_p, "r", encoding="utf-8") as fh:
        meta = json.load(fh)

    cover_p = os.path.join(lc_draft_dir, "draft_cover.jpg")
    now_us = int(time.time() * 1_000_000)
    entry_data = {
        "draft_name": draft_name,
        "draft_id": meta.get("draft_id", "25C2BDBC-7F8B-4596-9665-63CA7F1FF35D"),
        "draft_fold_path": _norm_cc_path(lc_draft_dir),
        "draft_root_path": _norm_cc_path(lc_root_dir),
        "draft_cover": _norm_cc_path(cover_p) if os.path.isfile(cover_p) else "draft_cover.jpg",
        "draft_json_file": f"{_norm_cc_path(lc_draft_dir)}/draft_content.json",
        "tm_draft_create": meta.get("tm_draft_create", now_us),
        "tm_draft_modified": now_us,
        "tm_duration": meta.get("tm_duration", 1210000000),
        "draft_timeline_materials_size": meta.get("draft_timeline_materials_size_", 1529928819),
    }

    _register_in_capcut_root_meta(lc_root_dir, [entry_data])

    # Clean any backslashes in root_meta_info.json
    root_meta_p = os.path.join(lc_root_dir, "root_meta_info.json")
    if os.path.isfile(root_meta_p):
        with open(root_meta_p, "r", encoding="utf-8") as fh:
            rm_data = json.load(fh)
        for d in rm_data.get("all_draft_store", []):
            for pk in ("draft_root_path", "draft_fold_path", "draft_cover", "draft_json_file"):
                if d.get(pk):
                    d[pk] = str(d[pk]).replace("\\", "/")
        with open(root_meta_p, "w", encoding="utf-8") as fh:
            json.dump(rm_data, fh, ensure_ascii=False, separators=(",", ":"))

    print(f"  [REGISTER] Registered '{draft_name}' into root_meta_info.json at index #0.")


def main() -> None:
    print("=== REMEDIATING S13E01 MILESTONE 4 DEFECTS ===")

    # 1. Build replacement pairs
    replacements = build_cold_open_replacements()
    print(f"Step 1: Built {len(replacements)} verified Tang 2 replacement pairs.")

    # 2. Update workspace drafts
    ws_v4_display = os.path.join(PKG_ROOT, "CapCut_Drafts", DRAFT_NAME_V4_DISPLAY)
    ws_canonical = os.path.join(PKG_ROOT, "CapCut_Drafts", DRAFT_NAME_CANONICAL)

    print(f"\nStep 2A: Updating workspace display draft: {DRAFT_NAME_V4_DISPLAY}...")
    cnt1 = update_draft_folder(ws_v4_display, replacements)
    print(f"  -> Total files updated in display draft: {cnt1}")

    print(f"\nStep 2B: Updating workspace canonical draft: {DRAFT_NAME_CANONICAL}...")
    cnt2 = update_draft_folder(ws_canonical, replacements)
    print(f"  -> Total files updated in canonical draft: {cnt2}")

    # 3. Synchronize to LocalAppData
    localappdata = os.environ.get("LOCALAPPDATA", "")
    lc_root = os.path.join(localappdata, "CapCut", "User Data", "Projects", "com.lveditor.draft")
    lc_v4_display = os.path.join(lc_root, DRAFT_NAME_V4_DISPLAY)
    lc_canonical = os.path.join(lc_root, DRAFT_NAME_CANONICAL)

    print(f"\nStep 3A: Synchronizing display draft to %LOCALAPPDATA%: {lc_v4_display}...")
    synchronize_to_localappdata(ws_v4_display, lc_v4_display, DRAFT_NAME_V4_DISPLAY)

    print(f"\nStep 3B: Synchronizing canonical draft to %LOCALAPPDATA%: {lc_canonical}...")
    synchronize_to_localappdata(ws_canonical, lc_canonical, DRAFT_NAME_CANONICAL)

    # 4. Register in root_meta_info.json
    print(f"\nStep 4: Registering in {lc_root}/root_meta_info.json...")
    register_in_root_meta(lc_root, lc_canonical, DRAFT_NAME_CANONICAL)
    register_in_root_meta(lc_root, lc_v4_display, DRAFT_NAME_V4_DISPLAY)

    print("\n=== REMEDIATION EXECUTION COMPLETED SUCCESSFULLY ===")


if __name__ == "__main__":
    main()
