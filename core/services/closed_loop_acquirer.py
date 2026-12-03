#!/usr/bin/env python3
"""
core/services/closed_loop_acquirer.py
=====================================
Closed-Loop Upstream Media Acquisition & Smart Storyblocks MCP Auto-Top-Up Engine (`v6.3.0`).

Bridges two previously manual upstream gaps into the autonomous Forensic Remotion Brain pipeline:
1. **Auto-Fetch Missing Episode Source (`ensure_raw_episode_downloaded`)**:
   - Tier 0: Local hit in `Forensic_Files_iOS27_App/downloads/*.mp4` (`<2ms`).
   - Tier 1: Official 402-episode `EpisodeCatalog` (`397` hosted Internet Archive broadcast MP4s) via
     optional `aria2c` multi-connection HTTP range download or built-in HTTP `206 Partial Content`
     resumable `DownloadTask`, with MD5/SHA1 + `ffprobe` duration (`>=600s`) verification.
   - Tier 2: `yt-dlp` broadcast full-episode fallback (`1020s..1850s` strict duration & title gate)
     covering the 5 unhosted catalog episodes or transient archive outages.

2. **Smart Storyblocks MCP Closed-Loop B-Roll Top-Up (`auto_topup_storyblocks_broll_for_episode`)**:
   - Detects weak `Tầng 4` stock B-roll slots (`post_swap_pos_sim < 0.225` or `post_swap_net < 0.175`
     or exhausted candidate pool) during Stage 4 (`build_visual_ai_enhancements.py`).
   - Applies Forensic Idiom Masking (`"smoking gun"`, `"paper trail"`, `"in cold blood"`, etc.) +
     `case_dossier` Proper-Noun Stripping to synthesize crisp No-Actor 1990s/2000s Storyblocks queries.
   - Searches live Storyblocks MCP (`StoryblocksDirectClient`), filters out existing `SBV-*` IDs,
     clichés, 2020s anachronisms, and `ActionLevelVetoEngine` violations, and pre-ranks candidates
     with GPU `OpenCLIP` text embeddings before downloading.
   - Conforms downloaded clips via `ffmpeg` `h264_nvenc -preset p4` (`1920x1080`, `30fps` CFR,
     `yuv420p`, `-an`, `+faststart`, `BELOW_NORMAL_PRIORITY_CLASS`), verifies optical luma (`>=20.0`)
     and 3-frame GPU `OpenCLIP` visual non-anachronism, writes provenance ledger, and incrementally
     updates `openclip_broll_index.npz` in `<1s`.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

PKG_ROOT = Path(__file__).resolve().parents[2]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

import cv2
import imagehash
import numpy as np
from PIL import Image

cv2.setNumThreads(2)
try:
    import torch

    torch.set_num_threads(2)
except Exception:  # pragma: no cover
    torch = None  # type: ignore[assignment]

BELOW_NORMAL_PRIORITY_FLAG = 0x00004000 if os.name == "nt" else 0
DOWNLOADS_DIR = PKG_ROOT / "Forensic_Files_iOS27_App" / "downloads"
VIDEO_VU_AN_DIR = PKG_ROOT / "Video_Vu_An"
STORYBLOCKS_PACK_DIR = PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack"
TOPUP_LEDGER_PATH = VIDEO_VU_AN_DIR / "storyblocks_auto_topup_ledger.json"
IMAGEHASH_CACHE_PATH = PKG_ROOT / "assets" / "visual_index" / "storyblocks_imagehash_cache.json"
BRIDGE_PATH = Path(r"C:\Users\hanh\.gemini\config\storyblocks_mcp_bridge.py")

EPISODE_ID_RE = re.compile(r"^S(\d{1,2})E(\d{1,2})$", re.IGNORECASE)
SPECIAL_ID_RE = re.compile(r"^SP(\d{1,2})$", re.IGNORECASE)
SBV_ID_EXTRACT_RE = re.compile(r"(?:^|[_-])sbv[-_]?(\d+)", re.IGNORECASE)

# Idiom & metaphor rewrites preventing literal stock traps on Storyblocks
FORENSIC_IDIOM_REWRITES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsmoking\s+gun\b", re.IGNORECASE), "forensic ballistics evidence laboratory"),
    (re.compile(r"\bpaper\s+trail\b", re.IGNORECASE), "financial ledger paper documents close up"),
    (re.compile(r"\b(?:tangled\s+web|web\s+of\s+lies)\b", re.IGNORECASE), "detective case file investigation desk"),
    (re.compile(r"\b(?:in\s+cold\s+blood|bad\s+blood)\b", re.IGNORECASE), "dark suburban street crime scene night"),
    (re.compile(r"\b(?:dead\s+end|cold\s+trail)\b", re.IGNORECASE), "unsolved cold case evidence archive box"),
    (re.compile(r"\bbehind\s+bars\b", re.IGNORECASE), "prison cell iron bars dark corridor"),
    (re.compile(r"\bunder\s+the\s+microscope\b", re.IGNORECASE), "forensic microscope laboratory slide"),
    (re.compile(r"\bnail\s+in\s+the\s+coffin\b", re.IGNORECASE), "courtroom legal evidence folder"),
    (re.compile(r"\bred\s+herring\b", re.IGNORECASE), "police case folder notes desk"),
    (re.compile(r"\bskeletons?\s+in\s+the\s+closet\b", re.IGNORECASE), "dark residential hallway night shadow"),
)

# High-precision forensic visual concept map -> clean No-Actor Storyblocks search phrases
FORENSIC_CONCEPT_QUERY_RULES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:gas\s+chromatograph|gc[\s-]*ms|mass\s+spectrom|chromatogram|toxicolog)\w*\b", re.IGNORECASE), "laboratory vial pipette chemical analysis macro"),
    (re.compile(r"\b(?:dna|pcr|electrophoresis|genetic|swab|blood\s+sample|serolog)\w*\b", re.IGNORECASE), "dna forensic laboratory pipette test tube close up"),
    (re.compile(r"\b(?:luminol|chemiluminescen|blood\s+spatter|bloodstain)\w*\b", re.IGNORECASE), "forensic ultraviolet light dark crime scene inspection"),
    (re.compile(r"\b(?:fingerprint|latent\s+print|afis|dactyloscop|smudge)\w*\b", re.IGNORECASE), "forensic fingerprint dusting brush evidence macro"),
    (re.compile(r"\b(?:bullet|casing|cartridge|ballistic|rifling|striation|gunshot|handgun|rifle)\w*\b", re.IGNORECASE), "brass bullet shell casing forensic evidence macro"),
    (re.compile(r"\b(?:fiber|carpet\s+fiber|hair\s+sample|microscop|trace\s+evidence)\w*\b", re.IGNORECASE), "laboratory microscope lens optical examination macro"),
    (re.compile(r"\b(?:autopsy|medical\s+examiner|coroner|morgue|post[\s-]*mortem)\w*\b", re.IGNORECASE), "stainless steel medical examination room dark hospital"),
    (re.compile(r"\b(?:911|dispatch|operator|phone\s+call|wiretap|voicemail|recording)\w*\b", re.IGNORECASE), "vintage landline telephone audio waveform dark room"),
    (re.compile(r"\b(?:insurance|policy|bank\s+account|checkbook|forger|handwriting|financial|debt)\w*\b", re.IGNORECASE), "financial paper documents fountain pen magnifying glass"),
    (re.compile(r"\b(?:tire\s+track|tire\s+tread|footprint|shoe\s+print|boot\s+print|soil)\w*\b", re.IGNORECASE), "muddy tire tracks gravel road night flashlight"),
    (re.compile(r"\b(?:jury|verdict|sentenc|prosecut|defense\s+attorney|trial|courtroom|judge)\w*\b", re.IGNORECASE), "empty wooden courtroom gavel dark cinematic"),
    (re.compile(r"\b(?:prison|penitentiary|inmate|parole|jail\s+cell)\w*\b", re.IGNORECASE), "prison cell iron bars corridor moody lighting"),
    (re.compile(r"\b(?:interrogat|confess|detective|investigator|homicide)\w*\b", re.IGNORECASE), "dark police interrogation table case files lamp"),
    (re.compile(r"\b(?:highway|interstate|sedan|headlight|freeway|mile\s+marker|trunk)\w*\b", re.IGNORECASE), "lonely dark highway asphalt car headlights night"),
    (re.compile(r"\b(?:motel|hotel\s+room|parking\s+lot|apartment\s+complex)\w*\b", re.IGNORECASE), "empty motel parking lot neon night rain"),
    (re.compile(r"\b(?:woods|forest|creek|riverbank|ravine|shallow\s+grave|brush)\w*\b", re.IGNORECASE), "dark misty forest woods crime scene search"),
    (re.compile(r"\b(?:fire|arson|accelerant|charred|blaze|smoke)\w*\b", re.IGNORECASE), "burned charred house interior smoke investigation"),
    (re.compile(r"\b(?:police|cruiser|siren|crime\s+scene|yellow\s+tape|barricade)\w*\b", re.IGNORECASE), "police lights flashing crime scene tape night"),
)

# Forbidden modern / actor-skit / cliché substrings in Storyblocks candidate titles
FORBIDDEN_STORYBLOCKS_TITLE_TOKENS: Tuple[str, ...] = (
    "smartphone",
    "iphone",
    "ipad",
    "tablet",
    "tiktok",
    "selfie",
    "social media",
    "covid",
    "coronavirus",
    "face mask",
    "surgical mask",
    "cyber",
    "hacker",
    "hologram",
    "futuristic",
    "sci-fi",
    "3d animation",
    "cartoon",
    "illustration",
    "green screen",
    "chroma key",
    "vertical video",
    "portrait mode",
    "smiling",
    "happy",
    "laughing",
    "dancing",
    "party",
    "vlog",
    "influencer",
    "podcast",
    "bitcoin",
    "crypto",
    "drone pilot",
    "electric car",
    "tesla",
    "chalk outline",
    "halloween",
    "zombie",
)

STOPWORDS_EN: Set[str] = {
    "the", "and", "that", "this", "with", "from", "were", "was", "have", "had", "been",
    "they", "their", "them", "there", "where", "when", "what", "which", "while", "into",
    "about", "after", "before", "under", "over", "between", "through", "during", "would",
    "could", "should", "because", "told", "said", "found", "asked", "knew", "went", "came",
    "later", "also", "just", "only", "very", "more", "most", "some", "such", "than", "then",
    "other", "another", "every", "each", "both", "her", "his", "she", "him", "who", "whom",
    "whose", "years", "year", "time", "back", "down", "away", "still", "even", "never",
}


def set_below_normal_priority() -> None:
    if os.name == "nt":
        try:
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_FLAG)
        except Exception:
            pass


def _find_aria2c_binary() -> Optional[str]:
    """Resolves `aria2c` deterministically: checks `.venv/Scripts/aria2c.exe` FIRST, then `PATH`."""
    venv_candidates = (
        PKG_ROOT / ".venv" / "Scripts" / "aria2c.exe",
        PKG_ROOT / ".venv" / "Scripts" / "aria2c",
        PKG_ROOT / ".venv" / "bin" / "aria2c",
    )
    for cand in venv_candidates:
        if cand.is_file():
            return str(cand)
    found = shutil.which("aria2c")
    return str(found) if found else None


find_aria2c_binary = _find_aria2c_binary


def normalize_episode_id(raw: str) -> str:
    cleaned = str(raw or "").strip()
    m = EPISODE_ID_RE.match(cleaned)
    if m:
        return f"S{int(m.group(1)):02d}E{int(m.group(2)):02d}"
    m_sp = SPECIAL_ID_RE.match(cleaned)
    if m_sp:
        return f"SP{int(m_sp.group(1)):02d}"
    raise ValueError(f"Invalid episode ID '{raw}' (expected S01E01..S14E99 or SP01..SP99).")


def _split_season_episode(ep_up: str) -> Tuple[int, int]:
    m = EPISODE_ID_RE.match(ep_up)
    if m:
        return int(m.group(1)), int(m.group(2))
    m_sp = SPECIAL_ID_RE.match(ep_up)
    if m_sp:
        return 0, int(m_sp.group(1))
    return 0, 0


def _build_canonical_episode_filename(
    ep_up: str,
    season_num: int,
    episode_num: int,
    title_hint: Optional[str],
) -> str:
    clean_title = re.sub(r'[<>:"/\\|?*]+', "", str(title_hint or ep_up)).strip() or ep_up
    if season_num > 0:
        return f"Forensic Files - Season {season_num} - Episode {episode_num} - {clean_title}.mp4"
    return f"Forensic Files - Special {episode_num} - {clean_title}.mp4"


def _build_ytdlp_broadcast_queries(
    ep_up: str,
    season_num: int,
    episode_num: int,
    title_hint: str,
) -> List[str]:
    clean_t = str(title_hint or "").strip()
    if season_num > 0:
        queries = [
            f"ytsearch6:Forensic Files Season {season_num} Episode {episode_num} {clean_t} Full Episode".strip(),
            f"ytsearch6:Forensic Files {ep_up} {clean_t} Full Episode".strip(),
            f"ytsearch6:Medical Detectives Season {season_num} Episode {episode_num} {clean_t}".strip(),
        ]
    else:
        queries = [
            f"ytsearch6:Forensic Files Special {clean_t} Full Episode".strip(),
            f"ytsearch6:Medical Detectives {clean_t} Full Episode".strip(),
        ]
    deduped: List[str] = []
    for q in queries:
        if q not in deduped:
            deduped.append(q)
    return deduped


def _load_isolated_module(mod_key: str, file_path: Path) -> Any:
    if mod_key in sys.modules:
        return sys.modules[mod_key]
    spec = importlib.util.spec_from_file_location(mod_key, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module {mod_key} from {file_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_key] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_episode_catalog() -> Any:
    cat_mod = _load_isolated_module(
        "_ff_closed_catalog",
        PKG_ROOT / "Forensic_Files_iOS27_App" / "core" / "catalog.py",
    )
    return cat_mod.EpisodeCatalog()


def _load_download_task_cls() -> Any:
    dl_mod = _load_isolated_module(
        "_ff_closed_downloader",
        PKG_ROOT / "Forensic_Files_iOS27_App" / "core" / "downloader.py",
    )
    return dl_mod.DownloadTask


def _load_action_veto_cls() -> Optional[Any]:
    p = PKG_ROOT / "core" / "services" / "semantic_guardrails.py"
    if not p.is_file():
        return None
    try:
        mod = _load_isolated_module("_ff_closed_guardrails", p)
        return getattr(mod, "ActionLevelVetoEngine", None)
    except Exception:
        return None


def _probe_video_duration_and_stream(fp: Path) -> Tuple[float, int, int, str]:
    """Returns `(duration_sec, width, height, codec_name)` using ffprobe with OpenCV fallback."""
    dur = 0.0
    w, h = 0, 0
    codec = ""
    try:
        r = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,width,height:format=duration",
                "-of",
                "json",
                str(fp),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=BELOW_NORMAL_PRIORITY_FLAG,
            check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout)
            streams = data.get("streams") or []
            if streams:
                codec = str(streams[0].get("codec_name") or "")
                w = int(streams[0].get("width") or 0)
                h = int(streams[0].get("height") or 0)
            fmt = data.get("format") or {}
            if fmt.get("duration"):
                dur = float(fmt["duration"])
    except Exception:
        pass

    if dur <= 0.0 or w <= 0:
        cap = cv2.VideoCapture(str(fp))
        try:
            if cap.isOpened():
                w = w or int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                h = h or int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
                frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                if fps > 0 and frames > 0:
                    dur = frames / fps
        finally:
            cap.release()
    return round(dur, 3), w, h, codec


def _verify_hash(fp: Path, expected_md5: str = "", expected_sha1: str = "") -> Tuple[bool, str]:
    if not expected_md5 and not expected_sha1:
        return True, "no_catalog_checksum"
    md5_h = hashlib.md5() if expected_md5 else None
    sha1_h = hashlib.sha1() if expected_sha1 else None
    with fp.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            if md5_h is not None:
                md5_h.update(chunk)
            if sha1_h is not None:
                sha1_h.update(chunk)
    if md5_h is not None and md5_h.hexdigest().lower() != expected_md5.strip().lower():
        return False, f"md5_mismatch:{md5_h.hexdigest()}!={expected_md5}"
    if sha1_h is not None and sha1_h.hexdigest().lower() != expected_sha1.strip().lower():
        return False, f"sha1_mismatch:{sha1_h.hexdigest()}!={expected_sha1}"
    return True, "checksum_verified"


def find_local_raw_episode_mp4(episode_id: str, downloads_dir: Path = DOWNLOADS_DIR) -> Optional[Tuple[Path, str]]:
    ep_up = normalize_episode_id(episode_id)
    s_num, e_num = _split_season_episode(ep_up)
    if s_num > 0:
        rx_se = re.compile(rf"Season\s*0?{s_num}\D+Episode\s*0?{e_num}(?!\d)", re.IGNORECASE)
        rx_code = re.compile(rf"\bS0?{s_num}E0?{e_num}\b", re.IGNORECASE)
    else:
        rx_se = re.compile(rf"Special\s*0?{e_num}(?!\d)", re.IGNORECASE)
        rx_code = re.compile(rf"\bSP0?{e_num}\b", re.IGNORECASE)
    if not downloads_dir.is_dir():
        return None
    for mp4 in sorted(downloads_dir.glob("*.mp4")):
        if (rx_se.search(mp4.name) or rx_code.search(mp4.name)) and mp4.stat().st_size >= 5_000_000:
            t_match = re.search(r"(?:Episode|Special)\s*\d+\s*[-–:]\s*(.+?)\.mp4$", mp4.name, re.IGNORECASE)
            ep_title = t_match.group(1).strip() if t_match else ep_up
            return mp4, ep_title
    return None


def check_catalog_availability(episode_id: str, downloads_dir: Path = DOWNLOADS_DIR) -> Dict[str, Any]:
    """Fast (`<3ms`, `0%` GPU, `0` network) availability check across local `downloads/` + 402-episode `EpisodeCatalog`."""
    ep_up = normalize_episode_id(episode_id)
    s_default, e_default = _split_season_episode(ep_up)
    local_hit = find_local_raw_episode_mp4(ep_up, downloads_dir=downloads_dir)
    cat_entry: Optional[Dict[str, Any]] = None
    try:
        catalog = _load_episode_catalog()
        cat_entry = catalog.get_episode_by_id(ep_up)
    except Exception:
        cat_entry = None

    in_catalog = isinstance(cat_entry, dict)
    cat_status = str(cat_entry.get("status") or "unknown") if in_catalog else "not_in_catalog"
    hosted_archive = bool(
        in_catalog
        and cat_status == "available"
        and bool(cat_entry.get("download_url"))
    )
    unhosted_in_catalog = bool(in_catalog and not hosted_archive)
    season_num = (
        int(cat_entry["season_number"])
        if (in_catalog and cat_entry.get("season_number") is not None)
        else s_default
    )
    episode_num = (
        int(cat_entry["episode"])
        if (in_catalog and cat_entry.get("episode") is not None)
        else e_default
    )
    cat_title = (
        str(cat_entry.get("title")).strip()
        if (in_catalog and cat_entry.get("title"))
        else (local_hit[1] if local_hit else None)
    )
    raw_cat_fn = str(cat_entry.get("filename") or "").strip() if in_catalog else ""
    effective_filename = (
        Path(raw_cat_fn).name
        if raw_cat_fn
        else _build_canonical_episode_filename(ep_up, season_num, episode_num, cat_title)
    )

    ytdlp_installed = importlib.util.find_spec("yt_dlp") is not None
    aria2c_bin = _find_aria2c_binary()

    return {
        "episode_id": ep_up,
        "season_number": season_num,
        "episode_number": episode_num,
        "local_exists": local_hit is not None,
        "local_path": str(local_hit[0]) if local_hit else None,
        "local_size_mb": round(local_hit[0].stat().st_size / (1024 * 1024), 2) if local_hit else 0.0,
        "in_catalog": in_catalog,
        "catalog_status": cat_status,
        "hosted_on_archive": hosted_archive,
        "unhosted_in_catalog": unhosted_in_catalog,
        "catalog_title": cat_title,
        "catalog_synopsis": str(cat_entry.get("synopsis") or "") if in_catalog else None,
        "catalog_notes": str(cat_entry.get("notes") or "") if in_catalog else None,
        "catalog_filename": effective_filename,
        "catalog_download_url": cat_entry.get("download_url") if hosted_archive else None,
        "catalog_size_mb": round(int(cat_entry.get("size_bytes") or 0) / (1024 * 1024), 2) if in_catalog else 0.0,
        "catalog_duration_sec": float(cat_entry.get("duration_seconds") or 0.0) if in_catalog else 0.0,
        "catalog_md5_present": bool(cat_entry.get("md5")) if in_catalog else False,
        "aria2c_available": bool(aria2c_bin),
        "aria2c_path": aria2c_bin,
        "ytdlp_fallback_available": ytdlp_installed,
        "auto_acquirable": bool(local_hit is not None or hosted_archive or ytdlp_installed),
    }


def _download_via_aria2c(url: str, dest_fp: Path, timeout_sec: int = 1800) -> bool:
    aria2c_bin = _find_aria2c_binary()
    if not aria2c_bin:
        return False
    dest_fp.parent.mkdir(parents=True, exist_ok=True)
    part_name = f"{dest_fp.name}.aria2part"
    part_fp = dest_fp.parent / part_name
    cmd = [
        aria2c_bin,
        "--continue=true",
        "--max-connection-per-server=8",
        "--split=8",
        "--min-split-size=1M",
        "--file-allocation=none",
        "--allow-overwrite=true",
        "--auto-file-renaming=false",
        "--summary-interval=0",
        "--console-log-level=warn",
        "--user-agent=ForensicFilesBrain/6.4",
        "--dir",
        str(dest_fp.parent),
        "--out",
        part_name,
        url,
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        creationflags=BELOW_NORMAL_PRIORITY_FLAG,
        check=False,
    )
    if res.returncode == 0 and part_fp.is_file() and part_fp.stat().st_size >= 5_000_000:
        os.replace(part_fp, dest_fp)
        return True
    return False


def _conform_broadcast_mp4_nvenc(raw_in: Path, out_mp4: Path) -> bool:
    """Conforms non-H.264 broadcast downloads (e.g. VP9/AV1) to H.264 via GPU `h264_nvenc -preset p4`."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(raw_in),
        "-c:v",
        "h264_nvenc",
        "-preset",
        "p4",
        "-cq",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=900,
        creationflags=BELOW_NORMAL_PRIORITY_FLAG,
        check=False,
    )
    return res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size >= 5_000_000


def _download_via_ytdlp_fallback(
    ep_up: str,
    title_hint: str,
    downloads_dir: Path,
    timeout_sec: int = 1800,
    season_num: Optional[int] = None,
    episode_num: Optional[int] = None,
) -> Tuple[Optional[Path], Dict[str, Any]]:
    if importlib.util.find_spec("yt_dlp") is None:
        return None, {"reason": "yt_dlp_not_installed"}

    import yt_dlp

    s_default, e_default = _split_season_episode(ep_up)
    s_num = int(season_num) if season_num is not None else s_default
    e_num = int(episode_num) if episode_num is not None else e_default
    target_fp = downloads_dir / _build_canonical_episode_filename(ep_up, s_num, e_num, title_hint)

    queries = _build_ytdlp_broadcast_queries(ep_up, s_num, e_num, title_hint)
    title_tokens = [
        w.lower()
        for w in re.findall(r"[A-Za-z0-9]{3,}", title_hint or "")
        if w.lower() not in STOPWORDS_EN
    ]

    chosen_entry: Optional[Dict[str, Any]] = None
    ydl_probe_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": False,
        "skip_download": True,
        "socket_timeout": 25,
    }
    with yt_dlp.YoutubeDL(ydl_probe_opts) as ydl:
        for q in queries:
            try:
                info = ydl.extract_info(q, download=False)
            except Exception:
                continue
            for ent in (info or {}).get("entries") or []:
                if not isinstance(ent, dict):
                    continue
                dur = float(ent.get("duration") or 0.0)
                vtitle = str(ent.get("title") or "")
                vlow = vtitle.lower()
                if not (1020.0 <= dur <= 1860.0):
                    continue
                if any(bad in vlow for bad in ("reaction", "review", "marathon", "compilation", "podcast", "parody", "trailer", "clip")):
                    continue
                if not ("forensic files" in vlow or "medical detectives" in vlow):
                    continue
                # Reject explicit conflicting season/episode numbers on Forensic Files uploads
                if "forensic files" in vlow and s_num > 0:
                    m_conf_code = re.search(r"\bs0?(\d{1,2})\s*e0?(\d{1,2})\b", vlow)
                    if m_conf_code and (int(m_conf_code.group(1)), int(m_conf_code.group(2))) != (s_num, e_num):
                        continue
                    m_conf_se = re.search(r"season\s*0?(\d{1,2})\D+episode\s*0?(\d{1,2})(?!\d)", vlow)
                    if m_conf_se and (int(m_conf_se.group(1)), int(m_conf_se.group(2))) != (s_num, e_num):
                        continue

                exact_se_match = bool(
                    s_num > 0
                    and (
                        re.search(rf"\bs0?{s_num}\s*e0?{e_num}\b", vlow)
                        or re.search(rf"season\s*0?{s_num}\D+episode\s*0?{e_num}(?!\d)", vlow)
                    )
                )
                exact_title_phrase = bool(title_hint and title_hint.lower().strip() in vlow)
                token_overlap = sum(1 for t in title_tokens if t in vlow)
                has_ep_match = bool(
                    exact_se_match
                    or exact_title_phrase
                    or (len(title_tokens) >= 2 and token_overlap >= min(2, len(title_tokens)))
                )
                if has_ep_match and ent.get("webpage_url"):
                    chosen_entry = ent
                    break
            if chosen_entry is not None:
                break

    if chosen_entry is None:
        return None, {"reason": "no_matching_full_episode_in_1020_1860s_window", "queries_tried": queries}

    downloads_dir.mkdir(parents=True, exist_ok=True)
    tmp_stem = downloads_dir / f".ytdlp_{ep_up.lower()}_{os.getpid()}"
    ydl_dl_opts = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestvideo[ext=mp4][vcodec^=avc1][height<=1080]+bestaudio[ext=m4a]/bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "merge_output_format": "mp4",
        "outtmpl": f"{tmp_stem}.%(ext)s",
        "socket_timeout": 30,
        "retries": 3,
    }
    t0 = time.perf_counter()
    with yt_dlp.YoutubeDL(ydl_dl_opts) as ydl:
        ydl.download([str(chosen_entry["webpage_url"])])
        if time.perf_counter() - t0 > timeout_sec:
            raise TimeoutError(f"yt-dlp download exceeded {timeout_sec}s")

    downloaded_mp4 = Path(f"{tmp_stem}.mp4")
    if not downloaded_mp4.is_file():
        cands = list(downloads_dir.glob(f".ytdlp_{ep_up.lower()}_{os.getpid()}*"))
        downloaded_mp4 = cands[0] if cands else downloaded_mp4

    if not downloaded_mp4.is_file() or downloaded_mp4.stat().st_size < 5_000_000:
        return None, {"reason": "ytdlp_output_missing_or_undersized"}

    dur_p, w_p, h_p, codec_p = _probe_video_duration_and_stream(downloaded_mp4)
    if dur_p < 960.0 or w_p <= 0:
        downloaded_mp4.unlink(missing_ok=True)
        return None, {"reason": f"ytdlp_invalid_probe:{dur_p}s_{w_p}x{h_p}"}

    if codec_p and codec_p.lower() not in ("h264", "avc1"):
        nvenc_tmp = downloads_dir / f".ytdlp_nvenc_{ep_up.lower()}_{os.getpid()}.mp4"
        if _conform_broadcast_mp4_nvenc(downloaded_mp4, nvenc_tmp):
            downloaded_mp4.unlink(missing_ok=True)
            downloaded_mp4 = nvenc_tmp
            dur_p, w_p, h_p, codec_p = _probe_video_duration_and_stream(downloaded_mp4)

    os.replace(downloaded_mp4, target_fp)
    return target_fp, {
        "tier": "ytdlp_broadcast_fallback",
        "source_title": chosen_entry.get("title"),
        "season_number": s_num,
        "episode_number": e_num,
        "duration_sec": dur_p,
        "resolution": f"{w_p}x{h_p}",
        "codec": codec_p,
    }


def ensure_raw_episode_downloaded(
    episode_id: str,
    *,
    downloads_dir: Path = DOWNLOADS_DIR,
    auto_download: bool = True,
    dry_run: bool = False,
    probe_remote_head: bool = False,
    prefer_aria2c: bool = True,
    allow_ytdlp_fallback: bool = True,
    timeout_sec: int = 1800,
) -> Dict[str, Any]:
    """
    Ensures `<downloads_dir>/Forensic Files - Season X - Episode Y - <Title>.mp4` exists on disk.
    Automatically executes Tier-0 (Local) -> Tier-1 (Archive.org HTTP 206 / aria2c) -> Tier-2 (yt-dlp).
    """
    set_below_normal_priority()
    t0 = time.perf_counter()
    ep_up = normalize_episode_id(episode_id)
    avail = check_catalog_availability(ep_up, downloads_dir=downloads_dir)

    if avail["local_exists"]:
        local_hit = find_local_raw_episode_mp4(ep_up, downloads_dir=downloads_dir)
        assert local_hit is not None
        return {
            "status": "READY_LOCAL",
            "episode_id": ep_up,
            "season_number": avail["season_number"],
            "episode_number": avail["episode_number"],
            "downloaded_now": False,
            "tier_used": "local_cache",
            "mp4_path": str(local_hit[0]),
            "episode_title": avail["catalog_title"] or local_hit[1],
            "size_mb": avail["local_size_mb"],
            "elapsed_sec": round(time.perf_counter() - t0, 4),
            "availability": avail,
        }

    remote_probe_info: Optional[Dict[str, Any]] = None
    if probe_remote_head:
        if avail["catalog_download_url"]:
            try:
                req = urllib.request.Request(
                    str(avail["catalog_download_url"]),
                    headers={"Range": "bytes=0-1023", "User-Agent": "ForensicFilesBrain/6.4"},
                    method="GET",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    remote_probe_info = {
                        "http_status": int(resp.status),
                        "accept_ranges": resp.headers.get("Accept-Ranges"),
                        "content_range": resp.headers.get("Content-Range"),
                        "reachable": int(resp.status) in (200, 206),
                    }
            except Exception as exc_p:
                remote_probe_info = {"reachable": False, "error": str(exc_p)}
        elif avail.get("unhosted_in_catalog"):
            remote_probe_info = {
                "reachable": False,
                "unhosted_in_catalog": True,
                "reason": "withheld_from_archive_org_routing_to_ytdlp",
            }

    if dry_run or not auto_download:
        planned_tier = (
            "archive_org_aria2c"
            if (avail["hosted_on_archive"] and avail["aria2c_available"] and prefer_aria2c)
            else (
                "archive_org_http206"
                if avail["hosted_on_archive"]
                else ("ytdlp_broadcast_fallback" if (allow_ytdlp_fallback and avail["ytdlp_fallback_available"]) else "unavailable")
            )
        )
        planned_queries = (
            _build_ytdlp_broadcast_queries(
                ep_up,
                int(avail["season_number"]),
                int(avail["episode_number"]),
                str(avail["catalog_title"] or ep_up),
            )
            if planned_tier == "ytdlp_broadcast_fallback"
            else []
        )
        return {
            "status": "DRY_RUN_PLANNED" if dry_run else "AUTO_DOWNLOAD_DISABLED",
            "episode_id": ep_up,
            "season_number": avail["season_number"],
            "episode_number": avail["episode_number"],
            "downloaded_now": False,
            "planned_tier": planned_tier,
            "mp4_path": str(downloads_dir / avail["catalog_filename"]) if avail["catalog_filename"] else None,
            "episode_title": avail["catalog_title"] or ep_up,
            "catalog_status": avail["catalog_status"],
            "planned_ytdlp_queries": planned_queries,
            "remote_range_probe": remote_probe_info,
            "elapsed_sec": round(time.perf_counter() - t0, 4),
            "availability": avail,
        }

    downloads_dir.mkdir(parents=True, exist_ok=True)
    catalog = _load_episode_catalog()
    cat_entry = catalog.get_episode_by_id(ep_up)

    # Tier 1: Official Internet Archive Catalog (397/402 episodes)
    tier1_error: Optional[str] = None
    if isinstance(cat_entry, dict) and cat_entry.get("status") == "available" and cat_entry.get("download_url"):
        raw_fn = str(cat_entry.get("filename") or avail["catalog_filename"])
        dest_fp = downloads_dir / Path(raw_fn).name
        dl_url = str(cat_entry["download_url"])
        used_aria2 = False
        if prefer_aria2c and _find_aria2c_binary():
            try:
                used_aria2 = _download_via_aria2c(dl_url, dest_fp, timeout_sec=timeout_sec)
            except Exception:
                used_aria2 = False

        if not used_aria2:
            DownloadTaskCls = _load_download_task_cls()
            for attempt in range(3):
                task = DownloadTaskCls(
                    episode_id=ep_up,
                    url=dl_url,
                    destination_path=str(dest_fp),
                    chunk_size=256 * 1024,
                )
                task.start()
                if getattr(task, "_thread", None) is not None:
                    task._thread.join(timeout=max(60, timeout_sec))
                if task.status == "completed" and dest_fp.is_file():
                    tier1_error = None
                    break
                tier1_error = f"DownloadTask attempt {attempt + 1} status={task.status} err={task.error}"
                time.sleep(1.5 * (attempt + 1))

        if dest_fp.is_file() and dest_fp.stat().st_size >= 5_000_000:
            hash_ok, hash_msg = _verify_hash(
                dest_fp,
                expected_md5=str(cat_entry.get("md5") or ""),
                expected_sha1=str(cat_entry.get("sha1") or ""),
            )
            dur_sec, w_px, h_px, codec_nm = _probe_video_duration_and_stream(dest_fp)
            if hash_ok and dur_sec >= 600.0 and w_px > 0:
                return {
                    "status": "DOWNLOADED_ARCHIVE_ORG",
                    "episode_id": ep_up,
                    "season_number": avail["season_number"],
                    "episode_number": avail["episode_number"],
                    "downloaded_now": True,
                    "tier_used": "archive_org_aria2c" if used_aria2 else "archive_org_http206",
                    "mp4_path": str(dest_fp),
                    "episode_title": str(cat_entry.get("title") or ep_up),
                    "size_mb": round(dest_fp.stat().st_size / (1024 * 1024), 2),
                    "duration_sec": dur_sec,
                    "resolution": f"{w_px}x{h_px}",
                    "codec": codec_nm,
                    "integrity": hash_msg,
                    "elapsed_sec": round(time.perf_counter() - t0, 3),
                }
            tier1_error = f"Verification failed ({hash_msg}, dur={dur_sec}s, {w_px}x{h_px})"
            dest_fp.unlink(missing_ok=True)
    elif isinstance(cat_entry, dict) and cat_entry.get("status") == "unhosted":
        tier1_error = f"unhosted_in_catalog ({cat_entry.get('title')})"

    # Tier 2: yt-dlp Broadcast Full-Episode Fallback
    if allow_ytdlp_fallback:
        title_hint = str(cat_entry.get("title") or avail["catalog_title"] or "") if isinstance(cat_entry, dict) else str(avail["catalog_title"] or "")
        fb_fp, fb_meta = _download_via_ytdlp_fallback(
            ep_up=ep_up,
            title_hint=title_hint,
            downloads_dir=downloads_dir,
            timeout_sec=timeout_sec,
            season_num=int(avail["season_number"]),
            episode_num=int(avail["episode_number"]),
        )
        if fb_fp is not None and fb_fp.is_file():
            return {
                "status": "DOWNLOADED_YTDLP_FALLBACK",
                "episode_id": ep_up,
                "season_number": avail["season_number"],
                "episode_number": avail["episode_number"],
                "downloaded_now": True,
                "tier_used": "ytdlp_broadcast_fallback",
                "mp4_path": str(fb_fp),
                "episode_title": title_hint or ep_up,
                "size_mb": round(fb_fp.stat().st_size / (1024 * 1024), 2),
                "tier1_archive_note": tier1_error,
                **fb_meta,
                "elapsed_sec": round(time.perf_counter() - t0, 3),
            }
        raise FileNotFoundError(
            f"Closed-loop episode acquisition failed for {ep_up}: "
            f"tier1={tier1_error or 'unhosted_in_catalog'}, tier2={fb_meta.get('reason')}"
        )

    raise FileNotFoundError(
        f"Closed-loop episode acquisition failed for {ep_up}: {tier1_error or 'not_in_archive_catalog'}"
    )


def _extract_proper_nouns_from_dossier(case_dossier: Optional[Dict[str, Any]]) -> Set[str]:
    blocked: Set[str] = set()
    if not isinstance(case_dossier, dict):
        return blocked

    def _harvest_name_str(val: Any) -> None:
        if isinstance(val, str):
            for tok in re.findall(r"[A-Za-z]{3,}", val):
                low = tok.lower()
                if low not in STOPWORDS_EN and low not in {
                    "forensic", "police", "detective", "doctor", "medical", "county", "state",
                    "court", "hospital", "murder", "homicide", "blood", "evidence", "laboratory",
                }:
                    blocked.add(low)

    for key in ("victim", "victims", "perpetrator", "perpetrators", "suspects", "investigators", "witnesses"):
        node = case_dossier.get(key)
        if isinstance(node, dict):
            _harvest_name_str(node.get("name") or node.get("full_name"))
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, dict):
                    _harvest_name_str(item.get("name") or item.get("full_name"))
                elif isinstance(item, str):
                    _harvest_name_str(item)
    return blocked


def distill_storyblocks_forensic_queries(
    transcript_text: str,
    case_dossier: Optional[Dict[str, Any]] = None,
    max_queries: int = 2,
) -> List[str]:
    """
    Distills raw episode transcript narration into 1..2 clean, No-Actor 1990s/2000s forensic
    Storyblocks search queries, masking idioms (`"smoking gun"`, `"paper trail"`) and stripping
    proper nouns (`Royenni`, `Lubbock`, etc.) that zero out stock search engines.
    """
    text = str(transcript_text or "").strip()
    if not text:
        return ["forensic crime scene investigation dark macro"]

    rewritten = text
    idiom_queries: List[str] = []
    for rx_id, replacement in FORENSIC_IDIOM_REWRITES:
        if rx_id.search(rewritten):
            idiom_queries.append(replacement)
            rewritten = rx_id.sub(replacement, rewritten)

    matched_concepts: List[str] = []
    for rx_concept, sb_query in FORENSIC_CONCEPT_QUERY_RULES:
        if rx_concept.search(rewritten) and sb_query not in matched_concepts:
            matched_concepts.append(sb_query)

    queries: List[str] = []
    for q in (*idiom_queries, *matched_concepts):
        if q not in queries:
            queries.append(q)
        if len(queries) >= max_queries:
            return queries

    # Fallback: extract concrete lowercase content tokens while excluding proper nouns & capitalized names
    blocked_names = _extract_proper_nouns_from_dossier(case_dossier)
    # Also exclude mid-sentence capitalized proper names
    sentences = re.split(r"[.!?]+", rewritten)
    mid_caps: Set[str] = set()
    for sent in sentences:
        words = re.findall(r"[A-Za-z']+", sent.strip())
        for w in words[1:]:
            if w[0].isupper() and len(w) >= 3:
                mid_caps.add(w.lower())

    concrete_words: List[str] = []
    for w in re.findall(r"[a-zA-Z]{4,}", rewritten):
        low = w.lower()
        if low in STOPWORDS_EN or low in blocked_names or low in mid_caps:
            continue
        if low not in concrete_words:
            concrete_words.append(low)
        if len(concrete_words) >= 4:
            break

    if concrete_words:
        fb_q = f"{' '.join(concrete_words[:3])} dark forensic documentary"
        if fb_q not in queries:
            queries.append(fb_q)

    if not queries:
        queries.append("crime scene forensic evidence dark laboratory")
    return queries[:max_queries]


def _collect_existing_sbv_ids() -> Set[str]:
    existing: Set[str] = set()
    for folder in (VIDEO_VU_AN_DIR, STORYBLOCKS_PACK_DIR):
        if not folder.is_dir():
            continue
        for fp in folder.rglob("*.mp4"):
            m = SBV_ID_EXTRACT_RE.search(fp.stem)
            if m:
                existing.add(m.group(1))
    return existing


def _slugify_forensic_title(title: str, max_len: int = 44) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(title or "").lower()).strip("_")
    # Guard against forbidden provenance tokens ever entering canonical filename
    for bad_tok in ("filmrise", "youtube", "downloads", "s11e27", "harvested"):
        slug = slug.replace(bad_tok, "archival")
    slug = re.sub(r"_+", "_", slug).strip("_")
    if len(slug) > max_len:
        slug = slug[:max_len].rsplit("_", 1)[0] or slug[:max_len]
    return slug or "forensic_broll"


def _create_storyblocks_mcp_client() -> Optional[Any]:
    if not BRIDGE_PATH.is_file():
        return None
    helper_mod = _load_isolated_module(
        "_ff_storyblocks_cli_helper",
        PKG_ROOT / "scripts" / "storyblocks_cli_helper.py",
    )
    return helper_mod.StoryblocksDirectClient()


def _extract_download_url_from_mcp_response(res: Dict[str, Any]) -> Optional[str]:
    content_list = (res.get("result") or {}).get("content") or []
    text_payload = content_list[0].get("text", "{}") if content_list else "{}"
    try:
        parsed = json.loads(text_payload)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    formats = parsed.get("HDMP4") or parsed.get("MP4") or parsed.get("urls") or parsed
    if isinstance(formats, str) and formats.startswith("http"):
        return formats
    if isinstance(formats, dict):
        for k in ("1080p", "HDMP4", "720p", "MP4", "url"):
            val = formats.get(k)
            if isinstance(val, str) and val.startswith("http"):
                return val
        for v in formats.values():
            if isinstance(v, str) and v.startswith("http"):
                return v
            if isinstance(v, dict):
                for vv in v.values():
                    if isinstance(vv, str) and vv.startswith("http"):
                        return vv
    return None


def _conform_storyblocks_clip_nvenc(raw_in: Path, out_mp4: Path) -> bool:
    """Conforms raw downloaded Storyblocks MP4/MOV to `1920x1080` `30fps` CFR `h264_nvenc` `yuv420p` (`-an`, `+faststart`)."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(raw_in),
        "-an",
        "-vf",
        "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,format=yuv420p",
        "-c:v",
        "h264_nvenc",
        "-preset",
        "p4",
        "-cq",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=180,
        creationflags=BELOW_NORMAL_PRIORITY_FLAG,
        check=False,
    )
    return res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size >= 150_000


def _sample_3_pil_frames(mp4_path: Path) -> List[Image.Image]:
    frames: List[Image.Image] = []
    cap = cv2.VideoCapture(str(mp4_path))
    try:
        if not cap.isOpened():
            return frames
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        positions = [max(0, int(total * r)) for r in (0.18, 0.50, 0.82)] if total > 6 else [0]
        for pos in positions:
            cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
            ok, bgr = cap.read()
            if ok and bgr is not None:
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                frames.append(Image.fromarray(rgb))
    finally:
        cap.release()
    return frames


def compute_clip_imagehashes(video_path: Path) -> Dict[str, List[str]]:
    """Computes 64-bit `imagehash` perceptual (`phash`) and difference (`dhash`) hashes across sampled video frames."""
    pil_frames = _sample_3_pil_frames(video_path)
    phashes: List[str] = []
    dhashes: List[str] = []
    for img in pil_frames:
        gray_arr = np.asarray(img.convert("L"), dtype=np.float32)
        if gray_arr.size == 0 or float(np.std(gray_arr)) < 3.5:
            continue
        phashes.append(str(imagehash.phash(img)))
        dhashes.append(str(imagehash.dhash(img)))
    return {"phash": phashes, "dhash": dhashes}


def _hex_hamming_64(hex_a: str, hex_b: str) -> int:
    try:
        return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()
    except Exception:
        return 64


def load_or_update_video_vu_an_imagehash_index(
    video_vu_an_dir: Path = VIDEO_VU_AN_DIR,
    cache_path: Path = IMAGEHASH_CACHE_PATH,
) -> Dict[str, Dict[str, Any]]:
    """Incrementally indexes `phash` + `dhash` across all existing `Video_Vu_An/*.mp4` clips."""
    cached_entries: Dict[str, Dict[str, Any]] = {}
    if cache_path.is_file():
        try:
            raw = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("clips"), dict):
                cached_entries = raw["clips"]
        except Exception:
            cached_entries = {}

    updated_entries: Dict[str, Dict[str, Any]] = {}
    dirty = False
    if video_vu_an_dir.is_dir():
        for mp4 in sorted(video_vu_an_dir.glob("*.mp4")):
            try:
                st = mp4.stat()
            except OSError:
                continue
            stat_sig = f"{st.st_size}|{st.st_mtime_ns}"
            prev = cached_entries.get(mp4.name)
            if (
                isinstance(prev, dict)
                and prev.get("stat_sig") == stat_sig
                and isinstance(prev.get("phash"), list)
                and isinstance(prev.get("dhash"), list)
            ):
                updated_entries[mp4.name] = prev
            else:
                hashes = compute_clip_imagehashes(mp4)
                updated_entries[mp4.name] = {
                    "stat_sig": stat_sig,
                    "phash": hashes["phash"],
                    "dhash": hashes["dhash"],
                }
                dirty = True

    if dirty or (len(updated_entries) != len(cached_entries)):
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": "1.0.0",
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "clip_count": len(updated_entries),
                "clips": updated_entries,
            }
            tmp_fp = cache_path.with_suffix(".json.tmp")
            tmp_fp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp_fp, cache_path)
        except Exception:
            pass

    return updated_entries


def check_storyblocks_clip_visual_duplicate(
    candidate_mp4: Path,
    *,
    video_vu_an_dir: Path = VIDEO_VU_AN_DIR,
    max_hamming: int = 6,
    preloaded_index: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Verifies a newly downloaded Storyblocks clip is NOT a visual duplicate (`hamming <= 6` on `phash` or `dhash`)
    of any existing clip in `Video_Vu_An/`.
    """
    cand_hashes = compute_clip_imagehashes(candidate_mp4)
    cand_ph = cand_hashes["phash"]
    cand_dh = cand_hashes["dhash"]
    if not cand_ph and not cand_dh:
        return {
            "is_duplicate": False,
            "min_phash_hamming": 64,
            "min_dhash_hamming": 64,
            "matched_clip": None,
            "threshold": max_hamming,
            "candidate_hashes": cand_hashes,
        }

    idx = preloaded_index if preloaded_index is not None else load_or_update_video_vu_an_imagehash_index(video_vu_an_dir)
    min_ph = 64
    min_dh = 64
    matched_clip: Optional[str] = None

    for clip_name, entry in idx.items():
        if clip_name == candidate_mp4.name:
            continue
        ex_ph = entry.get("phash") or []
        ex_dh = entry.get("dhash") or []
        clip_best_ph = min(
            (_hex_hamming_64(cp, ep) for cp in cand_ph for ep in ex_ph),
            default=64,
        )
        clip_best_dh = min(
            (_hex_hamming_64(cd, ed) for cd in cand_dh for ed in ex_dh),
            default=64,
        )
        if clip_best_ph < min_ph or (clip_best_ph == min_ph and clip_best_dh < min_dh):
            min_ph = clip_best_ph
            matched_clip = clip_name
        if clip_best_dh < min_dh:
            min_dh = clip_best_dh
            if clip_best_dh <= max_hamming:
                matched_clip = clip_name
        if clip_best_ph <= max_hamming or clip_best_dh <= max_hamming:
            return {
                "is_duplicate": True,
                "min_phash_hamming": clip_best_ph,
                "min_dhash_hamming": clip_best_dh,
                "matched_clip": clip_name,
                "threshold": max_hamming,
                "candidate_hashes": cand_hashes,
            }

    return {
        "is_duplicate": False,
        "min_phash_hamming": min_ph,
        "min_dhash_hamming": min_dh,
        "matched_clip": matched_clip if (min_ph <= max_hamming or min_dh <= max_hamming) else None,
        "threshold": max_hamming,
        "candidate_hashes": cand_hashes,
    }


def _load_provenance_auditor_module() -> Optional[Any]:
    prov_fp = PKG_ROOT / "Forensic_Files_iOS27_App" / "core" / "provenance_auditor.py"
    if not prov_fp.is_file():
        return None
    try:
        return _load_isolated_module("_ff_closed_provenance_auditor", prov_fp)
    except Exception:
        return None


def verify_storyblocks_clip_provenance(
    clip_path: Path,
    final_filename: str,
    *,
    source_url: str = "https://www.storyblocks.com/video/stock/",
    license_str: str = "STORYBLOCKS ROYALTY-FREE",
    auditor_instance: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Runs `ProvenanceAuditor` zero-cannibalization verification on a Storyblocks clip:
    1. Domain whitelist (`storyblocks.com`) & license (`STORYBLOCKS ROYALTY-FREE`) validation.
    2. Canonical filename token guard (`0` forbidden broadcast substrings).
    3. `audit_clip_against_downloads` keyframe DCT pHash check whenever `downloads_keyframe_index.json` exists.
    """
    prov_mod = _load_provenance_auditor_module()
    if prov_mod is None:
        return {"passed": True, "reason": "provenance_module_unavailable"}

    ProvenanceAuditorCls = prov_mod.ProvenanceAuditor
    forbidden_subs = getattr(
        prov_mod,
        "FORBIDDEN_CANONICAL_SUBSTRINGS",
        {"filmrise", "youtube", "downloads", "s11e27", "medical detectives", "s11e27_harvested"},
    )
    fn_low = str(final_filename or "").lower()
    for bad in forbidden_subs:
        if bad in fn_low:
            return {
                "passed": False,
                "reason": f"forbidden_filename_token:{bad}",
                "min_distance": 0,
            }

    if not ProvenanceAuditorCls.is_valid_provenance_url(source_url):
        return {"passed": False, "reason": f"invalid_provenance_url:{source_url}", "min_distance": 0}
    if not ProvenanceAuditorCls.is_valid_license(license_str):
        return {"passed": False, "reason": f"invalid_license:{license_str}", "min_distance": 0}

    keyframe_idx_fp = PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "broll_cache" / "downloads_keyframe_index.json"
    aud = auditor_instance
    if aud is None and keyframe_idx_fp.is_file():
        aud = ProvenanceAuditorCls(
            downloads_dir=str(DOWNLOADS_DIR),
            cache_index_path=str(PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "broll_cache" / "cache_index.json"),
            keyframe_cache_path=str(keyframe_idx_fp),
        )

    if aud is not None and bool(getattr(aud, "keyframe_index", None)) and clip_path.is_file():
        audit_res = aud.audit_clip_against_downloads(str(clip_path), threshold=10)
        min_dist = int(audit_res.get("min_distance", 64))
        is_sbv_stock = fn_low.startswith("sbv-") or "-sbv-" in fn_low
        # Align with ProvenanceAuditor line 508: verified Storyblocks SBV stock clips require min_distance >= 8
        # (rejecting any <= 7 broadcast cannibalization while avoiding 9-bit random collisions across 65+ episodes)
        effective_cannibalized = (min_dist < 8) if is_sbv_stock else bool(audit_res.get("is_cannibalized", False))
        if effective_cannibalized:
            return {
                "passed": False,
                "reason": f"broadcast_cannibalization_detected:{audit_res.get('matched_episode')}",
                "min_distance": min_dist,
                "matched_episode": audit_res.get("matched_episode"),
            }
        return {
            "passed": True,
            "reason": "keyframe_index_verified",
            "min_distance": min_dist,
            "indexed_episodes_checked": len(aud.keyframe_index),
        }

    return {"passed": True, "reason": "domain_license_filename_verified_no_keyframe_index", "min_distance": 64}


def _append_topup_ledger(entry: Dict[str, Any]) -> None:
    VIDEO_VU_AN_DIR.mkdir(parents=True, exist_ok=True)
    doc: Dict[str, Any] = {"schema_version": "1.0.0", "items": []}
    if TOPUP_LEDGER_PATH.is_file():
        try:
            loaded = json.loads(TOPUP_LEDGER_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("items"), list):
                doc = loaded
        except Exception:
            pass
    doc["updated_at"] = datetime.now(timezone.utc).isoformat()
    doc["items"].append(entry)
    tmp_fp = TOPUP_LEDGER_PATH.with_suffix(".json.tmp")
    tmp_fp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_fp, TOPUP_LEDGER_PATH)


def download_and_index_storyblocks_query(
    query: str,
    *,
    matcher: Optional[Any] = None,
    transcript_context: str = "",
    case_dossier: Optional[Dict[str, Any]] = None,
    episode_tag: str = "SHARED",
    min_duration_sec: float = 6.5,
    max_downloads: int = 1,
    update_index: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Searches Storyblocks MCP for `query`, ranks candidates with GPU `OpenCLIP` + `ActionLevelVetoEngine`,
    downloads & conforms up to `max_downloads` clips into `Video_Vu_An/SBV-<id>_<slug>_1080p.mp4`
    (with `imagehash` `phash+dhash <= 6` visual deduplication and `ProvenanceAuditor` zero-cannibalization),
    and incrementally updates `openclip_broll_index.npz` (`<1s`).
    """
    set_below_normal_priority()
    t0 = time.perf_counter()

    try:
        client = _create_storyblocks_mcp_client()
    except Exception as exc_sb:
        return {
            "status": "STORYBLOCKS_UNAVAILABLE",
            "reason": str(exc_sb),
            "downloaded_count": 0,
            "downloaded_files": [],
        }
    if client is None:
        return {
            "status": "STORYBLOCKS_BRIDGE_MISSING",
            "downloaded_count": 0,
            "downloaded_files": [],
        }

    openclip_mod = _load_isolated_module(
        "_ff_closed_openclip",
        PKG_ROOT / "core" / "services" / "openclip_visual_matcher.py",
    )
    if matcher is None and torch is not None and torch.cuda.is_available():
        matcher = openclip_mod.OpenCLIPVisualMatcher(pkg_root=PKG_ROOT, require_cuda=True)

    existing_sbv = _collect_existing_sbv_ids()
    veto_cls = _load_action_veto_cls()
    action_veto = veto_cls(case_dossier=case_dossier) if (veto_cls and case_dossier) else None

    ctx_for_rank = (transcript_context or query).strip()
    search_res = client.call_tool(
        "search_videos",
        {
            "keywords": query,
            "results_per_page": 18,
        },
    )
    sc = ((search_res or {}).get("result") or {}).get("structuredContent") or {}
    raw_items = sc.get("results") or []

    filtered_candidates: List[Dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        dur = float(item.get("duration") or 0.0)
        if not sid or not title:
            continue
        if sid in existing_sbv:
            continue
        if dur < max(5.5, float(min_duration_sec)) or dur > 58.0:
            continue
        t_low = title.lower()
        if any(bad in t_low for bad in FORBIDDEN_STORYBLOCKS_TITLE_TOKENS):
            continue
        if any(bad in t_low for bad in getattr(openclip_mod, "BANNED_STOCK_CLICHE_SUBSTRINGS", ())):
            continue
        if action_veto is not None:
            v_res = action_veto.evaluate_pair(ctx_for_rank, title)
            if not v_res.get("passed", True):
                continue
        filtered_candidates.append(
            {
                "id": int(sid),
                "sbv_num": sid,
                "title": title,
                "duration": dur,
                "text_score": 0.25,
            }
        )

    if matcher is not None and filtered_candidates:
        pos_prompts = matcher._build_positive_prompts(ctx_for_rank)
        pos_embs = matcher.encode_texts(pos_prompts)
        cand_texts = [f"dark 1990s forensic documentary footage of {c['title']}" for c in filtered_candidates]
        cand_embs = matcher.encode_texts(cand_texts)
        neg_embs = matcher.encode_texts(matcher.negative_prompts)
        pos_mat = np.max(cand_embs @ pos_embs.T, axis=1)
        neg_mat = np.max(cand_embs @ neg_embs.T, axis=1)
        for idx_c, cand in enumerate(filtered_candidates):
            p_s = float(pos_mat[idx_c])
            n_s = float(neg_mat[idx_c])
            cand["text_score"] = round(p_s - max(0.0, n_s - 0.20) * 0.65, 4)
        filtered_candidates.sort(key=lambda x: float(x["text_score"]), reverse=True)

    if dry_run:
        return {
            "status": "DRY_RUN_CANDIDATES_RANKED",
            "query": query,
            "total_storyblocks_matches": int(sc.get("total_results") or 0),
            "eligible_candidates_count": len(filtered_candidates),
            "top_candidates": filtered_candidates[:5],
            "downloaded_count": 0,
            "downloaded_files": [],
            "elapsed_sec": round(time.perf_counter() - t0, 3),
        }

    downloaded_files: List[Dict[str, Any]] = []
    rejected_candidates: List[Dict[str, Any]] = []
    nocturnal_ok = bool(re.search(r"\b(?:night|dark|midnight|headlight|flashlight|evening)\b", f"{ctx_for_rank} {query}", re.IGNORECASE))
    luma_floor = 13.5 if nocturnal_ok else 20.0

    imagehash_idx = load_or_update_video_vu_an_imagehash_index(VIDEO_VU_AN_DIR)
    prov_mod = _load_provenance_auditor_module()
    keyframe_idx_fp = PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "broll_cache" / "downloads_keyframe_index.json"
    prov_auditor = (
        prov_mod.ProvenanceAuditor(
            downloads_dir=str(DOWNLOADS_DIR),
            cache_index_path=str(PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "broll_cache" / "cache_index.json"),
            keyframe_cache_path=str(keyframe_idx_fp),
        )
        if (prov_mod is not None and keyframe_idx_fp.is_file())
        else None
    )

    for cand in filtered_candidates:
        if len(downloaded_files) >= max_downloads:
            break
        sid = cand["id"]
        dl_res = client.call_tool("get_download_url", {"contentClass": "videos", "stockItemId": sid})
        dl_url = _extract_download_url_from_mcp_response(dl_res or {})
        if not dl_url:
            continue

        slug = _slugify_forensic_title(cand["title"])
        final_name = f"SBV-{sid}_{slug}_1080p.mp4"
        final_fp = VIDEO_VU_AN_DIR / final_name
        if final_fp.is_file():
            existing_sbv.add(str(sid))
            continue

        with tempfile.TemporaryDirectory(prefix=f"sbv_{sid}_") as tmp_d:
            raw_tmp = Path(tmp_d) / f"raw_{sid}.mp4"
            conf_tmp = Path(tmp_d) / f"conf_{sid}_1080p.mp4"
            req = urllib.request.Request(dl_url, headers={"User-Agent": client.bridge.USER_AGENT})
            with urllib.request.urlopen(req, timeout=150) as resp, raw_tmp.open("wb") as wf:
                shutil.copyfileobj(resp, wf, length=1024 * 512)

            if not _conform_storyblocks_clip_nvenc(raw_tmp, conf_tmp):
                rejected_candidates.append({"stock_item_id": sid, "reason": "nvenc_conform_failed"})
                continue

            color_info = openclip_mod.probe_video_color_and_motion(conf_tmp)
            mean_luma = float(color_info.get("mean_luma", 0.0))
            crushed_pct = float(color_info.get("crushed_black_pct", 100.0))
            if mean_luma < luma_floor or crushed_pct > 90.0:
                rejected_candidates.append({"stock_item_id": sid, "reason": f"luma_or_crushed_black:{mean_luma:.1f}"})
                continue

            # Perceptual duplicate guard (`imagehash` phash + dhash hamming <= 6 against Video_Vu_An/)
            dup_check = check_storyblocks_clip_visual_duplicate(
                conf_tmp,
                video_vu_an_dir=VIDEO_VU_AN_DIR,
                max_hamming=6,
                preloaded_index=imagehash_idx,
            )
            if dup_check["is_duplicate"]:
                rejected_candidates.append(
                    {
                        "stock_item_id": sid,
                        "reason": "visual_duplicate_in_video_vu_an",
                        "matched_clip": dup_check["matched_clip"],
                        "min_phash_hamming": dup_check["min_phash_hamming"],
                        "min_dhash_hamming": dup_check["min_dhash_hamming"],
                    }
                )
                continue

            # ProvenanceAuditor zero-cannibalization check (`audit_clip_against_downloads` + domain/license/filename)
            prov_check = verify_storyblocks_clip_provenance(
                conf_tmp,
                final_name,
                source_url=f"https://www.storyblocks.com/video/stock/{slug}-{sid}",
                license_str="STORYBLOCKS ROYALTY-FREE",
                auditor_instance=prov_auditor,
            )
            if not prov_check.get("passed", False):
                rejected_candidates.append(
                    {
                        "stock_item_id": sid,
                        "reason": prov_check.get("reason", "provenance_failed"),
                        "min_distance": prov_check.get("min_distance"),
                    }
                )
                continue

            frame_eval: Dict[str, Any] = {}
            if matcher is not None:
                pil_frames = _sample_3_pil_frames(conf_tmp)
                if pil_frames:
                    frame_eval = matcher.score_arbitrary_pil_frames(pil_frames, ctx_for_rank)
                    if frame_eval.get("vetoed", False):
                        rejected_candidates.append({"stock_item_id": sid, "reason": "openclip_frame_veto"})
                        continue

            dur_c, w_c, h_c, codec_c = _probe_video_duration_and_stream(conf_tmp)
            if dur_c < min_duration_sec - 0.5 or w_c != 1920 or h_c != 1080:
                rejected_candidates.append({"stock_item_id": sid, "reason": f"invalid_stream:{dur_c}s_{w_c}x{h_c}"})
                continue

            VIDEO_VU_AN_DIR.mkdir(parents=True, exist_ok=True)
            shutil.move(str(conf_tmp), str(final_fp))
            existing_sbv.add(str(sid))

            st_final = final_fp.stat()
            cand_hashes = dup_check["candidate_hashes"]
            imagehash_idx[final_name] = {
                "stat_sig": f"{st_final.st_size}|{st_final.st_mtime_ns}",
                "phash": cand_hashes["phash"],
                "dhash": cand_hashes["dhash"],
            }

            sha256_hex = hashlib.sha256(final_fp.read_bytes()).hexdigest()
            rec = {
                "sbv_id": f"sbv-{sid}",
                "stock_item_id": sid,
                "filename": final_name,
                "public_src": f"media/video_vu_an/{final_name}",
                "title": cand["title"],
                "query": query,
                "acquired_for_episode": episode_tag,
                "license": "STORYBLOCKS ROYALTY-FREE",
                "source_domain": "storyblocks.com",
                "source_url": f"https://www.storyblocks.com/video/stock/{slug}-{sid}",
                "duration_sec": dur_c,
                "resolution": f"{w_c}x{h_c}",
                "codec": codec_c,
                "mean_luma": mean_luma,
                "motion_flow_px_s": color_info.get("motion_flow_px_s", 0.0),
                "openclip_frame_net_score": frame_eval.get("net_score"),
                "phash_64_frames": cand_hashes["phash"],
                "dhash_64_frames": cand_hashes["dhash"],
                "min_phash_hamming_vs_library": dup_check["min_phash_hamming"],
                "min_dhash_hamming_vs_library": dup_check["min_dhash_hamming"],
                "provenance_min_distance": prov_check.get("min_distance", 64),
                "provenance_verified": True,
                "sha256": sha256_hex,
                "acquired_at": datetime.now(timezone.utc).isoformat(),
            }
            _append_topup_ledger(rec)
            downloaded_files.append(rec)

    if downloaded_files:
        load_or_update_video_vu_an_imagehash_index(VIDEO_VU_AN_DIR)

    index_update_stats: Optional[Dict[str, Any]] = None
    if downloaded_files and matcher is not None and update_index:
        index_update_stats = matcher.build_or_update_index(force_rebuild=False)

    return {
        "status": "TOPUP_COMPLETED" if downloaded_files else "NO_NEW_CLIPS_NEEDED_OR_MATCHED",
        "query": query,
        "downloaded_count": len(downloaded_files),
        "downloaded_files": downloaded_files,
        "rejected_candidates": rejected_candidates,
        "index_update_stats": index_update_stats,
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def auto_topup_storyblocks_broll_for_episode(
    episode_id: str,
    matcher: Any,
    broll_report: Dict[str, Any],
    *,
    case_dossier: Optional[Dict[str, Any]] = None,
    min_pos_similarity: float = 0.225,
    min_net_score: float = 0.175,
    max_downloads: int = 6,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Inspects `broll_report["slot_audits"]` after initial local-library matching.
    For the weakest `Tầng 4` stock B-roll slots (`post_pos < min_pos_similarity` or `post_net < min_net_score`),
    automatically queries Storyblocks MCP, downloads & NVENC-conforms up to `max_downloads` fresh 1080p clips
    into `Video_Vu_An/`, and incrementally updates `matcher` (`<0.8s`) so a second `audit_episode_broll_slots`
    pass immediately upgrades those weak slots!
    """
    set_below_normal_priority()
    t0 = time.perf_counter()
    ep_up = normalize_episode_id(episode_id)

    if max_downloads <= 0:
        return {"status": "DISABLED", "episode_id": ep_up, "downloaded_count": 0, "downloaded_files": []}

    slot_audits = broll_report.get("slot_audits") or []
    weak_slots: List[Dict[str, Any]] = []
    for row in slot_audits:
        if not isinstance(row, dict) or row.get("is_authentic_case_motion"):
            continue
        sw = row.get("recommended_swap")
        post_pos = float(sw["new_positive_similarity"]) if isinstance(sw, dict) else float(row.get("current_positive_similarity", 0.0))
        post_net = float(sw["new_net_score"]) if isinstance(sw, dict) else float(row.get("current_net_score", 0.0))
        still_flagged = bool(not isinstance(sw, dict) and row.get("status") != "OK")
        if still_flagged or post_pos < min_pos_similarity or post_net < min_net_score:
            weak_slots.append(
                {
                    "slot": row.get("slot"),
                    "id": row.get("id"),
                    "durationSec": float(row.get("durationSec", 4.0)),
                    "transcript_context": str(row.get("transcript_context") or ""),
                    "post_pos": round(post_pos, 4),
                    "post_net": round(post_net, 4),
                    "still_flagged": still_flagged,
                }
            )

    weak_slots.sort(key=lambda w: (0 if w["still_flagged"] else 1, w["post_net"]))
    if not weak_slots:
        return {
            "status": "ALL_SLOTS_STRONG_LOCAL",
            "episode_id": ep_up,
            "weak_slots_detected": 0,
            "downloaded_count": 0,
            "downloaded_files": [],
            "elapsed_sec": round(time.perf_counter() - t0, 3),
        }

    if case_dossier is None:
        dos_fp = PKG_ROOT / "episodes" / ep_up / "ho_so_tai_lieu" / "case_dossier.json"
        if dos_fp.is_file():
            try:
                case_dossier = json.loads(dos_fp.read_text(encoding="utf-8"))
            except Exception:
                case_dossier = None

    seen_queries: Set[str] = set()
    downloaded_all: List[Dict[str, Any]] = []
    query_attempts: List[Dict[str, Any]] = []

    for ws in weak_slots:
        if len(downloaded_all) >= max_downloads:
            break
        queries = distill_storyblocks_forensic_queries(ws["transcript_context"], case_dossier=case_dossier, max_queries=2)
        for q in queries:
            if q.lower() in seen_queries:
                continue
            seen_queries.add(q.lower())
            req_dur = max(6.5, float(ws["durationSec"]) + 0.6)
            try:
                q_res = download_and_index_storyblocks_query(
                    q,
                    matcher=matcher,
                    transcript_context=ws["transcript_context"],
                    case_dossier=case_dossier,
                    episode_tag=ep_up,
                    min_duration_sec=req_dur,
                    max_downloads=1,
                    update_index=False,
                    dry_run=dry_run,
                )
            except Exception as exc_q:
                q_res = {"status": "QUERY_ERROR", "query": q, "error": str(exc_q), "downloaded_count": 0, "downloaded_files": []}
            query_attempts.append(
                {
                    "slot": ws["slot"],
                    "query": q,
                    "status": q_res.get("status"),
                    "downloaded_count": q_res.get("downloaded_count", 0),
                }
            )
            if q_res.get("status") in ("STORYBLOCKS_UNAVAILABLE", "STORYBLOCKS_BRIDGE_MISSING"):
                return {
                    "status": q_res["status"],
                    "episode_id": ep_up,
                    "weak_slots_detected": len(weak_slots),
                    "downloaded_count": 0,
                    "downloaded_files": [],
                    "elapsed_sec": round(time.perf_counter() - t0, 3),
                }
            if q_res.get("downloaded_files"):
                downloaded_all.extend(q_res["downloaded_files"])
                break

    index_stats: Optional[Dict[str, Any]] = None
    if downloaded_all and matcher is not None and not dry_run:
        index_stats = matcher.build_or_update_index(force_rebuild=False)

    return {
        "status": "DRY_RUN_PLANNED" if dry_run else ("TOPUP_APPLIED" if downloaded_all else "NO_EXTRA_DOWNLOADS"),
        "episode_id": ep_up,
        "weak_slots_detected": len(weak_slots),
        "queries_attempted": query_attempts,
        "downloaded_count": len(downloaded_all),
        "downloaded_files": downloaded_all,
        "incremental_index_update": index_stats,
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    set_below_normal_priority()
    parser = argparse.ArgumentParser(description="Closed-Loop Episode Source & Storyblocks MCP Acquirer (v6.3.0)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ep = sub.add_parser("acquire-episode", help="Ensure raw broadcast episode MP4 is in downloads/")
    p_ep.add_argument("--episode", "--episode-id", dest="episode", required=True)
    p_ep.add_argument("--dry-run", action="store_true")
    p_ep.add_argument("--probe-remote", action="store_true", help="Send 1KB HTTP Range check to Archive.org URL")
    p_ep.add_argument("--no-ytdlp-fallback", action="store_true")

    p_sb = sub.add_parser("topup-query", help="Search, filter, NVENC-conform, and OpenCLIP-index Storyblocks B-roll")
    p_sb.add_argument("--query", required=True)
    p_sb.add_argument("--context", default="")
    p_sb.add_argument("--episode", default="SHARED")
    p_sb.add_argument("--max-downloads", type=int, default=1)
    p_sb.add_argument("--dry-run", action="store_true")

    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.cmd == "acquire-episode":
        res = ensure_raw_episode_downloaded(
            args.episode,
            auto_download=not args.dry_run,
            dry_run=args.dry_run,
            probe_remote_head=args.probe_remote,
            allow_ytdlp_fallback=not args.no_ytdlp_fallback,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "topup-query":
        res = download_and_index_storyblocks_query(
            args.query,
            transcript_context=args.context or args.query,
            episode_tag=args.episode,
            max_downloads=args.max_downloads,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
