#!/usr/bin/env python3
"""
scripts/build_visual_ai_enhancements.py
=======================================
Production CLI for V6 Computer Vision & Cinematography Upgrades:
1. Builds / incrementally updates the 730-video `OpenCLIP` (`ViT-B-32` `laion2b_s34b_b79k`) `v1.1.0`
   visual-semantic B-roll index + colorimetry (`cct_k`, `mean_luma`, `mean_sat`, `crushed_black_pct`) +
   1.0s Farneback optical-flow motion (`motion_flow_px_s`) + `ProvenanceAuditor` check in `assets/visual_index/`.
2. Runs / reuses `GroundingDINO` (`IDEA-Research/grounding-dino-tiny`) + `SAM2` (`facebook/sam2.1-hiera-tiny`)
   + `YuNet` human-face guard across all `Tầng 3` still photographs in `<ep>.json`.
3. Runs `Depth-Anything-V2-Small-hf` on RTX 2060 CUDA `float16` AMP to generate lossless `960x540` RGBA
   2.5D depth mattes in `episodes/<EP>/ho_so_tai_lieu/depth_maps/<photo_stem>_depth.png` with `<0.3s` warm cache,
   3-class optical taxonomy (`3d_exhibit`, `portrait_yunet_locked`, `flat_document_or_sign`), and zero-slip `reticlePlane`.
4. Audits all `Tầng 4` stock B-roll slots with zero-repeat `max_uses == 1`, ultra-dark `mean_luma < 20.0` veto,
   and kinetic motion boost adjacent to `Tầng 3` stills, plus emits Top-6 `openclip_slot_alternatives.json`.
5. Computes Gate-4-safe `ChromaticContinuityHarmonizer` W3C `colorGrade` (`contrast`, `saturate`, `sepia`, `hueRotateDeg`)
   with `brightness == 1.0` & `opacity == 1.0` locked (`0` `sleep_graded`).
6. Supports `--apply-to-timeline` for idempotent end-to-end application onto `<ep>.json` after repacing.
"""

from __future__ import annotations

import argparse
import copy
import ctypes
from datetime import datetime, timezone
import gc
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

for _thr_env in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_thr_env, "2")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

import cv2
import torch

torch.set_num_threads(2)
cv2.setNumThreads(2)

PKG_ROOT = Path(__file__).resolve().parents[1]
if sys.path[:1] != [str(PKG_ROOT)]:
    if str(PKG_ROOT) in sys.path:
        sys.path.remove(str(PKG_ROOT))
    sys.path.insert(0, str(PKG_ROOT))

_VENV_BIN_DIR = (
    PKG_ROOT / ".venv" / "Scripts"
    if (PKG_ROOT / ".venv" / "Scripts").is_dir()
    else (PKG_ROOT / ".venv" / "bin")
)
if _VENV_BIN_DIR.is_dir():
    _cur_p = os.environ.get("PATH", "")
    if str(_VENV_BIN_DIR).lower() not in _cur_p.lower():
        os.environ["PATH"] = f"{_VENV_BIN_DIR}{os.pathsep}{_cur_p}" if _cur_p else str(_VENV_BIN_DIR)


def _set_below_normal_priority() -> None:
    """Sets current Windows process priority to BELOW_NORMAL_PRIORITY_CLASS (0x00004000) for zero desktop lag."""
    if sys.platform == "win32":
        try:
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, 0x00004000)
        except Exception:
            pass


def _load_root_service_module(mod_stem: str):
    """Dual-`core/` safe loader ensuring `<repo>/core/services/<mod_stem>.py` is loaded cleanly."""
    fp = PKG_ROOT / "core" / "services" / f"{mod_stem}.py"
    qual_name = f"core.services.{mod_stem}"
    existing = sys.modules.get(qual_name)
    if existing is not None and Path(getattr(existing, "__file__", "")).resolve() == fp.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(qual_name, str(fp))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {fp}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[qual_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _parse_focal_origin_pct(focal_origin: str) -> Tuple[float, float]:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)%\s+(\d+(?:\.\d+)?)%\s*$", str(focal_origin or ""))
    if m:
        return float(m.group(1)) / 100.0, float(m.group(2)) / 100.0
    return 0.50, 0.45


def _atomic_write_json(fp: Path, payload: Any) -> str:
    fp.parent.mkdir(parents=True, exist_ok=True)
    raw_json = json.dumps(payload, ensure_ascii=False, indent=2)
    tmp_fp = fp.with_name(f"{fp.stem}.__tmp__{os.getpid()}.json")
    tmp_fp.write_text(raw_json, encoding="utf-8")
    os.replace(str(tmp_fp), str(fp))
    return hashlib.sha256(raw_json.encode("utf-8")).hexdigest()


def _clear_cuda_vram() -> Dict[str, float]:
    """Politely flushes Python cyclic garbage and PyTorch CUDA allocator cache on 6GB RTX 2060."""
    gc.collect()
    if torch.cuda.is_available():
        try:
            torch.cuda.synchronize()
        except Exception:
            pass
        torch.cuda.empty_cache()
        return {
            "allocated_mb": round(torch.cuda.memory_allocated(0) / (1024 * 1024), 2),
            "reserved_mb": round(torch.cuda.memory_reserved(0) / (1024 * 1024), 2),
        }
    return {"allocated_mb": 0.0, "reserved_mb": 0.0}


def _release_object_cuda_models(obj: Any) -> None:
    """Releases heavy vision backbones from an engine wrapper before transitioning GPU stages."""
    if obj is None:
        return
    for method_name in ("release_gpu_models", "offload_gpu_models", "clear_gpu_cache"):
        fn = getattr(obj, method_name, None)
        if callable(fn):
            try:
                fn()
            except Exception:
                pass
    for attr in (
        "_model",
        "_siglip_model",
        "siglip_model",
        "_dino_model",
        "_dino_proc",
        "_sam_model",
        "_sam_proc",
        "_sam_processor",
        "_processor",
    ):
        if hasattr(obj, attr):
            try:
                setattr(obj, attr, None)
            except Exception:
                pass


def _extract_siglip_summary(
    matcher: Any,
    index_stats: Dict[str, Any],
    warm_stats: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, Dict[str, Any]]:
    siglip_meta_fp = PKG_ROOT / "assets" / "visual_index" / "siglip_broll_meta.json"
    siglip_npz_fp = PKG_ROOT / "assets" / "visual_index" / "siglip_broll_index.npz"
    nested = (
        index_stats.get("siglip_index_stats")
        or index_stats.get("siglip_index_summary")
        or index_stats.get("siglip_stats")
        or index_stats.get("siglip")
        or {}
    )
    warm_nested = (
        (warm_stats or {}).get("siglip_index_stats")
        or (warm_stats or {}).get("siglip_index_summary")
        or (warm_stats or {}).get("siglip_stats")
        or (warm_stats or {}).get("siglip")
        or {}
    )
    disk_meta: Dict[str, Any] = {}
    if siglip_meta_fp.is_file():
        try:
            disk_meta = json.loads(siglip_meta_fp.read_text(encoding="utf-8"))
        except Exception:
            disk_meta = {}

    index_ready = bool(siglip_npz_fp.is_file() and siglip_npz_fp.stat().st_size > 0 and siglip_meta_fp.is_file())
    enabled = bool(
        getattr(matcher, "enable_siglip_rerank", False)
        or getattr(matcher, "siglip_enabled", False)
        or index_stats.get("siglip_reranker_enabled")
        or index_stats.get("siglip_enabled")
        or index_ready
    )
    summary: Dict[str, Any] = {
        "siglip_reranker_enabled": enabled,
        "index_ready": index_ready,
        "model_name": (
            nested.get("model_name")
            or index_stats.get("siglip_model_name")
            or getattr(matcher, "siglip_model_name", None)
            or disk_meta.get("model_name")
        ),
        "pretrained": (
            nested.get("pretrained")
            or index_stats.get("siglip_pretrained")
            or getattr(matcher, "siglip_pretrained", None)
            or disk_meta.get("pretrained")
        ),
        "indexed_videos": int(
            nested.get("reusable_videos")
            or nested.get("reusable_broll_videos")
            or nested.get("total_videos")
            or nested.get("indexed_videos")
            or index_stats.get("siglip_reusable_videos", 0)
            or index_stats.get("siglip_videos", 0)
            or disk_meta.get("reusable_broll_videos")
            or disk_meta.get("total_videos")
            or 0
        ),
        "newly_encoded": int(nested.get("newly_encoded", 0) or index_stats.get("siglip_newly_encoded", 0)),
        "reused_from_cache": int(nested.get("reused_from_cache", 0) or index_stats.get("siglip_reused_from_cache", 0)),
        "warm_elapsed_sec": warm_nested.get(
            "elapsed_sec",
            (warm_stats or {}).get("siglip_elapsed_sec", nested.get("elapsed_sec")),
        ),
        "siglip_npz_path": str(siglip_npz_fp) if siglip_npz_fp.is_file() else None,
        "siglip_meta_path": str(siglip_meta_fp) if siglip_meta_fp.is_file() else None,
    }
    return enabled, summary


def _ground_or_reuse_tang3_photos(
    *,
    ep_up: str,
    tl: Dict[str, Any],
    grounder,
    resolve_src_fn,
    existing_manifest_fp: Path,
    refresh_dino: bool = False,
) -> Dict[str, Any]:
    """
    Grounds all `IMAGE` overlays in `tl`. When `refresh_dino=False` and `existing_manifest_fp` already
    contains `GroundingDINO + SAM2 + YuNet` entries for the image `src` paths, reuses those cached
    focal/callout detections and recomputes exact Gate-5 camera motion for the current `[startSec, endSec]`
    duration so `--apply-to-timeline` after repacing completes in `<0.05s` for DINO!
    """
    t0 = time.perf_counter()
    ep_low = ep_up.lower()
    tr_path = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / f"{ep_low}_whisper_transcript.json"
    dos_path = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "case_dossier.json"
    tr_doc = json.loads(tr_path.read_text(encoding="utf-8"))
    segments = tr_doc.get("segments", []) if isinstance(tr_doc, dict) else tr_doc
    dossier = json.loads(dos_path.read_text(encoding="utf-8")) if dos_path.is_file() else None
    text_layers = [t for t in (tl.get("textLayers") or []) if t.get("enabled", True)]

    image_overlays = [
        ov for ov in (tl.get("overlays") or []) if ov.get("enabled", True) and str(ov.get("type", "")).upper() == "IMAGE"
    ]
    image_overlays.sort(key=lambda o: (float(o.get("startSec", 0.0)), int(o.get("slot", 0))))

    cached_by_src: Dict[str, Dict[str, Any]] = {}
    if not refresh_dino and existing_manifest_fp.is_file():
        try:
            old_doc = json.loads(existing_manifest_fp.read_text(encoding="utf-8"))
            for pg in old_doc.get("photo_groundings") or []:
                s_key = str(pg.get("src") or "").replace("\\", "/").lower()
                if s_key and s_key not in cached_by_src:
                    cached_by_src[s_key] = pg
        except Exception:
            cached_by_src = {}

    # If refresh requested or cache is empty on canonical timeline, delegate to full grounder pass when counts/paths need fresh callout ranking
    if refresh_dino or not cached_by_src:
        canonical_tl_fp = PKG_ROOT / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json"
        if canonical_tl_fp.is_file():
            canon_imgs = [
                str(o.get("src", "")).lower()
                for o in (json.loads(canonical_tl_fp.read_text(encoding="utf-8")).get("overlays") or [])
                if str(o.get("type", "")).upper() == "IMAGE"
            ]
            cur_imgs = [str(o.get("src", "")).lower() for o in image_overlays]
            if canon_imgs == cur_imgs:
                rep = grounder.ground_episode_tang3_photos(episode_id=ep_up)
                # Re-sync exact slot startSec/endSec/kenBurns from `tl` in case `tl` was repaced
                for idx_i, (ov, pg) in enumerate(zip(image_overlays, rep["photo_groundings"])):
                    s_sec = float(ov.get("startSec", 0.0))
                    e_sec = float(ov.get("endSec", 0.0))
                    dur = max(0.5, e_sec - s_sec)
                    kb_dir = "zoom-in" if idx_i % 2 == 0 else "zoom-out"
                    fcx, fcy = _parse_focal_origin_pct(str(pg.get("focalOrigin") or "50.0% 45.0%"))
                    cam = grounder.compute_camera_motion_params(
                        fcx,
                        fcy,
                        dur,
                        kb_dir,
                        is_portrait=bool(pg.get("isPortrait")),
                        is_document=(str(pg.get("subfolder", "")).lower() == "nhan_chung_dieu_tra"),
                    )
                    pg["slot"] = int(ov.get("slot", idx_i + 1))
                    pg["id"] = str(ov.get("id") or f"slot-{pg['slot']:03d}")
                    pg["startSec"] = round(s_sec, 3)
                    pg["endSec"] = round(e_sec, 3)
                    pg["durationSec"] = round(dur, 3)
                    pg.update(cam)
                return rep

    results: List[Dict[str, Any]] = []
    for idx_i, ov in enumerate(image_overlays):
        s_sec = float(ov.get("startSec", 0.0))
        e_sec = float(ov.get("endSec", 0.0))
        dur = max(0.5, e_sec - s_sec)
        src = str(ov.get("src") or "")
        src_low = src.replace("\\", "/").lower()
        slot_num = int(ov.get("slot", idx_i + 1))
        slot_id = str(ov.get("id") or f"slot-{slot_num:03d}")
        kb_dir = "zoom-in" if idx_i % 2 == 0 else "zoom-out"

        ctx_text = " ".join(
            str(seg.get("text", "")).strip()
            for seg in segments
            if float(seg.get("end", 0.0)) > s_sec - 1.2 and float(seg.get("start", 0.0)) < e_sec + 1.2
        ).strip()
        overlaps_hud = any(
            str(tl_item.get("stylePreset", "")) == "forensic-hud"
            and float(tl_item.get("endSec", 0.0)) > s_sec
            and float(tl_item.get("startSec", 0.0)) < e_sec
            for tl_item in text_layers
        )

        cached_pg = cached_by_src.get(src_low)
        if cached_pg is not None:
            pg_new = copy.deepcopy(cached_pg)
            fcx, fcy = _parse_focal_origin_pct(str(pg_new.get("focalOrigin") or "50.0% 45.0%"))
            is_port = bool(pg_new.get("isPortrait")) or ("/nan_nhan/" in src_low) or ("/hung_thu/" in src_low)
            subf = str(pg_new.get("subfolder") or "")
            cam = grounder.compute_camera_motion_params(
                fcx,
                fcy,
                dur,
                kb_dir,
                is_portrait=is_port,
                is_document=(subf.lower() == "nhan_chung_dieu_tra"),
            )
            pg_new["slot"] = slot_num
            pg_new["id"] = slot_id
            pg_new["src"] = src
            pg_new["startSec"] = round(s_sec, 3)
            pg_new["endSec"] = round(e_sec, 3)
            pg_new["durationSec"] = round(dur, 3)
            pg_new["isPortrait"] = is_port
            pg_new["transcriptContext"] = ctx_text
            pg_new["overlapsForensicHud"] = overlaps_hud
            if is_port:
                pg_new["evidenceCallout"] = None
            pg_new.update(cam)
            results.append(pg_new)
        else:
            disk_fp = resolve_src_fn(src, pkg_root=PKG_ROOT)
            if disk_fp is None or not disk_fp.is_file():
                raise FileNotFoundError(f"Missing Tầng 3 image on disk for slot {slot_num}: {src}")
            g_item = grounder.ground_single_image(
                image_path=disk_fp,
                transcript_text=ctx_text,
                slot=slot_num,
                slot_id=slot_id,
                public_src=src,
                start_sec=s_sec,
                end_sec=e_sec,
                ken_burns_dir=kb_dir,
                dossier=dossier,
            )
            g_item.pop("calloutCandidate", None)
            g_item["transcriptContext"] = ctx_text
            g_item["overlapsForensicHud"] = overlaps_hud
            results.append(g_item)

    return {
        "episode_id": ep_up,
        "dino_model_id": grounder.dino_model_id,
        "sam_model_id": grounder.sam_model_id,
        "total_tang3_photos": len(results),
        "portraits_yunet_locked": sum(1 for r in results if r.get("isPortrait")),
        "dino_sam_mask_grounded_count": sum(1 for r in results if "GroundingDINO_SAM" in str(r.get("groundingMethod", ""))),
        "evidence_callouts_emitted": sum(1 for r in results if r.get("evidenceCallout") is not None),
        "portrait_callout_violations": sum(
            1 for r in results if r.get("isPortrait") and r.get("evidenceCallout") is not None
        ),
        "elapsed_sec": round(time.perf_counter() - t0, 4),
        "photo_groundings": results,
    }


def _apply_enhancements_to_timeline_dict(
    tl: Dict[str, Any],
    photo_groundings: List[Dict[str, Any]],
    recommended_swaps: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], int]:
    """
    Returns `(updated_tl, applied_swaps_count)` with:
    - Conflict-free zero-repeat `Tầng 4` B-roll swaps (`opacity = 1.0`, `kenBurns = "none"`, `trimBeforeSec = 0.0`)
    - `Tầng 3` Gate-5 camera framing + 2.5D depth fields (`depthMapSrc`, `parallaxIntensity`, `enableMicroDof`,
      `reticlePlane`) + `evidenceCallout` (`None` stripped cleanly on portraits/non-callout slots).
    """
    updated = copy.deepcopy(tl)
    pg_by_id = {str(p.get("id") or ""): p for p in photo_groundings if p.get("id")}
    pg_by_slot = {int(p.get("slot", -1)): p for p in photo_groundings}

    sw_by_id = {str(s.get("id") or ""): s for s in recommended_swaps if s.get("id")}
    sw_by_slot = {int(s.get("slot", -1)): s for s in recommended_swaps}

    applied_swaps = 0
    for ov in updated.get("overlays") or []:
        if not ov.get("enabled", True):
            continue
        ov["opacity"] = 1.0
        ov_id = str(ov.get("id") or "")
        ov_slot = int(ov.get("slot", -999))
        ov_type = str(ov.get("type") or "").upper()

        if ov_type == "IMAGE":
            src_low_ov = str(ov.get("src") or "").replace("\\", "/").lower()
            if "/nan_nhan/" in src_low_ov or "/hung_thu/" in src_low_ov:
                ov.pop("documentHighlights", None)
            pg = pg_by_id.get(ov_id) or pg_by_slot.get(ov_slot)
            if pg is not None:
                if pg.get("src") and str(pg.get("src") or "").lower() != str(ov.get("src") or "").lower():
                    ov.pop("documentHighlights", None)
                ov["kenBurns"] = pg["kenBurns"]
                ov["focalOrigin"] = pg["focalOrigin"]
                ov["zoomStart"] = pg["zoomStart"]
                ov["zoomEnd"] = pg["zoomEnd"]
                ov["panXStart"] = pg["panXStart"]
                ov["panXEnd"] = pg["panXEnd"]
                ov["panYStart"] = pg["panYStart"]
                ov["panYEnd"] = pg["panYEnd"]
                if pg.get("depthMapSrc"):
                    ov["depthMapSrc"] = pg["depthMapSrc"]
                if pg.get("parallaxIntensity") is not None:
                    ov["parallaxIntensity"] = pg["parallaxIntensity"]
                if pg.get("enableMicroDof") is not None:
                    ov["enableMicroDof"] = bool(pg["enableMicroDof"])
                if ov.get("documentHighlights"):
                    ov["parallaxIntensity"] = round(min(float(ov.get("parallaxIntensity") or 0.06), 0.06), 3)
                    ov["enableMicroDof"] = False
                if pg.get("reticlePlane") in ("foreground", "background"):
                    ov["reticlePlane"] = pg["reticlePlane"]
                ec = pg.get("evidenceCallout")
                if isinstance(ec, dict) and not pg.get("isPortrait"):
                    ov["evidenceCallout"] = {
                        "cx": float(ec["cx"]),
                        "cy": float(ec["cy"]),
                        "w": float(ec["w"]),
                        "h": float(ec["h"]),
                        "label": str(ec["label"]),
                        "confidence": float(ec["confidence"]),
                    }
                else:
                    ov.pop("evidenceCallout", None)

        elif ov_type == "VIDEO" and int(ov.get("trackIndex", 0)) == 4:
            ov.pop("documentHighlights", None)
            sw = sw_by_id.get(ov_id) or sw_by_slot.get(ov_slot)
            if sw is not None and str(ov.get("src") or "").lower() != str(sw["new_src"]).lower():
                ov["src"] = sw["new_src"]
                ov["trimBeforeSec"] = float(sw.get("trimBeforeSec", 0.0))
                ov["kenBurns"] = "none"
                ov["zoomStart"] = 1.0
                ov["zoomEnd"] = 1.0
                ov["panXStart"] = 0.0
                ov["panXEnd"] = 0.0
                ov["panYStart"] = 0.0
                ov["panYEnd"] = 0.0
                ov["label"] = Path(str(sw["new_src"])).stem[:38]
                applied_swaps += 1

    return updated, applied_swaps


def build_episode_visual_ai_manifest(
    episode_id: str = "S13E01",
    *,
    index_only: bool = False,
    force_rebuild_index: bool = False,
    force_rebuild_depth: bool = False,
    refresh_dino: bool = False,
    apply_to_timeline: bool = False,
    timeline_path: Path | None = None,
    min_swap_gain: float = 0.045,
    max_swaps: int = 160,
    top_k_alternatives: int = 6,
    auto_storyblocks_topup: bool | None = None,
    max_storyblocks_topup: int = 6,
    output_path: Path | None = None,
    alternatives_output_path: Path | None = None,
) -> Dict[str, Any]:
    _set_below_normal_priority()
    t0 = time.perf_counter()

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required (AGENTS.md Rule #7/#9), but torch.cuda.is_available() is False!")

    openclip_mod = _load_root_service_module("openclip_visual_matcher")
    grounder_mod = _load_root_service_module("forensic_evidence_grounder")
    depth_mod = _load_root_service_module("depth_parallax_grounder")
    chroma_mod = _load_root_service_module("chromatic_continuity_harmonizer")

    matcher = openclip_mod.OpenCLIPVisualMatcher(pkg_root=PKG_ROOT, require_cuda=True)
    index_stats = matcher.build_or_update_index(force_rebuild=force_rebuild_index)

    # Verify warm incremental reload speed (<1s invariant)
    warm_matcher = openclip_mod.OpenCLIPVisualMatcher(pkg_root=PKG_ROOT, require_cuda=True)
    warm_stats = warm_matcher.build_or_update_index(force_rebuild=False)
    siglip_enabled, siglip_summary = _extract_siglip_summary(matcher, index_stats, warm_stats)

    _release_object_cuda_models(warm_matcher)
    del warm_matcher
    # If cold/incremental indexing loaded OpenCLIP/SigLIP weights, release them before GroundingDINO+SAM2+Depth
    _release_object_cuda_models(matcher)
    vram_after_index = _clear_cuda_vram()

    if index_only:
        return {
            "status": "INDEX_READY",
            "siglip_reranker_enabled": siglip_enabled,
            "index_stats": index_stats,
            "siglip_index_summary": siglip_summary,
            "warm_incremental_stats": warm_stats,
            "vram_hygiene": {"after_index": vram_after_index},
        }

    ep_up = episode_id.upper()
    ep_low = episode_id.lower()
    canonical_tl_fp = PKG_ROOT / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json"
    target_tl_fp = Path(timeline_path).resolve() if timeline_path is not None else canonical_tl_fp.resolve()
    is_custom_temp_tl = target_tl_fp != canonical_tl_fp.resolve()

    if (
        apply_to_timeline
        and not is_custom_temp_tl
        and ep_up in ("S13E01", "S14E05")
        and os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1"
    ):
        raise RuntimeError(
            f"Locked reference timeline {ep_up} ({target_tl_fp}) is immutable without FORENSIC_ALLOW_LOCKED_MUTATION=1."
        )

    canonical_manifest_fp = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "visual_ai_grounding.json"
    out_fp = (
        Path(output_path).resolve()
        if output_path is not None
        else (
            (target_tl_fp.parent / f"{target_tl_fp.stem}_visual_ai_grounding.json")
            if is_custom_temp_tl
            else canonical_manifest_fp
        )
    )
    alts_fp = (
        Path(alternatives_output_path).resolve()
        if alternatives_output_path is not None
        else (
            (target_tl_fp.parent / f"{target_tl_fp.stem}_openclip_slot_alternatives.json")
            if is_custom_temp_tl
            else (PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "openclip_slot_alternatives.json")
        )
    )

    tl_raw = json.loads(target_tl_fp.read_text(encoding="utf-8"))

    grounder = grounder_mod.ForensicEvidenceGrounder(
        pkg_root=PKG_ROOT,
        require_cuda=True,
        openclip_matcher=matcher,
    )
    photo_report = _ground_or_reuse_tang3_photos(
        ep_up=ep_up,
        tl=tl_raw,
        grounder=grounder,
        resolve_src_fn=openclip_mod.resolve_timeline_src_to_disk,
        existing_manifest_fp=canonical_manifest_fp,
        refresh_dino=refresh_dino,
    )
    photo_groundings = photo_report["photo_groundings"]
    _s14_unlocked = os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1" or (
        isinstance(tl_raw, dict)
        and isinstance(tl_raw.get("narrativeTensionCurve"), list)
        and len(tl_raw.get("narrativeTensionCurve") or []) >= 8
    )
    if ep_up != "S13E01" and (ep_up != "S14E05" or _s14_unlocked):
        pacer_mod_san = _load_root_service_module("narrative_tension_pacer")
        for pg in photo_groundings:
            ec_pg = pg.get("evidenceCallout")
            if isinstance(ec_pg, dict) and isinstance(ec_pg.get("label"), str):
                ec_pg["label"] = pacer_mod_san.sanitize_evidence_callout_label(ec_pg["label"], ep_up)

    # Check if DepthParallaxGrounder has cache misses needing SAM2 mask fusion on callout exhibits
    depth_cache_fp = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "depth_maps" / "depth_cache_index.json"
    need_sam_for_depth = bool(force_rebuild_depth or not depth_cache_fp.is_file())
    if not need_sam_for_depth:
        try:
            dc_items = (json.loads(depth_cache_fp.read_text(encoding="utf-8")).get("items") or {})
            for pg in photo_groundings:
                if pg.get("evidenceCallout") is not None:
                    d_fp = openclip_mod.resolve_timeline_src_to_disk(str(pg.get("src") or ""), pkg_root=PKG_ROOT)
                    if d_fp is not None and d_fp.stem not in dc_items:
                        need_sam_for_depth = True
                        break
        except Exception:
            need_sam_for_depth = True

    # Release GroundingDINO (and OpenCLIP if loaded for concept screening) before Depth-Anything-V2
    grounder._dino_model = None
    grounder._dino_proc = None
    if not need_sam_for_depth:
        grounder._sam_model = None
        grounder._sam_proc = None
    _release_object_cuda_models(matcher)
    vram_after_dino = _clear_cuda_vram()

    if need_sam_for_depth and grounder._sam_model is None:
        grounder._ensure_models()
        grounder._dino_model = None
        grounder._dino_proc = None
        _clear_cuda_vram()

    depth_grounder = depth_mod.DepthParallaxGrounder(
        pkg_root=PKG_ROOT,
        require_cuda=True,
        sam_model=grounder._sam_model,
        sam_processor=grounder._sam_proc,
    )
    depth_summary = depth_grounder.ground_episode_depth_maps(
        episode_id=ep_up,
        photo_groundings=photo_groundings,
        resolve_src_fn=openclip_mod.resolve_timeline_src_to_disk,
        force_rebuild=force_rebuild_depth,
    )
    # Verify `<0.3s` warm cache check
    warm_depth_summary = depth_grounder.ground_episode_depth_maps(
        episode_id=ep_up,
        photo_groundings=photo_groundings,
        resolve_src_fn=openclip_mod.resolve_timeline_src_to_disk,
        force_rebuild=False,
    )
    depth_summary["warm_cache_elapsed_sec"] = warm_depth_summary["elapsed_sec"]

    # Release Depth-Anything-V2 + SAM2 completely before OpenCLIP + SigLIP B-roll audit & Storyblocks top-up
    _release_object_cuda_models(depth_grounder)
    _release_object_cuda_models(grounder)
    del depth_grounder, grounder
    vram_after_depth = _clear_cuda_vram()

    broll_report = matcher.audit_episode_broll_slots(
        episode_id=ep_up,
        timeline_override=tl_raw,
        min_swap_gain=min_swap_gain,
        max_recommended_swaps=max_swaps,
    )

    do_sb_topup = (
        bool(auto_storyblocks_topup)
        if auto_storyblocks_topup is not None
        else (
            bool(apply_to_timeline)
            and ep_up != "S13E01"
            and (ep_up != "S14E05" or _s14_unlocked)
            and os.environ.get("FORENSIC_DISABLE_STORYBLOCKS_TOPUP") != "1"
        )
    )
    eff_max_sb = int(os.environ.get("FORENSIC_MAX_STORYBLOCKS_TOPUP") or max_storyblocks_topup)
    storyblocks_topup_report: Dict[str, Any] = {
        "enabled": do_sb_topup,
        "downloaded_count": 0,
        "downloaded_files": [],
    }
    if do_sb_topup and eff_max_sb > 0:
        try:
            acquirer_mod = _load_root_service_module("closed_loop_acquirer")
            dos_fp_sb = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "case_dossier.json"
            dos_obj_sb = json.loads(dos_fp_sb.read_text(encoding="utf-8")) if dos_fp_sb.is_file() else None
            storyblocks_topup_report = acquirer_mod.auto_topup_storyblocks_broll_for_episode(
                episode_id=ep_up,
                matcher=matcher,
                broll_report=broll_report,
                case_dossier=dos_obj_sb,
                max_downloads=eff_max_sb,
                dry_run=False,
            )
            if int(storyblocks_topup_report.get("downloaded_count") or 0) > 0:
                storyblocks_topup_report["enabled"] = True
                siglip_enabled, siglip_summary = _extract_siglip_summary(
                    matcher,
                    storyblocks_topup_report.get("incremental_index_update") or index_stats,
                    warm_stats,
                )
                broll_report = matcher.audit_episode_broll_slots(
                    episode_id=ep_up,
                    timeline_override=tl_raw,
                    min_swap_gain=min_swap_gain,
                    max_recommended_swaps=max_swaps,
                )
        except Exception as exc_sb_top:
            storyblocks_topup_report = {
                "enabled": True,
                "status": "NON_FATAL_TOPUP_SKIPPED",
                "reason": str(exc_sb_top),
                "downloaded_count": 0,
                "downloaded_files": [],
            }

    tl_staged, staged_swaps_count = _apply_enhancements_to_timeline_dict(
        tl_raw,
        photo_groundings,
        broll_report["recommended_swaps"],
    )

    harmonizer = chroma_mod.ChromaticContinuityHarmonizer(pkg_root=PKG_ROOT)
    chroma_report = harmonizer.harmonize_timeline(
        tl_staged,
        openclip_mod.resolve_timeline_src_to_disk,
    )

    # Attach clean schema-compliant `colorGrade` onto staged timeline overlays
    grades_by_id = chroma_report["by_slot_id"]
    grades_by_slot = chroma_report["by_slot_index"]
    for ov in tl_staged.get("overlays") or []:
        if not ov.get("enabled", True):
            continue
        ov["opacity"] = 1.0
        g_obj = grades_by_id.get(str(ov.get("id") or "")) or grades_by_slot.get(str(ov.get("slot", -999)))
        if g_obj is not None:
            ov["colorGrade"] = {
                "contrast": float(g_obj["contrast"]),
                "saturate": float(g_obj["saturate"]),
                "sepia": float(g_obj["sepia"]),
                "hueRotateDeg": float(g_obj["hueRotateDeg"]),
            }

    # Also attach `colorGrade` into `photo_groundings` for manifest completeness
    for pg in photo_groundings:
        g_obj = grades_by_id.get(str(pg.get("id") or "")) or grades_by_slot.get(str(pg.get("slot", -999)))
        if g_obj is not None:
            pg["colorGrade"] = dict(g_obj)

    # Build Top-6 `openclip_slot_alternatives.json` aligned to active timeline state (`tl_staged` if applied else `tl_raw`)
    # before releasing OpenCLIP/SigLIP GPU weights ahead of DirectML RapidOCR (`apply_v62_visual_highlights`).
    tl_for_alts = tl_staged if apply_to_timeline else tl_raw
    alts_manifest = matcher.build_slot_alternatives_manifest(
        episode_id=ep_up,
        timeline_override=tl_for_alts,
        top_k=top_k_alternatives,
        output_path=alts_fp,
    )

    _release_object_cuda_models(matcher)
    del matcher
    vram_after_openclip = _clear_cuda_vram()

    timeline_applied = False
    timeline_sha256: Optional[str] = None
    v62_summary: Optional[Dict[str, Any]] = None
    if apply_to_timeline:
        if ep_up != "S14E05" or _s14_unlocked:
            v62_mod = _load_root_service_module("forensic_visual_highlights_v62")
            tl_staged, v62_summary = v62_mod.apply_v62_visual_highlights(ep_up, tl_staged)
            if ep_up != "S13E01" and (ep_up != "S14E05" or _s14_unlocked):
                pacer_mod_post = _load_root_service_module("narrative_tension_pacer")
                pacer_mod_post.sanitize_onscreen_timeline_anonymity(
                    tl_staged,
                    episode_id=ep_up,
                    repo_root=PKG_ROOT,
                )
            # Sync document_highlights into canonical overlay_manifest.json when writing canonical timeline
            om_fp = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "overlay_manifest.json"
            if not is_custom_temp_tl and om_fp.is_file():
                try:
                    om_raw = json.loads(om_fp.read_text(encoding="utf-8"))
                    om_list = om_raw.get("slots") if isinstance(om_raw, dict) else om_raw
                    if isinstance(om_list, list):
                        hi_by_slot = {
                            int(o.get("slot", -999)): o.get("documentHighlights")
                            for o in (tl_staged.get("overlays") or [])
                            if isinstance(o, dict) and o.get("documentHighlights")
                        }
                        for om_item in om_list:
                            if not isinstance(om_item, dict):
                                continue
                            s_num = int(om_item.get("slot", om_item.get("slot_id", -998)))
                            if s_num in hi_by_slot:
                                om_item["document_highlights"] = hi_by_slot[s_num]
                            else:
                                om_item.pop("document_highlights", None)
                        om_sha = _atomic_write_json(om_fp, om_raw)
                        (om_fp.parent / f"{om_fp.name}.sha256").write_text(f"{om_sha}  {om_fp.name}\n", encoding="utf-8")
                except Exception:
                    pass
        timeline_sha256 = _atomic_write_json(target_tl_fp, tl_staged)
        from scripts.compile_remotion_timeline import sync_registered_timelines_manifest, validate_timeline_json

        if not validate_timeline_json(target_tl_fp, PKG_ROOT / "Remotion_Studio"):
            raise RuntimeError(f"Zod timeline validation failed after build_visual_ai_enhancements: {target_tl_fp}")
        if not is_custom_temp_tl:
            sync_registered_timelines_manifest(PKG_ROOT / "Remotion_Studio")
        timeline_applied = True

    vram_final = _clear_cuda_vram()

    payload: Dict[str, Any] = {
        "schema_version": "2.0.0",
        "pipeline_version": "6.4.0",
        "episode_id": ep_up,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "gpu_device": torch.cuda.get_device_name(0),
        "torch_version": torch.__version__,
        "timeline_path": str(target_tl_fp),
        "applied_to_timeline": timeline_applied,
        "applied_swaps_count": staged_swaps_count if timeline_applied else 0,
        "timeline_sha256": timeline_sha256,
        "total_elapsed_sec": round(time.perf_counter() - t0, 3),
        "siglip_reranker_enabled": siglip_enabled,
        "openclip_index_summary": {
            **index_stats,
            "warm_incremental_elapsed_sec": warm_stats["elapsed_sec"],
        },
        "siglip_index_summary": siglip_summary,
        "vram_hygiene": {
            "after_index": vram_after_index,
            "after_dino": vram_after_dino,
            "after_depth": vram_after_depth,
            "after_openclip_siglip": vram_after_openclip,
            "final": vram_final,
        },
        "grounding_summary": {
            "dino_model_id": photo_report["dino_model_id"],
            "sam_model_id": photo_report["sam_model_id"],
            "total_tang3_photos": photo_report["total_tang3_photos"],
            "portraits_yunet_locked": photo_report["portraits_yunet_locked"],
            "dino_sam_mask_grounded_count": photo_report["dino_sam_mask_grounded_count"],
            "evidence_callouts_emitted": photo_report["evidence_callouts_emitted"],
            "portrait_callout_violations": photo_report["portrait_callout_violations"],
            "elapsed_sec": photo_report["elapsed_sec"],
        },
        "depth_parallax_summary": depth_summary,
        "slot_alternatives_summary": {
            "output_path": alts_manifest["output_path"],
            "top_k": alts_manifest["top_k"],
            "total_tang4_slots": alts_manifest["total_tang4_slots"],
        },
        "chromatic_harmonization": {
            "brightness_locked": chroma_report["brightness_locked"],
            "opacity_locked": chroma_report["opacity_locked"],
            "sleep_graded_slots": chroma_report["sleep_graded_slots"],
            "witness_reference_palette": chroma_report["witness_reference_palette"],
            "cut_continuity_before": chroma_report["cut_continuity_before"],
            "cut_continuity_after": chroma_report["cut_continuity_after"],
            "cct_2500k_shock_reduction_pct": chroma_report["cct_2500k_shock_reduction_pct"],
            "sat_025_shock_reduction_pct": chroma_report["sat_025_shock_reduction_pct"],
            "by_slot_id": chroma_report["by_slot_id"],
            "by_slot_index": chroma_report["by_slot_index"],
        },
        "photo_groundings": photo_groundings,
        "broll_visual_audit": broll_report,
        "storyblocks_mcp_topup": storyblocks_topup_report,
        "v62_visual_highlights_summary": v62_summary,
    }

    digest = _atomic_write_json(out_fp, payload)
    payload["manifest_path"] = str(out_fp)
    payload["manifest_sha256"] = digest
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build V6 OpenCLIP v1.1 + Depth-Anything-V2 + GroundingDINO/SAM2 + Chromatic Continuity Enhancements"
    )
    parser.add_argument("--episode", "--episode-id", dest="episode", default="S13E01")
    parser.add_argument("--index-only", action="store_true", help="Only build/update the 730-video OpenCLIP v1.1 index")
    parser.add_argument("--force-rebuild-index", action="store_true")
    parser.add_argument("--force-rebuild-depth", action="store_true")
    parser.add_argument("--refresh-dino", action="store_true")
    parser.add_argument(
        "--apply-to-timeline",
        action="store_true",
        help="Idempotently apply zero-repeat B-roll swaps, 2.5D depth mattes, Gate-5 framing, and colorGrade onto <ep>.json",
    )
    parser.add_argument("--timeline-path", default=None, help="Optional custom timeline JSON path")
    parser.add_argument("--min-swap-gain", type=float, default=0.045)
    parser.add_argument("--max-swaps", type=int, default=160)
    parser.add_argument("--top-k-alternatives", type=int, default=6)
    sb_grp = parser.add_mutually_exclusive_group()
    sb_grp.add_argument("--storyblocks-topup", dest="auto_storyblocks_topup", action="store_true", default=None)
    sb_grp.add_argument("--no-storyblocks-topup", dest="auto_storyblocks_topup", action="store_false")
    parser.add_argument("--max-storyblocks-topup", type=int, default=6)
    parser.add_argument("--output", default=None)
    parser.add_argument("--alternatives-output", default=None)
    args = parser.parse_args()

    res = build_episode_visual_ai_manifest(
        episode_id=args.episode,
        index_only=args.index_only,
        force_rebuild_index=args.force_rebuild_index,
        force_rebuild_depth=args.force_rebuild_depth,
        refresh_dino=args.refresh_dino,
        apply_to_timeline=args.apply_to_timeline,
        timeline_path=Path(args.timeline_path) if args.timeline_path else None,
        min_swap_gain=args.min_swap_gain,
        max_swaps=args.max_swaps,
        top_k_alternatives=args.top_k_alternatives,
        auto_storyblocks_topup=args.auto_storyblocks_topup,
        max_storyblocks_topup=args.max_storyblocks_topup,
        output_path=Path(args.output) if args.output else None,
        alternatives_output_path=Path(args.alternatives_output) if args.alternatives_output else None,
    )
    if args.index_only:
        print(json.dumps(res, indent=2))
    else:
        print(
            json.dumps(
                {
                    "episode_id": res["episode_id"],
                    "gpu_device": res["gpu_device"],
                    "applied_to_timeline": res["applied_to_timeline"],
                    "applied_swaps_count": res["applied_swaps_count"],
                    "manifest_path": res["manifest_path"],
                    "manifest_sha256": res["manifest_sha256"],
                    "siglip_reranker_enabled": res["siglip_reranker_enabled"],
                    "openclip_index_summary": res["openclip_index_summary"],
                    "siglip_index_summary": res["siglip_index_summary"],
                    "storyblocks_mcp_topup": {
                        "enabled": res["storyblocks_mcp_topup"].get("enabled"),
                        "status": res["storyblocks_mcp_topup"].get("status"),
                        "downloaded_count": res["storyblocks_mcp_topup"].get("downloaded_count", 0),
                    },
                    "vram_hygiene": res["vram_hygiene"],
                    "grounding_summary": res["grounding_summary"],
                    "depth_parallax_summary": res["depth_parallax_summary"],
                    "slot_alternatives_summary": res["slot_alternatives_summary"],
                    "chromatic_summary": {
                        "brightness_locked": res["chromatic_harmonization"]["brightness_locked"],
                        "sleep_graded_slots": res["chromatic_harmonization"]["sleep_graded_slots"],
                        "cut_continuity_before": res["chromatic_harmonization"]["cut_continuity_before"],
                        "cut_continuity_after": res["chromatic_harmonization"]["cut_continuity_after"],
                        "cct_2500k_shock_reduction_pct": res["chromatic_harmonization"]["cct_2500k_shock_reduction_pct"],
                        "sat_025_shock_reduction_pct": res["chromatic_harmonization"]["sat_025_shock_reduction_pct"],
                    },
                    "broll_audit_summary": {
                        "total_tang4_video_slots": res["broll_visual_audit"]["total_tang4_video_slots"],
                        "authentic_case_motion_preserved": res["broll_visual_audit"]["authentic_case_motion_preserved"],
                        "stock_broll_slots_audited": res["broll_visual_audit"]["stock_broll_slots_audited"],
                        "duplicate_stock_slots_before": res["broll_visual_audit"]["duplicate_stock_slots_before"],
                        "duplicate_stock_slots_after_swaps": res["broll_visual_audit"]["duplicate_stock_slots_after_swaps"],
                        "ultra_dark_slots_before": res["broll_visual_audit"]["ultra_dark_slots_before"],
                        "anachronism_flagged_slots_count": res["broll_visual_audit"]["anachronism_flagged_slots_count"],
                        "mean_stock_net_score_before": res["broll_visual_audit"]["mean_stock_net_score_before"],
                        "mean_stock_net_score_after": res["broll_visual_audit"]["mean_stock_net_score_after"],
                        "recommended_swaps_count": res["broll_visual_audit"]["recommended_swaps_count"],
                    },
                    "total_elapsed_sec": res["total_elapsed_sec"],
                },
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
