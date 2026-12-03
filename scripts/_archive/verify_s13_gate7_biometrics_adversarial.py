#!/usr/bin/env python3
"""
Empirical Adversarial Verification Harness for Gate 7 Biometrics:
Evaluates all 50 Season 13 episodes (S13E01..S13E50).
Verifies:
1. Canonical quotas: len(nan_nhan/*.jpg) >= 2, len(hung_thu/*.jpg) >= 2
2. Intra-folder face validity
3. Cross-folder non-identity: SFace cosine < 0.28 between all victim and suspect portraits
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

import cv2
from core.adapters.portrait_identity_verifier import PortraitIdentityVerifier


def verify_all_gate7_biometrics() -> Dict[str, Any]:
    verifier = PortraitIdentityVerifier.instance()
    episodes_dir = WORKSPACE_ROOT / "episodes"

    results = {}
    all_passed = True
    max_cross_cosine_overall = -1.0
    worst_pair_overall = None
    episodes_below_threshold = []
    episodes_above_or_equal_threshold = []

    def load_faces(folder: Path):
        out = []
        for p in sorted(folder.glob("*.jpg")):
            if p.name.startswith("_"):
                continue
            img = cv2.imread(str(p))
            if img is None:
                continue
            det = verifier.detect_faces_and_features(img)
            human = [f for f in det if not f.get("is_stone_statue")]
            if human:
                out.append((p.name, human))
        return out

    for i in range(1, 51):
        ep = f"S13E{i:02d}"
        nan_dir = episodes_dir / ep / "nan_nhan"
        hung_dir = episodes_dir / ep / "hung_thu"

        if not nan_dir.is_dir() or not hung_dir.is_dir():
            print(f"[{ep}] ERROR: Missing directories nan_nhan or hung_thu")
            all_passed = False
            continue

        nan_imgs = [p for p in nan_dir.glob("*.jpg") if not p.name.startswith("_")]
        hung_imgs = [p for p in hung_dir.glob("*.jpg") if not p.name.startswith("_")]

        if len(nan_imgs) < 2 or len(hung_imgs) < 2:
            print(f"[{ep}] QUOTA FAIL: nan_nhan={len(nan_imgs)}, hung_thu={len(hung_imgs)}")
            all_passed = False

        cross_res = verifier.verify_cross_folder_non_identity(
            nan_dir, hung_dir, max_allowed_cosine=0.28
        )
        passed = cross_res.get("passed", False)
        collisions = cross_res.get("collisions", [])

        faces_a = load_faces(nan_dir)
        faces_b = load_faces(hung_dir)

        max_sim = 0.0
        worst_pair = None
        for na, fla in faces_a:
            for nb, flb in faces_b:
                sim = verifier.max_identity_similarity(fla, flb)
                if sim > max_sim:
                    max_sim = sim
                    worst_pair = (na, nb, round(sim, 4))

        if max_sim > max_cross_cosine_overall:
            max_cross_cosine_overall = max_sim
            worst_pair_overall = (ep, worst_pair)

        if not passed or len(collisions) > 0 or max_sim >= 0.28:
            print(f"[{ep}] FAIL: max_sim={max_sim:.4f} >= 0.28, collisions={collisions}")
            all_passed = False
            episodes_above_or_equal_threshold.append((ep, max_sim, worst_pair))
        else:
            episodes_below_threshold.append((ep, max_sim, worst_pair))

        results[ep] = {
            "nan_count": len(nan_imgs),
            "hung_count": len(hung_imgs),
            "max_cosine": round(max_sim, 4),
            "worst_pair": worst_pair,
            "passed": passed and max_sim < 0.28,
        }

    print("=" * 60)
    print("BIOMETRIC EMPIRICAL AUDIT RESULTS (S13E01..S13E50)")
    print("=" * 60)
    print(f"Total Episodes Evaluated: {len(results)}/50")
    print(f"Episodes with max SFace cosine < 0.28: {len(episodes_below_threshold)}/50")
    print(f"Episodes failing threshold (cosine >= 0.28): {len(episodes_above_or_equal_threshold)}/50")
    print(f"Maximum Cross-Folder SFace Cosine: {max_cross_cosine_overall:.4f} ({worst_pair_overall})")
    print(f"Strict Safety Margin Below 0.28: {0.28 - max_cross_cosine_overall:.4f}")
    print(f"Final Biometric Integrity Verdict: {'PASS' if all_passed else 'FAIL'}")
    print("=" * 60)

    # Sort top 10 highest cosine similarity episodes
    top10 = sorted(results.items(), key=lambda x: x[1]["max_cosine"], reverse=True)[:10]
    print("\nTop 10 Highest Cross-Folder SFace Cosine Values:")
    for ep, data in top10:
        print(f"  {ep}: max_cosine={data['max_cosine']:.4f} | pair={data['worst_pair']} | quotas=(nan:{data['nan_count']}, hung:{data['hung_count']})")

    return {
        "all_passed": all_passed,
        "max_cosine": max_cross_cosine_overall,
        "results": results,
    }


if __name__ == "__main__":
    res = verify_all_gate7_biometrics()
    sys.exit(0 if res["all_passed"] else 1)
