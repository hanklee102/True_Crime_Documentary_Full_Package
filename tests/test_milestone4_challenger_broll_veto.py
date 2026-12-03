"""
tests/test_milestone4_challenger_broll_veto.py
==============================================
Empirical Adversarial Test Harness for Milestone 4 of Forensic Files S13E01 ("Frozen Assets"):
- Adversarial Challenge 1: B-Roll Veto & Negative Keyword Ban (Dossier categories + 'lovers' token purge + 0% Stage 2 stock + 0 duplicate clips)
- Adversarial Challenge 2: Holding Duration & Motion Dynamics (Stage 3 hold >= 2.2s, Act 3 hold >= 3.8s)
- Adversarial Challenge 3: Visual Domain Harmonization (Tang 3 pHash pairwise distance > 0, alpha == 1.0, 11 science exhibits full-bleed 1920x1080, 0 PIL cards)
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import pytest

# Ensure application core is in sys.path
TESTS_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = TESTS_DIR.parent
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes" / "S13E01"
HO_SO_DIR = EPISODES_ROOT / "ho_so_tai_lieu"
COLD_OPEN_DIR = EPISODES_ROOT / "cold_open"
CHUNG_CU_DIR = EPISODES_ROOT / "chung_cu_phap_y"
DRAFT_DIR = WORKSPACE_ROOT / "CapCut_Drafts" / "Forensic_Files_S13E01_FrozenAssets_V4_Full16x9_20m10s"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.adapters.provenance_verifier_adapter import detect_synthetic_pil_card
from core.provenance_auditor import compute_phash_64, hamming_distance


BANNED_CATEGORY_TRIGGERS: Dict[str, List[str]] = {
    "FIREARMS": [
        "gun", "guns", "pistol", "handgun", "revolver", "rifle",
        "shotgun", "sniper", "bullet", "bullets", "cartridge"
    ],
    "BLADED_WEAPONS": [
        "knife", "knives", "stabbing", "dagger", "machete"
    ],
    "TRAFFIC_COLLISION": [
        "transport accident", "accident scene", "car crash", "car accident", "road accident"
    ],
    "CLINICAL_SURGICAL_PROCEDURES": [
        "operating room", "surgery", "surgical", "hospital poisoning"
    ],
}


def _get_s13e01_manifest_paths() -> List[Path]:
    """Gather all S13E01 manifest files in ho_so_tai_lieu/."""
    candidates = [
        HO_SO_DIR / "Medical_Detectives_-Forensic_Files-_in_HD_-_Season_13-_Episode_1_-_Frozen_Assets_slot_manifest.json",
        HO_SO_DIR / "ep1_s13e01_full_20m_manifest.json",
        HO_SO_DIR / "s13e01_v2_overlay_manifest.json",
        HO_SO_DIR / "footage_manifest.json",
    ]
    return [p for p in candidates if p.is_file()]


def _load_manifest_slots(manifest_path: Path) -> List[Dict[str, Any]]:
    """Parse JSON manifest slots safely."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("slots", data.get("manifest", []))
    return []


def test_adversarial_broll_banned_categories_veto():
    """
    Challenge 1A: Assert zero occurrences of banned categories from case_dossier.json
    (FIREARMS, SURGICAL_PROCEDURES, BLADED_WEAPONS, TRAFFIC_COLLISION) across all manifests and draft.
    """
    dossier_p = HO_SO_DIR / "case_dossier.json"
    assert dossier_p.is_file(), f"Missing dossier at {dossier_p}"
    dossier = json.loads(dossier_p.read_text(encoding="utf-8"))
    disallowed = dossier.get("disallowed_categories", [])
    assert len(disallowed) > 0, "Dossier must define disallowed_categories"

    # Scan manifests
    manifest_paths = _get_s13e01_manifest_paths()
    assert len(manifest_paths) >= 3, f"Expected >= 3 manifest files, found {len(manifest_paths)}"

    manifest_violations: List[str] = []
    for mp in manifest_paths:
        slots = _load_manifest_slots(mp)
        for s in slots:
            cls = s.get("classification", "")
            path = str(s.get("media_path", s.get("path", "")))
            if cls == "BROLL_VIDEO" or "/video_vu_an/" in path.lower().replace("\\", "/"):
                norm_label = os.path.basename(path).lower().replace("_", " ").replace("-", " ")
                for cat in disallowed:
                    triggers = BANNED_CATEGORY_TRIGGERS.get(cat, [])
                    for t in triggers:
                        if re.search(rf"\b{re.escape(t)}\b", norm_label):
                            manifest_violations.append(
                                f"{mp.name} slot {s.get('slot_id', s.get('slot'))}: banned '{t}' (cat: {cat}) in {path}"
                            )

    assert not manifest_violations, f"Found banned category hits in manifests: {manifest_violations}"

    # Scan draft Track 4
    dc_p = DRAFT_DIR / "draft_content.json"
    if dc_p.is_file():
        dc_data = json.loads(dc_p.read_text(encoding="utf-8"))
        tracks = dc_data.get("tracks", [])
        v_mats = {m["id"]: m for m in dc_data.get("materials", {}).get("videos", [])}
        draft_violations: List[str] = []
        if len(tracks) > 3:
            for s in tracks[3].get("segments", []):
                mat = v_mats.get(s.get("material_id", ""), {})
                path = str(mat.get("path", "")).replace("\\", "/")
                bname = os.path.basename(path).lower().replace("_", " ").replace("-", " ")
                for cat in disallowed:
                    triggers = BANNED_CATEGORY_TRIGGERS.get(cat, [])
                    for t in triggers:
                        if re.search(rf"\b{re.escape(t)}\b", bname):
                            draft_violations.append(f"Draft Track 4 segment: banned '{t}' (cat: {cat}) in {path}")
        assert not draft_violations, f"Found banned category hits in draft: {draft_violations}"


def test_adversarial_lovers_token_purged_everywhere():
    """
    Challenge 1B: Adversarially verify that the banned token 'lovers' does not appear anywhere
    in S13E01 manifests (including source_url, media_path, path, subject) or draft materials.
    """
    manifest_paths = _get_s13e01_manifest_paths()
    assert len(manifest_paths) > 0

    leaks: List[str] = []
    for mp in manifest_paths:
        raw_text = mp.read_text(encoding="utf-8")
        if "lovers" in raw_text.lower():
            # Pinpoint the exact slots and fields
            slots = _load_manifest_slots(mp)
            for s in slots:
                s_str = json.dumps(s)
                if "lovers" in s_str.lower():
                    slot_id = s.get("slot_id", s.get("slot"))
                    matching_fields = {k: v for k, v in s.items() if "lovers" in str(v).lower()}
                    leaks.append(f"{mp.name} (slot {slot_id}): {matching_fields}")

    # Check CapCut draft materials
    dc_p = DRAFT_DIR / "draft_content.json"
    if dc_p.is_file():
        dc_text = dc_p.read_text(encoding="utf-8")
        if "lovers" in dc_text.lower():
            leaks.append("CapCut draft_content.json contains 'lovers'")

    assert not leaks, (
        f"CRITICAL VETO: Found {len(leaks)} unpurged occurrences of banned token 'lovers':\n"
        + "\n".join(f"  - {x}" for x in leaks)
    )


def test_adversarial_stage2_zero_generic_stock():
    """
    Challenge 1C: Assert 0% generic stock B-roll in Stage 2 [00:00..02:30].
    """
    manifest_paths = _get_s13e01_manifest_paths()
    stock_leaks: List[str] = []

    for mp in manifest_paths:
        slots = _load_manifest_slots(mp)
        for s in slots:
            st = float(s.get("start_sec", s.get("start", 0.0)) or 0.0)
            cls = s.get("classification", "")
            path = str(s.get("media_path", s.get("path", ""))).replace("\\", "/")
            if st < 149.5:
                if "/video_vu_an/" in path.lower() or cls in ("BROLL_VIDEO", "BROLL_IMAGE"):
                    stock_leaks.append(
                        f"{mp.name} at {st:.2f}s: cls={cls}, path={os.path.basename(path)}"
                    )

    # Check draft Track 2 and Track 4
    dc_p = DRAFT_DIR / "draft_content.json"
    if dc_p.is_file():
        dc_data = json.loads(dc_p.read_text(encoding="utf-8"))
        tracks = dc_data.get("tracks", [])
        v_mats = {m["id"]: m for m in dc_data.get("materials", {}).get("videos", []) + dc_data.get("materials", {}).get("images", [])}
        for trk_idx in (1, 3):
            if trk_idx < len(tracks):
                for s in tracks[trk_idx].get("segments", []):
                    st = s["target_timerange"]["start"] / 1e6
                    mat = v_mats.get(s.get("material_id", ""), {})
                    path = str(mat.get("path", "")).replace("\\", "/")
                    if st < 149.5 and "/video_vu_an/" in path.lower():
                        stock_leaks.append(f"Draft Track {trk_idx} at {st:.2f}s: {os.path.basename(path)}")

    assert not stock_leaks, f"Generic stock leaked into Opening [00:00..02:30]: {stock_leaks}"


def test_adversarial_zero_intra_episode_duplicate_broll():
    """
    Challenge 1D: Assert 0 intra-episode duplicate B-roll clips across the entire episode.
    """
    dc_p = DRAFT_DIR / "draft_content.json"
    assert dc_p.is_file(), f"Missing draft at {dc_p}"
    dc_data = json.loads(dc_p.read_text(encoding="utf-8"))
    tracks = dc_data.get("tracks", [])
    v_mats = {m["id"]: m for m in dc_data.get("materials", {}).get("videos", [])}

    broll_counts: Counter[str] = Counter()
    if len(tracks) > 3:
        for s in tracks[3].get("segments", []):
            mat = v_mats.get(s.get("material_id", ""), {})
            path = str(mat.get("path", "")).replace("\\", "/")
            bname = os.path.basename(path)
            canon = bname.split("_loop_")[0]
            if canon:
                broll_counts[canon] += 1

    dups = {k: v for k, v in broll_counts.items() if v > 1}
    assert not dups, f"Detected duplicate B-roll clips in draft: {dups}"


def test_adversarial_broll_holding_durations():
    """
    Challenge 2: Assert Stage 3 holds >= 2.2s and Act 3 holds >= 3.8s.
    """
    dc_p = DRAFT_DIR / "draft_content.json"
    assert dc_p.is_file(), f"Missing draft at {dc_p}"
    dc_data = json.loads(dc_p.read_text(encoding="utf-8"))
    tracks = dc_data.get("tracks", [])
    v_mats = {m["id"]: m for m in dc_data.get("materials", {}).get("videos", [])}

    stage3_violations: List[str] = []
    act3_violations: List[str] = []

    if len(tracks) > 3:
        for s in tracks[3].get("segments", []):
            st = s["target_timerange"]["start"] / 1e6
            dur = s["target_timerange"]["duration"] / 1e6
            mat = v_mats.get(s.get("material_id", ""), {})
            bname = os.path.basename(str(mat.get("path", "")))
            if st >= 150.0 and dur < 2.18:
                stage3_violations.append(f"At {st:.2f}s: dur={dur:.2f}s < 2.2s ({bname})")
            if st >= 750.0 and dur < 3.78:
                act3_violations.append(f"At {st:.2f}s: dur={dur:.2f}s < 3.8s ({bname})")

    assert not stage3_violations, f"Stage 3 flash cuts detected (<2.2s): {stage3_violations}"
    assert not act3_violations, f"Act 3 micro cuts detected (<3.8s): {act3_violations}"


def test_adversarial_tang3_phash_pairwise_collisions():
    """
    Challenge 3A: Compute pairwise pHash distances across all 36 Tang 3 case photos;
    assert 0 exact collisions (pairwise distance > 0 for all distinct exhibits).
    """
    dc_p = DRAFT_DIR / "draft_content.json"
    assert dc_p.is_file(), f"Missing draft at {dc_p}"
    dc_data = json.loads(dc_p.read_text(encoding="utf-8"))
    tracks = dc_data.get("tracks", [])
    mats = dc_data.get("materials", {})
    all_mats = {m["id"]: m for m in mats.get("videos", []) + mats.get("images", [])}

    tang3_photos: Dict[str, Path] = {}
    if len(tracks) > 2:
        for s in tracks[2].get("segments", []):
            mat = all_mats.get(s.get("material_id", ""), {})
            p_str = mat.get("path", "")
            if p_str:
                p = Path(p_str)
                if p.is_file():
                    tang3_photos[p.name] = p

    assert len(tang3_photos) >= 36, f"Expected >= 36 Tang 3 photos, found {len(tang3_photos)}"

    phashes: Dict[str, str] = {}
    for name, path in tang3_photos.items():
        img = cv2.imread(str(path))
        assert img is not None, f"Failed to load image at {path}"
        ph = compute_phash_64(img)
        assert ph, f"Failed to compute pHash for {name}"
        phashes[name] = ph

    names = sorted(phashes.keys())
    collisions: List[Tuple[str, str]] = []
    min_dist = 64
    closest_pair = None

    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            dist = hamming_distance(phashes[names[i]], phashes[names[j]])
            if dist < min_dist:
                min_dist = dist
                closest_pair = (names[i], names[j])
            if dist == 0:
                collisions.append((names[i], names[j]))

    assert not collisions, f"Exact pHash collisions detected on Tang 3: {collisions}"
    assert min_dist > 0, f"Minimum pairwise distance is 0 between {closest_pair}"


def test_adversarial_brightness_and_alpha_integrity():
    """
    Challenge 3B: Verify 100% original brightness and alpha == 1.0 (zero sleep_graded or dimming overlays).
    """
    dc_p = DRAFT_DIR / "draft_content.json"
    assert dc_p.is_file(), f"Missing draft at {dc_p}"
    dc_data = json.loads(dc_p.read_text(encoding="utf-8"))
    tracks = dc_data.get("tracks", [])
    mats = dc_data.get("materials", {})
    all_mats = {m["id"]: m for m in mats.get("videos", []) + mats.get("images", [])}

    non_unity_alpha: List[str] = []
    sleep_graded_hits: List[str] = []

    for trk_idx in range(1, len(tracks)):
        for s in tracks[trk_idx].get("segments", []):
            alpha = float(s.get("clip", {}).get("alpha", 1.0))
            if abs(alpha - 1.0) > 1e-4:
                non_unity_alpha.append(f"Track {trk_idx} segment alpha={alpha}")
            mat = all_mats.get(s.get("material_id", ""), {})
            mpath = str(mat.get("path", "")).lower()
            if "sleep_graded" in mpath:
                sleep_graded_hits.append(f"Track {trk_idx}: {mpath}")

    assert not non_unity_alpha, f"Detected non-unity alpha in draft segments: {non_unity_alpha}"
    assert not sleep_graded_hits, f"Detected sleep_graded assets: {sleep_graded_hits}"

    # Sample and verify physical frames from Tang 2, Tang 3, and Tang 4
    for trk_idx, trk_name in [(1, "Tang 2 (Track V2)"), (2, "Tang 3 (Track V3)"), (3, "Tang 4 (Track V4)")]:
        if trk_idx < len(tracks):
            sampled = 0
            for s in tracks[trk_idx].get("segments", [])[:10]:
                mat = all_mats.get(s.get("material_id", ""), {})
                p = mat.get("path", "")
                assert p, f"Segment in {trk_name} has empty material path"
                assert os.path.isfile(p), f"Material file in {trk_name} does not exist on disk: {p}"
                if p.lower().endswith((".mp4", ".mov", ".mkv", ".avi")):
                    cap = cv2.VideoCapture(p)
                    ret, frame = cap.read()
                    cap.release()
                    assert ret, f"Failed to decode frame from {p}"
                    mean_luma = float(frame.mean())
                else:
                    img = cv2.imread(p)
                    assert img is not None, f"Failed to decode image from {p}"
                    mean_luma = float(img.mean())
                assert mean_luma > 15.0, f"Extremely dark/black frame in {trk_name}: {p} (luma={mean_luma})"
                sampled += 1
            assert sampled >= 5, f"Insufficient sampled frames from {trk_name}: {sampled}"


def test_adversarial_specialized_science_mapping_and_exhibits():
    """
    Challenge 3C: Assert all 11 exhibits in chung_cu_phap_y/ correspond to valid files,
    are 1920x1080 16:9 full-bleed, and have 0 PIL synthetic cards.
    """
    assert CHUNG_CU_DIR.is_dir(), f"Missing directory: {CHUNG_CU_DIR}"
    exhibit_files = sorted(list(CHUNG_CU_DIR.glob("*.jpg")) + list(CHUNG_CU_DIR.glob("*.png")))
    assert len(exhibit_files) == 11, f"Expected exactly 11 exhibits, found {len(exhibit_files)}"

    synthetic_cards: List[str] = []
    geometry_errors: List[str] = []

    for f in exhibit_files:
        assert f.is_file(), f"Exhibit path is not a file: {f}"
        img = cv2.imread(str(f))
        assert img is not None, f"Failed to decode image: {f}"

        h, w = img.shape[:2]
        if (w, h) != (1920, 1080):
            geometry_errors.append(f"{f.name}: shape ({w}x{h}) != (1920x1080)")

        # Verify 0% PIL synthetic card
        res = detect_synthetic_pil_card(str(f))
        is_card = res.get("is_synthetic_card", False) if isinstance(res, dict) else bool(res)
        if is_card:
            synthetic_cards.append(f"{f.name}: detected as synthetic PIL card ({res})")

    assert not geometry_errors, f"Exhibits with invalid dimensions: {geometry_errors}"
    assert not synthetic_cards, f"Exhibits detected as synthetic PIL cards: {synthetic_cards}"
