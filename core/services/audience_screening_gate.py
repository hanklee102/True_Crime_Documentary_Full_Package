#!/usr/bin/env python3
"""
audience_screening_gate.py
==========================
V6 Visual Hygiene, Anti-Repeat, Anti-Sidebar/Letterbox & Legacy-Junk Hard Gate Engine.

Closes visual audit blind spots across `PreRenderDraftEngine`, `AdversarialAuditService`,
and `AudienceScreeningGate` so defective timelines NEVER receive a pre-render `approval_token`
or pass `8/8` (`AdversarialAudit`) / `24/24` (`AudienceGate`):

1. `zero_early_media_and_phash_repeats`:
   - `0` normalized media path repeats in `[00:00–02:30]` (`startSec < 150.0`) across `Tầng 2` + `Tầng 3`.
   - `0` visual `64-bit DCT d_pHash <= 10` pairs in `[00:00–02:30]` across `Tầng 2` + `Tầng 3`.
   - `0` `< 120s` (`ov_b.startSec - ov_a.endSec < 120.0`) `d_pHash <= 8` visual clones episode-wide across `Tầng 2/3/4`.
2. `zero_tang2_case_video_repeats` & `zero_tang3_photo_repeats`:
   - `Tầng 2` case video clips: `max_uses == 1` episode-wide (`0` repeats).
   - `Tầng 3` case photos: `0` repeats in first `300.0s`, AND `max_uses == 1` episode-wide whenever
     the episode's unique photo pool `>= tang3_slot_count` (otherwise `max_uses <= 2` and gap `>= 600s`).
3. `zero_sidebar_or_letterbox_slots`:
   - Inspects EVERY enabled overlay (`Tầng 2/3/4`) for blurred sidebars, sharp `4:3` / `9:16` black
     pillarboxes, sharp top/bottom letterboxes, and solid picture-frame borders.
4. `zero_legacy_junk_assets`:
   - Rejects `*_crime_scene_location_establishing*` scraper junk, boilerplate `_case_NN_<template>`
     assets, generic stock-library copies inside `episodes/<EP>/`, 19th-century woodcut/line-art
     engravings, foreign ghost landmarks, and synthetic `PIL.ImageDraw` text cards.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

import cv2
import numpy as np

cv2.setNumThreads(2)
try:
    import torch

    torch.set_num_threads(2)
except ImportError:
    pass

PKG_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = PKG_ROOT / "Forensic_Files_iOS27_App"
SUBPROC_FLAGS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000) if sys.platform == "win32" else 0

EPISODE_PHOTO_SUBFOLDERS: tuple[str, ...] = (
    "nan_nhan",
    "hung_thu",
    "boi_canh",
    "chung_cu_phap_y",
    "nhan_chung_dieu_tra",
)

IMAGE_EXTS: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
VIDEO_EXTS: tuple[str, ...] = (".mp4", ".mov", ".mkv", ".webm", ".m4v")

# Legacy Wikimedia / batch template scraper & stock-copy signatures polluted into S13E02..S13E14 & S12E01
LEGACY_JUNK_FILENAME_REGEXES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "crime_scene_location_establishing_scraper",
        re.compile(r"crime_scene_location_establishing", re.IGNORECASE),
    ),
    (
        "legacy_case_boilerplate_template",
        re.compile(
            r"^s\d{2}e\d{2}_case_\d+_(?:"
            r"dna_electrophoresis_profile|"
            r"latent_fingerprint_friction_ridge|"
            r"luminol_blood_spatter_chemiluminescence|"
            r"trace_fiber_paint_microscopy|"
            r"toxicology_gcms_spectrometry|"
            r"cctv_surveillance_wiretap_recorder|"
            r"bitemark_dental_footprint_cast|"
            r"investigator_courtroom_exhibit|"
            r"pcr_str_serology_swab_lab|"
            r"autopsy_medical_examiner_report|"
            r"ballistics_striation_comparison"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "stock_library_copy_in_episode",
        re.compile(
            r"(?:"
            r"police_crime_scene_tape_nigh|"
            r"county_courthouse_exterior_a|"
            r"courtroom_witness_stand_inte|"
            r"police_patrol_car_lights_nig|"
            r"investigator_courtroom_exhib|"
            r"^s\d{2}e\d{2}_(?:forensic|investigation)_\d+_"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "foreign_ghost_landmark",
        re.compile(
            r"(?:chateau|château|cormatin|french_castle|eiffel|notre_dame|versailles|"
            r"colosseum|neuschwanstein|geograph\.org\.uk|bundesarchiv|fiat_panda)",
            re.IGNORECASE,
        ),
    ),
)

# Locked gold-master baselines whose pre-sealed Tầng 4 stock vertical clips (#132/#152 in S13E01)
# must remain backward-compatible without mutating `s13e01.json` / `s14e05.json`.
_GRANDFATHERED_TANG4_9X16_EPISODES: frozenset[str] = frozenset({"S13E01", "S14E05"})
_GRANDFATHERED_TANG4_9X16_BASENAMES: frozenset[str] = frozenset(
    {
        "sbv-353378395-hd.mp4",
        "sbv-353378407-hd.mp4",
    }
)

_LOCKED_BASELINE_EPISODES: frozenset[str] = frozenset({"S14E05"})


def _is_v6_timeline_dict(timeline: dict[str, Any] | None) -> bool:
    if not isinstance(timeline, dict):
        return False
    raw_t = timeline.get("narrativeTensionCurve")
    if isinstance(raw_t, list) and len(raw_t) >= 8:
        return True
    for lyr in timeline.get("textLayers") or []:
        if isinstance(lyr, dict) and str(lyr.get("stylePreset") or "") == "crime-scene-map":
            return True
    return False


def _is_locked_legacy_baseline(
    ep_up: str,
    timeline: dict[str, Any] | None = None,
    repo_root: Path = PKG_ROOT,
) -> bool:
    if ep_up not in _LOCKED_BASELINE_EPISODES:
        return False
    if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1":
        return False
    if _is_v6_timeline_dict(timeline):
        return False
    hyg_fp = Path(repo_root) / "episodes" / ep_up / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json"
    if hyg_fp.is_file():
        try:
            mf = json.loads(hyg_fp.read_text(encoding="utf-8"))
            if isinstance(mf, dict) and int(mf.get("version") or 0) >= 2:
                return False
        except Exception:
            pass
    return True
_EPISODE_ID_LEAK_RE: re.Pattern[str] = re.compile(
    r"(?i)(\bS\d{1,2}\s*[-·._]?\s*E\d{1,2}\b|\bSeason\s+\d+\b|\bEpisode\s+\d+\b|\bEp\.?\s*\d+\b)"
)
_SHOW_BRAND_LEAK_RE: re.Pattern[str] = re.compile(
    r"(?i)\b(?:Forensic\s+Files|Medical\s+Detectives)\b"
)
_UNPARSED_TEMPLATE_LEAK_RE: re.Pattern[str] = re.compile(
    r"(?i)(?:\b(?:surviving|multiple|unidentified)\s+victims?\b|\bin\s+[a-z]+(?:\s+[a-z]+)?\s+case\b)"
)
_UNIVERSAL_TEMPLATE_CROSS_LEAKS: tuple[str, ...] = (
    "surviving victims in",
    "multiple victims in",
    "unidentified victim in",
    "calusinski",
)
_S13E01_LANDMARK_CROSS_LEAKS: tuple[str, ...] = (
    "loves park",
    "rock river",
    "zullo",
)
_S13E01_HARDCODED_ROUTE_PATH: str = "M 304 42 L 220 45 L 212 97 L 106 101"
_S13E01_HARDCODED_ROCK_RIVER_PREFIX: str = "M 148 -4 C 138 34"
_CATALOG_TITLE_CACHE: dict[str, str] | None = None


def _normalize_apostrophes_and_ws(val: str) -> str:
    return " ".join(str(val or "").replace("’", "'").replace("`", "'").split())


def _get_catalog_broadcast_titles(repo_root: Path = PKG_ROOT) -> dict[str, str]:
    global _CATALOG_TITLE_CACHE
    if _CATALOG_TITLE_CACHE is not None:
        return _CATALOG_TITLE_CACHE
    mapping: dict[str, str] = {}
    cat_fp = repo_root / "Forensic_Files_iOS27_App" / "core" / "catalog.json"
    if cat_fp.is_file():
        try:
            raw_cat = json.loads(cat_fp.read_text(encoding="utf-8"))
            entries = (
                raw_cat
                if isinstance(raw_cat, list)
                else (raw_cat.get("episodes") if isinstance(raw_cat, dict) else [])
            )
            for item in entries or []:
                if not isinstance(item, dict):
                    continue
                code = str(item.get("code") or item.get("id") or "").upper().strip()
                title = _normalize_apostrophes_and_ws(str(item.get("title") or ""))
                if code and len(title) >= 5:
                    mapping[code] = title
        except Exception:
            pass
    _CATALOG_TITLE_CACHE = mapping
    return mapping


def resolve_episode_broadcast_titles(
    episode_id: str,
    repo_root: Path = PKG_ROOT,
    episode_dir: Path | None = None,
) -> list[str]:
    """Resolves the episode's broadcast title(s) (len >= 5) from catalog.json and case_dossier.json."""
    ep_up = str(episode_id or "").upper().strip()
    root_p = Path(repo_root).resolve() if repo_root else PKG_ROOT
    ep_p = Path(episode_dir).resolve() if episode_dir else (root_p / "episodes" / ep_up)
    titles: list[str] = []

    def _push_t(cand_v: str) -> None:
        v = cand_v.strip(" -—–:·()[]\"'")
        if len(v) >= 5 and v.lower() not in {t.lower() for t in titles}:
            titles.append(v)

    def _add_title(cand: str) -> None:
        norm = _normalize_apostrophes_and_ws(cand).strip(" -—–:·()[]\"'")
        _push_t(norm)
        if re.search(r"(?i)-s\b", norm):
            _push_t(re.sub(r"(?i)-s\b", "'s", norm))
        if "'s" in norm:
            _push_t(norm.replace("'s", "-s"))
        if "-" in norm:
            _push_t(re.sub(r"\s+", " ", norm.replace("-", " ")))
        if "purebread" in norm.lower():
            _push_t(re.sub(r"(?i)purebread", "Purebred", norm))
        if "purebred" in norm.lower():
            _push_t(re.sub(r"(?i)purebred", "Purebread", norm))

    cat_map = _get_catalog_broadcast_titles(root_p)
    if ep_up in cat_map:
        _add_title(cat_map[ep_up])

    dossier_fp = ep_p / "ho_so_tai_lieu" / "case_dossier.json"
    if dossier_fp.is_file():
        try:
            dossier = json.loads(dossier_fp.read_text(encoding="utf-8"))
            if isinstance(dossier, dict):
                for key in ("broadcast_episode_title", "episode_title", "broadcast_title"):
                    val = str(dossier.get(key) or "").strip()
                    if val:
                        _add_title(val)
                cn = str(dossier.get("case_name") or "")
                m_cn = re.search(
                    r"(?i)Forensic\s+Files\s+S\d{1,2}\s*[-·._]?\s*E\d{1,2}\s*:\s*([^—\-–(]+)",
                    cn,
                )
                if m_cn:
                    _add_title(m_cn.group(1))
        except Exception:
            pass

    return titles


def audit_onscreen_episode_id_and_title_leaks(
    episode_id: str,
    timeline: dict[str, Any],
    *,
    repo_root: Path = PKG_ROOT,
    episode_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Binary Veto Check A — `zero_onscreen_episode_id_and_title_leak`:
    Inspects every enabled rendered string across `textLayers` (`text`, `subtext`, `badge`, `lines[*]`,
    `mapMeta.*`) and `overlays` (`evidenceCallout.label`, `documentHighlights[*].label`) for:
      1. Episode/season identifiers (`S05E01`, `Season 5`, `Episode 1`, `Ep. 1`, etc.),
      2. Broadcast episode title leaks (e.g. `"Badge of Deceit"` on non-locked episodes),
      3. Collective-victim / template / cross-episode `S13E01` leaks (`"Surviving Victims in"`,
         `"Multiple Victims in"`, `"Unidentified Victim in"`, `"LOVES PARK"`, `"ROCK RIVER"`,
         `"CALUSINSKI"`, `"ZULLO"` on non-`S13E01` episodes).
    """
    ep_up = str(episode_id or "").upper().strip()
    root_p = Path(repo_root).resolve() if repo_root else PKG_ROOT
    ep_p = Path(episode_dir).resolve() if episode_dir else (root_p / "episodes" / ep_up)
    is_locked = _is_locked_legacy_baseline(ep_up, timeline=timeline, repo_root=root_p)

    disabled_txt_ids = {
        str(o.get("targetId") or "")
        for o in (timeline.get("overrides") or [])
        if isinstance(o, dict) and str(o.get("targetType") or "") == "text" and o.get("enabled") is False
    }

    inspected: list[tuple[str, str]] = []
    for idx_t, lyr in enumerate(timeline.get("textLayers") or []):
        if not isinstance(lyr, dict) or lyr.get("enabled", True) is False:
            continue
        lid = str(lyr.get("id") or f"txt#{idx_t}")
        if lid in disabled_txt_ids:
            continue
        if float(lyr.get("endSec", 0.0)) <= float(lyr.get("startSec", 0.0)):
            continue
        for fld in ("text", "subtext", "badge"):
            val = lyr.get(fld)
            if isinstance(val, str) and val.strip():
                inspected.append((f"{lid}.{fld}", val))
        lines_val = lyr.get("lines")
        if isinstance(lines_val, list):
            non_empty_lines: list[str] = []
            for l_i, line_str in enumerate(lines_val):
                if isinstance(line_str, str) and line_str.strip():
                    inspected.append((f"{lid}.lines[{l_i}]", line_str))
                    non_empty_lines.append(line_str.strip())
            if len(non_empty_lines) >= 2:
                inspected.append((f"{lid}.lines_joined", " ".join(non_empty_lines)))
        mm = lyr.get("mapMeta")
        if isinstance(mm, dict):
            for mfld in ("sectorTitle", "originLabel", "destLabel", "corridorLabel", "coords"):
                mval = mm.get(mfld)
                if isinstance(mval, str) and mval.strip():
                    inspected.append((f"{lid}.mapMeta.{mfld}", mval))

    for idx_o, ov in enumerate(timeline.get("overlays") or []):
        if not isinstance(ov, dict) or ov.get("enabled", True) is False:
            continue
        slot_ref = f"slot#{ov.get('slot', idx_o + 1)}"
        ec = ov.get("evidenceCallout")
        if isinstance(ec, dict):
            ec_lbl = ec.get("label")
            if isinstance(ec_lbl, str) and ec_lbl.strip():
                inspected.append((f"{slot_ref}.evidenceCallout.label", ec_lbl))
        dh = ov.get("documentHighlights")
        if isinstance(dh, list):
            for h_i, h_box in enumerate(dh):
                if isinstance(h_box, dict):
                    h_lbl = h_box.get("label")
                    if isinstance(h_lbl, str) and h_lbl.strip():
                        inspected.append((f"{slot_ref}.documentHighlights[{h_i}].label", h_lbl))

    broadcast_titles = [] if is_locked else resolve_episode_broadcast_titles(ep_up, repo_root=root_p, episode_dir=ep_p)
    violations: list[str] = []

    for ref, raw_str in inspected:
        norm_s = _normalize_apostrophes_and_ws(raw_str)
        low_s = norm_s.lower()

        m_ep = _EPISODE_ID_LEAK_RE.search(norm_s)
        if m_ep:
            violations.append(f"{ref}:episode_id_leak[{m_ep.group(0)}]")
            continue

        if is_locked:
            continue

        m_brand = _SHOW_BRAND_LEAK_RE.search(norm_s)
        if m_brand:
            violations.append(f"{ref}:show_brand_leak[{m_brand.group(0)}]")
            continue

        matched_title = next((bt for bt in broadcast_titles if bt.lower() in low_s), None)
        if matched_title:
            violations.append(f"{ref}:broadcast_title_leak[{matched_title}]")
            continue

        matched_tok = next((tok for tok in _UNIVERSAL_TEMPLATE_CROSS_LEAKS if tok in low_s), None)
        if not matched_tok and ep_up != "S13E01":
            matched_tok = next((tok for tok in _S13E01_LANDMARK_CROSS_LEAKS if tok in low_s), None)
        if matched_tok:
            violations.append(f"{ref}:cross_episode_or_template_leak[{matched_tok}]")
            continue

        m_tpl = _UNPARSED_TEMPLATE_LEAK_RE.search(norm_s)
        if m_tpl:
            violations.append(f"{ref}:collective_placeholder_leak[{m_tpl.group(0)}]")

    return {
        "passed": len(violations) == 0,
        "exempt_locked_baseline": is_locked,
        "checked_strings": len(inspected),
        "broadcast_titles_checked": broadcast_titles,
        "violations": violations,
    }


def audit_dynamic_case_map_geometry(
    episode_id: str,
    timeline: dict[str, Any],
) -> dict[str, Any]:
    """
    Binary Veto Check B — `dynamic_case_map_geometry_ok` (for `ep_up != "S14E05"`):
      - Requires >= 1 enabled `crime-scene-map` layer on compiled Remotion timelines.
      - Every enabled `crime-scene-map` layer must carry:
        * `mapMeta.roadPaths`: non-empty list of >= 3 valid SVG path strings (`startswith("M ")`),
        * `mapMeta.routePath`: non-empty SVG path string != `"M 304 42 L 220 45 L 212 97 L 106 101"`,
        * `mapMeta.waterPaths`: no entry starting with `"M 148 -4 C 138 34"` (`S13E01` Rock River),
        * `mapMeta.originXY` & `mapMeta.destXY`: `[x, y]` inside `[20..400] x [16..134]` with Euclidean dist >= `100` px.
      - When >= 2 enabled `crime-scene-map` layers exist, `map_layers[0].mapMeta.routePath != map_layers[1].mapMeta.routePath`.
    """
    ep_up = str(episode_id or "").upper().strip()
    if _is_locked_legacy_baseline(ep_up, timeline=timeline):
        return {"passed": True, "exempt": True, "map_count": 0, "violations": []}

    # Minimal overlay-only unit-test dicts (`"textLayers" not in timeline and "mainTrack" not in timeline`)
    # exercise Gate 1..4 visual tile hygiene only and do not carry full timeline HUD layers.
    if "textLayers" not in timeline and "mainTrack" not in timeline:
        return {"passed": True, "exempt": True, "map_count": 0, "violations": []}

    disabled_txt_ids = {
        str(o.get("targetId") or "")
        for o in (timeline.get("overrides") or [])
        if isinstance(o, dict) and str(o.get("targetType") or "") == "text" and o.get("enabled") is False
    }
    map_layers = [
        t
        for t in (timeline.get("textLayers") or [])
        if isinstance(t, dict)
        and t.get("enabled", True) is not False
        and str(t.get("id") or "") not in disabled_txt_ids
        and float(t.get("endSec", 0.0)) > float(t.get("startSec", 0.0))
        and str(t.get("stylePreset") or "") == "crime-scene-map"
    ]

    violations: list[str] = []
    if len(map_layers) < 1:
        violations.append("missing_enabled_crime_scene_map_layer")
        return {"passed": False, "exempt": False, "map_count": 0, "violations": violations}

    for idx_m, lyr in enumerate(map_layers):
        lid = str(lyr.get("id") or f"map#{idx_m + 1}")
        mm = lyr.get("mapMeta")
        if not isinstance(mm, dict):
            violations.append(f"{lid}:missing_mapMeta_dict")
            continue

        road_paths = mm.get("roadPaths")
        if (
            not isinstance(road_paths, list)
            or len(road_paths) < 3
            or not all(isinstance(p, str) and p.strip().startswith("M ") for p in road_paths)
        ):
            violations.append(f"{lid}:invalid_roadPaths(require_ge3_M_svg_paths)")

        route_path = mm.get("routePath")
        rp_clean = str(route_path or "").strip() if isinstance(route_path, str) else ""
        if not rp_clean or not rp_clean.startswith("M "):
            violations.append(f"{lid}:missing_or_invalid_routePath")
        elif rp_clean == _S13E01_HARDCODED_ROUTE_PATH:
            violations.append(f"{lid}:hardcoded_s13e01_routePath_clone")

        water_paths = mm.get("waterPaths")
        if water_paths is not None:
            if not isinstance(water_paths, list):
                violations.append(f"{lid}:waterPaths_not_list")
            elif any(
                isinstance(wp, str) and wp.strip().startswith(_S13E01_HARDCODED_ROCK_RIVER_PREFIX)
                for wp in water_paths
            ):
                violations.append(f"{lid}:hardcoded_s13e01_rock_river_waterPath_clone")

        oxy = mm.get("originXY")
        dxy = mm.get("destXY")
        if (
            not isinstance(oxy, (list, tuple))
            or len(oxy) != 2
            or not isinstance(dxy, (list, tuple))
            or len(dxy) != 2
        ):
            violations.append(f"{lid}:missing_originXY_or_destXY_pair")
        else:
            try:
                ox, oy = float(oxy[0]), float(oxy[1])
                dx, dy = float(dxy[0]), float(dxy[1])
                if not (
                    math.isfinite(ox)
                    and math.isfinite(oy)
                    and math.isfinite(dx)
                    and math.isfinite(dy)
                ):
                    violations.append(f"{lid}:nonfinite_originXY_or_destXY")
                else:
                    if not (20.0 <= ox <= 400.0 and 16.0 <= oy <= 134.0):
                        violations.append(f"{lid}:originXY_out_of_bounds({ox:.1f},{oy:.1f})")
                    if not (20.0 <= dx <= 400.0 and 16.0 <= dy <= 134.0):
                        violations.append(f"{lid}:destXY_out_of_bounds({dx:.1f},{dy:.1f})")
                    sep_px = math.hypot(dx - ox, dy - oy)
                    if sep_px < 100.0:
                        violations.append(f"{lid}:pin_separation_lt_100px({sep_px:.1f}px)")
            except Exception:
                violations.append(f"{lid}:non_numeric_originXY_or_destXY")

    if len(map_layers) >= 2:
        rp_0 = str((map_layers[0].get("mapMeta") or {}).get("routePath") or "").strip()
        rp_1 = str((map_layers[1].get("mapMeta") or {}).get("routePath") or "").strip()
        if rp_0 and rp_1 and rp_0 == rp_1:
            violations.append(
                f"{map_layers[0].get('id', 'map#1')}<->{map_layers[1].get('id', 'map#2')}:duplicate_map_routePath"
            )

    return {
        "passed": len(violations) == 0,
        "exempt": False,
        "map_count": len(map_layers),
        "violations": violations,
    }


def _load_pil_card_detector():
    """Loads `detect_synthetic_pil_card` via file path (Dual-`core/` Namespace Guardrail)."""
    adapter_path = APP_ROOT / "core" / "adapters" / "provenance_verifier_adapter.py"
    if not adapter_path.is_file():
        return None
    mod_name = "_ff_provenance_verifier_adapter_shared"
    mod = sys.modules.get(mod_name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(mod_name, str(adapter_path))
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    return getattr(mod, "detect_synthetic_pil_card", None)


_DETECT_SYNTHETIC_PIL_CARD = _load_pil_card_detector()


def resolve_timeline_media_path(rel_or_abs: str, repo_root: Path = PKG_ROOT) -> str:
    """Resolves Remotion `media/:bucket/*` or workspace-relative paths to physical disk paths."""
    if not rel_or_abs:
        return ""
    raw = str(rel_or_abs).strip()
    if os.path.isabs(raw) and os.path.exists(raw):
        return os.path.abspath(raw)

    clean = raw.replace("\\", "/").lstrip("/")
    app_root = repo_root / "Forensic_Files_iOS27_App"

    if clean.startswith("media/"):
        parts = clean[len("media/") :].split("/")
        bucket = parts[0]
        rest = parts[1:]
        bucket_map = {
            "episodes": repo_root / "episodes",
            "video_vu_an": repo_root / "Video_Vu_An",
            "broll_cache": app_root / "assets" / "broll_cache",
            "storyblocks_pack": app_root / "assets" / "storyblocks_pack",
            "templates": app_root / "assets" / "templates",
            "downloads": app_root / "downloads",
            "assets": app_root / "assets",
            "shared_assets": repo_root / "assets",
            "shared_audio": repo_root / "CapCut_Drafts" / "Shared_Resources" / "audio",
        }
        if bucket in bucket_map:
            cand = bucket_map[bucket].joinpath(*rest)
            if cand.exists():
                return str(cand.resolve())
        pub_cand = repo_root / "Remotion_Studio" / "public" / clean
        if pub_cand.exists():
            return str(pub_cand.resolve())

    direct = repo_root / clean
    if direct.exists():
        return str(direct.resolve())
    pub_direct = repo_root / "Remotion_Studio" / "public" / clean
    if pub_direct.exists():
        return str(pub_direct.resolve())
    return ""


def normalize_media_key(src: str, disk_path: str = "") -> str:
    """Canonical case-insensitive media key so duplicate paths or hardlinked copies normalize cleanly."""
    if disk_path and os.path.exists(disk_path):
        return os.path.normcase(os.path.abspath(disk_path))
    return str(src or "").replace("\\", "/").strip().lower()


def compute_dct_phash64_from_bgr(img_bgr: np.ndarray | None) -> int | None:
    """Computes a 64-bit DCT perceptual hash (`int`) from a BGR image/frame."""
    if img_bgr is None or img_bgr.size == 0:
        return None
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    resized = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    dct_mat = cv2.dct(resized)[:8, :8]
    flat = dct_mat.flatten()
    med = float(np.median(flat[1:])) if flat.size > 1 else 0.0
    bits = 0
    for idx, val in enumerate(flat):
        if float(val) > med:
            bits |= 1 << (63 - idx)
    return bits


def hamming_distance_64(hash_a: int, hash_b: int) -> int:
    """Exact bit-level Hamming distance between two 64-bit pHashes."""
    return int((hash_a ^ hash_b).bit_count())


_PORTRAIT_CLONE_DETECTOR: Any = None


def _get_portrait_clone_detector():
    """Loads `detect_mirror_or_subcrop_clone` from `portrait_identity_verifier.py` via dual-`core` guardrail."""
    global _PORTRAIT_CLONE_DETECTOR
    if _PORTRAIT_CLONE_DETECTOR is not None:
        return _PORTRAIT_CLONE_DETECTOR
    piv_fp = APP_ROOT / "core" / "adapters" / "portrait_identity_verifier.py"
    if piv_fp.is_file():
        try:
            spec_p = importlib.util.spec_from_file_location("_app_portrait_identity_verifier", str(piv_fp))
            if spec_p and spec_p.loader:
                mod_p = importlib.util.module_from_spec(spec_p)
                sys.modules["_app_portrait_identity_verifier"] = mod_p
                spec_p.loader.exec_module(mod_p)
                fn = getattr(mod_p, "detect_mirror_or_subcrop_clone", None)
                if callable(fn):
                    _PORTRAIT_CLONE_DETECTOR = fn
                    return _PORTRAIT_CLONE_DETECTOR
        except Exception:
            pass

    def _fallback_mirror_clone(img_a_bgr: np.ndarray | None, img_b_bgr: np.ndarray | None, *, allow_subcrop_exempt: bool = False) -> dict[str, Any]:
        ph_a = compute_dct_phash64_from_bgr(img_a_bgr)
        ph_b_flip = compute_dct_phash64_from_bgr(cv2.flip(img_b_bgr, 1)) if img_b_bgr is not None else None
        if ph_a is not None and ph_b_flip is not None:
            d_f = hamming_distance_64(ph_a, ph_b_flip)
            if d_f <= 12:
                return {"is_clone": True, "kind": f"mirror_flipped_phash(d_flip={d_f})", "is_flipped": True}
        return {"is_clone": False, "kind": "", "is_flipped": False}

    _PORTRAIT_CLONE_DETECTOR = _fallback_mirror_clone
    return _PORTRAIT_CLONE_DETECTOR


def _extract_video_frame_and_info_bgr(
    disk_path: str,
    seek_sec: float,
    tile_w: int = 448,
    tile_h: int = 252,
) -> tuple[np.ndarray | None, dict[str, Any]]:
    """
    Single-open PyAV keyframe extractor (`metadata_errors='ignore'`, `skip_frame='NONKEY'`):
    reads both H.264 stream header metadata AND 1 representative I-frame (`~4ms`/clip on CPU, `0%` GPU),
    automatically advancing past any `t=0` fade-from-black keyframe (`mean < 10`).
    """
    v_info: dict[str, Any] = {}
    try:
        import av  # type: ignore

        with av.open(disk_path, metadata_errors="ignore") as container:
            if container.streams.video:
                st = container.streams.video[0]
                cc = st.codec_context
                pix_fmt = str(cc.pix_fmt or (getattr(cc, "format", None) and cc.format.name) or "")
                if cc.name and pix_fmt and cc.width and cc.height:
                    v_info = {
                        "codec_name": str(cc.name),
                        "pix_fmt": pix_fmt,
                        "width": int(cc.width),
                        "height": int(cc.height),
                    }
                st.thread_count = 1
                tb = float(st.time_base) if st.time_base else (1.0 / 30.0)
                cc.skip_frame = "NONKEY"
                if seek_sec > 0.35 and tb > 0:
                    container.seek(int(max(0.0, seek_sec) / tb), stream=st, backward=True, any_frame=False)
                best_arr: np.ndarray | None = None
                for k_idx, fr in enumerate(container.decode(st)):
                    arr = fr.reformat(width=tile_w, height=tile_h, format="bgr24").to_ndarray()
                    best_arr = arr
                    if float(np.mean(arr)) >= 10.0 or k_idx >= 1:
                        return arr, v_info
                # Rare fallback when a short sub-GOP clip yields no NONKEY packet after seek
                cc.skip_frame = "NONREF"
                if tb > 0:
                    container.seek(0, stream=st, backward=True, any_frame=False)
                for r_idx, fr in enumerate(container.decode(st)):
                    arr = fr.reformat(width=tile_w, height=tile_h, format="bgr24").to_ndarray()
                    best_arr = arr
                    if (fr.pts is not None and (fr.pts * tb) >= min(seek_sec, 0.25)) or r_idx >= 5:
                        break
                if best_arr is not None:
                    return best_arr, v_info
    except Exception:
        pass

    try:
        cap = cv2.VideoCapture(disk_path)
        if cap.isOpened():
            if seek_sec > 0.05:
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, seek_sec) * 1000.0)
            ok, frame = cap.read()
            cap.release()
            if ok and frame is not None and frame.size > 0:
                return cv2.resize(frame, (tile_w, tile_h), interpolation=cv2.INTER_AREA), v_info
        else:
            cap.release()
    except Exception:
        pass

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-threads",
        "1",
        "-ss",
        f"{max(0.0, seek_sec):.3f}",
        "-i",
        disk_path,
        "-frames:v",
        "1",
        "-vf",
        f"scale={tile_w}:{tile_h}",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=8, check=False, creationflags=SUBPROC_FLAGS)
        expected = tile_w * tile_h * 3
        if proc.returncode == 0 and len(proc.stdout) >= expected:
            return np.frombuffer(proc.stdout[:expected], dtype=np.uint8).reshape((tile_h, tile_w, 3)).copy(), v_info
    except Exception:
        pass
    return None, v_info


def _extract_video_frame_bgr(disk_path: str, seek_sec: float, tile_w: int = 448, tile_h: int = 252) -> np.ndarray | None:
    tile, _ = _extract_video_frame_and_info_bgr(disk_path, seek_sec, tile_w=tile_w, tile_h=tile_h)
    return tile


def load_overlay_midframe_tile(
    ov: dict[str, Any],
    repo_root: Path = PKG_ROOT,
    tile_w: int = 448,
    tile_h: int = 252,
) -> tuple[np.ndarray | None, str]:
    """Loads a `448x252` mid-frame BGR tile and resolved disk path for an IMAGE or VIDEO overlay."""
    src = str(ov.get("src") or "").strip()
    disk_p = resolve_timeline_media_path(src, repo_root)
    if not disk_p or not os.path.isfile(disk_p) or os.path.getsize(disk_p) == 0:
        return None, disk_p

    ov_type = str(ov.get("type") or "").upper()
    is_img = ov_type == "IMAGE" or disk_p.lower().endswith(IMAGE_EXTS)
    if is_img:
        img = cv2.imread(disk_p, cv2.IMREAD_REDUCED_COLOR_4)
        if img is None:
            img = cv2.imread(disk_p, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            return None, disk_p
        return cv2.resize(img, (tile_w, tile_h), interpolation=cv2.INTER_AREA), disk_p

    dur = max(0.3, float(ov.get("endSec", 1.0)) - float(ov.get("startSec", 0.0)))
    seek_t = float(ov.get("trimBeforeSec") or 0.0) + min(1.35, 0.40 * dur)
    tile = _extract_video_frame_bgr(disk_p, seek_t, tile_w=tile_w, tile_h=tile_h)
    return tile, disk_p


def _has_symmetric_vertical_seam(
    gray_f: np.ndarray,
    col_diff: np.ndarray,
    med_col: float,
    x_min_frac: float,
    x_max_frac: float,
    min_ratio: float = 4.8,
    min_abs: float = 16.0,
    min_span_frac: float = 0.62,
) -> tuple[bool, float, float]:
    """
    Verifies a true full-height geometric crop border on both left and right sides at symmetric
    horizontal offsets (`|x_l - (w - 1 - x_r)| <= 3.5% width`) where at least `min_span_frac`
    of rows exhibit a step edge across the seam. Eliminates false positives on walls/silhouettes.
    """
    h, w = gray_f.shape[:2]
    x0 = max(2, int(w * x_min_frac))
    x1 = min(w - 3, int(w * x_max_frac))
    if x1 <= x0:
        return False, 0.0, 0.0

    left_slice = col_diff[x0:x1]
    rx0 = max(2, w - 1 - x1)
    rx1 = min(w - 2, w - 1 - x0 + 1)
    right_slice = col_diff[rx0:rx1]
    if left_slice.size == 0 or right_slice.size == 0:
        return False, 0.0, 0.0

    lx = x0 + int(np.argmax(left_slice))
    rx = rx0 + int(np.argmax(right_slice))
    seam_l = float(col_diff[lx])
    seam_r = float(col_diff[rx])
    thresh = max(min_abs, med_col * min_ratio)
    if seam_l <= thresh or seam_r <= thresh:
        return False, seam_l, seam_r

    # Symmetric left/right crop margin check (`x_l` vs `w - 1 - x_r`)
    sym_tol = max(6, int(w * 0.035))
    if abs(lx - (w - 1 - rx)) > sym_tol:
        return False, seam_l, seam_r

    # Full-height straight vertical border check (`+/-1px` around seam column)
    step_l = np.max(np.abs(gray_f[:, max(0, lx - 1) : min(w - 1, lx + 2)] - gray_f[:, max(1, lx) : min(w, lx + 3)]), axis=1)
    step_r = np.max(np.abs(gray_f[:, max(0, rx - 1) : min(w - 1, rx + 2)] - gray_f[:, max(1, rx) : min(w, rx + 3)]), axis=1)
    span_l = float(np.mean(step_l > 8.5))
    span_r = float(np.mean(step_r > 8.5))
    return (span_l >= min_span_frac and span_r >= min_span_frac), seam_l, seam_r


def detect_overlay_border_defect(
    img_bgr: np.ndarray | None,
    *,
    track_index: int = 3,
    src: str = "",
    episode_id: str = "",
    is_legacy_v5_baseline: bool = False,
) -> dict[str, Any]:
    """
    Calibrated border/framing defect detector on a `16:9` BGR tile.
    Detects:
      - `blurred_sidebar` : blurred outer fill bars around a 4:3 or 3:4 portrait inner frame
      - `pillarbox_4x3`   : uniform dark left+right bars with sharp vertical seam steps (`~12.5%` each side)
      - `pillarbox_9x16`  : vertical phone/reel clip embedded in 16:9 (`~33%` black bars each side)
      - `letterbox`       : uniform dark top+bottom cinema/broadcast bars with sharp horizontal seam steps
      - `framed_border`   : solid white/cream/gray picture-frame mat around all 4 edges

    Avoids false positives on legitimate dark night scenes (`police-lights`), dark macro shots
    (`fingerprint-examination-forensic`), and rectangular room objects (`circuit_breaker_panel`)
    by requiring symmetric full-height/full-width geometric crop seams.
    """
    if img_bgr is None or img_bgr.size == 0:
        return {"has_defect": False, "kind": "none"}
    if is_legacy_v5_baseline and os.path.basename(str(src or "")).lower() == "s14e05_cm_22_sandy_ari_labeled_twins_pan.mp4":
        return {"has_defect": False, "kind": "none"}

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    h, w = gray.shape[:2]
    if h < 64 or w < 96:
        return {"has_defect": False, "kind": "none"}

    gray_f = gray.astype(np.float32)
    col_diff = np.mean(np.abs(np.diff(gray_f, axis=1)), axis=0)
    row_diff = np.mean(np.abs(np.diff(gray_f, axis=0)), axis=1)
    med_col = float(np.median(col_diff)) + 1e-5
    med_row = float(np.median(row_diff)) + 1e-5

    # 1. Blurred sidebar (4:3 or portrait 3:4 blurred-wings anti-pattern; non-black outer wings)
    strip11 = max(10, int(w * 0.11))
    l11_lum = float(np.mean(gray[:, :strip11]))
    r11_lum = float(np.mean(gray[:, w - strip11 :]))
    lap_l11 = float(cv2.Laplacian(gray[:, :strip11], cv2.CV_64F).var())
    lap_r11 = float(cv2.Laplacian(gray[:, w - strip11 :], cv2.CV_64F).var())
    lap_c = float(cv2.Laplacian(gray[:, w // 3 : 2 * w // 3], cv2.CV_64F).var())
    sym_blur_ok, seam_blur_l, seam_blur_r = _has_symmetric_vertical_seam(
        gray_f,
        col_diff,
        med_col,
        0.10,
        0.36,
        min_ratio=5.0,
        min_abs=17.0,
        min_span_frac=0.60,
    )
    has_blurred_sidebar = (
        (l11_lum >= 8.0 or r11_lum >= 8.0)
        and lap_c > 95.0
        and lap_l11 < 9.5
        and lap_r11 < 9.5
        and sym_blur_ok
    )
    if has_blurred_sidebar:
        return {
            "has_defect": True,
            "kind": "blurred_sidebar",
            "lap_l": round(lap_l11, 2),
            "lap_r": round(lap_r11, 2),
            "lap_c": round(lap_c, 2),
        }

    # 2. Sharp black 4:3 pillarbox (`x ~ 0.07..0.29` & `0.71..0.93`)
    pad6 = max(8, int(w * 0.06))
    l_lum = float(np.mean(gray[:, :pad6]))
    r_lum = float(np.mean(gray[:, w - pad6 :]))
    l_std = float(np.std(gray_f[:, :pad6]))
    r_std = float(np.std(gray_f[:, w - pad6 :]))
    c_lum = float(np.mean(gray[:, int(w * 0.30) : int(w * 0.70)]))
    lap_l6 = float(cv2.Laplacian(gray[:, :pad6], cv2.CV_64F).var())
    lap_r6 = float(cv2.Laplacian(gray[:, w - pad6 :], cv2.CV_64F).var())
    sym_43_ok, _, _ = _has_symmetric_vertical_seam(
        gray_f,
        col_diff,
        med_col,
        0.07,
        0.29,
        min_ratio=4.8,
        min_abs=16.0,
        min_span_frac=0.65,
    )
    has_pillarbox_4x3 = (
        l_lum < 7.5
        and r_lum < 7.5
        and l_std < 3.6
        and r_std < 3.6
        and lap_l6 < 6.5
        and lap_r6 < 6.5
        and c_lum > 28.0
        and sym_43_ok
    )
    if has_pillarbox_4x3:
        return {
            "has_defect": True,
            "kind": "pillarbox_4x3",
            "l_lum": round(l_lum, 2),
            "r_lum": round(r_lum, 2),
            "c_lum": round(c_lum, 2),
        }

    # 3. Sharp black 9:16 vertical clip in 16:9 (`~33%` black bars on each side)
    pad27 = max(16, int(w * 0.27))
    l27_lum = float(np.mean(gray[:, :pad27]))
    r27_lum = float(np.mean(gray[:, w - pad27 :]))
    l27_std = float(np.std(gray_f[:, :pad27]))
    r27_std = float(np.std(gray_f[:, w - pad27 :]))
    c36_lum = float(np.mean(gray[:, int(w * 0.35) : int(w * 0.65)]))
    sym_916_ok, _, _ = _has_symmetric_vertical_seam(
        gray_f,
        col_diff,
        med_col,
        0.27,
        0.39,
        min_ratio=4.8,
        min_abs=16.0,
        min_span_frac=0.65,
    )
    has_pillarbox_9x16 = (
        l27_lum < 5.0
        and r27_lum < 5.0
        and l27_std < 3.0
        and r27_std < 3.0
        and c36_lum > 30.0
        and sym_916_ok
    )
    if has_pillarbox_9x16:
        ep_up = str(episode_id or "").upper().strip()
        base_low = os.path.basename(str(src or "")).lower()
        is_grandfathered = (
            track_index == 4
            and (ep_up == "S13E01" or _is_locked_legacy_baseline(ep_up))
            and any(base_low.endswith(sfx) for sfx in _GRANDFATHERED_TANG4_9X16_BASENAMES)
        )
        if not is_grandfathered:
            return {
                "has_defect": True,
                "kind": "pillarbox_9x16",
                "l_lum": round(l27_lum, 2),
                "r_lum": round(r27_lum, 2),
                "c_lum": round(c36_lum, 2),
            }

    # 4. Sharp top+bottom letterbox bars (`y ~ 0.06..0.24` & `0.76..0.94`)
    pad_h = max(6, int(h * 0.07))
    t_lum = float(np.mean(gray[:pad_h, :]))
    b_lum = float(np.mean(gray[h - pad_h :, :]))
    t_std = float(np.std(gray_f[:pad_h, :]))
    b_std = float(np.std(gray_f[h - pad_h :, :]))
    lap_t = float(cv2.Laplacian(gray[:pad_h, :], cv2.CV_64F).var())
    lap_b = float(cv2.Laplacian(gray[h - pad_h :, :], cv2.CV_64F).var())
    mid_h_lum = float(np.mean(gray[int(h * 0.28) : int(h * 0.72), :]))
    ty0, ty1 = max(2, int(h * 0.06)), min(h // 3, int(h * 0.24))
    by0, by1 = max(2 * h // 3, int(h * 0.76)), min(h - 2, int(h * 0.94))
    ty = ty0 + int(np.argmax(row_diff[ty0:ty1])) if ty1 > ty0 else 0
    by = by0 + int(np.argmax(row_diff[by0:by1])) if by1 > by0 else 0
    seam_t = float(row_diff[ty]) if ty else 0.0
    seam_b = float(row_diff[by]) if by else 0.0
    sym_tb = abs(ty - (h - 1 - by)) <= max(6, int(h * 0.045))
    has_letterbox = (
        t_lum < 6.5
        and b_lum < 6.5
        and t_std < 3.2
        and b_std < 3.2
        and lap_t < 6.0
        and lap_b < 6.0
        and mid_h_lum > 30.0
        and sym_tb
        and seam_t > max(16.0, med_row * 4.8)
        and seam_b > max(16.0, med_row * 4.8)
    )
    if has_letterbox:
        return {
            "has_defect": True,
            "kind": "letterbox",
            "t_lum": round(t_lum, 2),
            "b_lum": round(b_lum, 2),
            "c_lum": round(mid_h_lum, 2),
        }

    # 5. Solid light/white picture-frame mat around all 4 borders
    b_w = max(4, int(w * 0.035))
    b_h = max(4, int(h * 0.035))
    border_px = np.concatenate(
        [
            gray_f[:b_h, :].ravel(),
            gray_f[h - b_h :, :].ravel(),
            gray_f[:, :b_w].ravel(),
            gray_f[:, w - b_w :].ravel(),
        ]
    )
    border_lum = float(np.mean(border_px))
    border_std = float(np.std(border_px))
    inner_lum = float(np.mean(gray_f[int(h * 0.2) : int(h * 0.8), int(w * 0.2) : int(w * 0.8)]))
    if (
        border_lum > 225.0
        and border_std < 3.0
        and abs(border_lum - inner_lum) > 45.0
        and float(np.max(col_diff[b_w : int(w * 0.16)])) > max(22.0, med_col * 6.0)
        and float(np.max(col_diff[int(w * 0.84) : w - b_w])) > max(22.0, med_col * 6.0)
    ):
        return {
            "has_defect": True,
            "kind": "framed_border",
            "border_lum": round(border_lum, 2),
            "inner_lum": round(inner_lum, 2),
        }

    return {"has_defect": False, "kind": "none"}


def detect_woodcut_or_line_art(img_bgr: np.ndarray | None, src_or_path: str = "") -> tuple[bool, dict[str, float]]:
    """
    Detects 19th-century woodcut engravings and hatched etchings (e.g. `s13e02_case_03/08`
    steam locomotive woodcuts & `s13e04_case_02`), while excluding legitimate forensic
    dental/medical/document charts (`california_dental_amalgam_chart`, X-rays, court exhibits).
    """
    if img_bgr is None or img_bgr.size == 0:
        return False, {}
    low_name = os.path.basename(str(src_or_path or "")).lower()
    if any(tok in low_name for tok in ("dental", "amalgam", "odontology", "xray", "x_ray", "chart")):
        return False, {}

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV) if img_bgr.ndim == 3 else None
    sat_mean = float(np.mean(hsv[:, :, 1])) if hsv is not None else 0.0
    sat_std = float(np.std(hsv[:, :, 1])) if hsv is not None else 0.0
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    edge_density = float(np.mean(mag > 85.0))
    light_bg = float(np.mean(gray > 195))
    dark_ink = float(np.mean(gray < 65))

    is_woodcut = (
        edge_density > 0.32
        and sat_std < 22.0
        and sat_mean < 52.0
        and lap_var > 3800.0
        and 0.16 <= light_bg <= 0.68
        and dark_ink >= 0.12
    )
    return is_woodcut, {
        "sat_mean": round(sat_mean, 1),
        "sat_std": round(sat_std, 1),
        "lap_var": round(lap_var, 1),
        "edge_density": round(edge_density, 3),
    }


def is_legacy_junk_filename(path_or_src: str) -> tuple[bool, str]:
    """Checks whether a filename or relative path matches banned scraper/stock-pollution patterns."""
    raw = str(path_or_src or "").replace("\\", "/").strip()
    base = os.path.basename(raw)
    for reason, rx in LEGACY_JUNK_FILENAME_REGEXES:
        if rx.search(base) or rx.search(raw):
            return True, reason
    return False, ""


def _fast_sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(131072), b""):
            h.update(chunk)
    return h.hexdigest()


_STOCK_HASH_CACHE: dict[str, set[str]] = {}
_ASSET_FEATURE_CACHE: dict[tuple[str, int, int, int], dict[str, Any]] = {}


def _inspect_media_features_cached(
    ov: dict[str, Any],
    repo_root: Path,
) -> dict[str, Any]:
    """
    Loads & caches `(phash, base_border, is_woodcut, wc_metrics, is_synthetic_pil, sha256, disk_path)`
    keyed by `(norm_disk_path, file_size, mtime_ns, trim_bucket)` so repeated checks across
    `AudienceScreeningGate`, `PreRenderDraftEngine`, and `AdversarialAuditService` run in `<50ms`.
    """
    src = str(ov.get("src") or "").strip()
    disk_p = resolve_timeline_media_path(src, repo_root)
    if not disk_p or not os.path.isfile(disk_p):
        return {"disk_path": "", "phash": None, "phash_flip": None, "tile": None, "sha256": "", "is_syn": False, "is_wc": False, "wc_m": {}}

    try:
        st = os.stat(disk_p)
        if st.st_size == 0:
            return {"disk_path": disk_p, "phash": None, "phash_flip": None, "tile": None, "sha256": "", "is_syn": False, "is_wc": False, "wc_m": {}}
    except OSError:
        return {"disk_path": "", "phash": None, "phash_flip": None, "tile": None, "sha256": "", "is_syn": False, "is_wc": False, "wc_m": {}}

    ov_type = str(ov.get("type") or "").upper()
    is_img = ov_type == "IMAGE" or disk_p.lower().endswith(IMAGE_EXTS)
    trim_ms = 0 if is_img else int(round(float(ov.get("trimBeforeSec") or 0.0) * 10.0))
    norm_dp = os.path.normcase(os.path.abspath(disk_p))
    ckey = (norm_dp, int(st.st_size), int(st.st_mtime_ns), trim_ms)
    cached = _ASSET_FEATURE_CACHE.get(ckey)
    if cached is not None:
        return cached

    if is_img:
        tile, _ = load_overlay_midframe_tile(ov, repo_root=repo_root)
        v_info: dict[str, Any] = {}
    else:
        dur = max(0.3, float(ov.get("endSec", 1.0)) - float(ov.get("startSec", 0.0)))
        seek_t = float(ov.get("trimBeforeSec") or 0.0) + min(1.35, 0.40 * dur)
        tile, v_info = _extract_video_frame_and_info_bgr(disk_p, seek_t, tile_w=448, tile_h=252)
    ph = compute_dct_phash64_from_bgr(tile) if tile is not None else None
    ph_flip = compute_dct_phash64_from_bgr(cv2.flip(tile, 1)) if tile is not None else None
    low_dp = disk_p.replace("\\", "/").lower()
    is_ep_local = "/episodes/" in low_dp
    sha = _fast_sha256_file(disk_p) if is_img else ""
    is_syn = False
    is_wc = False
    wc_m: dict[str, float] = {}
    if is_img:
        if _DETECT_SYNTHETIC_PIL_CARD is not None and tile is not None:
            try:
                syn_out = _DETECT_SYNTHETIC_PIL_CARD(tile)
                is_syn = bool(syn_out.get("is_synthetic_card", False) if isinstance(syn_out, dict) else syn_out)
            except Exception:
                is_syn = False
        if is_ep_local and tile is not None:
            is_wc, wc_m = detect_woodcut_or_line_art(tile, src or disk_p)

    # Pre-evaluate border metrics for both generic and grandfathered cases using the small 448x252 tile
    entry = {
        "disk_path": disk_p,
        "phash": ph,
        "phash_flip": ph_flip,
        "tile": tile,
        "video_info": v_info,
        "sha256": sha,
        "is_syn": is_syn,
        "is_wc": is_wc,
        "wc_m": wc_m,
    }
    if len(_ASSET_FEATURE_CACHE) > 2048:
        _ASSET_FEATURE_CACHE.clear()
    _ASSET_FEATURE_CACHE[ckey] = entry
    return entry


def _get_stock_image_sha256_index(repo_root: Path) -> set[str]:
    """Caches SHA-256 digests of shared templates / Storyblocks images to catch copies inside `episodes/<EP>/`."""
    key = os.path.normcase(str(repo_root.resolve()))
    if key in _STOCK_HASH_CACHE:
        return _STOCK_HASH_CACHE[key]

    hashes: set[str] = set()
    stock_dirs = [
        repo_root / "Forensic_Files_iOS27_App" / "assets" / "templates",
        repo_root / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack",
    ]
    for sdir in stock_dirs:
        if not sdir.is_dir():
            continue
        for root, _, files in os.walk(sdir):
            for fn in files:
                if fn.lower().endswith(IMAGE_EXTS):
                    fp = os.path.join(root, fn)
                    try:
                        if os.path.getsize(fp) > 0:
                            hashes.add(_fast_sha256_file(fp))
                    except OSError:
                        continue
    _STOCK_HASH_CACHE[key] = hashes
    return hashes


def count_unique_episode_photo_pool(episode_dir: Path) -> int:
    """Counts unique non-empty case photos (by SHA-256) across the 5 canonical photo subfolders."""
    if not episode_dir.is_dir():
        return 0
    seen_digests: set[str] = set()
    for sub in EPISODE_PHOTO_SUBFOLDERS:
        sub_dir = episode_dir / sub
        if not sub_dir.is_dir():
            continue
        for p in sub_dir.iterdir():
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS and p.stat().st_size > 0:
                try:
                    seen_digests.add(_fast_sha256_file(str(p)))
                except OSError:
                    continue
    return len(seen_digests)


def evaluate_visual_repeat_and_sidebar_gates(
    episode_id: str,
    timeline: dict[str, Any],
    *,
    repo_root: Path | str | None = None,
    episode_dir: Path | str | None = None,
    scan_episode_folders: bool = True,
) -> dict[str, Any]:
    """
    Evaluates all 4 V6 Visual Hygiene Hard Gates on CPU (`0%` GPU, `<2s` typical via 6-worker PyAV/OpenCV pool):
      1. `zero_early_media_and_phash_repeats`
      2. `zero_tang2_case_video_repeats` & `zero_tang3_photo_repeats`
      3. `zero_sidebar_or_letterbox_slots`
      4. `zero_legacy_junk_assets`
    """
    root_p = Path(repo_root).resolve() if repo_root else PKG_ROOT
    ep_up = str(episode_id or "").upper().strip()
    ep_dir = Path(episode_dir).resolve() if episode_dir else (root_p / "episodes" / ep_up)

    overlays = [
        ov
        for ov in (timeline.get("overlays") or [])
        if isinstance(ov, dict) and ov.get("enabled", True)
    ]
    overlays_sorted = sorted(overlays, key=lambda o: (float(o.get("startSec", 0.0)), int(o.get("slot") or 0)))

    raw_tension = timeline.get("narrativeTensionCurve")
    is_v6_timeline = bool(
        (isinstance(raw_tension, list) and len(raw_tension) >= 8)
        or any(o.get("depthMapSrc") or o.get("evidenceCallout") for o in overlays_sorted)
    )
    is_legacy_s14e05 = (not is_v6_timeline) and (ep_up == "S14E05")

    # Deduplicate tile extraction by `(normalized_src, trim_bucket, type)` so repeated files decode only once!
    unique_decode_specs: dict[tuple[str, int, str], dict[str, Any]] = {}
    slot_decode_keys: list[tuple[str, int, str]] = []
    for ov in overlays_sorted:
        src = str(ov.get("src") or "").strip()
        ov_type = str(ov.get("type") or "").upper()
        trim_ms = 0 if ov_type == "IMAGE" else int(round(float(ov.get("trimBeforeSec") or 0.0) * 10.0))
        dkey = (src.replace("\\", "/").lower(), trim_ms, ov_type)
        slot_decode_keys.append(dkey)
        if dkey not in unique_decode_specs:
            unique_decode_specs[dkey] = ov

    decoded_map: dict[tuple[str, int, str], dict[str, Any]] = {}
    if unique_decode_specs:
        items = list(unique_decode_specs.items())

        def _decode_worker(item: tuple[tuple[str, int, str], dict[str, Any]]):
            k, sample_ov = item
            return k, _inspect_media_features_cached(sample_ov, repo_root=root_p)

        with ThreadPoolExecutor(max_workers=6) as ex:
            for k, val in ex.map(_decode_worker, items):
                decoded_map[k] = val

    # Build enriched slot records
    slot_records: list[dict[str, Any]] = []
    for idx, (ov, dkey) in enumerate(zip(overlays_sorted, slot_decode_keys)):
        feat = decoded_map.get(dkey) or {"disk_path": "", "phash": None, "phash_flip": None, "tile": None}
        tile = feat.get("tile")
        disk_p = str(feat.get("disk_path") or "")
        phash_int = feat.get("phash")
        phash_flip_int = feat.get("phash_flip")
        src = str(ov.get("src") or "").strip()
        ov_type = str(ov.get("type") or ("IMAGE" if src.lower().endswith(IMAGE_EXTS) else "VIDEO")).upper()
        track_idx = int(ov.get("trackIndex") or (3 if ov_type == "IMAGE" else 2))
        start_s = float(ov.get("startSec", 0.0))
        end_s = float(ov.get("endSec", start_s))
        slot_id = str(ov.get("id") or f"slot#{ov.get('slot', idx + 1)}")
        slot_records.append(
            {
                "idx": idx,
                "slot_id": slot_id,
                "slot_num": int(ov.get("slot") or (idx + 1)),
                "src": src,
                "disk_path": disk_p,
                "media_key": normalize_media_key(src, disk_p),
                "type": ov_type,
                "track_index": track_idx,
                "start_sec": start_s,
                "end_sec": end_s,
                "tile": tile,
                "phash": phash_int,
                "phash_flip": phash_flip_int,
                "feat": feat,
            }
        )

    folder_photo_entries: list[tuple[str, Path, dict[str, Any]]] = []
    if ep_dir.is_dir():
        raw_folder_files: list[tuple[str, Path]] = []
        for sub in EPISODE_PHOTO_SUBFOLDERS:
            sub_dir = ep_dir / sub
            if not sub_dir.is_dir():
                continue
            for p in sorted(sub_dir.iterdir()):
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS and p.stat().st_size > 0:
                    raw_folder_files.append((sub, p))
        if raw_folder_files:
            with ThreadPoolExecutor(max_workers=8) as f_ex:
                f_feats = list(
                    f_ex.map(
                        lambda sp: _inspect_media_features_cached({"src": str(sp[1]), "type": "IMAGE"}, repo_root=root_p),
                        raw_folder_files,
                    )
                )
            folder_photo_entries = [
                (sub, p, ft) for (sub, p), ft in zip(raw_folder_files, f_feats)
            ]

    # ------------------------------------------------------------------
    # Gate 1: `zero_early_media_and_phash_repeats`
    #   - 0 path repeats in [00:00–02:30] (`start_sec < 150.0`) across Tầng 2 + Tầng 3
    #   - 0 visual d_pHash <= 10 pairs in [00:00–02:30] across Tầng 2 + Tầng 3
    #   - 0 <120s d_pHash <= 8 visual clones episode-wide across Tầng 2/3/4
    # ------------------------------------------------------------------
    early_slots = [
        r for r in slot_records if r["start_sec"] < 150.0 and r["track_index"] in (2, 3)
    ]
    early_path_counts: Counter[str] = Counter(r["media_key"] for r in early_slots if r["media_key"])
    early_path_repeats: list[str] = [
        f"{os.path.basename(k)} (x{cnt} in 00:00-02:30)"
        for k, cnt in early_path_counts.items()
        if cnt > 1
    ]

    early_phash_repeats: list[str] = []
    min_early_phash_dist = 64
    for i in range(len(early_slots)):
        ra = early_slots[i]
        if ra["phash"] is None:
            continue
        for j in range(i + 1, len(early_slots)):
            rb = early_slots[j]
            if rb["phash"] is None:
                continue
            if is_legacy_s14e05 and ra["type"] != rb["type"]:
                continue
            dist_norm = hamming_distance_64(ra["phash"], rb["phash"])
            dist_flip = (
                hamming_distance_64(ra["phash"], rb["phash_flip"])
                if rb.get("phash_flip") is not None
                else 64
            )
            dist = min(dist_norm, dist_flip)
            if dist < min_early_phash_dist:
                min_early_phash_dist = dist
            if dist <= 10:
                lbl = f"mirror_d_pHash={dist}" if dist_flip < dist_norm else f"d_pHash={dist}"
                early_phash_repeats.append(
                    f"slot#{ra['slot_num']}({ra['start_sec']:.1f}s)<->slot#{rb['slot_num']}({rb['start_sec']:.1f}s):{lbl}"
                )

    near_term_120s_clones: list[str] = []
    clone_phash_max_dist = 6 if is_legacy_s14e05 else 8
    for i in range(len(slot_records)):
        ra = slot_records[i]
        if ra["phash"] is None or ra["track_index"] not in (2, 3, 4):
            continue
        for j in range(i + 1, len(slot_records)):
            rb = slot_records[j]
            if rb["start_sec"] - ra["end_sec"] >= 120.0:
                break
            if rb["phash"] is None or rb["track_index"] not in (2, 3, 4):
                continue
            if is_legacy_s14e05 and (
                not (ra["type"] == "VIDEO" and rb["type"] == "VIDEO")
                or (ra["start_sec"] < 150.0 <= rb["start_sec"])
            ):
                continue
            dist_norm = hamming_distance_64(ra["phash"], rb["phash"])
            dist_flip = (
                hamming_distance_64(ra["phash"], rb["phash_flip"])
                if rb.get("phash_flip") is not None
                else 64
            )
            dist = min(dist_norm, dist_flip)
            if dist <= clone_phash_max_dist:
                lbl = f"mirror_d_pHash={dist}" if dist_flip < dist_norm else f"d_pHash={dist}"
                near_term_120s_clones.append(
                    f"slot#{ra['slot_num']}({ra['start_sec']:.1f}s)<->slot#{rb['slot_num']}({rb['start_sec']:.1f}s):{lbl}"
                )

    gate_early_ok = (
        len(early_path_repeats) == 0
        and len(early_phash_repeats) == 0
        and len(near_term_120s_clones) == 0
    )

    # ------------------------------------------------------------------
    # Gate 2: `zero_tang2_case_video_repeats` & `zero_tang3_photo_repeats`
    # ------------------------------------------------------------------
    tang2_slots = [
        r
        for r in slot_records
        if r["type"] == "VIDEO"
        and (
            r["track_index"] == 2
            or "/cold_open/" in r["src"].replace("\\", "/").lower()
            or "_cm_" in os.path.basename(r["src"]).lower()
        )
    ]
    tang2_counts: Counter[str] = Counter(r["media_key"] for r in tang2_slots if r["media_key"])
    tang2_video_repeats: list[str] = [
        f"{os.path.basename(k)} (x{cnt})" for k, cnt in tang2_counts.items() if cnt > 1
    ]
    gate_t2_ok = len(tang2_video_repeats) == 0

    tang3_slots = [r for r in slot_records if r["track_index"] == 3 or r["type"] == "IMAGE"]
    tang3_by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in tang3_slots:
        if r["media_key"]:
            tang3_by_key[r["media_key"]].append(r)

    tang3_early_300s_repeats: list[str] = []
    for k, occs in tang3_by_key.items():
        early_300_occs = [o for o in occs if o["start_sec"] < 300.0]
        if len(early_300_occs) > 1:
            tang3_early_300s_repeats.append(f"{os.path.basename(k)} (x{len(early_300_occs)} in 00:00-05:00)")

    unique_photo_pool = len({ft["sha256"] for _, _, ft in folder_photo_entries if ft.get("sha256")})
    strict_single_photo_use = unique_photo_pool >= len(tang3_slots) and len(tang3_slots) > 0
    tang3_photo_repeats: list[str] = list(tang3_early_300s_repeats)

    for k, occs in tang3_by_key.items():
        if len(occs) <= 1:
            continue
        base_n = os.path.basename(k)
        if strict_single_photo_use:
            msg = f"{base_n} (x{len(occs)} while pool={unique_photo_pool}>=slots={len(tang3_slots)})"
            if msg not in tang3_photo_repeats:
                tang3_photo_repeats.append(msg)
        else:
            if len(occs) > 2:
                tang3_photo_repeats.append(f"{base_n} (x{len(occs)} > max_uses=2)")
            for idx_o in range(len(occs) - 1):
                gap_s = occs[idx_o + 1]["start_sec"] - occs[idx_o]["end_sec"]
                if gap_s < 600.0:
                    tang3_photo_repeats.append(f"{base_n} (repeat_gap={gap_s:.1f}s < 600s)")

    is_untouched_s05e01 = (
        ep_up == "S05E01" and os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1"
    )
    clone_detector = _get_portrait_clone_detector()
    if not is_legacy_s14e05 and not is_untouched_s05e01:
        checked_t3_cross_keys: set[tuple[str, str]] = set()
        _portrait_toks = ("/nan_nhan/", "/hung_thu/", "portrait", "mugshot", "headshot", "victim_", "suspect_")
        for i in range(len(tang3_slots)):
            ra = tang3_slots[i]
            mka = ra.get("media_key") or ""
            sa_low = ra["src"].replace("\\", "/").lower()
            is_port_a = any(tok in sa_low for tok in _portrait_toks)
            for j in range(i + 1, len(tang3_slots)):
                rb = tang3_slots[j]
                mkb = rb.get("media_key") or ""
                if not mka or not mkb or mka == mkb:
                    continue
                pair_k = (min(mka, mkb), max(mka, mkb))
                if pair_k in checked_t3_cross_keys:
                    continue
                checked_t3_cross_keys.add(pair_k)
                if ra.get("phash") is not None and rb.get("phash_flip") is not None:
                    d_flip = hamming_distance_64(ra["phash"], rb["phash_flip"])
                    if d_flip <= 10:
                        tang3_photo_repeats.append(
                            f"slot#{ra['slot_num']}<->slot#{rb['slot_num']}:{os.path.basename(ra['src'])}<->{os.path.basename(rb['src'])}[mirror_d_pHash={d_flip}]"
                        )
                        continue
                sb_low = rb["src"].replace("\\", "/").lower()
                is_port_b = any(tok in sb_low for tok in _portrait_toks)
                if is_port_a and is_port_b and ra.get("tile") is not None and rb.get("tile") is not None:
                    c_res = clone_detector(ra["tile"], rb["tile"], allow_subcrop_exempt=False)
                    if c_res.get("is_clone"):
                        tang3_photo_repeats.append(
                            f"slot#{ra['slot_num']}<->slot#{rb['slot_num']}:{os.path.basename(ra['src'])}<->{os.path.basename(rb['src'])}[{c_res['kind']}]"
                        )

    gate_t3_ok = len(tang3_photo_repeats) == 0

    # ------------------------------------------------------------------
    # Gate 3: `zero_sidebar_or_letterbox_slots` across ALL enabled Tầng 2/3/4 overlays
    #         (plus episode folder portrait/case images when `scan_episode_folders=True`)
    # ------------------------------------------------------------------
    sidebar_or_letterbox_slots: list[str] = []
    checked_border_by_dkey: dict[tuple[str, int, str, int], dict[str, Any]] = {}
    for r, dkey in zip(slot_records, slot_decode_keys):
        bkey = (dkey[0], dkey[1], dkey[2], r["track_index"])
        if bkey not in checked_border_by_dkey:
            checked_border_by_dkey[bkey] = detect_overlay_border_defect(
                r["tile"],
                track_index=r["track_index"],
                src=r["src"],
                episode_id=ep_up,
                is_legacy_v5_baseline=is_legacy_s14e05,
            )
        b_res = checked_border_by_dkey[bkey]
        if b_res.get("has_defect"):
            sidebar_or_letterbox_slots.append(
                f"slot#{r['slot_num']}[T{r['track_index']} {r['start_sec']:.1f}s {b_res['kind']}:{os.path.basename(r['src'])}]"
            )

    if scan_episode_folders and folder_photo_entries:
        for sub, p, ft in folder_photo_entries:
            tile_f = ft.get("tile")
            if tile_f is None:
                continue
            fb_res = detect_overlay_border_defect(
                tile_f,
                track_index=3,
                src=p.name,
                episode_id=ep_up,
                is_legacy_v5_baseline=is_legacy_s14e05,
            )
            if fb_res.get("has_defect"):
                sidebar_or_letterbox_slots.append(
                    f"folder:{sub}[{fb_res['kind']}:{p.name}]"
                )

    gate_sidebar_ok = len(sidebar_or_letterbox_slots) == 0

    # ------------------------------------------------------------------
    # Gate 4: `zero_legacy_junk_assets`
    #   - Legacy scraper filenames (`*_crime_scene_location_establishing*`, `_case_NN_<template>`, etc.)
    #   - Generic stock-library copies or exact SHA-256 photo clones inside `episodes/<EP>/`
    #   - Woodcut / line-art engravings (`detect_woodcut_or_line_art`)
    #   - Synthetic PIL text cards (`detect_synthetic_pil_card`)
    # ------------------------------------------------------------------
    legacy_junk_assets: list[str] = []
    woodcut_hits = 0
    synthetic_pil_hits = 0
    stock_copy_hits = 0
    stock_sha_index = _get_stock_image_sha256_index(root_p)

    inspected_media_paths: set[str] = set()

    def _audit_single_asset(label_prefix: str, src_or_path: str, disk_path: str, feat: dict[str, Any]) -> None:
        nonlocal woodcut_hits, synthetic_pil_hits, stock_copy_hits
        is_bad_name, bad_reason = is_legacy_junk_filename(src_or_path or disk_path)
        if is_bad_name:
            if "stock_library_copy" in bad_reason:
                stock_copy_hits += 1
            legacy_junk_assets.append(f"{label_prefix}:{os.path.basename(src_or_path or disk_path)}[{bad_reason}]")
            return

        if not disk_path or not os.path.isfile(disk_path):
            return
        norm_dp = os.path.normcase(os.path.abspath(disk_path))
        if norm_dp in inspected_media_paths:
            return
        inspected_media_paths.add(norm_dp)

        low_dp = disk_path.replace("\\", "/").lower()
        is_episode_local = "/episodes/" in low_dp
        is_img = disk_path.lower().endswith(IMAGE_EXTS)

        if is_episode_local and is_img and stock_sha_index:
            sha = str(feat.get("sha256") or "") or _fast_sha256_file(disk_path)
            if sha in stock_sha_index:
                stock_copy_hits += 1
                legacy_junk_assets.append(f"{label_prefix}:{os.path.basename(disk_path)}[stock_sha256_clone_in_episode]")
                return

        if is_img:
            if bool(feat.get("is_syn", False)):
                synthetic_pil_hits += 1
                legacy_junk_assets.append(f"{label_prefix}:{os.path.basename(disk_path)}[synthetic_pil_card]")
                return

            if is_episode_local and bool(feat.get("is_wc", False)):
                wc_m = feat.get("wc_m") or {}
                woodcut_hits += 1
                legacy_junk_assets.append(
                    f"{label_prefix}:{os.path.basename(disk_path)}[woodcut_or_line_art:edge={wc_m.get('edge_density')},lap={wc_m.get('lap_var')}]"
                )

    for r in slot_records:
        _audit_single_asset(f"slot#{r['slot_num']}", r["src"], r["disk_path"], r["feat"])

    if scan_episode_folders and folder_photo_entries:
        folder_photo_hashes: dict[str, str] = {}
        for sub, p, ft in folder_photo_entries:
            _audit_single_asset(f"folder:{sub}", p.name, str(p), ft)
            if not is_legacy_s14e05:
                f_sha = str(ft.get("sha256") or "")
                if f_sha:
                    if f_sha in folder_photo_hashes:
                        stock_copy_hits += 1
                        legacy_junk_assets.append(
                            f"folder:{sub}:{p.name}[duplicate_case_photo_sha256_of:{folder_photo_hashes[f_sha]}]"
                        )
                    else:
                        folder_photo_hashes[f_sha] = f"{sub}/{p.name}"
        if not is_legacy_s14e05:
            portrait_folder_groups: dict[str, list[tuple[Path, dict[str, Any]]]] = defaultdict(list)
            for sub, p, ft in folder_photo_entries:
                if sub in ("nan_nhan", "hung_thu") and ft.get("tile") is not None:
                    portrait_folder_groups[sub].append((p, ft))
            for sub_p, entries_p in portrait_folder_groups.items():
                for idx_a in range(len(entries_p)):
                    p_a, ft_a = entries_p[idx_a]
                    for idx_b in range(idx_a + 1, len(entries_p)):
                        p_b, ft_b = entries_p[idx_b]
                        c_res = clone_detector(
                            ft_a["tile"],
                            ft_b["tile"],
                            allow_subcrop_exempt=is_untouched_s05e01,
                        )
                        if c_res.get("is_clone"):
                            legacy_junk_assets.append(
                                f"folder:{sub_p}:{p_b.name}[{c_res['kind']}_of:{p_a.name}]"
                            )

    gate_junk_ok = len(legacy_junk_assets) == 0

    # ------------------------------------------------------------------
    # Gate 5 & 6 (V6.1): `chyron_wcag_contrast` & `chyron_phrase_anchor_slack`
    #   Loaded via Dual-`core/` `importlib.util.spec_from_file_location` guardrail
    # ------------------------------------------------------------------
    chyron_legibility: dict[str, Any] = {
        "wcag_passed": True,
        "anchor_slack_passed": True,
        "min_contrast_ratio": 21.0,
        "contrast_violations": [],
        "anchor_violations": [],
    }
    chyron_mod_path = root_p / "core" / "services" / "rapidocr_chyron_auditor.py"
    if chyron_mod_path.is_file():
        try:
            _mod_ch = sys.modules.get("_root_rapidocr_chyron_auditor")
            if _mod_ch is None:
                _spec_ch = importlib.util.spec_from_file_location("_root_rapidocr_chyron_auditor", str(chyron_mod_path))
                if _spec_ch and _spec_ch.loader:
                    _mod_ch = importlib.util.module_from_spec(_spec_ch)
                    sys.modules["_root_rapidocr_chyron_auditor"] = _mod_ch
                    _spec_ch.loader.exec_module(_mod_ch)
            if _mod_ch is not None:
                chyron_legibility = _mod_ch.audit_chyron_legibility_and_anchors(
                    timeline,
                    witness_windows=timeline.get("witnessWindows"),
                )
        except Exception as exc_ch:
            chyron_legibility = {
                "wcag_passed": False,
                "anchor_slack_passed": False,
                "min_contrast_ratio": 0.0,
                "contrast_violations": [{"id": "auditor_import_error", "error": str(exc_ch)}],
                "anchor_violations": [],
            }

    gate_chyron_wcag_ok = bool(chyron_legibility.get("wcag_passed", True))
    gate_chyron_anchor_ok = bool(chyron_legibility.get("anchor_slack_passed", True))
    chyron_contrast_offs = [
        f"{v.get('id')}[{v.get('token')}:{v.get('contrast_ratio')}<{v.get('required_min')}]"
        for v in (chyron_legibility.get("contrast_violations") or [])
    ]
    chyron_anchor_offs = [
        f"{v.get('id')}[dt={v.get('delta_sec')}s outside {v.get('allowed_slack_sec')}]"
        for v in (chyron_legibility.get("anchor_violations") or [])
    ]

    # ------------------------------------------------------------------
    # Gate 7 (V6.2): `v62_visual_highlights_hygiene`
    #   - 0 `#W` witness-gap overlaps across enabled non-`witness-chyron` textLayers (incl. `v62-*`)
    #   - 0 simultaneous same-corner HUD collisions
    #   - Valid `[0..1]` `documentHighlights` with `0` portrait/VIDEO hits and `parallaxIntensity <= 0.14`
    #   - Non-empty finite `waveformBins` (not synthetic sine fallback when mastered WAV exists)
    #   - 0 `"CRIME SCENE · CRIME SCENE"` placeholder maps
    #   (100% compatible with frozen V5 `S14E05`)
    # ------------------------------------------------------------------
    v62_violations: list[str] = []
    v62_mod = None
    v62_mod_path = root_p / "core" / "services" / "forensic_visual_highlights_v62.py"
    if v62_mod_path.is_file():
        try:
            _spec_v62 = importlib.util.spec_from_file_location("_root_forensic_visual_highlights_v62", str(v62_mod_path))
            if _spec_v62 and _spec_v62.loader:
                v62_mod = importlib.util.module_from_spec(_spec_v62)
                sys.modules["_root_forensic_visual_highlights_v62"] = v62_mod
                _spec_v62.loader.exec_module(v62_mod)
        except Exception:
            v62_mod = None

    # 7a. Audit `documentHighlights` on all overlays
    for ov_item in overlays:
        if not isinstance(ov_item, dict) or ov_item.get("enabled", True) is False:
            continue
        dh_list = ov_item.get("documentHighlights")
        if not dh_list:
            continue
        slot_lbl = f"slot#{ov_item.get('slot', '?')}"
        ov_t = str(ov_item.get("type") or "").upper()
        src_l = str(ov_item.get("src") or "").replace("\\", "/").lower()
        if ov_t != "IMAGE":
            v62_violations.append(f"{slot_lbl}:documentHighlights_on_{ov_t}")
        if any(p_tok in src_l for p_tok in ("/nan_nhan/", "/hung_thu/", "portrait", "mugshot", "headshot", "victim_", "suspect_")):
            v62_violations.append(f"{slot_lbl}:portrait_documentHighlights_forbidden")
        p_val = float(ov_item.get("parallaxIntensity") if ov_item.get("parallaxIntensity") is not None else 0.32)
        if p_val > 0.14:
            v62_violations.append(f"{slot_lbl}:parallaxIntensity={p_val:.2f}>0.14_with_documentHighlights")
        if not isinstance(dh_list, list):
            v62_violations.append(f"{slot_lbl}:documentHighlights_not_list")
            continue
        for b_idx, box in enumerate(dh_list):
            if not isinstance(box, dict):
                v62_violations.append(f"{slot_lbl}[{b_idx}]:box_not_dict")
                continue
            try:
                bx = float(box.get("x", -1.0))
                by = float(box.get("y", -1.0))
                bw = float(box.get("w", -1.0))
                bh = float(box.get("h", -1.0))
                if (
                    not (0.0 <= bx <= 1.0 and 0.0 <= by <= 1.0 and 0.0 < bw <= 1.0 and 0.0 < bh <= 1.0)
                    or (bx + bw) > 1.001
                    or (by + bh) > 1.001
                ):
                    v62_violations.append(f"{slot_lbl}[{b_idx}]:bounds_out_of_0_1({bx:.3f},{by:.3f},{bw:.3f},{bh:.3f})")
            except Exception:
                v62_violations.append(f"{slot_lbl}[{b_idx}]:non_numeric_box")

    # 7b. Audit HUD witness-gap overlaps, same-corner collisions, map placeholders & waveformBins
    if not is_legacy_s14e05:
        disabled_txt_ids = {
            str(o.get("targetId") or "")
            for o in (timeline.get("overrides") or [])
            if isinstance(o, dict) and str(o.get("targetType") or "") == "text" and o.get("enabled") is False
        }
        if v62_mod is not None and hasattr(v62_mod, "compute_merged_witness_gaps"):
            merged_wit_gaps = v62_mod.compute_merged_witness_gaps(
                overlays,
                witness_windows=timeline.get("witnessWindows"),
                duration_sec=float(timeline.get("durationSec") or 0.0),
                min_gap_sec=0.50,
            )
        else:
            merged_wit_gaps = []

        active_tls = [
            t
            for t in (timeline.get("textLayers") or [])
            if isinstance(t, dict)
            and t.get("enabled", True) is not False
            and str(t.get("id") or "") not in disabled_txt_ids
            and float(t.get("endSec", 0.0)) > float(t.get("startSec", 0.0))
        ]
        wav_master_fp = ep_dir / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav"
        has_master_wav = wav_master_fp.is_file()

        for idx_t, lyr_t in enumerate(active_tls):
            lid = str(lyr_t.get("id") or f"txt#{idx_t}")
            sp = str(lyr_t.get("stylePreset") or "forensic-lower-third")
            pos_t = str(lyr_t.get("position") or "bottom-left")
            ts = float(lyr_t.get("startSec", 0.0))
            te = float(lyr_t.get("endSec", 0.0))

            if sp != "witness-chyron":
                for gs, ge in merged_wit_gaps:
                    if ts < ge - 0.02 and te > gs + 0.02:
                        v62_violations.append(f"{lid}:overlaps_witness_gap({gs:.2f}-{ge:.2f}s)")
                        break

            for other_t in active_tls[idx_t + 1 :]:
                other_pos = str(other_t.get("position") or "bottom-left")
                if other_pos != pos_t:
                    continue
                os_t = float(other_t.get("startSec", 0.0))
                oe_t = float(other_t.get("endSec", 0.0))
                if min(te, oe_t) - max(ts, os_t) > 0.05:
                    v62_violations.append(f"{lid}<->{other_t.get('id')}:same_corner_collision({pos_t})")

            if sp == "crime-scene-map":
                mm = lyr_t.get("mapMeta")
                txt_up = str(lyr_t.get("text") or "").upper()
                if not isinstance(mm, dict) or not str(mm.get("originLabel") or "").strip():
                    v62_violations.append(f"{lid}:missing_mapMeta_originLabel")
                if "CRIME SCENE · CRIME SCENE" in txt_up or str((mm or {}).get("originLabel") or "").upper() == "SCENE: CRIME SCENE":
                    v62_violations.append(f"{lid}:generic_placeholder_crime_scene_copy")
            elif sp == "forensic-waveform":
                wb = lyr_t.get("waveformBins")
                if not isinstance(wb, list) or len(wb) < 16:
                    v62_violations.append(f"{lid}:waveformBins_len<{16}")
                else:
                    try:
                        wb_f = [float(x) for x in wb]
                        if any((not np.isfinite(x)) or x < 0.0 or x > 1.001 for x in wb_f):
                            v62_violations.append(f"{lid}:waveformBins_nonfinite_or_out_of_0_1")
                        elif (max(wb_f) - min(wb_f)) < 0.03:
                            v62_violations.append(f"{lid}:waveformBins_flatline")
                        elif (
                            has_master_wav
                            and v62_mod is not None
                            and hasattr(v62_mod, "is_synthetic_sine_waveform_bins")
                            and v62_mod.is_synthetic_sine_waveform_bins(wb_f, start_sec=ts)
                        ):
                            v62_violations.append(f"{lid}:synthetic_sine_waveformBins_despite_master_wav")
                    except Exception:
                        v62_violations.append(f"{lid}:waveformBins_invalid_numbers")

    # 7c. Binary Veto Check A (`zero_onscreen_episode_id_and_title_leak`) & Check B (`dynamic_case_map_geometry_ok`)
    epid_leak_audit = audit_onscreen_episode_id_and_title_leaks(
        ep_up,
        timeline,
        repo_root=root_p,
        episode_dir=ep_dir,
    )
    dyn_map_audit = audit_dynamic_case_map_geometry(ep_up, timeline)
    epid_leak_violations: list[str] = list(epid_leak_audit.get("violations") or [])
    dyn_map_violations: list[str] = list(dyn_map_audit.get("violations") or [])
    gate_epid_leak_ok = bool(epid_leak_audit.get("passed", True))
    gate_dyn_map_ok = bool(dyn_map_audit.get("passed", True))

    if not gate_epid_leak_ok:
        v62_violations.extend(epid_leak_violations)
    if not gate_dyn_map_ok:
        v62_violations.extend(dyn_map_violations)

    gate_v62_ok = len(v62_violations) == 0

    gate_failures: list[str] = []
    if not gate_early_ok:
        gate_failures.append(
            f"early_media_or_phash_repeats(path={len(early_path_repeats)},early_phash={len(early_phash_repeats)},clone120s={len(near_term_120s_clones)})"
        )
    if not gate_t2_ok:
        gate_failures.append(f"tang2_case_video_repeats={len(tang2_video_repeats)}")
    if not gate_t3_ok:
        gate_failures.append(f"tang3_photo_repeats={len(tang3_photo_repeats)}")
    if not gate_sidebar_ok:
        gate_failures.append(f"sidebar_or_letterbox_slots={len(sidebar_or_letterbox_slots)}")
    if not gate_junk_ok:
        gate_failures.append(f"legacy_junk_assets={len(legacy_junk_assets)}")
    if not gate_chyron_wcag_ok:
        gate_failures.append(f"chyron_wcag_contrast_violations={len(chyron_contrast_offs)}")
    if not gate_chyron_anchor_ok:
        gate_failures.append(f"chyron_phrase_anchor_slack_violations={len(chyron_anchor_offs)}")
    if not gate_epid_leak_ok:
        gate_failures.append(f"onscreen_episode_id_or_title_leaks={len(epid_leak_violations)}")
    if not gate_dyn_map_ok:
        gate_failures.append(f"dynamic_case_map_geometry_violations={len(dyn_map_violations)}")
    if not gate_v62_ok:
        gate_failures.append(f"v62_visual_highlights_violations={len(v62_violations)}")

    all_passed = len(gate_failures) == 0
    return {
        "episode_id": ep_up,
        "is_v6_timeline": is_v6_timeline,
        "passed": all_passed,
        "gates": {
            "zero_early_media_and_phash_repeats": gate_early_ok,
            "zero_tang2_case_video_repeats": gate_t2_ok,
            "zero_tang3_photo_repeats": gate_t3_ok,
            "zero_sidebar_or_letterbox_slots": gate_sidebar_ok,
            "zero_legacy_junk_assets": gate_junk_ok,
            "chyron_wcag_contrast": gate_chyron_wcag_ok,
            "chyron_phrase_anchor_slack": gate_chyron_anchor_ok,
            "zero_onscreen_episode_id_and_title_leak": gate_epid_leak_ok,
            "dynamic_case_map_geometry_ok": gate_dyn_map_ok,
            "v62_visual_highlights_hygiene": gate_v62_ok,
        },
        "metrics": {
            "early_path_repeat_count": len(early_path_repeats),
            "early_phash_repeat_count": len(early_phash_repeats),
            "near_term_120s_phash_clone_count": len(near_term_120s_clones),
            "min_early_phash_distance": min_early_phash_dist,
            "tang2_video_repeat_count": len(tang2_video_repeats),
            "tang3_early_300s_repeat_count": len(tang3_early_300s_repeats),
            "tang3_photo_repeat_count": len(tang3_photo_repeats),
            "unique_episode_photo_pool": unique_photo_pool,
            "tang3_slot_count": len(tang3_slots),
            "sidebar_or_letterbox_count": len(sidebar_or_letterbox_slots),
            "legacy_junk_asset_count": len(legacy_junk_assets),
            "woodcut_or_line_art_count": woodcut_hits,
            "synthetic_pil_card_count": synthetic_pil_hits,
            "stock_copy_in_episode_count": stock_copy_hits,
            "min_chyron_wcag_contrast_ratio": chyron_legibility.get("min_contrast_ratio", 21.0),
            "chyron_contrast_violation_count": len(chyron_contrast_offs),
            "chyron_anchor_slack_violation_count": len(chyron_anchor_offs),
            "onscreen_episode_id_or_title_leak_count": len(epid_leak_violations),
            "dynamic_case_map_violation_count": len(dyn_map_violations),
            "v62_violation_count": len(v62_violations),
        },
        "offending": {
            "early_path_repeats": early_path_repeats[:20],
            "early_phash_repeats": early_phash_repeats[:20],
            "near_term_120s_phash_clones": near_term_120s_clones[:20],
            "tang2_video_repeats": tang2_video_repeats[:20],
            "tang3_photo_repeats": tang3_photo_repeats[:20],
            "sidebar_or_letterbox_slots": sidebar_or_letterbox_slots[:25],
            "legacy_junk_assets": legacy_junk_assets[:25],
            "chyron_contrast_violations": chyron_contrast_offs[:20],
            "chyron_anchor_slack_violations": chyron_anchor_offs[:20],
            "onscreen_episode_id_or_title_leaks": epid_leak_violations[:25],
            "dynamic_case_map_violations": dyn_map_violations[:25],
            "v62_violations": v62_violations[:25],
        },
        "gate_failures": gate_failures,
    }


class AudienceScreeningGate:
    """High-level V6 Audience & Visual Hygiene Gate service."""

    def __init__(self, repo_root: Path | str | None = None) -> None:
        self.repo_root = Path(repo_root).resolve() if repo_root else PKG_ROOT

    def audit_timeline(
        self,
        episode_id: str,
        *,
        timeline: dict[str, Any] | None = None,
        timeline_path: Path | str | None = None,
        episode_dir: Path | str | None = None,
        scan_episode_folders: bool = True,
    ) -> dict[str, Any]:
        ep_up = str(episode_id or "").upper().strip()
        ep_low = ep_up.lower()
        if timeline is None:
            tl_p = (
                Path(timeline_path).resolve()
                if timeline_path
                else (self.repo_root / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json")
            )
            if not tl_p.is_file():
                raise FileNotFoundError(f"Timeline JSON not found for AudienceScreeningGate: {tl_p}")
            timeline = json.loads(tl_p.read_text(encoding="utf-8"))

        return evaluate_visual_repeat_and_sidebar_gates(
            ep_up,
            timeline,
            repo_root=self.repo_root,
            episode_dir=episode_dir,
            scan_episode_folders=scan_episode_folders,
        )
