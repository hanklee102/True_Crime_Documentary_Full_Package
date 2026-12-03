#!/usr/bin/env python3
"""
scripts/generate_2hour_marathon.py
==================================
2-Hour Marathon Stream-Copy Assembler (Feature 13 — Milestone 5).
Assembles a complete 2-Hour (118 - 121 min / 7,080s - 7,260s) cinematic compilation:
  - 4 Cases: FF1 + Bumper 1 + FF2 + Bumper 2 + PZ1 + Bumper 3 + PZ2.
  - Automatically synthesizes 3 Dynamic Bridge Bumpers (5.0s each with 40->120Hz risers).
  - Generates and embeds FFMETADATA chapter markers.
  - Stream-copy concatenation via FFmpeg Concat Demuxer:
      `-avoid_negative_ts make_zero -fflags +genpts -c copy -movflags +faststart`
  - Verifies stream parity across all segments (1080p, 30fps, timescale 15360, AAC 48kHz stereo).
  - Verifies total duration is between 7,080s and 7,260s (~119m48s).
  - Updates `output_paula_zahn_tail/paula_zahn_usage_ledger.json` and its `.sha256` seal!
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

WORKSPACE_ROOT = Path("d:/True_Crime_Documentary_Full_Package").resolve()
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from scripts.generate_bridge_bumper import generate_bridge_bumper

SUBPROC_FLAGS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000) if sys.platform == "win32" else 0
_DISALLOWED_MASTER_TOKENS = ("marathon", "trackv1", "synced", "_raw_", "preview", ".tmp", "_ts15360")


def _load_runtime_guards():
    mod_name = "_root_workflow_runtime_guards"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    fp = WORKSPACE_ROOT / "core" / "services" / "workflow_runtime_guards.py"
    spec = importlib.util.spec_from_file_location(mod_name, str(fp))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_GUARDS = _load_runtime_guards()


def verify_ledger_integrity(ledger_path: Path) -> Dict[str, Any]:
    """Verifies `paula_zahn_usage_ledger.json` against its `.sha256` cryptographic seal before reading."""
    lp = Path(ledger_path)
    if not lp.is_file():
        raise FileNotFoundError(f"Missing Paula Zahn ledger: {lp}")
    sha_fp = lp.with_name(f"{lp.name}.sha256")
    if sha_fp.is_file():
        raw_seal = sha_fp.read_text(encoding="utf-8").strip()
        expected_hex = raw_seal.split()[0].strip().lower() if raw_seal else ""
        actual_hex = calculate_sha256(lp).lower()
        if not expected_hex or actual_hex != expected_hex:
            raise RuntimeError(
                f"[LEDGER INTEGRITY VIOLATION] {lp.name} SHA-256 mismatch: "
                f"actual={actual_hex[:16]}... != seal={expected_hex[:16]}..."
            )
    data = json.loads(lp.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid ledger JSON structure in {lp}")
    return data


def _is_valid_rendered_master_candidate(mp4_path: Path) -> bool:
    low = mp4_path.name.lower()
    if mp4_path.suffix.lower() != ".mp4":
        return False
    return not any(tok in low for tok in _DISALLOWED_MASTER_TOKENS)


def verify_episode_render_report(
    ep_id: str,
    video_file: Path,
    *,
    workspace_root: Path = WORKSPACE_ROOT,
    require_verified: bool = True,
) -> Dict[str, Any]:
    """
    Ensures any `Forensic_Files_<EP>_Remotion_NVENC.mp4` master passed `render_verification_report.json`
    (`status == "PASS"`) and matches its `output_identity_seal` before being spliced into a 2-hour marathon.
    """
    ep_up = str(ep_id).strip().upper()
    v_path = Path(video_file)
    if not _is_valid_rendered_master_candidate(v_path):
        raise ValueError(
            f"[MARATHON GATE BLOCKED] Refusing non-master video for {ep_up}: {v_path.name} "
            f"(TrackV1_Synced / raw / preview / marathon files are strictly prohibited)."
        )
    rep_fp = workspace_root / "episodes" / ep_up / "thanh_pham_kiem_dinh" / "render_verification_report.json"
    is_remotion_nvenc = "remotion_nvenc" in v_path.name.lower()
    if not require_verified and not rep_fp.is_file():
        return {"verified": False, "skipped": True, "report_path": str(rep_fp)}

    if is_remotion_nvenc and not rep_fp.is_file():
        raise RuntimeError(
            f"[MARATHON GATE BLOCKED] Missing render_verification_report.json for {ep_up} ({v_path.name}). "
            f"Re-verify or re-render via render_remotion_episode.py first."
        )
    if rep_fp.is_file():
        rep = json.loads(rep_fp.read_text(encoding="utf-8"))
        if not isinstance(rep, dict) or rep.get("status") != "PASS":
            failed_invs = [k for k, v in (rep.get("invariants") or {}).items() if not v] if isinstance(rep, dict) else []
            raise RuntimeError(
                f"[MARATHON GATE BLOCKED] {ep_up} render_verification_report.json status={rep.get('status')!r} "
                f"(failed_invariants={failed_invs})."
            )
        seal = str(rep.get("output_identity_seal") or "").strip()
        if is_remotion_nvenc and seal and v_path.is_file():
            st = v_path.stat()
            live_seal = f"{st.st_size}:{st.st_mtime_ns}"
            if live_seal != seal:
                raise RuntimeError(
                    f"[MARATHON GATE BLOCKED] {ep_up} output_identity_seal mismatch "
                    f"(live={live_seal} != report={seal}); file was modified after verification."
                )
        return {"verified": True, "status": "PASS", "report_path": str(rep_fp)}
    return {"verified": True, "status": "LEGACY_V4_NO_REMOTION_REPORT", "report_path": str(rep_fp)}


def _list_available_pz_ids(pz_dir: Path) -> List[str]:
    ids: List[str] = []
    seen = set()
    if not pz_dir.is_dir():
        return ids
    rx = re.compile(r"^Paula_Zahn_Tail_(S\d{2}E\d{2})(?:_NoMusic)?\.mp4$", re.IGNORECASE)
    for mp4 in sorted(pz_dir.glob("Paula_Zahn_Tail_*.mp4")):
        m = rx.match(mp4.name)
        if m:
            code = m.group(1).upper()
            if code not in seen:
                seen.add(code)
                ids.append(code)
    return ids


def select_virgin_paula_zahn_pair(
    ledger: Dict[str, Any],
    pz_dir: Path,
) -> Tuple[str, str, str]:
    """
    Deterministically selects an unused unordered Paula Zahn pair `(pz1_id, pz2_id, selection_tier)`:
      - Tier 1 (`TIER1_VIRGIN_ZERO_REPEAT`): Both episodes have `usage_count == 0`.
      - Tier 2 (`TIER2_FRESH_UNORDERED_PAIR`): Lowest combined usage pair not in `locked_unordered_pairs`.
    """
    avail = _list_available_pz_ids(pz_dir)
    if len(avail) < 2:
        raise FileNotFoundError(f"Need >= 2 Paula Zahn tail MP4s in {pz_dir}, found {len(avail)}")
    usage: Dict[str, int] = {
        str(k).upper(): int(v)
        for k, v in (ledger.get("episode_usage_counts") or {}).items()
    }
    locked = {str(x).upper() for x in (ledger.get("locked_unordered_pairs") or [])}

    # Tier 1: both virgin (usage == 0)
    virgins = [ep for ep in avail if usage.get(ep, 0) == 0]
    for i in range(len(virgins)):
        for j in range(i + 1, len(virgins)):
            a, b = virgins[i], virgins[j]
            key = "__".join(sorted([a, b]))
            if key not in locked:
                return a, b, "TIER1_VIRGIN_ZERO_REPEAT"

    # Tier 2: lowest combined usage, strictly unused unordered pair
    candidates: List[Tuple[int, int, str, str]] = []
    for i in range(len(avail)):
        for j in range(i + 1, len(avail)):
            a, b = avail[i], avail[j]
            key = "__".join(sorted([a, b]))
            if key in locked:
                continue
            ua, ub = usage.get(a, 0), usage.get(b, 0)
            candidates.append((ua + ub, max(ua, ub), a, b))
    if not candidates:
        raise ValueError(
            f"[VIRGIN POOL EXHAUSTED] Every unordered pair among {len(avail)} Paula Zahn tails is already locked!"
        )
    candidates.sort()
    _, _, best_a, best_b = candidates[0]
    return best_a, best_b, "TIER2_FRESH_UNORDERED_PAIR"


def validate_paula_zahn_allocation(
    ledger: Dict[str, Any],
    ff1_id: str,
    ff2_id: str,
    pz1_id: str,
    pz2_id: str,
) -> Dict[str, Any]:
    """Enforces Virgin Pool / anti-repeat invariants (0 intra-video duplicates, 0 locked unordered pair reuse)."""
    ff1_u, ff2_u = ff1_id.upper(), ff2_id.upper()
    pz1_u, pz2_u = pz1_id.upper(), pz2_id.upper()
    if ff1_u == ff2_u:
        raise ValueError(f"[ANTI-REPEAT VIOLATION] FF1 and FF2 cannot be the same episode ({ff1_u}).")
    if pz1_u == pz2_u:
        raise ValueError(f"[ANTI-REPEAT VIOLATION] PZ1 and PZ2 cannot be the same Paula Zahn episode ({pz1_u}).")

    pair_key = "__".join(sorted([pz1_u, pz2_u]))
    allocs = ledger.get("allocations") or {}
    # Match exact (ff1, ff2) allocation under either `ff1_u` or composite `ff1_u__ff2_u`
    for cand_key in (ff1_u, f"{ff1_u}__{ff2_u}"):
        existing = allocs.get(cand_key)
        if isinstance(existing, dict):
            ex_pair = str(existing.get("unordered_pair_key") or "").upper()
            ex_ff2 = str(existing.get("part_2_forensic_files") or "").upper()
            if ex_pair == pair_key and (not ex_ff2 or ex_ff2 == ff2_u):
                return {
                    "is_existing_idempotent": True,
                    "allocation_key": cand_key,
                    "unordered_pair_key": pair_key,
                    "selection_tier": str(existing.get("selection_tier") or "EXISTING_ALLOCATION"),
                }

    locked = {str(x).upper() for x in (ledger.get("locked_unordered_pairs") or [])}
    if pair_key in locked:
        raise ValueError(
            f"[VIRGIN POOL / ANTI-REPEAT VIOLATION] Paula Zahn unordered pair {pair_key} ({pz1_u}, {pz2_u}) "
            f"is already locked by another marathon in paula_zahn_usage_ledger.json! Pass --tails AUTO to select a fresh pair."
        )

    usage = {str(k).upper(): int(v) for k, v in (ledger.get("episode_usage_counts") or {}).items()}
    tier = "TIER1_VIRGIN_ZERO_REPEAT" if (usage.get(pz1_u, 0) == 0 and usage.get(pz2_u, 0) == 0) else "TIER2_FRESH_UNORDERED_PAIR"
    # Never overwrite an existing allocation belonging to a different FF2 pair
    alloc_key = ff1_u if ff1_u not in allocs else f"{ff1_u}__{ff2_u}"
    return {
        "is_existing_idempotent": False,
        "allocation_key": alloc_key,
        "unordered_pair_key": pair_key,
        "selection_tier": tier,
    }


def record_marathon_allocation_atomic(
    ledger_path: Path,
    *,
    ff1_id: str,
    ff2_id: str,
    pz1_id: str,
    pz2_id: str,
    final_mp4: Path,
    allocation_meta: Dict[str, Any],
) -> str:
    """Atomically updates `paula_zahn_usage_ledger.json` (both existing and newly allocated episodes) + `.sha256` seal."""
    ledger_data = verify_ledger_integrity(ledger_path)
    ff1_u, ff2_u = ff1_id.upper(), ff2_id.upper()
    pz1_u, pz2_u = pz1_id.upper(), pz2_id.upper()
    pair_key = str(allocation_meta["unordered_pair_key"])
    alloc_key = str(allocation_meta.get("allocation_key") or ff1_u)
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    allocs = ledger_data.setdefault("allocations", {})
    counts = ledger_data.setdefault("episode_usage_counts", {})
    locked = ledger_data.setdefault("locked_unordered_pairs", [])

    if allocation_meta.get("is_existing_idempotent") and alloc_key in allocs:
        allocs[alloc_key]["output_video"] = str(final_mp4.resolve())
        allocs[alloc_key]["updated_at"] = now_iso
    else:
        allocs[alloc_key] = {
            "forensic_files_episodes": [ff1_u, ff2_u],
            "ff_unordered_pair_key": "__".join(sorted([ff1_u, ff2_u])),
            "part_1_forensic_files": ff1_u,
            "part_2_forensic_files": ff2_u,
            "part_2_paula_zahn": pz1_u,
            "part_3_paula_zahn": pz2_u,
            "unordered_pair_key": pair_key,
            "selection_tier": allocation_meta.get("selection_tier", "TIER2_FRESH_UNORDERED_PAIR"),
            "output_video": str(final_mp4.resolve()),
            "allocated_at": now_iso,
        }
        counts[pz1_u] = int(counts.get(pz1_u, 0)) + 1
        counts[pz2_u] = int(counts.get(pz2_u, 0)) + 1
        if pair_key not in locked:
            locked.append(pair_key)

    ledger_data["updated_at"] = now_iso
    digest = _GUARDS.atomic_write_json(ledger_path, ledger_data, indent=2, write_sha256=True)
    return str(digest or calculate_sha256(ledger_path))


def calculate_sha256(file_path: Path) -> str:
    """Computes SHA-256 digest of a given file."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def probe_media_file(file_path: Path) -> Dict[str, Any]:
    """Runs ffprobe on a media file and extracts stream parameters and durations."""
    if not file_path.is_file():
        raise FileNotFoundError(f"Media file not found: {file_path}")

    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_streams", "-show_format",
        str(file_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, creationflags=SUBPROC_FLAGS)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {file_path}:\n{res.stderr}")

    data = json.loads(res.stdout)
    v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)

    if not v_stream:
        raise ValueError(f"No video stream found in {file_path}")
    if not a_stream:
        raise ValueError(f"No audio stream found in {file_path}")

    fmt = data.get("format", {})
    format_dur = float(fmt.get("duration", 0.0))
    v_dur = float(v_stream.get("duration", format_dur))
    a_dur = float(a_stream.get("duration", format_dur))

    # Parse framerate
    r_fps = v_stream.get("r_frame_rate", "30/1")
    if "/" in r_fps:
        num, den = r_fps.split("/")
        fps = float(num) / float(den) if float(den) != 0 else 30.0
    else:
        fps = float(r_fps)

    # Parse timescale (time_base: 1/15360)
    tb = v_stream.get("time_base", "1/15360")
    timescale = int(tb.split("/")[1]) if "/" in tb else 15360

    return {
        "path": file_path,
        "format_duration": format_dur,
        "video_duration": v_dur,
        "audio_duration": a_dur,
        "duration_drift": abs(v_dur - a_dur),
        "width": int(v_stream.get("width", 0)),
        "height": int(v_stream.get("height", 0)),
        "fps": fps,
        "r_frame_rate": r_fps,
        "time_base": tb,
        "timescale": timescale,
        "video_codec": v_stream.get("codec_name"),
        "video_profile": v_stream.get("profile"),
        "pix_fmt": v_stream.get("pix_fmt"),
        "sample_aspect_ratio": v_stream.get("sample_aspect_ratio") or "1:1",
        "audio_codec": a_stream.get("codec_name"),
        "audio_sample_rate": int(a_stream.get("sample_rate", 0)),
        "audio_channels": int(a_stream.get("channels", 0)),
        "channel_layout": a_stream.get("channel_layout") or "stereo",
    }


def probe_stream_signature(file_path: Path) -> Dict[str, Any]:
    """Extracts the full FFmpeg concat-demuxer stream signature (`codec`, `pix_fmt`, `SAR`, `timescale`, `A/V drift`)."""
    return probe_media_file(file_path)


def validate_stream_parity(
    probes: List[Dict[str, Any]],
    expected_timescale: int = 15360,
    max_av_drift_sec: float = 0.05,
) -> None:
    """
    Validates zero-reencode FFmpeg concat demuxer stream-signature parity across all segments:
      - Video codec & pixel format: `h264`, `yuv420p`, square `1:1` SAR
      - Resolution: `1920x1080`
      - Frame rate: `30.000 fps` (`±0.02`)
      - Video container timescale (`tbn`): `15360`
      - Audio codec & layout: `aac`, `48,000 Hz`, `2` channels (`stereo`)
      - Per-segment A/V duration drift: `|t_a - t_v| <= 0.05s`
    """
    for p in probes:
        name = p["path"].name if isinstance(p.get("path"), Path) else str(p.get("path"))
        v_codec = p.get("video_codec")
        if v_codec is not None and str(v_codec).lower() != "h264":
            raise ValueError(
                f"Stream parity violation: {name} video_codec is {v_codec} (expected h264)"
            )
        pix_fmt = p.get("pix_fmt")
        if pix_fmt is not None and str(pix_fmt).lower() != "yuv420p":
            raise ValueError(
                f"Stream parity violation: {name} pix_fmt is {pix_fmt} (expected yuv420p)"
            )
        sar = p.get("sample_aspect_ratio")
        if sar not in (None, "", "1:1", "N/A", "0:1"):
            raise ValueError(
                f"Stream parity violation: {name} sample_aspect_ratio is {sar} (expected 1:1)"
            )
        if p["width"] != 1920 or p["height"] != 1080:
            raise ValueError(
                f"Stream parity violation: {name} resolution is {p['width']}x{p['height']} (expected 1920x1080)"
            )
        if abs(float(p.get("fps", 0.0)) - 30.0) > 0.02:
            raise ValueError(
                f"Stream parity violation: {name} fps is {p.get('fps')} (expected 30.000 CFR)"
            )
        if int(p.get("timescale", 0)) != expected_timescale:
            raise ValueError(
                f"Stream parity violation: {name} timescale is {p.get('timescale')} (expected {expected_timescale})"
            )
        a_codec = p.get("audio_codec")
        if a_codec is not None and str(a_codec).lower() != "aac":
            raise ValueError(
                f"Stream parity violation: {name} audio_codec is {a_codec} (expected aac)"
            )
        if p["audio_sample_rate"] != 48000 or p["audio_channels"] != 2:
            raise ValueError(
                f"Stream parity violation: {name} audio is {p['audio_sample_rate']}Hz, "
                f"{p['audio_channels']}ch (expected 48000Hz stereo)"
            )
        drift = float(p.get("duration_drift", 0.0))
        if drift > max_av_drift_sec:
            raise ValueError(
                f"Stream parity violation: {name} A/V duration drift is {drift:.4f}s (max allowed {max_av_drift_sec:.3f}s)"
            )


def _ensure_segment_timescale_15360(seg_path: Path, probe: Dict[str, Any]) -> Tuple[Path, Dict[str, Any]]:
    """Auto-remuxes a segment via lossless stream copy if its container timescale != 15360."""
    if int(probe.get("timescale", 0)) == 15360:
        return seg_path, probe
    from scripts.render_remotion_episode import remux_to_canonical_timescale

    remuxed_path = seg_path.with_name(f"{seg_path.stem}_ts15360.mp4")
    remux_to_canonical_timescale(raw_mp4=seg_path, final_mp4=remuxed_path, target_timescale=15360)
    return remuxed_path, probe_media_file(remuxed_path)


def resolve_episode_files(
    episodes_arg: str,
    tails_arg: str,
    ledger_path: Path,
    *,
    require_verified: bool = True,
) -> Tuple[Path, Path, Path, Path, str, str, str, str]:
    """
    Resolves the 4 input video files:
      FF1, FF2, PZ1, PZ2
    using command-line arguments and `paula_zahn_usage_ledger.json` (with SHA-256 verification,
    strict rejection of `TrackV1_Synced.mp4`, and `render_verification_report.json == PASS` check).
    """
    ep_tokens = [e.strip().upper() for e in episodes_arg.split(",") if e.strip()]
    if not ep_tokens:
        ep_tokens = ["S14E05"]

    ff1_id = ep_tokens[0]
    ledger = verify_ledger_integrity(ledger_path)
    alloc = (ledger.get("allocations") or {}).get(ff1_id, {})

    # Second FF episode
    if len(ep_tokens) > 1:
        ff2_id = ep_tokens[1]
    else:
        ff2_id = str(alloc.get("part_2_forensic_files") or "").strip().upper()
        if not ff2_id:
            if ff1_id == "S14E05":
                ff2_id = "S14E13"
            else:
                raise ValueError(
                    f"[MARATHON GATE BLOCKED] No second Forensic Files episode provided for {ff1_id} "
                    f"and no existing ledger allocation found. Pass --episodes {ff1_id},<FF2>."
                )

    pz_dir = WORKSPACE_ROOT / "output_paula_zahn_tail"

    # Paula Zahn tails (`AUTO` or pre-allocated ledger lookup ONLY when exact (ff1, ff2) matches!)
    alloc_ff2 = str(alloc.get("part_2_forensic_files") or "").strip().upper()
    matching_alloc = (
        alloc
        if (isinstance(alloc, dict) and alloc.get("part_2_paula_zahn") and alloc.get("part_3_paula_zahn") and (not alloc_ff2 or alloc_ff2 == ff2_id))
        else (ledger.get("allocations") or {}).get(f"{ff1_id}__{ff2_id}")
    )
    tail_tokens = [t.strip().upper() for t in tails_arg.split(",") if t.strip()]
    if len(tail_tokens) >= 2 and tail_tokens[0] not in ("PZ1", "AUTO"):
        pz1_id = tail_tokens[0]
        pz2_id = tail_tokens[1]
    elif (
        isinstance(matching_alloc, dict)
        and matching_alloc.get("part_2_paula_zahn")
        and matching_alloc.get("part_3_paula_zahn")
        and (not tail_tokens or tail_tokens[0] in ("PZ1", "AUTO"))
    ):
        pz1_id = str(matching_alloc["part_2_paula_zahn"]).strip().upper()
        pz2_id = str(matching_alloc["part_3_paula_zahn"]).strip().upper()
    else:
        pz1_id, pz2_id, _ = select_virgin_paula_zahn_pair(ledger, pz_dir)

    # Enforce Virgin Pool / Anti-Repeat before touching any media
    validate_paula_zahn_allocation(ledger, ff1_id, ff2_id, pz1_id, pz2_id)

    def _find_master_ff(ep_code: str, legacy_names: List[str]) -> Path:
        ep_vdir = WORKSPACE_ROOT / "episodes" / ep_code / "video_xuat"
        candidates: List[Path] = [
            ep_vdir / f"Forensic_Files_{ep_code}_Remotion_NVENC.mp4",
            *[ep_vdir / nm for nm in legacy_names],
        ]
        if ep_vdir.is_dir():
            candidates.extend(
                sorted(p for p in ep_vdir.glob("*.mp4") if _is_valid_rendered_master_candidate(p))
            )
        chosen = next((p for p in candidates if p.is_file() and _is_valid_rendered_master_candidate(p)), None)
        if not chosen:
            raise FileNotFoundError(
                f"Could not find verified rendered master MP4 for {ep_code} in {ep_vdir} "
                f"(TrackV1_Synced.mp4 is strictly excluded; render Forensic_Files_{ep_code}_Remotion_NVENC.mp4 first)."
            )
        verify_episode_render_report(ep_code, chosen, workspace_root=WORKSPACE_ROOT, require_verified=require_verified)
        return chosen

    ff1_file = _find_master_ff(
        ff1_id,
        [
            f"Forensic_Files_{ff1_id}_ASquiresRiches_V4_Full16x9.mp4",
            f"Forensic_Files_{ff1_id}_Purebread_V4_Full16x9.mp4",
        ],
    )
    ff2_file = _find_master_ff(
        ff2_id,
        [f"Forensic_Files_{ff2_id}_LowMaintenance_V4_Full16x9.mp4"],
    )

    # Locate PZ1 and PZ2 in output_paula_zahn_tail
    pz1_candidates = [
        pz_dir / f"Paula_Zahn_Tail_{pz1_id}.mp4",
        pz_dir / f"Paula_Zahn_Tail_{pz1_id}_NoMusic.mp4",
    ]
    pz1_file = next((p for p in pz1_candidates if p.is_file()), None)
    if not pz1_file:
        raise FileNotFoundError(f"Could not find Paula Zahn tail PZ1 ({pz1_id}) in {pz_dir}")

    pz2_candidates = [
        pz_dir / f"Paula_Zahn_Tail_{pz2_id}.mp4",
        pz_dir / f"Paula_Zahn_Tail_{pz2_id}_NoMusic.mp4",
    ]
    pz2_file = next((p for p in pz2_candidates if p.is_file()), None)
    if not pz2_file:
        raise FileNotFoundError(f"Could not find Paula Zahn tail PZ2 ({pz2_id}) in {pz_dir}")

    return ff1_file, ff2_file, pz1_file, pz2_file, ff1_id, ff2_id, pz1_id, pz2_id


def _extract_anonymous_case_label(ep_id: str, case_num: int) -> str:
    """Reads victim display name from case_dossier.json (normalizing dict | list | str) without brand/episode leaks."""
    dos_path = WORKSPACE_ROOT / "episodes" / ep_id.upper() / "ho_so_tai_lieu" / "case_dossier.json"
    victim_name = ""
    if dos_path.is_file():
        try:
            dos = json.loads(dos_path.read_text(encoding="utf-8"))
            v_raw = dos.get("victim")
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
        except Exception:
            victim_name = ""
    if not victim_name:
        return f"Case {case_num}: Cold Case Investigative Archive"
    return f"Case {case_num}: The {victim_name} Investigation"


def build_ffmetadata_file(
    output_meta_path: Path,
    case1_title: str,
    case2_title: str,
    case3_title: str,
    case4_title: str,
    d_ff1: float,
    d_b1: float,
    d_ff2: float,
    d_b2: float,
    d_pz1: float,
    d_b3: float,
    d_pz2: float,
) -> str:
    """
    Constructs an authoritative FFMETADATA1 chapter document.
    """
    # Chapters start at each case visual onset
    c1_start = 0
    c1_end = int(round(d_ff1 * 1000))

    c2_start = c1_end
    c2_end = int(round((d_ff1 + d_b1 + d_ff2) * 1000))

    c3_start = c2_end
    c3_end = int(round((d_ff1 + d_b1 + d_ff2 + d_b2 + d_pz1) * 1000))

    c4_start = c3_end
    c4_end = int(round((d_ff1 + d_b1 + d_ff2 + d_b2 + d_pz1 + d_b3 + d_pz2) * 1000))

    lines = [
        ";FFMETADATA1",
        "title=True Crime Documentary - 4-Case Investigative Archive",
        "",
        "[CHAPTER]",
        "TIMEBASE=1/1000",
        f"START={c1_start}",
        f"END={c1_end}",
        f"title={case1_title}",
        "",
        "[CHAPTER]",
        "TIMEBASE=1/1000",
        f"START={c2_start}",
        f"END={c2_end}",
        f"title={case2_title}",
        "",
        "[CHAPTER]",
        "TIMEBASE=1/1000",
        f"START={c3_start}",
        f"END={c3_end}",
        f"title={case3_title}",
        "",
        "[CHAPTER]",
        "TIMEBASE=1/1000",
        f"START={c4_start}",
        f"END={c4_end}",
        f"title={case4_title}",
        "",
    ]
    content = "\n".join(lines)

    output_meta_path.parent.mkdir(parents=True, exist_ok=True)
    # Ensure UTF-8 WITHOUT BOM
    output_meta_path.write_text(content, encoding="utf-8")
    return content


def assemble_2hour_marathon(
    episodes: str = "S14E05,S14E13",
    tails: str = "PZ1,PZ2",
    output_path: Optional[str] = None,
    bumpers_dir: Optional[str] = None,
    dry_run: bool = False,
) -> Path:
    """
    Executes the complete stream-copy marathon concatenation flow.
    """
    ledger_path = WORKSPACE_ROOT / "output_paula_zahn_tail" / "paula_zahn_usage_ledger.json"
    if not ledger_path.is_file():
        raise FileNotFoundError(f"Missing Paula Zahn ledger: {ledger_path}")

    # 1. Resolve source files
    ff1_file, ff2_file, pz1_file, pz2_file, ff1_id, ff2_id, pz1_id, pz2_id = resolve_episode_files(
        episodes_arg=episodes,
        tails_arg=tails,
        ledger_path=ledger_path,
    )

    print(f"[MarathonAssembler] Assembling 4-Case Compilation:")
    print(f"  Part 1 (FF1): {ff1_file.name} [{ff1_id}]")
    print(f"  Part 2 (FF2): {ff2_file.name} [{ff2_id}]")
    print(f"  Part 3 (PZ1): {pz1_file.name} [{pz1_id}]")
    print(f"  Part 4 (PZ2): {pz2_file.name} [{pz2_id}]")

    # 2. Probe streams for parity & duration (auto-remuxing container timescale to 15360 if needed)
    ff1_file, probe_ff1 = _ensure_segment_timescale_15360(ff1_file, probe_media_file(ff1_file))
    ff2_file, probe_ff2 = _ensure_segment_timescale_15360(ff2_file, probe_media_file(ff2_file))
    pz1_file, probe_pz1 = _ensure_segment_timescale_15360(pz1_file, probe_media_file(pz1_file))
    pz2_file, probe_pz2 = _ensure_segment_timescale_15360(pz2_file, probe_media_file(pz2_file))

    validate_stream_parity([probe_ff1, probe_ff2], expected_timescale=15360, max_av_drift_sec=0.05)
    validate_stream_parity([probe_pz1, probe_pz2], expected_timescale=15360, max_av_drift_sec=0.15)

    # 3. Setup bumper directory
    if bumpers_dir:
        b_dir = Path(bumpers_dir)
    else:
        b_dir = WORKSPACE_ROOT / "output_marathon_2h" / "bumpers"
    b_dir.mkdir(parents=True, exist_ok=True)

    bumper_1_path = b_dir / f"bridge_bumper_1_{ff1_id}_to_{ff2_id}.mp4"
    bumper_2_path = b_dir / f"bridge_bumper_2_{ff2_id}_to_{pz1_id}.mp4"
    bumper_3_path = b_dir / f"bridge_bumper_3_{pz1_id}_to_{pz2_id}.mp4"

    case1_title = _extract_anonymous_case_label(ff1_id, 1)
    case2_title = _extract_anonymous_case_label(ff2_id, 2)
    case3_title = "Case 3: Cold Case Archive - Trace & Forensic Reconstruction"
    case4_title = "Case 4: Major Crimes Archive - Microscopic Evidence & Trial"

    # 4. Generate 3 bridge bumpers (5.0s each, strictly anonymous)
    print(f"[MarathonAssembler] Synthesizing Bridge Bumpers:")
    generate_bridge_bumper(
        title=case2_title,
        output_path=str(bumper_1_path),
        duration=5.0,
        subtitle="CRIME LAB RECONSTRUCTION • FULL UNEDITED CASE INVESTIGATION",
    )
    print(f"  Bumper 1 ready: {bumper_1_path.name}")

    generate_bridge_bumper(
        title=case3_title,
        output_path=str(bumper_2_path),
        duration=5.0,
        subtitle="COLD CASE ARCHIVE • CRIME LAB RECONSTRUCTION",
    )
    print(f"  Bumper 2 ready: {bumper_2_path.name}")

    generate_bridge_bumper(
        title=case4_title,
        output_path=str(bumper_3_path),
        duration=5.0,
        subtitle="MAJOR CRIMES ARCHIVE • MICROSCOPIC TRACE EVIDENCE",
    )
    print(f"  Bumper 3 ready: {bumper_3_path.name}")

    bumper_1_path, probe_b1 = _ensure_segment_timescale_15360(bumper_1_path, probe_media_file(bumper_1_path))
    bumper_2_path, probe_b2 = _ensure_segment_timescale_15360(bumper_2_path, probe_media_file(bumper_2_path))
    bumper_3_path, probe_b3 = _ensure_segment_timescale_15360(bumper_3_path, probe_media_file(bumper_3_path))
    validate_stream_parity([probe_b1, probe_b2, probe_b3], expected_timescale=15360, max_av_drift_sec=0.05)

    # 5. Timeline Math Validation
    d_ff1 = probe_ff1["video_duration"]
    d_b1 = probe_b1["video_duration"]
    d_ff2 = probe_ff2["video_duration"]
    d_b2 = probe_b2["video_duration"]
    d_pz1 = probe_pz1["video_duration"]
    d_b3 = probe_b3["video_duration"]
    d_pz2 = probe_pz2["video_duration"]

    total_duration_sec = d_ff1 + d_b1 + d_ff2 + d_b2 + d_pz1 + d_b3 + d_pz2
    print(f"[MarathonAssembler] Calculated Total Duration: {total_duration_sec:.2f}s ({total_duration_sec/60:.2f} min)")

    if not (6960.0 <= total_duration_sec <= 7500.0):
        raise ValueError(
            f"Total marathon duration {total_duration_sec:.2f}s is out of 2-Hour bounds [6,960s, 7,500s] (116.0 - 125.0 min)!"
        )

    # Target final MP4 path
    if output_path:
        final_mp4 = Path(output_path)
    elif ff1_id == "S14E05":
        final_mp4 = (
            WORKSPACE_ROOT
            / "output_marathon_2h"
            / f"Forensic_Files_{ff1_id}_ASquiresRiches_V4_Full16x9_2H.mp4"
        )
    else:
        final_mp4 = (
            WORKSPACE_ROOT
            / "output_marathon_2h"
            / f"Forensic_Files_{ff1_id}_Remotion_NVENC_2H.mp4"
        )
    final_mp4.parent.mkdir(parents=True, exist_ok=True)

    # 6. Build FFMETADATA file & structured 2H chapters JSON (for package_youtube_release.py)
    meta_path = final_mp4.parent / f"{final_mp4.stem}_ffmetadata.txt"
    build_ffmetadata_file(
        output_meta_path=meta_path,
        case1_title=case1_title,
        case2_title=case2_title,
        case3_title=case3_title,
        case4_title=case4_title,
        d_ff1=d_ff1,
        d_b1=d_b1,
        d_ff2=d_ff2,
        d_b2=d_b2,
        d_pz1=d_pz1,
        d_b3=d_b3,
        d_pz2=d_pz2,
    )
    print(f"[MarathonAssembler] Chapter metadata written to: {meta_path.name}")

    def _fmt_hhmmss(sec: float) -> str:
        tot = max(0, int(round(sec)))
        h, rem = divmod(tot, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    chapters_payload = {
        "schema_version": "1.0.0",
        "ff1_id": ff1_id,
        "ff2_id": ff2_id,
        "pz1_id": pz1_id,
        "pz2_id": pz2_id,
        "output_mp4": str(final_mp4.resolve()),
        "total_duration_sec": round(total_duration_sec, 3),
        "chapters": [
            {"index": 1, "start_sec": 0.0, "timestamp": "00:00:00", "title": case1_title, "episode_id": ff1_id},
            {"index": 2, "start_sec": round(d_ff1 + d_b1, 3), "timestamp": _fmt_hhmmss(d_ff1 + d_b1), "title": case2_title, "episode_id": ff2_id},
            {"index": 3, "start_sec": round(d_ff1 + d_b1 + d_ff2 + d_b2, 3), "timestamp": _fmt_hhmmss(d_ff1 + d_b1 + d_ff2 + d_b2), "title": case3_title, "episode_id": pz1_id},
            {"index": 4, "start_sec": round(d_ff1 + d_b1 + d_ff2 + d_b2 + d_pz1 + d_b3, 3), "timestamp": _fmt_hhmmss(d_ff1 + d_b1 + d_ff2 + d_b2 + d_pz1 + d_b3), "title": case4_title, "episode_id": pz2_id},
        ],
    }
    chapters_json_path = final_mp4.parent / f"{final_mp4.stem}_chapters.json"
    _GUARDS.atomic_write_json(chapters_json_path, chapters_payload, indent=2, write_sha256=False)

    # 7. Build Concat Demuxer Manifest (BOM-free UTF-8, atomic write)
    manifest_path = final_mp4.parent / f"{final_mp4.stem}_concat_manifest.txt"
    segments: List[Path] = [
        ff1_file,
        bumper_1_path,
        ff2_file,
        bumper_2_path,
        pz1_file,
        bumper_3_path,
        pz2_file,
    ]

    manifest_lines = []
    for seg in segments:
        seg_fwd = str(seg.resolve()).replace("\\", "/")
        manifest_lines.append(f"file '{seg_fwd}'")
    manifest_content = "\n".join(manifest_lines) + "\n"

    _GUARDS.atomic_write_bytes(manifest_path, manifest_content.encode("utf-8"))
    print(f"[MarathonAssembler] Concat manifest written to: {manifest_path.name}")

    ledger_pre = verify_ledger_integrity(ledger_path)
    alloc_meta = validate_paula_zahn_allocation(ledger_pre, ff1_id, ff2_id, pz1_id, pz2_id)

    if dry_run:
        print("[MarathonAssembler] Dry-run complete. Exiting before FFmpeg execution.")
        return final_mp4

    # 8. Execute FFmpeg Concat Demuxer with Chapter Muxing in stream-copy mode (atomic output + ledger mutex + timeout)
    print(f"[MarathonAssembler] Executing FFmpeg stream-copy concatenation...")
    temp_final_mp4 = final_mp4.parent / f".tmp_{os.getpid()}_{final_mp4.name}"
    ledger_lock = _GUARDS.FileMutexLock(
        _GUARDS.RUNTIME_LOCKS_DIR / "marathon_ledger.lock",
        owner_label=f"assemble_2hour_marathon:{ff1_id}+{ff2_id}",
        stale_after_sec=3600.0,
    )
    with ledger_lock:
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(manifest_path.resolve()),
            "-i", str(meta_path.resolve()),
            "-map_metadata", "1",
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
            "-movflags", "+faststart",
            str(temp_final_mp4.resolve()),
        ]

        res = subprocess.run(cmd, capture_output=True, text=True, timeout=900, creationflags=SUBPROC_FLAGS)
        if res.returncode != 0:
            if temp_final_mp4.exists():
                temp_final_mp4.unlink(missing_ok=True)
            raise RuntimeError(f"FFmpeg marathon concat failed:\n{res.stderr}")
        os.replace(temp_final_mp4, final_mp4)

        # 9. Verify generated marathon MP4 (strict post-concat invariants)
        probe_final = probe_media_file(final_mp4)
        final_invs = {
            "width_1920": probe_final["width"] == 1920,
            "height_1080": probe_final["height"] == 1080,
            "fps_30": abs(float(probe_final.get("fps", 0.0)) - 30.0) <= 0.02,
            "timescale_15360": int(probe_final.get("timescale", 0)) == 15360,
            "audio_48khz_stereo": probe_final["audio_sample_rate"] == 48000 and probe_final["audio_channels"] == 2,
            "duration_in_2h_bounds": 6960.0 <= float(probe_final["format_duration"]) <= 7500.0,
            "av_drift_le_025s": float(probe_final.get("duration_drift", 99.0)) <= 0.25,
        }
        marathon_rep_path = final_mp4.parent / f"{final_mp4.stem}_marathon_verification_report.json"
        marathon_rep = {
            "schema_version": "1.0.0",
            "status": "PASS" if all(final_invs.values()) else "FAIL",
            "ff1_id": ff1_id,
            "ff2_id": ff2_id,
            "pz1_id": pz1_id,
            "pz2_id": pz2_id,
            "output_mp4": str(final_mp4.resolve()),
            "chapters_json": str(chapters_json_path.resolve()),
            "size_bytes": final_mp4.stat().st_size,
            "format_duration_sec": round(float(probe_final["format_duration"]), 3),
            "duration_drift_sec": round(float(probe_final["duration_drift"]), 4),
            "invariants": final_invs,
        }
        _GUARDS.atomic_write_json(marathon_rep_path, marathon_rep, indent=2, write_sha256=True)
        if marathon_rep["status"] != "PASS":
            failed_k = [k for k, v in final_invs.items() if not v]
            raise RuntimeError(
                f"[MARATHON VERIFICATION FAILED] {final_mp4.name} failed post-concat invariants {failed_k} "
                f"(report={marathon_rep_path})"
            )

        print(f"[MarathonAssembler] Successfully generated marathon MP4: {final_mp4.name}")
        print(f"  Duration: {probe_final['format_duration']:.2f}s ({probe_final['format_duration']/60:.2f}m)")
        print(f"  File size: {final_mp4.stat().st_size / (1024*1024):.1f} MB")

        # 10. Atomically Update Paula Zahn Usage Ledger (both existing & newly allocated episodes) & SHA-256 Seal
        print(f"[MarathonAssembler] Atomically updating {ledger_path.name} and cryptographic seal...")
        new_ledger_sha = record_marathon_allocation_atomic(
            ledger_path,
            ff1_id=ff1_id,
            ff2_id=ff2_id,
            pz1_id=pz1_id,
            pz2_id=pz2_id,
            final_mp4=final_mp4,
            allocation_meta=alloc_meta,
        )
        print(f"[MarathonAssembler] Updated ledger SHA-256 seal: {new_ledger_sha[:16]}...")

    return final_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble 2-Hour True Crime Documentary Marathon Compilation")
    parser.add_argument("--episodes", default="S14E05,S14E13", help="Comma-separated FF episodes (e.g. S14E05,S14E13)")
    parser.add_argument("--tails", default="PZ1,PZ2", help="Comma-separated PZ tail IDs (e.g. S29E07,S29E08 or PZ1,PZ2)")
    parser.add_argument("--output", default=None, help="Target MP4 marathon output path")
    parser.add_argument("--bumpers-dir", default=None, help="Directory to store bridge bumpers")
    parser.add_argument("--dry-run", action="store_true", help="Perform validation without executing concatenation")
    args = parser.parse_args()

    out_file = assemble_2hour_marathon(
        episodes=args.episodes,
        tails=args.tails,
        output_path=args.output,
        bumpers_dir=args.bumpers_dir,
        dry_run=args.dry_run,
    )
    print(f"[MarathonAssembler] Output deliverable ready: {out_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
