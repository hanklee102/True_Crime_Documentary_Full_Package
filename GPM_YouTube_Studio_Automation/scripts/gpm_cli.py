#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/gpm_cli.py
==================
All-in-one command line interface for GPM Login YouTube Studio Automation.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

# Add project root to sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from playwright.async_api import async_playwright
from core.gpm_client import GPMClient
from core.channel_manager import switch_to_channel, create_brand_channel, upload_branding
from core.seo_manager import configure_channel_seo
from core.thumbnail_engine import composite_3badge_thumbnail, validate_youtube_title, render_crimson_hook_banner
from core.video_uploader import upload_and_publish_video
from core.video_editor import update_video_details
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")


def handle_profile(args):
    client = GPMClient()
    if args.action == "list":
        profiles = client.list_profiles_from_db()
        print(f"Total profiles in DB: {len(profiles)}")
        for p in profiles:
            print(f"- [{p['id']}] {p['name']} ({p['raw']})")
    elif args.action == "started":
        print(json.dumps(client.list_started_profiles(), indent=2, ensure_ascii=False))
    elif args.action == "start":
        p = client.find_profile_by_name_or_email(args.target)
        if not p:
            print(f"Error: Profile matching '{args.target}' not found!")
            sys.exit(1)
        ok, cdp, data = client.start_profile(p["id"])
        print(f"Started: {p['name']} ({p['id']})")
        print(f"CDP Address: {cdp}")
    elif args.action == "close":
        p = client.find_profile_by_name_or_email(args.target)
        pid = p["id"] if p else args.target
        res = client.close_profile(pid)
        print("Closed:", res)


async def handle_channel_create(args):
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp(f"http://{args.cdp}")
        page = b.contexts[0].pages[0]
        cid = await create_brand_channel(page, args.name, args.fallback, args.handle)
        print(f"Channel created successfully! Channel ID: {cid}")


async def handle_channel_brand(args):
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp(f"http://{args.cdp}")
        page = b.contexts[0].pages[0]
        ok = await upload_branding(page, args.channel_id, args.avatar, args.banner, args.description)
        print("Branding publication success:", ok)


async def handle_channel_seo(args):
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp(f"http://{args.cdp}")
        page = b.contexts[0].pages[0]
        ok = await configure_channel_seo(page, args.channel_id, args.keywords, args.tags, args.visibility)
        print("Channel SEO configuration success:", ok)


async def handle_video_upload(args):
    tags_list = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else None
    desc = args.description
    if args.description_file and os.path.isfile(args.description_file):
        with open(args.description_file, "r", encoding="utf-8") as f:
            desc = f.read().strip()

    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp(f"http://{args.cdp}")
        res = await upload_and_publish_video(
            b.contexts[0],
            args.video,
            args.title,
            desc,
            args.thumbnail,
            tags_list,
            args.visibility,
            args.channel_id,
            args.screenshot,
            args.max_wait_cycles,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))


async def handle_video_edit(args):
    desc = args.description
    if args.description_file and os.path.isfile(args.description_file):
        with open(args.description_file, "r", encoding="utf-8") as f:
            desc = f.read().strip()

    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp(f"http://{args.cdp}")
        ok = await update_video_details(
            b.contexts[0],
            args.video_id,
            args.title,
            desc,
            args.thumbnail,
            args.visibility,
            args.screenshot,
        )
        print("Video update success:", ok)


def handle_thumbnail(args):
    if args.action == "render":
        composite_3badge_thumbnail(
            args.portrait,
            args.output,
            args.hook,
            strip_wm=args.strip_wm,
            hook_bx=args.bx,
            hook_by=args.by,
            font_size=args.font_size,
        )
    elif args.action == "add-hook":
        with Image.open(args.input) as im:
            out = render_crimson_hook_banner(im, args.hook, bx=args.bx, by=args.by, font_size=args.font_size)
            out.save(args.output, quality=95)
            print(f"Hook banner added: {args.output}")
    elif args.action == "validate-title":
        ok, c_len, u_len, msg = validate_youtube_title(args.title)
        print(f"Valid: {ok} | Chars: {c_len} | UTF-16: {u_len} | Message: {msg}")


def main():
    parser = argparse.ArgumentParser(description="GPM YouTube Studio Automation CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. profile
    p_prof = subparsers.add_parser("profile", help="Manage GPM browser profiles")
    p_prof.add_argument("action", choices=["list", "start", "close", "started"])
    p_prof.add_argument("--target", default="", help="Profile name, email, or UUID")

    # 2. channel-create
    p_cc = subparsers.add_parser("channel-create", help="Create a Brand Account channel")
    p_cc.add_argument("--cdp", required=True, help="CDP address e.g. 127.0.0.1:64405")
    p_cc.add_argument("--name", required=True, help="Channel name")
    p_cc.add_argument("--fallback", default="", help="Fallback name")
    p_cc.add_argument("--handle", default="", help="Desired handle without @")

    # 3. channel-brand
    p_cb = subparsers.add_parser("channel-brand", help="Upload Avatar & Banner")
    p_cb.add_argument("--cdp", required=True)
    p_cb.add_argument("--channel-id", required=True)
    p_cb.add_argument("--avatar", default="")
    p_cb.add_argument("--banner", default="")
    p_cb.add_argument("--description", default="")

    # 4. channel-seo
    p_cs = subparsers.add_parser("channel-seo", help="Configure channel SEO settings")
    p_cs.add_argument("--cdp", required=True)
    p_cs.add_argument("--channel-id", required=True)
    p_cs.add_argument("--keywords", default="")
    p_cs.add_argument("--tags", default="")
    p_cs.add_argument("--visibility", default="Unlisted")

    # 5. video-upload
    p_vu = subparsers.add_parser("video-upload", help="Upload video to YouTube Studio")
    p_vu.add_argument("--cdp", required=True)
    p_vu.add_argument("--video", required=True)
    p_vu.add_argument("--title", required=True)
    p_vu.add_argument("--description", default="")
    p_vu.add_argument("--description-file", default="")
    p_vu.add_argument("--thumbnail", default="")
    p_vu.add_argument("--tags", default="")
    p_vu.add_argument("--visibility", default="PUBLIC")
    p_vu.add_argument("--channel-id", default="")
    p_vu.add_argument("--screenshot", default="")
    p_vu.add_argument("--max-wait-cycles", type=int, default=180)

    # 6. video-edit
    p_ve = subparsers.add_parser("video-edit", help="Update published video details")
    p_ve.add_argument("--cdp", required=True)
    p_ve.add_argument("--video-id", required=True)
    p_ve.add_argument("--title", default="")
    p_ve.add_argument("--description", default="")
    p_ve.add_argument("--description-file", default="")
    p_ve.add_argument("--thumbnail", default="")
    p_ve.add_argument("--visibility", default="")
    p_ve.add_argument("--screenshot", default="")

    # 7. thumbnail
    p_th = subparsers.add_parser("thumbnail", help="Thumbnail generation & title validation")
    p_th.add_argument("action", choices=["render", "add-hook", "validate-title"])
    p_th.add_argument("--portrait", default="")
    p_th.add_argument("--input", default="")
    p_th.add_argument("--output", default="")
    p_th.add_argument("--hook", default="")
    p_th.add_argument("--title", default="")
    p_th.add_argument("--strip-wm", action="store_true")
    p_th.add_argument("--bx", type=int, default=52)
    p_th.add_argument("--by", type=int, default=452)
    p_th.add_argument("--font-size", type=int, default=66)

    args = parser.parse_args()

    if args.command == "profile":
        handle_profile(args)
    elif args.command == "channel-create":
        asyncio.run(handle_channel_create(args))
    elif args.command == "channel-brand":
        asyncio.run(handle_channel_brand(args))
    elif args.command == "channel-seo":
        asyncio.run(handle_channel_seo(args))
    elif args.command == "video-upload":
        asyncio.run(handle_video_upload(args))
    elif args.command == "video-edit":
        asyncio.run(handle_video_edit(args))
    elif args.command == "thumbnail":
        handle_thumbnail(args)


if __name__ == "__main__":
    main()
