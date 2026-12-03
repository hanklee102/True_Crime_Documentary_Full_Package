#!/usr/bin/env python3
"""
scripts/update_cold_case_titles_and_branding.py
===============================================
Updates all 6 packages for channel Cold Case Detective TV to use:
  1. Standard high-CTR title formula:
     'Forensic Files 2026 💀 [Hook] 🆘 True Crime Documentary' (<= 96 chars, <= 98 UTF-16 units)
  2. Standard 3-badge thumbnail branding:
     - Top-left: 'NEW' crimson badge
     - Top-right: '2026' 3D gold badge
     - Bottom-left: 'FORENSIC | FILES' compact logo
  3. Updates all metadata JSON and TXT files, and regenerates thumbnails.
"""

from __future__ import annotations

import os
import sys
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
OUT_DIR = PKG_ROOT / "channels" / "Cold_Case_Detective_TV"
VIDEOS_DIR = OUT_DIR / "videos"
THUMBS_DIR = OUT_DIR / "thumbnails"
META_DIR = OUT_DIR / "metadata"

COMPETITOR_TAGS = [
    "forensic files",
    "forensic files 2026",
    "forensic files full episodes",
    "true crime documentary",
    "cold case files",
    "cold case detective",
    "unsolved mysteries",
    "investigation discovery",
    "dateline nbc",
    "48 hours",
    "crime scene investigation",
    "dna forensics",
    "forensic science",
    "peter thomas forensic files",
    "child cold case",
    "fbi files",
    "real crime documentary",
    "murder mystery documentary",
    "cold case solved",
    "true crime marathon",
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
        "title": "Forensic Files 2026 💀 9-Year-Old July 4th Mystery — Stolen Baby Found 🆘 True Crime Documentary",
        "hook_top": "9-YEAR-OLD JULY 4TH MYSTERY",
        "hook_bot": "STOLEN BABY RECOVERED",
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
        "title": "Forensic Files 2026 💀 Sunset Cruise Horror — Toddler Trapped for 48H 🆘 True Crime Documentary",
        "hook_top": "SUNSET CRUISE HORROR",
        "hook_bot": "TODDLER TRAPPED 48 HOURS",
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
        "title": "Forensic Files 2026 💀 High Schooler Night Ambush — Child Finds Mother 🆘 True Crime Documentary",
        "hook_top": "HIGH SCHOOLER NIGHT AMBUSH",
        "hook_bot": "CHILD FINDS MOM IN CABIN",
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
        "title": "Forensic Files 2026 💀 Teen Body in Suitcase — Baby Cries All Night 🆘 True Crime Documentary",
        "hook_top": "TEEN BODY IN SUITCASE",
        "hook_bot": "BABY CRIES ALL NIGHT",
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
        "title": "Forensic Files 2026 💀 Singer Runaway Mystery — 17yo Murders Her Mother 🆘 True Crime Documentary",
        "hook_top": "SINGER RUNAWAY MYSTERY",
        "hook_bot": "17YO DAUGHTER MURDERS MOTHER",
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
        "title": "Forensic Files 2026 💀 Daycare Teacher Ambushed — Mom Poisons Daughter 🆘 True Crime Documentary",
        "hook_top": "DAYCARE TEACHER AMBUSH",
        "hook_bot": "MOTHER POISONS DAUGHTER",
        "lead_thumb": PKG_ROOT / "episodes" / "S14E09" / "ho_so_tai_lieu" / "s14e09_youtube_thumbnail_1280x720.jpg",
        "pair_thumb": PKG_ROOT / "episodes" / "S14E07" / "ho_so_tai_lieu" / "s14e07_youtube_thumbnail_1280x720.jpg",
    },
]


def check_title_utf16_units(title: str) -> int:
    return len(title.encode('utf-16-le')) // 2


def build_3badge_thumbnail(pkg: dict, out_path: Path):
    w, h = 1280, 720
    im = Image.new("RGB", (w, h), (10, 10, 15))

    lead_im = Image.open(pkg["lead_thumb"]).convert("RGB").resize((w // 2, h))
    pair_im = Image.open(pkg["pair_thumb"]).convert("RGB").resize((w // 2, h))

    im.paste(lead_im, (0, 0))
    im.paste(pair_im, (w // 2, 0))

    draw = ImageDraw.Draw(im)

    # Center divider
    draw.line([(w // 2 - 2, 0), (w // 2 - 2, h)], fill=(214, 12, 26), width=4)

    def font(size):
        candidates = ["impact.ttf", "arialbd.ttf", "tahoma.ttf", "seguiemj.ttf"]
        for c in candidates:
            p = Path("C:/Windows/Fonts") / c
            if p.exists():
                try:
                    return ImageFont.truetype(str(p), size)
                except:
                    pass
        return ImageFont.load_default()

    # 1. Top-Left Badge: "NEW" Crimson Brush
    draw.rounded_rectangle([(24, 20), (145, 75)], radius=8, fill=(214, 12, 26))
    f_badge = font(34)
    draw.text((45, 25), "NEW", font=f_badge, fill=(255, 255, 255))

    # 2. Top-Right Badge: "2026" 3D Gold
    draw.rounded_rectangle([(1080, 20), (1256, 75)], radius=8, fill=(255, 214, 38))
    f_year = font(38)
    draw.text((1100, 23), "2026", font=f_year, fill=(0, 0, 0))

    # 3. Bottom-Left Logo: "FORENSIC | FILES"
    draw.rounded_rectangle([(24, 640), (370, 698)], radius=6, fill=(15, 18, 25))
    draw.rectangle([(24, 640), (32, 698)], fill=(214, 12, 26))
    f_logo = font(26)
    draw.text((45, 652), "FORENSIC  |  FILES", font=f_logo, fill=(255, 255, 255))

    # 4. Center-Bottom Angled Crimson Hook Banner
    banner_w = 820
    banner_h = 135
    bx = (w - banner_w) // 2
    by = 485

    draw.rounded_rectangle([(bx - 4, by - 4), (bx + banner_w + 4, by + banner_h + 4)], radius=12, fill=(255, 214, 38))
    draw.rounded_rectangle([(bx, by), (bx + banner_w, by + banner_h)], radius=10, fill=(180, 10, 20))

    f_hook_top = font(40)
    f_hook_bot = font(36)

    bbox1 = draw.textbbox((0, 0), pkg["hook_top"], font=f_hook_top)
    tw1 = bbox1[2] - bbox1[0]
    draw.text((bx + (banner_w - tw1) // 2, by + 16), pkg["hook_top"], font=f_hook_top, fill=(255, 224, 52))

    bbox2 = draw.textbbox((0, 0), pkg["hook_bot"], font=f_hook_bot)
    tw2 = bbox2[2] - bbox2[0]
    draw.text((bx + (banner_w - tw2) // 2, by + 74), pkg["hook_bot"], font=f_hook_bot, fill=(255, 255, 255))

    im.save(out_path, quality=95)
    print(f"[Thumbnail OK] {out_path.name}")


def main():
    print("=== UPDATING TITLES, THUMBNAILS & METADATA TO FORENSIC FILES 2026 ===")

    for pkg in PACKAGES:
        title = pkg["title"]
        char_len = len(title)
        utf16_units = check_title_utf16_units(title)
        print(f"\nPackage #{pkg['num']}: {char_len} chars | {utf16_units} UTF-16 code units")
        print(f"Title: {title}")

        if char_len > 96 or utf16_units > 98:
            print(f"[FATAL] Title exceeds limit! char_len={char_len}, utf16_units={utf16_units}")
            sys.exit(1)

        # File paths
        thumb_out = THUMBS_DIR / f"Cold_Case_Detective_0{pkg['num']}_{pkg['lead_ep']}_{pkg['pair_ep']}_1280x720.jpg"
        meta_json = META_DIR / f"Cold_Case_Detective_0{pkg['num']}_{pkg['lead_ep']}_{pkg['pair_ep']}_metadata.json"
        meta_txt = META_DIR / f"Cold_Case_Detective_0{pkg['num']}_{pkg['lead_ep']}_{pkg['pair_ep']}_youtube.txt"

        # 1. Regenerate 3-badge thumbnail
        build_3badge_thumbnail(pkg, thumb_out)

        # 2. Read existing timing from json if present
        existing = {}
        if meta_json.exists():
            existing = json.load(open(meta_json, encoding='utf-8'))

        t1_str = existing.get("chapters", [{}])[0].get("time", "00:00")
        t2_str = existing.get("chapters", [{}, {}, {}])[2].get("time", "20:20") if len(existing.get("chapters", [])) >= 3 else "20:20"
        t_bump_str = existing.get("chapters", [{}, {}])[1].get("time", "20:17") if len(existing.get("chapters", [])) >= 2 else "20:17"

        # 3. Build Description
        description = (
            f"{title}\n\n"
            f"🔴 Forensic Files 2026 Official Special Edition! Today's 2-part documentary presentation investigates two gripping criminal cases solved through the power of forensic science, featuring cutting-edge microscopic evidence, ballistic reconstruction, and DNA breakthroughs.\n\n"
            f"⏱️ EPISODE CHAPTERS & CASE TIMESTAMPS:\n"
            f"{t1_str} - CASE 1: {pkg['lead_title']} ({pkg['lead_victim']})\n"
            f"{t_bump_str} - INTERMISSION: Case Briefing & Transition\n"
            f"{t2_str} - CASE 2: {pkg['pair_title']} ({pkg['pair_victim']})\n\n"
            f"🔍 CASE 1 SYNOPSIS — {pkg['lead_title'].upper()} ({pkg['lead_ep']}):\n"
            f"When {pkg['lead_victim']} became the victim of a shocking crime, investigators faced an agonizing race against time. Through microscopic trace evidence, forensic botany, and ballistic analysis, detectives connected invisible clues to bring justice to the victim's family.\n\n"
            f"🔍 CASE 2 SYNOPSIS — {pkg['pair_title'].upper()} ({pkg['pair_ep']}):\n"
            f"In our complementary case study, investigators examine the tragic case of {pkg['pair_victim']}. Uncovering vital clues that initial investigators overlooked, forensic specialists reconstructed the timeline of events to solve the mystery.\n\n"
            f"⚖️ FORENSIC DISCIPLINES FEATURED:\n"
            f"• DNA Profile Electropherogram Matching\n"
            f"• Microscopic Trace & Botanical Evidence\n"
            f"• Ballistics & Bullet Trajectory Reconstruction\n"
            f"• Digital Telecommunications & Cyber Forensics\n\n"
            f"🔔 SUBSCRIBE for weekly remastered Forensic Files episodes, 2-hour marathons, and true crime documentaries solved by modern science!\n\n"
            f"#ForensicFiles #ForensicFiles2026 #TrueCrimeDocumentary #CrimeDocumentary #ColdCaseFiles #ForensicScience\n"
        )

        tags_str = ", ".join(COMPETITOR_TAGS)

        # 4. Save metadata
        meta_payload = {
            "channel": "Cold Case Detective TV",
            "show": "Forensic Files 2026",
            "channel_id": "UCPWM6mzTAExYC3TF7U6_jYg",
            "package_id": pkg["id"],
            "package_number": pkg["num"],
            "title": title,
            "title_length": char_len,
            "title_utf16_units": utf16_units,
            "chapters": [
                {"time": t1_str, "title": f"Case 1: {pkg['lead_title']}", "victim": pkg["lead_victim"]},
                {"time": t_bump_str, "title": "Transition: Next Case Briefing"},
                {"time": t2_str, "title": f"Case 2: {pkg['pair_title']}", "victim": pkg["pair_victim"]}
            ],
            "description": description,
            "tags": COMPETITOR_TAGS,
            "tags_count": len(COMPETITOR_TAGS),
            "tags_char_length": len(tags_str),
            "video_file": existing.get("video_file", ""),
            "thumbnail_file": str(thumb_out.resolve()),
            "duration_seconds": existing.get("duration_seconds", 0),
            "duration_formatted": existing.get("duration_formatted", ""),
            "video_size_bytes": existing.get("video_size_bytes", 0)
        }

        with open(meta_json, "w", encoding="utf-8") as f:
            json.dump(meta_payload, f, ensure_ascii=False, indent=2)

        with open(meta_txt, "w", encoding="utf-8") as f:
            f.write(f"=== TITLE ({char_len} chars, {utf16_units} UTF-16 units) ===\n")
            f.write(f"{title}\n\n")
            f.write(f"=== CHAPTERS ===\n")
            f.write(f"{t1_str} - Case 1: {pkg['lead_title']} ({pkg['lead_victim']})\n")
            f.write(f"{t2_str} - Case 2: {pkg['pair_title']} ({pkg['pair_victim']})\n\n")
            f.write(f"=== DESCRIPTION ===\n")
            f.write(description)
            f.write(f"\n=== TAGS ({len(tags_str)} chars) ===\n")
            f.write(tags_str + "\n")

        print(f"[Metadata OK] {meta_txt.name}")

    print("\n=== ALL 6 PACKAGES UPDATED WITH 100% FORENSIC FILES 2026 STANDARDS ===")


if __name__ == "__main__":
    main()
