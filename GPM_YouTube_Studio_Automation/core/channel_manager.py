#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core/channel_manager.py
=======================
YouTube Brand Account creation, multi-channel switching, and Studio branding publication.
Handles YouTube's hidden Done buttons, untyped modal inputs, and character limits.
"""
import asyncio
import os
import re
import sys
from typing import Dict, Optional
from playwright.async_api import Page
from .cdp_helper import dismiss_studio_overlays, fill_textbox

sys.stdout.reconfigure(encoding="utf-8")


async def switch_to_channel(page: Page, target_name: str = "", target_id: str = "") -> str:
    """Navigates to channel_switcher and activates the specified Brand Account session."""
    await page.goto("https://www.youtube.com/channel_switcher", wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(4.0)
    
    # If redirected to /account, look for switch account link or items
    items = page.locator("ytd-account-item-renderer")
    count = await items.count()
    for i in range(count):
        it = items.nth(i)
        txt = (await it.inner_text()).strip()
        if (target_name and target_name.lower() in txt.lower()) or (target_id and target_id in txt):
            print(f"[Channel] Selecting channel: {target_name or target_id}", flush=True)
            await it.click()
            await asyncio.sleep(4.0)
            break
            
    studio_url = f"https://studio.youtube.com/channel/{target_id}" if target_id else "https://studio.youtube.com"
    await page.goto(studio_url, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(5.0)
    m = re.search(r"/channel/(UC[a-zA-Z0-9_-]+)", page.url)
    return m.group(1) if m else target_id


async def create_brand_channel(page: Page, name: str, fallback_name: str = "", handle: str = "") -> str:
    """
    Creates a new Brand Account channel via youtube.com/account or /channel_switcher.
    Handles YouTube's untyped modal inputs and generic name validation locks.
    """
    await page.goto("https://www.youtube.com/account", wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(3.0)
    
    create_link = page.locator("a:has-text('Tạo kênh'), button:has-text('Tạo kênh'), a:has-text('Create a channel'), button:has-text('Create a channel')").first
    if await create_link.count() > 0 and await create_link.is_visible():
        await create_link.click()
        await asyncio.sleep(3.0)
        
    dialog = page.locator("ytd-channel-creation-dialog-renderer, tp-yt-paper-dialog")
    inputs = dialog.locator("input")
    vis_inputs = []
    for i in range(await inputs.count()):
        inp = inputs.nth(i)
        if await inp.is_visible():
            vis_inputs.append(inp)
            
    if len(vis_inputs) >= 1:
        print(f"[Channel] Entering Channel Name: {name}", flush=True)
        await vis_inputs[0].click()
        await vis_inputs[0].fill(name)
        await asyncio.sleep(1.0)
        
    if len(vis_inputs) >= 2 and handle:
        print(f"[Channel] Entering Handle: {handle}", flush=True)
        await vis_inputs[1].click()
        await vis_inputs[1].fill(handle.lstrip("@"))
        await asyncio.sleep(2.5)
        
    submit_btn = dialog.locator("button:has-text('Tạo kênh'), button:has-text('Create channel'), #create-channel-button button").first
    if await submit_btn.is_disabled() and fallback_name and len(vis_inputs) >= 1:
        print(f"[Channel] Primary name blocked. Trying fallback: {fallback_name}", flush=True)
        await vis_inputs[0].click()
        await vis_inputs[0].fill(fallback_name)
        await asyncio.sleep(2.5)
        
    await submit_btn.click()
    print("[Channel] Submitted channel creation. Waiting for redirect...", flush=True)
    for _ in range(15):
        await asyncio.sleep(1.0)
        if "youtube.com/account" not in page.url or await dialog.count() == 0 or not await dialog.first.is_visible():
            break
            
    await asyncio.sleep(5.0)
    m = re.search(r"/channel/(UC[a-zA-Z0-9_-]+)", page.url)
    channel_id = m.group(1) if m else ""
    if not channel_id:
        channel_id = await switch_to_channel(page, target_name=name)
    return channel_id


async def click_visible_done_button(page: Page) -> bool:
    """Iterates through all ytcp-button#done-button elements and clicks only the visible one."""
    await asyncio.sleep(2.0)
    btns = page.locator("ytcp-button#done-button, #done-button, button:has-text('Xong'), button:has-text('Done')")
    count = await btns.count()
    for i in range(count):
        btn = btns.nth(i)
        if await btn.is_visible():
            await btn.click()
            await asyncio.sleep(2.0)
            return True
    return False


async def upload_branding(page: Page, channel_id: str, avatar_path: Optional[str] = None, banner_path: Optional[str] = None, description: Optional[str] = None) -> bool:
    """
    Uploads Banner (nth 0) and Avatar (nth 1) on editing/profile, fills description (<= 950 chars),
    and clicks Publish, verifying transition to aria-disabled == 'true'.
    """
    edit_url = f"https://studio.youtube.com/channel/{channel_id}/editing/profile"
    print(f"[Branding] Navigating to {edit_url}...", flush=True)
    await page.goto(edit_url, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(6.0)
    await dismiss_studio_overlays(page)
    
    file_inputs = page.locator("input[type='file']")
    
    # 1. Upload Banner (nth 0: resolution requirement 2048x1152+)
    if banner_path and os.path.isfile(banner_path):
        print(f"[Branding] Uploading Banner: {banner_path}", flush=True)
        await file_inputs.nth(0).set_input_files(banner_path)
        await asyncio.sleep(2.0)
        await click_visible_done_button(page)
        await asyncio.sleep(2.0)
        
    # 2. Upload Avatar (nth 1: 98x98+ recommended 1024x1024)
    if avatar_path and os.path.isfile(avatar_path):
        print(f"[Branding] Uploading Avatar: {avatar_path}", flush=True)
        await file_inputs.nth(1).set_input_files(avatar_path)
        await asyncio.sleep(2.0)
        await click_visible_done_button(page)
        await asyncio.sleep(2.0)
        
    # 3. Fill Description
    if description:
        desc_clean = description.strip()[:950]
        textboxes = page.locator("#textbox[contenteditable='true'], textarea#description-textarea")
        for i in range(await textboxes.count()):
            tb = textboxes.nth(i)
            if await tb.is_visible():
                await fill_textbox(page, tb, desc_clean)
                print("[Branding] Channel description updated.", flush=True)
                break
                
    await asyncio.sleep(2.0)
    
    # 4. Publish
    pub_btn = page.locator("ytcp-button#publish-button, button:has-text('Xuất bản'), button:has-text('Publish')").first
    if await pub_btn.count() > 0 and await pub_btn.get_attribute("aria-disabled") != "true":
        print("[Branding] Clicking Publish...", flush=True)
        await pub_btn.click()
        for _ in range(15):
            await asyncio.sleep(1.0)
            if await pub_btn.get_attribute("aria-disabled") == "true":
                print("[Branding] Published successfully!", flush=True)
                return True
    return False
