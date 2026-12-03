#!/usr/bin/env python3
"""
scripts/forensic_brain_cli.py
=============================
Unified Single-Command Episode Orchestrator for the Forensic Remotion V6 Brain Plugin
(`forensic-remotion-brain`).

Subcommands:
  - status           : Fast (<1s, 0% GPU) readiness matrix across S01..S14 (`episodes/` & `downloads/`)
  - audit            : Unified V6 Showrunner + 18-Check Audience + 8-Gate Remotion Adversarial Audit
  - produce          : End-to-end Stages 1..8 pipeline for unseen (`downloads/`) or existing episodes
  - upgrade-existing : Fast-path Remotion V6 upgrade for already-harvested episodes (`0%` CapCut touch)
  - batch-draft      : Sequential GPU-polite multi-episode Pre-Render Interactive Draft builder (`0` MP4 renders)
  - render-approved  : Cryptographically gated standalone ~20m GPU NVENC render (`--approve-draft <token>`)

Hard Invariants Enforced:
  1. Never mutates `CapCut_Drafts/` or `%LOCALAPPDATA%\\CapCut\\User Data\\Projects\\com.lveditor.draft\\`.
  2. Never creates or leaves files in `Remotion_Studio/public/media/`.
  3. Never executes a full-episode GPU NVENC `.mp4` render in `produce`, `upgrade-existing`, `audit`,
     or `batch-draft`; `render-approved` hard-requires a valid 16-char SHA-256 `--approve-draft` token
     matching the live `<ep>.json` `timeline_sha256`.
  4. Runs at `BELOW_NORMAL_PRIORITY_CLASS` (`0x00004000`) with `OMP/MKL/torch/cv2` threads capped at `2`
     and loads `<repo>/core/services/*` via Dual-`core/` `importlib.util.spec_from_file_location`.
"""

from __future__ import annotations

import argparse
from collections import Counter
import ctypes
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

# Cap CPU thread pools upfront before any numerical/vision library is ever imported
for _thr_env in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_thr_env, "2")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

PKG_ROOT = Path(__file__).resolve().parents[1]
if sys.path[:1] != [str(PKG_ROOT)]:
    if str(PKG_ROOT) in sys.path:
        sys.path.remove(str(PKG_ROOT))
    sys.path.insert(0, str(PKG_ROOT))

# Ensure workspace .venv Scripts/bin is on PATH even when invoked from non-repo CWD or stripped MCP env
_VENV_BIN_CANDIDATE = (
    PKG_ROOT / ".venv" / "Scripts"
    if (PKG_ROOT / ".venv" / "Scripts").is_dir()
    else (PKG_ROOT / ".venv" / "bin")
)
if _VENV_BIN_CANDIDATE.is_dir():
    _cur_path = os.environ.get("PATH", "")
    if str(_VENV_BIN_CANDIDATE).lower() not in _cur_path.lower():
        os.environ["PATH"] = f"{_VENV_BIN_CANDIDATE}{os.pathsep}{_cur_path}" if _cur_path else str(_VENV_BIN_CANDIDATE)

APP_ROOT = PKG_ROOT / "Forensic_Files_iOS27_App"
REMOTION_ROOT = PKG_ROOT / "Remotion_Studio"
CANONICAL_PLUGIN_DIR = PKG_ROOT / ".agents" / "plugins" / "forensic-remotion-brain"
GLOBAL_PLUGIN_DIR = Path.home() / ".gemini" / "config" / "plugins" / "forensic-remotion-brain"
WIN_CAPCUT_APPDATA = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    / "CapCut"
    / "User Data"
    / "Projects"
    / "com.lveditor.draft"
)
WORKSPACE_CAPCUT_DRAFTS = PKG_ROOT / "CapCut_Drafts"
BELOW_NORMAL_PRIORITY_FLAG = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000) if sys.platform == "win32" else 0
EPISODE_ID_RE = re.compile(r"^S(\d{1,2})E(\d{1,2})$", re.IGNORECASE)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def set_below_normal_priority() -> None:
    """Sets current Windows process priority to BELOW_NORMAL_PRIORITY_CLASS (0x00004000) for zero desktop lag."""
    if sys.platform == "win32":
        try:
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, 0x00004000)
        except Exception:
            pass


def apply_lazy_library_thread_caps() -> None:
    """If cv2 or torch are already imported in-process, cap their CPU thread pools to 2."""
    cv2_mod = sys.modules.get("cv2")
    if cv2_mod is not None and hasattr(cv2_mod, "setNumThreads"):
        cv2_mod.setNumThreads(2)
    torch_mod = sys.modules.get("torch")
    if torch_mod is not None and hasattr(torch_mod, "set_num_threads"):
        torch_mod.set_num_threads(2)


def preferred_venv_python() -> str:
    """Resolves workspace `.venv` Python executable so child commands have CUDA, spaCy, RapidOCR, and soundfile."""
    win_py = PKG_ROOT / ".venv" / "Scripts" / "python.exe"
    if win_py.is_file():
        return str(win_py)
    posix_py = PKG_ROOT / ".venv" / "bin" / "python"
    if posix_py.is_file():
        return str(posix_py)
    return sys.executable


def load_root_service_module(mod_stem: str):
    """
    Dual-`core/` Package Namespace Guardrail (`subagent_skills_taxonomy.md` §11):
    Explicitly loads `<PKG_ROOT>/core/services/<mod_stem>.py` via `spec_from_file_location`
    so `Forensic_Files_iOS27_App/core/` never shadows `<PKG_ROOT>/core/`.
    """
    fp = PKG_ROOT / "core" / "services" / f"{mod_stem}.py"
    if not fp.is_file():
        raise FileNotFoundError(f"Root service module not found: {fp}")
    qual_name = f"core.services.{mod_stem}"
    existing = sys.modules.get(qual_name)
    if existing is not None and Path(getattr(existing, "__file__", "")).resolve() == fp.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(qual_name, str(fp))
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to build module spec for: {fp}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[qual_name] = mod
    spec.loader.exec_module(mod)
    return mod


def normalize_episode_id(raw: str) -> str:
    cleaned = (raw or "").strip().upper()
    m = EPISODE_ID_RE.match(cleaned)
    if not m:
        raise ValueError(f"Invalid episode ID {raw!r}; expected format SxxExx (e.g. 'S13E01', 'S12E01').")
    return f"S{int(m.group(1)):02d}E{int(m.group(2)):02d}"


def _is_s14e05_locked_v5(ep_id: str, *, timeline_data: Optional[Dict[str, Any]] = None) -> bool:
    """Locks legacy V5 `S14E05` baseline ONLY until explicitly unlocked or V6.5-upgraded."""
    ep_up = str(ep_id or "").strip().upper()
    if ep_up != "S14E05":
        return False
    if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1":
        return False
    tl_check = timeline_data
    if tl_check is None:
        tl_fp = REMOTION_ROOT / "public" / "timelines" / "s14e05.json"
        if tl_fp.is_file():
            tl_check = _safe_load_json(tl_fp)
    if isinstance(tl_check, dict):
        ntc = tl_check.get("narrativeTensionCurve")
        if isinstance(ntc, list) and len(ntc) >= 8:
            return False
    hyg_fp = PKG_ROOT / "episodes" / "S14E05" / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json"
    hyg_mf = _safe_load_json(hyg_fp)
    if isinstance(hyg_mf, dict) and int(hyg_mf.get("version") or 0) >= 2:
        return False
    return True


def expand_episode_targets(episodes_csv: Optional[str], ep_range: Optional[str]) -> List[str]:
    targets: List[str] = []
    seen = set()

    if episodes_csv:
        for tok in episodes_csv.split(","):
            tok = tok.strip()
            if not tok:
                continue
            ep = normalize_episode_id(tok)
            if ep not in seen:
                seen.add(ep)
                targets.append(ep)

    if ep_range:
        parts = [p.strip() for p in re.split(r"\.\.|-|:", ep_range.strip()) if p.strip()]
        if len(parts) != 2:
            raise ValueError(f"Invalid episode range {ep_range!r}; expected 'S13E02..S13E05'.")
        start_ep = normalize_episode_id(parts[0])
        end_ep = normalize_episode_id(parts[1])
        m1 = EPISODE_ID_RE.match(start_ep)
        m2 = EPISODE_ID_RE.match(end_ep)
        assert m1 and m2
        s1, e1 = int(m1.group(1)), int(m1.group(2))
        s2, e2 = int(m2.group(1)), int(m2.group(2))
        if s1 != s2:
            raise ValueError(
                f"Cross-season range {ep_range!r} is ambiguous; pass explicit --episodes or single-season range."
            )
        if e2 < e1:
            raise ValueError(f"Range end {end_ep} precedes start {start_ep}.")
        for ep_num in range(e1, e2 + 1):
            ep = f"S{s1:02d}E{ep_num:02d}"
            if ep not in seen:
                seen.add(ep)
                targets.append(ep)

    return targets


def _load_runtime_guards():
    mod_name = "_root_workflow_runtime_guards"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    fp = PKG_ROOT / "core" / "services" / "workflow_runtime_guards.py"
    spec = importlib.util.spec_from_file_location(mod_name, str(fp))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_GUARDS = _load_runtime_guards()


def sha256_file(path: Path) -> str:
    return _GUARDS.sha256_file(path)


def write_sha256_sidecar(target_fp: Path) -> str:
    return _GUARDS.atomic_write_sha256_sidecar(target_fp)


def atomic_write_json(path: Path, payload: Any, *, write_sha256: bool = False) -> Optional[str]:
    return _GUARDS.atomic_write_json(path, payload, indent=2, write_sha256=write_sha256)


def atomic_write_text(path: Path, content: str) -> Path:
    return _GUARDS.atomic_write_text(path, content)


def _snapshot_directory_surface(dir_path: Path) -> Dict[str, Any]:
    if not dir_path.exists():
        return {"exists": False, "mtime_ns": 0, "entry_count": 0, "max_child_mtime_ns": 0}
    try:
        st = dir_path.stat()
        entries = list(os.scandir(dir_path))
        max_child = max((e.stat(follow_symlinks=False).st_mtime_ns for e in entries), default=0)
        return {
            "exists": True,
            "mtime_ns": int(st.st_mtime_ns),
            "entry_count": len(entries),
            "max_child_mtime_ns": int(max_child),
        }
    except OSError:
        return {"exists": True, "mtime_ns": -1, "entry_count": -1, "max_child_mtime_ns": -1}


class CapCutAndMediaInvarianceGuard:
    """
    Verifies that:
      1. `CapCut_Drafts/` and `%LOCALAPPDATA%\\CapCut\\...\\com.lveditor.draft` are 100% untouched.
      2. `Remotion_Studio/public/media/` never accumulates duplicate hardlinks/files.
    """

    def __init__(self) -> None:
        self.before_ws: Dict[str, Any] = {}
        self.before_app: Dict[str, Any] = {}

    def __enter__(self) -> "CapCutAndMediaInvarianceGuard":
        self.before_ws = _snapshot_directory_surface(WORKSPACE_CAPCUT_DRAFTS)
        self.before_app = _snapshot_directory_surface(WIN_CAPCUT_APPDATA)
        leaked_media = REMOTION_ROOT / "public" / "media"
        if leaked_media.exists():
            shutil.rmtree(str(leaked_media), ignore_errors=True)
        return self

    def verify(self) -> Dict[str, Any]:
        leaked_media = REMOTION_ROOT / "public" / "media"
        if leaked_media.exists():
            shutil.rmtree(str(leaked_media), ignore_errors=True)
        after_ws = _snapshot_directory_surface(WORKSPACE_CAPCUT_DRAFTS)
        after_app = _snapshot_directory_surface(WIN_CAPCUT_APPDATA)
        ws_untouched = self.before_ws == after_ws
        app_untouched = self.before_app == after_app
        pub_clean = not leaked_media.exists()
        if not ws_untouched or not app_untouched:
            raise RuntimeError(
                f"CapCut invariance violation! Workspace CapCut_Drafts untouched={ws_untouched}, "
                f"AppData com.lveditor.draft untouched={app_untouched}"
            )
        return {
            "capcut_workspace_untouched": ws_untouched,
            "capcut_appdata_untouched": app_untouched,
            "public_media_zero_bloat": pub_clean,
        }

    def __exit__(self, exc_type, exc, tb) -> None:
        leaked_media = REMOTION_ROOT / "public" / "media"
        if leaked_media.exists():
            shutil.rmtree(str(leaked_media), ignore_errors=True)


def verify_or_sync_plugin_bundle(sync_global: bool = False) -> Dict[str, Any]:
    """Checks (and optionally syncs) byte-exact parity between canonical `.agents/plugins/forensic-remotion-brain` and global mirror."""
    required_rel_files = [
        "plugin.json",
        "README.md",
        "mcp_config.json",
        "assets/logo.svg",
        "rules/AGENTS.md",
        "scripts/brain_mcp_server.mjs",
        "skills/forensic-remotion-brain/SKILL.md",
    ]
    missing_canonical = [rel for rel in required_rel_files if not (CANONICAL_PLUGIN_DIR / rel).is_file()]
    if sync_global and not missing_canonical:
        GLOBAL_PLUGIN_DIR.mkdir(parents=True, exist_ok=True)
        for rel in required_rel_files:
            src_f = CANONICAL_PLUGIN_DIR / rel
            dst_f = GLOBAL_PLUGIN_DIR / rel
            dst_f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src_f), str(dst_f))

    mismatched: List[str] = []
    for rel in required_rel_files:
        c_fp = CANONICAL_PLUGIN_DIR / rel
        g_fp = GLOBAL_PLUGIN_DIR / rel
        if not c_fp.is_file() or not g_fp.is_file():
            mismatched.append(rel)
        elif sha256_file(c_fp) != sha256_file(g_fp):
            mismatched.append(rel)

    rules_fp = CANONICAL_PLUGIN_DIR / "rules" / "AGENTS.md"
    rules_bytes = rules_fp.stat().st_size if rules_fp.is_file() else -1
    return {
        "canonical_dir": str(CANONICAL_PLUGIN_DIR),
        "global_dir": str(GLOBAL_PLUGIN_DIR),
        "missing_canonical_files": missing_canonical,
        "global_mirror_mismatches": mismatched,
        "rules_agents_md_bytes": rules_bytes,
        "parity_ok": len(missing_canonical) == 0 and len(mismatched) == 0 and 0 < rules_bytes < 2400,
    }


def probe_upstream_toolchain() -> Dict[str, Any]:
    """
    Fast (`<25ms`, `0%` GPU, `0` subprocess spawns) readiness probe of the V6.4 4-stage
    closed-loop upstream toolchain across `.venv`, `assets/visual_index/`, and MCP bridges.
    """
    t0 = time.perf_counter()
    venv_aria2_win = PKG_ROOT / ".venv" / "Scripts" / "aria2c.exe"
    venv_aria2_posix = PKG_ROOT / ".venv" / "bin" / "aria2c"
    aria2c_path = (
        str(venv_aria2_win)
        if venv_aria2_win.is_file()
        else (str(venv_aria2_posix) if venv_aria2_posix.is_file() else shutil.which("aria2c"))
    )
    aria2c_ok = bool(aria2c_path)

    yt_dlp_ok = importlib.util.find_spec("yt_dlp") is not None
    pyscenedetect_ok = importlib.util.find_spec("scenedetect") is not None
    trafilatura_ok = importlib.util.find_spec("trafilatura") is not None
    imagehash_ok = importlib.util.find_spec("imagehash") is not None
    open_clip_ok = importlib.util.find_spec("open_clip") is not None

    vis_idx_dir = PKG_ROOT / "assets" / "visual_index"
    openclip_npz = vis_idx_dir / "openclip_broll_index.npz"
    openclip_meta = vis_idx_dir / "openclip_broll_meta.json"
    siglip_npz = vis_idx_dir / "siglip_broll_index.npz"
    siglip_meta = vis_idx_dir / "siglip_broll_meta.json"
    openclip_index_ready = openclip_npz.is_file() and openclip_npz.stat().st_size > 0 and openclip_meta.is_file()
    siglip_index_ready = siglip_npz.is_file() and siglip_npz.stat().st_size > 0 and siglip_meta.is_file()

    sb_env = os.environ.get("STORYBLOCKS_MCP_BRIDGE", "").strip()
    sb_candidates = [
        Path(sb_env) if sb_env else None,
        Path.home() / ".gemini" / "config" / "storyblocks_mcp_bridge.py",
        Path(r"C:\Users\hanh\.gemini\config\storyblocks_mcp_bridge.py"),
    ]
    sb_bridge_fp = next((p for p in sb_candidates if p is not None and p.is_file()), None)
    storyblocks_bridge_present = sb_bridge_fp is not None

    catalog_fp = APP_ROOT / "core" / "catalog.json"
    episode_catalog_ready = catalog_fp.is_file() and catalog_fp.stat().st_size > 0
    archival_extractor_ok = (PKG_ROOT / "core" / "services" / "archival_web_extractor.py").is_file()
    scene_detector_ok = (PKG_ROOT / "core" / "services" / "scene_boundary_detector.py").is_file()
    verifier_cli_ok = (
        PKG_ROOT / ".agents" / "skills" / "forensic-closed-loop-acquirer" / "scripts" / "verify_upstream_toolchain.py"
    ).is_file()

    all_ready = bool(
        aria2c_ok
        and yt_dlp_ok
        and pyscenedetect_ok
        and trafilatura_ok
        and imagehash_ok
        and open_clip_ok
        and openclip_index_ready
        and siglip_index_ready
        and storyblocks_bridge_present
        and episode_catalog_ready
        and archival_extractor_ok
        and scene_detector_ok
    )

    return {
        "aria2c": aria2c_ok,
        "aria2c_path": aria2c_path,
        "yt_dlp": yt_dlp_ok,
        "pyscenedetect": pyscenedetect_ok,
        "trafilatura": trafilatura_ok,
        "imagehash": imagehash_ok,
        "open_clip": open_clip_ok,
        "openclip_index_ready": openclip_index_ready,
        "siglip_index_ready": siglip_index_ready,
        "storyblocks_bridge_present": storyblocks_bridge_present,
        "episode_catalog_ready": episode_catalog_ready,
        "archival_web_extractor_present": archival_extractor_ok,
        "scene_boundary_detector_present": scene_detector_ok,
        "upstream_verifier_cli_present": verifier_cli_ok,
        "all_upstream_links_ready": all_ready,
        "probe_elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
    }


def build_raw_downloads_index() -> Dict[str, Path]:
    """Scans `Forensic_Files_iOS27_App/downloads/*.mp4` and maps normalized `SxxExx` -> Path (`0%` GPU)."""
    dl_dir = APP_ROOT / "downloads"
    mapping: Dict[str, Path] = {}
    if not dl_dir.is_dir():
        return mapping
    pat_se = re.compile(r"Season[\s_-]*(\d+)[\s_-]*Episode[\s_-]*(\d+)", re.IGNORECASE)
    pat_code = re.compile(r"\bS(\d{1,2})E(\d{1,2})\b", re.IGNORECASE)
    for mp4 in sorted(dl_dir.glob("*.mp4")):
        name = mp4.name
        m = pat_se.search(name) or pat_code.search(name)
        if m:
            ep_key = f"S{int(m.group(1)):02d}E{int(m.group(2)):02d}"
            mapping.setdefault(ep_key, mp4)
    return mapping


def _count_clean_media(folder: Path, suffixes: Tuple[str, ...]) -> int:
    if not folder.is_dir():
        return 0
    total = 0
    for entry in os.scandir(folder):
        if not entry.is_file():
            continue
        low = entry.name.lower()
        if low.startswith("_") or low.startswith("probe_") or "_loop_" in low:
            continue
        if low.endswith(suffixes):
            total += 1
    return total


def _safe_load_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def evaluate_v6_timeline_invariants(
    episode_id: str,
    *,
    timeline_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evaluates all 10 Quantitative Remotion V6 Showrunner Invariants purely from disk artifacts (`0%` GPU).
    """
    ep_up = normalize_episode_id(episode_id)
    ep_low = ep_up.lower()
    ep_dir = PKG_ROOT / "episodes" / ep_up
    ho_so = ep_dir / "ho_so_tai_lieu"
    kiem_dinh = ep_dir / "thanh_pham_kiem_dinh"
    tl_fp = REMOTION_ROOT / "public" / "timelines" / f"{ep_low}.json"

    tl = timeline_data if timeline_data is not None else _safe_load_json(tl_fp)
    if not isinstance(tl, dict):
        return {
            "timeline_exists": False,
            "all_v6_checks_passed": False,
            "checks": {},
            "metrics": {},
        }

    overlays: List[Dict[str, Any]] = [ov for ov in tl.get("overlays", []) if isinstance(ov, dict) and ov.get("enabled", True)]
    text_layers: List[Dict[str, Any]] = [
        tx for tx in tl.get("textLayers", []) if isinstance(tx, dict) and tx.get("enabled", True)
    ]
    witness_windows: List[Dict[str, Any]] = [w for w in tl.get("witnessWindows", []) if isinstance(w, dict)]

    # 1. Depth Parallax on Tang 3 Photos
    tang3_photos = [ov for ov in overlays if str(ov.get("type", "")).upper() == "IMAGE" or int(ov.get("trackIndex", 0)) == 3]
    depth_dir = ho_so / "depth_maps"
    depth_png_count = _count_clean_media(depth_dir, (".png",))
    photos_with_depth = [ov for ov in tang3_photos if str(ov.get("depthMapSrc") or "").strip()]
    depth_coverage_ratio = (len(photos_with_depth) / len(tang3_photos)) if tang3_photos else 0.0
    chk_01 = len(tang3_photos) > 0 and depth_png_count >= max(1, int(len(tang3_photos) * 0.85)) and depth_coverage_ratio >= 0.85

    # 2. Zero Intra-Episode Repeats & Clean Tang 3/4 Provenance
    tang4_videos = [ov for ov in overlays if int(ov.get("trackIndex", 0)) == 4 and str(ov.get("type", "")).upper() == "VIDEO"]
    ext_tang4_srcs: List[str] = []
    ext_tang4_timed: List[Tuple[float, str, Optional[int], str]] = []
    for ov in tang4_videos:
        src_s = str(ov.get("src") or "").split("?")[0].replace("\\", "/").strip().lower()
        if not src_s:
            continue
        if "/episodes/" in src_s or src_s.startswith("episodes/") or "/case_motion_broll/" in src_s or "/cold_open/" in src_s:
            continue
        ext_tang4_srcs.append(src_s)
        base_nm = Path(src_s).stem.lower()
        m_sbv = re.search(r"sbv-(\d+)", base_nm)
        sbv_id = int(m_sbv.group(1)) if m_sbv else None
        stem_clean = re.sub(r"[-_]?sbv-\d+.*$", "", base_nm)
        stem_clean = re.sub(r"[-_]\d{3,4}p.*$", "", stem_clean)
        toks = [t for t in re.split(r"[^a-z0-9]+", stem_clean) if len(t) >= 2 and not t.isdigit()]
        norm_stem5 = "_".join(toks[:5]) if len(toks) >= 5 else ""
        ext_tang4_timed.append((float(ov.get("startSec", 0.0)), base_nm, sbv_id, norm_stem5))

    src_counts = Counter(ext_tang4_srcs)
    dup_ext_slots = sum(c - 1 for c in src_counts.values() if c > 1)
    max_ext_uses = max(src_counts.values(), default=0)

    early_basenames = [
        Path(str(ov.get("src") or "").split("?")[0].replace("\\", "/")).name.lower()
        for ov in overlays
        if float(ov.get("startSec", 0.0)) < 150.0 and str(ov.get("src") or "").strip()
    ]
    early_counts = Counter(b for b in early_basenames if b)
    early_dup_slots = sum(c - 1 for c in early_counts.values() if c > 1)

    cm_basenames = [
        Path(str(ov.get("src") or "").split("?")[0].replace("\\", "/")).name.lower()
        for ov in overlays
        if str(ov.get("type", "")).upper() == "VIDEO"
        and any(
            k in str(ov.get("src") or "").replace("\\", "/").lower()
            for k in (f"/episodes/{ep_low}/", "cold_open_case_clips", "/cold_open/", "/case_motion_broll/")
        )
    ]
    cm_counts = Counter(b for b in cm_basenames if b)
    cm_dup_slots = sum(c - 1 for c in cm_counts.values() if c > 1)

    t3_basenames = [
        Path(str(ov.get("src") or "").split("?")[0].replace("\\", "/")).name.lower()
        for ov in tang3_photos
        if str(ov.get("src") or "").strip()
    ]
    t3_counts = Counter(b for b in t3_basenames if b)
    dup_tang3_photos = sum(c - 1 for c in t3_counts.values() if c > 1)

    sister_shoot_300s = 0
    polluted_tang3_slots = 0
    if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, timeline_data=tl):
        for idx_a in range(len(ext_tang4_timed)):
            t_a, nm_a, sbv_a, st_a = ext_tang4_timed[idx_a]
            for idx_b in range(idx_a + 1, len(ext_tang4_timed)):
                t_b, nm_b, sbv_b, st_b = ext_tang4_timed[idx_b]
                if abs(t_b - t_a) > 300.0 or nm_a == nm_b:
                    continue
                same_shoot = False
                if sbv_a is not None and sbv_b is not None and abs(sbv_a - sbv_b) <= 250:
                    same_shoot = True
                elif st_a and st_b and st_a == st_b:
                    same_shoot = True
                if same_shoot:
                    sister_shoot_300s += 1

        polluted_rx = re.compile(
            r"(_crime_scene_location_establishing|_investigator_courtroom_exhibit|^s\d{2}e\d{2}_case_\d+_|"
            r"_police_crime_scene_tape|_county_courthouse_exterior|_courtroom_witness_stand_inte|"
            r"_investigator_courtroom_exhib|_police_patrol_car_lights|_detective_investigation_case|"
            r"_forensic_scientist_laborator|_american_courtroom_judge_ben|"
            r"^s\d{2}e\d{2}_(?:forensic|investigation)_\d+_(?!.*_t\d{3,4}(?:_\d)?s)|"
            r"wikimedia|wikipedia|commons_|shutterstock|storyblocks|sbv-\d+|istock|gettyimages|"
            r"dreamstime|pexels|pixabay|unsplash|pond5)",
            re.IGNORECASE,
        )
        for b_nm in t3_basenames:
            foreign_codes = [f"s{m.group(1)}e{m.group(2)}" for m in re.finditer(r"s(\d{2})e(\d{2})", b_nm)]
            if polluted_rx.search(b_nm) or any(fc != ep_low for fc in foreign_codes):
                polluted_tang3_slots += 1

    chk_02 = (
        len(tang4_videos) > 0
        and dup_ext_slots == 0
        and early_dup_slots == 0
        and cm_dup_slots == 0
        and dup_tang3_photos == 0
        and sister_shoot_300s == 0
        and polluted_tang3_slots == 0
    )

    # 3. Pre-Computed Top-6 OpenCLIP Slot Alternatives
    alt_fp = ho_so / "openclip_slot_alternatives.json"
    alt_data = _safe_load_json(alt_fp)
    alt_slot_count = 0
    if isinstance(alt_data, dict):
        slots_obj = alt_data.get("slots") or alt_data.get("slot_alternatives") or alt_data
        if isinstance(slots_obj, (dict, list)):
            alt_slot_count = len(slots_obj)
    elif isinstance(alt_data, list):
        alt_slot_count = len(alt_data)
    chk_03 = alt_fp.is_file() and alt_slot_count >= max(1, int(len(tang4_videos) * 0.5))

    # 4. Chromatic Continuity & Hard Brightness/Opacity = 1.0 Lock
    global_eff = tl.get("globalEffects") or {}
    global_bright = float(global_eff.get("brightness", 1.0))
    bad_opacity = [ov for ov in overlays if abs(float(ov.get("opacity", 1.0)) - 1.0) > 1e-4]
    sleep_graded = [ov for ov in overlays if "sleep_graded" in str(ov.get("src", "")).lower() or ov.get("sleepGraded")]
    color_graded_slots = [ov for ov in overlays if isinstance(ov.get("colorGrade"), dict)]
    bad_slot_bright = [
        ov
        for ov in color_graded_slots
        if "brightness" in ov["colorGrade"] and float(ov["colorGrade"]["brightness"]) < 0.999
    ]
    chk_04 = (
        abs(global_bright - 1.0) <= 1e-4
        and len(bad_opacity) == 0
        and len(sleep_graded) == 0
        and len(bad_slot_bright) == 0
        and len(color_graded_slots) > 0
    )

    # 5. Continuous Narrative Tension Curve
    tension_curve = tl.get("narrativeTensionCurve")
    chk_05 = (
        isinstance(tension_curve, list)
        and len(tension_curve) >= 60
        and all(isinstance(v, (int, float)) and 0.0 <= float(v) <= 1.001 for v in tension_curve)
    )

    # 6. Witness Windows & Emotion Holds
    emo_holds = [w for w in witness_windows if w.get("emotionHold")]
    chk_06 = len(witness_windows) >= 17

    # 7. Gate-3-Safe Motivated Micro-Transitions (`transitionFrames == 0` after 20.5s + `transitionPreset`)
    post20_legacy_trans = [
        ov for ov in overlays if float(ov.get("startSec", 0.0)) > 20.5 and int(ov.get("transitionFrames", 0) or 0) > 0
    ]
    motivated_presets = [
        ov
        for ov in overlays
        if str(ov.get("transitionPreset") or "none") in ("evidence-flashbulb", "crime-shutter", "act-optical-dissolve")
    ]
    chk_07 = len(post20_legacy_trans) == 0 and len(motivated_presets) >= 1

    # 8. Kinetic Storytelling & V6.2 Forensic Visual HUDs (`act-chapter-stamp` + `evidence-chain-badge` + `crime-scene-map` + `forensic-waveform`)
    disabled_txt_ids = {
        str(o.get("targetId") or "")
        for o in (tl.get("overrides") or [])
        if isinstance(o, dict) and str(o.get("targetType") or "") == "text" and o.get("enabled") is False
    }
    active_text_layers = [
        tx for tx in text_layers if str(tx.get("id") or "") not in disabled_txt_ids
    ]
    preset_counts = Counter(str(tx.get("stylePreset") or "") for tx in active_text_layers)
    doc_highlight_slots = [
        ov for ov in tang3_photos if isinstance(ov.get("documentHighlights"), list) and len(ov["documentHighlights"]) >= 1
    ]
    v62_violations: List[str] = []

    def _compute_merged_witness_gaps_pure(
        ovs: List[Dict[str, Any]],
        wws: Optional[List[Dict[str, Any]]] = None,
        dur_s: float = 0.0,
        min_gap_s: float = 0.50,
    ) -> List[Tuple[float, float]]:
        en_ovs = sorted(
            [
                o
                for o in (ovs or [])
                if isinstance(o, dict)
                and o.get("enabled", True) is not False
                and float(o.get("endSec", 0.0)) > float(o.get("startSec", 0.0))
            ],
            key=lambda x: (float(x.get("startSec", 0.0)), float(x.get("endSec", 0.0))),
        )
        m_cov: List[List[float]] = []
        for o_i in en_ovs:
            s_i, e_i = float(o_i.get("startSec", 0.0)), float(o_i.get("endSec", 0.0))
            if not m_cov or s_i > m_cov[-1][1] + 0.015:
                m_cov.append([s_i, e_i])
            else:
                m_cov[-1][1] = max(m_cov[-1][1], e_i)
        r_gaps: List[Tuple[float, float]] = []
        cur_t = 0.0
        for s_i, e_i in m_cov:
            if s_i - cur_t > min_gap_s:
                r_gaps.append((round(cur_t, 3), round(s_i, 3)))
            cur_t = max(cur_t, e_i)
        if dur_s > 0.0 and cur_t >= 15.0 and min_gap_s < (dur_s - cur_t) <= 12.0:
            r_gaps.append((round(cur_t, 3), round(dur_s, 3)))
        for ww_i in wws or []:
            if isinstance(ww_i, dict):
                ws_i = float(ww_i.get("startSec", ww_i.get("start_sec", 0.0)))
                we_i = float(ww_i.get("endSec", ww_i.get("end_sec", 0.0)))
                if we_i - ws_i > 0.30:
                    r_gaps.append((round(ws_i, 3), round(we_i, 3)))
        if not r_gaps:
            return []
        r_gaps.sort(key=lambda g: (g[0], g[1]))
        m_gaps: List[List[float]] = []
        for gs_i, ge_i in r_gaps:
            if not m_gaps or gs_i > m_gaps[-1][1] + 0.02:
                m_gaps.append([gs_i, ge_i])
            else:
                m_gaps[-1][1] = max(m_gaps[-1][1], ge_i)
        return [(round(g[0], 3), round(g[1], 3)) for g in m_gaps]

    def _is_synthetic_sine_waveform_bins_pure(bins_arr: List[float], start_s: float) -> bool:
        if len(bins_arr) < 8:
            return True
        exp_b = [round(0.24 + 0.58 * abs(math.sin(i * 0.49 + start_s * 0.1)), 3) for i in range(len(bins_arr))]
        if max(abs(a - b) for a, b in zip(bins_arr, exp_b)) <= 0.002:
            return True
        if len(bins_arr) >= 24:
            for st_idx in range(0, 315):
                phi = st_idx * 0.01
                cand_b = [round(0.24 + 0.58 * abs(math.sin(i * 0.49 + phi)), 3) for i in range(len(bins_arr))]
                if max(abs(a - b) for a, b in zip(bins_arr, cand_b)) <= 0.008:
                    return True
        return False

    for ov in overlays:
        dh_b = ov.get("documentHighlights")
        if not dh_b:
            continue
        ov_tp = str(ov.get("type") or "").upper()
        src_lw = str(ov.get("src") or "").replace("\\", "/").lower()
        if ov_tp != "IMAGE":
            v62_violations.append(f"slot#{ov.get('slot')}:non_image_highlight")
        if any(pk in src_lw for pk in ("/nan_nhan/", "/hung_thu/", "portrait", "mugshot", "headshot", "victim_", "suspect_")):
            v62_violations.append(f"slot#{ov.get('slot')}:portrait_highlight")
        if float(ov.get("parallaxIntensity") if ov.get("parallaxIntensity") is not None else 0.32) > 0.14:
            v62_violations.append(f"slot#{ov.get('slot')}:parallax_gt_014")
        if not isinstance(dh_b, list):
            v62_violations.append(f"slot#{ov.get('slot')}:highlight_not_list")
        else:
            for bx_item in dh_b:
                if not isinstance(bx_item, dict):
                    v62_violations.append(f"slot#{ov.get('slot')}:box_not_dict")
                    continue
                try:
                    bx_v, by_v = float(bx_item.get("x", -1)), float(bx_item.get("y", -1))
                    bw_v, bh_v = float(bx_item.get("w", -1)), float(bx_item.get("h", -1))
                    if (
                        not (0.0 <= bx_v <= 1.0 and 0.0 <= by_v <= 1.0 and 0.0 < bw_v <= 1.0 and 0.0 < bh_v <= 1.0)
                        or (bx_v + bw_v) > 1.001
                        or (by_v + bh_v) > 1.001
                    ):
                        v62_violations.append(f"slot#{ov.get('slot')}:box_bounds")
                except Exception:
                    v62_violations.append(f"slot#{ov.get('slot')}:box_nan")

    v62_huds_ok = len(v62_violations) == 0
    is_legacy_v60_synthetic = (
        timeline_data is not None
        and preset_counts.get("crime-scene-map", 0) == 0
        and preset_counts.get("forensic-waveform", 0) == 0
        and not any("position" in tx for tx in active_text_layers)
    )
    if not _is_s14e05_locked_v5(ep_up, timeline_data=tl) and not is_legacy_v60_synthetic:
        wit_gaps_inv = _compute_merged_witness_gaps_pure(
            overlays,
            wws=witness_windows,
            dur_s=float(tl.get("durationSec") or 0.0),
            min_gap_s=0.50,
        )
        has_master_wav_inv = (timeline_data is None) and (kiem_dinh / "audio_mastered_isolated_vocals.wav").is_file()
        for idx_tx, tx in enumerate(active_text_layers):
            tx_id = str(tx.get("id") or f"tx#{idx_tx}")
            tx_sp = str(tx.get("stylePreset") or "")
            tx_pos = str(tx.get("position") or "bottom-left")
            tx_s, tx_e = float(tx.get("startSec", 0.0)), float(tx.get("endSec", 0.0))
            if tx_sp != "witness-chyron":
                if any(tx_s < ge - 0.02 and tx_e > gs + 0.02 for gs, ge in wit_gaps_inv):
                    v62_violations.append(f"{tx_id}:witness_overlap")
            for other_tx in active_text_layers[idx_tx + 1 :]:
                if str(other_tx.get("position") or "bottom-left") == tx_pos:
                    os_x, oe_x = float(other_tx.get("startSec", 0.0)), float(other_tx.get("endSec", 0.0))
                    if min(tx_e, oe_x) - max(tx_s, os_x) > 0.05:
                        v62_violations.append(f"{tx_id}<->{other_tx.get('id')}:corner_collision")
            if tx_sp == "crime-scene-map":
                mm_x = tx.get("mapMeta")
                if not isinstance(mm_x, dict) or not str(mm_x.get("originLabel") or "").strip():
                    v62_violations.append(f"{tx_id}:missing_originLabel")
                if "CRIME SCENE · CRIME SCENE" in str(tx.get("text") or "").upper():
                    v62_violations.append(f"{tx_id}:placeholder_map_copy")
            elif tx_sp == "forensic-waveform":
                wb_x = tx.get("waveformBins")
                if not isinstance(wb_x, list) or len(wb_x) < 16:
                    v62_violations.append(f"{tx_id}:waveformBins_short")
                else:
                    try:
                        wb_fl = [float(v) for v in wb_x]
                        if any((not math.isfinite(v)) or v < 0.0 or v > 1.001 for v in wb_fl):
                            v62_violations.append(f"{tx_id}:waveformBins_range")
                        elif (max(wb_fl) - min(wb_fl)) < 0.03:
                            v62_violations.append(f"{tx_id}:waveformBins_flat")
                        elif has_master_wav_inv and _is_synthetic_sine_waveform_bins_pure(wb_fl, start_s=tx_s):
                            v62_violations.append(f"{tx_id}:synthetic_sine_waveform")
                    except Exception:
                        v62_violations.append(f"{tx_id}:waveformBins_nan")

        if not _is_s14e05_locked_v5(ep_up, timeline_data=tl):
            try:
                asg_inv_mod = load_root_service_module("audience_screening_gate")
                epid_inv_res = asg_inv_mod.audit_onscreen_episode_id_and_title_leaks(
                    ep_up,
                    tl,
                    repo_root=PKG_ROOT,
                    episode_dir=ep_dir,
                )
                dmap_inv_res = asg_inv_mod.audit_dynamic_case_map_geometry(ep_up, tl)
                if not epid_inv_res.get("passed", True):
                    v62_violations.extend(list(epid_inv_res.get("violations") or []))
                if not dmap_inv_res.get("passed", True):
                    v62_violations.extend(list(dmap_inv_res.get("violations") or []))
            except Exception as exc_v62_gate:
                v62_violations.append(f"v62_gate_audit_error:{exc_v62_gate}")

        v62_huds_ok = (
            preset_counts.get("crime-scene-map", 0) >= 1
            and preset_counts.get("forensic-waveform", 0) >= 1
            and len(v62_violations) == 0
        )
    chk_08 = (
        len(active_text_layers) >= 12
        and preset_counts.get("act-chapter-stamp", 0) >= 3
        and preset_counts.get("evidence-chain-badge", 0) >= 1
        and v62_huds_ok
    )

    # 9. RapidOCR-Verified Witness Chyrons (`0%` Double-Stacked Broadcast Chyrons)
    ocr_tagged_witnesses = [w for w in witness_windows if isinstance(w.get("hasBakedChyron"), bool)]
    witness_chyron_layers = [tx for tx in text_layers if str(tx.get("stylePreset") or "") == "witness-chyron"]
    double_stack_collisions = 0
    for tx in witness_chyron_layers:
        ts, te = float(tx.get("startSec", 0.0)), float(tx.get("endSec", 0.0))
        for w in witness_windows:
            ws = float(w.get("startSec", w.get("start_sec", 0.0)))
            we = float(w.get("endSec", w.get("end_sec", 0.0)))
            if min(te, we) - max(ts, ws) > 0.15 and w.get("hasBakedChyron") is True:
                double_stack_collisions += 1
    chk_09 = len(ocr_tagged_witnesses) >= len(witness_windows) and double_stack_collisions == 0

    # 10. Pre-Render Interactive Draft + Clean SHA-256 Token Parity (+ V6 Visual Hygiene Manifest v2)
    draft_manifest_fp = kiem_dinh / "prerender_draft_manifest.json"
    draft_html_fp = kiem_dinh / f"{ep_up}_PreRender_Draft_Player.html"
    wit_proof_fp = kiem_dinh / f"{ep_up}_PreRender_Witness_Cutaway_Proof.jpg"
    story_proof_fp = kiem_dinh / f"{ep_up}_PreRender_3Stage_Storyboard_Proof.jpg"
    draft_manifest = _safe_load_json(draft_manifest_fp) or {}
    live_tl_sha = sha256_file(tl_fp) if tl_fp.is_file() else ""
    manifest_tl_sha = str(draft_manifest.get("timeline_sha256") or "")
    token = str(draft_manifest.get("approval_token") or "")
    token_valid_hex = bool(re.fullmatch(r"[0-9a-f]{16}", token))
    token_clean = bool(
        draft_html_fp.is_file()
        and wit_proof_fp.is_file()
        and story_proof_fp.is_file()
        and draft_manifest.get("witness_gate_passed") is True
        and token_valid_hex
        and manifest_tl_sha == live_tl_sha
    )
    if token_clean and timeline_data is None and draft_manifest.get("audio_fingerprint") and draft_manifest.get("v1_fingerprint"):
        from scripts.compile_remotion_timeline import resolve_public_media_to_disk
        from scripts.render_remotion_episode import compute_fast_media_fingerprint, compute_prerender_approval_token

        try:
            mt_inv = tl.get("mainTrack") or {}
            aud_p_str = resolve_public_media_to_disk(str(mt_inv.get("audioSrc") or ""), PKG_ROOT)
            v1_p_str = resolve_public_media_to_disk(str(mt_inv.get("videoSrc") or ""), PKG_ROOT)
            live_aud_fp = compute_fast_media_fingerprint(Path(aud_p_str) if aud_p_str else (kiem_dinh / "audio_mastered_isolated_vocals.wav"))
            live_v1_fp = compute_fast_media_fingerprint(Path(v1_p_str) if v1_p_str else None)
            expected_tok = compute_prerender_approval_token(ep_up, live_tl_sha, live_aud_fp, live_v1_fp)
            if (
                str(draft_manifest.get("audio_fingerprint") or "") != live_aud_fp
                or str(draft_manifest.get("v1_fingerprint") or "") != live_v1_fp
                or token != expected_tok
            ):
                token_clean = False
        except Exception:
            token_clean = False
    hygiene_mf = _safe_load_json(ho_so / "v6_visual_hygiene_manifest.json") or {}
    hygiene_ver = int(hygiene_mf.get("version") or 0) if isinstance(hygiene_mf, dict) else 0
    hygiene_manifest_ok = True
    if timeline_data is None and ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up, timeline_data=tl):
        hygiene_manifest_ok = hygiene_ver >= 2
    chk_10 = token_clean and hygiene_manifest_ok

    checks = {
        "v6_01_depth_parallax_tang3": chk_01,
        "v6_02_zero_tang4_stock_repeats": chk_02,
        "v6_03_openclip_top6_alternatives": chk_03,
        "v6_04_chromatic_continuity_brightness_lock": chk_04,
        "v6_05_narrative_tension_curve": chk_05,
        "v6_06_witness_windows_present": chk_06,
        "v6_07_gate_safe_micro_transitions": chk_07,
        "v6_08_kinetic_act_and_evidence_huds": chk_08,
        "v6_09_rapidocr_safe_witness_chyrons": chk_09,
        "v6_10_prerender_draft_token_clean": chk_10,
    }

    return {
        "timeline_exists": True,
        "all_v6_checks_passed": all(checks.values()),
        "passed_count": sum(1 for v in checks.values() if v),
        "total_checks": len(checks),
        "checks": checks,
        "metrics": {
            "total_overlays": len(overlays),
            "tang3_photos": len(tang3_photos),
            "depth_png_count": depth_png_count,
            "photos_with_depth_src": len(photos_with_depth),
            "tang4_videos": len(tang4_videos),
            "external_tang4_duplicate_slots": dup_ext_slots,
            "max_external_broll_uses": max_ext_uses,
            "early_0_150_duplicate_slots": early_dup_slots,
            "case_motion_duplicate_slots": cm_dup_slots,
            "duplicate_tang3_photos": dup_tang3_photos,
            "tang4_sister_shoot_300s_collisions": sister_shoot_300s,
            "polluted_tang3_slots": polluted_tang3_slots,
            "openclip_alternatives_slots": alt_slot_count,
            "color_graded_slots": len(color_graded_slots),
            "narrative_tension_bins": len(tension_curve) if isinstance(tension_curve, list) else 0,
            "witness_windows_count": len(witness_windows),
            "emotion_hold_windows": len(emo_holds),
            "motivated_micro_transitions": len(motivated_presets),
            "post20_legacy_transition_violations": len(post20_legacy_trans),
            "text_layers_enabled": len(text_layers),
            "act_chapter_stamps": preset_counts.get("act-chapter-stamp", 0),
            "evidence_chain_badges": preset_counts.get("evidence-chain-badge", 0),
            "crime_scene_maps": preset_counts.get("crime-scene-map", 0),
            "forensic_waveforms": preset_counts.get("forensic-waveform", 0),
            "document_highlight_slots": len(doc_highlight_slots),
            "v62_violations": v62_violations[:20],
            "witness_chyrons_emitted": len(witness_chyron_layers),
            "double_stacked_chyron_collisions": double_stack_collisions,
            "approval_token": token if token_valid_hex else None,
            "approval_token_clean": token_clean,
            "hygiene_manifest_version": hygiene_ver,
            "hygiene_manifest_ok": hygiene_manifest_ok,
            "live_timeline_sha256": live_tl_sha,
            "draft_manifest_timeline_sha256": manifest_tl_sha,
        },
    }


def can_reuse_warm_v6_audio(episode_id: str) -> Tuple[bool, Dict[str, Any]]:
    """
    Fast `<2ms` warm-audio eligibility check (`0%` GPU).
    Verifies `TrackV1_Synced.mp4`, 48kHz `audio_mastered_isolated_vocals.wav`,
    word-level Whisper transcript, and passing `audio_mastering_report.json`
    (`linear` loudnorm, `LRA <= 9.5`, `bed_std <= 0.85`, `max_sample_delta <= 0.18`).
    """
    import wave

    ep_up = normalize_episode_id(episode_id)
    ep_low = ep_up.lower()
    ep_dir = PKG_ROOT / "episodes" / ep_up
    ho_so = ep_dir / "ho_so_tai_lieu"
    kiem_dinh = ep_dir / "thanh_pham_kiem_dinh"
    v1_fp = ep_dir / "video_xuat" / f"Forensic_Files_{ep_up}_TrackV1_Synced.mp4"
    wav_fp = kiem_dinh / "audio_mastered_isolated_vocals.wav"
    tr_fp = ho_so / f"{ep_low}_whisper_transcript.json"
    rep_fp = kiem_dinh / "audio_mastering_report.json"

    if not (v1_fp.is_file() and wav_fp.is_file() and tr_fp.is_file() and rep_fp.is_file()):
        return False, {"reason": "missing_warm_audio_files"}
    if v1_fp.stat().st_size < 5_000_000 or wav_fp.stat().st_size < 10_000_000:
        return False, {"reason": "undersized_v1_or_wav"}

    try:
        with wave.open(str(wav_fp), "rb") as wf:
            sr = wf.getframerate()
            wav_dur = wf.getnframes() / float(max(1, sr))
    except Exception as exc_w:
        return False, {"reason": f"corrupt_wav_header:{exc_w}"}
    if wav_dur < 600.0 or sr < 44100:
        return False, {"reason": f"invalid_wav_duration_or_sr:{wav_dur:.1f}s@{sr}Hz"}

    rep = _safe_load_json(rep_fp)
    if not isinstance(rep, dict):
        return False, {"reason": "invalid_audio_mastering_report"}
    norm_t = str(rep.get("loudnorm_normalization_type") or "").strip().lower()
    lra = float(rep.get("measured_lra", 99.0))
    bed_std = float(rep.get("constant_broadcast_bed_std_db", 99.0))
    tp_ok = bool(rep.get("true_peak_compliant", False))
    aud13_rep = _safe_load_json(kiem_dinh / "audience_13_audit_report.json") or {}
    aud13_metrics = aud13_rep.get("metrics") if isinstance(aud13_rep, dict) and isinstance(aud13_rep.get("metrics"), dict) else {}
    max_delta = float(
        rep.get(
            "max_sample_delta",
            aud13_metrics.get("audio_max_delta_full", 0.05),
        )
    )
    if not (norm_t == "linear" and tp_ok and lra <= 9.5 and bed_std <= 0.85 and max_delta <= 0.18):
        return False, {
            "reason": "audio_mastering_report_out_of_spec",
            "loudnorm_normalization_type": norm_t,
            "true_peak_compliant": tp_ok,
            "measured_lra": lra,
            "constant_broadcast_bed_std_db": bed_std,
            "max_sample_delta": max_delta,
        }

    tr = _safe_load_json(tr_fp)
    segs = tr.get("segments", []) if isinstance(tr, dict) else (tr if isinstance(tr, list) else [])
    has_words = any(isinstance(s, dict) and bool(s.get("words")) for s in segs[:25])
    if len(segs) < 40 or not has_words:
        return False, {"reason": "missing_word_timestamps_in_whisper"}

    # Invalidate cached fallback warm audio automatically whenever bespoke 4-Act Suno WAVs are newly present
    suno_dir = ep_dir / "suno_music"
    custom_suno_wavs = (
        [
            p
            for p in suno_dir.glob("*.wav")
            if p.is_file() and not p.name.lower().startswith(("_", "probe_")) and "_loop_" not in p.name.lower()
        ]
        if suno_dir.is_dir()
        else []
    )
    prev_suno_mode = str(rep.get("suno_source_mode") or "").strip().lower()
    if len(custom_suno_wavs) >= 4:
        newest_suno_mtime = max(p.stat().st_mtime_ns for p in custom_suno_wavs)
        wav_mtime = wav_fp.stat().st_mtime_ns
        if prev_suno_mode != "episode_bespoke" or newest_suno_mtime > wav_mtime:
            return False, {
                "reason": "new_custom_suno_music_detected",
                "custom_suno_wav_count": len(custom_suno_wavs),
                "previous_suno_source_mode": prev_suno_mode or "unknown_legacy",
                "newest_suno_newer_than_wav": newest_suno_mtime > wav_mtime,
            }

    return True, {
        "wav_duration_sec": round(wav_dur, 3),
        "sample_rate_hz": sr,
        "loudnorm_normalization_type": norm_t,
        "measured_lra": lra,
        "constant_broadcast_bed_std_db": bed_std,
        "max_sample_delta": max_delta,
        "suno_source_mode": prev_suno_mode or ("episode_bespoke" if len(custom_suno_wavs) >= 4 else "canonical_slow_noir_fallback"),
        "whisper_segments": len(segs),
    }


def inspect_episode_readiness(episode_id: str, downloads_map: Optional[Dict[str, Path]] = None) -> Dict[str, Any]:
    """Fast `<50ms` zero-GPU readiness snapshot for a single episode."""
    ep_up = normalize_episode_id(episode_id)
    ep_low = ep_up.lower()
    m = EPISODE_ID_RE.match(ep_up)
    assert m
    season_num = int(m.group(1))
    is_sd_era = season_num <= 12

    dl_index = downloads_map if downloads_map is not None else build_raw_downloads_index()
    raw_mp4 = dl_index.get(ep_up)

    ep_dir = PKG_ROOT / "episodes" / ep_up
    ho_so = ep_dir / "ho_so_tai_lieu"
    kiem_dinh = ep_dir / "thanh_pham_kiem_dinh"
    video_xuat = ep_dir / "video_xuat"

    tl_fp = REMOTION_ROOT / "public" / "timelines" / f"{ep_low}.json"
    v1_synced_fp = video_xuat / f"Forensic_Files_{ep_up}_TrackV1_Synced.mp4"
    nvenc_mp4_fp = video_xuat / f"Forensic_Files_{ep_up}_Remotion_NVENC.mp4"
    master_wav_fp = kiem_dinh / "audio_mastered_isolated_vocals.wav"
    dossier_fp = ho_so / "case_dossier.json"
    yt_pkg_fp = ho_so / "youtube_packaging.json"
    q_audit_fp = kiem_dinh / "quality_audit_report.json"
    draft_html_fp = kiem_dinh / f"{ep_up}_PreRender_Draft_Player.html"

    folder_counts = {
        "nan_nhan": _count_clean_media(ep_dir / "nan_nhan", (".jpg", ".jpeg", ".png")),
        "hung_thu": _count_clean_media(ep_dir / "hung_thu", (".jpg", ".jpeg", ".png")),
        "boi_canh": _count_clean_media(ep_dir / "boi_canh", (".jpg", ".jpeg", ".png")),
        "chung_cu_phap_y": _count_clean_media(ep_dir / "chung_cu_phap_y", (".jpg", ".jpeg", ".png")),
        "nhan_chung_dieu_tra": _count_clean_media(ep_dir / "nhan_chung_dieu_tra", (".jpg", ".jpeg", ".png")),
        "cold_open": _count_clean_media(ep_dir / "cold_open", (".mp4", ".mov")),
        "case_motion_broll": _count_clean_media(ep_dir / "case_motion_broll", (".mp4", ".mov")),
    }
    total_photos = (
        folder_counts["nan_nhan"]
        + folder_counts["hung_thu"]
        + folder_counts["boi_canh"]
        + folder_counts["chung_cu_phap_y"]
        + folder_counts["nhan_chung_dieu_tra"]
    )

    q_audit = _safe_load_json(q_audit_fp) or {}
    gates_8_passed = bool(
        q_audit.get("final_verdict") == "PASS"
        or q_audit.get("overall_status") == "PASS"
        or q_audit.get("verdict") == "PASS"
        or q_audit.get("passed") is True
    )

    v6_eval = evaluate_v6_timeline_invariants(ep_up) if tl_fp.is_file() else {
        "timeline_exists": False,
        "all_v6_checks_passed": False,
        "passed_count": 0,
        "total_checks": 10,
        "checks": {},
        "metrics": {},
    }

    ver_rep_fp = kiem_dinh / "render_verification_report.json"
    ver_rep = _safe_load_json(ver_rep_fp) or {}
    render_verified_pass = bool(isinstance(ver_rep, dict) and ver_rep.get("status") == "PASS")
    render_stale_reason: Optional[str] = None
    mp4_is_current = False
    if nvenc_mp4_fp.is_file() and tl_fp.is_file():
        nvenc_mtime = nvenc_mp4_fp.stat().st_mtime_ns
        if not render_verified_pass:
            render_stale_reason = f"render_verification_report_status:{ver_rep.get('status') or 'MISSING'}"
        elif nvenc_mtime < tl_fp.stat().st_mtime_ns:
            render_stale_reason = "timeline_newer_than_nvenc_mp4"
        elif master_wav_fp.is_file() and nvenc_mtime < master_wav_fp.stat().st_mtime_ns:
            render_stale_reason = "mastered_audio_newer_than_nvenc_mp4"
        else:
            mp4_is_current = True
    if v6_eval["all_v6_checks_passed"] and gates_8_passed and mp4_is_current:
        lifecycle_state = "V6_RENDERED_MASTER"
    elif v6_eval["all_v6_checks_passed"] and gates_8_passed:
        lifecycle_state = "V6_DRAFT_READY"
    elif tl_fp.is_file():
        lifecycle_state = "REMOTION_TIMELINE_PRESENT"
    elif ep_dir.is_dir() and dossier_fp.is_file():
        lifecycle_state = "LEGACY_EPISODE_FOLDER"
    elif raw_mp4 is not None:
        lifecycle_state = "RAW_DOWNLOAD_ONLY"
    else:
        lifecycle_state = "MISSING_SOURCE"

    catalog_acq_info: Optional[Dict[str, Any]] = None
    if raw_mp4 is None:
        try:
            import importlib.util as _il_ca

            _ca_fp = PKG_ROOT / "core" / "services" / "closed_loop_acquirer.py"
            if _ca_fp.is_file():
                _ca_mod = sys.modules.get("_ff_brain_acquirer")
                if _ca_mod is None:
                    _ca_sp = _il_ca.spec_from_file_location("_ff_brain_acquirer", str(_ca_fp))
                    if _ca_sp and _ca_sp.loader:
                        _ca_mod = _il_ca.module_from_spec(_ca_sp)
                        sys.modules["_ff_brain_acquirer"] = _ca_mod
                        _ca_sp.loader.exec_module(_ca_mod)
                if _ca_mod is not None:
                    catalog_acq_info = _ca_mod.check_catalog_availability(ep_up)
                    if lifecycle_state == "MISSING_SOURCE" and catalog_acq_info.get("auto_acquirable"):
                        lifecycle_state = "CATALOG_AUTO_DOWNLOADABLE"
        except Exception:
            catalog_acq_info = None

    return {
        "episode_id": ep_up,
        "lifecycle_state": lifecycle_state,
        "broadcast_framing": {
            "era": "4:3_SD" if is_sd_era else "16:9_HD",
            "expected_v1_scale": 1.3347458 if is_sd_era else 1.0,
            "expected_object_fit": "contain" if is_sd_era else "cover",
        },
        "sources": {
            "raw_download_mp4": str(raw_mp4) if raw_mp4 else None,
            "catalog_acquisition": catalog_acq_info,
            "episode_dir_exists": ep_dir.is_dir(),
            "track_v1_synced_mp4": str(v1_synced_fp) if v1_synced_fp.is_file() else None,
            "mastered_audio_wav": str(master_wav_fp) if master_wav_fp.is_file() else None,
            "remotion_timeline_json": str(tl_fp) if tl_fp.is_file() else None,
            "prerender_draft_html": str(draft_html_fp) if draft_html_fp.is_file() else None,
            "rendered_nvenc_mp4": str(nvenc_mp4_fp) if nvenc_mp4_fp.is_file() else None,
            "studio_preview_url": f"http://localhost:3000/ForensicFiles-{ep_up}",
        },
        "folder_counts": folder_counts,
        "total_case_photos": total_photos,
        "dossier_exists": dossier_fp.is_file(),
        "youtube_packaging_exists": yt_pkg_fp.is_file(),
        "suno_music": {
            "custom_wav_count": _count_clean_media(ep_dir / "suno_music", (".wav",)),
            "source_mode": (
                str((_safe_load_json(kiem_dinh / "audio_mastering_report.json") or {}).get("suno_source_mode") or "")
                or ("episode_bespoke" if _count_clean_media(ep_dir / "suno_music", (".wav",)) >= 4 else ("canonical_slow_noir_fallback" if master_wav_fp.is_file() else "not_mastered"))
            ),
        },
        "render_verified_pass": render_verified_pass,
        "render_stale_reason": render_stale_reason,
        "adversarial_8gate_passed": gates_8_passed,
        "v6_summary": {
            "all_v6_checks_passed": v6_eval["all_v6_checks_passed"],
            "passed_count": v6_eval.get("passed_count", 0),
            "total_checks": v6_eval.get("total_checks", 10),
            "approval_token": v6_eval.get("metrics", {}).get("approval_token"),
            "approval_token_clean": v6_eval.get("metrics", {}).get("approval_token_clean", False),
        },
    }


def _resolve_step_timeout_sec(label: str, explicit_timeout: Optional[float] = None) -> float:
    if explicit_timeout is not None and explicit_timeout > 0:
        return float(explicit_timeout)
    env_raw = (os.environ.get("FORENSIC_STEP_TIMEOUT_SEC") or "").strip()
    if env_raw:
        try:
            v = float(env_raw)
            if v > 0:
                return v
        except ValueError:
            pass
    low = str(label or "").lower()
    if low.startswith(("batch_render_", "stage9_render_approved")):
        return 3600.0
    if "full_pipeline" in low or "visual_ai" in low or "master" in low:
        return 2400.0
    if "audit" in low or "draft" in low:
        return 600.0
    return 1200.0


def _run_python_step(
    label: str,
    script_path: Path,
    script_args: List[str],
    *,
    quiet: bool = False,
    extra_env: Optional[Dict[str, str]] = None,
    timeout_sec: Optional[float] = None,
) -> Dict[str, Any]:
    py_exe = preferred_venv_python()
    stream_live = (not quiet) and label.startswith(("batch_render_", "stage9_render_approved"))
    cmd = [py_exe, *(["-u"] if stream_live else []), "-X", "utf8", str(script_path), *script_args]
    eff_timeout = _resolve_step_timeout_sec(label, timeout_sec)
    t0 = time.perf_counter()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    if stream_live:
        env["PYTHONUNBUFFERED"] = "1"
    if extra_env:
        env.update(extra_env)
    if stream_live:
        proc = subprocess.Popen(
            cmd,
            cwd=str(PKG_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=BELOW_NORMAL_PRIORITY_FLAG,
        )
        timed_out_flag = {"fired": False}

        def _on_timeout() -> None:
            timed_out_flag["fired"] = True
            _GUARDS.terminate_process_tree(proc)

        watchdog = threading.Timer(eff_timeout, _on_timeout)
        watchdog.daemon = True
        watchdog.start()
        tail_lines: List[str] = []
        try:
            if proc.stdout is not None:
                for ln in iter(proc.stdout.readline, ""):
                    sys.stdout.write(ln)
                    sys.stdout.flush()
                    tail_lines.append(ln)
                    if len(tail_lines) > 120:
                        tail_lines = tail_lines[-80:]
                proc.stdout.close()
            rc = proc.wait()
        finally:
            watchdog.cancel()
        elapsed = round(time.perf_counter() - t0, 3)
        out_tail = "".join(tail_lines).strip()[-2500:]
        if timed_out_flag["fired"]:
            rc = 124
            timeout_msg = f"[{label}] TIMED OUT after {eff_timeout:.0f}s and was cleanly terminated."
            sys.stderr.write(f"{timeout_msg}\n")
            sys.stderr.flush()
            return {
                "step": label,
                "script": str(script_path),
                "args": script_args,
                "exit_code": 124,
                "timed_out": True,
                "timeout_sec": eff_timeout,
                "elapsed_sec": elapsed,
                "stdout_tail": out_tail,
                "stderr_tail": timeout_msg,
            }
        if rc != 0:
            sys.stderr.write(f"[{label}] FAILED (exit {rc} in {elapsed}s):\n{out_tail}\n")
            sys.stderr.flush()
        return {
            "step": label,
            "script": str(script_path),
            "args": script_args,
            "exit_code": int(rc),
            "timed_out": False,
            "elapsed_sec": elapsed,
            "stdout_tail": out_tail,
            "stderr_tail": "",
        }
    try:
        res = subprocess.run(
            cmd,
            cwd=str(PKG_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=eff_timeout,
            creationflags=BELOW_NORMAL_PRIORITY_FLAG,
            check=False,
        )
    except subprocess.TimeoutExpired as exc_to:
        elapsed = round(time.perf_counter() - t0, 3)
        raw_out = (exc_to.stdout.decode("utf-8", errors="replace") if isinstance(exc_to.stdout, bytes) else (exc_to.stdout or ""))
        raw_err = (exc_to.stderr.decode("utf-8", errors="replace") if isinstance(exc_to.stderr, bytes) else (exc_to.stderr or ""))
        timeout_msg = f"[{label}] TIMED OUT after {eff_timeout:.0f}s."
        if not quiet:
            sys.stderr.write(f"{timeout_msg}\n")
        return {
            "step": label,
            "script": str(script_path),
            "args": script_args,
            "exit_code": 124,
            "timed_out": True,
            "timeout_sec": eff_timeout,
            "elapsed_sec": elapsed,
            "stdout_tail": raw_out.strip()[-2500:],
            "stderr_tail": f"{timeout_msg}\n{raw_err.strip()}"[-2000:],
        }
    elapsed = round(time.perf_counter() - t0, 3)
    if not quiet and res.returncode != 0:
        sys.stderr.write(f"[{label}] FAILED (exit {res.returncode} in {elapsed}s):\n{res.stderr or res.stdout}\n")
    return {
        "step": label,
        "script": str(script_path),
        "args": script_args,
        "exit_code": int(res.returncode),
        "timed_out": False,
        "elapsed_sec": elapsed,
        "stdout_tail": (res.stdout or "").strip()[-2500:],
        "stderr_tail": (res.stderr or "").strip()[-2000:],
    }


def cmd_status(args: argparse.Namespace) -> int:
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    with CapCutAndMediaInvarianceGuard() as guard:
        plugin_health = verify_or_sync_plugin_bundle(sync_global=bool(getattr(args, "sync_global_plugin", False)))
        toolchain_caps = probe_upstream_toolchain()
        dl_map = build_raw_downloads_index()

        if getattr(args, "episode", None) and not getattr(args, "all", False):
            ep_info = inspect_episode_readiness(args.episode, downloads_map=dl_map)
            invariance = guard.verify()
            payload = {
                "command": "status",
                "version": "6.5.0",
                "generated_at": utc_now_iso(),
                "plugin_bundle": plugin_health,
                "toolchain_capabilities": toolchain_caps,
                "invariance": invariance,
                "episode": ep_info,
            }
        else:
            ep_root = PKG_ROOT / "episodes"
            all_ids = set(dl_map.keys())
            if ep_root.is_dir():
                for child in ep_root.iterdir():
                    if child.is_dir() and EPISODE_ID_RE.match(child.name):
                        all_ids.add(normalize_episode_id(child.name))
            sorted_ids = sorted(all_ids)
            rows = [inspect_episode_readiness(eid, downloads_map=dl_map) for eid in sorted_ids]
            by_state = Counter(r["lifecycle_state"] for r in rows)
            invariance = guard.verify()
            payload = {
                "command": "status",
                "version": "6.5.0",
                "generated_at": utc_now_iso(),
                "plugin_bundle": plugin_health,
                "toolchain_capabilities": toolchain_caps,
                "invariance": invariance,
                "total_discovered_episodes": len(rows),
                "counts_by_lifecycle_state": dict(by_state),
                "episodes": rows,
            }

    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        if "episode" in payload:
            ep = payload["episode"]
            print(
                f"[{ep['episode_id']}] state={ep['lifecycle_state']} | era={ep['broadcast_framing']['era']} | "
                f"photos={ep['total_case_photos']} | 8gate={ep['adversarial_8gate_passed']} | "
                f"v6={ep['v6_summary']['passed_count']}/{ep['v6_summary']['total_checks']} | "
                f"token={ep['v6_summary']['approval_token']} | toolchain={toolchain_caps['all_upstream_links_ready']}"
            )
        else:
            print(
                f"Forensic Remotion V6.5 Brain — {payload['total_discovered_episodes']} episodes discovered | "
                f"States: {payload['counts_by_lifecycle_state']} | PluginParity={plugin_health['parity_ok']} | "
                f"ToolchainReady={toolchain_caps['all_upstream_links_ready']}"
            )
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    ep_up = normalize_episode_id(args.episode)
    ep_dir = PKG_ROOT / "episodes" / ep_up
    kiem_dinh = ep_dir / "thanh_pham_kiem_dinh"
    kiem_dinh.mkdir(parents=True, exist_ok=True)

    remotion_cli = PKG_ROOT / ".agents" / "skills" / "forensic-remotion-v5-winning-formula" / "scripts" / "remotion_v5_winning_formula_cli.py"
    adv_cli = PKG_ROOT / "scripts" / "audit_episode_adversarial.py"
    if not adv_cli.is_file():
        adv_cli = PKG_ROOT / ".agents" / "skills" / "forensic-adversarial-auditor" / "scripts" / "audit_episode_adversarial.py"

    with CapCutAndMediaInvarianceGuard() as guard:
        steps: List[Dict[str, Any]] = []
        aud13_out = kiem_dinh / "audience_13_audit_report.json"

        if not getattr(args, "skip_subprocess", False):
            s_aud13 = _run_python_step(
                "audit_audience_and_gates",
                remotion_cli,
                ["audit-audience-13", "--episode", ep_up, "--output", str(aud13_out)],
                quiet=bool(getattr(args, "json", False)),
            )
            steps.append(s_aud13)

            s_adv8 = _run_python_step(
                "audit_adversarial_8gates",
                adv_cli,
                ["--episode", ep_up, "--engine", "remotion"],
                quiet=bool(getattr(args, "json", False)),
            )
            steps.append(s_adv8)

        # Check V6 invariants & verify/mint clean Pre-Render Draft token if needed without mutating <ep>.json
        v6_eval = evaluate_v6_timeline_invariants(ep_up)
        if (
            v6_eval["timeline_exists"]
            and not v6_eval["checks"].get("v6_10_prerender_draft_token_clean", False)
            and getattr(args, "ensure_clean_token", True)
            and not getattr(args, "skip_subprocess", False)
        ):
            s_draft = _run_python_step(
                "mint_clean_prerender_draft_token",
                remotion_cli,
                ["build-prerender-draft", "--episode-id", ep_up],
                quiet=bool(getattr(args, "json", False)),
            )
            steps.append(s_draft)
            v6_eval = evaluate_v6_timeline_invariants(ep_up)

        aud13_json = _safe_load_json(aud13_out) or {}
        q8_json = _safe_load_json(kiem_dinh / "quality_audit_report.json") or {}
        ext8_json = _safe_load_json(kiem_dinh / "extended_8gate_audit_report.json") or {}

        aud13_passed = bool(
            aud13_json.get("status") == "PASS"
            or aud13_json.get("passed") is True
            or aud13_json.get("overall_status") == "PASS"
        )
        gates8_passed = bool(
            (
                q8_json.get("final_verdict") == "PASS"
                or q8_json.get("overall_status") == "PASS"
                or q8_json.get("verdict") == "PASS"
                or q8_json.get("passed") is True
            )
            and (not ext8_json or ext8_json.get("final_verdict") == "PASS")
        )
        subproc_ok = all(s["exit_code"] == 0 for s in steps) if steps else True
        strict_v6 = bool(getattr(args, "strict_v6", False))

        overall_passed = bool(
            subproc_ok
            and aud13_passed
            and gates8_passed
            and (v6_eval["all_v6_checks_passed"] if strict_v6 else v6_eval["timeline_exists"])
        )

        invariance = guard.verify()
        report_fp = Path(args.output).resolve() if getattr(args, "output", None) else (kiem_dinh / "brain_v6_audit_report.json")
        report_fp.parent.mkdir(parents=True, exist_ok=True)

        payload: Dict[str, Any] = {
            "command": "audit",
            "episode_id": ep_up,
            "strict_v6": strict_v6,
            "generated_at": utc_now_iso(),
            "overall_passed": overall_passed,
            "audience_gate_passed": aud13_passed,
            "adversarial_8gate_passed": gates8_passed,
            "v6_evaluation": v6_eval,
            "invariance": invariance,
            "steps": steps,
            "review_surfaces": {
                "prerender_draft_html": str(kiem_dinh / f"{ep_up}_PreRender_Draft_Player.html"),
                "witness_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_Witness_Cutaway_Proof.jpg"),
                "storyboard_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_3Stage_Storyboard_Proof.jpg"),
                "studio_live_url": f"http://localhost:3000/ForensicFiles-{ep_up}",
                "approval_token": v6_eval.get("metrics", {}).get("approval_token"),
            },
        }
        payload["report_sha256"] = atomic_write_json(report_fp, payload, write_sha256=True)
        payload["report_path"] = str(report_fp)

    if not getattr(args, "silent", False):
        if getattr(args, "json", False):
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            verdict = "PASS" if overall_passed else "FAIL"
            print(
                f"[Brain V6 Audit {verdict}] {ep_up} | Audience={aud13_passed} | 8Gates={gates8_passed} | "
                f"V6={v6_eval.get('passed_count', 0)}/{v6_eval.get('total_checks', 10)} | "
                f"Token={v6_eval.get('metrics', {}).get('approval_token')} | Report={report_fp}"
            )
    return 0 if overall_passed else 1


_S13E01_CALLOUT_LABEL_REPLACEMENTS: Tuple[Tuple[str, str], ...] = (
    ("CRIME SCENE · ZULLO SHOWROOM", "CRIME SCENE · ENTRYWAY"),
    ("CRIME SCENE UNIT · LOVES PARK PD", "CRIME SCENE UNIT · FORENSIC TEAM"),
    ("RECOVERY SITE · ROCK RIVER BRIDGE", "RECOVERY SITE · WATERWAY BRIDGE"),
    ("ZULLO SHOWROOM", "CRIME SCENE EXHIBIT"),
    ("LOVES PARK PD", "FORENSIC UNIT"),
    ("LOVES PARK", "CRIME SCENE SECTOR"),
    ("ROCK RIVER", "WATERWAY SECTOR"),
    ("CALUSINSKI", "SUSPECT EXHIBIT"),
)


def _scrub_cross_episode_callout_label(raw_label: str, ep_up: str = "") -> str:
    out = str(raw_label or "")
    up = out.upper()
    for bad_sub, repl_sub in _S13E01_CALLOUT_LABEL_REPLACEMENTS:
        if ep_up == "S13E01" and bad_sub in ("ZULLO SHOWROOM", "LOVES PARK PD", "ROCK RIVER BRIDGE", "ZULLO", "LOVES PARK", "ROCK RIVER"):
            continue
        if bad_sub in up:
            out = re.sub(re.escape(bad_sub), repl_sub, out, flags=re.IGNORECASE)
            up = out.upper()
    return out


def _sanitize_nonfrozen_v6_layers_and_grounding_cache(
    ep_up: str,
    tl_fp: Path,
    ho_so: Path,
) -> Dict[str, int]:
    """
    Pre-Stage-5 hygiene refresh on non-frozen episodes (`ep_up not in {"S13E01", "S14E05"}`):
      1. Strips stale `txt_*`, `v6-*`, `v62-*`, `crime-scene-map`, `forensic-waveform`, and generic/numbered
         `"CASE WITNESS #01"` `textLayers` from `<ep>.json` so Stage 5 rebuilds fresh dossier HUDs,
         `narrative_tension_pacer` stamps, and dynamic OSM `apply_v62_visual_highlights` maps/waveforms.
      2. Scrubs any cached `S13E01` cross-episode `evidenceCallout` labels (`ZULLO SHOWROOM`,
         `LOVES PARK PD`, `ROCK RIVER BRIDGE`, `CALUSINSKI`) in `visual_ai_grounding.json` and `<ep>.json`.
    """
    stats = {"stripped_text_layers": 0, "scrubbed_timeline_callouts": 0, "scrubbed_grounding_cache": 0}
    if ep_up == "S13E01" or _is_s14e05_locked_v5(ep_up):
        return stats

    grounding_fp = ho_so / "visual_ai_grounding.json"
    if grounding_fp.is_file():
        try:
            g_obj = json.loads(grounding_fp.read_text(encoding="utf-8"))
            changed_g = False

            def _walk_grounding(node: Any) -> None:
                nonlocal changed_g
                if isinstance(node, dict):
                    for k, v in list(node.items()):
                        if k in ("label", "badge_label", "callout_label") and isinstance(v, str):
                            cleaned = _scrub_cross_episode_callout_label(v, ep_up=ep_up)
                            if cleaned != v:
                                node[k] = cleaned
                                changed_g = True
                                stats["scrubbed_grounding_cache"] += 1
                        else:
                            _walk_grounding(v)
                elif isinstance(node, list):
                    for it in node:
                        _walk_grounding(it)

            _walk_grounding(g_obj)
            if changed_g:
                atomic_write_json(grounding_fp, g_obj, write_sha256=True)
        except Exception:
            pass

    if tl_fp.is_file():
        try:
            tl_obj = json.loads(tl_fp.read_text(encoding="utf-8"))
            if isinstance(tl_obj, dict):
                changed_tl = False
                old_tls = tl_obj.get("textLayers")
                if isinstance(old_tls, list) and old_tls:
                    kept_tls = [
                        lyr
                        for lyr in old_tls
                        if isinstance(lyr, dict)
                        and str(lyr.get("stylePreset") or "") == "witness-chyron"
                        and not re.search(
                            r"(?i)(?:\bcase\s+witness\b|\bwitness\s*#\s*\d+|#\s*\d+|\bunknown[_\s]*witness\b)",
                            str(lyr.get("text") or ""),
                        )
                    ]
                    removed_n = len(old_tls) - len(kept_tls)
                    if removed_n > 0:
                        tl_obj["textLayers"] = kept_tls
                        stats["stripped_text_layers"] = removed_n
                        changed_tl = True

                for ov in tl_obj.get("overlays") or []:
                    if not isinstance(ov, dict):
                        continue
                    ec = ov.get("evidenceCallout")
                    if isinstance(ec, dict) and isinstance(ec.get("label"), str):
                        cleaned_lbl = _scrub_cross_episode_callout_label(ec["label"], ep_up=ep_up)
                        if cleaned_lbl != ec["label"]:
                            ec["label"] = cleaned_lbl
                            stats["scrubbed_timeline_callouts"] += 1
                            changed_tl = True

                if changed_tl:
                    atomic_write_json(tl_fp, tl_obj, write_sha256=False)
        except Exception:
            pass

    return stats


def _execute_episode_brain_pipeline(
    episode_id: str,
    *,
    workflow: str,
    from_stage: int = 1,
    refresh_ai: bool = False,
    rebuild_timeline: bool = False,
    remaster_audio: bool = True,
    skip_audio_remaster: bool = False,
    force_remaster_audio: bool = False,
    audio_mode: str = "suno_4act",
    auto_download_source: bool = True,
    auto_storyblocks_topup: bool = True,
    max_storyblocks_topup: int = 6,
    quiet: bool = False,
    output_report: Optional[Path] = None,
) -> Tuple[int, Dict[str, Any]]:
    """
    Executes the deterministic 8-Stage Pre-Render Brain DAG (`0` full NVENC renders, `0%` CapCut edits):
      Stage 0: Autonomous V6 Bootstrap + Visual Hygiene & Authentic Broadcast Harvester (`version: 2`)
      Stage 1: Legal Dossier & Negative Veto Profile (`case_dossier.json` + `.sha256`)
      Stage 2: Biometric Portraits, Case Photos & Competitor YouTube Packaging
      Stage 3: `TrackV1_Synced.mp4` + Single-Shot Scan & Browser H.264 Conformance
      Stages 4..8: V6 Vision/Depth/Color + Sentence-Snapped Tension Pacing/HUDs/Chyrons +
                   Warm-Audio Reuse (or UVR5/Suno Sub-Bass Mastering) + Audience/8-Gate Audit + Pre-Render Draft
    """
    ep_up = normalize_episode_id(episode_id)
    ep_low = ep_up.lower()
    ep_dir = PKG_ROOT / "episodes" / ep_up
    ho_so = ep_dir / "ho_so_tai_lieu"
    kiem_dinh = ep_dir / "thanh_pham_kiem_dinh"
    tl_fp = REMOTION_ROOT / "public" / "timelines" / f"{ep_low}.json"

    skills_root = PKG_ROOT / ".agents" / "skills"
    dossier_cli = skills_root / "forensic-case-dossier-builder" / "scripts" / "build_and_verify_case_dossier.py"
    portrait_hunt_cli = skills_root / "forensic-portrait-hunter" / "scripts" / "hunt_and_verify_portraits.py"
    portrait_enh_cli = skills_root / "forensic-portrait-enhancer" / "scripts" / "enhance_portraits_and_strip_wm.py"
    photo_harv_cli = skills_root / "forensic-case-photo-harvester" / "scripts" / "audit_and_harvest_case_photos.py"
    sci_res_cli = skills_root / "forensic-specialized-science-resolver" / "scripts" / "resolve_specialized_science_assets.py"
    yt_pkg_cli = PKG_ROOT / "scripts" / "package_youtube_release.py"
    conform_cli = PKG_ROOT / "scripts" / "conform_broll_browser_h264.py"
    compile_tl_cli = PKG_ROOT / "scripts" / "compile_remotion_timeline.py"
    visual_ai_cli = PKG_ROOT / "scripts" / "build_visual_ai_enhancements.py"
    remotion_cli = skills_root / "forensic-remotion-v5-winning-formula" / "scripts" / "remotion_v5_winning_formula_cli.py"

    t0 = time.perf_counter()
    steps: List[Dict[str, Any]] = []

    # Hard immutability lock on frozen legacy V5 reference master `S14E05` ONLY until unlocked/upgraded
    if _is_s14e05_locked_v5(ep_up):
        with CapCutAndMediaInvarianceGuard() as guard:
            v6_eval = evaluate_v6_timeline_invariants(ep_up)
            invariance = guard.verify()
        payload_locked: Dict[str, Any] = {
            "command": workflow,
            "episode_id": ep_up,
            "generated_at": utc_now_iso(),
            "elapsed_sec": round(time.perf_counter() - t0, 3),
            "locked_reference_protected": True,
            "zero_files_written": True,
            "warm_audio_reused": True,
            "rebuilt_timeline": False,
            "stopped_at_prerender_draft": True,
            "full_nvenc_renders_executed": 0,
            "v6_evaluation": v6_eval,
            "invariance": invariance,
            "steps": [],
            "review_surfaces": {
                "prerender_draft_html": str(kiem_dinh / f"{ep_up}_PreRender_Draft_Player.html"),
                "witness_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_Witness_Cutaway_Proof.jpg"),
                "storyboard_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_3Stage_Storyboard_Proof.jpg"),
                "studio_live_url": f"http://localhost:3000/ForensicFiles-{ep_up}",
                "approval_token": v6_eval.get("metrics", {}).get("approval_token"),
            },
        }
        return (0 if v6_eval.get("all_v6_checks_passed", False) else 1), payload_locked

    # Curated gold-edit V6.5 promotion for `S13E01`: preserve the curated overlay slots & assets untouched,
    # while normalizing `case_dossier.json`, scrubbing `txt-01-title` / show-brand / broadcast-title leaks,
    # generating dynamic OpenStreetMap Loves Park (`42.3408, -89.0187`, `IL-251 / ROCK RIVER CORRIDOR`) vector maps,
    # refreshing 48-bin PCM_24 waveforms, running Audience Gate, and rebuilding Pre-Render Draft + fresh approval_token!
    if ep_up == "S13E01" and os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1":
        with CapCutAndMediaInvarianceGuard() as guard:
            st1_s13 = _run_python_step(
                "stage1_dossier",
                dossier_cli,
                ["--episode", ep_up, "--build", "--audit"],
                quiet=quiet,
            )
            steps.append(st1_s13)
            if st1_s13["exit_code"] != 0:
                return 1, {"episode_id": ep_up, "failed_stage": "stage1_dossier", "steps": steps}

            if not (ho_so / "youtube_packaging.json").is_file() and yt_pkg_cli.is_file():
                steps.append(_run_python_step("stage2_youtube_packaging", yt_pkg_cli, ["--episode", ep_up], quiet=quiet))

            import importlib.util as _il_s13

            _v62_s13_p = PKG_ROOT / "core" / "services" / "forensic_visual_highlights_v62.py"
            _sp_s13 = _il_s13.spec_from_file_location("_s13e01_v62_refresh", str(_v62_s13_p))
            if _sp_s13 and _sp_s13.loader and tl_fp.is_file():
                _mod_s13 = _il_s13.module_from_spec(_sp_s13)
                sys.modules["_s13e01_v62_refresh"] = _mod_s13
                _sp_s13.loader.exec_module(_mod_s13)
                tl_s13 = json.loads(tl_fp.read_text(encoding="utf-8"))
                dos_s13 = _safe_load_json(ho_so / "case_dossier.json")
                wav_s13 = kiem_dinh / "audio_mastered_isolated_vocals.wav"
                tl_s13, v62_s13_sum = _mod_s13.apply_v62_visual_highlights(
                    ep_up,
                    tl_s13,
                    dossier=dos_s13 if isinstance(dos_s13, dict) else None,
                    wav_path=wav_s13 if wav_s13.is_file() else None,
                    repo_root=PKG_ROOT,
                )
                try:
                    _pacer_s13 = load_root_service_module("narrative_tension_pacer")
                    _pacer_s13.sanitize_onscreen_timeline_anonymity(
                        tl_s13,
                        episode_id=ep_up,
                        dossier=dos_s13 if isinstance(dos_s13, dict) else None,
                        repo_root=PKG_ROOT,
                    )
                    if isinstance(tl_s13.get("title"), str):
                        tl_s13["title"] = _pacer_s13.sanitize_onscreen_string(
                            tl_s13["title"],
                            ep_up,
                            fallback="The Maryann Clibbery Investigation — Loves Park, Illinois",
                        )
                except Exception:
                    pass
                if wav_s13.is_file():
                    _mod_s13.refresh_v62_waveform_bins_in_memory(tl_s13, wav_s13)
                atomic_write_json(tl_fp, tl_s13, write_sha256=False)
                om_s13 = ho_so / "overlay_manifest.json"
                if om_s13.is_file():
                    om_obj = _safe_load_json(om_s13)
                    om_slots = om_obj.get("slots") if isinstance(om_obj, dict) else om_obj
                    if isinstance(om_slots, list):
                        hi_map = {
                            int(o.get("slot", -999)): o.get("documentHighlights")
                            for o in (tl_s13.get("overlays") or [])
                            if isinstance(o, dict) and o.get("documentHighlights")
                        }
                        for om_it in om_slots:
                            if isinstance(om_it, dict):
                                s_n = int(om_it.get("slot", om_it.get("slot_id", -998)))
                                if s_n in hi_map:
                                    om_it["document_highlights"] = hi_map[s_n]
                                else:
                                    om_it.pop("document_highlights", None)
                        atomic_write_json(om_s13, om_obj, write_sha256=True)
                from scripts.compile_remotion_timeline import sync_registered_timelines_manifest, validate_timeline_json

                if not validate_timeline_json(tl_fp, REMOTION_ROOT):
                    return 1, {"episode_id": ep_up, "failed_stage": "s13e01_v62_zod_validation"}
                sync_registered_timelines_manifest(REMOTION_ROOT)
                steps.append(
                    {
                        "stage": "s13e01_curated_v65_highlights_and_anonymity_refresh",
                        "exit_code": 0,
                        "summary": v62_s13_sum,
                    }
                )

            aud_out_s13 = kiem_dinh / "audience_13_audit_report.json"
            for sub_nm_s13, sub_ag_s13 in (
                ("stage7_audit_audience", ["audit-audience-13", "--episode", ep_up, "--output", str(aud_out_s13)]),
                ("stage8_prerender_draft", ["build-prerender-draft", "--episode-id", ep_up]),
            ):
                st_s13 = _run_python_step(sub_nm_s13, remotion_cli, sub_ag_s13, quiet=quiet)
                steps.append(st_s13)
                if st_s13["exit_code"] != 0:
                    return 1, {"episode_id": ep_up, "failed_stage": sub_nm_s13, "steps": steps}

            v6_eval = evaluate_v6_timeline_invariants(ep_up)
            invariance = guard.verify()
            report_fp_s13 = output_report or (kiem_dinh / "brain_pipeline_run_report.json")
            report_fp_s13.parent.mkdir(parents=True, exist_ok=True)
            payload_s13: Dict[str, Any] = {
                "command": workflow,
                "episode_id": ep_up,
                "generated_at": utc_now_iso(),
                "elapsed_sec": round(time.perf_counter() - t0, 3),
                "curated_slots_protected": True,
                "warm_audio_reused": True,
                "rebuilt_timeline": False,
                "stopped_at_prerender_draft": True,
                "full_nvenc_renders_executed": 0,
                "v6_evaluation": v6_eval,
                "invariance": invariance,
                "steps": steps,
                "review_surfaces": {
                    "prerender_draft_html": str(kiem_dinh / f"{ep_up}_PreRender_Draft_Player.html"),
                    "witness_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_Witness_Cutaway_Proof.jpg"),
                    "storyboard_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_3Stage_Storyboard_Proof.jpg"),
                    "studio_live_url": f"http://localhost:3000/ForensicFiles-{ep_up}",
                    "approval_token": v6_eval.get("metrics", {}).get("approval_token"),
                },
            }
            payload_s13["report_sha256"] = atomic_write_json(report_fp_s13, payload_s13, write_sha256=True)
            payload_s13["report_path"] = str(report_fp_s13)
            return (0 if v6_eval.get("all_v6_checks_passed", False) else 1), payload_s13

    warm_audio_ok, warm_audio_meta = can_reuse_warm_v6_audio(ep_up)
    use_warm_audio = bool((not force_remaster_audio) and warm_audio_ok)
    force_rebuild_timeline = bool(refresh_ai or rebuild_timeline or workflow == "upgrade-existing")
    hyg_mf_pre = ho_so / "v6_visual_hygiene_manifest.json"
    pre_hyg_ver_fast = int((_safe_load_json(hyg_mf_pre) or {}).get("version") or 0)
    pre_v6_fast = evaluate_v6_timeline_invariants(ep_up) if tl_fp.is_file() else {}
    pre_v6_overlays_clean = bool((pre_v6_fast.get("checks") or {}).get("v6_02_zero_tang4_stock_repeats", False))
    fast_v62_refresh_only = bool(
        workflow == "upgrade-v6"
        and tl_fp.is_file()
        and pre_hyg_ver_fast >= 2
        and pre_v6_overlays_clean
        and bool(pre_v6_fast.get("all_v6_checks_passed", False))
        and use_warm_audio
        and not refresh_ai
        and not rebuild_timeline
    )
    step_env: Dict[str, str] = {
        "FORENSIC_DISABLE_AUTO_DOWNLOAD": "0" if auto_download_source else "1",
        "FORENSIC_DISABLE_STORYBLOCKS_TOPUP": "0" if auto_storyblocks_topup else "1",
        "FORENSIC_MAX_STORYBLOCKS_TOPUP": str(max(0, int(max_storyblocks_topup))),
        "FORENSIC_EPISODE_LOCK_HELD_BY_PARENT": "1",
    }

    with _GUARDS.episode_mutation_lock(ep_up, f"brain_{workflow}:{ep_up}"), CapCutAndMediaInvarianceGuard() as guard:
        for sub in (
            "nan_nhan",
            "hung_thu",
            "boi_canh",
            "chung_cu_phap_y",
            "nhan_chung_dieu_tra",
            "cold_open",
            "case_motion_broll",
            "ho_so_tai_lieu",
            "thanh_pham_kiem_dinh",
            "video_xuat",
            "audio",
        ):
            (ep_dir / sub).mkdir(parents=True, exist_ok=True)

        # Stage 0A: Closed-Loop Raw Broadcast Episode Auto-Acquisition (Archive.org HTTP 206 / aria2c -> yt-dlp fallback)
        if (not fast_v62_refresh_only) and from_stage <= 3 and ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up):
            t_acq = time.perf_counter()
            try:
                import importlib.util as _il_s0a

                _acq0_fp = PKG_ROOT / "core" / "services" / "closed_loop_acquirer.py"
                if _acq0_fp.is_file():
                    _acq0_sp = _il_s0a.spec_from_file_location("_ff_brain_acquirer", str(_acq0_fp))
                    if _acq0_sp and _acq0_sp.loader:
                        _acq0_mod = _il_s0a.module_from_spec(_acq0_sp)
                        sys.modules["_ff_brain_acquirer"] = _acq0_mod
                        _acq0_sp.loader.exec_module(_acq0_mod)
                        # Only require raw download if TrackV1_Synced.mp4 is missing or refresh requested
                        v1_existing_fp = ep_dir / "video_xuat" / f"Forensic_Files_{ep_up}_TrackV1_Synced.mp4"
                        if not v1_existing_fp.is_file() or bool(refresh_ai):
                            acq_meta = _acq0_mod.ensure_raw_episode_downloaded(
                                ep_up,
                                auto_download=bool(auto_download_source),
                            )
                            steps.append(
                                {
                                    "step": "stage0a_closed_loop_source_acquire",
                                    "exit_code": 0,
                                    "elapsed_sec": round(time.perf_counter() - t_acq, 3),
                                    "status": acq_meta.get("status"),
                                    "tier_used": acq_meta.get("tier_used") or acq_meta.get("planned_tier"),
                                    "downloaded_now": acq_meta.get("downloaded_now", False),
                                    "mp4_path": acq_meta.get("mp4_path"),
                                }
                            )
            except Exception as exc_acq0:
                steps.append(
                    {
                        "step": "stage0a_closed_loop_source_acquire",
                        "exit_code": 1,
                        "elapsed_sec": round(time.perf_counter() - t_acq, 3),
                        "stderr_tail": str(exc_acq0),
                    }
                )
                return 1, {"episode_id": ep_up, "failed_stage": "stage0a_closed_loop_source_acquire", "steps": steps}

        # Stage 0: Autonomous V6 Bootstrap + Visual Hygiene & Authentic Broadcast Harvester (`version == 2`)
        if (not fast_v62_refresh_only) and from_stage <= 3 and ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up):
            t_b0 = time.perf_counter()
            try:
                import importlib.util

                hyg_mf_fp = ho_so / "v6_visual_hygiene_manifest.json"
                pre_hyg_ver = int((_safe_load_json(hyg_mf_fp) or {}).get("version") or 0)
                pre_v6 = evaluate_v6_timeline_invariants(ep_up)
                pre_v6_clean = bool(pre_v6.get("checks", {}).get("v6_02_zero_tang4_stock_repeats", False))

                _b_fp = PKG_ROOT / "core" / "services" / "episode_v6_bootstrap.py"
                _b_spec = importlib.util.spec_from_file_location("episode_v6_bootstrap", _b_fp)
                assert _b_spec is not None and _b_spec.loader is not None
                _b_mod = importlib.util.module_from_spec(_b_spec)
                _b_spec.loader.exec_module(_b_mod)

                b0_meta = _b_mod.bootstrap_episode_for_v6(
                    ep_up,
                    force_rebuild=bool(refresh_ai),
                    skip_audio_remaster=bool(use_warm_audio or skip_audio_remaster or not remaster_audio),
                )
                post_hyg_ver = int((_safe_load_json(hyg_mf_fp) or {}).get("version") or 0)
                from core.services.scene_boundary_detector import verify_clip_is_clean_single_shot

                has_dissolve_or_cut_motion = any(
                    not verify_clip_is_clean_single_shot(mp4_c).get("is_single_shot", False)
                    for m_sub_c in ("cold_open", "case_motion_broll")
                    for mp4_c in sorted((ep_dir / m_sub_c).glob("*.mp4"))
                    if not mp4_c.name.startswith("_")
                )
                if (post_hyg_ver < 2 or has_dissolve_or_cut_motion) and hasattr(_b_mod, "sanitize_and_harvest_episode_visuals"):
                    if has_dissolve_or_cut_motion:
                        hyg_mf_fp.unlink(missing_ok=True)
                        (ho_so / "v6_visual_hygiene_manifest.json.sha256").unlink(missing_ok=True)
                    hyg_extra = _b_mod.sanitize_and_harvest_episode_visuals(
                        ep_up,
                        force_reharvest=bool(refresh_ai),
                    )
                    b0_meta["visual_hygiene"] = hyg_extra

                hyg_info = b0_meta.get("visual_hygiene") or {}
                b4_info = b0_meta.get("stage_b4_v6_base_timeline") or {}
                if (
                    pre_hyg_ver < 2
                    or not pre_v6_clean
                    or not bool(pre_v6.get("all_v6_checks_passed", False))
                    or not hyg_info.get("reused_hygiene_manifest", True)
                    or b4_info.get("synthesized", False)
                ):
                    force_rebuild_timeline = True

                steps.append(
                    {
                        "step": "stage0_v6_autonomous_bootstrap",
                        "exit_code": 0,
                        "elapsed_sec": round(time.perf_counter() - t_b0, 3),
                        "warm_audio_reused": use_warm_audio,
                        "force_rebuild_timeline": force_rebuild_timeline,
                        "visual_hygiene": {
                            "version": hyg_info.get("version"),
                            "reused_hygiene_manifest": hyg_info.get("reused_hygiene_manifest"),
                            "counts": hyg_info.get("counts"),
                        },
                        "summary": b4_info,
                    }
                )
            except Exception as exc_b0:
                steps.append(
                    {
                        "step": "stage0_v6_autonomous_bootstrap",
                        "exit_code": 1,
                        "elapsed_sec": round(time.perf_counter() - t_b0, 3),
                        "stderr_tail": str(exc_b0),
                    }
                )
                return 1, {"episode_id": ep_up, "failed_stage": "stage0_v6_autonomous_bootstrap", "steps": steps}

        # Stage 1: Dossier
        if from_stage <= 1:
            dossier_fp = ho_so / "case_dossier.json"
            need_dossier_build = not dossier_fp.is_file() or not (ho_so / "case_dossier.json.sha256").is_file()
            if not need_dossier_build and ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up):
                if workflow in ("produce", "upgrade-v6", "upgrade-existing"):
                    need_dossier_build = True
                else:
                    try:
                        d_raw = dossier_fp.read_text(encoding="utf-8")
                        d_low = d_raw.lower()
                        d_obj = json.loads(d_raw)
                        cn_str = str((d_obj or {}).get("case_name") or "") if isinstance(d_obj, dict) else ""
                        if (
                            any(
                                tok in d_low
                                for tok in (
                                    "case victim",
                                    "unknown victim",
                                    "unknown suspect",
                                    "generic suspect",
                                    "primary defendant",
                                    "- full episode",
                                    "surviving victims",
                                    "multiple victims",
                                    "unidentified victim",
                                )
                            )
                            or bool(re.search(r"(?i)\bs\d{1,2}\s*[-·._]?\s*e\d{1,2}\b", cn_str))
                        ):
                            need_dossier_build = True
                    except Exception:
                        need_dossier_build = True
            d_args = ["--episode", ep_up, "--build", "--audit"] if need_dossier_build else ["--episode", ep_up, "--audit"]
            st1 = _run_python_step("stage1_dossier", dossier_cli, d_args, quiet=quiet)
            steps.append(st1)
            if st1["exit_code"] != 0:
                return 1, {"episode_id": ep_up, "failed_stage": "stage1_dossier", "steps": steps}

        # Stage 2: Portraits, Case Photos, Science Exhibits & YouTube Packaging (Fail-Fast — 0 swallowed exit codes!)
        if (not fast_v62_refresh_only) and from_stage <= 2:
            thumb_fp = kiem_dinh / f"{ep_low}_youtube_thumbnail_1280x720.jpg"
            if workflow == "produce":
                stage2_plan: List[Tuple[str, Path, List[str]]] = [
                    ("stage2_portrait_audit", portrait_hunt_cli, ["--episode", ep_up, "--audit"]),
                    (
                        "stage2_portrait_enhancer",
                        portrait_enh_cli,
                        ["--episode", ep_up, "--audit"]
                        if thumb_fp.is_file()
                        else ["--episode", ep_up, "--strip-watermark", "--build-thumbnail", "--audit"],
                    ),
                    ("stage2_case_photos", photo_harv_cli, ["--episode", ep_up, "--audit", "--contact-sheet"]),
                    ("stage2_science_exhibits", sci_res_cli, ["--episode", ep_up, "--audit"]),
                ]
                for st2_name, st2_cli, st2_args in stage2_plan:
                    st2_res = _run_python_step(st2_name, st2_cli, st2_args, quiet=quiet)
                    steps.append(st2_res)
                    if st2_res["exit_code"] != 0:
                        return 1, {"episode_id": ep_up, "failed_stage": st2_name, "steps": steps}
            elif not thumb_fp.is_file() and portrait_enh_cli.is_file():
                st2_enh = _run_python_step(
                    "stage2_portrait_enhancer",
                    portrait_enh_cli,
                    ["--episode", ep_up, "--strip-watermark", "--build-thumbnail", "--audit"],
                    quiet=quiet,
                )
                steps.append(st2_enh)
                if st2_enh["exit_code"] != 0:
                    return 1, {"episode_id": ep_up, "failed_stage": "stage2_portrait_enhancer", "steps": steps}
            if not (ho_so / "youtube_packaging.json").is_file() and yt_pkg_cli.is_file():
                st2_yt = _run_python_step("stage2_youtube_packaging", yt_pkg_cli, ["--episode", ep_up], quiet=quiet)
                steps.append(st2_yt)
                if st2_yt["exit_code"] != 0:
                    return 1, {"episode_id": ep_up, "failed_stage": "stage2_youtube_packaging", "steps": steps}

        # Stage 3: Single-Shot Scan, Initial Remotion Timeline Bootstrap (if absent) & H.264 Conformance
        if (not fast_v62_refresh_only) and from_stage <= 3:
            st3_scan = _run_python_step(
                "stage3_single_shot_scan",
                remotion_cli,
                [
                    "scan-single-shots",
                    "--episode",
                    ep_up,
                    "--output",
                    str(kiem_dinh / "single_shot_scan.json"),
                ],
                quiet=quiet,
            )
            steps.append(st3_scan)
            if st3_scan["exit_code"] != 0:
                return 1, {"episode_id": ep_up, "failed_stage": "stage3_single_shot_scan", "steps": steps}
            if not tl_fp.is_file():
                st_boot = _run_python_step(
                    "stage3_bootstrap_remotion_timeline",
                    compile_tl_cli,
                    ["--episode", ep_up, "--output", str(tl_fp)],
                    quiet=quiet,
                )
                steps.append(st_boot)
                if st_boot["exit_code"] != 0 and not tl_fp.is_file():
                    return 1, {"episode_id": ep_up, "failed_stage": "stage3_bootstrap_remotion_timeline", "steps": steps}
            if conform_cli.is_file():
                st_conf = _run_python_step("stage3_conform_browser_h264", conform_cli, ["--episode", ep_up], quiet=quiet)
                steps.append(st_conf)
                if st_conf["exit_code"] != 0:
                    return 1, {"episode_id": ep_up, "failed_stage": "stage3_conform_browser_h264", "steps": steps}

        # Pre-Stage-5 clean layer & grounding cache refresh on non-frozen episodes (`0` stale `v62-*` / `txt_*` / `ZULLO` leaks)
        if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up):
            sanitize_stats = _sanitize_nonfrozen_v6_layers_and_grounding_cache(ep_up, tl_fp, ho_so)
            steps.append({"step": "pre_stage5_v62_layer_and_cache_hygiene", "exit_code": 0, **sanitize_stats})

        # Stage 4 (GPU V6 Visual Grounding + Depth-Anything-V2 + OpenCLIP Top-6 + Chromatic Continuity)
        # Note: `run-full-pipeline` below ALREADY executes `build_visual_ai_enhancements.py --apply-to-timeline`
        # (with `--refresh-grounding` when `refresh_ai=True`) in exact post-prosody/post-tension order;
        # only pre-run here when NOT using `run_converged_pipeline`.
        run_converged_pipeline = bool(remaster_audio or use_warm_audio or skip_audio_remaster)
        need_visual_v6 = (not run_converged_pipeline) and (
            refresh_ai
            or not (ho_so / "openclip_slot_alternatives.json").is_file()
            or _count_clean_media(ho_so / "depth_maps", (".png",)) == 0
        )
        if need_visual_v6 and visual_ai_cli.is_file() and from_stage <= 4:
            vis_args = ["--episode", ep_up, "--apply-to-timeline"]
            if not auto_storyblocks_topup:
                vis_args.append("--no-storyblocks-topup")
            else:
                vis_args.extend(["--max-storyblocks-topup", str(max_storyblocks_topup)])
            if refresh_ai:
                vis_args.extend(["--force-rebuild-depth", "--refresh-dino"])
            st_vis = _run_python_step(
                "stage4_v6_visual_ai_grounding",
                visual_ai_cli,
                vis_args,
                quiet=quiet,
                extra_env=step_env,
            )
            steps.append(st_vis)
            if st_vis["exit_code"] != 0:
                return 1, {"episode_id": ep_up, "failed_stage": "stage4_v6_visual_ai_grounding", "steps": steps}

        # Stages 4..8 Converged V6 Execution (`run-full-pipeline` NEVER passes `--render`!)
        aud_out = kiem_dinh / "audience_13_audit_report.json"
        if run_converged_pipeline:
            full_args = ["run-full-pipeline", "--episode", ep_up, "--mode", audio_mode, "--output", str(aud_out)]
            if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up):
                full_args.append("--rebuild-text-layers")
            if use_warm_audio or skip_audio_remaster or not remaster_audio:
                full_args.append("--skip-audio-remaster")
            if force_rebuild_timeline:
                full_args.append("--rebuild-timeline")
            if refresh_ai:
                full_args.append("--refresh-grounding")
            st_full = _run_python_step(
                "stages4_to_8_v6_full_pipeline",
                remotion_cli,
                full_args,
                quiet=quiet,
                extra_env=step_env,
            )
            steps.append(st_full)
            if st_full["exit_code"] != 0:
                return 1, {"episode_id": ep_up, "failed_stage": "stages4_to_8_v6_full_pipeline", "steps": steps}
        else:
            b_tl_args = ["build-v5-timeline", "--episode", ep_up, "--output", str(tl_fp)]
            if ep_up != "S13E01" and not _is_s14e05_locked_v5(ep_up):
                b_tl_args.append("--rebuild-text-layers")
            if force_rebuild_timeline:
                b_tl_args.append("--rebuild-timeline")
            if refresh_ai:
                b_tl_args.append("--refresh-grounding")
            st_btl = _run_python_step("stage5_build_timeline", remotion_cli, b_tl_args, quiet=quiet)
            steps.append(st_btl)
            if st_btl["exit_code"] != 0:
                return 1, {"episode_id": ep_up, "failed_stage": "stage5_build_timeline", "steps": steps}

            wav_existing = kiem_dinh / "audio_mastered_isolated_vocals.wav"
            if not _is_s14e05_locked_v5(ep_up) and wav_existing.is_file() and tl_fp.is_file():
                from scripts.compile_remotion_timeline import sync_registered_timelines_manifest, validate_timeline_json
                import importlib.util as _il_nr

                _v62_nr_p = PKG_ROOT / "core" / "services" / "forensic_visual_highlights_v62.py"
                _sp_nr = _il_nr.spec_from_file_location("_nr_v62_mod", str(_v62_nr_p))
                if _sp_nr and _sp_nr.loader:
                    _mod_nr = _il_nr.module_from_spec(_sp_nr)
                    sys.modules["_nr_v62_mod"] = _mod_nr
                    _sp_nr.loader.exec_module(_mod_nr)
                    if _mod_nr.refresh_v62_waveform_bins_from_wav(tl_fp, wav_existing) > 0:
                        if not validate_timeline_json(tl_fp, REMOTION_ROOT):
                            return 1, {"episode_id": ep_up, "failed_stage": "stage5_wav_refresh_zod", "steps": steps}
                        sync_registered_timelines_manifest(REMOTION_ROOT)

            for sub_name, sub_args in (
                ("stage7_audit_audience", ["audit-audience-13", "--episode", ep_up, "--output", str(aud_out)]),
                ("stage8_prerender_draft", ["build-prerender-draft", "--episode-id", ep_up]),
            ):
                st_s = _run_python_step(sub_name, remotion_cli, sub_args, quiet=quiet)
                steps.append(st_s)
                if st_s["exit_code"] != 0:
                    return 1, {"episode_id": ep_up, "failed_stage": sub_name, "steps": steps}

        v6_eval = evaluate_v6_timeline_invariants(ep_up)
        invariance = guard.verify()
        report_fp = output_report or (kiem_dinh / "brain_pipeline_run_report.json")
        report_fp.parent.mkdir(parents=True, exist_ok=True)
        payload: Dict[str, Any] = {
            "command": workflow,
            "episode_id": ep_up,
            "generated_at": utc_now_iso(),
            "elapsed_sec": round(time.perf_counter() - t0, 3),
            "warm_audio_reused": use_warm_audio,
            "warm_audio_meta": warm_audio_meta,
            "rebuilt_timeline": force_rebuild_timeline,
            "stopped_at_prerender_draft": True,
            "full_nvenc_renders_executed": 0,
            "v6_evaluation": v6_eval,
            "invariance": invariance,
            "steps": steps,
            "review_surfaces": {
                "prerender_draft_html": str(kiem_dinh / f"{ep_up}_PreRender_Draft_Player.html"),
                "witness_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_Witness_Cutaway_Proof.jpg"),
                "storyboard_proof_jpg": str(kiem_dinh / f"{ep_up}_PreRender_3Stage_Storyboard_Proof.jpg"),
                "studio_live_url": f"http://localhost:3000/ForensicFiles-{ep_up}",
                "approval_token": v6_eval.get("metrics", {}).get("approval_token"),
            },
        }
        payload["report_sha256"] = atomic_write_json(report_fp, payload, write_sha256=True)
        payload["report_path"] = str(report_fp)
        return 0 if v6_eval.get("all_v6_checks_passed", False) else 1, payload


def cmd_produce(args: argparse.Namespace) -> int:
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    rc, payload = _execute_episode_brain_pipeline(
        args.episode,
        workflow="produce",
        from_stage=int(getattr(args, "from_stage", 1)),
        refresh_ai=bool(getattr(args, "refresh_ai", False)),
        remaster_audio=True,
        skip_audio_remaster=bool(getattr(args, "skip_audio_remaster", False)),
        force_remaster_audio=bool(getattr(args, "force_remaster_audio", False)),
        audio_mode=str(getattr(args, "mode", "suno_4act")),
        auto_download_source=bool(getattr(args, "auto_download", True)),
        auto_storyblocks_topup=bool(getattr(args, "storyblocks_topup", True)),
        max_storyblocks_topup=int(getattr(args, "max_storyblocks_topup", 6)),
        quiet=bool(getattr(args, "json", False)),
        output_report=Path(args.output).resolve() if getattr(args, "output", None) else None,
    )
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        tok = payload.get("review_surfaces", {}).get("approval_token")
        print(f"[Brain Produce {'PASS' if rc == 0 else 'FAIL'}] {payload.get('episode_id')} | Token={tok} | Stopped cleanly at Pre-Render Draft.")
    return rc


def _run_upgrade_workflow(args: argparse.Namespace, *, workflow_name: str) -> int:
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    ep_up = normalize_episode_id(args.episode)
    rc, payload = _execute_episode_brain_pipeline(
        ep_up,
        workflow=workflow_name,
        from_stage=1,
        refresh_ai=bool(getattr(args, "refresh_ai", False)),
        rebuild_timeline=bool(getattr(args, "rebuild_timeline", False)),
        remaster_audio=bool(getattr(args, "remaster_audio", True)),
        skip_audio_remaster=bool(getattr(args, "skip_audio_remaster", False)),
        force_remaster_audio=bool(getattr(args, "force_remaster_audio", False)),
        audio_mode=str(getattr(args, "mode", "suno_4act")),
        auto_download_source=bool(getattr(args, "auto_download", True)),
        auto_storyblocks_topup=bool(getattr(args, "storyblocks_topup", True)),
        max_storyblocks_topup=int(getattr(args, "max_storyblocks_topup", 6)),
        quiet=bool(getattr(args, "json", False)),
        output_report=Path(args.output).resolve() if getattr(args, "output", None) else None,
    )
    if rc == 0 and not _is_s14e05_locked_v5(ep_up):
        au_ns = argparse.Namespace(
            episode=ep_up,
            strict_v6=True,
            skip_subprocess=False,
            ensure_clean_token=True,
            output=None,
            json=True,
            silent=True,
        )
        au_rc = cmd_audit(au_ns)
        v6_post = evaluate_v6_timeline_invariants(ep_up)
        payload["v6_evaluation"] = v6_post
        payload["strict_v6_audit_passed"] = (au_rc == 0)
        if isinstance(payload.get("review_surfaces"), dict):
            payload["review_surfaces"]["approval_token"] = v6_post.get("metrics", {}).get("approval_token")
        if au_rc != 0:
            rc = au_rc

    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        tok = payload.get("review_surfaces", {}).get("approval_token")
        print(f"[Brain V6 Upgrade {'PASS' if rc == 0 else 'FAIL'}] {payload.get('episode_id')} | Token={tok} | Stopped cleanly at Pre-Render Draft.")
    return rc


def cmd_upgrade_existing(args: argparse.Namespace) -> int:
    return _run_upgrade_workflow(args, workflow_name="upgrade-existing")


def cmd_upgrade_v6(args: argparse.Namespace) -> int:
    return _run_upgrade_workflow(args, workflow_name="upgrade-v6")


def cmd_batch_draft(args: argparse.Namespace) -> int:
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    targets = expand_episode_targets(getattr(args, "episodes", None), getattr(args, "range", None))
    if not targets:
        raise ValueError("batch-draft requires --episodes S13E02,S13E03 or --range S13E02..S13E05.")

    dl_map = build_raw_downloads_index()
    dry_run = bool(getattr(args, "dry_run", False))
    wf_pref = str(getattr(args, "workflow", "auto"))

    if dry_run:
        with CapCutAndMediaInvarianceGuard() as guard:
            plan = []
            for ep in targets:
                info = inspect_episode_readiness(ep, downloads_map=dl_map)
                warm_ok, _ = can_reuse_warm_v6_audio(ep)
                chosen_wf = (
                    "upgrade-existing"
                    if wf_pref == "auto" and info["sources"]["episode_dir_exists"]
                    else ("produce" if wf_pref == "auto" else wf_pref)
                )
                plan.append(
                    {
                        "episode_id": ep,
                        "current_lifecycle_state": info["lifecycle_state"],
                        "selected_workflow": chosen_wf,
                        "broadcast_era": info["broadcast_framing"]["era"],
                        "warm_audio_ready": warm_ok,
                        "will_execute_nvenc_render": False,
                    }
                )
            inv = guard.verify()
        payload = {
            "command": "batch-draft",
            "dry_run": True,
            "generated_at": utc_now_iso(),
            "target_count": len(targets),
            "targets": targets,
            "plan": plan,
            "invariance": inv,
        }
        if getattr(args, "json", False):
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"[Brain Batch-Draft Dry-Run] {len(targets)} episodes planned: {targets}")
        return 0

    results: List[Dict[str, Any]] = []
    failures = 0
    for ep in targets:
        info = inspect_episode_readiness(ep, downloads_map=dl_map)
        chosen_wf = (
            "upgrade-existing"
            if wf_pref == "auto" and info["sources"]["episode_dir_exists"]
            else ("produce" if wf_pref == "auto" else wf_pref)
        )
        rc, ep_res = _execute_episode_brain_pipeline(
            ep,
            workflow=chosen_wf,
            from_stage=1,
            refresh_ai=bool(getattr(args, "refresh_ai", False)),
            remaster_audio=True,
            skip_audio_remaster=bool(getattr(args, "skip_audio_remaster", False)),
            force_remaster_audio=bool(getattr(args, "force_remaster_audio", False)),
            audio_mode=str(getattr(args, "mode", "suno_4act")),
            auto_download_source=bool(getattr(args, "auto_download", True)),
            auto_storyblocks_topup=bool(getattr(args, "storyblocks_topup", True)),
            max_storyblocks_topup=int(getattr(args, "max_storyblocks_topup", 6)),
            quiet=bool(getattr(args, "json", False)),
        )
        audit_passed = (rc == 0)
        if rc == 0 and ep != "S14E05":
            au_ns_b = argparse.Namespace(
                episode=ep,
                strict_v6=True,
                skip_subprocess=False,
                ensure_clean_token=True,
                output=None,
                json=True,
                silent=True,
            )
            au_rc_b = cmd_audit(au_ns_b)
            if au_rc_b != 0:
                rc = au_rc_b
                audit_passed = False
            refreshed_b = inspect_episode_readiness(ep, downloads_map=dl_map)
            tok_b = (refreshed_b.get("v6_summary") or {}).get("approval_token")
        else:
            tok_b = ep_res.get("review_surfaces", {}).get("approval_token")
        results.append(
            {
                "episode_id": ep,
                "workflow": chosen_wf,
                "exit_code": rc,
                "strict_v6_audit_passed": audit_passed,
                "approval_token": tok_b,
                "prerender_draft_html": ep_res.get("review_surfaces", {}).get("prerender_draft_html"),
            }
        )
        if rc != 0:
            failures += 1
            if not getattr(args, "continue_on_error", False):
                break

    out_fp = (
        Path(args.output).resolve()
        if getattr(args, "output", None)
        else (PKG_ROOT / "episodes" / "_batch_reports" / "brain_batch_draft_summary.json")
    )
    out_fp.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "command": "batch-draft",
        "dry_run": False,
        "generated_at": utc_now_iso(),
        "target_count": len(targets),
        "completed_count": len(results) - failures,
        "failed_count": failures,
        "full_nvenc_renders_executed": 0,
        "results": results,
    }
    summary["report_sha256"] = atomic_write_json(out_fp, summary, write_sha256=True)
    summary["report_path"] = str(out_fp)

    if getattr(args, "json", False):
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"[Brain Batch-Draft] Completed {len(results) - failures}/{len(targets)} drafts | Report: {out_fp}")
    return 0 if failures == 0 else 1


def _render_warehouse_dashboard_html(progress: Dict[str, Any], out_html: Path) -> None:
    rows_html: List[str] = []
    for item in progress.get("episodes", []):
        ep = str(item.get("episode_id") or "")
        st = str(item.get("status") or "QUEUED")
        badge_bg = (
            "#15803d"
            if st in ("V6_DRAFT_READY", "V6_RENDERED_MASTER", "COMPLETED")
            else ("#b45309" if st == "IN_PROGRESS" else ("#b91c1c" if st == "FAILED" else "#334155"))
        )
        tok = str(item.get("approval_token") or "—")
        draft_p = str(item.get("prerender_draft_html") or "").replace("\\", "/")
        draft_link = f'<a href="file:///{draft_p}" target="_blank">Open Draft Player</a>' if draft_p and Path(draft_p).is_file() else "—"
        studio_url = f"http://localhost:3000/ForensicFiles-{ep}"
        studio_link = f'<a href="{studio_url}" target="_blank">Studio</a>' if st in ("V6_DRAFT_READY", "V6_RENDERED_MASTER", "COMPLETED") else "—"
        el = f"{float(item.get('elapsed_sec') or 0.0):.1f}s" if item.get("elapsed_sec") else "—"
        rows_html.append(
            f"<tr><td><b>{ep}</b></td><td>{item.get('cohort','')}</td>"
            f'<td><span style="background:{badge_bg};color:#fff;padding:2px 8px;border-radius:10px;font-size:12px">{st}</span></td>'
            f"<td><code>{tok}</code></td><td>{el}</td><td>{draft_link}</td><td>{studio_link}</td></tr>"
        )
    done_n = int(progress.get("completed_count", 0))
    tot_n = max(1, int(progress.get("total_target_count", 1)))
    pct = round(100.0 * done_n / tot_n, 1)
    cur_ep = progress.get("current_episode") or "IDLE"
    html = f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><meta http-equiv="refresh" content="20">
<title>Forensic Remotion V6 Warehouse Queue Dashboard</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;background:#0b1120;color:#e2e8f0;margin:24px}}
.card{{background:#111827;border:1px solid #1f2937;border-radius:12px;padding:18px 22px;margin-bottom:18px}}
.bar{{height:14px;background:#1e293b;border-radius:8px;overflow:hidden;margin-top:8px}}
.fill{{height:100%;width:{pct}%;background:linear-gradient(90deg,#0ea5e9,#22c55e)}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{padding:8px 10px;border-bottom:1px solid #1f2937;text-align:left}}
a{{color:#38bdf8;text-decoration:none}} code{{color:#fde047}}
</style></head><body>
<div class="card">
  <h2 style="margin:0 0 6px 0">Forensic Remotion V6 — Warehouse Autonomous Queue</h2>
  <div>Progress: <b>{done_n} / {progress.get('total_target_count', 0)}</b> ({pct}%) · Active GPU Worker: <b>{cur_ep}</b> · Failed: <b>{progress.get('failed_count', 0)}</b> · Updated: <code>{progress.get('updated_at','')}</code></div>
  <div class="bar"><div class="fill"></div></div>
</div>
<div class="card">
  <table><thead><tr><th>Episode</th><th>Cohort</th><th>Status</th><th>Approval Token</th><th>Elapsed</th><th>Pre-Render Draft</th><th>Remotion Studio</th></tr></thead>
  <tbody>{"".join(rows_html)}</tbody></table>
</div></body></html>"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out_html, html)


def _parse_season_filter_set(raw_seasons: Optional[str]) -> Optional[set]:
    if not raw_seasons:
        return None
    out = set()
    for tok in re.split(r"[,\s]+", str(raw_seasons).strip()):
        if not tok:
            continue
        m = re.match(r"^S?(\d{1,2})$", tok.strip(), re.IGNORECASE)
        if not m:
            raise ValueError(f"Invalid season token {tok!r} in --seasons (expected e.g. 'S05,S13' or '5,13').")
        s_num = int(m.group(1))
        if not (1 <= s_num <= 14):
            raise ValueError(f"Season number {s_num} out of range 1..14.")
        out.add(s_num)
    return out or None


def cmd_batch_warehouse(args: argparse.Namespace) -> int:
    """Sequential GPU-polite checkpoint-resumable queue across all unfinished warehouse (and opt-in catalog) episodes."""
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    dl_map = build_raw_downloads_index()
    include_catalog = bool(getattr(args, "include_catalog", False))
    season_filter = _parse_season_filter_set(getattr(args, "seasons", None))
    excl = {
        normalize_episode_id(tok)
        for tok in re.split(r"[,\s]+", str(getattr(args, "exclude", "S14E99,S99E09,S14E05") or ""))
        if tok.strip() and EPISODE_ID_RE.match(tok.strip())
    }
    ep_root = PKG_ROOT / "episodes"
    disc_ids = set(dl_map.keys())
    if ep_root.is_dir():
        for child in ep_root.iterdir():
            if child.is_dir() and EPISODE_ID_RE.match(child.name):
                disc_ids.add(normalize_episode_id(child.name))

    if include_catalog:
        cat_py = APP_ROOT / "core" / "catalog.py"
        if cat_py.is_file():
            cat_mod = sys.modules.get("_ff_warehouse_catalog")
            if cat_mod is None:
                cat_sp = importlib.util.spec_from_file_location("_ff_warehouse_catalog", str(cat_py))
                if cat_sp and cat_sp.loader:
                    cat_mod = importlib.util.module_from_spec(cat_sp)
                    sys.modules["_ff_warehouse_catalog"] = cat_mod
                    cat_sp.loader.exec_module(cat_mod)
            if cat_mod is not None:
                catalog = cat_mod.EpisodeCatalog()
                for s_idx in range(1, 15):
                    if season_filter is not None and s_idx not in season_filter:
                        continue
                    for item in catalog.get_episodes(season=s_idx):
                        code_raw = str(item.get("code") or item.get("id") or "").strip()
                        if EPISODE_ID_RE.match(code_raw):
                            disc_ids.add(normalize_episode_id(code_raw))

    if season_filter is not None:
        disc_ids = {
            ep_c
            for ep_c in disc_ids
            if EPISODE_ID_RE.match(ep_c) and int(EPISODE_ID_RE.match(ep_c).group(1)) in season_filter  # type: ignore[union-attr]
        }

    def _warehouse_priority_key(ep_code: str) -> Tuple[int, str]:
        if ep_code.startswith("S13E"):
            return (0, ep_code)
        if ep_code.startswith("S14E"):
            return (1, ep_code)
        if ep_code.startswith("S12E"):
            return (3, ep_code)
        return (2, ep_code)

    def _has_harvested_source(ep_code: str) -> bool:
        if ep_code in dl_map:
            return True
        ed = ep_root / ep_code
        if not ed.is_dir():
            return False
        if (ed / "video_xuat" / f"Forensic_Files_{ep_code}_TrackV1_Synced.mp4").is_file():
            return True
        return bool(list(ed.glob("*.mp4")))

    all_eps = [
        ep
        for ep in sorted(disc_ids, key=_warehouse_priority_key)
        if ep not in excl and (include_catalog or _has_harvested_source(ep))
    ]

    legacy_first: List[Tuple[str, Dict[str, Any]]] = []
    raw_second: List[Tuple[str, Dict[str, Any]]] = []
    catalog_third: List[Tuple[str, Dict[str, Any]]] = []
    for ep in all_eps:
        info = inspect_episode_readiness(ep, downloads_map=dl_map)
        if info["sources"]["episode_dir_exists"] and _has_harvested_source(ep):
            legacy_first.append((ep, info))
        elif _has_harvested_source(ep):
            raw_second.append((ep, info))
        elif include_catalog and (info["sources"].get("catalog_acquisition") or {}).get("auto_acquirable"):
            catalog_third.append((ep, info))
    ordered = legacy_first + raw_second + catalog_third

    batch_dir = PKG_ROOT / "episodes" / "_batch_reports"
    batch_dir.mkdir(parents=True, exist_ok=True)
    custom_out = getattr(args, "output", None)
    prog_fp = Path(custom_out).resolve() if custom_out else (batch_dir / "warehouse_v6_progress.json")
    dash_fp = prog_fp.with_suffix(".html") if custom_out else (batch_dir / "Warehouse_V6_Dashboard.html")

    entries_by_ep: Dict[str, Dict[str, Any]] = {}
    for ep, info in ordered:
        st = info["lifecycle_state"]
        kiem = PKG_ROOT / "episodes" / ep / "thanh_pham_kiem_dinh"
        has_local_src = _has_harvested_source(ep)
        cohort = (
            "LEGACY_EPISODE_FOLDER"
            if (info["sources"]["episode_dir_exists"] and has_local_src)
            else ("RAW_DOWNLOAD_ONLY" if has_local_src else "CATALOG_AUTO_DOWNLOADABLE")
        )
        entries_by_ep[ep] = {
            "episode_id": ep,
            "cohort": cohort,
            "workflow": "upgrade-existing" if cohort == "LEGACY_EPISODE_FOLDER" else "produce",
            "status": st if st in ("V6_DRAFT_READY", "V6_RENDERED_MASTER") else "QUEUED",
            "approval_token": (info.get("v6_summary") or {}).get("approval_token"),
            "prerender_draft_html": str(kiem / f"{ep}_PreRender_Draft_Player.html"),
            "elapsed_sec": None,
        }

    def _flush_progress(cur_ep: Optional[str]) -> Dict[str, Any]:
        ep_list = [entries_by_ep[ep] for ep, _ in ordered]
        done_c = sum(1 for x in ep_list if x["status"] in ("V6_DRAFT_READY", "V6_RENDERED_MASTER", "COMPLETED"))
        fail_c = sum(1 for x in ep_list if x["status"] == "FAILED")
        doc = {
            "command": "batch-warehouse",
            "include_catalog": include_catalog,
            "seasons_filter": sorted(season_filter) if season_filter else None,
            "updated_at": utc_now_iso(),
            "current_episode": cur_ep,
            "excluded_episodes": sorted(excl),
            "total_target_count": len(ep_list),
            "completed_count": done_c,
            "failed_count": fail_c,
            "remaining_count": max(0, len(ep_list) - done_c - fail_c),
            "full_nvenc_renders_executed": 0,
            "dashboard_html": str(dash_fp),
            "episodes": ep_list,
        }
        prog_fp.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(prog_fp, doc, write_sha256=True)
        _render_warehouse_dashboard_html(doc, dash_fp)
        return doc

    if getattr(args, "dry_run", False):
        doc = _flush_progress(None)
        if getattr(args, "json", False):
            print(json.dumps(doc, indent=2, ensure_ascii=False))
        else:
            print(
                f"[Warehouse V6 Dry-Run] Total={doc['total_target_count']} | "
                f"AlreadyReady={doc['completed_count']} | Queued={doc['remaining_count']} | "
                f"IncludeCatalog={include_catalog} | Dashboard={dash_fp}"
            )
        return 0

    limit_n = int(getattr(args, "limit", 0) or 0)
    processed_this_run = 0
    failures = 0

    for ep, _ in ordered:
        entry = entries_by_ep[ep]
        if getattr(args, "resume", True) and entry["status"] in ("V6_DRAFT_READY", "V6_RENDERED_MASTER"):
            continue
        if limit_n > 0 and processed_this_run >= limit_n:
            break

        entry["status"] = "IN_PROGRESS"
        entry["started_at"] = utc_now_iso()
        _flush_progress(ep)

        rc, ep_res = _execute_episode_brain_pipeline(
            ep,
            workflow=entry["workflow"],
            from_stage=1,
            refresh_ai=bool(getattr(args, "refresh_ai", False)),
            remaster_audio=True,
            skip_audio_remaster=bool(getattr(args, "skip_audio_remaster", False)),
            force_remaster_audio=bool(getattr(args, "force_remaster_audio", False)),
            audio_mode=str(getattr(args, "mode", "suno_4act")),
            auto_download_source=bool(getattr(args, "auto_download", True)),
            auto_storyblocks_topup=bool(getattr(args, "storyblocks_topup", True)),
            max_storyblocks_topup=int(getattr(args, "max_storyblocks_topup", 6)),
            quiet=bool(getattr(args, "json", False)),
        )
        processed_this_run += 1
        entry["elapsed_sec"] = ep_res.get("elapsed_sec")
        if rc == 0:
            # Verify strict V6 audit + mint fresh approval_token silently (preventing duplicate stdout JSON)
            au_ns = argparse.Namespace(
                episode=ep,
                strict_v6=True,
                skip_subprocess=False,
                ensure_clean_token=True,
                output=None,
                json=True,
                silent=True,
            )
            au_rc = cmd_audit(au_ns)
            refreshed = inspect_episode_readiness(ep, downloads_map=dl_map)
            entry["approval_token"] = (refreshed.get("v6_summary") or {}).get("approval_token")
            entry["status"] = "V6_DRAFT_READY" if au_rc == 0 else "FAILED"
            if au_rc != 0:
                failures += 1
                entry["error"] = "Post-build strict-v6 audit failed"
        else:
            failures += 1
            entry["status"] = "FAILED"
            entry["error"] = str(ep_res.get("failed_stage") or "pipeline_error")

        _flush_progress(None)
        if entry["status"] == "FAILED" and not getattr(args, "continue_on_error", True):
            break

    final_doc = _flush_progress(None)
    if getattr(args, "json", False):
        print(json.dumps(final_doc, indent=2, ensure_ascii=False))
    else:
        print(
            f"[Warehouse V6 Queue] Done={final_doc['completed_count']}/{final_doc['total_target_count']} | "
            f"Failed={final_doc['failed_count']} | Progress={prog_fp}"
        )
    return 0 if failures == 0 else 1


def cmd_render_approved(args: argparse.Namespace) -> int:
    """Explicit opt-in Stage 9 standalone NVENC render. Hard-blocks without a live matching `approval_token`."""
    set_below_normal_priority()
    ep_up = normalize_episode_id(args.episode)
    ep_low = ep_up.lower()
    token = (getattr(args, "approve_draft", None) or "").strip()

    if not re.fullmatch(r"[0-9a-f]{16}", token):
        err = {
            "command": "render-approved",
            "episode_id": ep_up,
            "blocked": True,
            "reason": "Missing or malformed 16-char hexadecimal --approve-draft token.",
        }
        if getattr(args, "json", False):
            print(json.dumps(err, indent=2, ensure_ascii=False))
        else:
            sys.stderr.write(f"[PRE-RENDER GATE BLOCKED] {err['reason']}\n")
        return 2

    manifest_fp = PKG_ROOT / "episodes" / ep_up / "thanh_pham_kiem_dinh" / "prerender_draft_manifest.json"
    tl_fp = REMOTION_ROOT / "public" / "timelines" / f"{ep_low}.json"
    audio_fp = PKG_ROOT / "episodes" / ep_up / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav"
    manifest = _safe_load_json(manifest_fp)
    if not isinstance(manifest, dict) or not tl_fp.is_file():
        err = {
            "command": "render-approved",
            "episode_id": ep_up,
            "blocked": True,
            "reason": f"Pre-Render Draft manifest or timeline missing for {ep_up}. Run produce/upgrade-existing first.",
        }
        if getattr(args, "json", False):
            print(json.dumps(err, indent=2, ensure_ascii=False))
        else:
            sys.stderr.write(f"[PRE-RENDER GATE BLOCKED] {err['reason']}\n")
        return 2

    from scripts.render_remotion_episode import verify_prerender_draft_gate

    try:
        verify_prerender_draft_gate(
            episode_id=ep_up,
            timeline_file=tl_fp,
            mastered_audio=audio_fp,
            approve_draft=token,
        )
    except PermissionError as exc_gate:
        live_sha = sha256_file(tl_fp)
        err = {
            "command": "render-approved",
            "episode_id": ep_up,
            "blocked": True,
            "reason": str(exc_gate),
            "expected_timeline_sha256": live_sha,
            "manifest_timeline_sha256": manifest.get("timeline_sha256"),
        }
        if getattr(args, "json", False):
            print(json.dumps(err, indent=2, ensure_ascii=False))
        else:
            sys.stderr.write(f"{exc_gate}\n")
        return 2

    use_turbo = bool(getattr(args, "turbo", False))
    req_conc = getattr(args, "concurrency", None)
    q_mode = getattr(args, "quality_mode", None)

    step_args = [
        "--episode-id",
        ep_up,
        "--force",
        "--approve-draft",
        token,
    ]
    if use_turbo:
        step_args.append("--turbo")
    if req_conc is not None:
        step_args.extend(["--concurrency", str(int(req_conc))])
    elif not use_turbo:
        step_args.extend(["--concurrency", "2"])
    if q_mode:
        step_args.extend(["--quality-mode", str(q_mode)])

    with CapCutAndMediaInvarianceGuard() as guard:
        render_cli = PKG_ROOT / "scripts" / "render_remotion_episode.py"
        step = _run_python_step(
            "stage9_render_approved_nvenc",
            render_cli,
            step_args,
            quiet=bool(getattr(args, "json", False)),
        )
        inv = guard.verify()

    ver_rep_fp = PKG_ROOT / "episodes" / ep_up / "thanh_pham_kiem_dinh" / "render_verification_report.json"
    ver_rep = _safe_load_json(ver_rep_fp) or {}
    ver_status = str(ver_rep.get("status") or "MISSING") if isinstance(ver_rep, dict) else "MISSING"
    failed_invs = [k for k, v in (ver_rep.get("invariants") or {}).items() if not v] if isinstance(ver_rep, dict) else []
    render_ok = step["exit_code"] == 0 and ver_status == "PASS"
    final_rc = 0 if render_ok else (int(step["exit_code"]) if step["exit_code"] != 0 else 1)

    out = {
        "command": "render-approved",
        "episode_id": ep_up,
        "blocked": False,
        "turbo": use_turbo,
        "quality_mode": q_mode or "cq18",
        "exit_code": final_rc,
        "verification_status": ver_status,
        "failed_invariants": failed_invs,
        "verification_report": str(ver_rep_fp),
        "invariance": inv,
        "step": step,
    }
    if getattr(args, "json", False):
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(
            f"[Brain Render-Approved {'PASS' if render_ok else 'FAIL'}] "
            f"{ep_up} | Verify={ver_status} | Turbo={use_turbo} | Mode={q_mode or 'cq18'} | Elapsed={step['elapsed_sec']}s"
        )
    return final_rc


def parse_approve_map(raw_map: str) -> List[Tuple[str, str]]:
    """
    Parses `--approve-map S13E01=e68e0cf36f947a49,S13E02=5932cb3caf204d70` into ordered `(EP, token)` pairs.
    NEVER auto-bypasses user approval: rejects empty maps, missing `=`, invalid episode IDs, or non-16-hex tokens.
    """
    cleaned = (raw_map or "").strip()
    if not cleaned:
        raise PermissionError("[PRE-RENDER GATE BLOCKED] --approve-map is empty; explicit EP=16_hex_token pairs are mandatory.")

    pairs: List[Tuple[str, str]] = []
    seen_eps: Dict[str, str] = {}
    for entry in re.split(r"[,;]+", cleaned):
        item = entry.strip()
        if not item:
            continue
        if "=" not in item:
            raise PermissionError(
                f"[PRE-RENDER GATE BLOCKED] Malformed --approve-map entry {item!r}; expected 'SxxExx=<16-hex-token>'."
            )
        raw_ep, raw_tok = item.split("=", 1)
        try:
            ep_up = normalize_episode_id(raw_ep)
        except ValueError as exc:
            raise PermissionError(f"[PRE-RENDER GATE BLOCKED] {exc}") from exc
        tok = raw_tok.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{16}", tok):
            raise PermissionError(
                f"[PRE-RENDER GATE BLOCKED] Invalid or malformed 16-char hexadecimal approval token {raw_tok!r} for {ep_up}."
            )
        if ep_up in seen_eps:
            if seen_eps[ep_up] != tok:
                raise PermissionError(
                    f"[PRE-RENDER GATE BLOCKED] Conflicting approval tokens supplied for {ep_up} in --approve-map."
                )
            continue
        seen_eps[ep_up] = tok
        pairs.append((ep_up, tok))

    if not pairs:
        raise PermissionError("[PRE-RENDER GATE BLOCKED] No valid EP=token entries found in --approve-map.")
    return pairs


def _is_existing_render_verified(ep_up: str, tl_fp: Path, audio_fp: Path) -> Tuple[bool, Optional[str]]:
    """
    Checks if `Forensic_Files_<EP>_Remotion_NVENC.mp4` already exists, passes `render_verification_report.json`
    with matching `SIZE:MTIME_NS` `output_identity_seal`, and is newer than both `timeline` and `mastered_audio`.
    """
    nvenc_mp4 = PKG_ROOT / "episodes" / ep_up / "video_xuat" / f"Forensic_Files_{ep_up}_Remotion_NVENC.mp4"
    rep_fp = PKG_ROOT / "episodes" / ep_up / "thanh_pham_kiem_dinh" / "render_verification_report.json"
    if not nvenc_mp4.is_file() or not rep_fp.is_file():
        return False, None
    rep = _safe_load_json(rep_fp)
    if not isinstance(rep, dict) or rep.get("status") != "PASS":
        return False, None
    st = nvenc_mp4.stat()
    live_seal = f"{st.st_size}:{st.st_mtime_ns}"
    if str(rep.get("output_identity_seal") or "") != live_seal:
        return False, None
    if tl_fp.is_file() and st.st_mtime_ns < tl_fp.stat().st_mtime_ns:
        return False, None
    if audio_fp.is_file() and st.st_mtime_ns < audio_fp.stat().st_mtime_ns:
        return False, None
    return True, live_seal


def cmd_batch_render_approved(args: argparse.Namespace) -> int:
    """
    Overnight Sequential Multi-Episode NVENC Render Orchestrator (`batch-render-approved`):
      - Step 1 (<2s Fail-Fast Pre-Flight Gate): Verifies EVERY episode's `timeline_file`, `mastered_audio`,
        `TrackV1_Synced.mp4`, output disk space, and cryptographic `verify_prerender_draft_gate(approve_draft=token)`
        BEFORE building Rspack bundle or rendering Episode #1! Aborts in <1s on any bad/missing token.
      - Step 2 (Shared Single Rspack Bundle on C: NVMe): Builds ONE `--rspack` bundle (~4.7s) in `%TEMP%`,
        executes each episode strictly sequentially (`1` at a time) inside `CapCutAndMediaInvarianceGuard`
        reusing `--entry-point <shared_bundle>`, writes a consolidated JSON summary report, and cleans up
        `<shared_bundle>` unconditionally in `finally:`.
    """
    set_below_normal_priority()
    t_start = time.perf_counter()
    is_dry = bool(getattr(args, "dry_run", False))
    use_turbo = bool(getattr(args, "turbo", True))
    req_conc = getattr(args, "concurrency", None)
    q_mode = str(getattr(args, "quality_mode", None) or "cq18").strip().lower()
    skip_verified = bool(getattr(args, "skip_existing_verified", False))
    continue_on_error = bool(getattr(args, "continue_on_error", False))

    from scripts.render_remotion_episode import (
        MIN_OUTPUT_DRIVE_FREE_BYTES,
        build_rspack_bundle,
        resolve_safe_render_concurrency,
        resolve_v1_track_for_timeline,
        verify_prerender_draft_gate,
    )

    try:
        approve_pairs = parse_approve_map(getattr(args, "approve_map", "") or "")
    except PermissionError as exc_map:
        err = {
            "command": "batch-render-approved",
            "blocked": True,
            "reason": str(exc_map),
            "preflight_elapsed_sec": round(time.perf_counter() - t_start, 4),
        }
        if getattr(args, "json", False):
            print(json.dumps(err, indent=2, ensure_ascii=False))
        else:
            sys.stderr.write(f"{exc_map}\n")
        return 2

    # Pre-flight disk space check on output workspace drive
    out_usage = shutil.disk_usage(str(PKG_ROOT))
    if out_usage.free < MIN_OUTPUT_DRIVE_FREE_BYTES:
        free_gb = out_usage.free / (1024.0 ** 3)
        msg = (
            f"[PRE-RENDER GATE BLOCKED] Output drive for {PKG_ROOT} has only {free_gb:.2f} GiB free "
            f"(< 4.00 GiB minimum required)."
        )
        if getattr(args, "json", False):
            print(json.dumps({"command": "batch-render-approved", "blocked": True, "reason": msg}, indent=2))
        else:
            sys.stderr.write(f"{msg}\n")
        return 2

    # Step 1: Fail-Fast Pre-Flight Gate (<2s) across ALL episodes BEFORE starting Episode #1
    preflight_items: List[Dict[str, Any]] = []
    for ep_up, token in approve_pairs:
        ep_low = ep_up.lower()
        tl_fp = REMOTION_ROOT / "public" / "timelines" / f"{ep_low}.json"
        audio_fp = PKG_ROOT / "episodes" / ep_up / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav"
        canonical_v1 = PKG_ROOT / "episodes" / ep_up / "video_xuat" / f"Forensic_Files_{ep_up}_TrackV1_Synced.mp4"

        if not tl_fp.is_file() or tl_fp.stat().st_size == 0:
            reason = f"[PRE-RENDER GATE BLOCKED] Timeline file missing or empty for {ep_up}: {tl_fp}"
            if getattr(args, "json", False):
                print(json.dumps({"command": "batch-render-approved", "episode_id": ep_up, "blocked": True, "reason": reason}, indent=2))
            else:
                sys.stderr.write(f"{reason}\n")
            return 2

        if not audio_fp.is_file() or audio_fp.stat().st_size == 0:
            reason = f"[PRE-RENDER GATE BLOCKED] Mastered 24-bit audio WAV missing or empty for {ep_up}: {audio_fp}"
            if getattr(args, "json", False):
                print(json.dumps({"command": "batch-render-approved", "episode_id": ep_up, "blocked": True, "reason": reason}, indent=2))
            else:
                sys.stderr.write(f"{reason}\n")
            return 2

        v1_disk = resolve_v1_track_for_timeline(ep_up, tl_fp)
        if v1_disk is None or not v1_disk.is_file() or v1_disk.stat().st_size == 0:
            reason = f"[PRE-RENDER GATE BLOCKED] TrackV1_Synced.mp4 missing or empty for {ep_up}: {canonical_v1}"
            if getattr(args, "json", False):
                print(json.dumps({"command": "batch-render-approved", "episode_id": ep_up, "blocked": True, "reason": reason}, indent=2))
            else:
                sys.stderr.write(f"{reason}\n")
            return 2

        try:
            verified_manifest = verify_prerender_draft_gate(
                episode_id=ep_up,
                timeline_file=tl_fp,
                mastered_audio=audio_fp,
                approve_draft=token,
            )
        except PermissionError as exc_gate:
            reason = str(exc_gate)
            if getattr(args, "json", False):
                print(
                    json.dumps(
                        {
                            "command": "batch-render-approved",
                            "episode_id": ep_up,
                            "blocked": True,
                            "reason": reason,
                            "preflight_elapsed_sec": round(time.perf_counter() - t_start, 4),
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            else:
                sys.stderr.write(f"{reason}\n")
            return 2

        already_verified, existing_seal = (
            _is_existing_render_verified(ep_up, tl_fp, audio_fp) if skip_verified else (False, None)
        )
        preflight_items.append(
            {
                "episode_id": ep_up,
                "approval_token": token,
                "timeline_file": str(tl_fp),
                "mastered_audio": str(audio_fp),
                "v1_track": str(v1_disk),
                "witness_gaps_total": verified_manifest.get("witness_gaps_total"),
                "already_verified": already_verified,
                "existing_identity_seal": existing_seal,
            }
        )

    eff_conc, offthread_threads, vram_warn = resolve_safe_render_concurrency(
        concurrency=req_conc,
        turbo=use_turbo,
    )
    preflight_elapsed = round(time.perf_counter() - t_start, 4)

    if is_dry:
        with CapCutAndMediaInvarianceGuard() as guard:
            inv = guard.verify()
        dry_summary = {
            "command": "batch-render-approved",
            "dry_run": True,
            "blocked": False,
            "preflight_passed": True,
            "preflight_elapsed_sec": preflight_elapsed,
            "quality_mode": q_mode,
            "turbo": use_turbo,
            "effective_concurrency": eff_conc,
            "offthread_video_threads": offthread_threads,
            "vram_guard_warning": vram_warn,
            "execution_order": "strictly_sequential_1_at_a_time",
            "episode_count": len(preflight_items),
            "episodes": preflight_items,
            "invariance": inv,
        }
        if getattr(args, "output", None):
            out_fp = Path(args.output).resolve()
            atomic_write_json(out_fp, dry_summary, write_sha256=True)
        if getattr(args, "json", False):
            print(json.dumps(dry_summary, indent=2, ensure_ascii=False))
        else:
            ep_list = ", ".join(it["episode_id"] for it in preflight_items)
            print(
                f"[Batch Render Pre-Flight PASS] {len(preflight_items)} episode(s) ({ep_list}) verified in "
                f"{preflight_elapsed:.3f}s | mode={q_mode} | turbo={use_turbo} (concurrency={eff_conc}) | DRY_RUN=True"
            )
        return 0

    # Step 2: Build ONE Shared Rspack Bundle on C: NVMe (%TEMP%) and render strictly sequentially (1 at a time)
    episodes_to_render = [it for it in preflight_items if not it["already_verified"]]
    shared_bundle_dir = (
        Path(tempfile.gettempdir()).resolve()
        / f"forensic_rspack_batch_{os.getpid()}_{int(time.time() * 1000)}"
    )
    results: List[Dict[str, Any]] = []
    failures = 0
    bundle_build_sec = 0.0
    render_cli = PKG_ROOT / "scripts" / "render_remotion_episode.py"

    report_fp = (
        Path(args.output).resolve()
        if getattr(args, "output", None)
        else (PKG_ROOT / "episodes" / "_batch_reports" / "brain_batch_render_approved_summary.json").resolve()
    )
    report_fp.parent.mkdir(parents=True, exist_ok=True)

    with _GUARDS.gpu_render_lock("batch_render_approved"), CapCutAndMediaInvarianceGuard() as guard:
        prev_parent_lock_env = os.environ.get("FORENSIC_GPU_LOCK_HELD_BY_PARENT")
        os.environ["FORENSIC_GPU_LOCK_HELD_BY_PARENT"] = "1"
        try:
            if episodes_to_render:
                if not getattr(args, "json", False):
                    print(
                        f"[Batch Render] Building single shared --rspack bundle in {shared_bundle_dir} "
                        f"for {len(episodes_to_render)} episode(s)...",
                        flush=True,
                    )
                t_b0 = time.perf_counter()
                build_rspack_bundle(
                    remotion_root=REMOTION_ROOT,
                    out_dir=shared_bundle_dir,
                    entry_file="src/index.ts",
                )
                bundle_build_sec = round(time.perf_counter() - t_b0, 3)
                if not getattr(args, "json", False):
                    print(f"[Batch Render] Shared --rspack bundle ready in {bundle_build_sec:.2f}s.", flush=True)

            for idx, item in enumerate(preflight_items, start=1):
                ep_up = item["episode_id"]
                token = item["approval_token"]
                out_mp4 = PKG_ROOT / "episodes" / ep_up / "video_xuat" / f"Forensic_Files_{ep_up}_Remotion_NVENC.mp4"
                ver_rep_fp = PKG_ROOT / "episodes" / ep_up / "thanh_pham_kiem_dinh" / "render_verification_report.json"

                if item["already_verified"]:
                    results.append(
                        {
                            "index": idx,
                            "episode_id": ep_up,
                            "status": "SKIPPED_EXISTING_VERIFIED",
                            "exit_code": 0,
                            "elapsed_sec": 0.0,
                            "output_mp4": str(out_mp4),
                            "output_identity_seal": item["existing_identity_seal"],
                        }
                    )
                    if not getattr(args, "json", False):
                        print(f"[{idx}/{len(preflight_items)}] {ep_up}: SKIPPED_EXISTING_VERIFIED ({item['existing_identity_seal']})", flush=True)
                    continue

                if not (shared_bundle_dir / "index.html").is_file():
                    if not getattr(args, "json", False):
                        print(f"[Batch Render] Rebuilding missing shared --rspack bundle at {shared_bundle_dir}...", flush=True)
                    build_rspack_bundle(
                        remotion_root=REMOTION_ROOT,
                        out_dir=shared_bundle_dir,
                        entry_file="src/index.ts",
                    )

                if not getattr(args, "json", False):
                    print(f"[{idx}/{len(preflight_items)}] Rendering {ep_up} sequentially (concurrency={eff_conc}, mode={q_mode})...", flush=True)

                step_args = [
                    "--episode-id",
                    ep_up,
                    "--entry-point",
                    str(shared_bundle_dir),
                    "--approve-draft",
                    token,
                    "--quality-mode",
                    q_mode,
                    "--concurrency",
                    str(eff_conc),
                    "--force",
                ]
                if use_turbo:
                    step_args.append("--turbo")

                step = _run_python_step(
                    f"batch_render_{ep_up}",
                    render_cli,
                    step_args,
                    quiet=bool(getattr(args, "json", False)),
                )
                ep_inv = guard.verify()
                ver_rep = _safe_load_json(ver_rep_fp) or {}
                ok = step["exit_code"] == 0 and isinstance(ver_rep, dict) and ver_rep.get("status") == "PASS"
                if not ok:
                    failures += 1

                results.append(
                    {
                        "index": idx,
                        "episode_id": ep_up,
                        "status": "PASS" if ok else "FAIL",
                        "exit_code": int(step["exit_code"]),
                        "elapsed_sec": step["elapsed_sec"],
                        "effective_fps": ver_rep.get("effective_fps") if isinstance(ver_rep, dict) else None,
                        "video_profile": ver_rep.get("video_profile") if isinstance(ver_rep, dict) else None,
                        "video_level": ver_rep.get("video_level") if isinstance(ver_rep, dict) else None,
                        "quality_mode": ver_rep.get("quality_mode") if isinstance(ver_rep, dict) else q_mode,
                        "output_mp4": str(out_mp4),
                        "verification_report": str(ver_rep_fp),
                        "invariance": ep_inv,
                    }
                )
                if not getattr(args, "json", False):
                    print(
                        f"[{idx}/{len(preflight_items)}] {ep_up} -> {'PASS' if ok else 'FAIL'} "
                        f"in {step['elapsed_sec']:.1f}s (fps={ver_rep.get('effective_fps')})",
                        flush=True,
                    )
                # Write live incremental checkpoint after every episode (atomically)
                live_doc = {
                    "command": "batch-render-approved",
                    "generated_at": utc_now_iso(),
                    "status": "IN_PROGRESS" if (ok and len(results) < len(preflight_items)) else ("PASS" if failures == 0 else "FAIL"),
                    "completed_count": len(results),
                    "episode_count": len(preflight_items),
                    "failed_count": failures,
                    "shared_rspack_bundle_sec": bundle_build_sec,
                    "elapsed_so_far_sec": round(time.perf_counter() - t_start, 3),
                    "results": results,
                }
                atomic_write_json(report_fp, live_doc, write_sha256=False)
                if not ok and not continue_on_error:
                    break
        finally:
            if prev_parent_lock_env is None:
                os.environ.pop("FORENSIC_GPU_LOCK_HELD_BY_PARENT", None)
            else:
                os.environ["FORENSIC_GPU_LOCK_HELD_BY_PARENT"] = prev_parent_lock_env
            if shared_bundle_dir.exists():
                shutil.rmtree(shared_bundle_dir, ignore_errors=True)

        final_inv = guard.verify()

    total_elapsed = round(time.perf_counter() - t_start, 3)
    summary_doc = {
        "command": "batch-render-approved",
        "generated_at": utc_now_iso(),
        "status": "PASS" if failures == 0 else "FAIL",
        "blocked": False,
        "preflight_elapsed_sec": preflight_elapsed,
        "shared_rspack_bundle_sec": bundle_build_sec,
        "shared_bundle_cleaned": not shared_bundle_dir.exists(),
        "total_elapsed_sec": total_elapsed,
        "quality_mode": q_mode,
        "turbo": use_turbo,
        "effective_concurrency": eff_conc,
        "offthread_video_threads": offthread_threads,
        "episode_count": len(preflight_items),
        "failed_count": failures,
        "results": results,
        "invariance": final_inv,
        "report_path": str(report_fp),
    }
    atomic_write_json(report_fp, summary_doc, write_sha256=True)

    if getattr(args, "json", False):
        print(json.dumps(summary_doc, indent=2, ensure_ascii=False))
    else:
        print(
            f"[Batch Render {'PASS' if failures == 0 else 'FAIL'}] "
            f"Episodes={len(results)}/{len(preflight_items)} | Failed={failures} | "
            f"Bundle={bundle_build_sec:.2f}s | Total={total_elapsed:.1f}s | Report={report_fp}"
        )
    return 0 if failures == 0 else 1


def cmd_acquire(args: argparse.Namespace) -> int:
    """Closed-loop upstream media acquirer (Archive.org HTTP 206 / aria2c / yt-dlp + Storyblocks MCP Top-Up)."""
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    if not getattr(args, "episode", None) and not getattr(args, "storyblocks_query", None):
        raise ValueError("acquire requires --episode SxxExx and/or --storyblocks-query <query>.")

    import importlib.util as _il_acq_cmd

    acq_fp = PKG_ROOT / "core" / "services" / "closed_loop_acquirer.py"
    sp = _il_acq_cmd.spec_from_file_location("_ff_brain_acquirer", str(acq_fp))
    if sp is None or sp.loader is None or not acq_fp.is_file():
        raise RuntimeError(f"Missing closed_loop_acquirer.py at {acq_fp}")
    acq_mod = _il_acq_cmd.module_from_spec(sp)
    sys.modules["_ff_brain_acquirer"] = acq_mod
    sp.loader.exec_module(acq_mod)

    is_dry = bool(getattr(args, "dry_run", False))
    out: Dict[str, Any] = {
        "command": "acquire",
        "version": "6.5.0",
        "generated_at": utc_now_iso(),
        "dry_run": is_dry,
    }
    rc = 0
    with CapCutAndMediaInvarianceGuard() as guard:
        if getattr(args, "episode", None):
            ep_acq = acq_mod.ensure_raw_episode_downloaded(
                args.episode,
                auto_download=not is_dry,
                dry_run=is_dry,
                probe_remote_head=bool(getattr(args, "probe_remote", False)),
            )
            out["episode_acquisition"] = ep_acq
            if not is_dry and ep_acq.get("planned_tier") == "unavailable":
                rc = 1
        if getattr(args, "storyblocks_query", None):
            sb_acq = acq_mod.download_and_index_storyblocks_query(
                str(args.storyblocks_query),
                transcript_context=str(getattr(args, "context", "") or args.storyblocks_query),
                episode_tag=normalize_episode_id(args.episode) if getattr(args, "episode", None) else "SHARED",
                max_downloads=int(getattr(args, "max_downloads", 1)),
                dry_run=is_dry,
            )
            out["storyblocks_topup"] = sb_acq
        out["invariance"] = guard.verify()

    print(json.dumps(out, indent=2, ensure_ascii=False))
    return rc


def cmd_assemble_marathon(args: argparse.Namespace) -> int:
    """Zero-reencode 2-Hour Marathon Stream-Copy Assembler wired into Brain CLI with Virgin Pool & packaging sync."""
    set_below_normal_priority()
    apply_lazy_library_thread_caps()
    ep_tokens = [normalize_episode_id(t) for t in str(getattr(args, "episodes", "") or "").split(",") if t.strip()]
    if not ep_tokens:
        raise ValueError("assemble-marathon requires --episodes FF1,FF2 (e.g. --episodes S13E01,S13E02).")
    episodes_arg = ",".join(ep_tokens)
    tails_arg = str(getattr(args, "tails", "AUTO") or "AUTO").strip()
    is_dry = bool(getattr(args, "dry_run", False))
    out_arg = getattr(args, "output", None)
    sync_pkg = bool(getattr(args, "sync_youtube_packaging", True))

    marathon_cli = PKG_ROOT / "scripts" / "generate_2hour_marathon.py"
    yt_pkg_cli = PKG_ROOT / "scripts" / "package_youtube_release.py"
    cli_args = ["--episodes", episodes_arg, "--tails", tails_arg]
    if out_arg:
        cli_args.extend(["--output", str(out_arg)])
    if is_dry:
        cli_args.append("--dry-run")

    steps: List[Dict[str, Any]] = []
    with CapCutAndMediaInvarianceGuard() as guard:
        st_m = _run_python_step(
            "stage9b_assemble_2hour_marathon",
            marathon_cli,
            cli_args,
            quiet=bool(getattr(args, "json", False)),
            timeout_sec=1200.0,
        )
        steps.append(st_m)
        ff1_id = ep_tokens[0]
        if out_arg:
            expected_mp4 = Path(out_arg).resolve()
        elif ff1_id == "S14E05":
            expected_mp4 = PKG_ROOT / "output_marathon_2h" / f"Forensic_Files_{ff1_id}_ASquiresRiches_V4_Full16x9_2H.mp4"
        else:
            expected_mp4 = PKG_ROOT / "output_marathon_2h" / f"Forensic_Files_{ff1_id}_Remotion_NVENC_2H.mp4"
        chapters_fp = expected_mp4.parent / f"{expected_mp4.stem}_chapters.json"
        ver_fp = expected_mp4.parent / f"{expected_mp4.stem}_marathon_verification_report.json"

        if st_m["exit_code"] == 0 and (not is_dry) and sync_pkg and yt_pkg_cli.is_file() and chapters_fp.is_file():
            st_pkg = _run_python_step(
                "stage9c_sync_youtube_2h_packaging",
                yt_pkg_cli,
                ["--episode", ff1_id, "--marathon-chapters", str(chapters_fp)],
                quiet=bool(getattr(args, "json", False)),
                timeout_sec=120.0,
            )
            steps.append(st_pkg)
        inv = guard.verify()

    ver_doc = _safe_load_json(ver_fp) if ver_fp.is_file() else None
    all_ok = all(s["exit_code"] == 0 for s in steps) and (is_dry or (isinstance(ver_doc, dict) and ver_doc.get("status") == "PASS"))
    payload = {
        "command": "assemble-marathon",
        "version": "6.5.0",
        "generated_at": utc_now_iso(),
        "episodes": ep_tokens,
        "tails": tails_arg,
        "dry_run": is_dry,
        "status": "PASS" if all_ok else "FAIL",
        "output_mp4": str(expected_mp4),
        "chapters_json": str(chapters_fp) if chapters_fp.is_file() else None,
        "verification_report": str(ver_fp) if ver_fp.is_file() else None,
        "verification_status": ver_doc.get("status") if isinstance(ver_doc, dict) else ("DRY_RUN" if is_dry else "MISSING"),
        "steps": steps,
        "invariance": inv,
    }
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"[Brain Assemble-Marathon {payload['status']}] {episodes_arg} (tails={tails_arg}, dry_run={is_dry}) "
            f"-> {expected_mp4.name}"
        )
    return 0 if all_ok else 1


def _utf16_code_unit_len(text: str) -> int:
    return len(str(text or "").encode("utf-16-le")) // 2


def cmd_publish_check(args: argparse.Namespace) -> int:
    """Zero-GPU Stage-10 Pre-Upload Readiness Gate uniting NVENC/2H MP4, Thumbnail, YouTube SEO & GPM profile status."""
    set_below_normal_priority()
    ep_up = normalize_episode_id(args.episode)
    ep_low = ep_up.lower()
    check_marathon = bool(getattr(args, "marathon", False))

    ep_dir = PKG_ROOT / "episodes" / ep_up
    ho_so = ep_dir / "ho_so_tai_lieu"
    kiem_dinh = ep_dir / "thanh_pham_kiem_dinh"
    video_xuat = ep_dir / "video_xuat"

    nvenc_mp4 = video_xuat / f"Forensic_Files_{ep_up}_Remotion_NVENC.mp4"
    ver_rep_fp = kiem_dinh / "render_verification_report.json"
    ver_rep = _safe_load_json(ver_rep_fp) or {}
    yt_pkg_fp = ho_so / "youtube_packaging.json"
    yt_pkg = _safe_load_json(yt_pkg_fp) or {}

    thumb_candidates = [
        kiem_dinh / f"{ep_low}_youtube_thumbnail_1280x720.jpg",
        kiem_dinh / "thumbnail_1280x720_chiaroscuro_3badge.jpg",
    ]
    thumb_fp = next((p for p in thumb_candidates if p.is_file() and p.stat().st_size > 0), thumb_candidates[0])
    thumb_dims = None
    thumb_ok = False
    if thumb_fp.is_file() and thumb_fp.stat().st_size > 0:
        try:
            from PIL import Image

            with Image.open(thumb_fp) as im:
                thumb_dims = list(im.size)
                thumb_ok = (im.size == (1280, 720))
        except Exception:
            thumb_ok = False

    title_str = str(yt_pkg.get("title") or "").strip() if isinstance(yt_pkg, dict) else ""
    title_utf16 = _utf16_code_unit_len(title_str)
    tags_list = yt_pkg.get("tags") if isinstance(yt_pkg, dict) and isinstance(yt_pkg.get("tags"), list) else []
    tags_char_len = sum(len(str(t)) for t in tags_list) + max(0, len(tags_list) - 1)
    desc_str = str(yt_pkg.get("description") or "") if isinstance(yt_pkg, dict) else ""

    marathon_dir = PKG_ROOT / "output_marathon_2h"
    season_sub = ep_up[:3]
    ledger_fp = PKG_ROOT / "output_paula_zahn_tail" / "paula_zahn_usage_ledger.json"
    ledger_out_cand: Optional[Path] = None
    if ledger_fp.is_file():
        ledger_obj = _safe_load_json(ledger_fp)
        if isinstance(ledger_obj, dict):
            alloc_ep = (ledger_obj.get("allocations") or {}).get(ep_up)
            if isinstance(alloc_ep, dict) and alloc_ep.get("output_video"):
                ledger_out_cand = Path(str(alloc_ep["output_video"]))

    marathon_mp4_cands = [
        marathon_dir / f"Forensic_Files_{ep_up}_Remotion_NVENC_2H.mp4",
        marathon_dir / season_sub / f"Forensic_Files_{ep_up}_Remotion_NVENC_2H.mp4",
        marathon_dir / f"Forensic_Files_{ep_up}_ASquiresRiches_V4_Full16x9_2H.mp4",
    ]
    if ledger_out_cand is not None:
        marathon_mp4_cands.append(ledger_out_cand)
    marathon_mp4 = next((p for p in marathon_mp4_cands if p.is_file()), marathon_mp4_cands[0])
    marathon_ver_fp = marathon_mp4.parent / f"{marathon_mp4.stem}_marathon_verification_report.json"
    marathon_ver = _safe_load_json(marathon_ver_fp) or {}
    marathon_chapters_fp = marathon_mp4.parent / f"{marathon_mp4.stem}_chapters.json"

    # Unified description rule (`youtube_competitor_packaging.md` §6):
    # - Standalone: clean 1-line title repeat (S13E01/S13E02 standard) OR structured chapters (S14E05)
    # - Marathon 2H: MUST include 00:00:00 + 2-hour 4-case timestamps
    desc_clean = desc_str.strip()
    standalone_desc_ok = bool(len(desc_clean) >= 20 and (title_str in desc_clean or "00:00:00" in desc_clean))

    checks: Dict[str, bool] = {
        "standalone_nvenc_mp4_exists": nvenc_mp4.is_file() and nvenc_mp4.stat().st_size > 1_000_000,
        "standalone_render_verification_pass": isinstance(ver_rep, dict) and ver_rep.get("status") == "PASS",
        "thumbnail_1280x720_ready": thumb_ok,
        "youtube_packaging_exists": yt_pkg_fp.is_file() and isinstance(yt_pkg, dict),
        "title_utf16_le_98": 10 <= title_utf16 <= 98 and len(title_str) <= 96,
        "zero_full_episode_in_title": "full episode" not in title_str.lower(),
        "tags_22_le_500_chars": len(tags_list) == 22 and tags_char_len <= 500,
        "description_matches_formula": standalone_desc_ok,
    }
    if check_marathon:
        m_mp4_exists = marathon_mp4.is_file() and marathon_mp4.stat().st_size > 50_000_000
        m_ver_pass = isinstance(marathon_ver, dict) and marathon_ver.get("status") == "PASS"
        if m_mp4_exists and not m_ver_pass and not marathon_ver_fp.is_file():
            # Live ffprobe stream-parity verification for pre-existing 2H marathons created before v6.5 sidecar reports
            try:
                from scripts.generate_2hour_marathon import probe_media_file as _probe_2h

                p2h = _probe_2h(marathon_mp4)
                m_ver_pass = bool(
                    p2h.get("width") == 1920
                    and p2h.get("height") == 1080
                    and abs(float(p2h.get("fps", 0.0)) - 30.0) <= 0.02
                    and int(p2h.get("timescale", 0)) == 15360
                    and int(p2h.get("audio_sample_rate", 0)) == 48000
                    and int(p2h.get("audio_channels", 0)) == 2
                    and 6960.0 <= float(p2h.get("format_duration", 0.0)) <= 7500.0
                    and float(p2h.get("duration_drift", 99.0)) <= 0.25
                )
            except Exception:
                m_ver_pass = False
        checks["marathon_2h_mp4_exists"] = m_mp4_exists
        checks["marathon_2h_verification_pass"] = m_ver_pass
        checks["packaging_has_2h_chapters"] = (
            "00:00:00" in desc_clean
            and ("Case 4:" in desc_clean or "01:" in desc_clean)
            and (not marathon_chapters_fp.is_file() or bool(yt_pkg.get("marathon_chapters_synced", False) or "01:" in desc_clean))
        )

    suno_custom_count = _count_clean_media(ep_dir / "suno_music", (".wav",))
    audio_rep = _safe_load_json(kiem_dinh / "audio_mastering_report.json") or {}
    suno_mode = str(audio_rep.get("suno_source_mode") or ("episode_bespoke" if suno_custom_count >= 4 else "canonical_slow_noir_fallback"))
    warnings: List[str] = []
    if suno_mode != "episode_bespoke":
        warnings.append(
            f"Episode audio currently uses '{suno_mode}' ({suno_custom_count} custom Suno WAVs); "
            f"optional bespoke 4-Act Suno score recommended for maximum uniqueness."
        )

    gpm_db = Path(r"C:\Users\hanh\Documents\GPM\profile_data.db")
    ready = all(checks.values())
    failed_checks = [k for k, v in checks.items() if not v]

    payload = {
        "command": "publish-check",
        "version": "6.5.0",
        "episode_id": ep_up,
        "marathon_mode": check_marathon,
        "ready_to_upload": ready,
        "status": "PASS" if ready else "FAIL",
        "checks": checks,
        "failed_checks": failed_checks,
        "warnings": warnings,
        "artifacts": {
            "standalone_mp4": str(nvenc_mp4) if nvenc_mp4.is_file() else None,
            "marathon_2h_mp4": str(marathon_mp4) if marathon_mp4.is_file() else None,
            "thumbnail_path": str(thumb_fp) if thumb_fp.is_file() else None,
            "thumbnail_dimensions": thumb_dims,
            "youtube_packaging_json": str(yt_pkg_fp) if yt_pkg_fp.is_file() else None,
            "title": title_str,
            "title_utf16_units": title_utf16,
            "tags_count": len(tags_list),
            "tags_char_length": tags_char_len,
            "suno_source_mode": suno_mode,
            "gpm_profile_db_available": gpm_db.is_file(),
        },
    }
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(
            f"[Brain Publish-Check {payload['status']}] {ep_up} (marathon={check_marathon}) | "
            f"Failed={failed_checks} | Suno={suno_mode}"
        )
    return 0 if ready else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="forensic_brain_cli.py",
        description="Unified Forensic Remotion V6 Brain Orchestrator CLI (S01..S14)",
    )
    sub = p.add_subparsers(dest="subcommand", required=True)

    # 1. status
    p_st = sub.add_parser("status", help="Inspect episode V6 readiness (<1s, 0%% GPU) and plugin bundle parity")
    p_st.add_argument("--episode", "--episode-id", dest="episode", default=None, help="Episode ID (e.g. S13E01)")
    p_st.add_argument("--all", action="store_true", help="Scan all episodes in episodes/ and downloads/")
    p_st.add_argument("--sync-global-plugin", action="store_true", help="Sync canonical plugin files to ~/.gemini/config/plugins/")
    p_st.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_st.set_defaults(func=cmd_status)

    # 2. audit
    p_au = sub.add_parser("audit", help="Run V6 Showrunner + 18-Check Audience + 8-Gate Remotion Adversarial Audit")
    p_au.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S13E01)")
    p_au.add_argument("--strict-v6", action="store_true", help="Require all 10 Remotion V6 showrunner checks to pass")
    p_au.add_argument("--skip-subprocess", action="store_true", help="Evaluate purely from existing disk reports & timeline JSON (0%% GPU)")
    p_au.add_argument("--no-mint-token", dest="ensure_clean_token", action="store_false", default=True)
    p_au.add_argument("--output", default=None, help="Custom output JSON report path")
    p_au.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_au.set_defaults(func=cmd_audit)

    # 3. produce
    p_pr = sub.add_parser("produce", help="Run full Stages 1..8 V6 Brain pipeline and stop cleanly at Pre-Render Draft")
    p_pr.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S13E02, S12E01)")
    p_pr.add_argument("--from-stage", type=int, choices=range(1, 9), default=1, help="Resume from stage 1..8")
    p_pr.add_argument("--refresh-ai", action="store_true", help="Force refresh GPU OpenCLIP/Depth/GroundingDINO manifests")
    p_pr.add_argument("--skip-audio-remaster", action="store_true", help="Reuse warm 48kHz mastered WAV + Whisper transcript when valid")
    p_pr.add_argument("--force-remaster-audio", action="store_true", help="Force full UVR5 + Suno DSP audio remaster even if warm audio exists")
    p_pr.add_argument("--mode", default="suno_4act", help="Audio mastering mode (default: suno_4act)")
    p_pr.add_argument("--no-auto-download", dest="auto_download", action="store_false", default=True, help="Disable auto-downloading missing raw episode MP4")
    p_pr.add_argument("--no-storyblocks-topup", dest="storyblocks_topup", action="store_false", default=True, help="Disable Storyblocks MCP auto-topup on weak Tầng 4 slots")
    p_pr.add_argument("--max-storyblocks-topup", type=int, default=6, help="Max Storyblocks MCP clips to auto-download per episode (default: 6)")
    p_pr.add_argument("--output", default=None, help="Optional output run report JSON path")
    p_pr.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_pr.set_defaults(func=cmd_produce)

    # 4. upgrade-existing & upgrade-v6
    for up_cmd_name, up_func, up_help in (
        (
            "upgrade-existing",
            cmd_upgrade_existing,
            "Upgrade an already-harvested episode folder (S13E02+, S14E01+, S11E27) to Remotion V6 Draft (0%% CapCut touch)",
        ),
        (
            "upgrade-v6",
            cmd_upgrade_v6,
            "Refresh an existing episode to V6.2 Dynamic Maps, Clean Anonymous HUDs, Pre-Render Draft & Strict-V6 Audit",
        ),
    ):
        p_up = sub.add_parser(up_cmd_name, help=up_help)
        p_up.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S05E01, S13E02)")
        p_up.add_argument("--refresh-ai", action="store_true", help="Force refresh GPU OpenCLIP/Depth/GroundingDINO manifests")
        p_up.add_argument("--rebuild-timeline", action="store_true", help="Force full V6 base overlay slot curation rebuild")
        rem_grp = p_up.add_mutually_exclusive_group()
        rem_grp.add_argument("--remaster-audio", dest="remaster_audio", action="store_true", default=True)
        rem_grp.add_argument("--no-remaster-audio", dest="remaster_audio", action="store_false")
        p_up.add_argument("--skip-audio-remaster", action="store_true", help="Reuse warm 48kHz mastered WAV + Whisper transcript when valid")
        p_up.add_argument("--force-remaster-audio", action="store_true", help="Force full UVR5 + Suno DSP audio remaster even if warm audio exists")
        p_up.add_argument("--mode", default="suno_4act", help="Audio mastering mode (default: suno_4act)")
        p_up.add_argument("--no-auto-download", dest="auto_download", action="store_false", default=True)
        p_up.add_argument("--no-storyblocks-topup", dest="storyblocks_topup", action="store_false", default=True)
        p_up.add_argument("--max-storyblocks-topup", type=int, default=6)
        p_up.add_argument("--output", default=None, help="Optional output run report JSON path")
        p_up.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
        p_up.set_defaults(func=up_func)

    # 5. batch-draft
    p_ba = sub.add_parser("batch-draft", help="Build sequential V6 Pre-Render Interactive Drafts across multiple episodes (0 MP4 renders)")
    p_ba.add_argument("--episodes", default=None, help="Comma-separated episode IDs (e.g. S13E02,S13E03)")
    p_ba.add_argument("--range", default=None, help="Inclusive single-season range (e.g. S13E02..S13E05)")
    p_ba.add_argument("--workflow", choices=("auto", "upgrade-existing", "upgrade-v6", "produce"), default="auto")
    p_ba.add_argument("--refresh-ai", action="store_true")
    p_ba.add_argument("--skip-audio-remaster", action="store_true", help="Reuse warm 48kHz mastered WAV + Whisper transcript when valid")
    p_ba.add_argument("--force-remaster-audio", action="store_true", help="Force full UVR5 + Suno DSP audio remaster even if warm audio exists")
    p_ba.add_argument("--mode", default="suno_4act")
    p_ba.add_argument("--no-auto-download", dest="auto_download", action="store_false", default=True)
    p_ba.add_argument("--no-storyblocks-topup", dest="storyblocks_topup", action="store_false", default=True)
    p_ba.add_argument("--max-storyblocks-topup", type=int, default=6)
    p_ba.add_argument("--continue-on-error", action="store_true")
    p_ba.add_argument("--dry-run", action="store_true", help="Plan batch execution with 0%% GPU and 0 mutations")
    p_ba.add_argument("--output", default=None)
    p_ba.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_ba.set_defaults(func=cmd_batch_draft)

    # 5b. acquire
    p_ac = sub.add_parser("acquire", help="Closed-loop upstream episode MP4 downloader & Storyblocks MCP B-roll top-up")
    p_ac.add_argument("--episode", "--episode-id", dest="episode", default=None, help="Episode ID to auto-download from Archive.org / yt-dlp (e.g. S05E01)")
    p_ac.add_argument("--storyblocks-query", default=None, help="Optional Storyblocks MCP forensic search query to download, NVENC-conform & OpenCLIP-index")
    p_ac.add_argument("--context", default="", help="Optional narration context for OpenCLIP semantic ranking")
    p_ac.add_argument("--max-downloads", type=int, default=1, help="Max Storyblocks clips to download (default: 1)")
    p_ac.add_argument("--probe-remote", action="store_true", help="Verify remote HTTP Range 206 reachability on Archive.org")
    p_ac.add_argument("--dry-run", action="store_true", help="Plan and rank without writing media files")
    p_ac.add_argument("--json", action="store_true")
    p_ac.set_defaults(func=cmd_acquire)

    # 6. batch-warehouse
    p_wh = sub.add_parser(
        "batch-warehouse",
        help="Run checkpoint-resumable sequential V6 Pre-Render Draft queue across all unfinished warehouse episodes",
    )
    p_wh.add_argument("--all-unfinished", action="store_true", default=True, help="Target all unfinished local warehouse episodes")
    p_wh.add_argument(
        "--include-catalog",
        action="store_true",
        default=False,
        help="Opt-in: also discover & queue undownloaded S01..S14 catalog episodes via Stage 0A closed-loop acquirer",
    )
    p_wh.add_argument("--seasons", default=None, help="Optional comma-separated season filter (e.g. 'S05,S13' or '5,13')")
    p_wh.add_argument("--resume", dest="resume", action="store_true", default=True, help="Skip V6_DRAFT_READY/RENDERED episodes")
    p_wh.add_argument("--no-resume", dest="resume", action="store_false")
    p_wh.add_argument("--exclude", default="S14E99,S99E09,S14E05", help="Comma-separated synthetic/frozen episode IDs to skip")
    p_wh.add_argument("--limit", type=int, default=0, help="Max episodes to build in this invocation (0 = unlimited)")
    p_wh.add_argument("--refresh-ai", action="store_true")
    p_wh.add_argument("--skip-audio-remaster", action="store_true", help="Reuse warm 48kHz mastered WAV + Whisper transcript when valid")
    p_wh.add_argument("--force-remaster-audio", action="store_true", help="Force full UVR5 + Suno DSP audio remaster even if warm audio exists")
    p_wh.add_argument("--mode", default="suno_4act")
    p_wh.add_argument("--no-auto-download", dest="auto_download", action="store_false", default=True)
    p_wh.add_argument("--no-storyblocks-topup", dest="storyblocks_topup", action="store_false", default=True)
    p_wh.add_argument("--max-storyblocks-topup", type=int, default=6)
    p_wh.add_argument("--continue-on-error", action="store_true", default=True)
    p_wh.add_argument("--dry-run", action="store_true", help="Write initial progress JSON + HTML dashboard with 0%% GPU")
    p_wh.add_argument("--output", default=None)
    p_wh.add_argument("--json", action="store_true")
    p_wh.set_defaults(func=cmd_batch_warehouse)

    # 7. render-approved
    p_re = sub.add_parser("render-approved", help="Execute standalone ~20m GPU NVENC render ONLY with valid --approve-draft token")
    p_re.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S13E01)")
    p_re.add_argument("--approve-draft", default="", help="Mandatory 16-char SHA-256 approval_token from prerender_draft_manifest.json")
    p_re.add_argument("--turbo", action="store_true", help="Enable V6.5 Turbo concurrency (concurrency=6, offthread=4) with 6GB VRAM Guard")
    p_re.add_argument("--concurrency", type=int, default=None, help="Remotion render concurrency (default: 6 with --turbo, 2 otherwise)")
    p_re.add_argument("--quality-mode", choices=("cq18", "abr"), default=None, help="NVENC quality mode: 'cq18' (default) or 'abr'")
    p_re.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_re.set_defaults(func=cmd_render_approved)

    # 8. batch-render-approved
    p_br = sub.add_parser(
        "batch-render-approved",
        help="Overnight sequential multi-episode GPU NVENC renderer with <2s fail-fast approval gate & shared Rspack bundle",
    )
    p_br.add_argument(
        "--approve-map",
        required=True,
        help="Comma-separated explicit EP=16_hex_token map (e.g. S13E01=e68e0cf36f947a49,S13E02=5932cb3caf204d70)",
    )
    p_br.add_argument(
        "--turbo",
        dest="turbo",
        action="store_true",
        default=True,
        help="Enable V6.5 Turbo concurrency=6, offthread=4 with 6GB VRAM Guard (default: enabled)",
    )
    p_br.add_argument(
        "--no-turbo",
        dest="turbo",
        action="store_false",
        help="Disable Turbo and run at desktop-background concurrency=2, offthread=2",
    )
    p_br.add_argument("--concurrency", type=int, default=None, help="Explicit Remotion concurrency override (clamped by 6GB VRAM Guard)")
    p_br.add_argument("--quality-mode", choices=("cq18", "abr"), default="cq18", help="NVENC quality mode: 'cq18' (default) or 'abr'")
    p_br.add_argument("--skip-existing-verified", action="store_true", help="Skip episodes whose NVENC MP4 already has a valid PASS seal")
    p_br.add_argument("--continue-on-error", action="store_true", help="Continue to next episode if a render fails")
    p_br.add_argument("--dry-run", action="store_true", help="Run <2s fail-fast pre-flight verification across all episodes with 0%% GPU")
    p_br.add_argument("--output", default=None, help="Optional custom output path for batch summary JSON")
    p_br.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_br.set_defaults(func=cmd_batch_render_approved)

    # 9. assemble-marathon
    p_am = sub.add_parser(
        "assemble-marathon",
        help="Assemble verified 2-Hour 4-Case Marathon via zero-reencode FFmpeg stream copy + Virgin Pool ledger lock",
    )
    p_am.add_argument("--episodes", required=True, help="Comma-separated FF1,FF2 episode IDs (e.g. S13E01,S13E02)")
    p_am.add_argument("--tails", default="AUTO", help="Paula Zahn tails: 'AUTO' (Virgin Pool first) or 'S29E07,S29E08'")
    p_am.add_argument("--output", default=None, help="Optional target 2H MP4 output path")
    p_am.add_argument("--no-sync-youtube-packaging", dest="sync_youtube_packaging", action="store_false", default=True)
    p_am.add_argument("--dry-run", action="store_true", help="Validate ledger, stream parity & Virgin Pool without concat")
    p_am.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_am.set_defaults(func=cmd_assemble_marathon)

    # 10. publish-check
    p_pc = sub.add_parser(
        "publish-check",
        help="Stage-10 zero-GPU pre-upload gate verifying MP4/2H PASS, 1280x720 thumbnail, YouTube SEO & GPM readiness",
    )
    p_pc.add_argument("--episode", "--episode-id", dest="episode", required=True, help="Episode ID (e.g. S13E01)")
    p_pc.add_argument("--marathon", action="store_true", help="Also verify 2-Hour Marathon MP4 & 4-case chapters")
    p_pc.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    p_pc.set_defaults(func=cmd_publish_check)

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ValueError as exc:
        if getattr(args, "json", False):
            print(json.dumps({"error": str(exc), "error_type": "ValueError"}, ensure_ascii=False))
        else:
            sys.stderr.write(f"Error: {exc}\n")
        return 2
    except (FileNotFoundError, RuntimeError) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"error": str(exc), "error_type": type(exc).__name__}, ensure_ascii=False))
        else:
            sys.stderr.write(f"{type(exc).__name__}: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
