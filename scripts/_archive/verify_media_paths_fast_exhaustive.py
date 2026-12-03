import os
import sys
import json
import cv2
import numpy as np
from typing import Dict, List, Set, Tuple

if sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

WORKSPACE_ROOT = r"d:\True_Crime_Documentary_Full_Package"
WS_DRAFTS_ROOT = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts")

def check_magic_bytes(path: str) -> Tuple[bool, str]:
    try:
        with open(path, "rb") as f:
            header = f.read(64)
    except Exception as e:
        return False, f"Could not read header: {e}"

    if len(header) < 4:
        return False, f"File too small ({len(header)} bytes)"

    ext = os.path.splitext(path)[1].lower()
    if ext in (".jpg", ".jpeg"):
        if header[:3] != b"\xff\xd8\xff":
            return False, f"Invalid JPEG magic bytes: {header[:4].hex()}"
    elif ext == ".png":
        if header[:8] != b"\x89PNG\r\n\x1a\n":
            return False, f"Invalid PNG magic bytes: {header[:8].hex()}"
    elif ext in (".mp4", ".mov"):
        if b"ftyp" not in header[:32] and b"moov" not in header[:32]:
            return False, f"Missing ftyp/moov box in MP4: {header[:16].hex()}"
    return True, "OK"

def detect_pil_card(path: str) -> Tuple[bool, float]:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        return False, 0.0
    small = cv2.resize(img, (480, 270), interpolation=cv2.INTER_AREA)
    b = small[:, :, 0].astype(np.float32)
    g = small[:, :, 1].astype(np.float32)
    r = small[:, :, 2].astype(np.float32)

    parchment_mask = (
        (b >= 218.0) & (b <= 245.0)
        & (g >= 228.0) & (g <= 252.0)
        & (r >= 233.0) & (r <= 255.0)
        & ((r - b) >= 8.0) & ((r - b) <= 22.0)
    )
    ratio = float(np.mean(parchment_mask))
    return (ratio >= 0.52), round(ratio, 4)

def main():
    print("=" * 80)
    print("EXHAUSTIVE MEDIA PATH & CLIP VERIFICATION ACROSS ALL 50 SEASON 13 DRAFTS")
    print("=" * 80)

    drafts = sorted([d for d in os.listdir(WS_DRAFTS_ROOT) if d.startswith("Forensic_Files_S13") and "V4_Full16x9" in d])
    print(f"Found {len(drafts)} drafts.")

    total_materials = 0
    total_segments = 0
    all_media_paths: Set[str] = set()
    broken_paths = []
    zero_byte_files = []
    invalid_headers = []
    synthetic_cards = []
    unresolved_segments = []

    per_draft_stats = []

    for d in drafts:
        dc_path = os.path.join(WS_DRAFTS_ROOT, d, "draft_content.json")
        with open(dc_path, "r", encoding="utf-8") as f:
            dc = json.load(f)

        materials = dc.get("materials", {}).get("videos", [])
        tracks = dc.get("tracks", [])
        v_mats = {m["id"]: m for m in materials}

        d_broken = []
        d_zero = []
        d_header_err = []
        d_syn = []
        d_unresolved = []

        # 1. Test every material in materials.videos
        for m in materials:
            total_materials += 1
            m_path = str(m.get("path") or "").strip()
            all_media_paths.add(m_path)

            if not m_path or not os.path.isfile(m_path):
                d_broken.append((m.get("id"), m_path))
                continue

            sz = os.path.getsize(m_path)
            if sz == 0:
                d_zero.append(m_path)
                continue

            ok_hdr, msg = check_magic_bytes(m_path)
            if not ok_hdr:
                d_header_err.append((m_path, msg))

            ext = os.path.splitext(m_path)[1].lower()
            if ext in (".jpg", ".jpeg", ".png", ".webp") or m.get("type") == "photo":
                is_syn, r = detect_pil_card(m_path)
                if is_syn:
                    d_syn.append((m_path, r))

        # 2. Test every segment in all tracks
        d_segs = 0
        for trk in tracks:
            for s in trk.get("segments", []):
                total_segments += 1
                d_segs += 1
                mid = s.get("material_id")
                if mid not in v_mats:
                    d_unresolved.append((trk.get("type"), s.get("id"), mid))

        if d_broken: broken_paths.extend(d_broken)
        if d_zero: zero_byte_files.extend(d_zero)
        if d_header_err: invalid_headers.extend(d_header_err)
        if d_syn: synthetic_cards.extend(d_syn)
        if d_unresolved: unresolved_segments.extend(d_unresolved)

        status = "PASS" if not (d_broken or d_zero or d_header_err or d_syn or d_unresolved) else "FAIL"
        per_draft_stats.append({
            "draft": d,
            "status": status,
            "materials_count": len(materials),
            "segments_count": d_segs,
        })

    print(f"\nTotal drafts checked: {len(drafts)}")
    print(f"Total materials.videos entries across 50 drafts: {total_materials}")
    print(f"Unique physical media files on disk: {len(all_media_paths)}")
    print(f"Total timeline segments across all tracks: {total_segments}")
    print(f"Broken media paths (file missing): {len(broken_paths)}")
    print(f"0-byte empty files: {len(zero_byte_files)}")
    print(f"Invalid magic bytes/headers: {len(invalid_headers)}")
    print(f"Synthetic PIL cards: {len(synthetic_cards)}")
    print(f"Unresolved segment material_ids: {len(unresolved_segments)}")

    if broken_paths:
        print("\n[!] Broken media paths:")
        for bp in broken_paths[:10]:
            print("   ", bp)
    if zero_byte_files:
        print("\n[!] 0-byte files:")
        for z in zero_byte_files[:10]:
            print("   ", z)
    if invalid_headers:
        print("\n[!] Invalid headers:")
        for ih in invalid_headers[:10]:
            print("   ", ih)
    if synthetic_cards:
        print("\n[!] Synthetic cards:")
        for sc in synthetic_cards[:10]:
            print("   ", sc)
    if unresolved_segments:
        print("\n[!] Unresolved segments:")
        for us in unresolved_segments[:10]:
            print("   ", us)

    if not (broken_paths or zero_byte_files or invalid_headers or synthetic_cards or unresolved_segments):
        print("\n" + "=" * 80)
        print("[+] 100% EMPIRICAL VERIFICATION COMPLETE: ALL MEDIA PATHS AND SEGMENTS PASS!")
        print("    - 0 broken paths across all materials")
        print("    - 0 zero-byte files")
        print("    - 0 invalid headers")
        print("    - 0 synthetic PIL cards")
        print(f"    - 0 unresolved segments across all {total_segments} timeline clips")
        print("=" * 80)

if __name__ == "__main__":
    main()
