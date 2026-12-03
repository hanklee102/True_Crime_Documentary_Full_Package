"""
core/services/openclip_visual_matcher.py
========================================
Deliverable 1 (Upgraded to V6 `v1.1.0`):
OpenCLIP Visual-Semantic B-Roll Indexer, Negative Anachronism Veto, Colorimetry/Motion Cache,
Zero-Repeat `Tầng 4` Optimizer & Pre-Computed Top-6 Slot Alternatives Generator.

Features:
- GPU-accelerated OpenCLIP (`ViT-B-32`, `laion2b_s34b_b79k`) running under CUDA `float16` AMP
  on NVIDIA GeForce RTX 2060 with strict CPU thread caps (`torch.set_num_threads(2)`, `cv2.setNumThreads(2)`).
- Fast PyAV keyframe seeking (`20%`, `50%`, `80%`) + `v1.1.0` per-clip colorimetry (`cct_k`, `mean_luma`,
  `rms_contrast`, `mean_sat`, `crushed_black_pct`, `lab_a`, `lab_b`), 1.0s Farneback optical-flow motion
  (`motion_flow_px_s`), and `ProvenanceAuditor` broadcast-cannibalization verification across all `730` videos.
- Persistent incremental disk cache (`assets/visual_index/openclip_broll_index.npz` +
  `openclip_broll_meta.json`) keyed by `(rel_path, size, mtime_ns)` for `<1s` warm reloads.
- Zero-repeat `Tầng 4` episode B-roll optimization (`max_uses == 1`, ultra-dark `mean_luma < 20.0` veto,
  kinetic `motion_flow_px_s >= 1.2` boost adjacent to `Tầng 3` still photos, `phys_dur >= slot_dur + 0.15s`)
  and Top-6 `openclip_slot_alternatives.json` generation for 1-click NLE swapping.
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gc
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import av
import cv2
import numpy as np
from PIL import Image
import torch

# Enforce workspace CPU thread caps immediately (AGENTS.md Rule #9)
torch.set_num_threads(2)
cv2.setNumThreads(2)

SUBPROC_FLAGS = (
    getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
    if sys.platform == "win32"
    else 0
)

PKG_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = PKG_ROOT / "Forensic_Files_iOS27_App"
DEFAULT_INDEX_DIR = PKG_ROOT / "assets" / "visual_index"

SAMPLE_FRACTIONS: Tuple[float, float, float] = (0.20, 0.50, 0.80)

DEFAULT_NEGATIVE_ANACHRONISM_PROMPTS: Tuple[str, ...] = (
    "a modern smartphone touchscreen or iPhone",
    "a bright cheerful corporate startup office with smiling coworkers",
    "a television news broadcast graphic banner or logo watermark",
    "modern 2020s luxury electric car dashboard screen",
)

BANNED_STOCK_CLICHE_SUBSTRINGS: Tuple[str, ...] = (
    "cleaning-computer-keyboard",
    "detectives-team-reviews-documents",
    "police-detective-throws-file",
    "judge-scolding",
    "murderer-perpetrator-lurking",
    "girl-walking-in-a-dark-alley",
    "fighting-spy",
    "spy-man-walking",
    "iphone",
    "smartphone",
    "tiktok",
    "selfie",
    "tesla",
    "macbook-pro-m",
)

FORENSIC_QUERY_STOPWORDS: frozenset[str] = frozenset(
    {
        "dark",
        "1990s",
        "2000s",
        "forensic",
        "crime",
        "documentary",
        "footage",
        "scene",
        "close",
        "closeup",
        "macro",
        "shot",
        "view",
        "slow",
        "motion",
        "with",
        "from",
        "into",
        "under",
        "over",
        "near",
        "that",
        "this",
        "were",
        "they",
        "their",
        "have",
        "been",
    }
)

FORENSIC_DOMAIN_SYNONYM_STEMS: Dict[str, Tuple[str, ...]] = {
    "chromatograph": ("forensic_lab", "forensic-lab", "laboratory", "test_tube", "test-tube", "pipette", "vial", "chemical"),
    "spectrometer": ("forensic_lab", "forensic-lab", "laboratory", "test_tube", "test-tube", "pipette", "microscope"),
    "vial": ("vial", "test_tube", "test-tube", "tube", "pipette", "flask"),
    "laboratory": ("laboratory", "forensic_lab", "forensic-lab", "scientist", "pipette", "test_tube", "test-tube", "microscope"),
    "electrophoresis": ("electrophoresis", "dna", "biometric", "pipette"),
    "luminol": ("luminol", "ultraviolet", "blood", "stain", "forensic"),
    "bloodstain": ("blood", "spatter", "stain", "swab"),
    "casing": ("casing", "shell", "cartridge", "ballistic", "bullet"),
    "striations": ("ballistic", "microscope", "bullet", "casing", "rifling"),
    "rifling": ("ballistic", "bullet", "casing", "barrel"),
    "tire": ("tire", "wheel", "rim", "tread"),
    "gravel": ("gravel", "road", "pavement", "asphalt", "dirt", "mud"),
    "muddy": ("mud", "wet", "pavement", "road", "forest", "dirt"),
}

FIRE_EMS_CLIP_TOKENS: Tuple[str, ...] = (
    "fire-department",
    "fire-truck",
    "firefighter",
    "fire-engine",
)

FIRE_EMS_CONTEXT_WORDS: Tuple[str, ...] = (
    "fire",
    "arson",
    "blaze",
    "smoke",
    "burn",
    "flame",
    "siren",
    "emergency",
    "truck",
    "engine",
    "firetruck",
)


def _forensic_slug_domain_adjustment(ctx_low: str, fn_low: str) -> float:
    """
    Bounded `[-0.028 .. +0.025]` domain & lexical tie-breaker corroborating neural
    OpenCLIP + SigLIP visual similarity against descriptive clip slugs while damping
    unprompted fire-engine emergency clips on non-fire laboratory/evidence queries.
    """
    adj = 0.0
    if any(tok in fn_low for tok in FIRE_EMS_CLIP_TOKENS) and not any(
        w in ctx_low for w in FIRE_EMS_CONTEXT_WORDS
    ):
        adj -= 0.028

    raw_words = [w for w in re.findall(r"[a-z0-9]+", ctx_low) if len(w) >= 3 and w not in FORENSIC_QUERY_STOPWORDS]
    if not raw_words:
        return adj

    matched_groups = 0
    fn_norm = fn_low.replace("_", "-")
    for w in raw_words:
        stems: Tuple[str, ...] = FORENSIC_DOMAIN_SYNONYM_STEMS.get(w, ())
        stem_root = w[:5] if len(w) >= 6 else w
        if stem_root in fn_norm or any(s.replace("_", "-") in fn_norm for s in stems):
            matched_groups += 1
            if matched_groups >= 2:
                break

    if matched_groups == 1:
        adj += 0.015
    elif matched_groups >= 2:
        adj += 0.025
    return adj

TRIAL_PRISON_CLIP_TOKENS: Tuple[str, ...] = (
    "court-room",
    "courtroom",
    "judge",
    "gavel",
    "inmate",
    "prison",
    "handcuff",
    "hands-in-cuffs",
    "jail",
)

TRIAL_PRISON_CONTEXT_WORDS: Tuple[str, ...] = (
    "court",
    "trial",
    "judge",
    "jury",
    "verdict",
    "guilty",
    "convict",
    "sentenc",
    "prison",
    "arrest",
    "jail",
    "indict",
    "prosecut",
    "custody",
)

NOCTURNAL_CUE_WORDS: Tuple[str, ...] = (
    "night",
    "midnight",
    "dark",
    "headlight",
    "flashlight",
    "evening",
    "dusk",
    "3 a.m",
    "2 a.m",
    "4 a.m",
    "storm",
    "thunder",
)

_SBV_ID_RE = re.compile(r"(sbv-\d+)", re.IGNORECASE)

MEDIA_BUCKETS: Dict[str, Path] = {
    "video_vu_an": PKG_ROOT / "Video_Vu_An",
    "episodes": PKG_ROOT / "episodes",
    "storyblocks_pack": APP_ROOT / "assets" / "storyblocks_pack",
    "broll_cache": APP_ROOT / "assets" / "broll_cache",
    "downloads": APP_ROOT / "downloads",
    "assets": APP_ROOT / "assets",
    "shared_assets": PKG_ROOT / "assets",
    "templates": APP_ROOT / "assets" / "templates",
}


def _extract_sbv_id(filename: str) -> str:
    m = _SBV_ID_RE.search(str(filename or ""))
    return m.group(1).lower() if m else ""


def _has_nocturnal_cue(text: str) -> bool:
    low = str(text or "").lower()
    return any(w in low for w in NOCTURNAL_CUE_WORDS)


def _load_action_veto_engine_cls():
    """
    Loads `ActionLevelVetoEngine` from `Forensic_Files_iOS27_App/core/adapters/spacy_chunker_adapter.py`
    via `spec_from_file_location` without shadowing root `sys.modules["core"]` (Dual-core guardrail).
    """
    mod_name = "_ff_ios27_spacy_chunker_adapter"
    if mod_name in sys.modules:
        return getattr(sys.modules[mod_name], "ActionLevelVetoEngine", None)
    adapter_fp = APP_ROOT / "core" / "adapters" / "spacy_chunker_adapter.py"
    if not adapter_fp.is_file():
        return None
    spec = importlib.util.spec_from_file_location(mod_name, str(adapter_fp))
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return getattr(module, "ActionLevelVetoEngine", None)


def _load_provenance_auditor_instance():
    """
    Loads `ProvenanceAuditor` from `Forensic_Files_iOS27_App/core/provenance_auditor.py`
    via `spec_from_file_location` without polluting root `sys.modules["core"]`.
    """
    mod_name = "_ff_ios27_provenance_auditor"
    try:
        if mod_name in sys.modules:
            cls = getattr(sys.modules[mod_name], "ProvenanceAuditor", None)
            return cls() if cls is not None else None
        prov_fp = APP_ROOT / "core" / "provenance_auditor.py"
        if not prov_fp.is_file():
            return None
        spec = importlib.util.spec_from_file_location(mod_name, str(prov_fp))
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        spec.loader.exec_module(module)
        cls = getattr(module, "ProvenanceAuditor", None)
        return cls() if cls is not None else None
    except Exception:
        return None


def _load_forensic_noun_disambiguator():
    """Dual-`core/` safe loader for `<repo>/core/adapters/forensic_noun_disambiguator.py`."""
    fp = PKG_ROOT / "core" / "adapters" / "forensic_noun_disambiguator.py"
    if not fp.is_file():
        raise FileNotFoundError(f"Missing ForensicNounDisambiguator adapter: {fp}")
    mod_name = "core.adapters.forensic_noun_disambiguator"
    mod = sys.modules.get(mod_name)
    if mod is None or Path(getattr(mod, "__file__", "")).resolve() != fp.resolve():
        spec = importlib.util.spec_from_file_location(mod_name, str(fp))
        if spec is None or spec.loader is None:
            raise ImportError(f"Unable to load ForensicNounDisambiguator spec from {fp}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    return mod


_POLYSEMOUS_ROUTE_PROMPT_HINTS: Dict[str, str] = {
    "PATHOLOGY_AUTOPSY_EXHIBITS": "forensic pathology autopsy biological tissue specimen lab",
    "GENERIC_DOMESTIC_OBJECTS": "facial paper tissue box domestic interior",
    "INDUSTRIAL_FACILITY_BROLL": "industrial power manufacturing plant facility exterior",
    "BOTANICAL_TRACE_EVIDENCE": "botanical plant leaves pollen trace evidence microscope",
    "WATER_EMBANKMENT_SEARCH_FOOTAGE": "river bank waterway embankment crime scene search",
    "FINANCIAL_DOCUMENTS_BROLL": "financial bank records documents vault exterior",
    "PLASTER_CAST_EXHIBITS": "forensic plaster shoe footprint tire impression cast",
    "BLOOD_SPATTER_EXHIBITS": "forensic cast-off blood spatter crime scene pattern",
    "MEDICAL_ORTHOPEDIC_RECORDS": "hospital orthopedic arm leg medical cast",
    "MICROSCOPE_CYTOLOGY_EXHIBITS": "microscope dna biological cell slide forensic lab",
    "PRISON_INTERIOR_BROLL": "prison jail cell bars correctional facility",
    "TELECOM_CELL_TOWER_BROLL": "cellular phone tower telecom records signal",
    "FINGERPRINT_LATENT_EXHIBITS": "latent fingerprint ridge powder forensic brush",
    "FOOTWEAR_TIRE_IMPRESSION_EXHIBITS": "shoe boot footwear tire tread impression print",
}


def compute_polysemy_disambiguation_profile(text: str) -> Dict[str, Any]:
    """
    Runs offline collocation disambiguation via `core/adapters/forensic_noun_disambiguator.py`
    across the 6 polysemous forensic nouns (`tissue`, `plant`, `bank`, `cast`, `cell`, `prints`).
    Emits high-confidence (`>= 0.70`) negative veto keywords and disambiguated visual route cues.
    """
    raw_low = str(text or "").lower()
    if not raw_low.strip():
        return {"matched_senses": [], "negative_veto_keywords": [], "route_hints": []}

    mod = _load_forensic_noun_disambiguator()
    disamb = mod.ForensicNounDisambiguator(offline_only=True, window_size=6)
    nouns = list(getattr(mod, "POLYSEMOUS_FORENSIC_NOUNS", ("tissue", "plant", "bank", "cast", "cell", "prints")))

    matched_senses: List[Dict[str, Any]] = []
    neg_veto_set: List[str] = []
    seen_neg: set[str] = set()
    route_hints: List[str] = []

    for noun in nouns:
        base_n = noun[:-1] if noun.endswith("s") and noun == "prints" else noun
        pat = rf"\b(?:{re.escape(noun)}|{re.escape(base_n)}s?)\b"
        if not re.search(pat, raw_low):
            continue
        res = disamb.disambiguate(noun, raw_low)
        conf = float(res.get("confidence", 0.0))
        if conf >= 0.70:
            matched_senses.append(res)
            for kw in res.get("negative_veto_keywords") or []:
                kw_l = str(kw).strip().lower()
                if kw_l and kw_l not in seen_neg:
                    seen_neg.add(kw_l)
                    neg_veto_set.append(kw_l)
            hint = _POLYSEMOUS_ROUTE_PROMPT_HINTS.get(str(res.get("route_target") or ""))
            if hint and hint not in route_hints:
                route_hints.append(hint)

    return {
        "matched_senses": matched_senses,
        "negative_veto_keywords": neg_veto_set,
        "route_hints": route_hints,
    }


def compute_dct_phash_hex(pil_img: Image.Image) -> str:
    """Computes a standard 64-bit DCT perceptual hash formatted as 16 hex chars."""
    gray = np.asarray(pil_img.convert("L").resize((32, 32), Image.Resampling.BILINEAR), dtype=np.float32)
    dct = cv2.dct(gray)
    low = dct[:8, :8].flatten()
    median_val = float(np.median(low[1:])) if low.size > 1 else float(np.median(low))
    bits = (low > median_val).astype(np.uint8)
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return f"{val:016x}"


def phash_hamming_distance(h1: str, h2: str) -> int:
    """Computes bit-level Hamming distance between two 64-bit hex pHashes."""
    if not h1 or not h2:
        return 64
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return 64


def _compute_rgb_u8_colorimetry_inline(rgb_u8: np.ndarray) -> Dict[str, float]:
    rgb01 = rgb_u8.astype(np.float32) / 255.0
    lin = np.where(rgb01 <= 0.04045, rgb01 / 12.92, ((rgb01 + 0.055) / 1.055) ** 2.4)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]

    X = float(np.mean(0.4124564 * r + 0.3575761 * g + 0.1804375 * b))
    Y = float(np.mean(0.2126729 * r + 0.7151522 * g + 0.0721750 * b))
    Z = float(np.mean(0.0193339 * r + 0.1191920 * g + 0.9503041 * b))
    denom = X + Y + Z
    x_chr, y_chr = (X / denom, Y / denom) if denom > 1e-6 else (0.3127, 0.3290)
    denom_mc = 0.1858 - y_chr
    n = (x_chr - 0.3320) / denom_mc if abs(denom_mc) > 1e-5 else 0.0
    cct = float(np.clip(449.0 * (n**3) + 3525.0 * (n**2) + 6823.3 * n + 5520.33, 2000.0, 12000.0))

    luma = 0.2126 * rgb_u8[..., 0].astype(np.float32) + 0.7152 * rgb_u8[..., 1].astype(np.float32) + 0.0722 * rgb_u8[..., 2].astype(np.float32)
    mean_luma = float(np.mean(luma))
    rms_contrast = float(np.std(luma) / 255.0)
    crushed_black_pct = float(np.mean(luma < 16.0) * 100.0)

    hsv = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2HSV)
    mean_sat = float(np.mean(hsv[..., 1]) / 255.0)
    lab = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2LAB).astype(np.float32)

    return {
        "cct_k": round(cct, 1),
        "mean_luma": round(mean_luma, 2),
        "rms_contrast": round(rms_contrast, 4),
        "crushed_black_pct": round(crushed_black_pct, 2),
        "mean_sat": round(mean_sat, 4),
        "lab_a": round(float(np.mean(lab[..., 1]) - 128.0), 2),
        "lab_b": round(float(np.mean(lab[..., 2]) - 128.0), 2),
    }


def probe_video_color_and_motion(fp: Path) -> Dict[str, float]:
    """
    Lightweight single-stream forward PyAV probe (`160x90`) measuring:
    - Colorimetry (`cct_k`, `mean_luma`, `rms_contrast`, `mean_sat`, `crushed_black_pct`, `lab_a`, `lab_b`)
    - True 1.0s Farneback optical-flow camera/subject motion (`motion_flow_px_s`).
    """
    f0: Optional[np.ndarray] = None
    f1: Optional[np.ndarray] = None
    f_mid: Optional[np.ndarray] = None

    try:
        with av.open(str(fp)) as container:
            vstreams = container.streams.video
            if vstreams:
                stream = vstreams[0]
                stream.thread_type = "AUTO"
                tb = float(stream.time_base) if stream.time_base is not None else (1.0 / 30.0)
                dur = float(stream.duration * stream.time_base) if stream.duration and stream.time_base else 0.0
                if dur <= 0.0 and container.duration:
                    dur = float(container.duration) / 1_000_000.0
                anchor_t = max(0.0, min(0.35 * dur, max(0.0, dur - 1.3))) if dur > 1.5 else 0.0
                if anchor_t > 0.2 and stream.time_base is not None:
                    container.seek(int(anchor_t / max(tb, 1e-9)), stream=stream, any_frame=False, backward=True)

                t0_pts = None
                for frame in container.decode(stream):
                    t_cur = float(frame.pts * tb) if frame.pts is not None else 0.0
                    if t_cur < anchor_t - 0.05:
                        continue
                    small = cv2.resize(frame.to_ndarray(format="rgb24"), (160, 90), interpolation=cv2.INTER_AREA)
                    if f0 is None:
                        f0 = small
                        f_mid = small
                        t0_pts = t_cur
                    elif t0_pts is not None and (t_cur - t0_pts) >= 0.45 and f_mid is f0:
                        f_mid = small
                    elif t0_pts is not None and (t_cur - t0_pts) >= 0.95:
                        f1 = small
                        break
    except Exception:
        pass

    if f0 is None:
        cap = cv2.VideoCapture(str(fp))
        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            ok0, bgr0 = cap.read()
            if ok0 and bgr0 is not None:
                f0 = cv2.resize(cv2.cvtColor(bgr0, cv2.COLOR_BGR2RGB), (160, 90), interpolation=cv2.INTER_AREA)
                f_mid = f0
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(1, int(round(fps))))
                ok1, bgr1 = cap.read()
                if ok1 and bgr1 is not None:
                    f1 = cv2.resize(cv2.cvtColor(bgr1, cv2.COLOR_BGR2RGB), (160, 90), interpolation=cv2.INTER_AREA)
        finally:
            cap.release()

    if f0 is None:
        return {
            "cct_k": 5200.0,
            "mean_luma": 48.0,
            "rms_contrast": 0.18,
            "crushed_black_pct": 0.0,
            "mean_sat": 0.25,
            "lab_a": 0.0,
            "lab_b": 0.0,
            "motion_flow_px_s": 0.0,
        }

    color_info = _compute_rgb_u8_colorimetry_inline(f_mid if f_mid is not None else f0)
    flow_mag = 0.0
    if f1 is not None:
        g0 = cv2.cvtColor(f0, cv2.COLOR_RGB2GRAY)
        g1 = cv2.cvtColor(f1, cv2.COLOR_RGB2GRAY)
        flow = cv2.calcOpticalFlowFarneback(g0, g1, None, 0.5, 2, 13, 2, 5, 1.1, 0)
        flow_mag = float(np.mean(np.hypot(flow[..., 0], flow[..., 1])))

    color_info["motion_flow_px_s"] = round(flow_mag, 3)
    return color_info


def resolve_timeline_src_to_disk(src: str, pkg_root: Path = PKG_ROOT) -> Optional[Path]:
    """Maps Remotion `media/<bucket>/...` path to physical disk Path."""
    clean = str(src or "").replace("\\", "/").strip("/")
    parts = clean.split("/")
    if len(parts) >= 3 and parts[0] == "media":
        bucket = parts[1]
        bucket_map = {
            "video_vu_an": pkg_root / "Video_Vu_An",
            "episodes": pkg_root / "episodes",
            "storyblocks_pack": pkg_root / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack",
            "broll_cache": pkg_root / "Forensic_Files_iOS27_App" / "assets" / "broll_cache",
            "downloads": pkg_root / "Forensic_Files_iOS27_App" / "downloads",
            "assets": pkg_root / "Forensic_Files_iOS27_App" / "assets",
            "shared_assets": pkg_root / "assets",
            "templates": pkg_root / "Forensic_Files_iOS27_App" / "assets" / "templates",
        }
        if bucket in bucket_map:
            cand = bucket_map[bucket].joinpath(*parts[2:])
            if cand.is_file():
                return cand
    cand_abs = Path(src)
    if cand_abs.is_absolute() and cand_abs.is_file():
        return cand_abs
    cand_rel = pkg_root / clean
    if cand_rel.is_file():
        return cand_rel
    return None


def disk_path_to_public_media_src(fp: Path, pkg_root: Path = PKG_ROOT) -> Tuple[str, str, bool]:
    """
    Returns `(public_media_src, bucket_name, is_reusable_broll)` for a video file on disk.
    Only `video_vu_an` and `storyblocks_pack` are marked `is_reusable_broll = True` so episode-specific
    archival clips never cross-contaminate other episodes.
    """
    fp_res = fp.resolve()
    checks: Sequence[Tuple[str, Path, bool]] = (
        ("video_vu_an", (pkg_root / "Video_Vu_An").resolve(), True),
        ("storyblocks_pack", (pkg_root / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack").resolve(), True),
        ("episodes", (pkg_root / "episodes").resolve(), False),
        ("broll_cache", (pkg_root / "Forensic_Files_iOS27_App" / "assets" / "broll_cache").resolve(), False),
        ("downloads", (pkg_root / "Forensic_Files_iOS27_App" / "downloads").resolve(), False),
        ("templates", (pkg_root / "Forensic_Files_iOS27_App" / "assets" / "templates").resolve(), False),
        ("assets", (pkg_root / "Forensic_Files_iOS27_App" / "assets").resolve(), False),
        ("shared_assets", (pkg_root / "assets").resolve(), False),
    )
    for bucket, root_dir, reusable in checks:
        try:
            rel = fp_res.relative_to(root_dir).as_posix()
            return f"media/{bucket}/{rel}", bucket, reusable
        except ValueError:
            continue
    try:
        rel_pkg = fp_res.relative_to(pkg_root.resolve()).as_posix()
        return rel_pkg, "workspace", False
    except ValueError:
        return fp_res.as_posix(), "external", False


def collect_canonical_broll_videos(
    pkg_root: Path = PKG_ROOT,
    include_timeline_refs: bool = True,
) -> List[Path]:
    """
    Collects all canonical B-roll & timeline video files across:
    1. `Remotion_Studio/public/timelines/*.json` (`VIDEO` overlays, when `include_timeline_refs=True`)
    2. `Video_Vu_An/`
    3. `Forensic_Files_iOS27_App/assets/storyblocks_pack/`
    Matches the exact repository corpus while tagging reusable stock vs episode clips.
    """
    return [rec[0] for rec in _collect_canonical_broll_records_fast(pkg_root, include_timeline_refs)]


def _collect_canonical_broll_records_fast(
    pkg_root: Path = PKG_ROOT,
    include_timeline_refs: bool = True,
) -> List[Tuple[Path, str, int, int]]:
    """
    Zero-redundant-syscall `os.scandir` collector returning `(fp, rel_path, size, mtime_ns)`
    for `<0.15s` warm cache verification across Windows NTFS.
    """
    pkg_res = pkg_root.resolve()
    pkg_prefix = str(pkg_res).replace("\\", "/").rstrip("/") + "/"
    pkg_prefix_low = pkg_prefix.lower()
    records: List[Tuple[Path, str, int, int]] = []
    seen_rel_low: set[str] = set()

    def _norm_rel(abs_str: str) -> str:
        posix_s = abs_str.replace("\\", "/")
        if posix_s.lower().startswith(pkg_prefix_low):
            return posix_s[len(pkg_prefix) :]
        return posix_s

    def _scan_tree_scandir(root_dir: Path) -> None:
        if not root_dir.is_dir():
            return
        stack = [str(root_dir.resolve())]
        while stack:
            cur_dir = stack.pop()
            try:
                with os.scandir(cur_dir) as it:
                    entries = sorted(it, key=lambda e: e.name.lower())
            except OSError:
                continue
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                    elif entry.is_file(follow_symlinks=False) and entry.name.lower().endswith((".mp4", ".mov")):
                        rel_p = _norm_rel(os.path.abspath(entry.path))
                        rel_k = rel_p.lower()
                        if rel_k not in seen_rel_low:
                            st = entry.stat(follow_symlinks=False)
                            seen_rel_low.add(rel_k)
                            records.append((Path(os.path.abspath(entry.path)), rel_p, int(st.st_size), int(st.st_mtime_ns)))
                except OSError:
                    continue

    # Scan reusable B-roll directories first via fast Win32 FindFirstFileW `os.scandir`
    _scan_tree_scandir(pkg_res / "Video_Vu_An")
    _scan_tree_scandir(pkg_res / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack")

    if include_timeline_refs:
        tl_dir = pkg_res / "Remotion_Studio" / "public" / "timelines"
        if tl_dir.is_dir():
            bucket_roots = {
                "video_vu_an": pkg_res / "Video_Vu_An",
                "episodes": pkg_res / "episodes",
                "storyblocks_pack": pkg_res / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack",
                "broll_cache": pkg_res / "Forensic_Files_iOS27_App" / "assets" / "broll_cache",
                "downloads": pkg_res / "Forensic_Files_iOS27_App" / "downloads",
                "assets": pkg_res / "Forensic_Files_iOS27_App" / "assets",
                "shared_assets": pkg_res / "assets",
                "templates": pkg_res / "Forensic_Files_iOS27_App" / "assets" / "templates",
            }
            seen_raw_srcs: set[str] = set()
            for tl_fp in sorted(tl_dir.glob("*.json")):
                try:
                    data = json.loads(tl_fp.read_text(encoding="utf-8"))
                except Exception:
                    continue
                for ov in data.get("overlays") or []:
                    if str(ov.get("type") or "").upper() != "VIDEO":
                        continue
                    raw_s = str(ov.get("src") or "").strip()
                    if not raw_s:
                        continue
                    raw_low = raw_s.lower()
                    if raw_low in seen_raw_srcs:
                        continue
                    seen_raw_srcs.add(raw_low)

                    clean = raw_s.replace("\\", "/").strip("/")
                    parts = clean.split("/")
                    cand: Optional[Path] = None
                    if len(parts) >= 3 and parts[0] == "media" and parts[1] in bucket_roots:
                        cand = bucket_roots[parts[1]].joinpath(*parts[2:])
                    else:
                        p_raw = Path(raw_s)
                        cand = p_raw if p_raw.is_absolute() else (pkg_res / clean)

                    abs_s = os.path.abspath(str(cand))
                    rel_p = _norm_rel(abs_s)
                    rel_k = rel_p.lower()
                    if rel_k in seen_rel_low:
                        continue
                    try:
                        st = os.stat(abs_s)
                    except OSError:
                        continue
                    seen_rel_low.add(rel_k)
                    records.append((Path(abs_s), rel_p, int(st.st_size), int(st.st_mtime_ns)))

    return records


def extract_video_keyframes_and_meta(
    fp: Path,
    fractions: Sequence[float] = SAMPLE_FRACTIONS,
) -> Tuple[List[Image.Image], Dict[str, Any]]:
    """
    Fast in-process PyAV keyframe sampler (`20%`, `50%`, `80%`) with OpenCV fallback.
    Also extracts codec/resolution/duration metadata, 64-bit middle-frame DCT pHash,
    colorimetry, and 1.0s Farneback optical-flow motion.
    """
    frames: List[Image.Image] = []
    codec_name = ""
    pix_fmt = ""
    width = 0
    height = 0
    duration_sec = 0.0

    try:
        with av.open(str(fp)) as container:
            vstreams = container.streams.video
            if vstreams:
                stream = vstreams[0]
                stream.thread_type = "AUTO"
                codec_name = str(stream.codec_context.name or "").lower()
                pix_fmt = str(stream.codec_context.pix_fmt or "").lower()
                width = int(stream.codec_context.width or stream.width or 0)
                height = int(stream.codec_context.height or stream.height or 0)
                if stream.duration is not None and stream.time_base is not None:
                    duration_sec = float(stream.duration * stream.time_base)
                elif container.duration is not None:
                    duration_sec = float(container.duration) / 1_000_000.0

                tb = float(stream.time_base) if stream.time_base is not None else (1.0 / 30.0)
                start_pts = int(stream.start_time or 0)

                for frac in fractions:
                    target_sec = max(0.0, float(frac) * max(0.1, duration_sec))
                    target_pts = start_pts + int(target_sec / max(tb, 1e-9))
                    got_img: Optional[Image.Image] = None
                    try:
                        container.seek(target_pts, stream=stream, any_frame=False, backward=True)
                        for packet in container.demux(stream):
                            for fr in packet.decode():
                                got_img = fr.to_image().convert("RGB")
                                break
                            if got_img is not None:
                                break
                    except Exception:
                        got_img = None
                    if got_img is not None:
                        frames.append(got_img)

                if not frames:
                    container.seek(0)
                    for fr in container.decode(stream):
                        frames.append(fr.to_image().convert("RGB"))
                        if len(frames) >= len(fractions):
                            break
    except Exception:
        pass

    if len(frames) < len(fractions):
        cap = cv2.VideoCapture(str(fp))
        try:
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
            n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if width <= 0:
                width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            if height <= 0:
                height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            if duration_sec <= 0.0 and fps > 0 and n_frames > 0:
                duration_sec = float(n_frames) / fps
            frames = []
            for frac in fractions:
                idx = max(0, min(max(0, n_frames - 1), int(round(frac * max(1, n_frames - 1)))))
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, bgr = cap.read()
                if ok and bgr is not None and bgr.size > 0:
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    frames.append(Image.fromarray(rgb))
        finally:
            cap.release()

    if not frames:
        raise RuntimeError(f"Unable to decode any video frame from {fp}")

    while len(frames) < len(fractions):
        frames.append(frames[-1].copy())
    frames = frames[: len(fractions)]

    mid_img = frames[len(frames) // 2]
    phash_hex = compute_dct_phash_hex(mid_img)
    is_browser_h264 = bool(
        codec_name == "h264"
        and pix_fmt in ("yuv420p", "yuvj420p")
        and 0 < width <= 1920
        and 0 < height <= 1080
    )

    cm = probe_video_color_and_motion(fp)
    meta = {
        "duration_sec": round(float(duration_sec), 3),
        "width": int(width),
        "height": int(height),
        "codec_name": codec_name,
        "pix_fmt": pix_fmt,
        "is_browser_h264": is_browser_h264,
        "phash_hex": phash_hex,
        "sbv_id": _extract_sbv_id(fp.name),
        **cm,
    }
    return frames, meta


def _clean_forensic_query_text(text: str) -> str:
    txt = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(txt) > 260:
        txt = txt[:260].rsplit(" ", 1)[0]
    return txt


def _decode_video_keyframes_fast(
    video_path: Path,
    fractions: Sequence[float] = SAMPLE_FRACTIONS,
) -> List[Image.Image]:
    """
    Lightweight 3-keyframe (`20%`, `50%`, `80%`) RGB PIL extractor using PyAV seek +
    OpenCV fallback without re-running optical flow or Lab colorimetry (`~12ms/clip`).
    """
    fp = Path(video_path)
    frames: List[Image.Image] = []
    duration_sec = 0.0
    try:
        with av.open(str(fp)) as container:
            v_streams = [s for s in container.streams if s.type == "video"]
            if v_streams:
                stream = v_streams[0]
                if stream.duration is not None and stream.time_base is not None:
                    duration_sec = float(stream.duration * stream.time_base)
                elif container.duration is not None:
                    duration_sec = float(container.duration) / 1_000_000.0
                tb = float(stream.time_base) if stream.time_base is not None else (1.0 / 30.0)
                start_pts = int(stream.start_time or 0)
                for frac in fractions:
                    target_sec = max(0.0, float(frac) * max(0.1, duration_sec))
                    target_pts = start_pts + int(target_sec / max(tb, 1e-9))
                    got_img: Optional[Image.Image] = None
                    try:
                        container.seek(target_pts, stream=stream, any_frame=False, backward=True)
                        for packet in container.demux(stream):
                            for fr in packet.decode():
                                got_img = fr.to_image().convert("RGB")
                                break
                            if got_img is not None:
                                break
                    except Exception:
                        got_img = None
                    if got_img is not None:
                        frames.append(got_img)
                if not frames:
                    container.seek(0)
                    for fr in container.decode(stream):
                        frames.append(fr.to_image().convert("RGB"))
                        if len(frames) >= len(fractions):
                            break
    except Exception:
        pass

    if len(frames) < len(fractions):
        cap = cv2.VideoCapture(str(fp))
        try:
            n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            frames = []
            for frac in fractions:
                idx = max(0, min(max(0, n_frames - 1), int(round(frac * max(1, n_frames - 1)))))
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, bgr = cap.read()
                if ok and bgr is not None and bgr.size > 0:
                    frames.append(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
        finally:
            cap.release()

    if not frames:
        raise RuntimeError(f"Unable to decode keyframes from {fp}")
    while len(frames) < len(fractions):
        frames.append(frames[-1].copy())
    return frames[: len(fractions)]


class OpenCLIPVisualMatcher:
    """
    GPU-accelerated OpenCLIP (`ViT-B-32`) + Google SigLIP (`ViT-B-16-SigLIP` / `webli`)
    Visual-Semantic B-Roll Indexer, Precision Forensic Reranker, Zero-Repeat Optimizer
    & Top-6 Slot Alternatives Engine (`v1.1.0` primary schema + `v1.0.0` SigLIP reranker cache).
    """

    SCHEMA_VERSION = "1.1.0"
    SIGLIP_SCHEMA_VERSION = "1.0.0"
    DEFAULT_SIGLIP_LOGIT_SCALE = 4.764997
    DEFAULT_SIGLIP_LOGIT_BIAS = -12.932437

    def __init__(
        self,
        model_name: str = "ViT-B-32",
        pretrained: str = "laion2b_s34b_b79k",
        index_dir: Path | str = DEFAULT_INDEX_DIR,
        pkg_root: Path | str = PKG_ROOT,
        device: Optional[str] = None,
        require_cuda: bool = True,
        negative_prompts: Sequence[str] = DEFAULT_NEGATIVE_ANACHRONISM_PROMPTS,
        anachronism_veto_threshold: float = 0.245,
        enable_siglip_rerank: bool = True,
        siglip_model_name: str = "ViT-B-16-SigLIP",
        siglip_pretrained: str = "webli",
        siglip_blend_weight: float = 0.48,
    ) -> None:
        torch.set_num_threads(2)
        cv2.setNumThreads(2)

        if device is None:
            if require_cuda and not torch.cuda.is_available():
                raise RuntimeError(
                    "CUDA is required for OpenCLIPVisualMatcher (AGENTS.md Rule #7/#9), "
                    "but torch.cuda.is_available() is False!"
                )
            device = "cuda" if torch.cuda.is_available() else "cpu"
        elif device.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError("Requested CUDA device for OpenCLIPVisualMatcher, but CUDA is unavailable!")

        self.device = device
        self.model_name = model_name
        self.pretrained = pretrained
        self.pkg_root = Path(pkg_root).resolve()
        self.index_dir = Path(index_dir).resolve()
        self.index_npz_path = self.index_dir / "openclip_broll_index.npz"
        self.index_meta_path = self.index_dir / "openclip_broll_meta.json"
        self.siglip_npz_path = self.index_dir / "siglip_broll_index.npz"
        self.siglip_meta_path = self.index_dir / "siglip_broll_meta.json"
        self.negative_prompts: Tuple[str, ...] = tuple(negative_prompts)
        self.anachronism_veto_threshold = float(anachronism_veto_threshold)

        self.enable_siglip_rerank = bool(enable_siglip_rerank)
        self.siglip_model_name = str(siglip_model_name)
        self.siglip_pretrained = str(siglip_pretrained)
        self.siglip_blend_weight = float(np.clip(siglip_blend_weight, 0.0, 0.85))
        self.siglip_logit_scale: float = self.DEFAULT_SIGLIP_LOGIT_SCALE
        self.siglip_logit_bias: float = self.DEFAULT_SIGLIP_LOGIT_BIAS

        self._model = None
        self._preprocess = None
        self._tokenizer = None
        self._neg_text_embs: Optional[np.ndarray] = None
        self._text_emb_cache: Dict[str, np.ndarray] = {}

        self._siglip_model = None
        self._siglip_preprocess = None
        self._siglip_tokenizer = None
        self._siglip_neg_text_embs: Optional[np.ndarray] = None
        self._siglip_text_emb_cache: Dict[str, np.ndarray] = {}

        self._action_veto_cache: Dict[str, Any] = {}
        self._action_eval_memo: Dict[Tuple[str, str, str], Optional[str]] = {}

        self.entries: List[Dict[str, Any]] = []
        self.frame_embeddings: Optional[np.ndarray] = None  # (N, 3, 512) float16
        self.clip_embeddings: Optional[np.ndarray] = None   # (N, 512) float32

        self.siglip_entries: List[Dict[str, Any]] = []
        self.siglip_frame_embeddings: Optional[np.ndarray] = None  # (M, 3, 768) float16
        self.siglip_clip_embeddings: Optional[np.ndarray] = None   # (M, 768) float32
        self._siglip_rel_to_idx: Dict[str, int] = {}

    def _ensure_model(self) -> None:
        if self._model is not None:
            return
        import open_clip

        precision = "amp" if self.device.startswith("cuda") else "fp32"
        model, _, preprocess = open_clip.create_model_and_transforms(
            self.model_name,
            pretrained=self.pretrained,
            device=self.device,
            precision=precision,
        )
        model.eval()
        self._model = model
        self._preprocess = preprocess
        self._tokenizer = open_clip.get_tokenizer(self.model_name)
        self._neg_text_embs = self.encode_texts(self.negative_prompts)

    def _ensure_siglip_model(self) -> None:
        if self._siglip_model is not None:
            return
        import open_clip

        precision = "amp" if self.device.startswith("cuda") else "fp32"
        model, _, preprocess = open_clip.create_model_and_transforms(
            self.siglip_model_name,
            pretrained=self.siglip_pretrained,
            device=self.device,
            precision=precision,
        )
        model.eval()
        if hasattr(model, "logit_scale") and model.logit_scale is not None:
            self.siglip_logit_scale = float(model.logit_scale.detach().float().cpu().item())
        if hasattr(model, "logit_bias") and model.logit_bias is not None:
            self.siglip_logit_bias = float(model.logit_bias.detach().float().cpu().item())
        self._siglip_model = model
        self._siglip_preprocess = preprocess
        self._siglip_tokenizer = open_clip.get_tokenizer(self.siglip_model_name)
        self._siglip_neg_text_embs = self.encode_siglip_texts(self.negative_prompts)

    def unload_siglip_model(self) -> None:
        """Politely frees SigLIP GPU weights on the 6 GB RTX 2060 while keeping CPU index/text caches warm."""
        if self._siglip_model is not None:
            self._siglip_model = None
            self._siglip_preprocess = None
            self._siglip_tokenizer = None
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def release_gpu_models(self, keep_primary: bool = False) -> None:
        """Releases SigLIP (and optionally primary OpenCLIP) GPU models so GroundingDINO/SAM2/Depth never OOM."""
        self._siglip_model = None
        self._siglip_preprocess = None
        self._siglip_tokenizer = None
        if not keep_primary:
            self._model = None
            self._preprocess = None
            self._tokenizer = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def encode_siglip_texts(self, texts: Sequence[str]) -> np.ndarray:
        """Encodes text prompts with `ViT-B-16-SigLIP` (`64`-token SentencePiece) into L2-normalized `(M, 768)`."""
        if not texts:
            return np.zeros((0, 768), dtype=np.float32)

        missing = [t for t in texts if t not in self._siglip_text_emb_cache]
        if missing:
            self._ensure_siglip_model()
            assert self._siglip_model is not None and self._siglip_tokenizer is not None
            tokens = self._siglip_tokenizer(list(missing)).to(self.device)
            use_amp = self.device.startswith("cuda")
            with torch.no_grad():
                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        feats = self._siglip_model.encode_text(tokens)
                else:
                    feats = self._siglip_model.encode_text(tokens)
                feats = feats.float()
                feats = feats / feats.norm(dim=-1, keepdim=True).clamp_min(1e-12)
                arr = feats.cpu().numpy().astype(np.float32)
            for txt, vec in zip(missing, arr):
                self._siglip_text_emb_cache[txt] = vec

        return np.stack([self._siglip_text_emb_cache[t] for t in texts], axis=0).astype(np.float32)

    def encode_siglip_pil_images(self, images: Sequence[Image.Image], batch_size: int = 96) -> np.ndarray:
        """Encodes PIL images with `ViT-B-16-SigLIP` in CUDA `float16` AMP batches into `(K, 768)`."""
        if not images:
            return np.zeros((0, 768), dtype=np.float32)
        self._ensure_siglip_model()
        assert self._siglip_model is not None and self._siglip_preprocess is not None

        chunks: List[np.ndarray] = []
        use_amp = self.device.startswith("cuda")
        for start in range(0, len(images), batch_size):
            batch_imgs = images[start : start + batch_size]
            tensor_batch = torch.stack(
                [self._siglip_preprocess(im.convert("RGB")) for im in batch_imgs], dim=0
            ).to(self.device, non_blocking=True)
            with torch.no_grad():
                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        feats = self._siglip_model.encode_image(tensor_batch)
                else:
                    feats = self._siglip_model.encode_image(tensor_batch)
                feats = feats.float()
                feats = feats / feats.norm(dim=-1, keepdim=True).clamp_min(1e-12)
                chunks.append(feats.cpu().numpy().astype(np.float32))
        return np.concatenate(chunks, axis=0)

    def _siglip_sigmoid_prob(self, raw_cos: np.ndarray | float) -> np.ndarray | float:
        scale = math.exp(float(self.siglip_logit_scale))
        bias = float(self.siglip_logit_bias)
        logits = np.clip(scale * np.asarray(raw_cos, dtype=np.float32) + bias, -30.0, 30.0)
        probs = 1.0 / (1.0 + np.exp(-logits))
        if np.ndim(raw_cos) == 0:
            return float(probs)
        return probs

    def _calibrate_siglip_to_openclip_scale(
        self, raw_cos: np.ndarray | float
    ) -> Tuple[np.ndarray | float, np.ndarray | float]:
        """
        Maps `ViT-B-16-SigLIP` (`webli`) cosine + learned Sigmoid probability onto OpenCLIP
        `ViT-B-32`'s `[0.12 .. 0.50]` similarity domain so downstream thresholds (`0.225` / `0.175`)
        stay 100% calibrated while fine-grained forensic apparatus gains sharp ranking precision.
        """
        probs = self._siglip_sigmoid_prob(raw_cos)
        raw_arr = np.asarray(raw_cos, dtype=np.float32)
        cal = np.clip(0.13 + (raw_arr - 0.015) * 2.15, 0.0, 0.47) + 0.085 * np.asarray(probs, dtype=np.float32)
        if np.ndim(raw_cos) == 0:
            return float(cal), float(probs)
        return cal, probs

    @staticmethod
    def _build_siglip_positive_prompts(transcript_text: str, topic_hint: str = "") -> List[str]:
        """
        Builds WebLI-aligned lowercase visual captions tailored to `ViT-B-16-SigLIP` (`webli`,
        64-token SentencePiece trained with Sigmoid Loss on WebLI image alt-texts).
        """
        clean_tr = _clean_forensic_query_text(transcript_text).lower()
        clean_hint = _clean_forensic_query_text(topic_hint).lower()
        poly_prof = compute_polysemy_disambiguation_profile(f"{transcript_text} {topic_hint}")
        prompts: List[str] = []
        if clean_tr and clean_hint:
            prompts.append(clean_tr)
            prompts.append(f"a close-up photo of {clean_tr}")
            prompts.append(f"{clean_hint}: {clean_tr}")
        elif clean_tr:
            prompts.append(clean_tr)
            prompts.append(f"a close-up photo of {clean_tr}")
        elif clean_hint:
            prompts.append(clean_hint)
            prompts.append(f"a photo of {clean_hint}")
        else:
            prompts.append("forensic laboratory equipment and crime scene evidence")
        for r_hint in poly_prof.get("route_hints") or []:
            prompts.append(f"a photo of {r_hint}")
        return prompts

    def encode_texts(self, texts: Sequence[str]) -> np.ndarray:
        """Encodes text prompts into L2-normalized `float32` numpy embeddings `(M, D)`."""
        if not texts:
            return np.zeros((0, 512), dtype=np.float32)

        missing = [t for t in texts if t not in self._text_emb_cache]
        if missing:
            self._ensure_model()
            assert self._model is not None and self._tokenizer is not None
            tokens = self._tokenizer(list(missing)).to(self.device)
            use_amp = self.device.startswith("cuda")
            with torch.no_grad():
                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        feats = self._model.encode_text(tokens)
                else:
                    feats = self._model.encode_text(tokens)
                feats = feats.float()
                feats = feats / feats.norm(dim=-1, keepdim=True).clamp_min(1e-12)
                arr = feats.cpu().numpy().astype(np.float32)
            for txt, vec in zip(missing, arr):
                self._text_emb_cache[txt] = vec

        return np.stack([self._text_emb_cache[t] for t in texts], axis=0).astype(np.float32)

    def encode_pil_images(self, images: Sequence[Image.Image], batch_size: int = 96) -> np.ndarray:
        """Encodes PIL images in GPU `float16` AMP batches into L2-normalized `float32` `(K, D)`."""
        if not images:
            return np.zeros((0, 512), dtype=np.float32)
        self._ensure_model()
        assert self._model is not None and self._preprocess is not None

        chunks: List[np.ndarray] = []
        use_amp = self.device.startswith("cuda")
        for start in range(0, len(images), batch_size):
            batch_imgs = images[start : start + batch_size]
            tensor_batch = torch.stack([self._preprocess(im.convert("RGB")) for im in batch_imgs], dim=0).to(
                self.device, non_blocking=True
            )
            with torch.no_grad():
                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        feats = self._model.encode_image(tensor_batch)
                else:
                    feats = self._model.encode_image(tensor_batch)
                feats = feats.float()
                feats = feats / feats.norm(dim=-1, keepdim=True).clamp_min(1e-12)
                chunks.append(feats.cpu().numpy().astype(np.float32))
        return np.concatenate(chunks, axis=0)

    def _compute_anachronism_metrics(self, frame_embs_3d: np.ndarray) -> List[Dict[str, Any]]:
        if frame_embs_3d.shape[0] == 0:
            return []
        if self._neg_text_embs is None:
            self._neg_text_embs = self.encode_texts(self.negative_prompts)

        f32 = frame_embs_3d.astype(np.float32)
        sims = np.einsum("nfd,pd->nfp", f32, self._neg_text_embs)
        max_per_prompt = np.max(sims, axis=1)
        mean_per_prompt = np.mean(sims, axis=1)

        out: List[Dict[str, Any]] = []
        for idx in range(frame_embs_3d.shape[0]):
            worst_p_idx = int(np.argmax(max_per_prompt[idx]))
            max_sc = float(max_per_prompt[idx, worst_p_idx])
            mean_sc = float(mean_per_prompt[idx, worst_p_idx])
            out.append(
                {
                    "anachronism_max_score": round(max_sc, 4),
                    "anachronism_mean_score": round(mean_sc, 4),
                    "anachronism_worst_prompt": self.negative_prompts[worst_p_idx],
                    "anachronism_prompt_scores": {
                        self.negative_prompts[p]: round(float(max_per_prompt[idx, p]), 4)
                        for p in range(len(self.negative_prompts))
                    },
                    "anachronism_vetoed": bool(max_sc >= self.anachronism_veto_threshold),
                }
            )
        return out

    @staticmethod
    def _has_v1_1_fields(ent: Dict[str, Any]) -> bool:
        return (
            "cct_k" in ent
            and "mean_luma" in ent
            and "mean_sat" in ent
            and "crushed_black_pct" in ent
            and "motion_flow_px_s" in ent
            and "is_cannibalized" in ent
        )

    def build_or_update_siglip_index(
        self,
        *,
        max_workers: int = 4,
        batch_size: int = 96,
        force_rebuild: bool = False,
        predecoded_by_rel: Optional[Dict[str, List[Image.Image]]] = None,
    ) -> Dict[str, Any]:
        """
        Builds or incrementally updates `assets/visual_index/siglip_broll_index.npz` +
        `siglip_broll_meta.json` (`v1.0.0`, `ViT-B-16-SigLIP` / `webli`, `768`-D) for all
        reusable B-roll videos (`is_reusable_broll == True`) in `self.entries`.
        Warm reload completes in `<0.1s` with `0` GPU model loads.
        """
        t0 = time.perf_counter()
        self.index_dir.mkdir(parents=True, exist_ok=True)
        reusable_targets = [ent for ent in self.entries if ent.get("is_reusable_broll", False)]

        cached_map: Dict[Tuple[str, int, int], int] = {}
        cached_entries: List[Dict[str, Any]] = []
        cached_frame_embs: Optional[np.ndarray] = None
        cached_clip_embs: Optional[np.ndarray] = None
        cached_schema = ""

        if (
            not force_rebuild
            and self.siglip_meta_path.is_file()
            and self.siglip_npz_path.is_file()
        ):
            try:
                s_meta = json.loads(self.siglip_meta_path.read_text(encoding="utf-8"))
                cached_schema = str(s_meta.get("schema_version") or "")
                if (
                    cached_schema == self.SIGLIP_SCHEMA_VERSION
                    and s_meta.get("model_name") == self.siglip_model_name
                    and s_meta.get("pretrained") == self.siglip_pretrained
                    and tuple(s_meta.get("negative_anachronism_prompts") or ()) == self.negative_prompts
                ):
                    if s_meta.get("logit_scale") is not None:
                        self.siglip_logit_scale = float(s_meta["logit_scale"])
                    if s_meta.get("logit_bias") is not None:
                        self.siglip_logit_bias = float(s_meta["logit_bias"])
                    with np.load(str(self.siglip_npz_path)) as npz:
                        sf_arr = np.array(npz["frame_embeddings"], copy=True)
                        sc_arr = np.array(npz["clip_embeddings"], copy=True)
                    s_ents = s_meta.get("entries") or []
                    if len(s_ents) == sf_arr.shape[0] == sc_arr.shape[0]:
                        cached_entries = s_ents
                        cached_frame_embs = sf_arr
                        cached_clip_embs = sc_arr
                        for idx_s, s_ent in enumerate(s_ents):
                            s_key = (
                                str(s_ent.get("rel_path")),
                                int(s_ent.get("size", -1)),
                                int(s_ent.get("mtime_ns", -1)),
                            )
                            cached_map[s_key] = idx_s
            except Exception:
                cached_map = {}

        # Warm fast-path: 100% cache hit -> zero GPU/PyAV work (<0.1s!)
        if (
            cached_schema == self.SIGLIP_SCHEMA_VERSION
            and cached_frame_embs is not None
            and cached_clip_embs is not None
            and len(reusable_targets) == len(cached_entries)
            and all(
                cached_map.get(
                    (str(t.get("rel_path")), int(t.get("size", -1)), int(t.get("mtime_ns", -1)))
                )
                == i
                for i, t in enumerate(reusable_targets)
            )
        ):
            self.siglip_entries = cached_entries
            self.siglip_frame_embeddings = cached_frame_embs
            self.siglip_clip_embeddings = cached_clip_embs
            self._siglip_rel_to_idx = {
                str(e.get("rel_path")): idx_e for idx_e, e in enumerate(self.siglip_entries)
            }
            return {
                "schema_version": self.SIGLIP_SCHEMA_VERSION,
                "model_name": self.siglip_model_name,
                "pretrained": self.siglip_pretrained,
                "reusable_videos": len(self.siglip_entries),
                "reused_from_cache": len(self.siglip_entries),
                "newly_encoded": 0,
                "failed_count": 0,
                "elapsed_sec": round(time.perf_counter() - t0, 4),
                "siglip_npz_path": str(self.siglip_npz_path),
                "siglip_meta_path": str(self.siglip_meta_path),
            }

        to_encode_pos: List[int] = []
        for idx_t, t_ent in enumerate(reusable_targets):
            s_key = (
                str(t_ent.get("rel_path")),
                int(t_ent.get("size", -1)),
                int(t_ent.get("mtime_ns", -1)),
            )
            if s_key not in cached_map or cached_frame_embs is None or cached_clip_embs is None:
                to_encode_pos.append(idx_t)

        decoded_frames_map: Dict[int, List[Image.Image]] = {}
        owned_pil_to_close: List[Image.Image] = []
        failed_siglip: List[str] = []

        if to_encode_pos:
            need_disk_decode: List[int] = []
            for idx_t in to_encode_pos:
                rel_p = str(reusable_targets[idx_t].get("rel_path"))
                if predecoded_by_rel and rel_p in predecoded_by_rel:
                    decoded_frames_map[idx_t] = predecoded_by_rel[rel_p]
                else:
                    need_disk_decode.append(idx_t)

            if need_disk_decode:
                workers = max(1, min(4, int(max_workers)))

                def _decode_siglip_item(idx_item: int) -> Tuple[int, Optional[List[Image.Image]], Optional[str]]:
                    rel_item = str(reusable_targets[idx_item].get("rel_path"))
                    fp_item = (self.pkg_root / rel_item).resolve()
                    try:
                        frs = _decode_video_keyframes_fast(fp_item, SAMPLE_FRACTIONS)
                        return idx_item, frs, None
                    except Exception as exc:
                        return idx_item, None, f"{fp_item.name}: {exc}"

                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for idx_item, frs, err in pool.map(_decode_siglip_item, need_disk_decode):
                        if frs is not None:
                            decoded_frames_map[idx_item] = frs
                            owned_pil_to_close.extend(frs)
                        elif err:
                            failed_siglip.append(err)

        new_siglip_frame_map: Dict[int, np.ndarray] = {}
        new_siglip_anach_map: Dict[int, Tuple[float, float, str]] = {}
        had_model_before = self._siglip_model is not None

        if decoded_frames_map:
            ordered_s = sorted(decoded_frames_map.keys())
            flat_s_imgs: List[Image.Image] = []
            for idx_s in ordered_s:
                flat_s_imgs.extend(decoded_frames_map[idx_s])
            flat_s_embs = self.encode_siglip_pil_images(flat_s_imgs, batch_size=batch_size)
            if self._siglip_neg_text_embs is None:
                self._siglip_neg_text_embs = self.encode_siglip_texts(self.negative_prompts)

            n_s = len(ordered_s)
            k_f = len(SAMPLE_FRACTIONS)
            s_reshaped = flat_s_embs.reshape(n_s, k_f, -1)
            neg_sims_all = np.einsum("nfd,pd->nfp", s_reshaped, self._siglip_neg_text_embs)
            max_neg_per_p = np.max(neg_sims_all, axis=1)

            for pos_i, idx_s in enumerate(ordered_s):
                new_siglip_frame_map[idx_s] = s_reshaped[pos_i]
                w_idx = int(np.argmax(max_neg_per_p[pos_i]))
                raw_neg = float(max_neg_per_p[pos_i, w_idx])
                prob_neg = float(self._siglip_sigmoid_prob(raw_neg))
                new_siglip_anach_map[idx_s] = (raw_neg, prob_neg, self.negative_prompts[w_idx])

            for im_c in owned_pil_to_close:
                try:
                    im_c.close()
                except Exception:
                    pass

            if not had_model_before:
                self.unload_siglip_model()

        final_s_entries: List[Dict[str, Any]] = []
        final_s_frames: List[np.ndarray] = []
        final_s_clips: List[np.ndarray] = []
        s_reused = 0
        s_encoded = 0

        for idx_t, t_ent in enumerate(reusable_targets):
            rel_p = str(t_ent.get("rel_path"))
            sz = int(t_ent.get("size", -1))
            mt = int(t_ent.get("mtime_ns", -1))
            s_key = (rel_p, sz, mt)
            if s_key in cached_map and cached_frame_embs is not None and cached_clip_embs is not None:
                c_i = cached_map[s_key]
                final_s_entries.append(dict(cached_entries[c_i]))
                final_s_frames.append(cached_frame_embs[c_i].astype(np.float16))
                final_s_clips.append(cached_clip_embs[c_i].astype(np.float32))
                s_reused += 1
            elif idx_t in new_siglip_frame_map:
                sf32 = new_siglip_frame_map[idx_t]
                sc32 = np.mean(sf32, axis=0)
                sc_norm = float(np.linalg.norm(sc32))
                if sc_norm > 1e-12:
                    sc32 = sc32 / sc_norm
                raw_n, prob_n, worst_p = new_siglip_anach_map[idx_t]
                final_s_entries.append(
                    {
                        "rel_path": rel_p,
                        "public_src": t_ent.get("public_src", ""),
                        "filename": t_ent.get("filename", ""),
                        "size": sz,
                        "mtime_ns": mt,
                        "siglip_anachronism_raw": round(raw_n, 4),
                        "siglip_anachronism_prob": round(prob_n, 4),
                        "siglip_anachronism_worst_prompt": worst_p,
                    }
                )
                final_s_frames.append(sf32.astype(np.float16))
                final_s_clips.append(sc32.astype(np.float32))
                s_encoded += 1

        s_dim = final_s_clips[0].shape[-1] if final_s_clips else 768
        self.siglip_entries = final_s_entries
        self.siglip_frame_embeddings = (
            np.stack(final_s_frames, axis=0).astype(np.float16)
            if final_s_frames
            else np.zeros((0, len(SAMPLE_FRACTIONS), s_dim), dtype=np.float16)
        )
        self.siglip_clip_embeddings = (
            np.stack(final_s_clips, axis=0).astype(np.float32)
            if final_s_clips
            else np.zeros((0, s_dim), dtype=np.float32)
        )
        self._siglip_rel_to_idx = {
            str(e.get("rel_path")): idx_e for idx_e, e in enumerate(self.siglip_entries)
        }

        def _win32_replace_siglip(src_fp: Path, dst_fp: Path) -> None:
            for attempt in range(5):
                try:
                    os.replace(str(src_fp), str(dst_fp))
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.06 * (attempt + 1))

        if s_encoded > 0 or not self.siglip_npz_path.is_file() or len(final_s_entries) != len(cached_entries):
            tmp_s_npz = self.index_dir / f"siglip_broll_index.__tmp__{os.getpid()}.npz"
            np.savez_compressed(
                str(tmp_s_npz),
                frame_embeddings=self.siglip_frame_embeddings,
                clip_embeddings=self.siglip_clip_embeddings,
            )
            _win32_replace_siglip(tmp_s_npz, self.siglip_npz_path)
        for stale_s in self.index_dir.glob("siglip_broll_index.__tmp__*.npz"):
            stale_s.unlink(missing_ok=True)

        s_meta_payload = {
            "schema_version": self.SIGLIP_SCHEMA_VERSION,
            "model_name": self.siglip_model_name,
            "pretrained": self.siglip_pretrained,
            "embed_dim": int(s_dim),
            "logit_scale": round(float(self.siglip_logit_scale), 6),
            "logit_bias": round(float(self.siglip_logit_bias), 6),
            "sample_fractions": list(SAMPLE_FRACTIONS),
            "negative_anachronism_prompts": list(self.negative_prompts),
            "reusable_broll_videos": len(self.siglip_entries),
            "updated_at_epoch": round(time.time(), 3),
            "failed_files": failed_siglip,
            "entries": self.siglip_entries,
        }
        tmp_s_meta = self.index_dir / f"siglip_broll_meta.__tmp__{os.getpid()}.json"
        tmp_s_meta.write_text(json.dumps(s_meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        _win32_replace_siglip(tmp_s_meta, self.siglip_meta_path)

        return {
            "schema_version": self.SIGLIP_SCHEMA_VERSION,
            "model_name": self.siglip_model_name,
            "pretrained": self.siglip_pretrained,
            "reusable_videos": len(self.siglip_entries),
            "reused_from_cache": s_reused,
            "newly_encoded": s_encoded,
            "failed_count": len(failed_siglip),
            "elapsed_sec": round(time.perf_counter() - t0, 4),
            "siglip_npz_path": str(self.siglip_npz_path),
            "siglip_meta_path": str(self.siglip_meta_path),
        }

    def build_or_update_index(
        self,
        video_files: Optional[Sequence[Path | str]] = None,
        max_workers: int = 4,
        batch_size: int = 96,
        force_rebuild: bool = False,
    ) -> Dict[str, Any]:
        """
        Builds or incrementally updates `assets/visual_index/openclip_broll_index.npz` +
        `openclip_broll_meta.json` (`v1.1.0`) keyed by `(rel_path, size, mtime_ns)`.
        Warm incremental checks complete in `<0.4s` (`<1s` invariant).
        """
        t0 = time.perf_counter()
        self.index_dir.mkdir(parents=True, exist_ok=True)

        if video_files is None:
            current_records = _collect_canonical_broll_records_fast(
                pkg_root=self.pkg_root, include_timeline_refs=True
            )
        else:
            current_records = []
            seen_rel: set[str] = set()
            for fp_in in video_files:
                fp = Path(fp_in)
                if not fp.is_file():
                    continue
                fp_res = fp.resolve()
                try:
                    rel_path = fp_res.relative_to(self.pkg_root).as_posix()
                except ValueError:
                    rel_path = fp_res.as_posix()
                if rel_path in seen_rel:
                    continue
                seen_rel.add(rel_path)
                st = fp_res.stat()
                current_records.append((fp_res, rel_path, int(st.st_size), int(st.st_mtime_ns)))

        current_records.sort(key=lambda r: r[1].lower())

        cached_map: Dict[Tuple[str, int, int], int] = {}
        cached_entries: List[Dict[str, Any]] = []
        cached_frame_embs: Optional[np.ndarray] = None
        cached_clip_embs: Optional[np.ndarray] = None
        cached_schema = ""

        if (
            not force_rebuild
            and self.index_meta_path.is_file()
            and self.index_npz_path.is_file()
        ):
            try:
                meta_doc = json.loads(self.index_meta_path.read_text(encoding="utf-8"))
                cached_schema = str(meta_doc.get("schema_version") or "")
                if (
                    cached_schema in ("1.0.0", self.SCHEMA_VERSION)
                    and meta_doc.get("model_name") == self.model_name
                    and meta_doc.get("pretrained") == self.pretrained
                    and tuple(meta_doc.get("negative_anachronism_prompts") or ()) == self.negative_prompts
                ):
                    with np.load(str(self.index_npz_path)) as npz:
                        f_arr = np.array(npz["frame_embeddings"], copy=True)
                        c_arr = np.array(npz["clip_embeddings"], copy=True)
                    ents = meta_doc.get("entries") or []
                    if len(ents) == f_arr.shape[0] == c_arr.shape[0]:
                        cached_entries = ents
                        cached_frame_embs = f_arr
                        cached_clip_embs = c_arr
                        for idx_e, ent in enumerate(ents):
                            key = (
                                str(ent.get("rel_path")),
                                int(ent.get("size", -1)),
                                int(ent.get("mtime_ns", -1)),
                            )
                            cached_map[key] = idx_e
            except Exception:
                cached_map = {}

        # Fast-path: 100% v1.1.0 cache hit in identical order -> zero GPU/PyAV work (<0.4s!)
        if (
            cached_schema == self.SCHEMA_VERSION
            and cached_frame_embs is not None
            and cached_clip_embs is not None
            and len(current_records) == len(cached_entries)
            and all(
                cached_map.get((rel_p, sz, mt)) == i and self._has_v1_1_fields(cached_entries[i])
                for i, (_, rel_p, sz, mt) in enumerate(current_records)
            )
        ):
            self.entries = cached_entries
            self.frame_embeddings = cached_frame_embs
            self.clip_embeddings = cached_clip_embs
            siglip_stats: Optional[Dict[str, Any]] = None
            if self.enable_siglip_rerank:
                siglip_stats = self.build_or_update_siglip_index(
                    max_workers=max_workers,
                    batch_size=batch_size,
                    force_rebuild=force_rebuild,
                )
            elapsed = time.perf_counter() - t0
            return {
                "schema_version": self.SCHEMA_VERSION,
                "total_videos": len(self.entries),
                "reusable_broll_videos": sum(1 for e in self.entries if e.get("is_reusable_broll")),
                "reused_from_cache": len(self.entries),
                "newly_encoded": 0,
                "color_motion_enriched": 0,
                "failed_count": 0,
                "elapsed_sec": round(elapsed, 4),
                "index_npz_path": str(self.index_npz_path),
                "index_meta_path": str(self.index_meta_path),
                "siglip_reranker_enabled": bool(self.enable_siglip_rerank),
                "siglip_index_ready": bool(
                    self.siglip_npz_path.is_file() and self.siglip_meta_path.is_file()
                ),
                "siglip_model": f"{self.siglip_model_name} ({self.siglip_pretrained})",
                "siglip_reusable_videos": len(self.siglip_entries),
                "siglip_index_npz_path": str(self.siglip_npz_path),
                "siglip_index_meta_path": str(self.siglip_meta_path),
                "siglip_index_stats": siglip_stats,
            }

        prov_auditor = _load_provenance_auditor_instance()

        # Identify videos needing fresh OpenCLIP GPU encoding vs lightweight v1.1 color/motion enrichment
        to_encode_indices: List[int] = []
        to_enrich_indices: List[int] = []
        for idx_r, (_, rel_p, sz, mt) in enumerate(current_records):
            key = (rel_p, sz, mt)
            if key not in cached_map or cached_frame_embs is None or cached_clip_embs is None:
                to_encode_indices.append(idx_r)
            else:
                c_ent = cached_entries[cached_map[key]]
                if not self._has_v1_1_fields(c_ent):
                    to_enrich_indices.append(idx_r)

        workers = max(1, min(4, int(max_workers)))
        enriched_meta_map: Dict[int, Dict[str, Any]] = {}
        if to_enrich_indices:
            def _enrich_item(idx_item: int) -> Tuple[int, Dict[str, Any]]:
                fp_item = current_records[idx_item][0]
                cm = probe_video_color_and_motion(fp_item)
                cm["sbv_id"] = _extract_sbv_id(fp_item.name)
                return idx_item, cm

            with ThreadPoolExecutor(max_workers=workers) as pool:
                for idx_item, cm_res in pool.map(_enrich_item, to_enrich_indices):
                    enriched_meta_map[idx_item] = cm_res

        newly_decoded: Dict[int, Tuple[List[Image.Image], Dict[str, Any]]] = {}
        failed_files: List[str] = []
        if to_encode_indices:
            def _decode_item(idx_item: int) -> Tuple[int, Optional[List[Image.Image]], Optional[Dict[str, Any]], Optional[str]]:
                fp_item = current_records[idx_item][0]
                try:
                    frs, m_info = extract_video_keyframes_and_meta(fp_item, SAMPLE_FRACTIONS)
                    return idx_item, frs, m_info, None
                except Exception as exc:
                    return idx_item, None, None, f"{fp_item.name}: {exc}"

            with ThreadPoolExecutor(max_workers=workers) as pool:
                for idx_item, frs, m_info, err in pool.map(_decode_item, to_encode_indices):
                    if frs is not None and m_info is not None:
                        newly_decoded[idx_item] = (frs, m_info)
                    elif err:
                        failed_files.append(err)

        new_frame_embs_map: Dict[int, np.ndarray] = {}
        new_anach_map: Dict[int, Dict[str, Any]] = {}
        predecoded_for_siglip: Dict[str, List[Image.Image]] = {}
        flat_images_to_close: List[Image.Image] = []
        if newly_decoded:
            ordered_new = sorted(newly_decoded.keys())
            flat_images: List[Image.Image] = []
            for idx_n in ordered_new:
                frs_n = newly_decoded[idx_n][0]
                flat_images.extend(frs_n)
                predecoded_for_siglip[current_records[idx_n][1]] = frs_n
            flat_images_to_close = flat_images
            flat_embs = self.encode_pil_images(flat_images, batch_size=batch_size)
            n_new = len(ordered_new)
            k_frames = len(SAMPLE_FRACTIONS)
            reshaped = flat_embs.reshape(n_new, k_frames, -1)
            anach_list = self._compute_anachronism_metrics(reshaped)
            for pos, idx_n in enumerate(ordered_new):
                new_frame_embs_map[idx_n] = reshaped[pos]
                new_anach_map[idx_n] = anach_list[pos]
            if not self.enable_siglip_rerank:
                for im in flat_images_to_close:
                    try:
                        im.close()
                    except Exception:
                        pass
                flat_images_to_close = []

        final_entries: List[Dict[str, Any]] = []
        final_frame_list: List[np.ndarray] = []
        final_clip_list: List[np.ndarray] = []
        reused_count = 0
        encoded_count = 0
        enriched_count = 0

        for idx_r, (fp_res, rel_p, sz, mt) in enumerate(current_records):
            key = (rel_p, sz, mt)
            if key in cached_map and cached_frame_embs is not None and cached_clip_embs is not None:
                c_idx = cached_map[key]
                ent_copy = dict(cached_entries[c_idx])
                if idx_r in enriched_meta_map:
                    ent_copy.update(enriched_meta_map[idx_r])
                    enriched_count += 1
                if "sbv_id" not in ent_copy:
                    ent_copy["sbv_id"] = _extract_sbv_id(fp_res.name)
                if "is_cannibalized" not in ent_copy:
                    if ent_copy.get("is_reusable_broll") and prov_auditor is not None:
                        try:
                            p_chk = prov_auditor.audit_clip_against_downloads(str(fp_res), threshold=10)
                            ent_copy["is_cannibalized"] = bool(p_chk.get("is_cannibalized", False))
                        except Exception:
                            ent_copy["is_cannibalized"] = False
                    else:
                        ent_copy["is_cannibalized"] = False
                final_entries.append(ent_copy)
                final_frame_list.append(cached_frame_embs[c_idx].astype(np.float16))
                final_clip_list.append(cached_clip_embs[c_idx].astype(np.float32))
                reused_count += 1
            elif idx_r in new_frame_embs_map:
                _, v_meta = newly_decoded[idx_r]
                f_emb32 = new_frame_embs_map[idx_r]
                c_emb32 = np.mean(f_emb32, axis=0)
                c_norm = float(np.linalg.norm(c_emb32))
                if c_norm > 1e-12:
                    c_emb32 = c_emb32 / c_norm

                pub_src, bucket, is_reusable = disk_path_to_public_media_src(fp_res, pkg_root=self.pkg_root)
                parent_cat = fp_res.parent.name
                filename_low = fp_res.name.lower()
                cliche_name_hit = any(sub in filename_low for sub in BANNED_STOCK_CLICHE_SUBSTRINGS)
                anach_info = dict(new_anach_map[idx_r])
                if cliche_name_hit:
                    anach_info["anachronism_vetoed"] = True
                    anach_info["stock_cliche_filename_veto"] = True
                else:
                    anach_info["stock_cliche_filename_veto"] = False

                is_cannibalized = False
                if is_reusable and prov_auditor is not None:
                    try:
                        p_chk = prov_auditor.audit_clip_against_downloads(str(fp_res), threshold=10)
                        is_cannibalized = bool(p_chk.get("is_cannibalized", False))
                    except Exception:
                        is_cannibalized = False

                entry = {
                    "rel_path": rel_p,
                    "public_src": pub_src,
                    "filename": fp_res.name,
                    "bucket": bucket,
                    "category": parent_cat,
                    "is_reusable_broll": is_reusable,
                    "is_cannibalized": is_cannibalized,
                    "size": sz,
                    "mtime_ns": mt,
                    **v_meta,
                    **anach_info,
                }
                final_entries.append(entry)
                final_frame_list.append(f_emb32.astype(np.float16))
                final_clip_list.append(c_emb32.astype(np.float32))
                encoded_count += 1

        embed_dim = final_clip_list[0].shape[-1] if final_clip_list else 512
        self.entries = final_entries
        self.frame_embeddings = (
            np.stack(final_frame_list, axis=0).astype(np.float16)
            if final_frame_list
            else np.zeros((0, len(SAMPLE_FRACTIONS), embed_dim), dtype=np.float16)
        )
        self.clip_embeddings = (
            np.stack(final_clip_list, axis=0).astype(np.float32)
            if final_clip_list
            else np.zeros((0, embed_dim), dtype=np.float32)
        )

        def _win32_safe_replace(src_fp: Path, dst_fp: Path) -> None:
            for attempt in range(5):
                try:
                    os.replace(str(src_fp), str(dst_fp))
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.06 * (attempt + 1))

        # Rewrite .npz only when embeddings changed or missing
        if encoded_count > 0 or not self.index_npz_path.is_file() or len(final_entries) != len(cached_entries):
            tmp_npz = self.index_dir / f"openclip_broll_index.__tmp__{os.getpid()}.npz"
            np.savez_compressed(
                str(tmp_npz),
                frame_embeddings=self.frame_embeddings,
                clip_embeddings=self.clip_embeddings,
            )
            _win32_safe_replace(tmp_npz, self.index_npz_path)
        for stale_tmp in self.index_dir.glob("openclip_broll_index.__tmp__*.npz"):
            stale_tmp.unlink(missing_ok=True)
        (self.index_dir / "openclip_broll_index.__tmp__.npz").unlink(missing_ok=True)

        meta_payload = {
            "schema_version": self.SCHEMA_VERSION,
            "model_name": self.model_name,
            "pretrained": self.pretrained,
            "sample_fractions": list(SAMPLE_FRACTIONS),
            "negative_anachronism_prompts": list(self.negative_prompts),
            "anachronism_veto_threshold": self.anachronism_veto_threshold,
            "total_videos": len(self.entries),
            "reusable_broll_videos": sum(1 for e in self.entries if e.get("is_reusable_broll")),
            "updated_at_epoch": round(time.time(), 3),
            "failed_files": failed_files,
            "entries": self.entries,
        }
        tmp_meta = self.index_dir / f"openclip_broll_meta.__tmp__{os.getpid()}.json"
        tmp_meta.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        _win32_safe_replace(tmp_meta, self.index_meta_path)

        siglip_stats: Optional[Dict[str, Any]] = None
        if self.enable_siglip_rerank:
            try:
                siglip_stats = self.build_or_update_siglip_index(
                    max_workers=max_workers,
                    batch_size=batch_size,
                    force_rebuild=force_rebuild,
                    predecoded_by_rel=predecoded_for_siglip,
                )
            finally:
                for im in flat_images_to_close:
                    try:
                        im.close()
                    except Exception:
                        pass

        elapsed = time.perf_counter() - t0
        return {
            "schema_version": self.SCHEMA_VERSION,
            "total_videos": len(self.entries),
            "reusable_broll_videos": meta_payload["reusable_broll_videos"],
            "reused_from_cache": reused_count,
            "newly_encoded": encoded_count,
            "color_motion_enriched": enriched_count,
            "failed_count": len(failed_files),
            "elapsed_sec": round(elapsed, 4),
            "index_npz_path": str(self.index_npz_path),
            "index_meta_path": str(self.index_meta_path),
            "siglip_reranker_enabled": bool(self.enable_siglip_rerank),
            "siglip_index_ready": bool(
                self.siglip_npz_path.is_file() and self.siglip_meta_path.is_file()
            ),
            "siglip_model": f"{self.siglip_model_name} ({self.siglip_pretrained})",
            "siglip_reusable_videos": len(self.siglip_entries),
            "siglip_index_npz_path": str(self.siglip_npz_path),
            "siglip_index_meta_path": str(self.siglip_meta_path),
            "siglip_index_stats": siglip_stats,
        }

    def score_arbitrary_pil_frames(
        self,
        pil_frames: Sequence[Image.Image],
        transcript_text: str,
        topic_hint: str = "",
    ) -> Dict[str, Any]:
        if not pil_frames:
            raise ValueError("pil_frames must be non-empty")
        frame_embs = self.encode_pil_images(pil_frames)
        pos_prompts = self._build_positive_prompts(transcript_text, topic_hint)
        pos_embs = self.encode_texts(pos_prompts)

        if self._neg_text_embs is None:
            self._neg_text_embs = self.encode_texts(self.negative_prompts)

        pos_sims = frame_embs @ pos_embs.T
        max_frame_pos = float(np.max(pos_sims))
        mean_frame_pos = float(np.mean(np.max(pos_sims, axis=1)))
        openclip_pos = 0.65 * max_frame_pos + 0.35 * mean_frame_pos

        siglip_raw = 0.0
        siglip_prob = 0.0
        siglip_anach_prob = 0.0
        used_siglip = False
        positive_sim = openclip_pos

        if self.enable_siglip_rerank:
            s_frame_embs = self.encode_siglip_pil_images(pil_frames)
            s_pos_prompts = self._build_siglip_positive_prompts(transcript_text, topic_hint)
            s_pos_embs = self.encode_siglip_texts(s_pos_prompts)
            if self._siglip_neg_text_embs is None:
                self._siglip_neg_text_embs = self.encode_siglip_texts(self.negative_prompts)
            s_pos_sims = s_frame_embs @ s_pos_embs.T
            siglip_raw = 0.70 * float(np.max(s_pos_sims)) + 0.30 * float(np.mean(np.max(s_pos_sims, axis=1)))
            siglip_cal, siglip_prob_val = self._calibrate_siglip_to_openclip_scale(siglip_raw)
            siglip_prob = float(siglip_prob_val)
            w_s = self.siglip_blend_weight
            positive_sim = (1.0 - w_s) * openclip_pos + w_s * float(siglip_cal)
            s_neg_max = float(np.max(s_frame_embs @ self._siglip_neg_text_embs.T))
            siglip_anach_prob = float(self._siglip_sigmoid_prob(s_neg_max))
            used_siglip = True

        neg_sims = frame_embs @ self._neg_text_embs.T
        max_per_neg = np.max(neg_sims, axis=0)
        worst_idx = int(np.argmax(max_per_neg))
        anach_max = float(max_per_neg[worst_idx])

        vetoed = bool(
            anach_max >= self.anachronism_veto_threshold
            or (anach_max >= 0.215 and anach_max > positive_sim + 0.010)
            or (used_siglip and siglip_anach_prob >= 0.72 and siglip_prob < 0.45)
        )
        penalty = max(0.0, anach_max - 0.175) * 0.70 + (0.25 if vetoed else 0.0)
        net_score = positive_sim - penalty

        return {
            "positive_similarity": round(positive_sim, 4),
            "openclip_similarity": round(openclip_pos, 4),
            "siglip_similarity": round(siglip_raw, 4) if used_siglip else None,
            "siglip_prob": round(siglip_prob, 4) if used_siglip else None,
            "siglip_reranked": used_siglip,
            "anachronism_max_score": round(anach_max, 4),
            "anachronism_worst_prompt": self.negative_prompts[worst_idx],
            "anachronism_prompt_scores": {
                self.negative_prompts[i]: round(float(max_per_neg[i]), 4)
                for i in range(len(self.negative_prompts))
            },
            "anachronism_penalty": round(penalty, 4),
            "vetoed": vetoed,
            "net_score": round(net_score, 4),
        }

    @staticmethod
    def _build_positive_prompts(transcript_text: str, topic_hint: str = "") -> List[str]:
        clean_tr = _clean_forensic_query_text(transcript_text)
        clean_hint = _clean_forensic_query_text(topic_hint)
        poly_prof = compute_polysemy_disambiguation_profile(f"{transcript_text} {topic_hint}")
        prompts: List[str] = []
        if clean_hint and clean_tr:
            prompts.append(f"dark 1990s 2000s forensic crime documentary footage of {clean_hint}, {clean_tr}")
            prompts.append(f"{clean_hint}: {clean_tr}")
        elif clean_tr:
            prompts.append(f"dark 1990s 2000s forensic crime documentary footage of {clean_tr}")
            prompts.append(clean_tr)
        elif clean_hint:
            prompts.append(f"dark 1990s 2000s forensic crime documentary footage of {clean_hint}")
        else:
            prompts.append("dark 1990s forensic crime scene investigation documentary B-roll")
        for r_hint in poly_prof.get("route_hints") or []:
            prompts.append(f"dark 1990s 2000s forensic documentary footage of {r_hint}")
        return prompts

    def rank_broll_for_context(
        self,
        transcript_text: str,
        topic_hint: str = "",
        top_k: int = 10,
        *,
        reusable_only: bool = True,
        require_browser_h264: bool = True,
        min_duration_sec: float = 0.0,
        exclude_rel_paths: Optional[Iterable[str]] = None,
        exclude_phashes: Optional[Iterable[str]] = None,
        exclude_sbv_ids: Optional[Iterable[str]] = None,
        phash_dup_threshold: int = 4,
        prefer_kinetic_motion: bool = False,
        target_cct_k: Optional[float] = None,
        allow_nocturnal_dark: Optional[bool] = None,
        case_dossier: Optional[Dict[str, Any]] = None,
        include_vetoed: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Ranks indexed B-roll videos for `(transcript_text, topic_hint)` combining:
        1. Positive OpenCLIP visual-semantic cosine similarity (`0.65 * max_frame + 0.35 * clip_mean`)
        2. Negative Anachronism & Stock-Cliche Veto scoring (`DEFAULT_NEGATIVE_ANACHRONISM_PROMPTS`)
        3. Pitch-black ultra-dark veto (`mean_luma < 20.0` unless explicit nocturnal cue)
        4. Kinetic camera motion boost (`motion_flow_px_s >= 1.2`) when `prefer_kinetic_motion=True`
        5. `ActionLevelVetoEngine(case_dossier)`, `ProvenanceAuditor` (`is_cannibalized == False`),
           browser-native H.264 `yuv420p`, physical duration, and `SBV`/pHash deduplication.
        """
        if self.frame_embeddings is None or self.clip_embeddings is None or not self.entries:
            self.build_or_update_index()
        elif self.enable_siglip_rerank and (
            self.siglip_frame_embeddings is None or self.siglip_clip_embeddings is None
        ):
            self.build_or_update_siglip_index()

        assert self.frame_embeddings is not None and self.clip_embeddings is not None
        if len(self.entries) == 0:
            return []

        pos_prompts = self._build_positive_prompts(transcript_text, topic_hint)
        pos_embs = self.encode_texts(pos_prompts)

        frame_f32 = self.frame_embeddings.astype(np.float32)
        frame_pos = np.einsum("nfd,pd->nfp", frame_f32, pos_embs)
        max_frame_sim = np.max(frame_pos, axis=(1, 2))
        clip_pos = np.max(self.clip_embeddings @ pos_embs.T, axis=1)
        openclip_pos_scores = 0.65 * max_frame_sim + 0.35 * clip_pos
        pos_scores = openclip_pos_scores.copy()

        siglip_raw_by_sidx: Optional[np.ndarray] = None
        siglip_prob_by_sidx: Optional[np.ndarray] = None
        if (
            self.enable_siglip_rerank
            and self.siglip_frame_embeddings is not None
            and self.siglip_clip_embeddings is not None
            and len(self.siglip_entries) > 0
        ):
            s_prompts = self._build_siglip_positive_prompts(transcript_text, topic_hint)
            s_pos_embs = self.encode_siglip_texts(s_prompts)
            sf_f32 = self.siglip_frame_embeddings.astype(np.float32)
            sf_pos = np.einsum("mfd,pd->mfp", sf_f32, s_pos_embs)
            s_max_frame = np.max(sf_pos, axis=(1, 2))
            s_clip_pos = np.max(self.siglip_clip_embeddings @ s_pos_embs.T, axis=1)
            siglip_raw_by_sidx = 0.70 * s_max_frame + 0.30 * s_clip_pos
            s_cal_arr, s_prob_arr = self._calibrate_siglip_to_openclip_scale(siglip_raw_by_sidx)
            siglip_prob_by_sidx = np.asarray(s_prob_arr, dtype=np.float32)
            s_cal_np = np.asarray(s_cal_arr, dtype=np.float32)
            w_s = self.siglip_blend_weight
            for idx_e, ent_e in enumerate(self.entries):
                s_idx = self._siglip_rel_to_idx.get(str(ent_e.get("rel_path")))
                if s_idx is not None:
                    pos_scores[idx_e] = (1.0 - w_s) * openclip_pos_scores[idx_e] + w_s * s_cal_np[s_idx]
        pool_max_siglip_prob = (
            float(np.max(siglip_prob_by_sidx))
            if (siglip_prob_by_sidx is not None and siglip_prob_by_sidx.size > 0)
            else 0.0
        )

        excl_paths = {str(p).replace("\\", "/").lower() for p in (exclude_rel_paths or ())}
        excl_ph = [str(h) for h in (exclude_phashes or ()) if h]
        excl_sbv = {str(s).lower() for s in (exclude_sbv_ids or ()) if s}

        nocturnal_ok = (
            bool(allow_nocturnal_dark)
            if allow_nocturnal_dark is not None
            else _has_nocturnal_cue(f"{transcript_text} {topic_hint}")
        )
        min_luma_floor = 13.5 if nocturnal_ok else 20.0

        veto_cls = _load_action_veto_engine_cls() if case_dossier is not None else None
        dos_key = ""
        action_veto = None
        if veto_cls is not None and case_dossier is not None:
            dos_key = str(case_dossier.get("episode_id") or case_dossier.get("case_name") or id(case_dossier))
            action_veto = self._action_veto_cache.get(dos_key)
            if action_veto is None:
                action_veto = veto_cls(case_dossier=case_dossier)
                self._action_veto_cache[dos_key] = action_veto

        candidates: List[Dict[str, Any]] = []
        seen_batch_sbv: set[str] = set()
        tr_str = str(transcript_text or "")
        poly_profile = compute_polysemy_disambiguation_profile(f"{transcript_text} {topic_hint}")
        poly_neg_keywords: List[str] = list(poly_profile.get("negative_veto_keywords") or [])

        for idx, ent in enumerate(self.entries):
            if reusable_only and not ent.get("is_reusable_broll", False):
                continue
            if ent.get("is_cannibalized", False) and not include_vetoed:
                continue
            if require_browser_h264 and not ent.get("is_browser_h264", False):
                continue
            if float(ent.get("duration_sec", 0.0)) < float(min_duration_sec):
                continue

            rel_low = str(ent.get("rel_path", "")).lower()
            pub_low = str(ent.get("public_src", "")).lower()
            if rel_low in excl_paths or pub_low in excl_paths:
                continue

            sbv_id = str(ent.get("sbv_id") or _extract_sbv_id(str(ent.get("filename", "")))).lower()
            if sbv_id and (sbv_id in excl_sbv or sbv_id in seen_batch_sbv):
                continue

            ph = str(ent.get("phash_hex", ""))
            if excl_ph and ph and any(phash_hamming_distance(ph, eh) <= phash_dup_threshold for eh in excl_ph):
                continue

            mean_luma = float(ent.get("mean_luma", 48.0))
            crushed_pct = float(ent.get("crushed_black_pct", 0.0))
            ultra_dark_veto = bool(mean_luma < min_luma_floor or crushed_pct > 90.0)
            if ultra_dark_veto and not include_vetoed:
                continue

            pos_sim = float(pos_scores[idx])
            openclip_sim = float(openclip_pos_scores[idx])
            s_idx = self._siglip_rel_to_idx.get(str(ent.get("rel_path")))
            siglip_sim_val: Optional[float] = None
            siglip_prob_val: Optional[float] = None
            siglip_anach_prob = 0.0
            if s_idx is not None and siglip_raw_by_sidx is not None and siglip_prob_by_sidx is not None:
                siglip_sim_val = round(float(siglip_raw_by_sidx[s_idx]), 4)
                siglip_prob_val = round(float(siglip_prob_by_sidx[s_idx]), 4)
                siglip_anach_prob = float(self.siglip_entries[s_idx].get("siglip_anachronism_prob", 0.0))

            anach_max = float(ent.get("anachronism_max_score", 0.0))
            fn_low = str(ent.get("filename", "")).lower()
            cat_low = str(ent.get("category", "")).lower()
            cliche_fn = bool(
                ent.get("stock_cliche_filename_veto", False)
                or any(sub in fn_low for sub in BANNED_STOCK_CLICHE_SUBSTRINGS)
            )

            ctx_low = f"{transcript_text} {topic_hint}".lower()
            is_trial_clip = any(tok in fn_low for tok in TRIAL_PRISON_CLIP_TOKENS) or (
                "bản án" in cat_low and "court" in fn_low
            )
            has_trial_ctx = any(w in ctx_low for w in TRIAL_PRISON_CONTEXT_WORDS)
            if is_trial_clip and not has_trial_ctx and not include_vetoed:
                continue

            # Polysemy Disambiguation Veto (`core/adapters/forensic_noun_disambiguator.py`)
            fn_tokens_clean = re.sub(r"[-_./]+", " ", f"{fn_low} {cat_low}")
            polysemy_vetoed = bool(
                poly_neg_keywords
                and any(re.search(rf"\b{re.escape(neg_kw)}\b", fn_tokens_clean) for neg_kw in poly_neg_keywords)
            )
            if polysemy_vetoed and not include_vetoed:
                continue

            anach_vetoed = bool(
                cliche_fn
                or ent.get("anachronism_vetoed", False)
                or (anach_max >= self.anachronism_veto_threshold and anach_max > pos_sim - 0.02)
                or (anach_max >= 0.230 and anach_max > pos_sim + 0.025)
                or (siglip_anach_prob >= 0.72 and (siglip_prob_val or 0.0) < 0.45)
            )
            if (anach_vetoed or ultra_dark_veto) and not include_vetoed:
                continue

            flow_px = float(ent.get("motion_flow_px_s", 1.5))
            cct_k = float(ent.get("cct_k", 5200.0))
            mean_sat = float(ent.get("mean_sat", 0.30))

            motion_adj = 0.0
            if prefer_kinetic_motion:
                if flow_px >= 1.20:
                    motion_adj = 0.024 * min(1.0, flow_px / 2.5)
                elif flow_px < 0.75:
                    motion_adj = -0.028

            chroma_adj = 0.0
            if target_cct_k is not None:
                chroma_adj = 0.014 * float(np.exp(-abs(cct_k - float(target_cct_k)) / 3000.0))

            slug_adj = _forensic_slug_domain_adjustment(ctx_low, fn_low)
            siglip_disagree_adj = (
                -0.018
                if (pool_max_siglip_prob >= 0.18 and siglip_prob_val is not None and siglip_prob_val < 0.015)
                else 0.0
            )

            base_vetoed = bool(anach_vetoed or ultra_dark_veto)
            soft_anach_weight = (
                0.32
                if (siglip_prob_val is not None and siglip_prob_val >= 0.30 and siglip_anach_prob < 0.10)
                else 0.70
            )
            penalty = max(0.0, anach_max - 0.175) * soft_anach_weight + (0.25 if base_vetoed else 0.0)
            net_score = pos_sim - penalty + motion_adj + chroma_adj + slug_adj + siglip_disagree_adj

            candidates.append(
                {
                    "_ent_desc": f"{ent.get('filename', '')} {ent.get('category', '')}",
                    "_cliche_fn": cliche_fn,
                    "_anach_vetoed": anach_vetoed,
                    "_ultra_dark_veto": ultra_dark_veto,
                    "rank": 0,
                    "rel_path": ent["rel_path"],
                    "public_src": ent["public_src"],
                    "filename": ent["filename"],
                    "sbv_id": sbv_id,
                    "category": ent.get("category", ""),
                    "duration_sec": ent.get("duration_sec", 0.0),
                    "is_browser_h264": ent.get("is_browser_h264", True),
                    "phash_hex": ph,
                    "cct_k": round(cct_k, 1),
                    "mean_luma": round(mean_luma, 2),
                    "mean_sat": round(mean_sat, 4),
                    "motion_flow_px_s": round(flow_px, 3),
                    "positive_similarity": round(pos_sim, 4),
                    "openclip_similarity": round(openclip_sim, 4),
                    "siglip_similarity": siglip_sim_val,
                    "siglip_prob": siglip_prob_val,
                    "siglip_reranked": siglip_sim_val is not None,
                    "max_frame_similarity": round(float(max_frame_sim[idx]), 4),
                    "clip_similarity": round(float(clip_pos[idx]), 4),
                    "anachronism_max_score": round(anach_max, 4),
                    "anachronism_worst_prompt": ent.get("anachronism_worst_prompt", ""),
                    "anachronism_penalty": round(penalty, 4),
                    "motion_bonus": round(motion_adj, 4),
                    "vetoed": base_vetoed,
                    "veto_reason": (
                        ("ULTRA_DARK_LUMA_VETO" if ultra_dark_veto else None)
                        or ("STOCK_CLICHE_FILENAME" if cliche_fn else ("ANACHRONISM_SCORE_HIGH" if anach_vetoed else None))
                    ),
                    "net_score": round(net_score, 4),
                }
            )

        candidates.sort(key=lambda c: c["net_score"], reverse=True)
        deduped: List[Dict[str, Any]] = []
        for item in candidates:
            sid = item.get("sbv_id") or ""
            if sid and sid in seen_batch_sbv:
                continue

            ent_desc = item.pop("_ent_desc")
            cliche_fn = item.pop("_cliche_fn")
            anach_vetoed = item.pop("_anach_vetoed")
            ultra_dark_veto = item.pop("_ultra_dark_veto")

            action_veto_reason: Optional[str] = None
            if action_veto is not None:
                m_key = (dos_key, tr_str, ent_desc)
                if m_key in self._action_eval_memo:
                    action_veto_reason = self._action_eval_memo[m_key]
                else:
                    v_res = action_veto.evaluate_pair(tr_str, ent_desc)
                    if not v_res.get("passed", True):
                        action_veto_reason = str(v_res.get("veto_category") or "ACTION_LEVEL_VETO")
                    self._action_eval_memo[m_key] = action_veto_reason

            if action_veto_reason is not None:
                if not include_vetoed:
                    continue
                if not item["vetoed"]:
                    item["vetoed"] = True
                    item["anachronism_penalty"] = round(float(item["anachronism_penalty"]) + 0.25, 4)
                    item["net_score"] = round(float(item["net_score"]) - 0.25, 4)
                item["veto_reason"] = action_veto_reason

            if sid:
                seen_batch_sbv.add(sid)
            deduped.append(item)
            if not include_vetoed and len(deduped) >= max(1, int(top_k)):
                break

        if include_vetoed:
            deduped.sort(key=lambda c: c["net_score"], reverse=True)
            deduped = deduped[: max(1, int(top_k))]

        for r_idx, item in enumerate(deduped, 1):
            item["rank"] = r_idx
        return deduped

    def audit_episode_broll_slots(
        self,
        episode_id: str = "S13E01",
        *,
        timeline_override: Optional[Dict[str, Any]] = None,
        min_swap_gain: float = 0.045,
        max_recommended_swaps: int = 160,
    ) -> Dict[str, Any]:
        """
        Audits all `Tầng 4` (`trackIndex == 4`, `startSec >= 150.0`) stock B-roll slots in `<ep>.json`
        and recommends conflict-free, 100% browser-compatible H.264 swaps enforcing:
        - `max_uses == 1` (`0` intra-episode `Tầng 4` stock repeats across paths & `SBV` IDs!)
        - Pitch-black `mean_luma < 20.0` veto (unless nocturnal cue, floor `13.5`)
        - `motion_flow_px_s >= 1.2` kinetic boost adjacent to `Tầng 3` still photos
        - `phys_dur >= slot_dur + 0.15s`, `ActionLevelVetoEngine` PASS, `ProvenanceAuditor` PASS.
        """
        if self.frame_embeddings is None or self.clip_embeddings is None or not self.entries:
            self.build_or_update_index()
        elif self.enable_siglip_rerank and (
            self.siglip_frame_embeddings is None or self.siglip_clip_embeddings is None
        ):
            self.build_or_update_siglip_index()

        ep_up = episode_id.upper()
        ep_low = episode_id.lower()
        tl_path = self.pkg_root / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json"
        tr_path = self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / f"{ep_low}_whisper_transcript.json"
        dos_path = self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / "case_dossier.json"

        tl = timeline_override if timeline_override is not None else json.loads(tl_path.read_text(encoding="utf-8"))
        tr_doc = json.loads(tr_path.read_text(encoding="utf-8"))
        segments = tr_doc.get("segments", []) if isinstance(tr_doc, dict) else tr_doc
        case_dossier = json.loads(dos_path.read_text(encoding="utf-8")) if dos_path.is_file() else None

        src_to_idx: Dict[str, int] = {}
        for idx, ent in enumerate(self.entries):
            src_to_idx[str(ent.get("public_src", "")).lower()] = idx
            src_to_idx[str(ent.get("rel_path", "")).lower()] = idx

        overlays = sorted(
            [o for o in (tl.get("overlays") or []) if o.get("enabled", True)],
            key=lambda x: (float(x.get("startSec", 0.0)), int(x.get("slot", 0))),
        )

        # Pre-detect which overlays sit immediately adjacent to a Tầng 3 IMAGE
        adj_photo_slot_ids: set[Tuple[str, int]] = set()
        for i, ov in enumerate(overlays):
            if int(ov.get("trackIndex", 0)) != 4 or str(ov.get("type", "")).upper() != "VIDEO":
                continue
            s_cur, e_cur = float(ov.get("startSec", 0.0)), float(ov.get("endSec", 0.0))
            if i > 0 and str(overlays[i - 1].get("type", "")).upper() == "IMAGE":
                if abs(s_cur - float(overlays[i - 1].get("endSec", -9.0))) <= 0.16:
                    adj_photo_slot_ids.add((str(ov.get("id") or ""), int(ov.get("slot") or 0)))
            if i + 1 < len(overlays) and str(overlays[i + 1].get("type", "")).upper() == "IMAGE":
                if abs(float(overlays[i + 1].get("startSec", -9.0)) - e_cur) <= 0.16:
                    adj_photo_slot_ids.add((str(ov.get("id") or ""), int(ov.get("slot") or 0)))

        # Pass 1: Score every Tầng 4 stock slot so for any repeated clip we keep its SINGLE best occurrence
        raw_stock_evals: List[Dict[str, Any]] = []
        slot_audits: List[Dict[str, Any]] = []

        for ov in overlays:
            if int(ov.get("trackIndex", 0)) != 4 or str(ov.get("type", "")).upper() != "VIDEO":
                continue
            s_sec = float(ov.get("startSec", 0.0))
            e_sec = float(ov.get("endSec", 0.0))
            dur = max(0.2, e_sec - s_sec)
            src = str(ov.get("src", ""))
            src_low = src.replace("\\", "/").lower()

            if f"/episodes/{ep_low}/" in src_low:
                slot_audits.append(
                    {
                        "slot": ov.get("slot"),
                        "id": ov.get("id"),
                        "startSec": s_sec,
                        "endSec": e_sec,
                        "current_src": src,
                        "is_authentic_case_motion": True,
                        "status": "PRESERVED_CASE_MOTION",
                    }
                )
                continue

            ctx_text = " ".join(
                str(seg.get("text", "")).strip()
                for seg in segments
                if float(seg.get("end", 0.0)) > s_sec - 0.8 and float(seg.get("start", 0.0)) < e_sec + 0.8
            ).strip()

            cur_idx = src_to_idx.get(src_low)
            cur_pos = 0.0
            cur_anach = 0.0
            cur_vetoed = False
            cur_worst_prompt = ""
            cur_luma = 48.0
            cur_crushed = 0.0
            cur_flow = 1.5
            cur_cct = 5200.0
            cur_dur = dur + 1.0
            cur_h264 = True
            sbv_key = _extract_sbv_id(Path(src).name) or src_low

            if cur_idx is not None and self.frame_embeddings is not None and self.clip_embeddings is not None:
                pos_embs = self.encode_texts(self._build_positive_prompts(ctx_text))
                f_vec = self.frame_embeddings[cur_idx].astype(np.float32)
                c_vec = self.clip_embeddings[cur_idx]
                openclip_cur_pos = 0.65 * float(np.max(f_vec @ pos_embs.T)) + 0.35 * float(np.max(c_vec @ pos_embs.T))
                cur_pos = openclip_cur_pos
                ent_cur = self.entries[cur_idx]
                s_cur_idx = self._siglip_rel_to_idx.get(str(ent_cur.get("rel_path")))
                s_cur_anach_prob = 0.0
                s_cur_prob = 0.0
                if (
                    self.enable_siglip_rerank
                    and s_cur_idx is not None
                    and self.siglip_frame_embeddings is not None
                    and self.siglip_clip_embeddings is not None
                ):
                    s_pos_embs = self.encode_siglip_texts(self._build_siglip_positive_prompts(ctx_text))
                    sf_vec = self.siglip_frame_embeddings[s_cur_idx].astype(np.float32)
                    sc_vec = self.siglip_clip_embeddings[s_cur_idx]
                    s_raw = 0.70 * float(np.max(sf_vec @ s_pos_embs.T)) + 0.30 * float(np.max(sc_vec @ s_pos_embs.T))
                    s_cal, s_prob = self._calibrate_siglip_to_openclip_scale(s_raw)
                    s_cur_prob = float(s_prob)
                    w_s = self.siglip_blend_weight
                    cur_pos = (1.0 - w_s) * openclip_cur_pos + w_s * float(s_cal)
                    s_cur_anach_prob = float(
                        self.siglip_entries[s_cur_idx].get("siglip_anachronism_prob", 0.0)
                    )
                cur_anach = float(ent_cur.get("anachronism_max_score", 0.0))
                cur_worst_prompt = str(ent_cur.get("anachronism_worst_prompt", ""))
                cur_luma = float(ent_cur.get("mean_luma", 48.0))
                cur_crushed = float(ent_cur.get("crushed_black_pct", 0.0))
                cur_flow = float(ent_cur.get("motion_flow_px_s", 1.5))
                cur_cct = float(ent_cur.get("cct_k", 5200.0))
                cur_dur = float(ent_cur.get("duration_sec", dur + 1.0))
                cur_h264 = bool(ent_cur.get("is_browser_h264", True))
                sbv_key = str(ent_cur.get("sbv_id") or sbv_key).lower()
                fn_cur_low = str(ent_cur.get("filename", "")).lower()
                cur_vetoed = bool(
                    ent_cur.get("stock_cliche_filename_veto", False)
                    or any(sub in fn_cur_low for sub in BANNED_STOCK_CLICHE_SUBSTRINGS)
                    or ent_cur.get("anachronism_vetoed", False)
                    or (cur_anach >= self.anachronism_veto_threshold and cur_anach > cur_pos - 0.02)
                    or (cur_anach >= 0.230 and cur_anach > cur_pos + 0.025)
                    or (s_cur_anach_prob >= 0.72 and s_cur_prob < 0.45)
                    or ent_cur.get("is_cannibalized", False)
                )

            nocturnal_ok = _has_nocturnal_cue(ctx_text)
            luma_floor = 13.5 if nocturnal_ok else 20.0
            ultra_dark = bool(cur_luma < luma_floor or cur_crushed > 90.0)
            dur_short = bool(cur_dur < dur + 0.15)
            non_h264 = not cur_h264
            is_adj_photo = (str(ov.get("id") or ""), int(ov.get("slot") or 0)) in adj_photo_slot_ids

            base_pen = max(0.0, cur_anach - 0.175) * 0.70 + (0.25 if cur_vetoed else 0.0)
            base_net = cur_pos - base_pen

            raw_stock_evals.append(
                {
                    "ov": ov,
                    "s_sec": s_sec,
                    "e_sec": e_sec,
                    "dur": dur,
                    "src": src,
                    "src_low": src_low,
                    "sbv_key": sbv_key,
                    "ctx_text": ctx_text,
                    "cur_idx": cur_idx,
                    "cur_pos": cur_pos,
                    "cur_anach": cur_anach,
                    "cur_worst_prompt": cur_worst_prompt,
                    "cur_vetoed": cur_vetoed,
                    "ultra_dark": ultra_dark,
                    "dur_short": dur_short,
                    "non_h264": non_h264,
                    "cur_luma": cur_luma,
                    "cur_flow": cur_flow,
                    "cur_cct": cur_cct,
                    "is_adj_photo": is_adj_photo,
                    "base_net": base_net,
                    "audit_idx_in_list": len(slot_audits),
                }
            )
            slot_audits.append({})  # placeholder filled in Pass 2

        # Determine single best keeper slot per unique `sbv_key` (among healthy non-vetoed occurrences)
        keeper_by_sbv: Dict[str, int] = {}
        for idx_ev, ev in enumerate(raw_stock_evals):
            if ev["cur_vetoed"] or ev["ultra_dark"] or ev["dur_short"] or ev["non_h264"]:
                continue
            sk = ev["sbv_key"]
            prev_best = keeper_by_sbv.get(sk)
            if prev_best is None or ev["base_net"] > raw_stock_evals[prev_best]["base_net"]:
                keeper_by_sbv[sk] = idx_ev

        # Seed used sets with ONLY kept unique stock occurrences + Tầng 2 videos
        used_srcs: set[str] = set()
        used_sbvs: set[str] = set()
        used_phashes: List[str] = []

        for ov in overlays:
            if int(ov.get("trackIndex", 0)) != 4 and str(ov.get("type", "")).upper() == "VIDEO":
                used_srcs.add(str(ov.get("src", "")).replace("\\", "/").lower())

        swap_candidates: List[Dict[str, Any]] = []
        for idx_ev, ev in enumerate(raw_stock_evals):
            ov = ev["ov"]
            is_duplicate = keeper_by_sbv.get(ev["sbv_key"]) != idx_ev
            must_swap = bool(
                is_duplicate
                or ev["cur_vetoed"]
                or ev["ultra_dark"]
                or ev["dur_short"]
                or ev["non_h264"]
            )
            static_adj_photo = bool(ev["is_adj_photo"] and ev["cur_flow"] < 0.45)

            if not must_swap:
                used_srcs.add(ev["src_low"])
                if ev["cur_idx"] is not None:
                    ent_k = self.entries[ev["cur_idx"]]
                    used_srcs.add(str(ent_k.get("rel_path", "")).lower())
                    if ent_k.get("phash_hex"):
                        used_phashes.append(str(ent_k["phash_hex"]))
                if ev["sbv_key"]:
                    used_sbvs.add(ev["sbv_key"])

            eff_net = ev["base_net"]
            if is_duplicate:
                eff_net -= 0.24
            if ev["ultra_dark"]:
                eff_net -= 0.24
            if ev["dur_short"] or ev["non_h264"]:
                eff_net -= 0.30
            if static_adj_photo:
                eff_net -= 0.04

            status_str = (
                "ANACHRONISM_FLAGGED"
                if ev["cur_vetoed"]
                else (
                    "ULTRA_DARK_FLAGGED"
                    if ev["ultra_dark"]
                    else ("DUPLICATE_BROLL_FLAGGED" if is_duplicate else "OK")
                )
            )
            audit_row = {
                "slot": ov.get("slot"),
                "id": ov.get("id"),
                "startSec": round(ev["s_sec"], 3),
                "endSec": round(ev["e_sec"], 3),
                "durationSec": round(ev["dur"], 3),
                "current_src": ev["src"],
                "transcript_context": ev["ctx_text"],
                "is_authentic_case_motion": False,
                "adjacent_to_still_photo": ev["is_adj_photo"],
                "current_mean_luma": round(ev["cur_luma"], 2),
                "current_motion_flow_px_s": round(ev["cur_flow"], 3),
                "current_cct_k": round(ev["cur_cct"], 1),
                "is_duplicate_occurrence": is_duplicate,
                "current_positive_similarity": round(ev["cur_pos"], 4),
                "current_anachronism_score": round(ev["cur_anach"], 4),
                "current_anachronism_worst_prompt": ev["cur_worst_prompt"],
                "current_anachronism_vetoed": bool(ev["cur_vetoed"] or ev["ultra_dark"]),
                "current_net_score": round(eff_net, 4),
                "status": status_str,
            }
            slot_audits[ev["audit_idx_in_list"]] = audit_row

            if must_swap or static_adj_photo or eff_net < 0.175:
                prio = (
                    (2.0 if must_swap else 0.0)
                    + (0.5 if static_adj_photo else 0.0)
                    + (0.30 - eff_net)
                )
                swap_candidates.append(
                    {
                        "ov": ov,
                        "ev": ev,
                        "audit_row": audit_row,
                        "must_swap": must_swap,
                        "is_duplicate": is_duplicate,
                        "static_adj_photo": static_adj_photo,
                        "priority": prio,
                    }
                )

        swap_candidates.sort(key=lambda x: x["priority"], reverse=True)
        recommended_swaps: List[Dict[str, Any]] = []

        for cand in swap_candidates:
            if len(recommended_swaps) >= max_recommended_swaps:
                break
            ov = cand["ov"]
            ev = cand["ev"]
            row = cand["audit_row"]
            req_dur = float(row["durationSec"]) + 0.18

            ranked = self.rank_broll_for_context(
                transcript_text=row["transcript_context"],
                topic_hint=str(case_dossier.get("case_name", "")) if case_dossier else "",
                top_k=5,
                reusable_only=True,
                require_browser_h264=True,
                min_duration_sec=req_dur,
                exclude_rel_paths=used_srcs,
                exclude_phashes=used_phashes,
                exclude_sbv_ids=used_sbvs,
                phash_dup_threshold=4,
                prefer_kinetic_motion=bool(ev["is_adj_photo"]),
                target_cct_k=5200.0,
                case_dossier=case_dossier,
                include_vetoed=False,
            )
            # Relax nocturnal luma floor slightly only if strict pool exhausted on a mandatory swap
            if not ranked and cand["must_swap"]:
                ranked = self.rank_broll_for_context(
                    transcript_text=row["transcript_context"],
                    topic_hint=str(case_dossier.get("case_name", "")) if case_dossier else "",
                    top_k=5,
                    reusable_only=True,
                    require_browser_h264=True,
                    min_duration_sec=float(row["durationSec"]) + 0.15,
                    exclude_rel_paths=used_srcs,
                    exclude_sbv_ids=used_sbvs,
                    phash_dup_threshold=2,
                    prefer_kinetic_motion=bool(ev["is_adj_photo"]),
                    allow_nocturnal_dark=True,
                    case_dossier=case_dossier,
                    include_vetoed=False,
                )
            if not ranked:
                continue

            best = ranked[0]
            gain = float(best["net_score"]) - float(row["current_net_score"])
            if not cand["must_swap"] and gain < min_swap_gain:
                continue
            if float(best["net_score"]) <= float(row["current_net_score"]):
                continue

            # If swapping a previously-kept optional slot, free its old reservation first
            if not cand["must_swap"]:
                used_srcs.discard(ev["src_low"])
                if ev["sbv_key"]:
                    used_sbvs.discard(ev["sbv_key"])

            used_srcs.add(str(best["public_src"]).lower())
            used_srcs.add(str(best["rel_path"]).lower())
            if best.get("sbv_id"):
                used_sbvs.add(str(best["sbv_id"]).lower())
            if best.get("phash_hex"):
                used_phashes.append(str(best["phash_hex"]))

            reason_str = (
                "ANACHRONISM_VETO_REPLACEMENT"
                if ev["cur_vetoed"]
                else (
                    "ULTRA_DARK_LUMA_VETO"
                    if ev["ultra_dark"]
                    else (
                        "DUPLICATE_STOCK_BROLL_ELIMINATION"
                        if cand["is_duplicate"]
                        else (
                            "KINETIC_MOTION_ADJACENT_TO_PHOTO"
                            if cand["static_adj_photo"]
                            else "HIGHER_OPENCLIP_SEMANTIC_MATCH"
                        )
                    )
                )
            )

            swap_entry = {
                "slot": ov.get("slot"),
                "id": ov.get("id"),
                "startSec": row["startSec"],
                "endSec": row["endSec"],
                "durationSec": row["durationSec"],
                "old_src": row["current_src"],
                "new_src": best["public_src"],
                "new_rel_path": best["rel_path"],
                "new_filename": best["filename"],
                "new_duration_sec": best["duration_sec"],
                "new_phash_hex": best["phash_hex"],
                "new_mean_luma": best["mean_luma"],
                "new_motion_flow_px_s": best["motion_flow_px_s"],
                "new_cct_k": best["cct_k"],
                "is_browser_compatible_h264": bool(best["is_browser_h264"]),
                "trimBeforeSec": 0.0,
                "reason": reason_str,
                "transcript_context": row["transcript_context"],
                "old_net_score": row["current_net_score"],
                "new_net_score": best["net_score"],
                "score_gain": round(gain, 4),
                "old_anachronism_score": row["current_anachronism_score"],
                "new_anachronism_score": best["anachronism_max_score"],
                "new_positive_similarity": best["positive_similarity"],
            }
            recommended_swaps.append(swap_entry)
            row["recommended_swap"] = swap_entry

        recommended_swaps.sort(key=lambda s: int(s["slot"]))
        stock_rows = [r for r in slot_audits if not r.get("is_authentic_case_motion")]
        mean_net = (
            round(float(np.mean([r["current_net_score"] for r in stock_rows])), 4)
            if stock_rows
            else 0.0
        )
        post_net = (
            round(
                float(
                    np.mean(
                        [
                            r["recommended_swap"]["new_net_score"] if "recommended_swap" in r else r["current_net_score"]
                            for r in stock_rows
                        ]
                    )
                ),
                4,
            )
            if stock_rows
            else 0.0
        )
        post_srcs = [
            (r["recommended_swap"]["new_src"] if "recommended_swap" in r else r["current_src"]).lower()
            for r in stock_rows
        ]
        post_dup_count = sum(v - 1 for v in Counter(post_srcs).values() if v > 1)

        return {
            "episode_id": ep_up,
            "schema_version": self.SCHEMA_VERSION,
            "model_name": f"{self.model_name} ({self.pretrained})",
            "siglip_reranker_enabled": bool(
                self.enable_siglip_rerank and self.siglip_frame_embeddings is not None
            ),
            "siglip_model_name": f"{self.siglip_model_name} ({self.siglip_pretrained})",
            "total_tang4_video_slots": len(slot_audits),
            "authentic_case_motion_preserved": sum(1 for r in slot_audits if r.get("is_authentic_case_motion")),
            "stock_broll_slots_audited": len(stock_rows),
            "duplicate_stock_slots_before": sum(1 for r in stock_rows if r.get("is_duplicate_occurrence")),
            "duplicate_stock_slots_after_swaps": post_dup_count,
            "ultra_dark_slots_before": sum(1 for r in stock_rows if r.get("status") == "ULTRA_DARK_FLAGGED"),
            "anachronism_flagged_slots_count": sum(1 for r in stock_rows if r.get("current_anachronism_vetoed")),
            "mean_stock_net_score_before": mean_net,
            "mean_stock_net_score_after": post_net,
            "recommended_swaps_count": len(recommended_swaps),
            "recommended_swaps": recommended_swaps,
            "slot_audits": slot_audits,
        }

    def build_slot_alternatives_manifest(
        self,
        episode_id: str = "S13E01",
        *,
        timeline_override: Optional[Dict[str, Any]] = None,
        top_k: int = 6,
        output_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """
        Generates `episodes/<EP>/ho_so_tai_lieu/openclip_slot_alternatives.json` containing
        Top-6 browser-verified `H.264 yuv420p` alternatives for every `Tầng 4` slot, keyed by
        both `slotId` (`"slot-042"`) and `slotIndex` (`42`) to match `<ep>.json` 1:1.
        """
        if self.frame_embeddings is None or self.clip_embeddings is None or not self.entries:
            self.build_or_update_index()
        elif self.enable_siglip_rerank and (
            self.siglip_frame_embeddings is None or self.siglip_clip_embeddings is None
        ):
            self.build_or_update_siglip_index()

        ep_up = episode_id.upper()
        ep_low = episode_id.lower()
        tl_path = self.pkg_root / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json"
        tr_path = self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / f"{ep_low}_whisper_transcript.json"
        dos_path = self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / "case_dossier.json"

        tl = timeline_override if timeline_override is not None else json.loads(tl_path.read_text(encoding="utf-8"))
        tr_doc = json.loads(tr_path.read_text(encoding="utf-8"))
        segments = tr_doc.get("segments", []) if isinstance(tr_doc, dict) else tr_doc
        case_dossier = json.loads(dos_path.read_text(encoding="utf-8")) if dos_path.is_file() else None

        overlays = sorted(
            [o for o in (tl.get("overlays") or []) if o.get("enabled", True)],
            key=lambda x: (float(x.get("startSec", 0.0)), int(x.get("slot", 0))),
        )
        active_timeline_srcs = {
            str(o.get("src", "")).replace("\\", "/").lower()
            for o in overlays
            if str(o.get("type", "")).upper() == "VIDEO"
        }

        slots_list: List[Dict[str, Any]] = []
        by_slot_index: Dict[str, Dict[str, Any]] = {}
        by_slot_id: Dict[str, Dict[str, Any]] = {}

        for i, ov in enumerate(overlays):
            if int(ov.get("trackIndex", 0)) != 4 or str(ov.get("type", "")).upper() != "VIDEO":
                continue
            slot_num = int(ov.get("slot", 0))
            slot_id = str(ov.get("id") or f"slot-{slot_num:03d}")
            s_sec = float(ov.get("startSec", 0.0))
            e_sec = float(ov.get("endSec", 0.0))
            dur = max(0.2, e_sec - s_sec)
            cur_src = str(ov.get("src") or "")
            cur_src_low = cur_src.replace("\\", "/").lower()
            is_case_motion = f"/episodes/{ep_low}/" in cur_src_low

            adj_photo = False
            if i > 0 and str(overlays[i - 1].get("type", "")).upper() == "IMAGE":
                if abs(s_sec - float(overlays[i - 1].get("endSec", -9.0))) <= 0.16:
                    adj_photo = True
            if i + 1 < len(overlays) and str(overlays[i + 1].get("type", "")).upper() == "IMAGE":
                if abs(float(overlays[i + 1].get("startSec", -9.0)) - e_sec) <= 0.16:
                    adj_photo = True

            ctx_text = " ".join(
                str(seg.get("text", "")).strip()
                for seg in segments
                if float(seg.get("end", 0.0)) > s_sec - 0.8 and float(seg.get("start", 0.0)) < e_sec + 0.8
            ).strip()

            # Rank top unused candidates first so Top-6 offers fresh zero-duplicate choices
            other_used = active_timeline_srcs - {cur_src_low}
            ranked_unused = self.rank_broll_for_context(
                transcript_text=ctx_text,
                topic_hint=str(case_dossier.get("case_name", "")) if case_dossier else "",
                top_k=top_k,
                reusable_only=True,
                require_browser_h264=True,
                min_duration_sec=dur + 0.15,
                exclude_rel_paths=other_used,
                phash_dup_threshold=3,
                prefer_kinetic_motion=adj_photo,
                target_cct_k=5200.0,
                case_dossier=case_dossier,
                include_vetoed=False,
            )
            if len(ranked_unused) < top_k:
                backfill = self.rank_broll_for_context(
                    transcript_text=ctx_text,
                    topic_hint=str(case_dossier.get("case_name", "")) if case_dossier else "",
                    top_k=top_k * 2,
                    reusable_only=True,
                    require_browser_h264=True,
                    min_duration_sec=dur + 0.15,
                    prefer_kinetic_motion=adj_photo,
                    allow_nocturnal_dark=True,
                    case_dossier=case_dossier,
                    include_vetoed=False,
                )
                seen_p = {r["public_src"].lower() for r in ranked_unused}
                for bf in backfill:
                    if bf["public_src"].lower() not in seen_p:
                        seen_p.add(bf["public_src"].lower())
                        ranked_unused.append(bf)
                        if len(ranked_unused) >= top_k:
                            break

            alts: List[Dict[str, Any]] = []
            for r_pos, cand in enumerate(ranked_unused[:top_k], 1):
                p_src = str(cand["public_src"])
                p_low = p_src.lower()
                c_dur = float(cand["duration_sec"])
                alts.append(
                    {
                        "rank": r_pos,
                        "src": p_src,
                        "public_src": p_src,
                        "rel_path": cand["rel_path"],
                        "filename": cand["filename"],
                        "category": cand["category"],
                        "durationSec": round(c_dur, 3),
                        "duration_sec": round(c_dur, 3),
                        "trimBeforeSec": 0.0,
                        "previewMidSec": round(0.5 * min(c_dur, max(2.0, dur)), 2),
                        "isBrowserH264": bool(cand["is_browser_h264"]),
                        "is_browser_h264": bool(cand["is_browser_h264"]),
                        "positiveSimilarity": cand["positive_similarity"],
                        "positive_similarity": cand["positive_similarity"],
                        "netScore": cand["net_score"],
                        "net_score": cand["net_score"],
                        "anachronismScore": cand["anachronism_max_score"],
                        "anachronism_max_score": cand["anachronism_max_score"],
                        "cctK": cand["cct_k"],
                        "cct_k": cand["cct_k"],
                        "meanLuma": cand["mean_luma"],
                        "mean_luma": cand["mean_luma"],
                        "meanSat": cand["mean_sat"],
                        "mean_sat": cand["mean_sat"],
                        "motionFlowPxS": cand["motion_flow_px_s"],
                        "motion_flow_px_s": cand["motion_flow_px_s"],
                        "currentlyUsedInTimeline": bool(p_low in other_used),
                        "isCurrentSlotClip": bool(p_low == cur_src_low),
                    }
                )

            slot_obj = {
                "slot": slot_num,
                "slotIndex": slot_num,
                "id": slot_id,
                "slotId": slot_id,
                "startSec": round(s_sec, 3),
                "endSec": round(e_sec, 3),
                "durationSec": round(dur, 3),
                "currentSrc": cur_src,
                "isAuthenticCaseMotion": is_case_motion,
                "adjacentToStillPhoto": adj_photo,
                "transcriptContext": ctx_text,
                "alternatives": alts,
            }
            slots_list.append(slot_obj)
            by_slot_index[str(slot_num)] = slot_obj
            by_slot_id[slot_id] = slot_obj

        out_fp = (
            Path(output_path)
            if output_path is not None
            else (self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / "openclip_slot_alternatives.json")
        )
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0.0",
            "episode_id": ep_up,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "top_k": int(top_k),
            "total_tang4_slots": len(slots_list),
            "slots": slots_list,
            "bySlotIndex": by_slot_index,
            "bySlotId": by_slot_id,
        }
        raw_txt = json.dumps(payload, ensure_ascii=False, indent=2)
        tmp_fp = out_fp.with_name(f"{out_fp.stem}.__tmp__.json")
        tmp_fp.write_text(raw_txt, encoding="utf-8")
        os.replace(str(tmp_fp), str(out_fp))
        payload["output_path"] = str(out_fp)
        # Politely release SigLIP GPU weights so subsequent GroundingDINO/SAM2/Depth-Anything-V2 passes have full VRAM
        self.unload_siglip_model()
        return payload
