#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core/video_editor.py
====================
Updates metadata, thumbnail, and visibility on published YouTube videos (/video/<id>/edit).
Handles the preview button pointer interception trap, popover visibility toggling,
and Save confirmation state machines.
"""
import asyncio
import os
import sys
from typing import Optional
from playwright.async_api import BrowserContext, Page
from .cdp_helper import dismiss_studio_overlays, fill_textbox, get_safe_page
from .thumbnail_engine import validate_youtube_title

sys.stdout.reconfigure(encoding="utf-8")


async def update_video_details(
    context: BrowserContext,
    video_id: str,
    title: Optional[str] = None,
    description: Optional[str] = None,
    thumbnail_path: Optional[str] = None,
    visibility: Optional[str] = None,
    screenshot_path: Optional[str] = None,
) -> bool:
    """Updates existing video metadata on YouTube Studio /video/<id>/edit."""
    if title:
        ok, c_len, u_len, msg = validate_youtube_title(title)
        if not ok:
            raise ValueError(f"Tiêu đề không hợp lệ: {msg}")

    page = await get_safe_page(context)
    await page.bring_to_front()

    edit_url = f"https://studio.youtube.com/video/{video_id}/edit"
    print(f"[Editor] Navigating to {edit_url}...", flush=True)
    await page.goto(edit_url, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(5.0)
    await dismiss_studio_overlays(page)

    # 1. Update Title
    if title:
        print(f"[Editor] Updating Title: {title}", flush=True)
        title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await fill_textbox(page, title_box, title[:100])
        await asyncio.sleep(1.5)

    # 2. Update Description
    if description:
        print("[Editor] Updating Description...", flush=True)
        desc_box = page.locator("ytcp-social-suggestions-textbox#description-textarea div#textbox").first
        await fill_textbox(page, desc_box, description[:4950])
        await asyncio.sleep(1.5)

    # 3. Update Thumbnail (Handling button#preview-button pointer interception trap)
    if thumbnail_path and os.path.isfile(thumbnail_path):
        print(f"[Editor] Replacing Thumbnail with: {thumbnail_path}", flush=True)
        thumb_card = page.locator("ytcp-thumbnails-compact-editor ytcp-thumbnail-editor, ytcp-thumbnail-editor, ytcp-thumbnails-compact-editor-uploader").first
        if await thumb_card.count() > 0:
            await thumb_card.scroll_into_view_if_needed()
            await thumb_card.hover()
            await asyncio.sleep(1.0)

            options_btn = thumb_card.locator("button#options-button, ytcp-icon-button#options-button, [aria-label*='Tùy chọn'], [aria-label*='Options']").first
            if await options_btn.count() > 0 and await options_btn.is_visible():
                await options_btn.click(force=True)
                await asyncio.sleep(1.5)

                change_item = page.locator("tp-yt-paper-item:has-text('Thay đổi'), tp-yt-paper-item:has-text('Change'), ytcp-text-menu-item:has-text('Thay đổi'), ytcp-text-menu-item:has-text('Change')").first
                if await change_item.count() > 0 and await change_item.is_visible():
                    async with page.expect_file_chooser() as fc_info:
                        await change_item.click()
                    file_chooser = await fc_info.value
                    await file_chooser.set_files(os.path.abspath(thumbnail_path))
                    print("[Editor] Thumbnail replaced via file chooser successfully!", flush=True)
                    await asyncio.sleep(3.0)

    # 4. Update Visibility
    if visibility:
        vis_upper = visibility.upper()
        print(f"[Editor] Changing Visibility to: {vis_upper}", flush=True)
        vis_trigger = page.locator("ytcp-video-metadata-visibility, #visibility-container, ytcp-video-metadata-visibility #icon-and-type").first
        if await vis_trigger.count() > 0 and await vis_trigger.is_visible():
            await vis_trigger.click()
            await asyncio.sleep(2.0)

            pub_radio = page.locator(f"tp-yt-paper-radio-button[name='{vis_upper}'], ytcp-radio-button[name='{vis_upper}']").first
            await pub_radio.wait_for(state="visible", timeout=10000)
            await pub_radio.click()
            await asyncio.sleep(1.5)

            done_btn = page.locator("ytcp-video-visibility-dialog #save-button, ytcp-video-visibility-edit-dialog #save-button, ytcp-button#save-button:has-text('Xong'), ytcp-button#save-button:has-text('Done')").first
            if await done_btn.count() > 0 and await done_btn.is_visible():
                await done_btn.click()
                await asyncio.sleep(2.0)

    # 5. Save Changes
    save_btn = page.locator("ytcp-button#save, #save ytcp-button, ytcp-button#save-button, ytcp-button:has-text('Lưu'), ytcp-button:has-text('Save')").first
    await save_btn.wait_for(state="visible", timeout=15000)

    if await save_btn.get_attribute("aria-disabled") != "true":
        print("[Editor] Clicking Save button...", flush=True)
        await save_btn.click()
        for _ in range(15):
            await asyncio.sleep(1.0)
            if await save_btn.get_attribute("aria-disabled") == "true":
                print("[Editor] Changes saved successfully!", flush=True)
                break
    else:
        print("[Editor] Save button already committed or no changes detected.", flush=True)

    await asyncio.sleep(3.0)

    if screenshot_path:
        os.makedirs(os.path.dirname(os.path.abspath(screenshot_path)), exist_ok=True)
        await page.screenshot(path=screenshot_path, full_page=False)
        print(f"[Editor] Saved screenshot proof: {screenshot_path}", flush=True)

    return True
