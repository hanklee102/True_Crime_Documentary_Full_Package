#!/usr/bin/env python3
r"""
Full Batch 8-Gate Adversarial Audit for Season 13 (S13E01 through S13E50).
Runs scripts/audit_episode_adversarial.py sequentially across all 50 episodes,
validating strict binary veto compliance across all 8 quantitative production gates:
- Gate 1: Visual Provenance & Anti-Synthetic Check (pHash > 10, 0 PIL cards)
- Gate 2: Conditional DAR Framing & Coupled Audio (scale=1.0/1.3347, vol=1.0, 0 audio tracks)
- Gate 3: 3-Stage Visual Pacing & Witness Bounds (witness 2.0s-4.0s, B-roll hold >= 2.2s, Act 3 >= 3.8s)
- Gate 4: Semantic Action-Level Veto & Active Speaker Veto (0 unauthorized actions, 0 speaking-head overlays)
- Gate 5: Motion Dynamics & Alternating Photo Zoom (photo zoom ~2.0%/s, 0 photo static, >= 14 unique photos)
- Gate 6: CapCut PC v140.0.0 4-Track Integrity (len(tracks)==4, version 140.0.0, Timelines/project.json intact)
- Gate 7: Canonical 8-Folder Asset Quotas (all 8 folders meet quotas, cold open >= 22 clips, dur >= 2.45s)
- Gate 8: YouTube Packaging & SHA-256 Cryptographic Seal (title, description, 22 tags, 1280x720 thumbnail, sha256)
"""

import os
import sys
import json
import time
import subprocess
from typing import Dict, List, Any

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

WORKSPACE_ROOT = r"d:\True_Crime_Documentary_Full_Package"
AUDIT_SCRIPT = os.path.join(WORKSPACE_ROOT, "scripts", "audit_episode_adversarial.py")
OUTPUT_SUMMARY = os.path.join(
    WORKSPACE_ROOT, ".agents", "teamwork", "worker_s13_production_1", "s13_adversarial_audit_summary.json"
)


def run_audit_for_episode(ep_id: str) -> Dict[str, Any]:
    t0 = time.time()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    cmd = [sys.executable, AUDIT_SCRIPT, "--episode", ep_id]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env)
    dur = time.time() - t0

    stdout = proc.stdout.strip()
    stderr = proc.stderr.strip()

    # Attempt to extract JSON from stdout
    audit_data = {}
    lines = stdout.splitlines()
    json_start = -1
    for i, line in enumerate(lines):
        if line.strip().startswith("{"):
            json_start = i
            break
    if json_start >= 0:
        json_str = "\n".join(lines[json_start:])
        try:
            audit_data = json.loads(json_str)
        except Exception:
            pass

    verdict = audit_data.get("final_verdict", "FAIL" if proc.returncode != 0 else "UNKNOWN")
    veto = audit_data.get("binary_veto_exercised", proc.returncode != 0)
    gates = audit_data.get("gate_verdicts", {})
    tickets = audit_data.get("remediation_tickets", [])

    return {
        "episode_id": ep_id,
        "returncode": proc.returncode,
        "duration_sec": round(dur, 2),
        "verdict": verdict,
        "binary_veto": veto,
        "gates": {k: v.get("status") for k, v in gates.items()},
        "tickets_count": len(tickets),
        "raw_json": audit_data,
        "stderr": stderr if proc.returncode != 0 else "",
    }


def main():
    print("=" * 75)
    print("LAUNCHING BATCH 8-GATE ADVERSARIAL AUDIT FOR SEASON 13 (S13E01..S13E50)")
    print("=" * 75)

    passed = []
    failed = []
    all_results = []
    start_all = time.time()

    for i in range(1, 51):
        ep_id = f"S13E{i:02d}"
        print(f"[{i:02d}/50] Auditing {ep_id}...", end=" ", flush=True)
        res = run_audit_for_episode(ep_id)
        all_results.append(res)

        if res["returncode"] == 0 and res["verdict"] == "PASS" and not res["binary_veto"] and res["tickets_count"] == 0:
            passed.append(ep_id)
            print(f"PASS ({res['duration_sec']}s)")
        else:
            failed.append(ep_id)
            print(f"FAIL ({res['duration_sec']}s) - code {res['returncode']}, verdict: {res['verdict']}")
            if res.get("stderr"):
                print(f"       stderr: {res['stderr']}")

    total_dur = time.time() - start_all
    summary = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_episodes": 50,
        "passed_count": len(passed),
        "failed_count": len(failed),
        "total_duration_sec": round(total_dur, 2),
        "passed_episodes": passed,
        "failed_episodes": failed,
        "results": all_results,
    }

    os.makedirs(os.path.dirname(OUTPUT_SUMMARY), exist_ok=True)
    with open(OUTPUT_SUMMARY, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 75)
    print(f"BATCH AUDIT COMPLETE: {len(passed)}/50 PASSED, {len(failed)} FAILED in {total_dur:.1f}s")
    print(f"Detailed summary written to: {OUTPUT_SUMMARY}")
    print("=" * 75)

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
