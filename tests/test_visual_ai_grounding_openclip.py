"""
tests/test_visual_ai_grounding_openclip.py
==========================================
Unit + real RTX 2060 CUDA GPU integration tests for V6 Visual AI & Cinematography:
1. `core/services/openclip_visual_matcher.py` (`v1.1.0` 730-video index, colorimetry + Farneback optical flow,
   `<1s` warm cache, zero-repeat `max_uses == 1` optimizer, ultra-dark luma veto, Top-6 `openclip_slot_alternatives.json`).
2. `core/services/forensic_evidence_grounder.py` (`GroundingDINO` + `SAM2` mask refinement, `YuNet` portrait
   face priority, `0` callouts over human faces, and Gate-5 camera math).
3. `core/services/depth_parallax_grounder.py` (`Depth-Anything-V2-Small-hf` lossless `960x540` RGBA mattes,
   3-class optical taxonomy, rigid `Alpha == 255` `YuNet` face core, zero-slip `reticlePlane`, `<0.3s` warm cache).
4. `core/services/chromatic_continuity_harmonizer.py` (W3C `3x3` color matrix `colorGrade` at locked
   `brightness == 1.0` & `opacity == 1.0`, `0` `sleep_graded`, and empirical CCT/saturation shock reduction).
5. `scripts/build_visual_ai_enhancements.py` (`visual_ai_grounding.json` `v2.0.0` + idempotent `--apply-to-timeline`).
"""

from __future__ import annotations

from collections import Counter
import copy
import importlib.util
import json
from pathlib import Path
import re
import sys
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw
import pytest
import torch

PKG_ROOT = Path(__file__).resolve().parents[1]


def _load_root_module(rel_path: str, qual_name: str):
    """Dual-`core/` safe loader so `Forensic_Files_iOS27_App/core` never shadows `<repo>/core`."""
    fp = (PKG_ROOT / rel_path).resolve()
    existing = sys.modules.get(qual_name)
    if existing is not None and Path(getattr(existing, "__file__", "")).resolve() == fp:
        return existing
    spec = importlib.util.spec_from_file_location(qual_name, str(fp))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[qual_name] = mod
    spec.loader.exec_module(mod)
    return mod


openclip_mod = _load_root_module("core/services/openclip_visual_matcher.py", "core.services.openclip_visual_matcher")
grounder_mod = _load_root_module("core/services/forensic_evidence_grounder.py", "core.services.forensic_evidence_grounder")
depth_mod = _load_root_module("core/services/depth_parallax_grounder.py", "core.services.depth_parallax_grounder")
chroma_mod = _load_root_module(
    "core/services/chromatic_continuity_harmonizer.py", "core.services.chromatic_continuity_harmonizer"
)
cli_mod = _load_root_module("scripts/build_visual_ai_enhancements.py", "scripts.build_visual_ai_enhancements")


@pytest.fixture(scope="module")
def shared_matcher():
    matcher = openclip_mod.OpenCLIPVisualMatcher(pkg_root=PKG_ROOT, require_cuda=True)
    matcher.build_or_update_index(force_rebuild=False)
    return matcher


@pytest.fixture(scope="module")
def shared_grounder(shared_matcher):
    return grounder_mod.ForensicEvidenceGrounder(
        pkg_root=PKG_ROOT,
        require_cuda=True,
        openclip_matcher=shared_matcher,
    )


def test_cuda_gpu_and_cpu_thread_guardrails():
    assert torch.cuda.is_available() is True, "CUDA GPU must remain active in .venv!"
    assert torch.get_num_threads() <= 2
    assert cv2.getNumThreads() <= 2
    x = torch.randn(16, 16, device="cuda", dtype=torch.float16)
    y = x @ x.T
    assert y.shape == (16, 16)
    assert y.is_cuda


def test_openclip_v1_1_730_video_index_and_subsecond_incremental_cache(shared_matcher):
    assert shared_matcher.index_npz_path.is_file()
    assert shared_matcher.index_meta_path.is_file()
    assert shared_matcher.SCHEMA_VERSION == "1.1.0"
    assert len(shared_matcher.entries) >= 720

    meta_doc = json.loads(shared_matcher.index_meta_path.read_text(encoding="utf-8"))
    assert meta_doc["schema_version"] == "1.1.0"

    n_vids = len(shared_matcher.entries)
    assert shared_matcher.frame_embeddings.shape == (n_vids, 3, 512)
    assert shared_matcher.frame_embeddings.dtype == np.float16
    assert shared_matcher.clip_embeddings.shape == (n_vids, 512)

    norms = np.linalg.norm(shared_matcher.clip_embeddings, axis=1)
    assert np.allclose(norms, 1.0, atol=2e-3)

    for ent in shared_matcher.entries[:30]:
        assert ent.get("rel_path")
        assert int(ent.get("size", 0)) > 0
        assert int(ent.get("mtime_ns", 0)) > 0
        assert len(str(ent.get("phash_hex", ""))) == 16
        assert 2000.0 <= float(ent["cct_k"]) <= 12000.0
        assert 0.0 <= float(ent["mean_luma"]) <= 255.0
        assert 0.0 <= float(ent["mean_sat"]) <= 1.0
        assert float(ent["motion_flow_px_s"]) >= 0.0
        assert isinstance(ent["is_cannibalized"], bool)

    # Measure warm incremental update (<1.0s requirement)
    warm = openclip_mod.OpenCLIPVisualMatcher(pkg_root=PKG_ROOT, require_cuda=True)
    t0 = time.perf_counter()
    stats = warm.build_or_update_index(force_rebuild=False)
    elapsed = time.perf_counter() - t0
    assert stats["newly_encoded"] == 0
    assert stats["color_motion_enriched"] == 0
    assert stats["reused_from_cache"] == n_vids
    assert elapsed < 1.0, f"Incremental cache reload took {elapsed:.3f}s (>= 1.0s)!"


def test_openclip_win32_npz_handle_closed_during_incremental_update(tmp_path):
    """Regression test for #97: `np.load` must close its ZipFile handle so `os.replace` never hits WinError 5."""
    sample_vids = [PKG_ROOT / shared_ent["rel_path"] for shared_ent in openclip_mod.collect_canonical_broll_videos(PKG_ROOT)[:2]] if False else openclip_mod.collect_canonical_broll_videos(PKG_ROOT, include_timeline_refs=False)[:2]
    idx_dir = tmp_path / "visual_index_win32_test"
    m1 = openclip_mod.OpenCLIPVisualMatcher(pkg_root=PKG_ROOT, index_dir=idx_dir, require_cuda=True)
    s1 = m1.build_or_update_index(video_files=sample_vids[:1], force_rebuild=True)
    assert s1["newly_encoded"] == 1
    assert (idx_dir / "openclip_broll_index.npz").is_file()

    # Second call reads existing `.npz` AND overwrites it (`len(final_entries) != len(cached_entries)`)
    m2 = openclip_mod.OpenCLIPVisualMatcher(pkg_root=PKG_ROOT, index_dir=idx_dir, require_cuda=True)
    s2 = m2.build_or_update_index(video_files=sample_vids[:2], force_rebuild=False)
    assert s2["reused_from_cache"] == 1
    assert s2["newly_encoded"] == 1
    assert len(list(idx_dir.glob("*__tmp__*"))) == 0


def test_openclip_rank_broll_semantic_accuracy_luma_guard_and_anachronism_veto(shared_matcher):
    hammer_ranked = shared_matcher.rank_broll_for_context(
        transcript_text="investigators found an old rusty hammer and pliers on the iron workbench",
        topic_hint="blunt force tool evidence",
        top_k=8,
        prefer_kinetic_motion=True,
        allow_nocturnal_dark=False,
    )
    assert len(hammer_ranked) == 8
    for item in hammer_ranked:
        assert item["vetoed"] is False
        assert item["is_browser_h264"] is True
        assert item["mean_luma"] >= 20.0, f"Daytime slot leaked ultra-dark clip: {item}"
        assert item["net_score"] > 0.05
    top_names_hammer = " ".join(r["filename"].lower() for r in hammer_ranked[:5])
    assert any(k in top_names_hammer for k in ("hammer", "tool", "wrench", "pliers", "workbench"))

    checks_ranked = shared_matcher.rank_broll_for_context(
        transcript_text="Mary Ann discovered forged company checks and financial accounting ledger discrepancies",
        topic_hint="financial accounting records",
        top_k=8,
    )
    assert len(checks_ranked) == 8
    top_names_checks = " ".join(r["filename"].lower() for r in checks_ranked[:5])
    assert any(
        k in top_names_checks
        for k in ("financial", "accounting", "document", "paper", "note", "check", "office", "folder")
    )

    # Synthesize a clear broadcast news graphic banner frame and verify Negative Anachronism Veto triggers
    news_img = Image.new("RGB", (640, 360), (18, 32, 78))
    draw = ImageDraw.Draw(news_img)
    draw.rectangle([0, 250, 640, 330], fill=(205, 16, 24))
    draw.rectangle([0, 330, 640, 360], fill=(245, 245, 245))
    draw.rectangle([28, 24, 150, 64], fill=(220, 20, 20))
    draw.text((38, 36), "LIVE TV NEWS", fill=(255, 255, 255))
    draw.text((30, 272), "BREAKING NEWS BROADCAST BANNER", fill=(255, 255, 255))
    draw.text((30, 338), "CHANNEL 7 NETWORK LOGO WATERMARK", fill=(10, 10, 10))

    anach_res = shared_matcher.score_arbitrary_pil_frames(
        [news_img],
        transcript_text="scientists swabbed the bloodstained sweater collar for epithelial DNA",
        topic_hint="crime lab DNA swab",
    )
    assert anach_res["anachronism_max_score"] > anach_res["positive_similarity"]
    assert anach_res["vetoed"] is True


def test_grounding_dino_sam2_exhibit_vs_yunet_portrait_guard(shared_grounder):
    exhibit_fp = PKG_ROOT / "episodes" / "S13E01" / "chung_cu_phap_y" / "s13e01_exhibit_14_t0930s.jpg"
    ex_res = shared_grounder.ground_single_image(
        image_path=exhibit_fp,
        transcript_text="he dropped the black plastic garbage bag onto the ice",
        slot=100,
        slot_id="slot-100",
        public_src="media/episodes/S13E01/chung_cu_phap_y/s13e01_exhibit_14_t0930s.jpg",
        start_sec=489.35,
        end_sec=495.33,
        ken_burns_dir="zoom-in",
    )
    assert ex_res["isPortrait"] is False
    assert "GroundingDINO_SAM" in ex_res["groundingMethod"]
    assert ex_res["groundingConfidence"] >= 0.28
    assert ex_res["samIoU"] is not None and ex_res["samIoU"] >= 0.50
    assert re.match(r"^\d+(\.\d+)?%\s+\d+(\.\d+)?%$", ex_res["focalOrigin"])
    assert ex_res["zoomEnd"] > ex_res["zoomStart"] == 1.0

    for portrait_rel in (
        "episodes/S13E01/nan_nhan/s13e01_nan_nhan_01_victim_portrait_16x9.jpg",
        "episodes/S13E01/hung_thu/s13e01_hung_thu_01_suspect_mugshot_16x9.jpg",
    ):
        p_fp = PKG_ROOT / portrait_rel
        p_res = shared_grounder.ground_single_image(
            image_path=p_fp,
            transcript_text="Mary Ann Clibbery and George Hansen ran Zullo Remodeling",
            slot=6,
            slot_id="slot-006",
            public_src=f"media/{portrait_rel}",
            start_sec=14.30,
            end_sec=17.35,
            ken_burns_dir="zoom-out",
        )
        assert p_res["isPortrait"] is True
        assert p_res["groundingMethod"] == "YuNet_Human_Face_Priority"
        assert p_res["detectedFacesCount"] >= 1
        assert p_res["evidenceCallout"] is None


def test_depth_anything_v2_rgba_mattes_and_sub300ms_warm_cache():
    manifest_fp = PKG_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "visual_ai_grounding.json"
    assert manifest_fp.is_file()
    data = json.loads(manifest_fp.read_text(encoding="utf-8"))
    photos = data["photo_groundings"]
    assert len(photos) == 52

    depth_dir = PKG_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "depth_maps"
    assert depth_dir.is_dir()

    seen_classes: set[str] = set()
    for p in photos:
        d_src = p.get("depthMapSrc")
        assert d_src and d_src.startswith("media/episodes/S13E01/ho_so_tai_lieu/depth_maps/")
        d_fp = openclip_mod.resolve_timeline_src_to_disk(d_src, pkg_root=PKG_ROOT)
        assert d_fp is not None and d_fp.is_file(), f"Missing RGBA depth PNG: {d_src}"

        with Image.open(d_fp) as im_d:
            assert im_d.mode == "RGBA"
            assert im_d.size == (960, 540)
            rgba = np.asarray(im_d)

        opt_cls = p["opticalClass"]
        seen_classes.add(opt_cls)
        assert p["reticlePlane"] in ("foreground", "background")

        if opt_cls == "portrait_yunet_locked":
            assert p["isPortrait"] is True
            assert p["evidenceCallout"] is None
            assert p["parallaxIntensity"] == pytest.approx(0.24, abs=1e-3)
            assert p["enableMicroDof"] is False
            # Verify inner face focal center is locked on a flat rigid Alpha=255 plane (0% nose/eye warp)
            fcx, fcy = cli_mod._parse_focal_origin_pct(p["focalOrigin"])
            px = int(round(fcx * 960))
            py = int(round(fcy * 540))
            patch_a = rgba[max(0, py - 12) : min(540, py + 12), max(0, px - 12) : min(960, px + 12), 3]
            assert patch_a.size > 0
            assert float(np.min(patch_a)) >= 254.0, f"Portrait face core not rigid flat 255 on {d_src}"
        elif opt_cls == "flat_document_or_sign":
            assert p["parallaxIntensity"] == pytest.approx(0.06, abs=1e-3)
            assert p["enableMicroDof"] is False
        elif opt_cls == "3d_exhibit":
            assert 0.34 <= float(p["parallaxIntensity"]) <= 0.42
            assert p["enableMicroDof"] is True
        else:
            pytest.fail(f"Unexpected opticalClass: {opt_cls}")

    assert {"3d_exhibit", "portrait_yunet_locked", "flat_document_or_sign"}.issubset(seen_classes)

    # Verify `<0.30s` warm cache rerun invariant
    dg = depth_mod.DepthParallaxGrounder(pkg_root=PKG_ROOT, require_cuda=True)
    pg_copy = copy.deepcopy(photos)
    t0 = time.perf_counter()
    warm_rep = dg.ground_episode_depth_maps(
        "S13E01",
        pg_copy,
        openclip_mod.resolve_timeline_src_to_disk,
        force_rebuild=False,
    )
    elapsed = time.perf_counter() - t0
    assert warm_rep["generated_count"] == 0
    assert warm_rep["reused_from_cache"] == 52
    assert elapsed < 0.30, f"Warm depth cache check took {elapsed:.3f}s (>= 0.30s)!"


def test_openclip_slot_alternatives_top6_contract():
    alts_fp = PKG_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "openclip_slot_alternatives.json"
    assert alts_fp.is_file()
    doc = json.loads(alts_fp.read_text(encoding="utf-8"))

    assert doc["episode_id"] == "S13E01"
    assert doc["top_k"] == 6
    assert doc["total_tang4_slots"] >= 140
    assert len(doc["slots"]) == doc["total_tang4_slots"]
    assert len(doc["bySlotIndex"]) == doc["total_tang4_slots"]
    assert len(doc["bySlotId"]) == doc["total_tang4_slots"]

    for slot_entry in doc["slots"][:30]:
        s_idx = str(slot_entry["slotIndex"])
        s_id = str(slot_entry["slotId"])
        assert s_idx in doc["bySlotIndex"]
        assert s_id in doc["bySlotId"]
        alts = slot_entry["alternatives"]
        assert len(alts) == 6
        req_dur = float(slot_entry["durationSec"]) + 0.15
        for alt in alts:
            assert alt["isBrowserH264"] is True
            assert float(alt["durationSec"]) >= req_dur - 1e-3
            disk_fp = openclip_mod.resolve_timeline_src_to_disk(alt["src"], pkg_root=PKG_ROOT)
            assert disk_fp is not None and disk_fp.is_file()


def test_chromatic_continuity_harmonizer_gate4_safety_and_cut_reduction():
    # Unit-test exact W3C identity & luma preservation
    rng = np.random.default_rng(42)
    sample_rgb = rng.uniform(0.15, 0.85, size=(32, 32, 3)).astype(np.float32)
    ident = chroma_mod.apply_w3c_css_color_grade_float(
        sample_rgb,
        contrast=1.0,
        saturate=1.0,
        sepia=0.0,
        hue_rotate_deg=0.0,
    )
    assert np.allclose(ident, sample_rgb, atol=1e-5)

    manifest_fp = PKG_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "visual_ai_grounding.json"
    data = json.loads(manifest_fp.read_text(encoding="utf-8"))
    ch = data["chromatic_harmonization"]

    assert ch["brightness_locked"] == 1.0
    assert ch["opacity_locked"] == 1.0
    assert ch["sleep_graded_slots"] == 0

    before = ch["cut_continuity_before"]
    after = ch["cut_continuity_after"]
    assert after["delta_cct_gt_2500k"] < before["delta_cct_gt_2500k"]
    assert after["delta_sat_gt_025"] < before["delta_sat_gt_025"]
    assert ch["cct_2500k_shock_reduction_pct"] >= 35.0
    assert ch["sat_025_shock_reduction_pct"] >= 45.0

    for g in ch["by_slot_id"].values():
        assert set(g.keys()) == {"contrast", "saturate", "sepia", "hueRotateDeg"}
        assert 0.90 <= float(g["contrast"]) <= 1.10
        assert 0.35 <= float(g["saturate"]) <= 1.35
        assert 0.0 <= float(g["sepia"]) <= 0.25
        assert -12.0 <= float(g["hueRotateDeg"]) <= 12.0


def test_s13e01_manifest_zero_repeats_and_idempotent_apply_to_timeline(tmp_path):
    manifest_fp = PKG_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "visual_ai_grounding.json"
    data = json.loads(manifest_fp.read_text(encoding="utf-8"))

    assert data["schema_version"] == "2.0.0"
    assert data["episode_id"] == "S13E01"
    photos = data["photo_groundings"]
    assert len(photos) == 52

    portraits = [p for p in photos if p["isPortrait"]]
    assert len(portraits) == 6
    for p in portraits:
        assert p["evidenceCallout"] is None

    callouts = [p for p in photos if p.get("evidenceCallout") is not None]
    assert 6 <= len(callouts) <= 12
    for p in callouts:
        assert p["isPortrait"] is False
        assert p["detectedFacesCount"] == 0
        ec = p["evidenceCallout"]
        assert float(ec["confidence"]) >= 0.34

    broll_audit = data["broll_visual_audit"]
    assert broll_audit["total_tang4_video_slots"] >= 140
    assert broll_audit["duplicate_stock_slots_after_swaps"] == 0

    # End-to-end hermetic `--apply-to-timeline` test on a repaced copy of s13e01.json
    # (Inject 4 synthetic duplicate Tầng 4 stock `src`s since canonical `s13e01.json` is already V6 0-repeat converged!)
    canon_tl = json.loads(
        (PKG_ROOT / "Remotion_Studio" / "public" / "timelines" / "s13e01.json").read_text(encoding="utf-8")
    )
    img_mutated = 0
    tang4_stock_ovs = []
    for ov in canon_tl["overlays"]:
        if ov.get("type") == "IMAGE" and img_mutated < 2:
            ov["endSec"] = round(float(ov["endSec"]) + 0.65, 3)
            img_mutated += 1
        elif (
            int(ov.get("trackIndex", 0)) == 4
            and str(ov.get("type", "")).upper() == "VIDEO"
            and "/episodes/s13e01/" not in str(ov.get("src", "")).lower()
        ):
            tang4_stock_ovs.append(ov)

    assert len(tang4_stock_ovs) >= 10
    donor_src = tang4_stock_ovs[0]["src"]
    for dup_ov in tang4_stock_ovs[2:6]:
        dup_ov["src"] = donor_src

    tmp_tl_fp = tmp_path / "s13e01_repaced_test.json"
    tmp_tl_fp.write_text(json.dumps(canon_tl, indent=2), encoding="utf-8")

    res1 = cli_mod.build_episode_visual_ai_manifest(
        episode_id="S13E01",
        apply_to_timeline=True,
        timeline_path=tmp_tl_fp,
    )
    assert res1["applied_to_timeline"] is True
    assert res1["applied_swaps_count"] >= 4

    applied_tl = json.loads(tmp_tl_fp.read_text(encoding="utf-8"))
    tang4_stock_srcs = [
        str(o["src"]).lower()
        for o in applied_tl["overlays"]
        if int(o.get("trackIndex", 0)) == 4
        and str(o.get("type", "")).upper() == "VIDEO"
        and "/episodes/s13e01/" not in str(o["src"]).lower()
    ]
    counts = Counter(tang4_stock_srcs)
    dups = {k: v for k, v in counts.items() if v > 1}
    assert not dups, f"Expected 0 intra-episode stock B-roll repeats after --apply-to-timeline, got {dups}"

    for ov in applied_tl["overlays"]:
        assert float(ov["opacity"]) == 1.0
        assert "colorGrade" in ov
        assert set(ov["colorGrade"].keys()) == {"contrast", "saturate", "sepia", "hueRotateDeg"}
        if ov.get("type") == "IMAGE":
            assert ov.get("depthMapSrc", "").endswith("_depth.png")
            assert isinstance(ov.get("enableMicroDof"), bool)
            assert ov.get("reticlePlane") in ("foreground", "background")
            dur = float(ov["endSec"]) - float(ov["startSec"])
            delta = abs(float(ov["zoomEnd"]) - float(ov["zoomStart"]))
            speed_pct = (delta * 100.0) / dur
            assert delta >= 0.055
            assert 1.20 <= speed_pct <= 2.55

    # Second pass must be fast & idempotent (0 additional swaps, identical SHA-256)
    t_warm = time.perf_counter()
    res2 = cli_mod.build_episode_visual_ai_manifest(
        episode_id="S13E01",
        apply_to_timeline=True,
        timeline_path=tmp_tl_fp,
    )
    warm_total = time.perf_counter() - t_warm
    assert res2["applied_swaps_count"] == 0
    assert res2["timeline_sha256"] == res1["timeline_sha256"]
    assert warm_total < 60.0
