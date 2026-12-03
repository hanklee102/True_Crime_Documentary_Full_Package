#!/usr/bin/env python3
"""
scripts/build_cold_case_channel.py
==================================
Builds the complete production deliverables for YouTube Channel: 'Cold Case Detective TV'
(Channel ID: UCPWM6mzTAExYC3TF7U6_jYg).

Features:
  1. Generates 6 Dual-Episode compilation videos (~40-45 mins each) using FFmpeg Stream Copy
     splicing Group 1 child-victim cases with complementary Forensic Files episodes
     via a 3.0s 'NEXT CASE DOSSIER' transition bumper.
  2. Generates 6 custom 1280x720 3-Badge V4 Mobile-Bold Thumbnails for Cold Case Detective TV.
  3. Generates structured YouTube Metadata (Title <= 96 chars, Chapters/Timestamps, Description, 22 Tags).
  4. Saves all assets in channels/Cold_Case_Detective_TV/{videos, thumbnails, metadata}.
"""

from __future__ import annotations

import os
import sys
import json
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
OUT_DIR = PKG_ROOT / "channels" / "Cold_Case_Detective_TV"
VIDEOS_DIR = OUT_DIR / "videos"
THUMBS_DIR = OUT_DIR / "thumbnails"
META_DIR = OUT_DIR / "metadata"

BUMPER_PATH = VIDEOS_DIR / "next_case_bumper.mp4"

COMPETITOR_TAGS = [
    "cold case files",
    "cold case detective",
    "true crime documentary",
    "forensic files",
    "unsolved mysteries",
    "child cold case",
    "investigation discovery",
    "dateline nbc",
    "48 hours",
    "crime scene investigation",
    "dna forensics",
    "forensic science",
    "fbi files",
    "real crime documentary",
    "murder mystery documentary",
    "cold case solved",
    "peter thomas forensic files",
    "forensic files 2026",
    "true crime marathon",
    "full episodes true crime",
    "homicide investigation",
    "police interrogation documentary"
]

PACKAGES = [
    {
        "id": "cold_case_01",
        "num": 1,
        "lead_ep": "S13E19",
        "lead_title": "Seedy Intentions",
        "lead_victim": "Cynthia Allinger (9 Years Old)",
        "pair_ep": "S13E12",
        "pair_title": "Kidnapping",
        "pair_victim": "Ginger Hayes & Infant Son",
        "title": "Cold Case Files 2026 💀 9-Year-Old Vanished on July 4th — Stolen Baby Found 🆘 True Crime",
        "hook_top": "VANISHED ON JULY 4TH",
        "hook_bot": "STOLEN BABY MYSTERY",
        "theme": "Child Abduction & Daytime Kidnapping Specials",
        "lead_file": PKG_ROOT / "episodes" / "S13E19" / "video_xuat" / "Forensic_Files_S13E19_Remotion_NVENC.mp4",
        "pair_file": PKG_ROOT / "episodes" / "S13E12" / "video_xuat" / "Forensic_Files_S13E12_Remotion_NVENC.mp4",
        "lead_thumb": PKG_ROOT / "episodes" / "S13E19" / "ho_so_tai_lieu" / "s13e19_youtube_thumbnail_1280x720.jpg",
        "pair_thumb": PKG_ROOT / "episodes" / "S13E12" / "ho_so_tai_lieu" / "s13e12_youtube_thumbnail_1280x720.jpg",
    },
    {
        "id": "cold_case_02",
        "num": 2,
        "lead_ep": "S14E11",
        "lead_title": "Water Logged",
        "lead_victim": "Michelle (17) & Christe Rogers (14)",
        "pair_ep": "S14E01",
        "pair_title": "Purebread Murder",
        "pair_victim": "Christina Sanoubane & 19-Month Toddler",
        "title": "Cold Case Files 2026 💀 Sunset Cruise Horror — Toddler Trapped for 48 Hours 🆘 True Crime",
        "hook_top": "SUNSET CRUISE HORROR",
        "hook_bot": "TODDLER TRAPPED 48 HOURS",
        "theme": "Family Tragedy & Tampa Bay Mystery",
        "lead_file": PKG_ROOT / "episodes" / "S14E11" / "video_xuat" / "Forensic_Files_S14E11_Remotion_NVENC.mp4",
        "pair_file": PKG_ROOT / "episodes" / "S14E01" / "video_xuat" / "Forensic_Files_S14E01_Purebread_V4_Full16x9.mp4",
        "lead_thumb": PKG_ROOT / "episodes" / "S14E11" / "ho_so_tai_lieu" / "s14e11_youtube_thumbnail_1280x720.jpg",
        "pair_thumb": PKG_ROOT / "episodes" / "S14E01" / "ho_so_tai_lieu" / "s14e01_youtube_thumbnail_1280x720.jpg",
    },
    {
        "id": "cold_case_03",
        "num": 3,
        "lead_ep": "S14E10",
        "lead_title": "Filtered Out",
        "lead_victim": "Tara Rose Munsey (16 Years Old)",
        "pair_ep": "S13E42",
        "pair_title": "Shoe-in for Murder",
        "pair_victim": "Crystal Perry & 12yo Daughter Sarah",
        "title": "Cold Case Files 2026 💀 High Schooler Ambushed at Night — Child Finds Mom 🆘 True Crime",
        "hook_top": "AMBUSHED AFTER SHIFT",
        "hook_bot": "CHILD FINDS MOM IN CABIN",
        "theme": "Teen Ambush & Cabin Cold Case",
        "lead_file": PKG_ROOT / "episodes" / "S14E10" / "video_xuat" / "Forensic_Files_S14E10_FilteredOut_V4_Full16x9.mp4",
        "pair_file": PKG_ROOT / "episodes" / "S13E42" / "video_xuat" / "Forensic_Files_S13E42_Remotion_NVENC.mp4",
        "lead_thumb": PKG_ROOT / "episodes" / "S14E10" / "ho_so_tai_lieu" / "s14e10_youtube_thumbnail_1280x720.jpg",
        "pair_thumb": PKG_ROOT / "episodes" / "S13E42" / "ho_so_tai_lieu" / "s13e42_youtube_thumbnail_1280x720.jpg",
    },
    {
        "id": "cold_case_04",
        "num": 4,
        "lead_ep": "S14E17",
        "lead_title": "Seeing Red",
        "lead_victim": "Joanna Rogers (16 Years Old)",
        "pair_ep": "S14E21",
        "pair_title": "Expert Witness",
        "pair_victim": "Tammy Tatum & Baby Sadie",
        "title": "Cold Case Files 2026 💀 Red-Haired Teen in Suitcase — Baby Cries All Night 🆘 True Crime",
        "hook_top": "FOUND IN SUITCASE",
        "hook_bot": "BABY CRIES ALL NIGHT",
        "theme": "Landfill Excavation & Cold Case DNA",
        "lead_file": PKG_ROOT / "episodes" / "S14E17" / "video_xuat" / "Forensic_Files_S14E17_Remotion_NVENC.mp4",
        "pair_file": PKG_ROOT / "episodes" / "S14E21" / "video_xuat" / "Forensic_Files_S14E21_ExpertWitness_V4_Full16x9.mp4",
        "lead_thumb": PKG_ROOT / "episodes" / "S14E17" / "ho_so_tai_lieu" / "s14e17_youtube_thumbnail_1280x720.jpg",
        "pair_thumb": PKG_ROOT / "episodes" / "S14E21" / "ho_so_tai_lieu" / "s14e21_youtube_thumbnail_1280x720.jpg",
    },
    {
        "id": "cold_case_05",
        "num": 5,
        "lead_ep": "S13E33",
        "lead_title": "Deadly Rebellion",
        "lead_victim": "Joshan Ashbrook (16 Years Old)",
        "pair_ep": "S13E44",
        "pair_title": "Runaway Love",
        "pair_victim": "Barbara & Rachael Mullenix",
        "title": "Cold Case Files 2026 💀 Aspiring Singer Runaway — 17-Year-Old Murders Mom 🆘 True Crime",
        "hook_top": "TEEN RUNAWAY MYSTERY",
        "hook_bot": "DAUGHTER MURDERS MOTHER",
        "theme": "Youth Runaway & Forbidden Love",
        "lead_file": PKG_ROOT / "episodes" / "S13E33" / "video_xuat" / "Forensic_Files_S13E33_Remotion_NVENC.mp4",
        "pair_file": PKG_ROOT / "episodes" / "S13E44" / "video_xuat" / "Forensic_Files_S13E44_Remotion_NVENC.mp4",
        "lead_thumb": PKG_ROOT / "episodes" / "S13E33" / "ho_so_tai_lieu" / "s13e33_youtube_thumbnail_1280x720.jpg",
        "pair_thumb": PKG_ROOT / "episodes" / "S13E44" / "ho_so_tai_lieu" / "s13e44_youtube_thumbnail_1280x720.jpg",
    },
    {
        "id": "cold_case_06",
        "num": 6,
        "lead_ep": "S14E09",
        "lead_title": "Textbook Murder",
        "lead_victim": "Avis Banks & Unborn Child",
        "pair_ep": "S14E07",
        "pair_title": "Freeze Framed",
        "pair_victim": "Stacey Castor & Ashley Wallace",
        "title": "Cold Case Files 2026 💀 Daycare Teacher Ambushed — Mom Poisons Daughter 🆘 True Crime",
        "hook_top": "DAYCARE TEACHER AMBUSH",
        "hook_bot": "MOTHER POISONS DAUGHTER",
        "theme": "Love Triangle & Antifreeze Black Widow",
        "lead_file": PKG_ROOT / "episodes" / "S14E09" / "video_xuat" / "Forensic_Files_S14E09_Remotion_NVENC.mp4",
        "pair_file": PKG_ROOT / "episodes" / "S14E07" / "video_xuat" / "Forensic_Files_S14E07_FreezeFramed_V4_Full16x9.mp4",
        "lead_thumb": PKG_ROOT / "episodes" / "S14E09" / "ho_so_tai_lieu" / "s14e09_youtube_thumbnail_1280x720.jpg",
        "pair_thumb": PKG_ROOT / "episodes" / "S14E07" / "ho_so_tai_lieu" / "s14e07_youtube_thumbnail_1280x720.jpg",
    },
]


def get_duration(fp: Path) -> float:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(fp)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return float(res.stdout.strip())


def format_timestamp(sec: float) -> str:
    m = int(sec // 60)
    s = int(sec % 60)
    h = int(m // 60)
    m = int(m % 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def build_dual_thumbnail(pkg: dict, out_path: Path):
    """
    Creates high-CTR 1280x720 thumbnail with Cold Case Detective TV branding:
    - Left side: Lead case visual / portrait
    - Right side: Pair case visual / portrait
    - Badges: COLD CASE (top-left), 2026 (top-right), COLD CASE DETECTIVE logo (bottom-left)
    - Center / Lower hook banner with high-contrast text.
    """
    w, h = 1280, 720
    im = Image.new("RGB", (w, h), (10, 10, 15))

    # Load lead and pair thumbnails
    lead_im = Image.open(pkg["lead_thumb"]).convert("RGB").resize((w // 2, h))
    pair_im = Image.open(pkg["pair_thumb"]).convert("RGB").resize((w // 2, h))

    im.paste(lead_im, (0, 0))
    im.paste(pair_im, (w // 2, 0))

    draw = ImageDraw.Draw(im)

    # Center divider line
    draw.line([(w // 2 - 2, 0), (w // 2 - 2, h)], fill=(214, 12, 26), width=4)

    # Fonts
    def font(size, bold=True):
        candidates = ["impact.ttf", "arialbd.ttf", "tahoma.ttf", "seguiemj.ttf"]
        for c in candidates:
            p = Path("C:/Windows/Fonts") / c
            if p.exists():
                try:
                    return ImageFont.truetype(str(p), size)
                except:
                    pass
        return ImageFont.load_default()

    # 1. Top-Left Crimson Badge: "COLD CASE"
    draw.rounded_rectangle([(24, 20), (280, 75)], radius=8, fill=(214, 12, 26))
    f_badge = font(32)
    draw.text((38, 27), "COLD CASE", font=f_badge, fill=(255, 255, 255))

    # 2. Top-Right Gold 3D Badge: "2026"
    draw.rounded_rectangle([(1080, 20), (1256, 75)], radius=8, fill=(255, 214, 38))
    f_year = font(38)
    draw.text((1100, 23), "2026", font=f_year, fill=(0, 0, 0))

    # 3. Bottom-Left Logo: "COLD CASE | DETECTIVE TV"
    draw.rounded_rectangle([(24, 640), (440, 698)], radius=6, fill=(15, 18, 25))
    draw.rectangle([(24, 640), (32, 698)], fill=(214, 12, 26))
    f_logo = font(26)
    draw.text((45, 652), "COLD CASE  |  DETECTIVE TV", font=f_logo, fill=(255, 255, 255))

    # 4. Center-Bottom Angled Crimson Hook Banner
    # Banner background
    banner_w = 760
    banner_h = 135
    bx = (w - banner_w) // 2
    by = 485

    draw.rounded_rectangle([(bx - 4, by - 4), (bx + banner_w + 4, by + banner_h + 4)], radius=12, fill=(255, 214, 38))
    draw.rounded_rectangle([(bx, by), (bx + banner_w, by + banner_h)], radius=10, fill=(180, 10, 20))

    f_hook_top = font(42)
    f_hook_bot = font(38)

    # Center text horizontally
    bbox1 = draw.textbbox((0, 0), pkg["hook_top"], font=f_hook_top)
    tw1 = bbox1[2] - bbox1[0]
    draw.text((bx + (banner_w - tw1) // 2, by + 16), pkg["hook_top"], font=f_hook_top, fill=(255, 224, 52))

    bbox2 = draw.textbbox((0, 0), pkg["hook_bot"], font=f_hook_bot)
    tw2 = bbox2[2] - bbox2[0]
    draw.text((bx + (banner_w - tw2) // 2, by + 74), pkg["hook_bot"], font=f_hook_bot, fill=(255, 255, 255))

    im.save(out_path, quality=95)
    print(f"[Thumbnail] Created 1280x720 thumbnail: {out_path.name}")


def build_channel_package(pkg: dict):
    print(f"\n================================================================================")
    print(f"  BUILDING COLD CASE DETECTIVE TV — SPECIAL #{pkg['num']}: {pkg['lead_ep']} + {pkg['pair_ep']}")
    print(f"================================================================================")

    # 1. Output file paths
    video_out = VIDEOS_DIR / f"Cold_Case_Detective_0{pkg['num']}_{pkg['lead_ep']}_{pkg['pair_ep']}_40M.mp4"
    thumb_out = THUMBS_DIR / f"Cold_Case_Detective_0{pkg['num']}_{pkg['lead_ep']}_{pkg['pair_ep']}_1280x720.jpg"
    meta_json = META_DIR / f"Cold_Case_Detective_0{pkg['num']}_{pkg['lead_ep']}_{pkg['pair_ep']}_metadata.json"
    meta_txt = META_DIR / f"Cold_Case_Detective_0{pkg['num']}_{pkg['lead_ep']}_{pkg['pair_ep']}_youtube.txt"

    # 2. Check durations & chapters
    dur1 = get_duration(pkg["lead_file"])
    dur_bumper = get_duration(BUMPER_PATH)
    dur2 = get_duration(pkg["pair_file"])
    total_dur = dur1 + dur_bumper + dur2

    t1_str = "00:00"
    t_bump_str = format_timestamp(dur1)
    t2_str = format_timestamp(dur1 + dur_bumper)

    print(f"[Timing] Case 1: {t1_str} (dur={dur1:.1f}s) | Bumper: {t_bump_str} (dur={dur_bumper:.1f}s) | Case 2: {t2_str} (dur={dur2:.1f}s)")
    print(f"[Timing] Total estimated duration: {format_timestamp(total_dur)} ({total_dur:.1f}s)")

    # 3. Concatenate video via FFmpeg concat demuxer
    if not video_out.exists():
        concat_txt = VIDEOS_DIR / f"concat_0{pkg['num']}.txt"
        with open(concat_txt, "w", encoding="utf-8") as f:
            f.write(f"file '{str(pkg['lead_file'].resolve())}'\n")
            f.write(f"file '{str(BUMPER_PATH.resolve())}'\n")
            f.write(f"file '{str(pkg['pair_file'].resolve())}'\n")

        print(f"[FFmpeg] Concat demuxer executing stream copy to {video_out.name}...")
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_txt),
            "-c", "copy",
            "-movflags", "+faststart",
            str(video_out)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"[ERROR] Concat failed:\n{res.stderr}")
            sys.exit(1)

        if concat_txt.exists():
            concat_txt.unlink()
        print(f"[FFmpeg OK] Master video created: {video_out.name} ({video_out.stat().st_size / (1024**3):.2f} GB)")
    else:
        print(f"[FFmpeg SKIP] Video already exists: {video_out.name} ({video_out.stat().st_size / (1024**3):.2f} GB)")

    # 4. Generate Thumbnail
    build_dual_thumbnail(pkg, thumb_out)

    # 5. Build Description & Metadata
    description = (
        f"{pkg['title']}\n\n"
        f"🔴 Welcome to Cold Case Detective TV! Today's 2-part special presentation features two deeply compelling and emotionally charged forensic investigations involving young victims and families seeking justice through cutting-edge science.\n\n"
        f"⏱️ EPISODE CHAPTERS & CASE TIMESTAMPS:\n"
        f"{t1_str} - CASE 1: {pkg['lead_title']} ({pkg['lead_victim']})\n"
        f"{t_bump_str} - INTERMISSION: Case Briefing & Transition\n"
        f"{t2_str} - CASE 2: {pkg['pair_title']} ({pkg['pair_victim']})\n\n"
        f"🔍 CASE 1 SYNOPSIS — {pkg['lead_title'].upper()} ({pkg['lead_ep']}):\n"
        f"When young {pkg['lead_victim']} became the victim of a heinous crime, investigators faced an agonizing race against time. Through meticulous microscopic trace evidence, forensic botany, and ballistic reconstruction, detectives were able to connect the invisible clues and hold the perpetrator accountable.\n\n"
        f"🔍 CASE 2 SYNOPSIS — {pkg['pair_title'].upper()} ({pkg['pair_ep']}):\n"
        f"In our complementary case study, investigators examine the tragic case of {pkg['pair_victim']}. Uncovering vital clues that initial investigators overlooked, forensic specialists reconstructed the timeline of events to bring closure to a grieving community.\n\n"
        f"⚖️ FORENSIC DISCIPLINES FEATURED:\n"
        f"• DNA Profile Electropherogram Matching\n"
        f"• Microscopic Trace & Botanical Evidence\n"
        f"• Ballistics & Bullet Trajectory Reconstruction\n"
        f"• Digital Telecommunications & Cyber Forensics\n\n"
        f"🔔 SUBSCRIBE to Cold Case Detective TV for weekly remastered true crime documentaries, deep-dive forensic files, and cold case mysteries solved by modern science!\n\n"
        f"#ColdCaseFiles #TrueCrimeDocumentary #ForensicFiles #ColdCaseDetective #CrimeDocumentary #ForensicScience\n"
    )

    tags_str = ", ".join(COMPETITOR_TAGS)

    meta_payload = {
        "channel": "Cold Case Detective TV",
        "channel_id": "UCPWM6mzTAExYC3TF7U6_jYg",
        "package_id": pkg["id"],
        "package_number": pkg["num"],
        "title": pkg["title"],
        "title_length": len(pkg["title"]),
        "chapters": [
            {"time": t1_str, "title": f"Case 1: {pkg['lead_title']}", "victim": pkg["lead_victim"]},
            {"time": t_bump_str, "title": "Transition: Next Case Briefing"},
            {"time": t2_str, "title": f"Case 2: {pkg['pair_title']}", "victim": pkg["pair_victim"]}
        ],
        "description": description,
        "tags": COMPETITOR_TAGS,
        "tags_count": len(COMPETITOR_TAGS),
        "tags_char_length": len(tags_str),
        "video_file": str(video_out.resolve()),
        "thumbnail_file": str(thumb_out.resolve()),
        "duration_seconds": round(total_dur, 2),
        "duration_formatted": format_timestamp(total_dur),
        "video_size_bytes": video_out.stat().st_size if video_out.exists() else 0
    }

    with open(meta_json, "w", encoding="utf-8") as f:
        json.dump(meta_payload, f, ensure_ascii=False, indent=2)

    with open(meta_txt, "w", encoding="utf-8") as f:
        f.write(f"=== TITLE ({len(pkg['title'])} chars) ===\n")
        f.write(f"{pkg['title']}\n\n")
        f.write(f"=== CHAPTERS ===\n")
        f.write(f"{t1_str} - Case 1: {pkg['lead_title']} ({pkg['lead_victim']})\n")
        f.write(f"{t2_str} - Case 2: {pkg['pair_title']} ({pkg['pair_victim']})\n\n")
        f.write(f"=== DESCRIPTION ===\n")
        f.write(description)
        f.write(f"\n=== TAGS ({len(tags_str)} chars) ===\n")
        f.write(tags_str + "\n")

    print(f"[Metadata OK] Saved metadata to {meta_json.name} and {meta_txt.name}")


def main():
    print("================================================================================")
    print("  COLD CASE DETECTIVE TV — 6 DUAL-EPISODE PRODUCTION SUITE")
    print("================================================================================")
    print(f"Output root: {OUT_DIR}")
    
    # 1. Verify bumper exists
    if not BUMPER_PATH.exists():
        print(f"[Error] Bumper not found at {BUMPER_PATH}")
        sys.exit(1)

    # 2. Process all 6 packages
    for pkg in PACKAGES:
        build_channel_package(pkg)

    print("\n================================================================================")
    print("  ALL 6 PACKAGES COMPLETED SUCCESSFULLY!")
    print(f"  Videos:     {len(os.listdir(VIDEOS_DIR))} files in {VIDEOS_DIR}")
    print(f"  Thumbnails: {len(os.listdir(THUMBS_DIR))} files in {THUMBS_DIR}")
    print(f"  Metadata:   {len(os.listdir(META_DIR))} files in {META_DIR}")
    print("================================================================================")


if __name__ == "__main__":
    main()
