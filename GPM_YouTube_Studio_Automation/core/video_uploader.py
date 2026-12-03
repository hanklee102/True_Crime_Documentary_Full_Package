#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core/video_uploader.py
======================
Multi-GB YouTube video uploader utilizing raw Chrome DevTools Protocol DOM.setFileInputFiles,
comprehensive SEO metadata assignment, upload progress monitoring, and automated publication.
"""
import asyncio
import os
import re
import sys
from typing import Dict, List, Optional
from playwright.async_api import BrowserContext, Page
from .cdp_helper import (
    attach_large_file_via_cdp,
    dismiss_studio_overlays,
    fill_textbox,
    find_file_inputs,
    get_safe_page,
)
from .thumbnail_engine import validate_youtube_title

sys.stdout.reconfigure(encoding="utf-8")


async def upload_and_publish_video(
    context: BrowserContext,
    video_path: str,
    title: str,
    description: str,
    thumbnail_path: Optional[str] = None,
    tags: Optional[List[str]] = None,
    visibility: str = "PUBLIC",
    channel_id: str = "",
    screenshot_path: Optional[str] = None,
    max_wait_cycles: int = 180,
) -> Dict[str, str]:
    """Uploads multi-GB video to YouTube Studio and publishes with full SEO."""
    # 1. Validate Title
    ok, c_len, u_len, msg = validate_youtube_title(title)
    if not ok:
        raise ValueError(f"Tiêu đề không hợp lệ: {msg} (chars: {c_len}, UTF-16: {u_len})")
    if c_len > 96:
        print(f"[Upload] Cảnh báo: {msg}", flush=True)

    if not os.path.isfile(video_path):
        raise FileNotFoundError(f"Video file not found: {video_path}")
    if thumbnail_path and not os.path.isfile(thumbnail_path):
        raise FileNotFoundError(f"Thumbnail file not found: {thumbnail_path}")

    page = await get_safe_page(context)
    await page.bring_to_front()

    target_url = f"https://studio.youtube.com/channel/{channel_id}/videos/upload" if channel_id else "https://studio.youtube.com"
    print(f"[Upload] Navigating to {target_url}...", flush=True)
    await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(5000)

    if channel_id and channel_id not in page.url:
        raise RuntimeError(f"Channel mismatch! Expected {channel_id} in {page.url}")

    # Trigger Create -> Upload videos
    create_btn = page.locator("#create-icon, ytcp-button#create-icon, button[aria-label='Create'], button[aria-label='Tạo']").first
    await create_btn.wait_for(state="visible", timeout=20000)
    await create_btn.click()
    await page.wait_for_timeout(1500)

    upload_item = page.locator("tp-yt-paper-item#text-item-0, ytcp-text-menu-item:has-text('Upload videos'), ytcp-text-menu-item:has-text('Tải video lên')").first
    await upload_item.wait_for(state="visible", timeout=15000)
    await upload_item.click()
    await page.wait_for_timeout(2500)

    # Attach large video via raw CDP session
    print(f"[Upload] Attaching video file via raw CDP ({os.path.getsize(video_path) / (1024*1024):.1f} MB)...", flush=True)
    await attach_large_file_via_cdp(context, page, os.path.abspath(video_path), is_image=False)
    await page.wait_for_timeout(3000)

    # Dismiss any intermediate feature / notification popups
    for _ in range(12):
        await dismiss_studio_overlays(page)
        title_check = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        if await title_check.count() > 0 and await title_check.is_visible():
            break
        await page.wait_for_timeout(2000)

    title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
    await title_box.wait_for(state="visible", timeout=60000)
    await page.wait_for_timeout(2000)

    # Detect video link
    video_url = ""
    link_el = page.locator("a.ytcp-video-info, a[href*='youtu.be']").first
    if await link_el.count() > 0:
        video_url = await link_el.get_attribute("href") or ""
    print(f"[Upload] Detected video URL: {video_url}", flush=True)

    # Fill Title
    print(f"[Upload] Filling title ({len(title)} chars)...", flush=True)
    await fill_textbox(page, title_box, title[:100])

    # Fill Description
    if description:
        print("[Upload] Filling description...", flush=True)
        desc_box = page.locator("ytcp-social-suggestions-textbox#description-textarea div#textbox").first
        await fill_textbox(page, desc_box, description[:4950])

    # Upload Custom Thumbnail
    if thumbnail_path:
        print(f"[Upload] Attaching thumbnail: {thumbnail_path}", flush=True)
        thumb_set = False
        try:
            thumb_input = page.locator("ytcp-thumbnails-compact-editor-uploader input[type='file'], ytcp-thumbnail-uploader input[type='file'], input#file-loader").first
            if await thumb_input.count() > 0:
                await thumb_input.set_input_files(os.path.abspath(thumbnail_path))
                thumb_set = True
        except Exception:
            pass
        if not thumb_set:
            await attach_large_file_via_cdp(context, page, os.path.abspath(thumbnail_path), is_image=True)
        await page.wait_for_timeout(3000)

    # Audience: NOT_MADE_FOR_KIDS
    not_mfk = page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").first
    await not_mfk.scroll_into_view_if_needed()
    await not_mfk.click()
    await page.wait_for_timeout(1000)

    # Tags
    if tags:
        toggle_btn = page.locator("ytcp-button#toggle-button, button[aria-label='Show advanced settings'], ytcp-button:has-text('Show more'), ytcp-button:has-text('Hiện thêm')").first
        await toggle_btn.scroll_into_view_if_needed()
        await toggle_btn.click()
        await page.wait_for_timeout(2000)

        tags_input = page.locator("ytcp-form-input-container#tags-container input#text-input").first
        await tags_input.scroll_into_view_if_needed()
        await tags_input.click()
        await page.wait_for_timeout(300)

        clear_btn = page.locator("ytcp-form-input-container#tags-container button[aria-label='Clear all'], ytcp-form-input-container#tags-container ytcp-icon-button#clear-button, ytcp-form-input-container#tags-container button[aria-label='Xoá tất cả']").first
        if await clear_btn.count() > 0 and await clear_btn.is_visible():
            await clear_btn.click()
            await page.wait_for_timeout(500)
        else:
            for _ in range(30):
                await page.keyboard.press("Backspace")

        tag_str = ", ".join(tags) + ","
        print(f"[Upload] Inserting {len(tags)} tags ({len(tag_str)} chars)...", flush=True)
        await page.keyboard.insert_text(tag_str)
        await page.keyboard.press("Enter")
        await page.wait_for_timeout(1500)

    # Next steps (Elements, Checks, Visibility)
    next_btn = page.locator("ytcp-button#next-button").first
    for _ in range(3):
        await next_btn.wait_for(state="visible", timeout=15000)
        await next_btn.click()
        await page.wait_for_timeout(2000)

    # Visibility
    vis_name = visibility.upper()
    vis_radio = page.locator(f"tp-yt-paper-radio-button[name='{vis_name}']").first
    await vis_radio.wait_for(state="visible", timeout=15000)
    await vis_radio.scroll_into_view_if_needed()
    await vis_radio.click()
    await page.wait_for_timeout(1500)

    # Monitor upload progress
    print("[Upload] Monitoring upload progress...", flush=True)
    done_tokens = ("Checks complete", "Upload complete", "Processing", "Checking", "Đã tải xong", "Đã hoàn tất quá trình tải lên", "Quá trình xử lý sẽ sớm bắt đầu", "Đang xử lý", "Đang kiểm tra", "Hoàn tất")
    busy_tokens = ("Uploading", "Đang tải lên", "Đã tải được")

    for i in range(max_wait_cycles):
        status_text = ""
        try:
            progress_el = page.locator("ytcp-video-upload-progress, span.progress-label").first
            if await progress_el.count() > 0:
                status_text = (await progress_el.inner_text()).strip()
        except Exception:
            pass
        if i % 6 == 0:
            print(f"[Upload] [{i * 5}s] Status: {status_text}", flush=True)
        if any(t in status_text for t in done_tokens) and not any(b in status_text for b in busy_tokens):
            print(f"[Upload] Upload reached ready state: {status_text}", flush=True)
            break
        await page.wait_for_timeout(5000)

    # Click Done / Save
    done_btns = page.locator("ytcp-uploads-dialog ytcp-button#done-button, ytcp-button#done-button")
    for idx in range(await done_btns.count()):
        db = done_btns.nth(idx)
        if await db.is_visible():
            await db.click()
            await page.wait_for_timeout(6000)
            break

    # Dismiss close dialog if visible
    close_btn = page.locator("ytcp-button#close-button, ytcp-uploads-still-processing-dialog ytcp-button#close-button, ytcp-video-share-dialog ytcp-icon-button#close-icon-button").first
    if await close_btn.count() > 0 and await close_btn.is_visible():
        await close_btn.click()
        await page.wait_for_timeout(2500)

    if screenshot_path:
        os.makedirs(os.path.dirname(os.path.abspath(screenshot_path)), exist_ok=True)
        await page.screenshot(path=screenshot_path, full_page=False)
        print(f"[Upload] Saved screenshot: {screenshot_path}", flush=True)

    return {
        "channel_id": channel_id,
        "video_url": video_url,
        "visibility": visibility,
        "title": title,
    }
