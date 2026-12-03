#!/usr/bin/env python3
"""
Batch GPU UVR5 Full-Episode Stem Separator (`*_vocals_full.wav` + `*_orig_music_full.wav`)
for all 21 two-hour marathon videos (`S14E01..S14E21`) in `output_marathon_2h/marathon_2h_s14_batch_manifest.json`.

By deduplicating constituent parts (`ff1, ff2, pz1, pz2`) across the 21 two-hour videos,
separating the 37 unique remaining constituent episodes (19 Forensic Files 20m episodes +
18 Paula Zahn 40m episodes) provides 100% stem coverage for all 21 two-hour marathon videos
inless than half the time and disk space.
"""

from __future__ import annotations

import glob
import json
from pathlib import Path
import sys
import time
from typing import Dict, List, Tuple

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
REMOTION_SCRIPTS_DIR = WORKSPACE_ROOT / "Remotion_Studio" / "scripts"
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))
if str(REMOTION_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(REMOTION_SCRIPTS_DIR))

from selective_vocal_separator import MDXNetVocalIsolator
from scripts.suno_envelope_replace_s14e01_2h import (
    MODEL_PATH,
    STEMS_CACHE_DIR,
    separate_full_episode_uvr5,
)


def resolve_part_video_path(label: str) -> Path:
    """Resolves `S14E02` or `S29E02` to its canonical source MP4."""
    if label.startswith("S14E"):
        matches = sorted((WORKSPACE_ROOT / "episodes" / label / "video_xuat").glob("Forensic_Files_*.mp4"))
        if not matches:
            raise FileNotFoundError(f"Could not find video_xuat MP4 for {label}")
        return matches[0]
    else:
        p = WORKSPACE_ROOT / "output_paula_zahn_tail" / f"Paula_Zahn_Tail_{label}.mp4"
        if not p.is_file():
            raise FileNotFoundError(f"Could not find Paula Zahn tail MP4: {p}")
        return p


def collect_ordered_unique_parts() -> List[Tuple[str, Path, List[str]]]:
    """
    Reads `output_marathon_2h/marathon_2h_s14_batch_manifest.json` and returns
    all unique constituent episodes (`ff1, ff2, pz1, pz2`) in marathon episode order,
    along with which 2-hour marathon videos use each constituent part.
    """
    manifest_path = WORKSPACE_ROOT / "output_marathon_2h" / "marathon_2h_s14_batch_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    seen: Dict[str, Tuple[Path, List[str]]] = {}
    ordered_labels: List[str] = []

    for v in manifest["videos"]:
        ep_main = v["ff1"]
        for key in ("ff1", "ff2", "pz1", "pz2"):
            lbl = v[key]
            if lbl not in seen:
                vpath = resolve_part_video_path(lbl)
                seen[lbl] = (vpath, [ep_main])
                ordered_labels.append(lbl)
            else:
                if ep_main not in seen[lbl][1]:
                    seen[lbl][1].append(ep_main)

    return [(lbl, seen[lbl][0], seen[lbl][1]) for lbl in ordered_labels]


def main() -> None:
    t0 = time.time()
    STEMS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    parts = collect_ordered_unique_parts()

    print("=" * 95)
    print(f"BATCH GPU UVR5 STEM SEPARATION FOR ALL 21 MARATHON VIDEOS ({len(parts)} UNIQUE CONSTITUENT PARTS)")
    print("=" * 95)

    isolator = MDXNetVocalIsolator(str(MODEL_PATH))
    print(f"Active ONNX Execution Provider: {isolator.active_provider} ({isolator.session.get_providers()})")
    summary_path = STEMS_CACHE_DIR / "batch_uvr5_stems_manifest.json"

    completed = 0
    for idx, (label, vpath, used_by) in enumerate(parts, start=1):
        print(
            f"\n[{idx:02d}/{len(parts):02d}] Processing {label} ({vpath.name}) "
            f"| Used by 2H Marathons: {', '.join(used_by)}"
        )
        v_wav, m_wav, dur = separate_full_episode_uvr5(isolator, label, vpath)
        completed += 1
        elapsed_min = (time.time() - t0) / 60.0
        print(
            f"  -> Status: {completed}/{len(parts)} unique parts ready in cache "
            f"| Elapsed: {elapsed_min:.1f} min"
        )
        # Incremental manifest checkpoint after each episode
        ckpt_payload = {
            "status": "COMPLETE" if completed == len(parts) else "IN_PROGRESS",
            "completed_unique_parts": completed,
            "total_unique_parts": len(parts),
            "active_provider": isolator.active_provider,
            "elapsed_sec": round(time.time() - t0, 2),
            "stems_cache_dir": str(STEMS_CACHE_DIR),
        }
        summary_path.write_text(json.dumps(ckpt_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    summary_payload = {
        "status": "COMPLETE",
        "total_unique_parts": len(parts),
        "elapsed_sec": round(time.time() - t0, 2),
        "stems_cache_dir": str(STEMS_CACHE_DIR),
        "parts": [
            {
                "label": lbl,
                "source_video": str(vp),
                "used_by_marathons": ub,
                "vocals_wav": str(STEMS_CACHE_DIR / f"{lbl}_vocals_full.wav"),
                "orig_music_wav": str(STEMS_CACHE_DIR / f"{lbl}_orig_music_full.wav"),
            }
            for lbl, vp, ub in parts
        ],
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print("=" * 95)
    print(f"[ALL {len(parts)} UNIQUE PARTS SEPARATED & CACHED in {(time.time()-t0)/60.0:.1f} min] -> {STEMS_CACHE_DIR}")
    print("=" * 95)


if __name__ == "__main__":
    main()
