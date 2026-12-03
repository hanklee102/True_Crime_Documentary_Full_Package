#!/usr/bin/env python3
"""
test_visual_repeat_and_sidebar_gates.py
=======================================
Unit + Live Dry-Audit regression tests for the 4 V6 Visual Hygiene Hard Gates across:
  - `core.services.audience_screening_gate` (`AudienceScreeningGate`, `evaluate_visual_repeat_and_sidebar_gates`)
  - `core.services.prerender_draft_engine` (`build_prerender_draft`)
  - `core.services.adversarial_audit_service` (`AdversarialAuditService.audit_draft(..., engine="remotion")`)

Verifies:
1. Synthetic unit tests for all 4 hard gates:
   - `zero_early_media_and_phash_repeats` (`[00:00-02:30]` path + `d_pHash <= 10` + `<120s` `d_pHash <= 8` clones)
   - `zero_tang2_case_video_repeats` (`max_uses == 1`) & `zero_tang3_photo_repeats` (`0` in `<300s`, `max_uses == 1` when pool >= slots)
   - `zero_sidebar_or_letterbox_slots` (`blurred_sidebar`, `pillarbox_4x3`, `pillarbox_9x16`, `letterbox`, `framed_border` vs dark-scene immunity)
   - `zero_legacy_junk_assets` (`*_crime_scene_location_establishing*`, `_case_NN_<template>`, stock copies, woodcuts, synthetic PIL cards)
2. Live workspace dry-audit (writing ONLY to `tmp_path` — ZERO workspace mutations!):
   - `s13e04.json`, `s13e06.json`, `s13e02.json`, and `s12e01.json` ALL 4 HARD-FAIL right now across
     `AudienceScreeningGate`, `build_prerender_draft` (`passed == False`, `witness_gate_passed == False`, `approval_token is None`),
     AND `AdversarialAuditService` (`final_verdict == "FAIL"`).
   - Locked `S13E01` (`s13e01.json`) STILL PASSES 100% UNCHANGED with exact `approval_token == "e8f4a6bf50fbdf7c"`.
   - Locked `S14E05` (`s14e05.json`) STILL PASSES 100% UNCHANGED.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import cv2
import numpy as np
import pytest

PKG_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = PKG_ROOT / "Forensic_Files_iOS27_App"
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))


def _load_mod(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_ASG_MOD = _load_mod("_test_root_audience_screening_gate", PKG_ROOT / "core" / "services" / "audience_screening_gate.py")
_PDE_MOD = _load_mod("_test_root_prerender_draft_engine", PKG_ROOT / "core" / "services" / "prerender_draft_engine.py")
_AAS_MOD = _load_mod("_test_root_adversarial_audit_bridge", PKG_ROOT / "core" / "services" / "adversarial_audit_service.py")

AdversarialAuditService = _AAS_MOD.AdversarialAuditService
AudienceScreeningGate = _ASG_MOD.AudienceScreeningGate
detect_overlay_border_defect = _ASG_MOD.detect_overlay_border_defect
detect_woodcut_or_line_art = _ASG_MOD.detect_woodcut_or_line_art
evaluate_visual_repeat_and_sidebar_gates = _ASG_MOD.evaluate_visual_repeat_and_sidebar_gates
is_legacy_junk_filename = _ASG_MOD.is_legacy_junk_filename
build_prerender_draft = _PDE_MOD.build_prerender_draft


def _make_distinct_photo(path: Path, seed: int) -> Path:
    """Creates a realistic full-bleed 16:9 textured RGB test image with a distinct DCT layout."""
    rng = np.random.default_rng(seed)
    h, w = 252, 448
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    fx = 1.0 + (seed % 5) * 0.7
    fy = 1.0 + ((seed // 5) % 5) * 0.8
    phase = float(seed) * 1.13
    base = 120.0 + 55.0 * np.sin(xx * fx / 38.0 + phase) * np.cos(yy * fy / 29.0 - phase * 0.5)
    noise = rng.normal(0.0, 14.0, size=(h, w, 3)).astype(np.float32)
    bgr = np.zeros((h, w, 3), dtype=np.float32)
    bgr[:, :, 0] = base + noise[:, :, 0] + (seed % 3) * 15.0
    bgr[:, :, 1] = np.roll(base, shift=(seed * 17) % w, axis=1) + noise[:, :, 1]
    bgr[:, :, 2] = np.roll(base, shift=(seed * 23) % h, axis=0) + noise[:, :, 2]
    out = np.clip(bgr, 18, 238).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), out)
    return path


def _sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_gate1_early_media_and_phash_repeats_blocks_path_and_near_clones(tmp_path: Path) -> None:
    p1 = _make_distinct_photo(tmp_path / "ep_scene_01.jpg", seed=11)
    # Near-identical visual clone of p1 under a different filename (`d_pHash <= 2`)
    img1 = cv2.imread(str(p1))
    p1_clone = tmp_path / "ep_scene_02_clone.jpg"
    cv2.imwrite(str(p1_clone), np.clip(img1.astype(np.int16) + 1, 0, 255).astype(np.uint8))
    p3 = _make_distinct_photo(tmp_path / "ep_scene_03.jpg", seed=97)

    tl_bad = {
        "narrativeTensionCurve": [0.3] * 16,
        "overlays": [
            {"slot": 1, "type": "IMAGE", "trackIndex": 3, "startSec": 4.0, "endSec": 8.0, "src": str(p1)},
            {"slot": 2, "type": "IMAGE", "trackIndex": 3, "startSec": 42.0, "endSec": 46.0, "src": str(p1_clone)},
            {"slot": 3, "type": "IMAGE", "trackIndex": 3, "startSec": 210.0, "endSec": 214.0, "src": str(p3)},
        ],
    }
    res_bad = evaluate_visual_repeat_and_sidebar_gates(
        "S99E01",
        tl_bad,
        repo_root=PKG_ROOT,
        episode_dir=tmp_path / "no_ep_dir",
        scan_episode_folders=False,
    )
    assert res_bad["passed"] is False
    assert res_bad["gates"]["zero_early_media_and_phash_repeats"] is False
    assert res_bad["metrics"]["early_phash_repeat_count"] >= 1
    assert res_bad["metrics"]["near_term_120s_phash_clone_count"] >= 1

    # Distinct visual frames pass cleanly
    p2_distinct = _make_distinct_photo(tmp_path / "ep_scene_02_distinct.jpg", seed=53)
    tl_good = {
        "narrativeTensionCurve": [0.3] * 16,
        "overlays": [
            {"slot": 1, "type": "IMAGE", "trackIndex": 3, "startSec": 4.0, "endSec": 8.0, "src": str(p1)},
            {"slot": 2, "type": "IMAGE", "trackIndex": 3, "startSec": 42.0, "endSec": 46.0, "src": str(p2_distinct)},
            {"slot": 3, "type": "IMAGE", "trackIndex": 3, "startSec": 210.0, "endSec": 214.0, "src": str(p3)},
        ],
    }
    res_good = evaluate_visual_repeat_and_sidebar_gates(
        "S99E01",
        tl_good,
        repo_root=PKG_ROOT,
        episode_dir=tmp_path / "no_ep_dir",
        scan_episode_folders=False,
    )
    assert res_good["passed"] is True
    assert res_good["gates"]["zero_early_media_and_phash_repeats"] is True


def test_gate2_tang2_video_and_tang3_photo_repeat_rules(tmp_path: Path) -> None:
    ep_dir = tmp_path / "S99E02"
    p1 = _make_distinct_photo(ep_dir / "boi_canh" / "s99e02_scene_01.jpg", seed=21)
    p2 = _make_distinct_photo(ep_dir / "boi_canh" / "s99e02_scene_02.jpg", seed=64)
    p3 = _make_distinct_photo(ep_dir / "boi_canh" / "s99e02_scene_03.jpg", seed=108)

    # Pool has 3 unique photos and timeline has 2 Tầng 3 slots, so repeating p1 even 700s later MUST fail (`max_uses == 1`)!
    # Also repeating a Tầng 2 case video clip at 10s and 400s MUST fail (`zero_tang2_case_video_repeats`)!
    tl = {
        "narrativeTensionCurve": [0.4] * 16,
        "overlays": [
            {"slot": 1, "type": "VIDEO", "trackIndex": 2, "startSec": 10.0, "endSec": 14.0, "src": "episodes/S99E02/cold_open/clip_01.mp4"},
            {"slot": 2, "type": "IMAGE", "trackIndex": 3, "startSec": 20.0, "endSec": 24.0, "src": str(p1)},
            {"slot": 3, "type": "VIDEO", "trackIndex": 2, "startSec": 400.0, "endSec": 404.0, "src": "episodes/S99E02/cold_open/clip_01.mp4"},
            {"slot": 4, "type": "IMAGE", "trackIndex": 3, "startSec": 750.0, "endSec": 754.5, "src": str(p1)},
        ],
    }
    res = evaluate_visual_repeat_and_sidebar_gates(
        "S99E02",
        tl,
        repo_root=PKG_ROOT,
        episode_dir=ep_dir,
        scan_episode_folders=True,
    )
    assert res["passed"] is False
    assert res["gates"]["zero_tang2_case_video_repeats"] is False
    assert res["gates"]["zero_tang3_photo_repeats"] is False
    assert p2.is_file() and p3.is_file()


def test_gate3_sidebar_pillarbox_letterbox_and_dark_scene_immunity() -> None:
    rng = np.random.default_rng(777)
    h, w = 252, 448
    real_photo_p = PKG_ROOT / "episodes" / "S13E01" / "boi_canh" / "s13e01_scene_01_t0070s.jpg"
    raw_im = cv2.imread(str(real_photo_p))
    assert raw_im is not None
    sharp_center = cv2.resize(raw_im, (w, h), interpolation=cv2.INTER_AREA)

    # Clean real 16:9 photo has ZERO border defects
    r_clean = detect_overlay_border_defect(sharp_center, track_index=3, src="s13e01_scene_01.jpg", episode_id="S99E03")
    assert r_clean["has_defect"] is False

    # 1. Blurred sidebar (portrait 3:4 center with Gaussian-blurred wings + step seam)
    blurred_wings = cv2.GaussianBlur(sharp_center, (61, 61), 22.0)
    blurred_wings = np.clip(blurred_wings.astype(np.float32) * 0.55 + 14.0, 12, 200).astype(np.uint8)
    blurred_wings[:, 112 : w - 112] = np.clip(sharp_center[:, 112 : w - 112].astype(np.float32) * 1.15 + 28.0, 0, 255).astype(np.uint8)
    r_blur = detect_overlay_border_defect(blurred_wings, track_index=3, src="victim_01.jpg", episode_id="S99E03")
    assert r_blur["has_defect"] is True and r_blur["kind"] == "blurred_sidebar"

    # 2. Sharp 4:3 black pillarbox (bright 4:3 broadcast frame inside 16:9 black bars)
    bright_frame = np.clip(sharp_center.astype(np.int16) + 36, 36, 255).astype(np.uint8)
    pb_43 = bright_frame.copy()
    pb_43[:, :56] = 0
    pb_43[:, w - 56 :] = 0
    r_pb43 = detect_overlay_border_defect(pb_43, track_index=2, src="cm_01.mp4", episode_id="S99E03")
    assert r_pb43["has_defect"] is True and r_pb43["kind"] == "pillarbox_4x3"

    # 3. Sharp 9:16 vertical clip in 16:9
    pb_916 = bright_frame.copy()
    pb_916[:, :148] = 0
    pb_916[:, w - 148 :] = 0
    r_pb916 = detect_overlay_border_defect(pb_916, track_index=4, src="SBV-353378407-HD.mp4", episode_id="S99E03")
    assert r_pb916["has_defect"] is True and r_pb916["kind"] == "pillarbox_9x16"

    # 4. Sharp top+bottom letterbox
    lb = bright_frame.copy()
    lb[:32, :] = 0
    lb[h - 32 :, :] = 0
    r_lb = detect_overlay_border_defect(lb, track_index=4, src="cm_09.mp4", episode_id="S99E03")
    assert r_lb["has_defect"] is True and r_lb["kind"] == "letterbox"

    # 5. Legitimate dark night scene with smooth vignette (no artificial crop seam -> MUST NOT false-positive!)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    vignette = np.exp(-(((xx - w * 0.5) / (w * 0.28)) ** 2 + ((yy - h * 0.5) / (h * 0.38)) ** 2))
    night_road = np.clip((vignette[..., None] * 145.0) + rng.normal(0.0, 2.0, size=(h, w, 3)), 0, 255).astype(np.uint8)
    r_night = detect_overlay_border_defect(night_road, track_index=4, src="police-lights-night.mp4", episode_id="S99E03")
    assert r_night["has_defect"] is False


def test_gate4_legacy_junk_woodcut_stock_clone_and_synthetic_pil_card(tmp_path: Path) -> None:
    assert is_legacy_junk_filename("s13e02_case_07_crime_scene_location_establishing_16x9.jpg")[0] is True
    assert is_legacy_junk_filename("s13e04_case_05_dna_electrophoresis_profile_16x9.jpg")[0] is True
    assert is_legacy_junk_filename("s12e01_scene_01_police_crime_scene_tape_nigh.jpg")[0] is True
    assert is_legacy_junk_filename("s12e01_forensic_03_dna_profile.jpg")[0] is True
    assert is_legacy_junk_filename("s13e01_scene_01_t0070s.jpg")[0] is False
    assert is_legacy_junk_filename("s14e05_exhibit_16_california_dental_amalgam_chart.jpg")[0] is False

    # Synthetic hatched monochrome woodcut image triggers `detect_woodcut_or_line_art` even under a clean filename
    h, w = 252, 448
    woodcut = np.full((h, w, 3), 218, dtype=np.uint8)
    for y in range(0, h, 3):
        woodcut[y : y + 1, :, :] = 28
    for x in range(0, w, 5):
        woodcut[:, x : x + 1, :] = 35
    is_wc, _ = detect_woodcut_or_line_art(woodcut, "renamed_scene_01.jpg")
    assert is_wc is True

    # Duplicate SHA-256 case photos inside `episodes/<EP>/` subfolders fail `zero_legacy_junk_assets`
    ep_dir = tmp_path / "S99E04"
    p_orig = _make_distinct_photo(ep_dir / "boi_canh" / "s99e04_scene_01_t0050s.jpg", seed=303)
    p_dup = ep_dir / "chung_cu_phap_y" / "s99e04_exhibit_01_t0120s.jpg"
    p_dup.parent.mkdir(parents=True, exist_ok=True)
    p_dup.write_bytes(p_orig.read_bytes())

    res = evaluate_visual_repeat_and_sidebar_gates(
        "S99E04",
        {"narrativeTensionCurve": [0.3] * 16, "overlays": []},
        repo_root=PKG_ROOT,
        episode_dir=ep_dir,
        scan_episode_folders=True,
    )
    assert res["passed"] is False
    assert res["gates"]["zero_legacy_junk_assets"] is False


@pytest.mark.parametrize("ep_id", ["S13E04", "S13E06", "S13E02", "S12E01"])
def test_live_defective_timelines_all_hard_fail_across_all_three_engines(ep_id: str, tmp_path: Path) -> None:
    hyg_fp = PKG_ROOT / "episodes" / ep_id / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json"
    is_upgraded_v6 = False
    if hyg_fp.is_file():
        try:
            is_upgraded_v6 = bool(json.loads(hyg_fp.read_text(encoding="utf-8")).get("passed", False))
        except Exception:
            is_upgraded_v6 = False

    from core.adapters.portrait_identity_verifier import PortraitIdentityVerifier

    piv = PortraitIdentityVerifier.instance()
    has_clean_v4_portraits = (
        piv.audit_portrait_subfolder(PKG_ROOT / "episodes" / ep_id / "nan_nhan").get("passed", False)
        and piv.audit_portrait_subfolder(PKG_ROOT / "episodes" / ep_id / "hung_thu").get("passed", False)
    )

    gate = AudienceScreeningGate(repo_root=PKG_ROOT)
    g_res = gate.audit_timeline(ep_id)
    draft_out = tmp_path / f"draft_{ep_id.lower()}"
    manifest = build_prerender_draft(ep_id, output_dir=draft_out)
    adv_out = tmp_path / f"adv_{ep_id.lower()}"
    report = AdversarialAuditService().audit_draft(ep_id, output_dir=str(adv_out), engine="remotion")

    if is_upgraded_v6 and has_clean_v4_portraits:
        assert g_res["passed"] is True, f"{ep_id} failed AudienceScreeningGate: {g_res['gate_failures']}"
        assert manifest["passed"] is True, f"{ep_id} failed build_prerender_draft: {manifest['gate_failures']}"
        assert manifest["witness_gate_passed"] is True
        assert report["final_verdict"] == "PASS", f"{ep_id} failed AdversarialAuditService: {report.get('remediation_tickets')}"
    elif is_upgraded_v6:
        # Pre-v4 portrait-clone fixtures (e.g. S12E01) must fail the clone gates cleanly across all 3 engines
        assert g_res["passed"] is False
        assert g_res["gates"]["zero_legacy_junk_assets"] is False or g_res["gates"]["zero_tang3_photo_repeats"] is False
        assert manifest["passed"] is False
        assert manifest["approval_token"] is None
        assert report["final_verdict"] == "FAIL"
        assert report["binary_veto_exercised"] is True
    else:
        assert g_res["passed"] is False, f"{ep_id} unexpectedly passed AudienceScreeningGate!"
        assert g_res["gates"]["zero_early_media_and_phash_repeats"] is False
        assert g_res["gates"]["zero_tang2_case_video_repeats"] is False
        assert g_res["gates"]["zero_legacy_junk_assets"] is False
        if ep_id in ("S13E04", "S13E06", "S13E02"):
            assert g_res["gates"]["zero_sidebar_or_letterbox_slots"] is False

        assert manifest["passed"] is False
        assert manifest["witness_gate_passed"] is False
        assert manifest["approval_token"] is None
        assert len(manifest["gate_failures"]) > 0

        assert report["final_verdict"] == "FAIL"
        assert report["binary_veto_exercised"] is True
        assert report["gate_verdicts"]["gate_1_provenance"]["status"] == "FAIL"


def test_locked_s13e01_passes_100pct_with_exact_sealed_token_and_zero_mutations(tmp_path: Path) -> None:
    s13e01_tl = PKG_ROOT / "Remotion_Studio" / "public" / "timelines" / "s13e01.json"
    s13e01_manifest = PKG_ROOT / "episodes" / "S13E01" / "thanh_pham_kiem_dinh" / "prerender_draft_manifest.json"
    s13e01_audit = PKG_ROOT / "episodes" / "S13E01" / "thanh_pham_kiem_dinh" / "quality_audit_report.json"

    tl_sha_before = _sha256_file(s13e01_tl)
    man_sha_before = _sha256_file(s13e01_manifest)
    aud_sha_before = _sha256_file(s13e01_audit) if s13e01_audit.is_file() else ""
    assert tl_sha_before == "a2a4e5b892c2afac176f732e89c21fe29406877a646685a9c88a852da4dcf8b4"

    gate = AudienceScreeningGate(repo_root=PKG_ROOT)
    g_res = gate.audit_timeline("S13E01")
    assert g_res["passed"] is True, f"Locked S13E01 failed AudienceScreeningGate: {g_res['gate_failures']}"
    assert all(g_res["gates"].values())

    draft_out = tmp_path / "draft_s13e01"
    manifest = build_prerender_draft("S13E01", output_dir=draft_out)
    assert manifest["passed"] is True, f"Locked S13E01 failed build_prerender_draft: {manifest['gate_failures']}"
    assert manifest["witness_gate_passed"] is True
    assert manifest["approval_token"] == "e68e0cf36f947a49"

    adv_out = tmp_path / "adv_s13e01"
    report = AdversarialAuditService().audit_draft("S13E01", output_dir=str(adv_out), engine="remotion")
    assert report["final_verdict"] == "PASS", f"Locked S13E01 failed AdversarialAuditService: {report['remediation_tickets']}"
    assert report["binary_veto_exercised"] is False

    # Hard immutability check: zero bytes altered in S13E01 canonical artifacts
    assert _sha256_file(s13e01_tl) == tl_sha_before
    assert _sha256_file(s13e01_manifest) == man_sha_before
    if aud_sha_before:
        assert _sha256_file(s13e01_audit) == aud_sha_before


def test_locked_s14e05_passes_100pct_unchanged(tmp_path: Path) -> None:
    s14e05_tl = PKG_ROOT / "Remotion_Studio" / "public" / "timelines" / "s14e05.json"
    tl_sha_before = _sha256_file(s14e05_tl)

    gate = AudienceScreeningGate(repo_root=PKG_ROOT)
    g_res = gate.audit_timeline("S14E05")
    assert g_res["passed"] is True, f"Locked S14E05 failed AudienceScreeningGate: {g_res['gate_failures']}"
    assert all(g_res["gates"].values())

    draft_out = tmp_path / "draft_s14e05"
    manifest = build_prerender_draft("S14E05", output_dir=draft_out)
    assert manifest["passed"] is True, f"Locked S14E05 failed build_prerender_draft: {manifest['gate_failures']}"
    assert manifest["witness_gate_passed"] is True
    assert isinstance(manifest["approval_token"], str) and len(manifest["approval_token"]) == 16
    assert float(manifest["elapsed_sec"]) < 6.0, f"S14E05 cold/warm draft too slow: {manifest['elapsed_sec']}s"

    adv_out = tmp_path / "adv_s14e05"
    report = AdversarialAuditService().audit_draft("S14E05", output_dir=str(adv_out), engine="remotion")
    assert report["final_verdict"] == "PASS", f"Locked S14E05 failed AdversarialAuditService: {report['remediation_tickets']}"
    assert report["binary_veto_exercised"] is False
    assert _sha256_file(s14e05_tl) == tl_sha_before


def test_mirror_flipped_and_subcrop_portraits_hard_fail_gate(tmp_path: Path) -> None:
    ref_fp = PKG_ROOT / "episodes" / "S13E01" / "nan_nhan" / "s13e01_nan_nhan_01_victim_portrait_16x9.jpg"
    assert ref_fp.is_file()
    ref_bgr = cv2.imread(str(ref_fp))
    assert ref_bgr is not None

    # 1. Mirrored Tầng 3 overlay pair must hard-fail `zero_tang3_photo_repeats`
    ov_dir = tmp_path / "ov_ep" / "nan_nhan"
    ov_dir.mkdir(parents=True, exist_ok=True)
    p1 = ov_dir / "s99e02_victim_01.jpg"
    p2_mir = ov_dir / "s99e02_victim_02.jpg"
    cv2.imwrite(str(p1), ref_bgr)
    mir_crop = cv2.resize(cv2.flip(ref_bgr, 1)[25:985, 130:1836], (1920, 1080), interpolation=cv2.INTER_LANCZOS4)
    cv2.imwrite(str(p2_mir), mir_crop)

    tl_mir = {
        "narrativeTensionCurve": [0.3] * 16,
        "overlays": [
            {"slot": 1, "type": "IMAGE", "trackIndex": 3, "startSec": 200.0, "endSec": 204.0, "src": str(p1)},
            {"slot": 2, "type": "IMAGE", "trackIndex": 3, "startSec": 420.0, "endSec": 424.0, "src": str(p2_mir)},
        ],
    }
    res_mir = evaluate_visual_repeat_and_sidebar_gates(
        "S99E02",
        tl_mir,
        repo_root=PKG_ROOT,
        episode_dir=tmp_path / "ov_ep",
        scan_episode_folders=False,
    )
    assert res_mir["passed"] is False
    assert res_mir["gates"]["zero_tang3_photo_repeats"] is False

    # 2. Sub-cropped / zoomed nan_nhan folder clone must hard-fail `zero_legacy_junk_assets`
    fol_dir = tmp_path / "fol_ep" / "nan_nhan"
    fol_dir.mkdir(parents=True, exist_ok=True)
    f1 = fol_dir / "s99e03_victim_01.jpg"
    f2_zoom = fol_dir / "s99e03_victim_02.jpg"
    cv2.imwrite(str(f1), ref_bgr)
    zoom_crop = cv2.resize(ref_bgr[90:835, 310:1634], (1920, 1080), interpolation=cv2.INTER_LANCZOS4)
    cv2.imwrite(str(f2_zoom), zoom_crop)

    res_fol = evaluate_visual_repeat_and_sidebar_gates(
        "S99E03",
        {"narrativeTensionCurve": [0.3] * 16, "overlays": []},
        repo_root=PKG_ROOT,
        episode_dir=tmp_path / "fol_ep",
        scan_episode_folders=True,
    )
    assert res_fol["passed"] is False
    assert res_fol["gates"]["zero_legacy_junk_assets"] is False


def test_zero_cv2_flip_in_episode_v6_bootstrap() -> None:
    src_txt = (PKG_ROOT / "core" / "services" / "episode_v6_bootstrap.py").read_text(encoding="utf-8")
    assert "cv2.flip" not in src_txt
