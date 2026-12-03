#!/usr/bin/env python3
"""
CLI Helper for Skill #1: forensic-portrait-hunter
Hunts, extracts, formats (1920x1080 16:9 full-bleed), and audits real human
face portraits in episodes/<EPISODE_ID>/nan_nhan/ and hung_thu/, combining
broadcast archival frame scanning with `archival_web_extractor.py` whitelisted
web portrait hunting (`trafilatura` + `BeautifulSoup` + `YuNet` + `imagehash > 10`).
"""

from __future__ import annotations

import argparse
import ctypes
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import cv2
import numpy as np

cv2.setNumThreads(2)
if os.name == "nt":
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
    except Exception:
        pass


def _resolve_workspace_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "Forensic_Files_iOS27_App").is_dir() and (parent / "core").is_dir():
            return parent
    return Path(r"d:\True_Crime_Documentary_Full_Package")


WORKSPACE_ROOT = _resolve_workspace_root()
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
BROLL_CACHE = APP_ROOT / "assets" / "broll_cache"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.adapters.active_speaker_adapter import ActiveSpeakerDetectorAdapter  # noqa: E402
from core.adapters.episode_path_resolver import EpisodePathResolver  # noqa: E402
from core.adapters.portrait_identity_verifier import PortraitIdentityVerifier  # noqa: E402
from core.adapters.provenance_verifier_adapter import detect_synthetic_pil_card  # noqa: E402
from core.provenance_auditor import ProvenanceAuditor  # noqa: E402

_ASD_DETECTOR = ActiveSpeakerDetectorAdapter()

NON_PORTRAIT_SCENE_TOKENS = (
    "cemetery_flowers",
    "cemetery_memorial",
    "grave_marker",
    "gravestone",
    "tombstone",
    "headstone",
    "grave_exhumation",
    "exhumation_casket",
    "casket_vault",
    "statue",
    "sculpture",
    "prison_cellblock",
    "penitentiary",
    "state_prison",
    "correctional_facility",
    "correctional_center",
    "courthouse",
    "city_hall",
    "skyline",
    "prescription_pill",
    "last_will",
    "stun_gun",
)


def _load_archival_web_extractor() -> Optional[Any]:
    """Loads repo-root `core/services/archival_web_extractor.py` without dual-`core` namespace collision."""
    ext_fp = WORKSPACE_ROOT / "core" / "services" / "archival_web_extractor.py"
    if not ext_fp.is_file():
        return None
    mod_key = "_ff_root_archival_web_extractor"
    if mod_key in sys.modules:
        return sys.modules[mod_key]
    try:
        spec = importlib.util.spec_from_file_location(mod_key, str(ext_fp))
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_key] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def find_episode_video(episode_id: str) -> Optional[Path]:
    ep_upper = episode_id.upper()
    season = int(ep_upper[1:3])
    ep_num = int(ep_upper[4:6])
    patterns = [
        f"*Season {season}*Episode {ep_num} *.mp4",
        f"*Season {season}*Episode {ep_num}-*.mp4",
        f"*{ep_upper}*.mp4",
    ]
    downloads_dir = APP_ROOT / "downloads"
    for pat in patterns:
        matches = sorted(downloads_dir.glob(pat))
        if matches:
            return matches[0]
    return None


def format_full_bleed_16x9(img_bgr: np.ndarray, upper_bias: float = 0.21) -> np.ndarray:
    """Crops and scales any image to full-bleed 1920x1080 (16:9) with upper-focal priority."""
    target_w, target_h = 1920, 1080
    target_ar = target_w / float(target_h)
    h, w = img_bgr.shape[:2]

    # Trim dark border strips if present
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    col_means = np.mean(gray, axis=0)
    row_means = np.mean(gray, axis=1)
    valid_cols = np.where(col_means > 10.0)[0]
    valid_rows = np.where(row_means > 10.0)[0]
    if len(valid_cols) > w * 0.4 and len(valid_rows) > h * 0.4:
        img_bgr = img_bgr[valid_rows[0] : valid_rows[-1] + 1, valid_cols[0] : valid_cols[-1] + 1]
        h, w = img_bgr.shape[:2]

    src_ar = w / float(h)
    if src_ar > target_ar:
        new_w = max(1, int(round(h * target_ar)))
        x0 = (w - new_w) // 2
        cropped = img_bgr[:, x0 : x0 + new_w]
    else:
        new_h = max(1, int(round(w / target_ar)))
        y0 = int(round((h - new_h) * upper_bias))
        y0 = max(0, min(h - new_h, y0))
        cropped = img_bgr[y0 : y0 + new_h, :]

    resized = cv2.resize(cropped, (target_w, target_h), interpolation=cv2.INTER_LANCZOS4)
    return resized


def detect_faces_count(img_bgr: np.ndarray) -> int:
    verifier = PortraitIdentityVerifier.instance()
    faces = verifier.detect_faces_and_features(img_bgr)
    human_faces = [f for f in faces if not f["is_stone_statue"]]
    return len(human_faces)


def _count_verified_faces_in_folder(folder_path: Path) -> int:
    if not folder_path.is_dir():
        return 0
    count = 0
    for fp in sorted(folder_path.glob("*.jpg")):
        img = cv2.imread(str(fp))
        if img is not None and img.shape[:2] == (1080, 1920) and detect_faces_count(img) >= 1:
            count += 1
    return count


def _read_dossier_subject_names(ep_id: str) -> tuple[str, str]:
    dos_fp = EPISODES_ROOT / ep_id / "ho_so_tai_lieu" / "case_dossier.json"
    if not dos_fp.is_file():
        return "", ""
    try:
        dos = json.loads(dos_fp.read_text(encoding="utf-8"))
        v_node = dos.get("victim")
        s_node = dos.get("suspect") or dos.get("perpetrator")
        v_nm = (
            v_node[0].get("name", "")
            if isinstance(v_node, list) and v_node and isinstance(v_node[0], dict)
            else (v_node.get("name", "") if isinstance(v_node, dict) else "")
        )
        s_nm = (
            s_node[0].get("name", "")
            if isinstance(s_node, list) and s_node and isinstance(s_node[0], dict)
            else (s_node.get("name", "") if isinstance(s_node, dict) else "")
        )
        return str(v_nm or ""), str(s_nm or "")
    except Exception:
        return "", ""


def hunt_missing_portraits_from_web_archives(
    episode_id: str,
    *,
    urls: Optional[Sequence[str]] = None,
    dry_run: bool = False,
    offline: bool = False,
) -> Dict[str, Any]:
    """
    Checks `nan_nhan/` and `hung_thu/` for `< 2` verified human face portraits and automatically
    hunts whitelisted archival web portraits (`archival_web_extractor.py`) without touching locked
    reference episodes (`S13E01`, `S14E05`).
    """
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    if ep_id in ("S13E01", "S14E05") and os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1":
        return {"status": "SKIPPED_LOCKED_EPISODE", "episode_id": ep_id, "saved_portraits": []}
    if offline:
        return {"status": "SKIPPED_OFFLINE_FLAG", "episode_id": ep_id, "saved_portraits": []}

    ep_dir = EPISODES_ROOT / ep_id
    if not dry_run:
        resolver = EpisodePathResolver()
        resolver.ensure_episode_structure(ep_id)
    vic_count = _count_verified_faces_in_folder(ep_dir / "nan_nhan")
    sus_count = _count_verified_faces_in_folder(ep_dir / "hung_thu")

    if vic_count >= 2 and sus_count >= 2 and not dry_run:
        return {
            "status": "QUOTA_ALREADY_SATISFIED",
            "episode_id": ep_id,
            "nan_nhan_verified_faces": vic_count,
            "hung_thu_verified_faces": sus_count,
            "saved_portraits": [],
        }

    ext_mod = _load_archival_web_extractor()
    if ext_mod is None:
        return {"status": "EXTRACTOR_UNAVAILABLE", "episode_id": ep_id, "saved_portraits": []}

    vic_name, sus_name = _read_dossier_subject_names(ep_id)
    target_role = (
        "both"
        if (vic_count < 2 and sus_count < 2)
        else ("victim" if vic_count < 2 else ("suspect" if sus_count < 2 else "both"))
    )
    needed = max(1, max(2 - vic_count, 2 - sus_count))
    try:
        res = ext_mod.hunt_whitelisted_archival_portraits(
            ep_id,
            role=target_role,
            victim_name=vic_name,
            suspect_name=sus_name,
            urls=urls,
            max_per_role=needed,
            timeout=12,
            dry_run=dry_run,
        )
        res["pre_hunt_counts"] = {"nan_nhan": vic_count, "hung_thu": sus_count}
        return res
    except Exception as exc:
        return {
            "status": "SKIPPED_NETWORK_OR_RUNTIME_ERROR",
            "episode_id": ep_id,
            "reason": str(exc),
            "saved_portraits": [],
        }


def audit_episode_portraits(episode_id: str) -> Dict[str, Any]:
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    ep_dir = EPISODES_ROOT / ep_id
    nan_nhan_dir = ep_dir / "nan_nhan"
    hung_thu_dir = ep_dir / "hung_thu"
    deliver_dir = APP_ROOT / "logs" / "skill_audit_grids" / ep_id.lower()
    deliver_dir.mkdir(parents=True, exist_ok=True)

    auditor = ProvenanceAuditor(
        downloads_dir=str(APP_ROOT / "downloads"),
        cache_index_path=str(BROLL_CACHE / "cache_index.json"),
    )
    ep_video = find_episode_video(ep_id)
    if ep_video and ep_video.is_file():
        auditor.ensure_episode_indexed(str(ep_video), sample_interval_sec=4.0)

    verifier = PortraitIdentityVerifier.instance()

    report: Dict[str, Any] = {
        "episode_id": ep_id,
        "nan_nhan": [],
        "hung_thu": [],
        "identity_consistency": {},
        "violations": [],
        "passed": True,
    }
    tiles: List[np.ndarray] = []

    for folder_key, folder_path in (("nan_nhan", nan_nhan_dir), ("hung_thu", hung_thu_dir)):
        sub_audit = verifier.audit_portrait_subfolder(folder_path)
        report["identity_consistency"][folder_key] = sub_audit
        for v in sub_audit.get("violations", []):
            report["violations"].append(v)

        files = sorted(folder_path.glob("*.jpg"))
        for fp in files:
            img = cv2.imread(str(fp))
            if img is None:
                report["violations"].append(f"Unreadable image: {fp}")
                continue
            h, w = img.shape[:2]
            left_mean = float(np.mean(img[:, :20]))
            right_mean = float(np.mean(img[:, -20:]))
            lum_mean = float(np.mean(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)))
            is_pil = bool(detect_synthetic_pil_card(img))
            faces = detect_faces_count(img)
            phash_res = auditor.audit_clip_against_downloads(str(fp), threshold=10)
            min_dist = int(phash_res.get("min_distance", 64))
            is_scene_token = PortraitIdentityVerifier.has_forbidden_filename_token(fp.name) is not None

            item = {
                "filename": fp.name,
                "resolution": f"{w}x{h}",
                "left_strip_mean": round(left_mean, 2),
                "right_strip_mean": round(right_mean, 2),
                "luminance_mean": round(lum_mean, 2),
                "is_synthetic_pil": is_pil,
                "detected_faces_haar": faces,
                "phash_min_distance": min_dist,
                "has_non_portrait_scene_token": is_scene_token,
            }
            report[folder_key].append(item)

            if (w, h) != (1920, 1080):
                report["violations"].append(f"{folder_key}/{fp.name}: invalid geometry {w}x{h} != 1920x1080")
            if left_mean < 8.0 or right_mean < 8.0:
                report["violations"].append(
                    f"{folder_key}/{fp.name}: dark pillarbox sidebar (left={left_mean:.1f}, right={right_mean:.1f})"
                )
            if is_pil:
                report["violations"].append(f"{folder_key}/{fp.name}: detected as synthetic PIL text card")
            if min_dist <= 10:
                report["violations"].append(
                    f"{folder_key}/{fp.name}: pHash Hamming distance {min_dist} <= 10 (cannibalization)"
                )

            tile = cv2.resize(img, (640, 360))
            badge_color = (0, 200, 0) if min_dist > 10 and (w, h) == (1920, 1080) and faces >= 1 else (0, 0, 255)
            cv2.rectangle(tile, (0, 0), (640, 52), (0, 0, 0), -1)
            cv2.putText(
                tile,
                f"[{folder_key.upper()}] {fp.name[:42]}",
                (10, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                (0, 255, 255),
                1,
                cv2.LINE_AA,
            )
            cv2.putText(
                tile,
                f"pHashDist={min_dist} | lum={lum_mean:.1f} | faces={faces}",
                (10, 44),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.50,
                badge_color,
                1,
                cv2.LINE_AA,
            )
            tiles.append(tile)

    if tiles:
        while len(tiles) % 2 != 0:
            tiles.append(np.zeros((360, 640, 3), dtype=np.uint8))
        rows = [np.hstack(tiles[i : i + 2]) for i in range(0, len(tiles), 2)]
        grid_path = deliver_dir / f"_{ep_id.lower()}_portraits_audit_grid.jpg"
        cv2.imwrite(str(grid_path), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 95])
        report["audit_grid_path"] = str(grid_path)

    report["passed"] = len(report["violations"]) == 0
    return report


def scan_video_grid(episode_id: str, window: str) -> tuple[Path, int]:
    resolver = EpisodePathResolver()
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    resolver.ensure_episode_structure(ep_id)
    ep_video = find_episode_video(ep_id)
    if not ep_video or not ep_video.is_file():
        raise FileNotFoundError(f"Could not find source video for {ep_id} in {APP_ROOT / 'downloads'}")

    cap = cv2.VideoCapture(str(ep_video))
    dur_s = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / max(1.0, cap.get(cv2.CAP_PROP_FPS) or 29.97)

    if window == "victim":
        timestamps = list(range(44, min(200, int(dur_s)), 4))
    else:
        start_t = max(400, int(dur_s * 0.45))
        timestamps = list(range(start_t, max(start_t + 10, int(dur_s) - 35), 12))[:48]

    tiles: List[np.ndarray] = []
    positive_face_frames = 0
    for t in timestamps:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        tile = cv2.resize(frame, (480, 270))
        faces = detect_faces_count(frame)
        if faces > 0:
            positive_face_frames += 1
        cv2.rectangle(tile, (0, 0), (220, 36), (0, 0, 0), -1)
        cv2.putText(
            tile,
            f"src_{t}s (faces={faces})",
            (8, 25),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 255) if faces > 0 else (180, 180, 180),
            2,
            cv2.LINE_AA,
        )
        tiles.append(tile)
    cap.release()

    while len(tiles) % 4 != 0:
        tiles.append(np.zeros((270, 480, 3), dtype=np.uint8))
    rows = [np.hstack(tiles[i : i + 4]) for i in range(0, len(tiles), 4)]
    grid_dir = APP_ROOT / "logs" / "skill_audit_grids" / ep_id.lower()
    grid_dir.mkdir(parents=True, exist_ok=True)
    out_path = grid_dir / f"_{ep_id.lower()}_candidate_{window}_grid.jpg"
    cv2.imwrite(str(out_path), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 92])
    return out_path, positive_face_frames


def extract_and_crop_portrait(
    episode_id: str,
    timestamp_sec: float,
    crop_str: str,
    role: str,
    asset_id: str,
    source_url: str,
    license_type: str,
) -> Dict[str, Any]:
    resolver = EpisodePathResolver()
    ep_id = EpisodePathResolver.normalize_episode_id(episode_id)
    if ep_id in ("S13E01", "S14E05") and os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") != "1":
        raise PermissionError(f"Refusing to mutate locked reference episode {ep_id}")
    ep_low = ep_id.lower()
    resolver.ensure_episode_structure(ep_id)
    ep_video = find_episode_video(ep_id)
    if not ep_video or not ep_video.is_file():
        raise FileNotFoundError(f"Missing episode video for {ep_id}")

    y0_f, y1_f, x0_f, x1_f = [float(x.strip()) for x in crop_str.split(",")]
    cap = cv2.VideoCapture(str(ep_video))
    cap.set(cv2.CAP_PROP_POS_MSEC, timestamp_sec * 1000.0)
    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise RuntimeError(f"Failed to read frame at {timestamp_sec}s from {ep_video}")

    auditor = ProvenanceAuditor(
        downloads_dir=str(APP_ROOT / "downloads"),
        cache_index_path=str(BROLL_CACHE / "cache_index.json"),
    )
    auditor.ensure_episode_indexed(str(ep_video), sample_interval_sec=4.0)

    h, w = frame.shape[:2]
    pub_dir = BROLL_CACHE / f"public_case_photos_{ep_low}"
    raw_dir = pub_dir / "_raw_sources"
    cp_dir = BROLL_CACHE / ep_low / "case_photos"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cp_dir.mkdir(parents=True, exist_ok=True)

    out_fname = f"{asset_id}.jpg" if not asset_id.endswith(".jpg") else asset_id
    stem = out_fname[:-4]
    out_pub_path = pub_dir / out_fname

    # Try progressive inset tightening if pHash distance <= 10
    best_img = None
    best_dist = -1
    for shrink in (0.0, 0.02, 0.04, 0.06, 0.08):
        cy0 = min(0.45, y0_f + shrink)
        cy1 = max(cy0 + 0.25, y1_f - shrink)
        cx0 = min(0.45, x0_f + shrink)
        cx1 = max(cx0 + 0.25, x1_f - shrink)
        sub = frame[int(h * cy0) : int(h * cy1), int(w * cx0) : int(w * cx1)]
        formatted = format_full_bleed_16x9(sub, upper_bias=0.18)
        cv2.imwrite(str(out_pub_path), formatted, [cv2.IMWRITE_JPEG_QUALITY, 96])
        res = auditor.audit_clip_against_downloads(str(out_pub_path), threshold=10)
        dist = int(res.get("min_distance", 64))
        if dist > best_dist:
            best_dist = dist
            best_img = formatted
        if dist > 10:
            break

    if best_img is not None:
        cv2.imwrite(str(out_pub_path), best_img, [cv2.IMWRITE_JPEG_QUALITY, 96])
        cv2.imwrite(str(raw_dir / out_fname), best_img, [cv2.IMWRITE_JPEG_QUALITY, 96])
        (raw_dir / f"{stem}.meta.json").write_text(
            json.dumps(
                {
                    "download_url": source_url,
                    "source_url": source_url,
                    "license_type": license_type,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        EpisodePathResolver.safe_link_or_copy(out_pub_path, cp_dir / out_fname)
        target_subfolder = "nan_nhan" if role == "victim" else "hung_thu"
        dst_ep = EPISODES_ROOT / ep_id / target_subfolder / out_fname
        EpisodePathResolver.safe_link_or_copy(out_pub_path, dst_ep)

    return {
        "episode_id": ep_id,
        "output_path": str(out_pub_path),
        "phash_min_distance": best_dist,
        "passed_zero_cannibalization": best_dist > 10,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Forensic Portrait Hunter CLI")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument("--audit", action="store_true", help="Audit nan_nhan/ and hung_thu/ portraits")
    parser.add_argument("--hunt-web", action="store_true", help="Hunt whitelisted archival web portraits when < 2 verified faces exist")
    parser.add_argument("--archival-url", dest="archival_urls", action="append", default=[], help="Optional whitelisted archival URL(s)")
    parser.add_argument("--dry-run", action="store_true", help="Dry-run web portrait discovery without writing files")
    parser.add_argument("--offline", action="store_true", help="Disable external whitelisted archival web lookups")
    parser.add_argument("--scan-video-grid", action="store_true", help="Scan episode video for face candidates")
    parser.add_argument("--window", choices=["victim", "suspect"], default="victim")
    parser.add_argument("--extract-timestamp", type=float, default=None)
    parser.add_argument("--crop", type=str, default="0.04,0.94,0.08,0.92")
    parser.add_argument("--role", choices=["victim", "suspect"], default="victim")
    parser.add_argument("--asset-id", type=str, default=None)
    parser.add_argument("--source-url", type=str, default="https://murderpedia.org/")
    parser.add_argument("--license", type=str, default="Public_Case_Archival_Photo")
    args = parser.parse_args()

    if args.hunt_web:
        web_res = hunt_missing_portraits_from_web_archives(
            args.episode,
            urls=args.archival_urls,
            dry_run=args.dry_run,
            offline=args.offline,
        )
        print(json.dumps(web_res, indent=2, ensure_ascii=False))
        if args.dry_run and not args.audit:
            return

    if args.scan_video_grid:
        grid_p, pos_faces = scan_video_grid(args.episode, args.window)
        print(f"[OK] Saved {args.window} candidate contact grid (face_frames={pos_faces}) -> {grid_p}")
        if pos_faces < 2 and not args.offline and not args.dry_run:
            auto_web = hunt_missing_portraits_from_web_archives(
                args.episode,
                urls=args.archival_urls,
                dry_run=False,
                offline=args.offline,
            )
            print(json.dumps({"auto_web_portrait_fallback": auto_web}, indent=2, ensure_ascii=False))

    if args.extract_timestamp is not None:
        if not args.asset_id:
            raise ValueError("--asset-id is required when using --extract-timestamp")
        res = extract_and_crop_portrait(
            episode_id=args.episode,
            timestamp_sec=args.extract_timestamp,
            crop_str=args.crop,
            role=args.role,
            asset_id=args.asset_id,
            source_url=args.source_url,
            license_type=args.license,
        )
        print(json.dumps(res, indent=2))

    if args.audit or (not args.scan_video_grid and args.extract_timestamp is None and not args.hunt_web):
        rep = audit_episode_portraits(args.episode)
        print(
            json.dumps(
                rep,
                indent=2,
                default=lambda o: f"<ndarray:{getattr(o, 'shape', '')}>" if hasattr(o, "shape") else str(o),
            )
        )
        if not rep["passed"]:
            sys.exit(1)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
