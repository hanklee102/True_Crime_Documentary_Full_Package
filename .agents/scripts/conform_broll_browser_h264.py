#!/usr/bin/env python3
"""
conform_broll_browser_h264.py
=============================
Conforms non-browser-compatible B-roll video files (e.g. Storyblocks HEVC Rext 4:2:2 10-bit
`yuv422p10le`, `yuv422p`, Apple ProRes, VP9, AV1, or >1080p 4K) in-place to 100% browser-native
`H.264 High/Main + yuv420p <= 1920x1080 @ 30fps + faststart` using NVIDIA NVENC (`h264_nvenc`).

Prevents `MediaPlaybackError` inside Remotion Studio (`HTMLVideoElement`) across all episodes.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from typing import Any, Iterable

PKG_ROOT = Path(__file__).resolve().parents[1]
SUBPROC_FLAGS = (
    getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
    if sys.platform == "win32"
    else 0
)

MEDIA_BUCKETS = {
    "video_vu_an": PKG_ROOT / "Video_Vu_An",
    "episodes": PKG_ROOT / "episodes",
    "storyblocks_pack": PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack",
    "broll_cache": PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "broll_cache",
    "downloads": PKG_ROOT / "Forensic_Files_iOS27_App" / "downloads",
    "assets": PKG_ROOT / "Forensic_Files_iOS27_App" / "assets",
    "shared_assets": PKG_ROOT / "assets",
    "templates": PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "templates",
}


def probe_video_stream(fp: Path) -> dict:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_name,profile,pix_fmt,width,height,r_frame_rate",
        "-of",
        "json",
        str(fp),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=SUBPROC_FLAGS,
    )
    if res.returncode != 0:
        return {}
    try:
        streams = json.loads(res.stdout or "{}").get("streams") or []
        return streams[0] if streams else {}
    except Exception:
        return {}


def is_browser_compatible_h264(info: dict) -> bool:
    if not info:
        return False
    codec = str(info.get("codec_name") or "").lower()
    pix_fmt = str(info.get("pix_fmt") or "").lower()
    width = int(info.get("width") or 0)
    height = int(info.get("height") or 0)
    if codec != "h264":
        return False
    if pix_fmt not in ("yuv420p", "yuvj420p"):
        return False
    if width > 1920 or height > 1080 or width <= 0 or height <= 0:
        return False
    return True


def transcode_in_place_nvenc(fp: Path, keep_audio: bool = False) -> tuple[bool, str]:
    tmp_out = fp.with_name(f"{fp.stem}.__nvenc_tmp__.mp4")
    if tmp_out.exists():
        try:
            tmp_out.unlink()
        except OSError:
            pass

    vf = (
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,"
        "scale='min(1920,iw)':'min(1080,ih)':force_original_aspect_ratio=decrease,"
        "pad=ceil(iw/2)*2:ceil(ih/2)*2"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-threads",
        "2",
        "-i",
        str(fp),
        "-map",
        "0:v:0",
        *(["-map", "0:a?"] if keep_audio else ["-an"]),
        "-vf",
        vf,
        "-r",
        "30",
        "-c:v",
        "h264_nvenc",
        "-preset",
        "p4",
        "-profile:v",
        "high",
        "-pix_fmt",
        "yuv420p",
        "-rc",
        "vbr",
        "-cq",
        "19",
        "-b:v",
        "0",
        *(["-c:a", "aac", "-b:a", "192k"] if keep_audio else []),
        "-movflags",
        "+faststart",
        "-f",
        "mp4",
        str(tmp_out),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=SUBPROC_FLAGS,
    )
    if res.returncode != 0 or not tmp_out.exists() or tmp_out.stat().st_size < 1024:
        if tmp_out.exists():
            tmp_out.unlink(missing_ok=True)
        return False, f"NVENC failed on {fp.name}: {res.stderr.strip()[:240]}"

    verify = probe_video_stream(tmp_out)
    if not is_browser_compatible_h264(verify):
        tmp_out.unlink(missing_ok=True)
        return False, f"Post-verify failed on {fp.name}: {verify}"

    os.replace(str(tmp_out), str(fp))
    return True, f"Conformed {fp.name} -> h264/yuv420p ({verify.get('width')}x{verify.get('height')})"


def resolve_timeline_media_to_disk(src: str) -> Path | None:
    clean = str(src or "").replace("\\", "/").strip("/")
    parts = clean.split("/")
    if len(parts) >= 3 and parts[0] == "media" and parts[1] in MEDIA_BUCKETS:
        return MEDIA_BUCKETS[parts[1]].joinpath(*parts[2:])
    cand = Path(src)
    if cand.is_absolute() and cand.exists():
        return cand
    return None


def collect_timeline_priority_files(episode_id: str | None = None) -> list[Path]:
    tl_dir = PKG_ROOT / "Remotion_Studio" / "public" / "timelines"
    found: list[Path] = []
    seen: set[str] = set()
    if not tl_dir.exists():
        return found
    tl_files = (
        [tl_dir / f"{episode_id.lower()}.json"]
        if episode_id
        else sorted(tl_dir.glob("*.json"))
    )
    for tl_fp in tl_files:
        if not tl_fp.is_file():
            continue
        try:
            data = json.loads(tl_fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        for ov in data.get("overlays") or []:
            if str(ov.get("type") or "").upper() != "VIDEO":
                continue
            disk_fp = resolve_timeline_media_to_disk(str(ov.get("src") or ""))
            if disk_fp and disk_fp.is_file():
                key = str(disk_fp).lower()
                if key not in seen:
                    seen.add(key)
                    found.append(disk_fp)
    return found


def collect_episode_video_files(episode_id: str) -> list[Path]:
    ep_up = episode_id.upper()
    files = collect_timeline_priority_files(ep_up)
    seen = {str(p).lower() for p in files}
    ep_dir = PKG_ROOT / "episodes" / ep_up
    for sub in ("cold_open", "case_motion_broll"):
        folder = ep_dir / sub
        if not folder.is_dir():
            continue
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith((".mp4", ".mov")):
                fp = folder / fn
                key = str(fp).lower()
                if fp.is_file() and key not in seen:
                    seen.add(key)
                    files.append(fp)
    return files


def ensure_files_browser_h264(
    file_paths: Iterable[Path | str],
    workers: int = 2,
    keep_audio: bool = False,
    quiet_when_clean: bool = False,
) -> dict[str, Any]:
    """
    Probes candidate video files in parallel and conforms any non-browser-compatible clip
    (`HEVC 4:2:2 10-bit`, `ProRes`, `VP9`, `AV1`, `>1920x1080`) in-place via `h264_nvenc` (`yuv420p`).
    """
    t0 = time.perf_counter()
    deduped: list[Path] = []
    seen: set[str] = set()
    for raw in file_paths:
        if not raw:
            continue
        fp = Path(raw)
        if not fp.is_file():
            continue
        key = str(fp).lower()
        if key not in seen:
            seen.add(key)
            deduped.append(fp)

    if not deduped:
        return {"scanned": 0, "needs_conform": 0, "conformed": 0, "failed": 0, "failures": []}

    probe_workers = max(1, min(6, workers * 2))
    to_fix: list[Path] = []
    with ThreadPoolExecutor(max_workers=probe_workers) as pool:
        probe_map = {pool.submit(probe_video_stream, fp): fp for fp in deduped}
        for fut in as_completed(probe_map):
            fp = probe_map[fut]
            info = fut.result()
            if not is_browser_compatible_h264(info):
                to_fix.append(fp)

    to_fix.sort(key=lambda p: str(p).lower())
    if not to_fix:
        if not quiet_when_clean:
            print(f"[conform_broll_browser_h264] Scanned={len(deduped)} NeedsConform=0 ({time.perf_counter() - t0:.2f}s)")
        return {"scanned": len(deduped), "needs_conform": 0, "conformed": 0, "failed": 0, "failures": []}

    print(f"[conform_broll_browser_h264] Scanned={len(deduped)} NeedsConform={len(to_fix)} — conforming via h264_nvenc...")
    ok_count = 0
    fail_count = 0
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, min(3, workers))) as pool:
        futs = {pool.submit(transcode_in_place_nvenc, fp, keep_audio): fp for fp in to_fix}
        for idx, fut in enumerate(as_completed(futs), start=1):
            ok, msg = fut.result()
            if ok:
                ok_count += 1
                if idx <= 15 or idx % 15 == 0 or idx == len(to_fix):
                    print(f"  [{idx}/{len(to_fix)}] OK: {msg}")
            else:
                fail_count += 1
                failures.append(msg)
                print(f"  [{idx}/{len(to_fix)}] FAIL: {msg}", file=sys.stderr)

    elapsed = time.perf_counter() - t0
    print(
        f"[conform_broll_browser_h264] Done in {elapsed:.1f}s | Conformed={ok_count} Failed={fail_count}"
    )
    return {
        "scanned": len(deduped),
        "needs_conform": len(to_fix),
        "conformed": ok_count,
        "failed": fail_count,
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", "--episode-id", dest="episode", default=None, help="Scan/conform a specific episode")
    parser.add_argument("--timelines-only", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()

    if args.episode:
        all_candidates = collect_episode_video_files(args.episode)
    else:
        priority_files = collect_timeline_priority_files()
        seen = {str(p).lower() for p in priority_files}
        all_candidates = list(priority_files)

        if not args.timelines_only:
            scan_roots = [
                PKG_ROOT / "Video_Vu_An",
                PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "storyblocks_pack",
            ]
            for root in scan_roots:
                if not root.exists():
                    continue
                for dp, _, fns in os.walk(root):
                    for fn in sorted(fns):
                        if not fn.lower().endswith((".mp4", ".mov")):
                            continue
                        fp = Path(dp) / fn
                        k = str(fp).lower()
                        if k not in seen:
                            seen.add(k)
                            all_candidates.append(fp)

    summary = ensure_files_browser_h264(all_candidates, workers=args.workers, keep_audio=False)
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
