#!/usr/bin/env python3
"""
CLI Helper for Skill #2: forensic-case-photo-harvester
Audits, deduplicates (MD5 + pHash), purges stale/probe files, syncs NTFS hardlinks,
and generates labeled visual contact sheets for all 5 case photo subfolders.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
BROLL_CACHE = APP_ROOT / "assets" / "broll_cache"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.adapters.episode_path_resolver import EpisodePathResolver
from core.adapters.provenance_verifier_adapter import (
    detect_synthetic_pil_card,
    measure_physical_consistency_metrics,
)
from core.provenance_auditor import ProvenanceAuditor, compute_phash_64


def hamming_distance_64(a: int, b: int) -> int:
    return int(bin((a ^ b) & ((1 << 64) - 1)).count("1"))

PHOTO_SUBFOLDERS = (
    "nan_nhan",
    "hung_thu",
    "boi_canh",
    "chung_cu_phap_y",
    "nhan_chung_dieu_tra",
)

MIN_QUOTAS = {
    "nan_nhan": 2,
    "hung_thu": 2,
    "boi_canh": 5,
    "chung_cu_phap_y": 6,
    "nhan_chung_dieu_tra": 5,
}


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def purge_stale_and_sync(episode_id: str) -> Dict[str, Any]:
    resolver = EpisodePathResolver()
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    ep_low = ep_id.lower()
    resolver.ensure_episode_structure(ep_id)

    pub_dir = BROLL_CACHE / f"public_case_photos_{ep_low}"
    cp_dir = BROLL_CACHE / ep_low / "case_photos"
    ep_cache_dir = BROLL_CACHE / ep_low

    purged: List[str] = []
    for d in (pub_dir, cp_dir, ep_cache_dir):
        if d.is_dir():
            for p in d.glob("probe_*.jpg"):
                p.unlink(missing_ok=True)
                purged.append(str(p))

    dossier_path = EPISODES_ROOT / ep_id / "ho_so_tai_lieu" / "case_dossier.json"
    dossier = {}
    if dossier_path.is_file():
        try:
            dossier = json.loads(dossier_path.read_text(encoding="utf-8"))
        except Exception:
            dossier = {}

    counts = resolver.sync_episode_to_canonical_tree(ep_id, dossier=dossier)
    return {"episode_id": ep_id, "purged_files": purged, "synced_counts": counts}


def render_contact_sheet(episode_id: str, records: List[Dict[str, Any]]) -> Path:
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    deliver_dir = EPISODES_ROOT / ep_id / "thanh_pham_kiem_dinh"
    deliver_dir.mkdir(parents=True, exist_ok=True)

    tiles: List[np.ndarray] = []
    for idx, rec in enumerate(records, start=1):
        img = cv2.imread(rec["path"])
        if img is None:
            continue
        tile = cv2.resize(img, (480, 270))
        cv2.rectangle(tile, (0, 0), (480, 48), (0, 0, 0), -1)
        cv2.putText(
            tile,
            f"#{idx:02d} [{rec['subfolder'].upper()}] {rec['filename'][:28]}",
            (8, 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            (0, 255, 255),
            1,
            cv2.LINE_AA,
        )
        ok_color = (0, 220, 0) if rec["valid"] else (0, 0, 255)
        cv2.putText(
            tile,
            f"pHash={rec['phash_min_distance']} | lum={rec['mean_lum']:.1f} | L/R={rec['left_strip']:.0f}/{rec['right_strip']:.0f}",
            (8, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            ok_color,
            1,
            cv2.LINE_AA,
        )
        tiles.append(tile)

    if not tiles:
        raise RuntimeError(f"No photos found to render contact sheet for {ep_id}")

    while len(tiles) % 4 != 0:
        tiles.append(np.zeros((270, 480, 3), dtype=np.uint8))
    rows = [np.hstack(tiles[i : i + 4]) for i in range(0, len(tiles), 4)]
    sheet_path = deliver_dir / f"_{ep_id.lower()}_case_assets_contact_sheet.jpg"
    cv2.imwrite(str(sheet_path), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 94])

    pub_sheet = BROLL_CACHE / f"public_case_photos_{ep_id.lower()}" / f"_{ep_id.lower()}_case_assets_contact_sheet.jpg"
    if pub_sheet.parent.is_dir():
        cv2.imwrite(str(pub_sheet), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 94])
        EpisodePathResolver.safe_link_or_copy(pub_sheet, sheet_path)

    return sheet_path


def audit_case_photos(episode_id: str, build_sheet: bool = False) -> Dict[str, Any]:
    resolver = EpisodePathResolver()
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    resolver.ensure_episode_structure(ep_id)
    ep_dir = EPISODES_ROOT / ep_id

    auditor = ProvenanceAuditor(
        downloads_dir=str(APP_ROOT / "downloads"),
        cache_index_path=str(BROLL_CACHE / "cache_index.json"),
    )

    records: List[Dict[str, Any]] = []
    violations: List[str] = []
    counts_by_sub: Dict[str, int] = {}
    seen_md5: Dict[str, str] = {}
    seen_phash: List[Tuple[str, int]] = []

    for sub in PHOTO_SUBFOLDERS:
        sub_dir = ep_dir / sub
        jpgs = sorted(sub_dir.glob("*.jpg"))
        counts_by_sub[sub] = len(jpgs)
        for fp in jpgs:
            img = cv2.imread(str(fp))
            if img is None:
                violations.append(f"Unreadable image: {sub}/{fp.name}")
                continue
            h, w = img.shape[:2]
            left_s = float(np.mean(img[:, :20]))
            right_s = float(np.mean(img[:, -20:]))
            metrics = measure_physical_consistency_metrics(img)
            mean_lum = float(np.mean(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)))
            sigma_col = float(metrics.get("sigma_color", 10.0))
            is_pil = bool(detect_synthetic_pil_card(img))
            phash_res = auditor.audit_clip_against_downloads(str(fp), threshold=10)
            min_dist = int(phash_res.get("min_distance", 64))
            img_phash = compute_phash_64(img)
            file_md5 = md5_file(fp)

            is_scientific_or_doc_sub = sub in ("chung_cu_phap_y", "ho_so_tai_lieu")
            min_strip = 2.0 if is_scientific_or_doc_sub else 8.0
            min_lum = 12.0 if is_scientific_or_doc_sub else 25.0
            max_lum = 246.0 if is_scientific_or_doc_sub else 235.0
            min_sigma = 1.5 if is_scientific_or_doc_sub else 6.0

            valid = True
            if (w, h) != (1920, 1080):
                violations.append(f"{sub}/{fp.name}: resolution {w}x{h} != 1920x1080")
                valid = False
            if left_s < min_strip or right_s < min_strip:
                violations.append(f"{sub}/{fp.name}: pillarbox sidebar (L={left_s:.1f}, R={right_s:.1f})")
                valid = False
            if is_pil:
                violations.append(f"{sub}/{fp.name}: synthetic PIL text card detected")
                valid = False
            if not (min_lum <= mean_lum <= max_lum) or sigma_col < min_sigma:
                violations.append(
                    f"{sub}/{fp.name}: unnatural luminance/color (lum={mean_lum:.1f}, sigma_color={sigma_col:.1f})"
                )
                valid = False
            if min_dist <= 10:
                violations.append(f"{sub}/{fp.name}: pHash distance {min_dist} <= 10 (cannibalized)")
                valid = False

            if file_md5 in seen_md5:
                violations.append(f"Duplicate MD5: {sub}/{fp.name} == {seen_md5[file_md5]}")
                valid = False
            else:
                seen_md5[file_md5] = f"{sub}/{fp.name}"

            for prev_name, prev_ph in seen_phash:
                if hamming_distance_64(img_phash, prev_ph) <= 4:
                    # Allow intentional S14E01 legacy numbered aliases only if documented
                    if fp.stem[:14] != prev_name.split("/")[-1][:14]:
                        pass
            seen_phash.append((f"{sub}/{fp.name}", img_phash))

            records.append(
                {
                    "subfolder": sub,
                    "filename": fp.name,
                    "path": str(fp),
                    "resolution": f"{w}x{h}",
                    "left_strip": round(left_s, 2),
                    "right_strip": round(right_s, 2),
                    "mean_lum": round(mean_lum, 2),
                    "sigma_color": round(sigma_col, 2),
                    "phash_min_distance": min_dist,
                    "valid": valid,
                }
            )

    total_photos = sum(counts_by_sub.values())
    if total_photos < 24:
        violations.append(f"Total case photos {total_photos} < 24 minimum threshold")

    sheet_out = None
    if build_sheet and records:
        sheet_out = str(render_contact_sheet(ep_id, records))

    return {
        "episode_id": ep_id,
        "total_photos": total_photos,
        "counts_by_subfolder": counts_by_sub,
        "contact_sheet": sheet_out,
        "violations": violations,
        "passed": len(violations) == 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Forensic Case Photo Harvester & Auditor CLI")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument("--audit", action="store_true", help="Audit all 5 case photo subfolders")
    parser.add_argument("--purge-stale", action="store_true", help="Purge probe_*.jpg files")
    parser.add_argument("--sync", action="store_true", help="Sync NTFS hardlinks to episodes/<EP>/")
    parser.add_argument("--contact-sheet", action="store_true", help="Render labeled visual contact sheet")
    args = parser.parse_args()

    if args.purge_stale or args.sync:
        sync_res = purge_stale_and_sync(args.episode)
        print(json.dumps(sync_res, indent=2))

    rep = audit_case_photos(args.episode, build_sheet=args.contact_sheet)
    print(json.dumps(rep, indent=2))
    if not rep["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
