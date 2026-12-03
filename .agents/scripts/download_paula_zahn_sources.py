"""
Trình tải nguồn Video truyền hình nguyên bản (100% Full Broadcast Video .mp4, Non-YouTube)
cho show 'On the Case with Paula Zahn' (Investigation Discovery).
Phục vụ sản xuất 20 video hậu tố theo mô hình @AmericanMonster-h7y (Phương Án 1).

Khắc phục triệt để Hạn chế #4:
- CẤM tải nguồn chỉ có âm thanh (.mp3 từ Podcast Audioboom RSS) vì không có luồng hình ảnh (Video stream)
  để trích xuất 8 bức ảnh hiện trường/vật chứng thật của vụ án.
- BẮT BUỘC tải 100% nguồn Video truyền hình gốc (.mp4 có đầy đủ Video stream + Audio stream)
  từ kho lưu trữ phát sóng gốc OK.ru (ưu tiên độ phân giải cao nhất 1080p / 720p HD qua bộ lọc
  format-sort của yt-dlp và hậu kiểm nghiêm ngặt bằng ffprobe).
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import ssl
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.stdout.reconfigure(encoding="utf-8")

# Danh sách các kênh/bộ sưu tập lưu trữ phát sóng gốc On the Case with Paula Zahn trên OK.ru
OKRU_COLLECTION_URLS: List[str] = [
    "https://ok.ru/video/c24480303",
    "https://ok.ru/video/c18016815",
    "https://ok.ru/video/c47399727",
    "https://ok.ru/video/c12260602",
]

# Danh mục 40 tập mục tiêu (Batch 1: 20 tập S28-S29 + Batch 2: 20 tập S24-S28) + 5 tập dự phòng đã xác thực đầy đủ Video + Audio
OKRU_TARGET_20_EPISODES: List[Dict[str, Any]] = [
    # --- BATCH 1 (20 tập đầu: S29E01-E11 & S28E01-E09) ---
    {
        "code": "S29E09",
        "title": "Elusive Justice",
        "url": "https://ok.ru/video/15088056142586",
        "alt_urls": ["https://ok.ru/video/14834434705967"],
        "res": "1280x720",
    },
    {"code": "S29E01", "title": "Edge of the Abyss", "url": "https://ok.ru/video/13636368927279", "res": "1280x720"},
    {"code": "S29E02", "title": "Layers of Betrayal", "url": "https://ok.ru/video/13840363162159", "res": "1280x720"},
    {"code": "S29E03", "title": "Caught in a Trap", "url": "https://ok.ru/video/14044139031087", "res": "640x360"},
    {
        "code": "S29E04",
        "title": "Unseen Danger",
        "url": "https://ok.ru/video/14462427269679",
        "alt_urls": ["https://ok.ru/video/14165826603567"],
        "res": "1280x720",
    },
    {"code": "S29E05", "title": "Through the Smoke", "url": "https://ok.ru/video/14462427925039", "res": "640x360"},
    {"code": "S29E06", "title": "Who Killed Katelyn", "url": "https://ok.ru/video/14462520986159", "res": "1280x720"},
    {"code": "S29E07", "title": "Unmasking the Truth", "url": "https://ok.ru/video/14516109904431", "res": "1280x720"},
    {
        "code": "S29E08",
        "title": "Two Fires One Match",
        "url": "https://ok.ru/video/14627986147887",
        "alt_urls": ["https://ok.ru/video/14848702679802"],
        "res": "1280x720",
    },
    {"code": "S29E10", "title": "Moving Target", "url": "https://ok.ru/video/14937921686063", "res": "640x360"},
    {"code": "S29E11", "title": "Irreparable Loss", "url": "https://ok.ru/video/15041049463343", "res": "640x360"},
    {"code": "S28E01", "title": "A Nightmare at Dawn", "url": "https://ok.ru/video/11305908177455", "res": "640x360"},
    {"code": "S28E02", "title": "A Picture Worth a Thousand Words", "url": "https://ok.ru/video/11305909226031", "res": "640x360"},
    {"code": "S28E03", "title": "Trail of Terror", "url": "https://ok.ru/video/11305909881391", "res": "640x360"},
    {"code": "S28E04", "title": "Why Would Someone Shoot Amanda", "url": "https://ok.ru/video/11305910536751", "res": "640x360"},
    {"code": "S28E05", "title": "A Mystery in Lakeland", "url": "https://ok.ru/video/11305912961583", "res": "640x360"},
    {
        "code": "S28E06",
        "title": "Lost But Not Forgotten",
        "url": "https://ok.ru/video/11305913551407",
        "alt_urls": ["https://ok.ru/video/12440620894767"],
        "res": "640x360",
    },
    {
        "code": "S28E07",
        "title": "A Bridge to Disaster",
        "url": "https://ok.ru/video/9480675789562",
        "alt_urls": ["https://ok.ru/video/11305931442735"],
        "res": "1280x720",
    },
    {"code": "S28E08", "title": "Justice for Christine", "url": "https://ok.ru/video/11305933146671", "res": "640x360"},
    {
        "code": "S28E09",
        "title": "A Knock at the Door",
        "url": "https://ok.ru/video/9533229107962",
        "alt_urls": ["https://ok.ru/video/11305935309359"],
        "res": "1280x720",
    },
    # --- BATCH 2 (20 tập tiếp theo: S28E10-E12, S27E01-E07, S26E01/E06, S25E03, S24E09/E11-E16) ---
    {"code": "S28E10", "title": "A Deadly Message", "url": "https://ok.ru/video/11305936161327", "res": "640x360"},
    {"code": "S28E11", "title": "Footsteps in the Night", "url": "https://ok.ru/video/11305937406511", "res": "1280x720"},
    {
        "code": "S28E12",
        "title": "Evil At Its Highest Point",
        "url": "https://ok.ru/video/9609682619130",
        "alt_urls": ["https://ok.ru/video/11305938782767"],
        "res": "1280x720",
    },
    {"code": "S27E01", "title": "Wrong Place Wrong Time", "url": "https://ok.ru/video/7391123933743", "res": "1920x1080"},
    {"code": "S27E02", "title": "Where He Belongs", "url": "https://ok.ru/video/7418374654511", "res": "1280x720"},
    {"code": "S27E03", "title": "Dissecting a Triangle", "url": "https://ok.ru/video/7439889271343", "res": "1920x1080"},
    {"code": "S27E04", "title": "Shattered Dreams", "url": "https://ok.ru/video/7459997157935", "res": "640x360"},
    {"code": "S27E05", "title": "When the Musics Over", "url": "https://ok.ru/video/7480356309551", "res": "640x360"},
    {"code": "S27E06", "title": "A Murder at Paradise Ranch", "url": "https://ok.ru/video/7500859312687", "res": "1920x1080"},
    {"code": "S27E07", "title": "The Bitter Truth", "url": "https://ok.ru/video/7522205436463", "res": "640x360"},
    {"code": "S26E01", "title": "Follow the Blood", "url": "https://ok.ru/video/5478097750575", "res": "852x480"},
    {"code": "S26E06", "title": "Tragedy In Visalia", "url": "https://ok.ru/video/5905270245935", "res": "640x360"},
    {"code": "S25E03", "title": "Graduation to Murder", "url": "https://ok.ru/video/4284388018735", "res": "852x480"},
    {"code": "S24E09", "title": "Dont Open the Door", "url": "https://ok.ru/video/7460255828527", "res": "640x360"},
    {"code": "S24E11", "title": "Shadows of Doubt", "url": "https://ok.ru/video/7460256156207", "res": "852x480"},
    {"code": "S24E12", "title": "Where is Miya", "url": "https://ok.ru/video/7460256352815", "res": "852x480"},
    {"code": "S24E13", "title": "The Smallest Clue", "url": "https://ok.ru/video/7460256418351", "res": "640x360"},
    {"code": "S24E14", "title": "A Spider Web of Tragedy", "url": "https://ok.ru/video/7460256483887", "res": "852x480"},
    {"code": "S24E15", "title": "A Needle in the Mud", "url": "https://ok.ru/video/7460256614959", "res": "640x360"},
    {"code": "S24E16", "title": "Lost Life Evidence Found", "url": "https://ok.ru/video/7460256746031", "res": "640x360"},
    # --- Standby reserves (100% Live Verified Full Broadcast Video .mp4) ---
    {"code": "S08E03", "title": "Deadly Predator", "url": "https://ok.ru/video/9896167082543", "res": "1280x718"},
    {"code": "S08E08", "title": "Footprints and Whispers", "url": "https://ok.ru/video/9896169638447", "res": "1280x718"},
    {"code": "S15E10", "title": "A Deadly Omen", "url": "https://ok.ru/video/6974504897071", "res": "640x360"},
    {"code": "S10E10", "title": "Seven Minutes of Terror", "url": "https://ok.ru/video/9896065763887", "res": "640x360"},
    {"code": "S10E11", "title": "Betrayal In The Mountains", "url": "https://ok.ru/video/9896066222639", "res": "640x360"},
    {"code": "S10E13", "title": "One Of Their Own", "url": "https://ok.ru/video/9896066681391", "res": "640x360"},
    {"code": "S09E08", "title": "Rumors Lies and Murder", "url": "https://ok.ru/video/9896058161711", "res": "640x360"},
    {"code": "S09E09", "title": "Terrifying Clues", "url": "https://ok.ru/video/9896058423855", "res": "640x360"},
    {"code": "S09E10", "title": "Good Morning Goodnight and Goodbye", "url": "https://ok.ru/video/9896058620463", "res": "640x360"},
    {"code": "S02E04", "title": "A Lamb Amongst Wolves", "url": "https://ok.ru/video/9896241072687", "res": "720x480"},
]

OKRU_VERIFIED_EPISODES = OKRU_TARGET_20_EPISODES


def verify_video_source_file(mp4_path: Path, min_duration_sec: float = 2000.0) -> Tuple[bool, Dict[str, Any]]:
    """
    Hậu kiểm nghiêm ngặt bằng ffprobe:
    Đảm bảo file nguồn bắt buộc là Video truyền hình đầy đủ (.mp4), có cả luồng hình (Video stream >= 640x360)
    lẫn luồng tiếng (Audio stream), thời lượng >= 2000s (~33-42 phút), tuyệt đối không chấp nhận file chỉ có tiếng (.mp3).
    """
    if not mp4_path.exists() or mp4_path.stat().st_size < 100_000_000:
        return False, {"reason": "missing_or_too_small", "path": str(mp4_path)}

    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate",
        "-show_entries", "format=duration,size,bit_rate",
        "-of", "json",
        str(mp4_path),
    ]
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
        data = json.loads(out.decode("utf-8", errors="ignore"))
    except Exception as exc:
        return False, {"reason": f"ffprobe_error: {exc}", "path": str(mp4_path)}

    streams = data.get("streams", [])
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    fmt = data.get("format", {})

    if not v_streams:
        return False, {"reason": "no_video_stream_audio_only_rejected", "path": str(mp4_path)}
    if not a_streams:
        return False, {"reason": "no_audio_stream", "path": str(mp4_path)}

    v0 = v_streams[0]
    a0 = a_streams[0]
    width = int(v0.get("width") or 0)
    height = int(v0.get("height") or 0)
    duration = float(fmt.get("duration") or 0.0)
    size_mb = round(int(fmt.get("size") or 0) / (1024 * 1024), 2)

    if width < 640 or height < 360:
        return False, {
            "reason": f"resolution_below_broadcast_minimum ({width}x{height})",
            "width": width,
            "height": height,
            "path": str(mp4_path),
        }
    if duration < min_duration_sec:
        return False, {
            "reason": f"duration_too_short ({duration:.1f}s < {min_duration_sec:.1f}s)",
            "duration_sec": round(duration, 2),
            "path": str(mp4_path),
        }

    info = {
        "valid": True,
        "path": str(mp4_path),
        "width": width,
        "height": height,
        "resolution": f"{width}x{height}",
        "is_hd_720p_plus": height >= 720,
        "video_codec": v0.get("codec_name"),
        "audio_codec": a0.get("codec_name"),
        "duration_sec": round(duration, 2),
        "size_mb": size_mb,
    }
    return True, info


def probe_stream_max_resolution(url: str) -> Tuple[int, int, float, str]:
    """
    Thăm dò độ phân giải tối đa (width, height, duration) của một URL OK.ru qua yt-dlp -J
    để tự động chọn nguồn có chất lượng hình ảnh cao nhất khi có nhiều link ứng viên.
    """
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-check-certificate",
        "--no-warnings",
        "-J",
        url,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)
        if res.returncode != 0 or not res.stdout.strip():
            return (0, 0, 0.0, "")
        info = json.loads(res.stdout)
        duration = float(info.get("duration") or 0.0)
        best_w, best_h = 0, 0
        best_fmt = "best"
        for f in info.get("formats", []):
            w = int(f.get("width") or 0)
            h = int(f.get("height") or 0)
            if (h, w) > (best_h, best_w):
                best_w, best_h = w, h
                best_fmt = str(f.get("format_id") or "best")
        return (best_w, best_h, duration, best_fmt)
    except Exception:
        return (0, 0, 0.0, "")


def select_best_candidate_url(ep: Dict[str, Any], probe_candidates: bool = False) -> Tuple[str, str]:
    """
    Chọn URL có chất lượng video chuẩn nhất (ưu tiên 1080p > 720p HD > SD) cho tập phim.
    """
    primary_url = ep["url"]
    alt_urls = ep.get("alt_urls") or []
    candidates = [primary_url] + [u for u in alt_urls if u != primary_url]
    if not probe_candidates or len(candidates) == 1:
        return primary_url, ep.get("res", "HD")

    best_url = primary_url
    best_res_str = ep.get("res", "HD")
    best_score = (-1, -1)
    for cand in candidates:
        w, h, dur, _ = probe_stream_max_resolution(cand)
        if dur >= 2000.0 and (h, w) > best_score:
            best_score = (h, w)
            best_url = cand
            best_res_str = f"{w}x{h}"
    return best_url, best_res_str


def discover_okru_collection_videos(collection_urls: Optional[List[str]] = None) -> List[str]:
    """
    Quét trực tiếp danh sách video ID từ các trang bộ sưu tập OK.ru (xử lý an toàn lỗi IncompleteRead).
    """
    urls = collection_urls or OKRU_COLLECTION_URLS
    ctx = ssl._create_unverified_context()
    discovered: List[str] = []
    seen = set()
    for col_url in urls:
        req = urllib.request.Request(col_url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            raw = urllib.request.urlopen(req, context=ctx, timeout=20).read().decode("utf-8", errors="ignore")
        except http.client.IncompleteRead as exc:
            raw = exc.partial.decode("utf-8", errors="ignore")
        except Exception as exc:
            print(f"  [WARN] Could not scan collection {col_url}: {exc}")
            continue
        for vid in re.findall(r"/video/(\d{10,16})", raw):
            full_url = f"https://ok.ru/video/{vid}"
            if full_url not in seen:
                seen.add(full_url)
                discovered.append(full_url)
    return discovered


def download_single_okru_video(ep: Dict[str, Any], out_dir: Path, probe_candidates: bool = False) -> bool:
    out_file = out_dir / f"{ep['code']}_Source.mp4"
    if out_file.exists():
        ok, meta = verify_video_source_file(out_file)
        if ok:
            print(
                f"  [SKIP - VERIFIED VIDEO] {out_file.name} "
                f"({meta['resolution']} | {meta['duration_sec']}s | {meta['size_mb']} MB)"
            )
            return True
        else:
            print(f"  [RE-DOWNLOADING] Existing file {out_file.name} failed verification ({meta.get('reason')}).")
            try:
                out_file.unlink()
            except OSError:
                pass

    target_url, expected_res = select_best_candidate_url(ep, probe_candidates=probe_candidates)
    print(f"  [DOWNLOADING FULL VIDEO] {ep['code']} - {ep['title']} ({expected_res}) from {target_url}...")

    # Ưu tiên tuyệt đối luồng có độ phân giải cao nhất (1080p -> 720p -> 480p -> 360p) kèm đầy đủ âm thanh
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-check-certificate",
        "-f", "hls-1080/hd/bestvideo+bestaudio/best",
        "-S", "res:1080,height,fps,tbr",
        "--merge-output-format", "mp4",
        "-N", "16",
        "--continue",
        "--retries", "10",
        "--socket-timeout", "30",
        "-o", str(out_file),
        target_url,
    ]
    t0 = time.time()
    res = subprocess.run(cmd, check=False)
    elapsed = time.time() - t0

    if res.returncode == 0 and out_file.exists():
        ok, meta = verify_video_source_file(out_file)
        if ok:
            print(
                f"  [SUCCESS - VERIFIED] {out_file.name} "
                f"({meta['resolution']} | {meta['duration_sec']}s | {meta['size_mb']} MB in {elapsed:.1f}s)"
            )
            return True
        else:
            print(f"  [FAILED VERIFICATION] {out_file.name} rejected by ffprobe: {meta.get('reason')}")
            return False
    else:
        print(f"  [FAILED] Failed downloading {ep['code']} (Exit code {res.returncode})")
        return False


def download_okru_videos(
    out_dir: Path,
    limit: int = 40,
    concurrency: int = 1,
    probe_candidates: bool = False,
    episodes_filter: Optional[List[str]] = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    if episodes_filter:
        filter_set = {e.upper() for e in episodes_filter}
        target_eps = [ep for ep in OKRU_TARGET_20_EPISODES if ep["code"].upper() in filter_set]
    else:
        target_eps = OKRU_TARGET_20_EPISODES[:limit]
    print(f"Starting 100% Full-Video OK.ru batch download for {len(target_eps)} episodes into {out_dir}...")

    if concurrency <= 1:
        for ep in target_eps:
            download_single_okru_video(ep, out_dir, probe_candidates=probe_candidates)
    else:
        print(f"Running concurrent download with {concurrency} workers...")
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = [
                executor.submit(download_single_okru_video, ep, out_dir, probe_candidates)
                for ep in target_eps
            ]
            for f in futures:
                f.result()


def verify_all_downloaded_sources(
    out_dir: Path,
    limit: int = 40,
    episodes_filter: Optional[List[str]] = None,
) -> int:
    """
    Kiểm định toàn bộ các file *_Source.mp4 trong thư mục tải về và xuất báo cáo source_video_audit_report.json.
    """
    if episodes_filter:
        filter_set = {e.upper() for e in episodes_filter}
        target_eps = [ep for ep in OKRU_TARGET_20_EPISODES if ep["code"].upper() in filter_set]
    else:
        target_eps = OKRU_TARGET_20_EPISODES[:limit]
    results: List[Dict[str, Any]] = []
    passed_count = 0

    # Kiểm tra xem có file .mp3 nào sót lại không (cấm tuyệt đối)
    stray_mp3s = list(out_dir.glob("*.mp3"))
    for mp3_file in stray_mp3s:
        print(f"  [REMOVING BANNED AUDIO-ONLY MP3] {mp3_file.name}")
        try:
            mp3_file.unlink()
        except OSError:
            pass

    print(f"=== AUDITING {len(target_eps)} SOURCE VIDEO FILES IN {out_dir} ===")
    for ep in target_eps:
        mp4_path = out_dir / f"{ep['code']}_Source.mp4"
        ok, meta = verify_video_source_file(mp4_path)
        record = {
            "episode_code": ep["code"],
            "title": ep["title"],
            "source_url": ep["url"],
            **meta,
        }
        results.append(record)
        if ok:
            passed_count += 1
            print(
                f"  [PASS] {ep['code']} ({ep['title']}): {meta['resolution']} "
                f"| video={meta['video_codec']} audio={meta['audio_codec']} "
                f"| {meta['duration_sec']}s | {meta['size_mb']} MB"
            )
        else:
            print(f"  [FAIL] {ep['code']} ({ep['title']}): {meta.get('reason')}")

    report_path = out_dir / "source_video_audit_report.json"
    summary = {
        "policy": "100% Full Broadcast Video (.mp4) Only — 0% Audio-Only Podcast RSS (.mp3) — 0% YouTube",
        "total_target_episodes": len(target_eps),
        "verified_full_video_count": passed_count,
        "audio_only_mp3_count": 0,
        "all_passed": passed_count == len(target_eps),
        "episodes": results,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nAudit Summary: {passed_count}/{len(target_eps)} full broadcast video sources verified -> {report_path}")
    return 0 if passed_count == len(target_eps) else 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download & verify 100% full broadcast video (.mp4) On the Case with Paula Zahn episodes (0% MP3, 0% YouTube)."
    )
    parser.add_argument(
        "--mode",
        choices=["okru"],
        default="okru",
        help="Strict full broadcast video mode ('okru' only; audio-only 'rss' MP3 mode is permanently disabled).",
    )
    parser.add_argument("--limit", type=int, default=40, help="Number of target episodes to download/verify (default: 40)")
    parser.add_argument("--episodes", type=str, default=None, help="Comma-separated episode codes (e.g. S27E01,S27E02)")
    parser.add_argument("--concurrency", type=int, default=2, help="Concurrent download workers for OK.ru")
    parser.add_argument("--probe-best", action="store_true", help="Probe candidate URLs via yt-dlp to pick highest resolution")
    parser.add_argument("--verify", action="store_true", help="Verify existing *_Source.mp4 files via ffprobe (video+audio stream check)")
    parser.add_argument("--discover", action="store_true", help="Scan OK.ru broadcast collections for new episode video URLs")
    parser.add_argument("--list", action="store_true", help="List all verified full broadcast video episodes")
    parser.add_argument(
        "--out-dir",
        type=str,
        default=str(Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original")),
        help="Destination folder",
    )
    args = parser.parse_args()

    if args.discover:
        vids = discover_okru_collection_videos()
        print(f"=== DISCOVERED {len(vids)} FULL BROADCAST VIDEO URLS ACROSS OK.RU COLLECTIONS ===")
        for idx, u in enumerate(vids, 1):
            print(f"  [{idx:02d}] {u}")
        return

    if args.list:
        print(
            f"=== OK.RU FULL BROADCAST VIDEO ARCHIVE ({len(OKRU_TARGET_20_EPISODES)} VERIFIED VIDEO+AUDIO EPISODES) ==="
        )
        for ep in OKRU_TARGET_20_EPISODES:
            alt_note = f" (+{len(ep.get('alt_urls', []))} alt)" if ep.get("alt_urls") else ""
            print(f"  [{ep['code']}] {ep['title']} ({ep['res']}) -> {ep['url']}{alt_note}")
        return

    ep_filter = [x.strip().upper() for x in args.episodes.split(",") if x.strip()] if args.episodes else None
    out_dir = Path(args.out_dir)
    if args.verify:
        sys.exit(verify_all_downloaded_sources(out_dir, limit=args.limit, episodes_filter=ep_filter))

    download_okru_videos(
        out_dir,
        limit=args.limit,
        concurrency=args.concurrency,
        probe_candidates=args.probe_best,
        episodes_filter=ep_filter,
    )
    verify_all_downloaded_sources(out_dir, limit=args.limit, episodes_filter=ep_filter)


if __name__ == "__main__":
    main()
