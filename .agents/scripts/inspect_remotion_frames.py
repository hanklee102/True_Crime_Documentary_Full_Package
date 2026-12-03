#!/usr/bin/env python3
"""
Automated MCP Frame Inspection Client (Feature 8)
==================================================
Connects to the Remotion REST daemon on port 3123, requests still preview renders
for specified episode keyframe timestamps, verifies full-bleed 1080p (1920x1080)
resolution and non-blank luminance, saves stills, and outputs `inspection_report.json`.

Usage:
    python scripts/inspect_remotion_frames.py --episode S14E05
    python scripts/inspect_remotion_frames.py --episode S14E05 --timestamps 5.0,15.0,45.0,120.0,430.0 --port 3123
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.parse
import urllib.request

try:
    from PIL import Image, ImageStat
except ImportError:
    print("ERROR: Pillow is required. Please install with 'pip install Pillow'.", file=sys.stderr)
    sys.exit(1)


WORKSPACE_ROOT = Path(__file__).resolve().parent.parent


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_daemon_health(port: int, host: str = "127.0.0.1") -> Dict[str, Any]:
    """Verifies that the Remotion REST daemon is healthy."""
    url = f"http://{host}:{port}/api/health"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MCP-Frame-Inspector/1.0"})
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                data = json.loads(response.read().decode("utf-8"))
                return data
            raise RuntimeError(f"Health check returned HTTP {response.status}")
    except Exception as exc:
        raise ConnectionError(
            f"Remotion REST daemon is not responding at http://{host}:{port}/api/health: {exc}\n"
            f"Please verify that the Remotion REST server is running (e.g. 'node server.js' in Remotion_Studio)."
        ) from exc


def render_still(
    composition_id: str,
    time_sec: float,
    port: int = 3123,
    host: str = "127.0.0.1",
    show_debug_hud: bool = True,
    timeout_sec: float = 60.0,
) -> Dict[str, Any]:
    """Dispatches a render still request to the Remotion REST daemon."""
    url = f"http://{host}:{port}/api/render/still"
    payload = {
        "compositionId": composition_id,
        "timeSec": time_sec,
        "showDebugHud": show_debug_hud,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "MCP-Frame-Inspector/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        return json.loads(resp.read().decode("utf-8"))


def inspect_image_file(image_path: Path) -> Dict[str, Any]:
    """Inspects rendered image using PIL to verify 1920x1080 dimensions and non-blank luminance."""
    if not image_path.exists():
        return {
            "status": "FAIL",
            "failure_reason": f"Rendered image file missing: {image_path}",
            "dimensions": [0, 0],
            "file_size_bytes": 0,
            "mean_luminance": 0.0,
            "std_luminance": 0.0,
        }

    file_size = image_path.stat().st_size
    if file_size == 0:
        return {
            "status": "FAIL",
            "failure_reason": "Rendered frame is empty (0 bytes)",
            "dimensions": [0, 0],
            "file_size_bytes": 0,
            "mean_luminance": 0.0,
            "std_luminance": 0.0,
        }

    with Image.open(image_path) as im:
        width, height = im.size
        gray_im = im.convert("L")
        stat = ImageStat.Stat(gray_im)
        mean_luma = float(stat.mean[0])
        std_luma = float(stat.stddev[0])

    is_1080p = (width == 1920 and height == 1080)
    is_not_black = mean_luma >= 5.0
    is_not_flat = std_luma >= 3.0

    failures = []
    if not is_1080p:
        failures.append(f"Dimensions {width}x{height} != 1920x1080")
    if not is_not_black:
        failures.append(f"Mean luminance {mean_luma:.2f} < 5.0 (pure black / blank)")
    if not is_not_flat:
        failures.append(f"Luminance stddev {std_luma:.2f} < 3.0 (flat blank frame)")

    status = "PASS" if not failures else "FAIL"
    return {
        "status": status,
        "failure_reason": "; ".join(failures) if failures else None,
        "dimensions": [width, height],
        "file_size_bytes": file_size,
        "mean_luminance": round(mean_luma, 2),
        "std_luminance": round(std_luma, 2),
    }


def inspect_remotion_frames(
    episode: str,
    timestamps: List[float],
    port: int = 3123,
    output_dir: Optional[Path] = None,
    show_debug_hud: bool = True,
) -> Dict[str, Any]:
    norm_ep = episode.strip().upper()
    comp_id = f"ForensicFiles-{norm_ep}"

    if output_dir is None:
        target_dir = WORKSPACE_ROOT / "episodes" / norm_ep / "thanh_pham_kiem_dinh" / "inspection_stills"
    else:
        target_dir = Path(output_dir)

    target_dir.mkdir(parents=True, exist_ok=True)

    print(f"[*] Checking Remotion REST daemon health at port {port}...")
    health = check_daemon_health(port)
    print(f"[+] Daemon is healthy (Remotion {health.get('remotionVersion', 'unknown')}, service: {health.get('service', 'unknown')})")

    available_comps = [c.get("compositionId") for c in health.get("compositions", [])]
    if comp_id not in available_comps:
        print(f"[!] Warning: Composition '{comp_id}' not explicitly listed in health check. Available: {available_comps}")

    print(f"[*] Starting frame inspection for {comp_id} across {len(timestamps)} timestamps: {timestamps}")
    frame_results: List[Dict[str, Any]] = []

    for t in timestamps:
        t_start = time.time()
        print(f"  -> Rendering still at {t:.2f}s...", end="", flush=True)
        try:
            render_res = render_still(
                composition_id=comp_id,
                time_sec=t,
                port=port,
                show_debug_hud=show_debug_hud,
            )
            raw_output = render_res.get("outputPath")
            elapsed_ms = render_res.get("elapsedMs", int((time.time() - t_start) * 1000))
            frame_num = render_res.get("frame", int(round(t * 30.0)))

            if not raw_output or not os.path.isfile(raw_output):
                raise FileNotFoundError(f"Rendered still outputPath missing or invalid: {raw_output}")

            dest_filename = f"frame_{t:.2f}s.jpg"
            dest_path = target_dir / dest_filename
            shutil.copy2(raw_output, dest_path)

            analysis = inspect_image_file(dest_path)
            record = {
                "timestamp_sec": t,
                "frame_number": frame_num,
                "dimensions": analysis["dimensions"],
                "file_size_bytes": analysis["file_size_bytes"],
                "elapsed_ms": elapsed_ms,
                "mean_luminance": analysis["mean_luminance"],
                "std_luminance": analysis["std_luminance"],
                "status": analysis["status"],
                "failure_reason": analysis["failure_reason"],
                "image_path": str(dest_path),
            }
            frame_results.append(record)
            print(f" Done ({elapsed_ms}ms) -> [{record['status']}] {record['dimensions'][0]}x{record['dimensions'][1]}, Luma={record['mean_luminance']}")

        except Exception as exc:
            print(f" FAILED: {exc}")
            frame_results.append({
                "timestamp_sec": t,
                "frame_number": int(round(t * 30.0)),
                "dimensions": [0, 0],
                "file_size_bytes": 0,
                "elapsed_ms": int((time.time() - t_start) * 1000),
                "mean_luminance": 0.0,
                "std_luminance": 0.0,
                "status": "FAIL",
                "failure_reason": str(exc),
                "image_path": None,
            })

    total_frames = len(frame_results)
    passed_frames = sum(1 for r in frame_results if r["status"] == "PASS")
    failed_frames = total_frames - passed_frames
    overall_status = "PASS" if failed_frames == 0 else "FAIL"

    report_data = {
        "episode_id": norm_ep,
        "composition_id": comp_id,
        "port": port,
        "inspected_at": utc_now_iso(),
        "total_frames": total_frames,
        "passed_frames": passed_frames,
        "failed_frames": failed_frames,
        "overall_status": overall_status,
        "output_directory": str(target_dir),
        "frames": frame_results,
    }

    report_path = target_dir / "inspection_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report_data, f, indent=2)

    # Print summary table
    print("\n" + "=" * 110)
    print(f"                       REMOTION MCP FRAME INSPECTION REPORT — {comp_id}")
    print("=" * 110)
    print(f"{'Timestamp':<10} | {'Frame':<6} | {'Dimensions':<11} | {'File Size':<10} | {'Mean Luma':<10} | {'Std Luma':<9} | {'Elapsed':<9} | {'Status':<6} | Failure Reason")
    print("-" * 110)
    for r in frame_results:
        ts_str = f"{r['timestamp_sec']:.2f}s"
        fn_str = str(r["frame_number"])
        dim_str = f"{r['dimensions'][0]}x{r['dimensions'][1]}" if r["dimensions"][0] else "N/A"
        sz_kb = f"{r['file_size_bytes'] / 1024:.1f} KB" if r["file_size_bytes"] else "0 KB"
        luma_str = f"{r['mean_luminance']:.2f}"
        std_str = f"{r['std_luminance']:.2f}"
        el_str = f"{r['elapsed_ms']}ms"
        status_str = r["status"]
        reason_str = r["failure_reason"] or "-"
        print(f"{ts_str:<10} | {fn_str:<6} | {dim_str:<11} | {sz_kb:<10} | {luma_str:<10} | {std_str:<9} | {el_str:<9} | {status_str:<6} | {reason_str}")
    print("=" * 110)
    print(f"OVERALL RESULT: {passed_frames}/{total_frames} PASSED ({overall_status})")
    print(f"Inspection report saved to: {report_path}\n")

    return report_data


def main() -> int:
    parser = argparse.ArgumentParser(description="Automated MCP Frame Inspection Client for Remotion Studio")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E05)")
    parser.add_argument(
        "--timestamps",
        default="5.0,15.0,45.0,120.0,430.0",
        help="Comma-separated timestamps in seconds (default: 5.0,15.0,45.0,120.0,430.0)",
    )
    parser.add_argument("--port", type=int, default=3123, help="Remotion REST API port (default: 3123)")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Custom output directory (default: episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/inspection_stills)",
    )
    parser.add_argument("--show-hud", dest="show_hud", action="store_true", default=True, help="Include debug HUD (default: True)")
    parser.add_argument("--no-hud", dest="show_hud", action="store_false", help="Disable debug HUD")

    args = parser.parse_args()

    try:
        ts_list = [float(x.strip()) for x in args.timestamps.split(",") if x.strip()]
    except ValueError as exc:
        print(f"ERROR: Invalid timestamps format '{args.timestamps}': {exc}", file=sys.stderr)
        return 1

    out_dir = Path(args.output_dir) if args.output_dir else None

    try:
        res = inspect_remotion_frames(
            episode=args.episode,
            timestamps=ts_list,
            port=args.port,
            output_dir=out_dir,
            show_debug_hud=args.show_hud,
        )
        return 0 if res["overall_status"] == "PASS" else 1
    except Exception as exc:
        print(f"FATAL ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
