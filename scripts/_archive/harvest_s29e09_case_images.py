"""
Harvests authentic case archival photos for Evelyn Kay Day / S29E09 case:
- Greeley, Colorado historic sites & architecture
- Weld County Courthouse & Sheriff law enforcement
- Aims Community College & college campus
- Forensic DNA & crime lab analysis
- 1970s Datsun vehicle & period vehicles
Full bleed 1920x1080 (16:9) cropping with upper-focal priority (0% synthetic PIL cards).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.parse
from typing import Any, Dict, List

import cv2
import numpy as np
from PIL import Image
import requests

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

OUT_DIR = Path("d:/True_Crime_Documentary_Full_Package/assets/broll_cache/s29e09/case_photos")
MANIFEST_PATH = Path("d:/True_Crime_Documentary_Full_Package/assets/broll_cache/s29e09/case_assets_manifest.json")

SEARCH_QUERIES = [
    "Greeley, Colorado",
    "Weld County Courthouse Colorado",
    "Aims Community College",
    "Colorado State Patrol car",
    "Crime scene tape police investigation",
    "DNA electrophoresis gel forensic laboratory",
    "Police interrogation room detective",
    "Datsun station wagon vintage",
    "Fingerprint identification forensic science",
    "Weld County Colorado",
    "Forensic scientist microscope laboratory",
    "Police detective notebook crime evidence",
    "Courtroom gavel trial judge",
    "Cold case file homicide investigation",
    "Weld County Sheriff vehicle",
]


WM_HEADERS = {
    "User-Agent": "ForensicDocumentaryBuilder/1.0 (https://commons.wikimedia.org; educational documentary)"
}


def search_wikimedia(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    session = requests.Session()
    session.headers.update(WM_HEADERS)
    api_url = "https://commons.wikimedia.org/w/api.php"
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrnamespace": "6",
        "gsrlimit": str(limit),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
    }
    for attempt in range(3):
        try:
            resp = session.get(api_url, params=params, timeout=20)
            if resp.status_code == 200:
                data = resp.json()
                break
            time.sleep(1.0)
        except Exception as e:
            if attempt == 2:
                print(f"  [ERROR querying '{query}']: {e}")
                return []
            time.sleep(1.0)
    else:
        return []

    pages = data.get("query", {}).get("pages", {})
    results: List[Dict[str, Any]] = []
    for _, page in pages.items():
        infos = page.get("imageinfo", [])
        if not infos:
            continue
        info = infos[0]
        url = info.get("url")
        mime = info.get("mime", "")
        w = info.get("width", 0)
        h = info.get("height", 0)
        if not url or not mime.startswith("image/"):
            continue
        # Avoid svg/icon/tiny images
        if w < 400 or h < 300:
            continue
        results.append({
            "title": page.get("title", ""),
            "url": url,
            "width": w,
            "height": h,
            "query": query,
        })
    return results


def crop_to_16x9_full_bleed(img: np.ndarray, target_w: int = 1920, target_h: int = 1080) -> np.ndarray:
    h, w = img.shape[:2]
    target_aspect = target_w / target_h
    current_aspect = w / h

    if current_aspect > target_aspect:
        # Image is wider than 16:9 -> crop sides
        new_w = int(h * target_aspect)
        x0 = (w - new_w) // 2
        cropped = img[:, x0:x0 + new_w]
    else:
        # Image is taller than 16:9 -> upper-focal crop (y0 = 0.21 * (h - new_h))
        new_h = int(w / target_aspect)
        y0 = int(0.21 * (h - new_h))
        y0 = max(0, min(y0, h - new_h))
        cropped = img[y0:y0 + new_h, :]

    resized = cv2.resize(cropped, (target_w, target_h), interpolation=cv2.INTER_LANCZOS4)
    return resized


def harvest_all() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update(WM_HEADERS)

    harvested: List[Dict[str, Any]] = []
    idx = 1

    print("[Image Harvester] Starting Wikimedia harvesting for S29E09...")
    for q in SEARCH_QUERIES:
        print(f"  Searching: '{q}'...")
        items = search_wikimedia(q, limit=3)
        for it in items:
            title_slug = re.sub(r"[^\w\d_-]", "_", it["title"])[:40]
            out_filename = f"s29e09_photo_{idx:02d}_{title_slug}.jpg"
            out_path = OUT_DIR / out_filename

            if out_path.exists() and out_path.stat().st_size > 10000:
                print(f"    [EXISTS] {out_filename}")
                harvested.append({
                    "id": f"s29e09_img_{idx:02d}",
                    "file_path": str(out_path),
                    "source_url": it["url"],
                    "query": it["query"],
                    "dimensions": [1920, 1080],
                })
                idx += 1
                continue

            try:
                r = session.get(it["url"], timeout=30)
                if r.status_code != 200:
                    continue
                arr = np.frombuffer(r.content, np.uint8)
                img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if img is None:
                    continue

                processed = crop_to_16x9_full_bleed(img)
                cv2.imwrite(str(out_path), processed, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                print(f"    [SAVED] {out_filename} (1920x1080 full-bleed)")

                harvested.append({
                    "id": f"s29e09_img_{idx:02d}",
                    "file_path": str(out_path),
                    "source_url": it["url"],
                    "query": it["query"],
                    "dimensions": [1920, 1080],
                })
                idx += 1
                time.sleep(0.3)
            except Exception as e:
                print(f"    [FAIL] {e}")

    print(f"\n[Image Harvester] Total harvested images: {len(harvested)}")
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump({
            "episode_id": "S29E09",
            "case_name": "Evelyn Kay Day Cold Case (Greeley, Colorado)",
            "count": len(harvested),
            "assets": harvested,
        }, f, indent=2, ensure_ascii=False)
    print(f"[Image Harvester] Manifest saved to {MANIFEST_PATH}")


if __name__ == "__main__":
    harvest_all()
