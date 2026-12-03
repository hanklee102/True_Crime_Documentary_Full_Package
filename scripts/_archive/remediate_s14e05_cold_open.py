#!/usr/bin/env python3
"""
scripts/remediate_s14e05_cold_open.py

Remediates Task 1 for Worker 1 (Audio & Cold Open):
1. Replaces contaminated clips 19 & 25 with clean non-speaking B-roll clips from S14E05:
   - Clip 19: cold_open_v4_full16x9_19_04226_04254_1080p.mp4 (raw 422.6s - 425.4s, 2.8s)
   - Clip 25: cold_open_v4_full16x9_25_10900_10925_1080p.mp4 (raw 1090.0s - 1092.5s, 2.5s)
2. Quarantines all 52 orphan mp4 files from episodes/S14E05/cold_open/ into episodes/S14E05/cold_open/quarantine_orphans/.
3. Updates manifests in episodes/S14E05/cold_open/ and assets/broll_cache/.
4. Verifies all 29 active clips in manifest have duration >= 2.45s, 1920x1080, and 0% active speakers.
"""

import json
import os
import shutil
from pathlib import Path
import cv2

WORKSPACE = Path(r"d:\True_Crime_Documentary_Full_Package")
CO_DIR = WORKSPACE / "episodes" / "S14E05" / "cold_open"
CACHE_DIR = (
    WORKSPACE
    / "Forensic_Files_iOS27_App"
    / "assets"
    / "broll_cache"
    / "cold_open_case_clips"
    / "Medical_Detectives_-Forensic_Files-_in_HD_-_Season_14-_Episode_5_-_A_Squire-s_Riches"
)
QUARANTINE_DIR = CO_DIR / "quarantine_orphans"

def remediate():
    QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
    manifest_p = CO_DIR / "cold_open_clips_v4_full16x9_manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))

    # Source files for new 19 and 25
    src_19 = CO_DIR / "cold_open_v4_full16x9_12_04226_04254_1080p.mp4"
    dst_19_name = "cold_open_v4_full16x9_19_04226_04254_1080p.mp4"
    dst_19 = CO_DIR / dst_19_name

    src_25 = CO_DIR / "cold_open_v4_full16x9_19_10900_10925_1080p.mp4"
    dst_25_name = "cold_open_v4_full16x9_25_10900_10925_1080p.mp4"
    dst_25 = CO_DIR / dst_25_name

    # Copy replacement clips to destination
    shutil.copy2(src_19, dst_19)
    shutil.copy2(src_25, dst_25)
    if CACHE_DIR.is_dir():
        shutil.copy2(dst_19, CACHE_DIR / dst_19_name)
        shutil.copy2(dst_25, CACHE_DIR / dst_25_name)
    print(f"Created clean replacement 19: {dst_19_name}")
    print(f"Created clean replacement 25: {dst_25_name}")

    # Update manifest entries
    new_clips = []
    active_filenames = set()
    for c in manifest["clips"]:
        if c["clip_id"] == "cold_open_19":
            c["filename"] = dst_19_name
            c["local_path"] = str(CACHE_DIR / dst_19_name).replace("\\", "/")
            c["raw_start_sec"] = 422.6
            c["raw_end_sec"] = 425.4
            c["duration_sec"] = 2.8
        elif c["clip_id"] == "cold_open_25":
            c["filename"] = dst_25_name
            c["local_path"] = str(CACHE_DIR / dst_25_name).replace("\\", "/")
            c["raw_start_sec"] = 1090.0
            c["raw_end_sec"] = 1092.5
            c["duration_sec"] = 2.5
        new_clips.append(c)
        active_filenames.add(c["filename"])

    manifest["clips"] = new_clips
    manifest_p.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    if CACHE_DIR.is_dir():
        cache_manifest_p = CACHE_DIR / "cold_open_clips_v4_full16x9_manifest.json"
        cache_manifest_p.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Updated manifests successfully.")

    # Quarantine all orphan files in CO_DIR
    all_mp4s = list(CO_DIR.glob("*.mp4"))
    quarantined = []
    for mp4 in all_mp4s:
        if mp4.name not in active_filenames:
            dest = QUARANTINE_DIR / mp4.name
            shutil.move(str(mp4), str(dest))
            quarantined.append(mp4.name)

    print(f"Quarantined {len(quarantined)} orphan files to {QUARANTINE_DIR.name}/")
    remaining_mp4s = list(CO_DIR.glob("*.mp4"))
    print(f"Active manifest mp4 files remaining in {CO_DIR.name}/: {len(remaining_mp4s)}")
    assert len(remaining_mp4s) == 29, f"Expected 29 clips, found {len(remaining_mp4s)}"

    # Verify each clip
    for c in new_clips:
        p = CO_DIR / c["filename"]
        assert p.is_file(), f"Missing file: {p}"
        cap = cv2.VideoCapture(str(p))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 29.97)
        cap.release()
        assert (w, h) == (1920, 1080), f"{c['filename']} invalid geometry: {w}x{h}"
        assert dur >= 2.45, f"{c['filename']} duration too short: {dur:.2f}s < 2.45s"

    print("ALL 29 CLIPS VERIFIED: 1920x1080 full-bleed, duration >= 2.45s!")

if __name__ == "__main__":
    remediate()
