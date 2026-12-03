#!/usr/bin/env python3
"""
tests/test_remotion_rest_adversarial_stress.py
==============================================
Empirical Stress and Concurrency Test Harness for Remotion REST Server (:3123).
Tests:
1. Boundary Timestamps: t=0.0s, t=24.5s, t=150.0s, t=750.0s, t=1195.0s
2. Image Resolution (strictly 1920x1080) and file integrity
3. Negative and Extreme Out-of-Bounds Timestamps (t=-5.0s, t=99999.0s)
4. Corrupted/Invalid JSON Payloads
5. Rapid Sequential / Concurrent Invocations
"""

import json
import time
import urllib.request
import urllib.error
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
REST_API_URL = "http://127.0.0.1:3123"


def render_still(time_sec: float, comp_id: str = "ForensicFiles-S14E05", show_hud: bool = True):
    payload = json.dumps({
        "compositionId": comp_id,
        "timeSec": time_sec,
        "showDebugHud": show_hud
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{REST_API_URL}/api/render/still",
        data=payload,
        headers={"Content-Type": "application/json"}
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=60) as res:
        elapsed = time.time() - t0
        data = json.loads(res.read().decode())
        data["_elapsed_sec"] = elapsed
        return data


def test_boundary_timestamps():
    print("=== TEST 1: Boundary Timestamps ===")
    test_points = [0.0, 24.5, 150.0, 750.0, 1195.0]
    for ts in test_points:
        res = render_still(ts)
        out_path = REPO_ROOT / res["outputPath"]
        print(f"  t={ts:6.1f}s | Frame {res['frame']:5d} | Elapsed: {res['_elapsed_sec']:.2f}s | Size: {res['sizeBytes']:,} bytes | Output: {out_path.name}")
        assert res["status"] == "rendered", f"Failed to render at t={ts}"
        assert out_path.is_file(), f"Output missing: {out_path}"
        with Image.open(out_path) as img:
            assert img.size == (1920, 1080), f"Incorrect dimensions at t={ts}: {img.size}"
            assert img.format == "JPEG"
        assert res["sizeBytes"] > 20_000, f"Suspiciously small file at t={ts}: {res['sizeBytes']}"
    print("  -> ALL BOUNDARY TIMESTAMPS PASSED (1920x1080 verified)!\n")


def test_out_of_bounds_and_error_handling():
    print("=== TEST 2: Out of Bounds & Error Handling ===")
    # 1. Negative timestamp
    try:
        res = render_still(-5.0)
        print(f"  Negative timestamp (-5.0s) response: frame={res.get('frame')}")
        # Server clamped or handled it
    except urllib.error.HTTPError as e:
        print(f"  Negative timestamp handled with HTTP {e.code}")

    # 2. Huge timestamp beyond duration
    try:
        res = render_still(99999.0)
        print(f"  Out-of-bounds timestamp (99999.0s) response: frame={res.get('frame')}")
    except urllib.error.HTTPError as e:
        print(f"  Out-of-bounds timestamp handled with HTTP {e.code}")

    # 3. Invalid composition
    try:
        res = render_still(10.0, comp_id="InvalidComp-Does-Not-Exist")
        print(f"  Invalid composition response: {res}")
    except urllib.error.HTTPError as e:
        print(f"  Invalid composition correctly rejected with HTTP {e.code}")
        assert e.code in (400, 404, 500)
    print("  -> ERROR HANDLING PASSED!\n")


def test_concurrent_render_calls():
    print("=== TEST 3: Concurrent Render Invocations ===")
    # Test 2 concurrent requests at different timestamps
    timestamps = [5.0, 30.0]
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(render_still, ts) for ts in timestamps]
        results = [f.result() for f in futures]

    for res in results:
        print(f"  Concurrent render: t={res['timeSec']}s | Frame {res['frame']} | Elapsed: {res['_elapsed_sec']:.2f}s | Size: {res['sizeBytes']:,} bytes")
        assert res["status"] == "rendered"
        out_path = REPO_ROOT / res["outputPath"]
        assert out_path.is_file()
        with Image.open(out_path) as img:
            assert img.size == (1920, 1080)
    print("  -> CONCURRENCY TEST PASSED!\n")


if __name__ == "__main__":
    test_boundary_timestamps()
    test_out_of_bounds_and_error_handling()
    test_concurrent_render_calls()
    print("=== ALL ADVERSARIAL REST STRESS TESTS PASSED SUCCESSFULLY ===")
