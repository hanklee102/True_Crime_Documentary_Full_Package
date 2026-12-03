#!/usr/bin/env python3
"""
CLI Engine for `.agents/skills/forensic-paula-zahn-marathon-builder`:
Builds and audits ~1h40m (3-Part: 1 Forensic Files + 2 Paula Zahn) or ~2h00m
(4-Part: 2 Forensic Files + 2 Paula Zahn) True Crime Marathon videos with:
1. Strict Anti-Repeat Ledger (`paula_zahn_usage_ledger.json` + `.sha256`):
   - Tier 1 (Virgin Pool First): Uses all `usage_count == 0` episodes first
     (prioritizing native 1280x720 HD sources).
   - Tier 2 (Pair-Permutation Fallback): Once all 20 episodes have `usage_count >= 1`,
     selects `(A, B)` minimizing `usage_count[A] + usage_count[B]` such that
     unordered set `{A, B}` (`min(A,B)__max(A,B)`) has NEVER been used before
     and neither `A` nor `B` appeared in the last 3 marathon builds (`cooldown >= 3`).
2. 2-Pass EBU R128 Audio Mastering (`-14.5 LUFS @ 48000 Hz AAC 192 kbps Stereo` + `0.55s` boundary fade-out).
3. Canonical output to `episodes/<EP>/thanh_pham_kiem_dinh/Forensic_Files_<EP>_Marathon_PaulaZahn.mp4`
   + 12-frame Visual Audit Contact Sheet + `ho_so_tai_lieu/marathon_paula_zahn_manifest.json`.
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
cv2.setNumThreads(2)

SUBPROC_FLAGS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000) if sys.platform == "win32" else 0


def set_below_normal_priority() -> None:
    """Sets BELOW_NORMAL_PRIORITY_CLASS (0x00004000) on Windows to avoid desktop lag."""
    if sys.platform == "win32":
        try:
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, 0x00004000)
        except Exception:
            pass


set_below_normal_priority()

WORKSPACE_ROOT = Path(__file__).resolve().parents[4]
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

PAULA_ZAHN_DIR = WORKSPACE_ROOT / "output_paula_zahn_tail"
LEDGER_PATH = PAULA_ZAHN_DIR / "paula_zahn_usage_ledger.json"
DEFAULT_RECORD_DIR = Path(r"C:\Users\hanh\Videos\record")
COOLDOWN_VIDEOS = 3

# Priority ordering of the 40 verified Paula Zahn tail episodes (Batch 1 + Batch 2):
# Native 1080p/720p HD sources first, followed by 480p/360p sources.
PAULA_ZAHN_CATALOG: List[Dict[str, str]] = [
    {"code": "S27E01", "title": "Wrong Place Wrong Time", "source_res": "1920x1080"},
    {"code": "S27E03", "title": "Dissecting a Triangle", "source_res": "1920x1080"},
    {"code": "S27E06", "title": "A Murder at Paradise Ranch", "source_res": "1920x1080"},
    {"code": "S29E09", "title": "Elusive Justice", "source_res": "1280x720"},
    {"code": "S28E09", "title": "A Knock at the Door", "source_res": "1280x720"},
    {"code": "S29E01", "title": "Edge of the Abyss", "source_res": "1280x720"},
    {"code": "S29E02", "title": "Layers of Betrayal", "source_res": "1280x720"},
    {"code": "S29E03", "title": "Caught in a Trap", "source_res": "640x360"},
    {"code": "S29E04", "title": "Unseen Danger", "source_res": "1280x720"},
    {"code": "S29E05", "title": "Through the Smoke", "source_res": "640x360"},
    {"code": "S29E06", "title": "Who Killed Katelyn", "source_res": "1280x720"},
    {"code": "S29E07", "title": "Unmasking the Truth", "source_res": "1280x720"},
    {"code": "S29E08", "title": "Two Fires One Match", "source_res": "1280x720"},
    {"code": "S29E10", "title": "Moving Target", "source_res": "640x360"},
    {"code": "S29E11", "title": "Irreparable Loss", "source_res": "640x360"},
    {"code": "S28E07", "title": "A Bridge to Disaster", "source_res": "1280x720"},
    {"code": "S28E11", "title": "Footsteps in the Night", "source_res": "1280x720"},
    {"code": "S28E12", "title": "Evil At Its Highest Point", "source_res": "1280x720"},
    {"code": "S27E02", "title": "Where He Belongs", "source_res": "1280x720"},
    {"code": "S26E01", "title": "Follow the Blood", "source_res": "852x480"},
    {"code": "S25E03", "title": "Graduation to Murder", "source_res": "852x480"},
    {"code": "S24E11", "title": "Shadows of Doubt", "source_res": "852x480"},
    {"code": "S24E12", "title": "Where is Miya", "source_res": "852x480"},
    {"code": "S24E14", "title": "A Spider Web of Tragedy", "source_res": "852x480"},
    {"code": "S28E01", "title": "A Nightmare at Dawn", "source_res": "640x360"},
    {"code": "S28E02", "title": "A Picture Worth a Thousand Words", "source_res": "640x360"},
    {"code": "S28E03", "title": "Trail of Terror", "source_res": "640x360"},
    {"code": "S28E04", "title": "Why Would Someone Shoot Amanda", "source_res": "640x360"},
    {"code": "S28E05", "title": "A Mystery in Lakeland", "source_res": "640x360"},
    {"code": "S28E06", "title": "Lost But Not Forgotten", "source_res": "640x360"},
    {"code": "S28E08", "title": "Justice for Christine", "source_res": "640x360"},
    {"code": "S28E10", "title": "A Deadly Message", "source_res": "640x360"},
    {"code": "S27E04", "title": "Shattered Dreams", "source_res": "640x360"},
    {"code": "S27E05", "title": "When the Musics Over", "source_res": "640x360"},
    {"code": "S27E07", "title": "The Bitter Truth", "source_res": "640x360"},
    {"code": "S26E06", "title": "Tragedy In Visalia", "source_res": "640x360"},
    {"code": "S24E09", "title": "Dont Open the Door", "source_res": "640x360"},
    {"code": "S24E13", "title": "The Smallest Clue", "source_res": "640x360"},
    {"code": "S24E15", "title": "A Needle in the Mud", "source_res": "640x360"},
    {"code": "S24E16", "title": "Lost Life Evidence Found", "source_res": "640x360"},
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_ep(ep: str) -> str:
    m = re.search(r"(S\d{2}E\d{2})", ep.upper())
    if not m:
        raise ValueError(f"Invalid episode code: {ep} (expected SxxExx, e.g. S14E03)")
    return m.group(1)


def make_unordered_pair_key(ep_a: str, ep_b: str) -> str:
    a, b = sorted([ep_a.upper(), ep_b.upper()])
    if a == b:
        raise ValueError(f"Part 2 and Part 3 cannot be identical ({a})!")
    return f"{a}__{b}"


def write_json_with_sha256(path: Path, payload: Dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    path.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{sha}  {path.name}\n", encoding="utf-8")
    return sha


def discover_available_pz_episodes() -> List[Dict[str, Any]]:
    catalog_map = {item["code"]: item for item in PAULA_ZAHN_CATALOG}
    discovered: List[Dict[str, Any]] = []
    seen = set()

    for item in PAULA_ZAHN_CATALOG:
        code = item["code"]
        mp4 = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{code}.mp4"
        if mp4.is_file() and mp4.stat().st_size > 10_000_000:
            discovered.append({
                "code": code,
                "title": item["title"],
                "source_res": item["source_res"],
                "path": str(mp4),
            })
            seen.add(code)

    for mp4 in sorted(PAULA_ZAHN_DIR.glob("Paula_Zahn_Tail_S*.mp4")):
        m = re.search(r"Paula_Zahn_Tail_(S\d{2}E\d{2})\.mp4$", mp4.name, re.IGNORECASE)
        if not m:
            continue
        code = m.group(1).upper()
        if code not in seen and mp4.stat().st_size > 10_000_000:
            meta = catalog_map.get(code, {"title": code, "source_res": "unknown"})
            discovered.append({
                "code": code,
                "title": meta["title"],
                "source_res": meta["source_res"],
                "path": str(mp4),
            })
            seen.add(code)

    return discovered


def load_or_init_ledger() -> Dict[str, Any]:
    avail = discover_available_pz_episodes()
    avail_codes = [item["code"] for item in avail]

    if LEDGER_PATH.is_file():
        data = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        usage_counts: Dict[str, int] = data.get("episode_usage_counts", {})
        for c in avail_codes:
            usage_counts.setdefault(c, 0)
        data["episode_usage_counts"] = usage_counts
        data.setdefault("locked_unordered_pairs", [])
        data.setdefault("allocations", {})
        data.setdefault("history", [])
        return data

    # Initialize ledger pre-seeded with S14E03 -> (S29E09, S28E09)
    usage_counts = {c: 0 for c in avail_codes}
    initial_p2 = "S29E09"
    initial_p3 = "S28E09"
    usage_counts[initial_p2] = usage_counts.get(initial_p2, 0) + 1
    usage_counts[initial_p3] = usage_counts.get(initial_p3, 0) + 1
    pair_key = make_unordered_pair_key(initial_p2, initial_p3)

    s14e03_Canonical = str(
        WORKSPACE_ROOT
        / "episodes"
        / "S14E03"
        / "thanh_pham_kiem_dinh"
        / "Forensic_Files_S14E03_Marathon_PaulaZahn.mp4"
    )
    now_iso = utc_now_iso()
    ledger: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "policy": {
            "tier_1": "VIRGIN_POOL_FIRST (usage_count == 0)",
            "tier_2": "UNORDERED_PAIR_PERMUTATION_FALLBACK ({A, B} == {B, A} banned)",
            "cooldown_videos": COOLDOWN_VIDEOS,
            "intra_video_duplicate_allowed": False,
        },
        "updated_at": now_iso,
        "episode_usage_counts": usage_counts,
        "locked_unordered_pairs": [pair_key],
        "allocations": {
            "S14E03": {
                "forensic_files_episodes": ["S14E03"],
                "part_2_paula_zahn": initial_p2,
                "part_3_paula_zahn": initial_p3,
                "unordered_pair_key": pair_key,
                "selection_tier": "PRE_SEEDED_INITIAL",
                "output_video": s14e03_Canonical,
                "allocated_at": now_iso,
            }
        },
        "history": [
            {
                "forensic_files_episode": "S14E03",
                "part_2": initial_p2,
                "part_3": initial_p3,
                "unordered_pair_key": pair_key,
                "allocated_at": now_iso,
            }
        ],
    }
    write_json_with_sha256(LEDGER_PATH, ledger)
    return ledger


def select_paula_zahn_pair(
    ff_ep: str,
    ledger: Dict[str, Any],
    force_new_pair: bool = False,
    explicit_pair: Optional[Tuple[str, str]] = None,
) -> Tuple[str, str, str]:
    """
    Returns (part_2_code, part_3_code, selection_tier).
    Strictly enforces:
    - part_2_code != part_3_code
    - unordered pair {part_2_code, part_3_code} never repeats across different Forensic Files videos
    - Tier 1: Virgin episodes (`usage_count == 0`) always used first
    - Tier 2: Unordered pair permutation with cooldown >= 3 videos
    """
    ff_norm = normalize_ep(ff_ep)
    avail = discover_available_pz_episodes()
    avail_map = {item["code"]: item for item in avail}
    ordered_codes = [item["code"] for item in avail]

    if len(ordered_codes) < 2:
        raise RuntimeError(f"Need at least 2 Paula Zahn tail videos in {PAULA_ZAHN_DIR}, found {len(ordered_codes)}")

    allocations = ledger.get("allocations", {})
    locked_pairs = set(ledger.get("locked_unordered_pairs", []))
    usage_counts: Dict[str, int] = ledger.get("episode_usage_counts", {})
    history: List[Dict[str, Any]] = ledger.get("history", [])

    # Idempotent check: if this Forensic Files episode already has an assigned pair and not forcing new
    if not force_new_pair and not explicit_pair and ff_norm in allocations:
        prev = allocations[ff_norm]
        p2 = prev["part_2_paula_zahn"]
        p3 = prev["part_3_paula_zahn"]
        if p2 in avail_map and p3 in avail_map and p2 != p3:
            return p2, p3, "EXISTING_ASSIGNED_PAIR"

    if explicit_pair is not None:
        p2, p3 = normalize_ep(explicit_pair[0]), normalize_ep(explicit_pair[1])
        if p2 == p3:
            raise ValueError(f"Explicit pair cannot repeat the same episode: {p2}")
        if p2 not in avail_map or p3 not in avail_map:
            raise ValueError(f"Explicit pair ({p2}, {p3}) not found in {PAULA_ZAHN_DIR}")
        pkey = make_unordered_pair_key(p2, p3)
        existing_key_for_ep = allocations.get(ff_norm, {}).get("unordered_pair_key")
        if pkey in locked_pairs and pkey != existing_key_for_ep:
            raise ValueError(f"Unordered pair {pkey} is already locked by a previous video!")
        return p2, p3, "EXPLICIT_PAIR"

    # Compute cooldown set from the last COOLDOWN_VIDEOS history entries (excluding current ff_norm)
    recent_entries = [h for h in history if h.get("forensic_files_episode") != ff_norm][-COOLDOWN_VIDEOS:]
    cooldown_codes = set()
    for h in recent_entries:
        cooldown_codes.add(h.get("part_2"))
        cooldown_codes.add(h.get("part_3"))

    # Tier 1: Virgin Pool (`usage_count == 0`)
    virgin_codes = [c for c in ordered_codes if usage_counts.get(c, 0) == 0]
    if len(virgin_codes) >= 2:
        p2, p3 = virgin_codes[0], virgin_codes[1]
        return p2, p3, "TIER1_VIRGIN_ZERO_REPEAT"

    # If exactly 1 virgin code remains, pair it with the least-used non-cooldown episode
    if len(virgin_codes) == 1:
        p2 = virgin_codes[0]
        candidates = [
            c for c in ordered_codes
            if c != p2
            and c not in cooldown_codes
            and make_unordered_pair_key(p2, c) not in locked_pairs
        ]
        if not candidates:
            candidates = [
                c for c in ordered_codes
                if c != p2 and make_unordered_pair_key(p2, c) not in locked_pairs
            ]
        candidates.sort(key=lambda c: (usage_counts.get(c, 0), ordered_codes.index(c)))
        if not candidates:
            raise RuntimeError("No valid unlocked pair remaining for single virgin episode!")
        return p2, candidates[0], "TIER1_HYBRID_LAST_VIRGIN"

    # Tier 2: All 20 episodes have been used at least once -> Pair-Permutation Fallback
    valid_pairs: List[Tuple[int, int, int, str, str]] = []
    for i, c1 in enumerate(ordered_codes):
        for j in range(i + 1, len(ordered_codes)):
            c2 = ordered_codes[j]
            pkey = make_unordered_pair_key(c1, c2)
            if pkey in locked_pairs:
                continue
            in_cooldown = (1 if c1 in cooldown_codes else 0) + (1 if c2 in cooldown_codes else 0)
            total_uses = usage_counts.get(c1, 0) + usage_counts.get(c2, 0)
            max_single_use = max(usage_counts.get(c1, 0), usage_counts.get(c2, 0))
            valid_pairs.append((in_cooldown, total_uses, max_single_use, c1, c2))

    if not valid_pairs:
        raise RuntimeError(
            f"All {len(locked_pairs)} unordered pairs across {len(ordered_codes)} episodes have been exhausted!"
        )

    valid_pairs.sort()
    _, _, _, best_c1, best_c2 = valid_pairs[0]
    return best_c1, best_c2, "TIER2_UNORDERED_PAIR_PERMUTATION"


def commit_pair_to_ledger(
    ff_ep: str,
    ff_episodes_list: List[str],
    p2: str,
    p3: str,
    selection_tier: str,
    output_video: Path,
) -> Dict[str, Any]:
    ledger = load_or_init_ledger()
    ff_norm = normalize_ep(ff_ep)
    pkey = make_unordered_pair_key(p2, p3)
    now_iso = utc_now_iso()

    allocations = ledger.setdefault("allocations", {})
    usage_counts = ledger.setdefault("episode_usage_counts", {})
    locked_pairs: List[str] = ledger.setdefault("locked_unordered_pairs", [])
    history: List[Dict[str, Any]] = ledger.setdefault("history", [])

    already_recorded = (
        ff_norm in allocations
        and allocations[ff_norm].get("unordered_pair_key") == pkey
    )

    if not already_recorded:
        usage_counts[p2] = usage_counts.get(p2, 0) + 1
        usage_counts[p3] = usage_counts.get(p3, 0) + 1
        if pkey not in locked_pairs:
            locked_pairs.append(pkey)
        history.append({
            "forensic_files_episode": ff_norm,
            "forensic_files_episodes": ff_episodes_list,
            "part_2": p2,
            "part_3": p3,
            "unordered_pair_key": pkey,
            "selection_tier": selection_tier,
            "allocated_at": now_iso,
        })

    allocations[ff_norm] = {
        "forensic_files_episodes": ff_episodes_list,
        "part_2_paula_zahn": p2,
        "part_3_paula_zahn": p3,
        "unordered_pair_key": pkey,
        "selection_tier": selection_tier,
        "output_video": str(output_video),
        "allocated_at": now_iso,
    }
    ledger["updated_at"] = now_iso
    write_json_with_sha256(LEDGER_PATH, ledger)
    return ledger


def resolve_forensic_files_video(ep_or_path: str) -> Path:
    cand = Path(ep_or_path)
    if cand.is_file():
        return cand.resolve()

    ep_norm = normalize_ep(ep_or_path)
    vx_dir = WORKSPACE_ROOT / "episodes" / ep_norm / "video_xuat"
    if vx_dir.is_dir():
        v65_nvenc = vx_dir / f"Forensic_Files_{ep_norm}_Remotion_NVENC.mp4"
        if v65_nvenc.is_file():
            return v65_nvenc.resolve()
        vx_cands = [
            p for p in vx_dir.glob(f"Forensic_Files_{ep_norm}_*_V4_*.mp4")
            if not any(tag in p.name for tag in ["_NoMusic", "_FreeMusic", "_Probe", "Marathon", "PaulaZahn"])
        ]
        if vx_cands:
            vx_cands.sort(key=lambda p: p.stat().st_size, reverse=True)
            return vx_cands[0].resolve()

    exact_short = DEFAULT_RECORD_DIR / f"Forensic_Files_{ep_norm}_.mp4"
    if exact_short.is_file():
        return exact_short.resolve()

    matches = sorted(
        glob.glob(str(DEFAULT_RECORD_DIR / f"Forensic_Files_{ep_norm}*.mp4")),
        key=lambda p: os.path.getmtime(p),
        reverse=True,
    )
    matches = [
        Path(m) for m in matches
        if "PaulaZahn" not in os.path.basename(m) and "Marathon" not in os.path.basename(m)
    ]
    if matches:
        return matches[0].resolve()

    raise FileNotFoundError(
        f"Could not find rendered Forensic Files video for {ep_norm} in {vx_dir} or {DEFAULT_RECORD_DIR}"
    )


def canonical_s14_output_filename(ep_norm: str, source_path: Path) -> str:
    name = source_path.name
    if name.endswith("_V4_Full.mp4"):
        return name.replace("_V4_Full.mp4", "_V4_Full16x9.mp4")
    if name.endswith("_V4_Full16.mp4"):
        return name.replace("_V4_Full16.mp4", "_V4_Full16x9.mp4")
    return name


def ffprobe_stream_info(video_path: Path, include_chapters: bool = False) -> Dict[str, Any]:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration,size,bit_rate:stream=index,codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,time_base,start_time,sample_rate,channels,duration",
    ]
    if include_chapters:
        cmd.append("-show_chapters")
    cmd.extend(["-of", "json", str(video_path)])
    return json.loads(subprocess.check_output(cmd, creationflags=SUBPROC_FLAGS))


def verify_v65_render_ready(ep_norm: str, mp4_path: Path) -> Dict[str, Any]:
    """
    Verifies a standalone Turbo V6.5 MP4 deliverable:
      - Exists with matching `output_identity_seal` (`SIZE:MTIME_NS`) in `render_verification_report.json` (`status == PASS`, `schema_version == 2.1.0`)
      - Stream parity: h264 High/1920x1080/30fps/timescale=15360, aac/48000Hz/2ch
    """
    if not mp4_path.is_file():
        raise FileNotFoundError(f"Missing V6.5 MP4 for {ep_norm}: {mp4_path}")

    rep_path = WORKSPACE_ROOT / "episodes" / ep_norm / "thanh_pham_kiem_dinh" / "render_verification_report.json"
    if not rep_path.is_file():
        raise FileNotFoundError(f"Missing render_verification_report.json for {ep_norm}: {rep_path}")

    rep = json.loads(rep_path.read_text(encoding="utf-8"))
    if rep.get("status") != "PASS":
        raise RuntimeError(f"{ep_norm} render_verification_report status={rep.get('status')!r} != 'PASS'")
    if str(rep.get("schema_version", "")) != "2.1.0":
        raise RuntimeError(f"{ep_norm} schema_version={rep.get('schema_version')!r} != '2.1.0'")

    st = mp4_path.stat()
    live_seal = f"{st.st_size}:{st.st_mtime_ns}"
    if rep.get("output_identity_seal") != live_seal:
        raise RuntimeError(
            f"{ep_norm} output_identity_seal mismatch: report={rep.get('output_identity_seal')} vs live={live_seal}"
        )

    probe = ffprobe_stream_info(mp4_path)
    v_s = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
    a_s = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v_s or not a_s:
        raise RuntimeError(f"{ep_norm} missing video or audio stream in {mp4_path}")
    if v_s.get("codec_name") != "h264" or int(v_s.get("width", 0)) != 1920 or int(v_s.get("height", 0)) != 1080:
        raise RuntimeError(f"{ep_norm} invalid video stream: {v_s}")
    if v_s.get("r_frame_rate") != "30/1" or v_s.get("time_base") != "1/15360":
        raise RuntimeError(f"{ep_norm} invalid fps/timebase: {v_s.get('r_frame_rate')} / {v_s.get('time_base')}")
    if a_s.get("codec_name") != "aac" or int(a_s.get("sample_rate", 0)) != 48000 or int(a_s.get("channels", 0)) != 2:
        raise RuntimeError(f"{ep_norm} invalid audio stream: {a_s}")

    dur = float(probe["format"]["duration"])
    v_dur = float(v_s.get("duration") or dur)
    a_dur = float(a_s.get("duration") or dur)
    return {
        "episode_id": ep_norm,
        "path": mp4_path,
        "duration_sec": dur,
        "video_duration_sec": v_dur,
        "audio_duration_sec": a_dur,
        "size_mb": round(st.st_size / (1024 * 1024), 2),
        "probe": probe,
        "report": rep,
    }


ANONYMOUS_TAIL_CASE_LABELS: List[str] = [
    "Cold Case Homicide - Trace and Ballistic Reconstruction",
    "Major Crimes Archive - Scientific Pathology and Verdict",
    "Criminal Investigation - Microscopic Fiber Evidence and Trial",
    "Homicide Case File - Toxicology and Forensic Timeline",
    "Unsolved Homicide Review - Latent Print Identification",
    "Cold Case File - Bloodstain Analysis and Prosecution",
    "Investigative Dossier - Digital Forensics and Alibi Breakdown",
    "Forensic Science Archive - Mitochondrial DNA Breakthrough",
    "Homicide Reconstruction - Arson Origin and Accelerant Lab",
    "Major Crimes File - Serology Match and Courtroom Verdict",
    "Crime Lab Archive - Toolmark Comparison and Arrest",
    "Criminal Case Review - Geographic Profiling and Evidence",
    "Investigative Archive - Autopsy Pathology and Confession",
    "Cold Case Investigation - Footwear Impression and Witness Check",
    "Homicide Dossier - Fracture Pattern and Physical Reconstruction",
    "Major Crimes Review - Gunshot Residue and Trajectory Study",
    "Crime Lab Dossier - Soil Mineralogy and Scene Linkage",
    "Forensic Case Review - Handwriting Analysis and Motive",
    "Investigative File - Time of Death and Cell Tower Audit",
    "Cold Case Dossier - Cold Storage DNA Reexamination",
    "Major Investigation - Botanical Trace and Recovery Site",
    "Criminal Case File - Vehicular Paint Transfer Analysis",
    "Forensic Pathology File - Poison Screening and Trial",
    "Homicide Archive - Acoustic Forensics and Scene Timeline",
]

_BANNED_ANONYMOUS_REGEXES = [
    re.compile(r"forensic\s*files", re.IGNORECASE),
    re.compile(r"medical\s*detectives", re.IGNORECASE),
    re.compile(r"paula\s*zahn", re.IGNORECASE),
    re.compile(r"on\s+the\s+case", re.IGNORECASE),
    re.compile(r"\bs\d{1,2}e\d{1,2}\b", re.IGNORECASE),
    re.compile(r"\bseason\s*\d+\b", re.IGNORECASE),
    re.compile(r"\bepisode\s*\d+\b", re.IGNORECASE),
]


def extract_dossier_victim_and_banned_title(ep_norm: str) -> Tuple[str, str]:
    """Extracts victim display name (normalizing dict | list | str) and broadcast title from case_dossier.json."""
    dos_path = WORKSPACE_ROOT / "episodes" / ep_norm / "ho_so_tai_lieu" / "case_dossier.json"
    if not dos_path.is_file():
        return "Investigative Case File", ""
    dos = json.loads(dos_path.read_text(encoding="utf-8"))
    v_raw = dos.get("victim")
    victim_name = ""
    if isinstance(v_raw, dict):
        victim_name = str(v_raw.get("name") or "").strip()
    elif isinstance(v_raw, list) and v_raw:
        first = v_raw[0]
        if isinstance(first, dict):
            victim_name = str(first.get("name") or "").strip()
        elif isinstance(first, str):
            victim_name = first.strip()
    elif isinstance(v_raw, str):
        victim_name = v_raw.strip()

    if not victim_name:
        case_name = str(dos.get("case_name") or "").strip()
        m_v = re.search(r"The\s+(.+?)\s+Investigation", case_name, re.IGNORECASE)
        victim_name = m_v.group(1).strip() if m_v else "Investigative Case File"

    broadcast_title = str(dos.get("broadcast_episode_title") or "").strip()
    return victim_name, broadcast_title


def escape_ffmetadata_value(val: str) -> str:
    """Escapes FFMETADATA1 special characters (`\\`, `=`, `;`, `#`, newline)."""
    return (
        val.replace("\\", "\\\\")
        .replace("=", "\\=")
        .replace(";", "\\;")
        .replace("#", "\\#")
        .replace("\r", " ")
        .replace("\n", "\\\n")
    )


def assert_anonymous_chapter_label(
    label: str,
    extra_banned_titles: Optional[List[str]] = None,
) -> None:
    """Enforces Master Invariant #10 (`zero_onscreen_episode_id_and_title_leak`) on chapter/container titles."""
    for pat in _BANNED_ANONYMOUS_REGEXES:
        if pat.search(label):
            raise ValueError(f"Anonymous chapter/title leak ({pat.pattern!r}) in: {label!r}")
    norm_label = re.sub(r"\s+", " ", label.lower()).strip()
    banned_pool = [item["title"] for item in PAULA_ZAHN_CATALOG] + list(extra_banned_titles or [])
    for bt in banned_pool:
        bt_clean = re.sub(r"\s+", " ", str(bt or "").lower()).strip()
        if bt_clean and len(bt_clean) >= 4:
            if re.search(rf"(?<![a-z0-9]){re.escape(bt_clean)}(?![a-z0-9])", norm_label):
                raise ValueError(f"Broadcast episode title leak ({bt!r}) in chapter label: {label!r}")


def build_anonymous_4chapter_ffmetadata(
    ff1: str,
    ff2: str,
    pz1: str,
    pz2: str,
    d1: float,
    d2: float,
    d3: float,
    d4: float,
    output_meta_path: Optional[Path] = None,
    extra_banned_titles: Optional[List[str]] = None,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Constructs BOM-free FFMETADATA1 document with 4 contiguous anonymous case chapters.
    Zero brand names, episode codes, or broadcast titles are permitted.
    """
    v1, bt1 = extract_dossier_victim_and_banned_title(ff1)
    v2, bt2 = extract_dossier_victim_and_banned_title(ff2)

    pool_n = len(ANONYMOUS_TAIL_CASE_LABELS)
    idx_pz1 = int(hashlib.md5(f"PZ1:{pz1}".encode("utf-8")).hexdigest(), 16) % pool_n
    idx_pz2 = int(hashlib.md5(f"PZ2:{pz2}".encode("utf-8")).hexdigest(), 16) % pool_n
    if idx_pz2 == idx_pz1:
        idx_pz2 = (idx_pz2 + 1) % pool_n

    container_title = "True Crime Documentary - 4-Case Investigative Archive"
    t1 = f"Case 1: The {v1} Investigation"
    t2 = f"Case 2: The {v2} Investigation"
    t3 = f"Case 3: {ANONYMOUS_TAIL_CASE_LABELS[idx_pz1]}"
    t4 = f"Case 4: {ANONYMOUS_TAIL_CASE_LABELS[idx_pz2]}"

    all_banned = list(extra_banned_titles or [])
    for bt in (bt1, bt2):
        if bt:
            all_banned.append(bt)

    assert_anonymous_chapter_label(container_title, all_banned)
    for t in (t1, t2, t3, t4):
        assert_anonymous_chapter_label(t, all_banned)

    c1_start = 0
    c1_end = int(round(d1 * 1000))
    c2_start = c1_end
    c2_end = int(round((d1 + d2) * 1000))
    c3_start = c2_end
    c3_end = int(round((d1 + d2 + d3) * 1000))
    c4_start = c3_end
    c4_end = int(round((d1 + d2 + d3 + d4) * 1000))

    chapters = [
        {"index": 1, "start_ms": c1_start, "end_ms": c1_end, "title": t1},
        {"index": 2, "start_ms": c2_start, "end_ms": c2_end, "title": t2},
        {"index": 3, "start_ms": c3_start, "end_ms": c3_end, "title": t3},
        {"index": 4, "start_ms": c4_start, "end_ms": c4_end, "title": t4},
    ]

    lines = [
        ";FFMETADATA1",
        f"title={escape_ffmetadata_value(container_title)}",
        "",
    ]
    for ch in chapters:
        lines.extend([
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={ch['start_ms']}",
            f"END={ch['end_ms']}",
            f"title={escape_ffmetadata_value(ch['title'])}",
            "",
        ])

    content = "\n".join(lines)
    if output_meta_path is not None:
        output_meta_path.parent.mkdir(parents=True, exist_ok=True)
        # Strict BOM-free UTF-8
        output_meta_path.write_bytes(content.encode("utf-8"))
    return content, chapters


def normalize_forensic_video_audio_48k(input_mp4: Path, out_mp4: Path) -> Dict[str, Any]:
    """
    Normalizes a Forensic Files video's audio track via 2-pass EBU R128 to
    -14.5 LUFS, True Peak <= -2.5 dBTP, 48000 Hz Stereo AAC 192k with 0.55s end fade-out,
    while stream-copying the H.264 video track.
    """
    info = ffprobe_stream_info(input_mp4)
    dur = float(info["format"]["duration"])
    a_streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if not a_streams:
        raise RuntimeError(f"No audio stream found in {input_mp4}")

    print(f"  [Audio Pass 1] Measuring EBU R128 loudness of {input_mp4.name} ({dur:.2f}s)...")
    cmd_p1 = [
        "ffmpeg", "-y", "-hide_banner",
        "-i", str(input_mp4), "-vn",
        "-af", "loudnorm=I=-14.5:TP=-2.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    res1 = subprocess.run(cmd_p1, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=SUBPROC_FLAGS)
    m_json = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", res1.stderr)
    if not m_json:
        raise RuntimeError(f"Failed to parse loudnorm stats for {input_mp4.name}:\n{res1.stderr[-800:]}")
    ln_stats = json.loads(m_json.group(0))

    fade_start = max(0.0, dur - 0.60)
    af_pass2 = (
        f"loudnorm=I=-14.5:TP=-2.5:LRA=11:"
        f"measured_I={ln_stats['input_i']}:"
        f"measured_TP={ln_stats['input_tp']}:"
        f"measured_LRA={ln_stats['input_lra']}:"
        f"measured_thresh={ln_stats['input_thresh']}:"
        f"offset={ln_stats['target_offset']}:linear=true,"
        f"aresample=48000,"
        f"afade=t=out:st={fade_start:.2f}:d=0.55"
    )
    print(
        f"  [Audio Pass 2] Normalizing {input_mp4.name}: "
        f"{ln_stats['input_i']} LUFS -> -14.5 LUFS @ 48000 Hz AAC 192k..."
    )
    cmd_p2 = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(input_mp4),
        "-c:v", "copy",
        "-video_track_timescale", "15360",
        "-af", af_pass2,
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{dur:.3f}",
        str(out_mp4),
    ]
    subprocess.run(cmd_p2, check=True, creationflags=SUBPROC_FLAGS)
    return {
        "input_path": str(input_mp4),
        "duration_sec": round(dur, 3),
        "measured_input_lufs": float(ln_stats["input_i"]),
        "measured_input_tp_db": float(ln_stats["input_tp"]),
        "target_lufs": -14.5,
        "sample_rate": 48000,
    }


def render_marathon_visual_audit_sheet(
    marathon_mp4: Path,
    parts_timeline: List[Dict[str, Any]],
    out_jpg: Path,
) -> Path:
    """
    Extracts 12 verification frames across all parts and splice boundaries
    and renders a 1920x810 (4x3 grid of 480x270 tiles) Visual Audit Contact Sheet.
    """
    total_dur = parts_timeline[-1]["end_sec"]
    sample_points: List[Tuple[float, str]] = []

    if len(parts_timeline) == 3:
        p1, p2, p3 = parts_timeline
        b12 = p1["end_sec"]
        b23 = p2["end_sec"]
        sample_points = [
            (min(5.0, b12 * 0.05), f"P1 {p1['code']} Cold Open (00:00:05)"),
            (min(120.0, b12 * 0.20), f"P1 {p1['code']} Stage 2 (00:02:00)"),
            (b12 * 0.50, f"P1 {p1['code']} Midpoint"),
            (max(0.0, b12 - 3.0), f"P1 {p1['code']} End (-3s)"),
            (b12 + 4.0, f"P2 {p2['code']} Start (+4s)"),
            (b12 + (b23 - b12) * 0.35, f"P2 {p2['code']} Early Body"),
            (b12 + (b23 - b12) * 0.75, f"P2 {p2['code']} Late Body"),
            (max(b12 + 5.0, b23 - 4.0), f"P2 {p2['code']} End (-4s)"),
            (b23 + 4.0, f"P3 {p3['code']} Start (+4s)"),
            (b23 + (total_dur - b23) * 0.35, f"P3 {p3['code']} Early Body"),
            (b23 + (total_dur - b23) * 0.75, f"P3 {p3['code']} Late Body"),
            (max(b23 + 5.0, total_dur - 10.0), f"P3 {p3['code']} End (-10s)"),
        ]
    else:
        # 4-part timeline (2 Forensic Files + 2 Paula Zahn)
        for idx, pt in enumerate(parts_timeline, 1):
            st, en = pt["start_sec"], pt["end_sec"]
            span = en - st
            sample_points.append((st + 4.0, f"P{idx} {pt['code']} Start (+4s)"))
            sample_points.append((st + span * 0.50, f"P{idx} {pt['code']} Mid"))
            sample_points.append((max(st + 5.0, en - 4.0), f"P{idx} {pt['code']} End (-4s)"))

    tiles = []
    for t_sec, label in sample_points[:12]:
        cmd = [
            "ffmpeg", "-v", "error",
            "-ss", f"{t_sec:.2f}", "-i", str(marathon_mp4),
            "-frames:v", "1",
            "-vf", "scale=480:270",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
        ]
        raw = subprocess.check_output(cmd, creationflags=SUBPROC_FLAGS)
        if len(raw) < 480 * 270 * 3:
            raise RuntimeError(f"Failed to decode verification frame at {t_sec:.2f}s ({label})")
        frame = np.frombuffer(raw[:480 * 270 * 3], dtype=np.uint8).reshape((270, 480, 3)).copy()
        h_int = int(t_sec // 3600)
        m_int = int((t_sec % 3600) // 60)
        s_int = int(t_sec % 60)
        ts_str = f"{h_int:02d}:{m_int:02d}:{s_int:02d}"
        cv2.rectangle(frame, (0, 0), (480, 34), (0, 0, 0), -1)
        cv2.putText(
            frame,
            f"{label} [{ts_str}]",
            (8, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (0, 255, 255),
            2,
        )
        tiles.append(frame)

    cols, rows = 4, 3
    sheet = np.zeros((rows * 270, cols * 480, 3), dtype=np.uint8)
    for i, tile in enumerate(tiles):
        r, c = i // cols, i % cols
        sheet[r * 270:(r + 1) * 270, c * 480:(c + 1) * 480] = tile

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_jpg), sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    return out_jpg


def fmt_hms(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def print_ledger_status() -> None:
    ledger = load_or_init_ledger()
    avail = discover_available_pz_episodes()
    usage_counts = ledger.get("episode_usage_counts", {})
    locked_pairs = ledger.get("locked_unordered_pairs", [])
    allocations = ledger.get("allocations", {})

    virgin = [item["code"] for item in avail if usage_counts.get(item["code"], 0) == 0]
    used = [item["code"] for item in avail if usage_counts.get(item["code"], 0) > 0]

    print("=" * 88)
    print("PAULA ZAHN MARATHON LEDGER STATUS (Zero-Repeat Virgin First + Pair Permutation)")
    print("=" * 88)
    print(f"Ledger File          : {LEDGER_PATH}")
    print(f"Total Vault Episodes : {len(avail)} (Virgin unused: {len(virgin)} | Used >=1x: {len(used)})")
    print(f"Locked Unordered Pair: {len(locked_pairs)} -> {locked_pairs}")
    print(f"Virgin Pool Queue    : {virgin}")
    print("-" * 88)
    print("Allocated Forensic Files Marathons:")
    for ff_ep, info in sorted(allocations.items()):
        print(
            f"  - {ff_ep}: Part 2 = {info['part_2_paula_zahn']} | "
            f"Part 3 = {info['part_3_paula_zahn']} | "
            f"Key = {info['unordered_pair_key']} ({info['selection_tier']})"
        )
    if len(virgin) >= 2:
        print("-" * 88)
        print(f"Next Recommended Pair (for next unseen episode): Part 2 = {virgin[0]}, Part 3 = {virgin[1]}")
    print("=" * 88)


def build_marathon_for_episode(
    episode_id: str,
    ff_video_override: Optional[str] = None,
    ff2_override: Optional[str] = None,
    force_new_pair: bool = False,
    explicit_pair: Optional[Tuple[str, str]] = None,
    rebuild_even_if_exists: bool = False,
) -> Dict[str, Any]:
    ep_norm = normalize_ep(episode_id)
    ep_lower = ep_norm.lower()
    ledger = load_or_init_ledger()

    p2_code, p3_code, selection_tier = select_paula_zahn_pair(
        ep_norm,
        ledger,
        force_new_pair=force_new_pair,
        explicit_pair=explicit_pair,
    )
    pair_key = make_unordered_pair_key(p2_code, p3_code)
    pz2_path = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{p2_code}.mp4"
    pz3_path = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{p3_code}.mp4"

    # Canonical output paths in episodes/<EP>/
    ep_root = WORKSPACE_ROOT / "episodes" / ep_norm
    audit_dir = ep_root / "thanh_pham_kiem_dinh"
    hoso_dir = ep_root / "ho_so_tai_lieu"
    audit_dir.mkdir(parents=True, exist_ok=True)
    hoso_dir.mkdir(parents=True, exist_ok=True)

    out_mp4 = audit_dir / f"Forensic_Files_{ep_norm}_Marathon_PaulaZahn.mp4"
    out_sheet = audit_dir / f"{ep_lower}_marathon_paula_zahn_visual_audit.jpg"
    out_manifest = hoso_dir / "marathon_paula_zahn_manifest.json"

    ff1_path = resolve_forensic_files_video(ff_video_override or ep_norm)
    ff_episodes_list = [ep_norm]
    ff2_path: Optional[Path] = None
    if ff2_override:
        ff2_path = resolve_forensic_files_video(ff2_override)
        try:
            ff_episodes_list.append(normalize_ep(ff2_override))
        except ValueError:
            ff_episodes_list.append(ff2_path.stem)

    # Fast-path migration if S14E03 was already built in Videos\record\Forensic_Files_S14E03_Full_2H_PaulaZahn.mp4
    legacy_record_mp4 = DEFAULT_RECORD_DIR / f"Forensic_Files_{ep_norm}_Full_2H_PaulaZahn.mp4"
    if (
        not rebuild_even_if_exists
        and not out_mp4.is_file()
        and legacy_record_mp4.is_file()
        and ff2_path is None
        and p2_code == "S29E09"
        and p3_code == "S28E09"
    ):
        print(f"Moving existing verified {legacy_record_mp4} -> {out_mp4} ...")
        shutil.move(str(legacy_record_mp4), str(out_mp4))

    t0 = time.time()
    if not out_mp4.is_file() or rebuild_even_if_exists or force_new_pair:
        print(
            f"=== Building Marathon for {ep_norm}: "
            f"FF={ff_episodes_list} + Part2={p2_code} + Part3={p3_code} ({selection_tier}) ==="
        )
        with tempfile.TemporaryDirectory(prefix=f"marathon_{ep_lower}_") as tmp_dir:
            tmp_p = Path(tmp_dir)
            norm_segments: List[Path] = []

            ff1_norm = tmp_p / f"{ep_lower}_ff1_48k.mp4"
            normalize_forensic_video_audio_48k(ff1_path, ff1_norm)
            norm_segments.append(ff1_norm)

            if ff2_path is not None:
                ff2_norm = tmp_p / f"{ep_lower}_ff2_48k.mp4"
                normalize_forensic_video_audio_48k(ff2_path, ff2_norm)
                norm_segments.append(ff2_norm)

            norm_segments.extend([pz2_path, pz3_path])

            concat_txt = tmp_p / "concat_list.txt"
            with open(concat_txt, "w", encoding="utf-8") as f:
                for seg in norm_segments:
                    f.write(f"file '{seg.as_posix()}'\n")

            print(f"  [Concat] Joining {len(norm_segments)} segments -> {out_mp4.name} ...")
            cmd_concat = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0",
                "-fflags", "+genpts",
                "-i", str(concat_txt),
                "-c", "copy",
                "-movflags", "+faststart",
                str(out_mp4),
            ]
            subprocess.run(cmd_concat, check=True, creationflags=SUBPROC_FLAGS)

    # Probe constituent parts & final output
    parts_inputs: List[Tuple[str, str, Path]] = [
        ("FORENSIC_FILES_1", ep_norm, ff1_path),
    ]
    if ff2_path is not None:
        parts_inputs.append(("FORENSIC_FILES_2", ff_episodes_list[1], ff2_path))
    parts_inputs.append(("PAULA_ZAHN_PART_2", p2_code, pz2_path))
    parts_inputs.append(("PAULA_ZAHN_PART_3", p3_code, pz3_path))

    parts_timeline: List[Dict[str, Any]] = []
    cursor_sec = 0.0
    for idx, (role, code, p_path) in enumerate(parts_inputs, 1):
        p_info = ffprobe_stream_info(p_path)
        p_dur = float(p_info["format"]["duration"])
        parts_timeline.append({
            "part_index": idx,
            "role": role,
            "code": code,
            "source_path": str(p_path),
            "start_sec": round(cursor_sec, 2),
            "end_sec": round(cursor_sec + p_dur, 2),
            "duration_sec": round(p_dur, 2),
            "timestamp_range": f"{fmt_hms(cursor_sec)} - {fmt_hms(cursor_sec + p_dur)}",
        })
        cursor_sec += p_dur

    final_probe = ffprobe_stream_info(out_mp4)
    total_dur = float(final_probe["format"]["duration"])
    size_bytes = int(final_probe["format"]["size"])
    size_mb = round(size_bytes / (1024 * 1024), 2)

    v_stream = [s for s in final_probe["streams"] if s["codec_type"] == "video"][0]
    a_stream = [s for s in final_probe["streams"] if s["codec_type"] == "audio"][0]

    assert int(v_stream["width"]) == 1920 and int(v_stream["height"]) == 1080, "Resolution must be 1920x1080"
    assert int(a_stream["sample_rate"]) == 48000, "Audio sample rate must be 48000 Hz"
    assert int(a_stream["channels"]) == 2, "Audio channels must be 2 (stereo)"
    assert abs(total_dur - cursor_sec) < 3.0, f"Total duration mismatch: {total_dur} vs expected {cursor_sec}"

    # Render 12-frame Visual Audit Contact Sheet
    render_marathon_visual_audit_sheet(out_mp4, parts_timeline, out_sheet)

    # Commit pair to ledger ONLY after all checks pass
    updated_ledger = commit_pair_to_ledger(
        ep_norm,
        ff_episodes_list,
        p2_code,
        p3_code,
        selection_tier,
        out_mp4,
    )

    manifest_payload: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "episode_id": ep_norm,
        "created_at": utc_now_iso(),
        "status": "PASSED",
        "output_video_path": str(out_mp4),
        "visual_audit_sheet_path": str(out_sheet),
        "file_size_bytes": size_bytes,
        "file_size_mb": size_mb,
        "total_duration_sec": round(total_dur, 2),
        "total_duration_hms": fmt_hms(total_dur),
        "video_codec": v_stream.get("codec_name"),
        "resolution": f"{v_stream.get('width')}x{v_stream.get('height')}",
        "fps": v_stream.get("r_frame_rate"),
        "audio_codec": a_stream.get("codec_name"),
        "audio_sample_rate": int(a_stream.get("sample_rate", 48000)),
        "audio_target_lufs": -14.5,
        "anti_repeat_verification": {
            "part_2_paula_zahn": p2_code,
            "part_3_paula_zahn": p3_code,
            "intra_video_unique": p2_code != p3_code,
            "unordered_pair_key": pair_key,
            "selection_tier": selection_tier,
            "ledger_path": str(LEDGER_PATH),
            "remaining_virgin_episodes": len([
                c for c, cnt in updated_ledger["episode_usage_counts"].items() if cnt == 0
            ]),
        },
        "parts_timeline": parts_timeline,
    }
    write_json_with_sha256(out_manifest, manifest_payload)
    print(f"[PASS] Marathon Deliverable Ready ({time.time() - t0:.1f}s):")
    print(f"  - Video         : {out_mp4} ({size_mb} MB, {fmt_hms(total_dur)})")
    print(f"  - Visual Audit  : {out_sheet}")
    print(f"  - Manifest      : {out_manifest}")
    print(f"  - Assigned Pair : Part 2 = {p2_code}, Part 3 = {p3_code} (Key: {pair_key}, Tier: {selection_tier})")
    return manifest_payload


def verify_sha256_sidecar(file_path: Path) -> bool:
    """Verifies `<file_path>.sha256` sidecar digest matches live file contents."""
    sidecar = file_path.with_name(f"{file_path.name}.sha256")
    if not file_path.is_file() or not sidecar.is_file():
        return False
    expected = sidecar.read_text(encoding="utf-8").strip().split()[0].lower()
    actual = hashlib.sha256(file_path.read_bytes()).hexdigest().lower()
    return expected == actual


def audit_existing_marathon(episode_id: str) -> Dict[str, Any]:
    ep_norm = normalize_ep(episode_id)
    ep_lower = ep_norm.lower()
    ep_root = WORKSPACE_ROOT / "episodes" / ep_norm
    out_mp4 = ep_root / "thanh_pham_kiem_dinh" / f"Forensic_Files_{ep_norm}_Marathon_PaulaZahn.mp4"
    out_sheet = ep_root / "thanh_pham_kiem_dinh" / f"{ep_lower}_marathon_paula_zahn_visual_audit.jpg"
    out_manifest = ep_root / "ho_so_tai_lieu" / "marathon_paula_zahn_manifest.json"

    assert out_mp4.is_file() and out_mp4.stat().st_size > 100_000_000, f"Missing Marathon MP4: {out_mp4}"
    assert out_sheet.is_file() and out_sheet.stat().st_size > 20_000, f"Missing Visual Audit Sheet: {out_sheet}"
    assert out_manifest.is_file(), f"Missing Marathon Manifest: {out_manifest}"
    if out_manifest.with_name(f"{out_manifest.name}.sha256").is_file():
        assert verify_sha256_sidecar(out_manifest), f"Manifest SHA-256 mismatch: {out_manifest}"

    manifest = json.loads(out_manifest.read_text(encoding="utf-8"))
    ledger = load_or_init_ledger()
    alloc = ledger.get("allocations", {}).get(ep_norm)
    assert alloc is not None, f"Episode {ep_norm} missing from {LEDGER_PATH}"

    p2 = alloc["part_2_paula_zahn"]
    p3 = alloc["part_3_paula_zahn"]
    assert p2 != p3, f"Intra-video duplicate detected: {p2} == {p3}"
    pkey = make_unordered_pair_key(p2, p3)
    assert alloc["unordered_pair_key"] == pkey, "Pair key mismatch"

    # Ensure no two different Forensic Files episodes share the same unordered pair key
    for other_ep, other_alloc in ledger.get("allocations", {}).items():
        if other_ep != ep_norm:
            assert other_alloc.get("unordered_pair_key") != pkey, (
                f"Duplicate unordered pair {pkey} shared between {ep_norm} and {other_ep}!"
            )

    if alloc.get("canonical_episode_hardlink") and alloc.get("output_video"):
        primary_out = Path(alloc["output_video"])
        assert primary_out.is_file(), f"Missing primary marathon MP4: {primary_out}"
        assert os.path.samefile(primary_out, out_mp4), (
            f"Hardlink mismatch: {primary_out} and {out_mp4} do not share the same inode!"
        )

    probe = ffprobe_stream_info(out_mp4, include_chapters=True)
    dur = float(probe["format"]["duration"])
    v_s = [s for s in probe["streams"] if s["codec_type"] == "video"][0]
    a_s = [s for s in probe["streams"] if s["codec_type"] == "audio"][0]
    assert int(v_s["width"]) == 1920 and int(v_s["height"]) == 1080
    assert v_s.get("time_base") == "1/15360", f"Expected time_base=1/15360, got {v_s.get('time_base')}"
    assert int(a_s["sample_rate"]) == 48000 and int(a_s["channels"]) == 2

    if "chapters" in manifest:
        probed_chapters = probe.get("chapters", [])
        assert len(probed_chapters) == len(manifest["chapters"]) == 4, (
            f"{ep_norm}: Expected 4 embedded chapters, got probed={len(probed_chapters)}, manifest={len(manifest['chapters'])}"
        )
        banned_bt: List[str] = []
        for ff_code in manifest.get("forensic_files_episodes", [ep_norm]):
            _, bt = extract_dossier_victim_and_banned_title(ff_code)
            if bt:
                banned_bt.append(bt)
        for ch in probed_chapters:
            ch_title = str((ch.get("tags") or {}).get("title") or "").strip()
            assert ch_title, f"{ep_norm}: Empty chapter title in MP4"
            assert_anonymous_chapter_label(ch_title, banned_bt)

    print(f"[AUDIT PASS] {ep_norm} Marathon Deliverable verified 100% compliant:")
    print(f"  - Video         : {out_mp4} ({dur:.2f}s / {fmt_hms(dur)})")
    print(f"  - Part 2 & 3    : {p2} + {p3} (Unordered Key: {pkey}, 0 duplicates)")
    print(f"  - Contact Sheet : {out_sheet}")
    return manifest


def safe_hardlink_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(str(src), str(dst))
    except OSError:
        shutil.copy2(str(src), str(dst))


def build_s14_batch_4part_marathons(
    out_dir_override: Optional[str] = None,
    rebuild_all: bool = False,
    max_workers: int = 4,
) -> Dict[str, Any]:
    """
    Builds all 21 Season 14 (S14E01 .. S14E21) 4-Part (~2h00m) Marathon videos:
      [FF1 -> FF2 -> PZ1 -> PZ2]
    - Strictly Season 14 Forensic Files episodes (S14E01 .. S14E21), excluding S11E27.
    - FF2 = FF_list[(i + 8) % 21] (single 21-cycle derangement, 0 self-pairs, 0 reverse pairs).
    - PZ1 & PZ2 = 21 unique unordered pairs from the 20 Paula Zahn episodes (100% Virgin Pool
      first in rows 1..10, disjoint +3 odd/even shift in rows 11..20, +5 pair in row 21).
    - 63/63 consecutive transition pairs (FF1-FF2, FF2-PZ1, PZ1-PZ2) are 100% unique (both ordered & unordered).
    - Pre-normalizes all 21 Season 14 videos once into a 48kHz / 1/15360 timescale cache using thread pool.
    - Outputs to output_marathon_2h/<Canonical_FF1_Filename>.mp4 and hardlinks to
      episodes/<EP1>/thanh_pham_kiem_dinh/Forensic_Files_<EP1>_Marathon_PaulaZahn.mp4.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    batch_t0 = time.time()
    out_dir = Path(out_dir_override) if out_dir_override else (WORKSPACE_ROOT / "output_marathon_2h")
    cache_dir = out_dir / "_normalized_ff_48k_cache"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    # 1. Discover all 21 Season 14 episodes (S14E01 .. S14E21)
    s14_eps = [f"S14E{i:02d}" for i in range(1, 22)]
    ff_sources: Dict[str, Path] = {}
    for ep in s14_eps:
        ff_sources[ep] = resolve_forensic_files_video(ep)

    pz_order_codes = [
        "S29E09", "S28E09",
        "S29E02", "S29E03",
        "S29E06", "S29E01",
        "S29E04", "S29E05",
        "S29E07", "S29E08",
        "S29E10", "S29E11",
        "S28E07", "S28E02",
        "S28E05", "S28E06",
        "S28E08", "S28E01",
        "S28E03", "S28E04",
    ]
    for c in pz_order_codes:
        pz_file = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{c}.mp4"
        if not pz_file.is_file():
            raise FileNotFoundError(f"Missing Paula Zahn video: {pz_file}")

    pairs_pass1 = [(pz_order_codes[2 * i], pz_order_codes[2 * i + 1]) for i in range(10)]
    pairs_pass2 = [(pz_order_codes[2 * i], pz_order_codes[(2 * i + 3) % 20]) for i in range(10)]
    pairs_pass3 = [(pz_order_codes[0], pz_order_codes[5])]
    all_pz_pairs = pairs_pass1 + pairs_pass2 + pairs_pass3

    # Verify mathematical non-overlap of all 63 consecutive pairs before building
    N = len(s14_eps)
    schedule: List[Dict[str, Any]] = []
    unordered_edges = set()
    for i in range(N):
        ff1 = s14_eps[i]
        ff2 = s14_eps[(i + 8) % N]
        pz1, pz2 = all_pz_pairs[i]
        e1 = tuple(sorted([f"FF_{ff1}", f"FF_{ff2}"]))
        e2 = tuple(sorted([f"FF_{ff2}", f"PZ_{pz1}"]))
        e3 = tuple(sorted([f"PZ_{pz1}", f"PZ_{pz2}"]))
        assert e1 not in unordered_edges, f"Duplicate consecutive FF1-FF2 pair: {e1}"
        assert e2 not in unordered_edges, f"Duplicate consecutive FF2-PZ1 pair: {e2}"
        assert e3 not in unordered_edges, f"Duplicate consecutive PZ1-PZ2 pair: {e3}"
        unordered_edges.update([e1, e2, e3])
        tier = (
            "TIER1_VIRGIN_ZERO_REPEAT" if i < 10
            else ("TIER2_PASS2_DISJOINT_SHIFT" if i < 20 else "TIER2_PASS3_HD_PAIR")
        )
        schedule.append({
            "index": i + 1,
            "ff1": ff1,
            "ff2": ff2,
            "pz1": pz1,
            "pz2": pz2,
            "selection_tier": tier,
            "output_filename": canonical_s14_output_filename(ff1, ff_sources[ff1]),
        })

    print("=" * 92)
    print(f"SEASON 14 4-PART (~2H) MARATHON BATCH BUILDER ({len(schedule)} VIDEOS, 63/63 UNIQUE PAIRS)")
    print("=" * 92)

    # 2. Pre-normalize all 21 Season 14 videos to 48000 Hz / -14.5 LUFS / timescale 15360 in parallel
    norm_cache_paths: Dict[str, Path] = {}
    norm_stats_map: Dict[str, Dict[str, Any]] = {}

    def _norm_one_ff(ep_code: str) -> Tuple[str, Path, Dict[str, Any]]:
        src_p = ff_sources[ep_code]
        dst_p = cache_dir / f"{ep_code.lower()}_48k_ts15360.mp4"
        if dst_p.is_file() and dst_p.stat().st_size > 50_000_000 and not rebuild_all:
            info = ffprobe_stream_info(dst_p)
            v_s = [s for s in info["streams"] if s["codec_type"] == "video"][0]
            a_s = [s for s in info["streams"] if s["codec_type"] == "audio"][0]
            if v_s.get("time_base") == "1/15360" and int(a_s.get("sample_rate", 0)) == 48000:
                return ep_code, dst_p, {
                    "input_path": str(src_p),
                    "duration_sec": round(float(info["format"]["duration"]), 3),
                    "target_lufs": -14.5,
                    "sample_rate": 48000,
                    "cached": True,
                }
        stats = normalize_forensic_video_audio_48k(src_p, dst_p)
        return ep_code, dst_p, stats

    print(f"[Phase 1/2] Pre-normalizing 21 Season 14 Forensic Files videos to 48kHz / -14.5 LUFS (workers={max_workers})...")
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_norm_one_ff, ep): ep for ep in s14_eps}
        done_cnt = 0
        for fut in as_completed(futs):
            ep_code, dst_p, st = fut.result()
            norm_cache_paths[ep_code] = dst_p
            norm_stats_map[ep_code] = st
            done_cnt += 1
            print(f"  -> [{done_cnt:02d}/21] Ready 48kHz normalized FF cache: {ep_code} ({st['duration_sec']}s)")

    # Probe all 20 Paula Zahn durations once
    pz_durations: Dict[str, float] = {}
    for c in pz_order_codes:
        pz_p = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{c}.mp4"
        pz_durations[c] = float(ffprobe_stream_info(pz_p)["format"]["duration"])

    # 3. Reset & rebuild clean ledger + concatenate all 21 2-hour videos
    print(f"\n[Phase 2/2] Concatenating & auditing 21 2-Hour Season 14 Marathon videos into {out_dir} ...")
    usage_counts: Dict[str, int] = {c: 0 for c in pz_order_codes}
    locked_pairs: List[str] = []
    allocations: Dict[str, Any] = {}
    history: List[Dict[str, Any]] = []
    batch_results: List[Dict[str, Any]] = []

    for item in schedule:
        idx = item["index"]
        ff1 = item["ff1"]
        ff2 = item["ff2"]
        pz1 = item["pz1"]
        pz2 = item["pz2"]
        tier = item["selection_tier"]
        out_name = item["output_filename"]

        out_mp4 = out_dir / out_name
        ep_root = WORKSPACE_ROOT / "episodes" / ff1
        audit_dir = ep_root / "thanh_pham_kiem_dinh"
        hoso_dir = ep_root / "ho_so_tai_lieu"
        audit_dir.mkdir(parents=True, exist_ok=True)
        hoso_dir.mkdir(parents=True, exist_ok=True)

        canon_audit_mp4 = audit_dir / f"Forensic_Files_{ff1}_Marathon_PaulaZahn.mp4"
        out_sheet = audit_dir / f"{ff1.lower()}_marathon_paula_zahn_visual_audit.jpg"
        out_manifest = hoso_dir / "marathon_paula_zahn_manifest.json"

        t_vid = time.time()
        seg1 = norm_cache_paths[ff1]
        seg2 = norm_cache_paths[ff2]
        seg3 = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{pz1}.mp4"
        seg4 = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{pz2}.mp4"

        concat_txt = cache_dir / f"concat_{ff1.lower()}.txt"
        with open(concat_txt, "w", encoding="utf-8") as f:
            for seg in [seg1, seg2, seg3, seg4]:
                f.write(f"file '{seg.as_posix()}'\n")

        cmd_concat = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0",
            "-fflags", "+genpts",
            "-i", str(concat_txt),
            "-c", "copy",
            "-movflags", "+faststart",
            str(out_mp4),
        ]
        subprocess.run(cmd_concat, check=True, creationflags=SUBPROC_FLAGS)

        # Hardlink into episodes/<EP1>/thanh_pham_kiem_dinh/
        safe_hardlink_or_copy(out_mp4, canon_audit_mp4)

        # Build timeline metadata
        parts_inputs = [
            ("FORENSIC_FILES_1", ff1, ff_sources[ff1], norm_stats_map[ff1]["duration_sec"]),
            ("FORENSIC_FILES_2", ff2, ff_sources[ff2], norm_stats_map[ff2]["duration_sec"]),
            ("PAULA_ZAHN_PART_3", pz1, seg3, pz_durations[pz1]),
            ("PAULA_ZAHN_PART_4", pz2, seg4, pz_durations[pz2]),
        ]
        parts_timeline: List[Dict[str, Any]] = []
        cursor_sec = 0.0
        for p_idx, (role, code, p_path, p_dur) in enumerate(parts_inputs, 1):
            parts_timeline.append({
                "part_index": p_idx,
                "role": role,
                "code": code,
                "source_path": str(p_path),
                "start_sec": round(cursor_sec, 2),
                "end_sec": round(cursor_sec + p_dur, 2),
                "duration_sec": round(p_dur, 2),
                "timestamp_range": f"{fmt_hms(cursor_sec)} - {fmt_hms(cursor_sec + p_dur)}",
            })
            cursor_sec += p_dur

        final_probe = ffprobe_stream_info(out_mp4)
        total_dur = float(final_probe["format"]["duration"])
        size_bytes = int(final_probe["format"]["size"])
        size_mb = round(size_bytes / (1024 * 1024), 2)
        v_stream = [s for s in final_probe["streams"] if s["codec_type"] == "video"][0]
        a_stream = [s for s in final_probe["streams"] if s["codec_type"] == "audio"][0]

        assert int(v_stream["width"]) == 1920 and int(v_stream["height"]) == 1080
        assert int(a_stream["sample_rate"]) == 48000 and int(a_stream["channels"]) == 2
        assert abs(total_dur - cursor_sec) < 4.0, f"Duration mismatch on {ff1}: {total_dur} vs {cursor_sec}"

        render_marathon_visual_audit_sheet(out_mp4, parts_timeline, out_sheet)

        pkey = make_unordered_pair_key(pz1, pz2)
        ff_pair_key = make_unordered_pair_key(ff1, ff2)
        now_iso = utc_now_iso()
        usage_counts[pz1] = usage_counts.get(pz1, 0) + 1
        usage_counts[pz2] = usage_counts.get(pz2, 0) + 1
        if pkey not in locked_pairs:
            locked_pairs.append(pkey)

        alloc_entry = {
            "forensic_files_episodes": [ff1, ff2],
            "ff_unordered_pair_key": ff_pair_key,
            "part_1_forensic_files": ff1,
            "part_2_forensic_files": ff2,
            "part_2_paula_zahn": pz1,
            "part_3_paula_zahn": pz2,
            "unordered_pair_key": pkey,
            "selection_tier": tier,
            "output_video": str(out_mp4),
            "canonical_episode_hardlink": str(canon_audit_mp4),
            "allocated_at": now_iso,
        }
        allocations[ff1] = alloc_entry
        history.append({
            "forensic_files_episode": ff1,
            "forensic_files_episodes": [ff1, ff2],
            "part_2": pz1,
            "part_3": pz2,
            "unordered_pair_key": pkey,
            "selection_tier": tier,
            "allocated_at": now_iso,
        })

        manifest_payload: Dict[str, Any] = {
            "schema_version": "2.0.0",
            "episode_id": ff1,
            "season_filter": "S14_ONLY",
            "created_at": now_iso,
            "status": "PASSED",
            "output_video_path": str(out_mp4),
            "canonical_episode_hardlink_path": str(canon_audit_mp4),
            "visual_audit_sheet_path": str(out_sheet),
            "file_size_bytes": size_bytes,
            "file_size_mb": size_mb,
            "total_duration_sec": round(total_dur, 2),
            "total_duration_hms": fmt_hms(total_dur),
            "video_codec": v_stream.get("codec_name"),
            "resolution": f"{v_stream.get('width')}x{v_stream.get('height')}",
            "fps": v_stream.get("r_frame_rate"),
            "audio_codec": a_stream.get("codec_name"),
            "audio_sample_rate": int(a_stream.get("sample_rate", 48000)),
            "audio_target_lufs": -14.5,
            "anti_repeat_verification": {
                "part_1_forensic_files": ff1,
                "part_2_forensic_files": ff2,
                "part_3_paula_zahn": pz1,
                "part_4_paula_zahn": pz2,
                "ff_unordered_pair_key": ff_pair_key,
                "pz_unordered_pair_key": pkey,
                "intra_video_unique": len({ff1, ff2, pz1, pz2}) == 4,
                "selection_tier": tier,
            },
            "parts_timeline": parts_timeline,
        }
        write_json_with_sha256(out_manifest, manifest_payload)
        batch_results.append({
            "index": idx,
            "output_filename": out_name,
            "output_video_path": str(out_mp4),
            "ff1": ff1,
            "ff2": ff2,
            "pz1": pz1,
            "pz2": pz2,
            "duration_hms": fmt_hms(total_dur),
            "duration_sec": round(total_dur, 2),
            "size_mb": size_mb,
            "visual_audit_sheet": str(out_sheet),
        })
        print(
            f"  [{idx:02d}/21] PASS {out_name} | "
            f"[{ff1} -> {ff2} -> {pz1} -> {pz2}] | "
            f"{fmt_hms(total_dur)} ({size_mb} MB) in {time.time() - t_vid:.1f}s"
        )

    # Save updated ledger & batch manifest
    ledger_payload = {
        "schema_version": "2.0.0",
        "policy": {
            "season_scope": "SEASON_14_ONLY (S14E01..S14E21)",
            "structure": "4_PART_2H (FF1 -> FF2 -> PZ1 -> PZ2)",
            "tier_1": "VIRGIN_POOL_FIRST (usage_count == 0)",
            "tier_2": "UNORDERED_PAIR_PERMUTATION_FALLBACK ({A, B} == {B, A} banned)",
            "consecutive_transition_pairs_unique": "63/63 (100%)",
            "intra_video_duplicate_allowed": False,
        },
        "updated_at": utc_now_iso(),
        "episode_usage_counts": usage_counts,
        "locked_unordered_pairs": locked_pairs,
        "allocations": allocations,
        "history": history,
    }
    write_json_with_sha256(LEDGER_PATH, ledger_payload)

    batch_summary = {
        "schema_version": "2.0.0",
        "created_at": utc_now_iso(),
        "total_videos_built": len(batch_results),
        "season_scope": "S14E01..S14E21 (21 videos)",
        "output_directory": str(out_dir),
        "unique_consecutive_edges": f"{len(unordered_edges)}/63",
        "elapsed_sec": round(time.time() - batch_t0, 2),
        "videos": batch_results,
    }
    batch_manifest_path = out_dir / "marathon_2h_s14_batch_manifest.json"
    write_json_with_sha256(batch_manifest_path, batch_summary)

    # Remove temporary normalized FF cache to keep output_marathon_2h clean
    shutil.rmtree(cache_dir, ignore_errors=True)

    print("=" * 92)
    print(f"[ALL 21 SEASON 14 2-HOUR MARATHONS COMPLETED IN {time.time() - batch_t0:.1f}s]")
    print(f"  - Output Folder  : {out_dir}")
    print(f"  - Batch Manifest : {batch_manifest_path}")
    print(f"  - Ledger Updated : {LEDGER_PATH}")
    print("=" * 92)
    return batch_summary


S13_A1_PZ_PAIRS: List[Tuple[str, str]] = [
    ("S27E01", "S27E03"),
    ("S27E06", "S28E11"),
    ("S28E12", "S27E02"),
    ("S26E01", "S25E03"),
    ("S24E11", "S24E12"),
    ("S24E14", "S28E10"),
    ("S27E04", "S27E05"),
    ("S27E07", "S26E06"),
    ("S24E09", "S24E13"),
    ("S24E15", "S24E16"),
    ("S29E09", "S29E02"),
    ("S28E09", "S29E06"),
    ("S29E01", "S29E04"),
    ("S29E07", "S28E07"),
    ("S29E08", "S29E03"),
    ("S29E05", "S29E10"),
    ("S29E11", "S28E05"),
    ("S28E02", "S28E08"),
    ("S28E06", "S28E03"),
    ("S28E01", "S28E04"),
]


def _verify_pz_segment_stream_ready(pz_code: str, pz_path: Path) -> Dict[str, Any]:
    """Validates stream-copy parity for a verified Paula Zahn tail MP4."""
    if not pz_path.is_file():
        raise FileNotFoundError(f"Missing Paula Zahn tail MP4 for {pz_code}: {pz_path}")
    probe = ffprobe_stream_info(pz_path)
    v_s = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
    a_s = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v_s or not a_s:
        raise RuntimeError(f"PZ {pz_code} missing video or audio stream: {pz_path}")
    if v_s.get("codec_name") != "h264" or int(v_s.get("width", 0)) != 1920 or int(v_s.get("height", 0)) != 1080:
        raise RuntimeError(f"PZ {pz_code} invalid video stream: {v_s}")
    if v_s.get("r_frame_rate") != "30/1" or v_s.get("time_base") != "1/15360":
        raise RuntimeError(f"PZ {pz_code} invalid fps/timebase: {v_s.get('r_frame_rate')} / {v_s.get('time_base')}")
    if a_s.get("codec_name") != "aac" or int(a_s.get("sample_rate", 0)) != 48000 or int(a_s.get("channels", 0)) != 2:
        raise RuntimeError(f"PZ {pz_code} invalid audio stream: {a_s}")
    dur = float(probe["format"]["duration"])
    v_dur = float(v_s.get("duration") or dur)
    a_dur = float(a_s.get("duration") or dur)
    drift = abs(v_dur - a_dur)
    if drift > 0.15:
        raise RuntimeError(f"PZ {pz_code} A/V duration drift {drift:.4f}s > 0.15s")
    return {
        "episode_id": pz_code,
        "path": pz_path,
        "duration_sec": dur,
        "av_drift_sec": round(drift, 4),
        "size_mb": round(pz_path.stat().st_size / (1024 * 1024), 2),
    }


def _existing_s13_marathon_is_valid(out_mp4: Path, expected_dur: float) -> bool:
    """Checks whether an existing S13 marathon MP4 passes stream, 4-chapter, and duration checks."""
    if not out_mp4.is_file() or out_mp4.stat().st_size < 1_000_000_000:
        return False
    try:
        probe = ffprobe_stream_info(out_mp4, include_chapters=True)
        dur = float(probe["format"]["duration"])
        v_s = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
        a_s = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
        chaps = probe.get("chapters", [])
        if not v_s or not a_s or len(chaps) != 4:
            return False
        if int(v_s.get("width", 0)) != 1920 or int(v_s.get("height", 0)) != 1080:
            return False
        if v_s.get("time_base") != "1/15360":
            return False
        if int(a_s.get("sample_rate", 0)) != 48000 or int(a_s.get("channels", 0)) != 2:
            return False
        return abs(dur - expected_dur) < 3.0
    except Exception:
        return False


def build_s13_v65_a1_batch_marathons(
    out_dir_override: Optional[str] = None,
    rebuild_all: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Assembles all 20 Season 13 Turbo V6.5 2-Hour Marathons (S13E01..S13E20) using Option A1:
      - FF1 = S13E01..S13E20, FF2 = S13_EPS[(i + 7) % 20]
      - PZ1, PZ2 = all 40 Paula_Zahn_Tail_*.mp4 used exactly once across S13 (0 collisions with S14)
      - 100% lossless FFmpeg stream-copy (-c copy), 0% video/audio re-encoding
      - 4 embedded anonymous FFMETADATA1 chapter markers per MP4
      - Additive update to paula_zahn_usage_ledger.json (+ .sha256) preserving all 21 S14 entries
    """
    batch_t0 = time.time()
    out_dir = Path(out_dir_override) if out_dir_override else (WORKSPACE_ROOT / "output_marathon_2h" / "S13")
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_manifest_dir = out_dir / "_tmp_manifests"

    s13_eps = [f"S13E{i:02d}" for i in range(1, 21)]
    if len(S13_A1_PZ_PAIRS) != 20:
        raise RuntimeError(f"Expected 20 PZ pairs in S13_A1_PZ_PAIRS, got {len(S13_A1_PZ_PAIRS)}")

    # 1. Pre-flight: Verify all 20 S13 Turbo V6.5 MP4s & identity seals
    print("=" * 96)
    print("SEASON 13 (TURBO V6.5) OPTION A1 2-HOUR MARATHON BUILDER — PRE-FLIGHT VERIFICATION")
    print("=" * 96)
    ff_meta: Dict[str, Dict[str, Any]] = {}
    for ep in s13_eps:
        mp4_p = resolve_forensic_files_video(ep)
        ff_meta[ep] = verify_v65_render_ready(ep, mp4_p)
    print(f"[OK] Verified 20/20 Season 13 Turbo V6.5 MP4s (output_identity_seal + 1080p@30fps + ts=15360 + 48kHz AAC).")

    # 2. Pre-flight: Verify all 40 Paula Zahn MP4s
    all_pz_codes = [c for pair in S13_A1_PZ_PAIRS for c in pair]
    if len(set(all_pz_codes)) != 40:
        raise RuntimeError(f"Option A1 requires 40 unique PZ episodes, got {len(set(all_pz_codes))}")
    pz_meta: Dict[str, Dict[str, Any]] = {}
    for pz_code in all_pz_codes:
        pz_p = PAULA_ZAHN_DIR / f"Paula_Zahn_Tail_{pz_code}.mp4"
        pz_meta[pz_code] = _verify_pz_segment_stream_ready(pz_code, pz_p)
    print(f"[OK] Verified 40/40 Paula Zahn tail MP4s (1080p@30fps + ts=15360 + 48kHz AAC + drift <= 0.15s).")

    # 3. Pre-flight: Verify existing S14 ledger entries intact & 0 pair collisions
    if not LEDGER_PATH.is_file():
        raise FileNotFoundError(f"Missing Paula Zahn usage ledger: {LEDGER_PATH}")
    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    existing_allocs = ledger.get("allocations", {})
    missing_s14 = [f"S14E{i:02d}" for i in range(1, 22) if f"S14E{i:02d}" not in existing_allocs]
    if missing_s14:
        raise RuntimeError(f"Ledger missing expected S14 allocations: {missing_s14}")
    s14_locked_pairs = {
        existing_allocs[f"S14E{i:02d}"]["unordered_pair_key"]
        for i in range(1, 22)
    }

    # 4. Construct & validate 20-video schedule, 60/60 unique consecutive edges, & 80 anonymous chapters
    schedule: List[Dict[str, Any]] = []
    unordered_edges = set()
    all_s13_banned_titles = [
        extract_dossier_victim_and_banned_title(ep)[1] for ep in s13_eps
    ]
    all_s13_banned_titles = [t for t in all_s13_banned_titles if t]

    for i in range(20):
        ff1 = s13_eps[i]
        ff2 = s13_eps[(i + 7) % 20]
        pz1, pz2 = S13_A1_PZ_PAIRS[i]
        pz_key = make_unordered_pair_key(pz1, pz2)
        ff_key = make_unordered_pair_key(ff1, ff2)
        if pz_key in s14_locked_pairs:
            raise RuntimeError(f"Pair collision with S14 locked pair: {pz_key}")

        e1 = tuple(sorted([f"FF_{ff1}", f"FF_{ff2}"]))
        e2 = tuple(sorted([f"FF_{ff2}", f"PZ_{pz1}"]))
        e3 = tuple(sorted([f"PZ_{pz1}", f"PZ_{pz2}"]))
        for edge in (e1, e2, e3):
            if edge in unordered_edges:
                raise RuntimeError(f"Duplicate consecutive edge detected: {edge}")
            unordered_edges.add(edge)

        d1 = ff_meta[ff1]["duration_sec"]
        d2 = ff_meta[ff2]["duration_sec"]
        d3 = pz_meta[pz1]["duration_sec"]
        d4 = pz_meta[pz2]["duration_sec"]
        expected_dur = d1 + d2 + d3 + d4
        expected_mb = round(
            ff_meta[ff1]["size_mb"] + ff_meta[ff2]["size_mb"] + pz_meta[pz1]["size_mb"] + pz_meta[pz2]["size_mb"],
            1,
        )
        ffmeta_text, chapters = build_anonymous_4chapter_ffmetadata(
            ff1=ff1,
            ff2=ff2,
            pz1=pz1,
            pz2=pz2,
            d1=d1,
            d2=d2,
            d3=d3,
            d4=d4,
            output_meta_path=None,
            extra_banned_titles=all_s13_banned_titles,
        )
        tier = "TIER1_VIRGIN_ZERO_REPEAT" if i < 10 else "TIER2_S13_FRESH_PAIR"
        out_name = f"Forensic_Files_{ff1}_Remotion_NVENC_2H.mp4"
        schedule.append({
            "index": i + 1,
            "ff1": ff1,
            "ff2": ff2,
            "pz1": pz1,
            "pz2": pz2,
            "ff_unordered_pair_key": ff_key,
            "unordered_pair_key": pz_key,
            "selection_tier": tier,
            "output_filename": out_name,
            "expected_dur_sec": expected_dur,
            "expected_mb": expected_mb,
            "ffmetadata_text": ffmeta_text,
            "chapters": chapters,
        })

    print(
        f"[OK] Verified Option A1 Schedule: 20/20 videos | 0/20 S14 pair collisions | "
        f"{len(unordered_edges)}/60 unique consecutive edges | 80/80 anonymous chapters clean."
    )

    # 5. Pre-flight: Disk space check
    remaining_count = sum(
        1 for item in schedule
        if rebuild_all or not _existing_s13_marathon_is_valid(out_dir / item["output_filename"], item["expected_dur_sec"])
    )
    free_gb = shutil.disk_usage(str(out_dir)).free / (1024 ** 3)
    req_gb = remaining_count * 5.8 + 10.0 if remaining_count > 0 else 0.0
    print(f"[Disk Check] Output drive free={free_gb:.2f} GiB | remaining_to_build={remaining_count}/20 (min_req={req_gb:.1f} GiB)")
    if remaining_count > 0 and free_gb < req_gb:
        raise RuntimeError(
            f"Insufficient free disk space on {out_dir}: {free_gb:.2f} GiB < {req_gb:.1f} GiB required"
        )

    print("-" * 96)
    for item in schedule:
        print(
            f"  [{item['index']:02d}/20] {item['output_filename']} | "
            f"[{item['ff1']} -> {item['ff2']} -> {item['pz1']} -> {item['pz2']}] | "
            f"{fmt_hms(item['expected_dur_sec'])} (~{item['expected_mb']:.1f} MB) | {item['selection_tier']}"
        )
        print(f"          Ch1: {item['chapters'][0]['title']} | Ch3: {item['chapters'][2]['title']}")
    print("-" * 96)

    if dry_run:
        print("[DRY RUN COMPLETE] All 20 S13 Option A1 schedules, stream parities, seals, and anonymous chapters verified (0 bytes written).")
        return {
            "status": "DRY_RUN",
            "total_planned": len(schedule),
            "remaining_to_build": remaining_count,
            "unique_consecutive_edges": f"{len(unordered_edges)}/60",
            "free_gb": round(free_gb, 2),
        }

    # 6. Execute 100% Lossless Stream-Copy Concatenation + Hardlink + Visual Audit + Additive Ledger Commit
    tmp_manifest_dir.mkdir(parents=True, exist_ok=True)
    batch_results: List[Dict[str, Any]] = []

    try:
        for item in schedule:
            idx = item["index"]
            ff1 = item["ff1"]
            ff2 = item["ff2"]
            pz1 = item["pz1"]
            pz2 = item["pz2"]
            pz_key = item["unordered_pair_key"]
            ff_key = item["ff_unordered_pair_key"]
            tier = item["selection_tier"]
            out_mp4 = out_dir / item["output_filename"]

            ep_root = WORKSPACE_ROOT / "episodes" / ff1
            audit_dir = ep_root / "thanh_pham_kiem_dinh"
            hoso_dir = ep_root / "ho_so_tai_lieu"
            audit_dir.mkdir(parents=True, exist_ok=True)
            hoso_dir.mkdir(parents=True, exist_ok=True)

            canon_audit_mp4 = audit_dir / f"Forensic_Files_{ff1}_Marathon_PaulaZahn.mp4"
            out_sheet = audit_dir / f"{ff1.lower()}_marathon_paula_zahn_visual_audit.jpg"
            out_manifest = hoso_dir / "marathon_paula_zahn_manifest.json"

            t_vid = time.time()
            seg1 = ff_meta[ff1]["path"]
            seg2 = ff_meta[ff2]["path"]
            seg3 = pz_meta[pz1]["path"]
            seg4 = pz_meta[pz2]["path"]

            already_valid = (not rebuild_all) and _existing_s13_marathon_is_valid(out_mp4, item["expected_dur_sec"])
            if not already_valid:
                cur_free_gb = shutil.disk_usage(str(out_dir)).free / (1024 ** 3)
                if cur_free_gb < 20.0:
                    raise RuntimeError(f"Aborted at [{idx:02d}/20]: free space {cur_free_gb:.2f} GiB dropped below 20 GiB")

                concat_txt = tmp_manifest_dir / f"concat_{ff1.lower()}.txt"
                meta_txt = tmp_manifest_dir / f"ffmetadata_{ff1.lower()}.txt"
                concat_lines = [f"file '{seg.as_posix()}'" for seg in (seg1, seg2, seg3, seg4)]
                # Strict BOM-free UTF-8
                concat_txt.write_bytes(("\n".join(concat_lines) + "\n").encode("utf-8"))
                meta_txt.write_bytes(item["ffmetadata_text"].encode("utf-8"))

                tmp_out_mp4 = out_dir / f".tmp_{os.getpid()}_{out_mp4.name}"
                if tmp_out_mp4.exists():
                    tmp_out_mp4.unlink(missing_ok=True)

                cmd_concat = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0",
                    "-i", str(concat_txt),
                    "-i", str(meta_txt),
                    "-map", "0:v:0",
                    "-map", "0:a:0",
                    "-map_metadata", "1",
                    "-map_chapters", "1",
                    "-c", "copy",
                    "-video_track_timescale", "15360",
                    "-avoid_negative_ts", "make_zero",
                    "-fflags", "+genpts",
                    "-movflags", "+faststart",
                    str(tmp_out_mp4),
                ]
                res_ff = subprocess.run(
                    cmd_concat,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=SUBPROC_FLAGS,
                )
                if res_ff.returncode != 0:
                    if tmp_out_mp4.exists():
                        tmp_out_mp4.unlink(missing_ok=True)
                    raise RuntimeError(f"FFmpeg concat failed for {ff1}:\n{res_ff.stderr[-800:]}")
                tmp_out_mp4.replace(out_mp4)

            # Verify output MP4 streams & 4 anonymous chapters
            final_probe = ffprobe_stream_info(out_mp4, include_chapters=True)
            total_dur = float(final_probe["format"]["duration"])
            size_bytes = int(final_probe["format"]["size"])
            size_mb = round(size_bytes / (1024 * 1024), 2)
            v_s = next(s for s in final_probe["streams"] if s["codec_type"] == "video")
            a_s = next(s for s in final_probe["streams"] if s["codec_type"] == "audio")
            probed_chapters = final_probe.get("chapters", [])

            assert int(v_s["width"]) == 1920 and int(v_s["height"]) == 1080
            assert v_s.get("time_base") == "1/15360"
            assert int(a_s["sample_rate"]) == 48000 and int(a_s["channels"]) == 2
            assert abs(total_dur - item["expected_dur_sec"]) < 3.0, (
                f"Duration mismatch on {ff1}: {total_dur} vs {item['expected_dur_sec']}"
            )
            assert len(probed_chapters) == 4, f"{ff1}: Expected 4 chapters, got {len(probed_chapters)}"
            for pch in probed_chapters:
                ch_t = str((pch.get("tags") or {}).get("title") or "").strip()
                assert ch_t, f"{ff1}: Empty chapter title in MP4"
                assert_anonymous_chapter_label(ch_t, all_s13_banned_titles)

            # Create & verify NTFS hardlink
            safe_hardlink_or_copy(out_mp4, canon_audit_mp4)
            if not os.path.samefile(out_mp4, canon_audit_mp4):
                raise RuntimeError(f"NTFS hardlink failed: {out_mp4} != {canon_audit_mp4}")

            # Build 4-part timeline metadata & 12-frame visual audit contact sheet
            parts_inputs = [
                ("FORENSIC_FILES_1", ff1, seg1, ff_meta[ff1]["duration_sec"]),
                ("FORENSIC_FILES_2", ff2, seg2, ff_meta[ff2]["duration_sec"]),
                ("PAULA_ZAHN_PART_3", pz1, seg3, pz_meta[pz1]["duration_sec"]),
                ("PAULA_ZAHN_PART_4", pz2, seg4, pz_meta[pz2]["duration_sec"]),
            ]
            parts_timeline: List[Dict[str, Any]] = []
            cursor_sec = 0.0
            for p_idx, (role, code, p_path, p_dur) in enumerate(parts_inputs, 1):
                parts_timeline.append({
                    "part_index": p_idx,
                    "role": role,
                    "code": code,
                    "source_path": str(p_path),
                    "start_sec": round(cursor_sec, 2),
                    "end_sec": round(cursor_sec + p_dur, 2),
                    "duration_sec": round(p_dur, 2),
                    "timestamp_range": f"{fmt_hms(cursor_sec)} - {fmt_hms(cursor_sec + p_dur)}",
                })
                cursor_sec += p_dur

            render_marathon_visual_audit_sheet(out_mp4, parts_timeline, out_sheet)

            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            manifest_payload: Dict[str, Any] = {
                "schema_version": "2.1.0",
                "episode_id": ff1,
                "season_filter": "S13_TURBO_V65",
                "forensic_files_episodes": [ff1, ff2],
                "created_at": now_iso,
                "status": "PASSED",
                "concat_mode": "SEAMLESS_ZERO_REENCODE_STREAM_COPY",
                "output_video_path": str(out_mp4),
                "canonical_episode_hardlink_path": str(canon_audit_mp4),
                "visual_audit_sheet_path": str(out_sheet),
                "file_size_bytes": size_bytes,
                "file_size_mb": size_mb,
                "total_duration_sec": round(total_dur, 2),
                "total_duration_hms": fmt_hms(total_dur),
                "video_codec": v_s.get("codec_name"),
                "resolution": f"{v_s.get('width')}x{v_s.get('height')}",
                "fps": v_s.get("r_frame_rate"),
                "time_base": v_s.get("time_base"),
                "audio_codec": a_s.get("codec_name"),
                "audio_sample_rate": int(a_s.get("sample_rate", 48000)),
                "audio_target_lufs": -14.5,
                "chapters": item["chapters"],
                "anti_repeat_verification": {
                    "part_1_forensic_files": ff1,
                    "part_2_forensic_files": ff2,
                    "part_3_paula_zahn": pz1,
                    "part_4_paula_zahn": pz2,
                    "ff_unordered_pair_key": ff_key,
                    "pz_unordered_pair_key": pz_key,
                    "intra_video_unique": len({ff1, ff2, pz1, pz2}) == 4,
                    "selection_tier": tier,
                },
                "parts_timeline": parts_timeline,
            }
            write_json_with_sha256(out_manifest, manifest_payload)

            # Additive idempotent commit to paula_zahn_usage_ledger.json (+ .sha256)
            live_ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
            policy = live_ledger.setdefault("policy", {})
            policy["season_scope"] = "MULTI_SEASON (S14E01..S14E21 + S13E01..S13E20)"
            allocs = live_ledger.setdefault("allocations", {})
            u_counts = live_ledger.setdefault("episode_usage_counts", {})
            locked = live_ledger.setdefault("locked_unordered_pairs", [])
            hist = live_ledger.setdefault("history", [])

            prev_alloc = allocs.get(ff1)
            already_committed = (
                isinstance(prev_alloc, dict)
                and prev_alloc.get("unordered_pair_key") == pz_key
                and prev_alloc.get("ff_unordered_pair_key") == ff_key
            )
            if not already_committed:
                u_counts[pz1] = int(u_counts.get(pz1, 0)) + 1
                u_counts[pz2] = int(u_counts.get(pz2, 0)) + 1
                if pz_key not in locked:
                    locked.append(pz_key)
                hist.append({
                    "forensic_files_episode": ff1,
                    "forensic_files_episodes": [ff1, ff2],
                    "part_2": pz1,
                    "part_3": pz2,
                    "unordered_pair_key": pz_key,
                    "selection_tier": tier,
                    "allocated_at": now_iso,
                })
                alloc_ts = now_iso
            else:
                alloc_ts = prev_alloc.get("allocated_at", now_iso)

            allocs[ff1] = {
                "forensic_files_episodes": [ff1, ff2],
                "ff_unordered_pair_key": ff_key,
                "part_1_forensic_files": ff1,
                "part_2_forensic_files": ff2,
                "part_2_paula_zahn": pz1,
                "part_3_paula_zahn": pz2,
                "unordered_pair_key": pz_key,
                "selection_tier": tier,
                "output_video": str(out_mp4),
                "canonical_episode_hardlink": str(canon_audit_mp4),
                "allocated_at": alloc_ts,
            }
            live_ledger["updated_at"] = now_iso
            write_json_with_sha256(LEDGER_PATH, live_ledger)

            batch_results.append({
                "index": idx,
                "output_filename": item["output_filename"],
                "output_video_path": str(out_mp4),
                "canonical_episode_hardlink_path": str(canon_audit_mp4),
                "ff1": ff1,
                "ff2": ff2,
                "pz1": pz1,
                "pz2": pz2,
                "duration_hms": fmt_hms(total_dur),
                "duration_sec": round(total_dur, 2),
                "size_mb": size_mb,
                "chapters": item["chapters"],
                "visual_audit_sheet": str(out_sheet),
            })
            print(
                f"  [{idx:02d}/20] PASS {item['output_filename']} | "
                f"[{ff1} -> {ff2} -> {pz1} -> {pz2}] | "
                f"{fmt_hms(total_dur)} ({size_mb} MB, 4ch) in {time.time() - t_vid:.1f}s"
            )
    finally:
        shutil.rmtree(tmp_manifest_dir, ignore_errors=True)

    batch_summary = {
        "schema_version": "2.1.0",
        "created_at": utc_now_iso(),
        "total_videos_built": len(batch_results),
        "season_scope": "S13E01..S13E20 (20 videos, Turbo V6.5 Option A1)",
        "concat_mode": "SEAMLESS_ZERO_REENCODE_STREAM_COPY",
        "output_directory": str(out_dir),
        "unique_consecutive_edges": f"{len(unordered_edges)}/60",
        "elapsed_sec": round(time.time() - batch_t0, 2),
        "videos": batch_results,
    }
    batch_manifest_path = out_dir / "marathon_2h_s13_batch_manifest.json"
    write_json_with_sha256(batch_manifest_path, batch_summary)

    print("=" * 96)
    print(f"[ALL 20 SEASON 13 2-HOUR MARATHONS COMPLETED IN {time.time() - batch_t0:.1f}s]")
    print(f"  - Output Folder  : {out_dir}")
    print(f"  - Batch Manifest : {batch_manifest_path}")
    print(f"  - Ledger Updated : {LEDGER_PATH}")
    print("=" * 96)
    return batch_summary


def audit_s13_v65_batch_marathons(out_dir_override: Optional[str] = None) -> Dict[str, Any]:
    """Audits all 20 Season 13 Option A1 marathons, hardlinks, 4 anonymous chapters, and ledger SHA-256."""
    out_dir = Path(out_dir_override) if out_dir_override else (WORKSPACE_ROOT / "output_marathon_2h" / "S13")
    batch_manifest_path = out_dir / "marathon_2h_s13_batch_manifest.json"
    assert batch_manifest_path.is_file(), f"Missing batch manifest: {batch_manifest_path}"
    assert verify_sha256_sidecar(batch_manifest_path), f"Batch manifest SHA-256 mismatch: {batch_manifest_path}"
    batch_summary = json.loads(batch_manifest_path.read_text(encoding="utf-8"))
    assert int(batch_summary.get("total_videos_built", 0)) == 20, "Expected 20 videos in batch summary"

    assert verify_sha256_sidecar(LEDGER_PATH), f"Ledger SHA-256 mismatch: {LEDGER_PATH}"
    ledger = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    allocs = ledger.get("allocations", {})
    locked = ledger.get("locked_unordered_pairs", [])
    assert len(allocs) == 41, f"Expected 41 total ledger allocations (21 S14 + 20 S13), got {len(allocs)}"
    assert len(locked) == 41 and len(set(locked)) == 41, (
        f"Expected 41 unique locked_unordered_pairs, got {len(locked)} (unique={len(set(locked))})"
    )
    assert "S28E09__S29E09" in locked, "Missing S14 anchor pair S28E09__S29E09"
    for i in range(1, 22):
        assert f"S14E{i:02d}" in allocs, f"S14 allocation missing: S14E{i:02d}"

    for i in range(1, 21):
        audit_existing_marathon(f"S13E{i:02d}")

    print("=" * 96)
    print(f"[BATCH AUDIT PASS] 20/20 S13 Marathons + 21/21 S14 Preserved | Ledger=41/41 | SHA-256 Verified")
    print("=" * 96)
    return batch_summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build and audit Forensic Files + 2 Paula Zahn non-repeating Marathon videos."
    )
    parser.add_argument("--episode", type=str, help="Forensic Files episode ID (e.g. S14E03)")
    parser.add_argument("--ff-video", type=str, default=None, help="Optional explicit path to Forensic Files MP4")
    parser.add_argument("--ff2", type=str, default=None, help="Optional 2nd Forensic Files episode ID or path for 4-part ~2h00m mode")
    parser.add_argument("--pz-pair", nargs=2, metavar=("PZ1", "PZ2"), help="Optional explicit Paula Zahn pair (e.g. S29E09 S28E09)")
    parser.add_argument("--force-new-pair", action="store_true", help="Allocate a fresh unused pair even if episode already has one")
    parser.add_argument("--rebuild", action="store_true", help="Force re-muxing even if output MP4 already exists")
    parser.add_argument("--status", action="store_true", help="Print current Paula Zahn usage ledger and virgin pool queue")
    parser.add_argument("--audit", action="store_true", help="Audit existing Marathon deliverable for --episode")
    parser.add_argument("--batch-s14-4part", action="store_true", help="Build all 21 Season 14 4-part (~2h00m) marathon videos with 0 consecutive pair repeats")
    parser.add_argument("--batch-s13-v65", action="store_true", help="Build all 20 Season 13 Turbo V6.5 4-part (~2h00m) Option A1 marathons via zero-reencode stream copy")
    parser.add_argument("--audit-batch-s13", action="store_true", help="Audit all 20 Season 13 Option A1 marathons, 4 anonymous chapters, hardlinks, and ledger SHA-256")
    parser.add_argument("--dry-run", action="store_true", help="Run pre-flight validation without writing MP4s or mutating ledger")
    parser.add_argument("--out-dir", type=str, default=None, help="Optional output directory for batch builders")
    parser.add_argument("--workers", type=int, default=4, help="Parallel audio normalization workers for --batch-s14-4part")
    args = parser.parse_args()

    if args.batch_s14_4part:
        build_s14_batch_4part_marathons(
            out_dir_override=args.out_dir,
            rebuild_all=args.rebuild,
            max_workers=args.workers,
        )
        return

    if args.batch_s13_v65:
        build_s13_v65_a1_batch_marathons(
            out_dir_override=args.out_dir,
            rebuild_all=args.rebuild,
            dry_run=args.dry_run,
        )
        return

    if args.audit_batch_s13:
        audit_s13_v65_batch_marathons(out_dir_override=args.out_dir)
        return

    if args.status:
        print_ledger_status()
        if not args.episode:
            return

    if not args.episode:
        parser.error("Provide --episode <SxxExx>, --batch-s14-4part, --batch-s13-v65, --audit-batch-s13, or --status")

    if args.audit:
        audit_existing_marathon(args.episode)
        return

    explicit_pair = tuple(args.pz_pair) if args.pz_pair else None
    build_marathon_for_episode(
        episode_id=args.episode,
        ff_video_override=args.ff_video,
        ff2_override=args.ff2,
        force_new_pair=args.force_new_pair,
        explicit_pair=explicit_pair,
        rebuild_even_if_exists=args.rebuild,
    )


if __name__ == "__main__":
    main()
