#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core/seo_manager.py
===================
YouTube Studio Channel-Level SEO and Upload Defaults configuration.
Applies US residency, high-CTR channel keywords, NOT_MADE_FOR_KIDS rating,
unlisted/public default visibility, 22 competitor tags, and English (US) language settings.
"""
import asyncio
import re
import sys
from typing import Dict, List, Optional
from playwright.async_api import Page
from .cdp_helper import dismiss_studio_overlays, select_dropdown_option

sys.stdout.reconfigure(encoding="utf-8")

DEFAULT_CHANNEL_KEYWORDS = (
    "true crime documentary, true crime, forensic files, forensic files 2026, "
    "2 hour true crime documentary, full episode true crime, cold case documentary, "
    "crime documentary, real crime stories, detective investigation, unsolved mysteries, "
    "homicide investigation, forensic investigation, crime scene investigation, "
    "true crime marathon, cold case detective tv"
)

DEFAULT_UPLOAD_TAGS = (
    "Forensic Files, Forensic Files full episodes, Forensic Files 2026, "
    "Forensic Files true crime, Forensic Files documentary, true crime, "
    "true crime documentary, forensic investigation, forensic evidence, "
    "criminal investigation, murder investigation, real murder cases, cold cases, "
    "criminal forensics, true crime stories, famous murder cases, forensic detective, "
    "investigation documentary, true crime series, medical investigation, "
    "crime TV shows, Forensic Files episodes"
)


async def configure_channel_seo(
    page: Page,
    channel_id: str,
    keywords: str = DEFAULT_CHANNEL_KEYWORDS,
    default_tags: str = DEFAULT_UPLOAD_TAGS,
    default_visibility: str = "Unlisted",
    country_en: str = "United States",
    country_vi: str = "Hoa Kỳ",
) -> bool:
    """Configures settings modal on YouTube Studio."""
    studio_url = f"https://studio.youtube.com/channel/{channel_id}" if channel_id else "https://studio.youtube.com"
    await page.goto(studio_url, wait_until="domcontentloaded", timeout=60000)
    await asyncio.sleep(5.0)
    await dismiss_studio_overlays(page)

    settings_btn = page.locator("#settings-item, tp-yt-paper-icon-item#settings-item").first
    await settings_btn.click()
    await asyncio.sleep(2.5)

    dlg = page.locator("ytcp-channel-settings-dialog")

    # 1. Channel -> Basic info -> Country + Keywords
    await dlg.get_by_text(re.compile(r"^Channel$|^Kênh$", re.I)).first.click()
    await asyncio.sleep(1.5)
    basic_tab = dlg.locator("tp-yt-paper-tab").filter(has_text=re.compile(r"Basic info|Thông tin cơ bản", re.I)).first
    if await basic_tab.is_visible():
        await basic_tab.click()
        await asyncio.sleep(1.0)

    triggers = dlg.locator("ytcp-select #trigger")
    for i in range(await triggers.count()):
        tr = triggers.nth(i)
        if await tr.is_visible():
            await select_dropdown_option(page, tr, [country_en, country_vi])
            break

    kw_inputs = dlg.locator("input#text-input")
    for i in range(await kw_inputs.count()):
        inp = kw_inputs.nth(i)
        if await inp.is_visible():
            await inp.click()
            await inp.fill(keywords)
            await inp.press("Enter")
            await asyncio.sleep(1.0)
            break

    # 2. Channel -> Advanced settings -> NOT_MADE_FOR_KIDS
    adv_tab = dlg.locator("tp-yt-paper-tab").filter(has_text=re.compile(r"Advanced settings|Cài đặt nâng cao", re.I)).first
    await adv_tab.click()
    await asyncio.sleep(1.5)
    not_kids = dlg.locator('tp-yt-paper-radio-button[name="NOT_MADE_FOR_KIDS"]').first
    if await not_kids.is_visible():
        await not_kids.click()
        await asyncio.sleep(1.0)

    # 3. Upload defaults -> Basic info -> Visibility + Tags
    await dlg.get_by_text(re.compile(r"Upload defaults|Chế độ mặc định cho video tải lên", re.I)).first.click()
    await asyncio.sleep(1.5)
    basic_tab2 = dlg.locator("tp-yt-paper-tab").filter(has_text=re.compile(r"Basic info|Thông tin cơ bản", re.I)).first
    if await basic_tab2.is_visible():
        await basic_tab2.click()
        await asyncio.sleep(1.0)

    vis_candidates = [default_visibility]
    if default_visibility.lower() == "unlisted":
        vis_candidates.append("Không công khai")
    elif default_visibility.lower() == "public":
        vis_candidates.append("Công khai")

    vis_triggers = dlg.locator("ytcp-select #trigger")
    for i in range(await vis_triggers.count()):
        tr = vis_triggers.nth(i)
        if await tr.is_visible():
            await select_dropdown_option(page, tr, vis_candidates)
            break

    tag_inputs = dlg.locator("input#text-input")
    for i in range(await tag_inputs.count()):
        inp = tag_inputs.nth(i)
        if await inp.is_visible():
            await inp.scroll_into_view_if_needed()
            await inp.click()
            await inp.fill(default_tags)
            await inp.press("Enter")
            await asyncio.sleep(1.0)
            break

    # 4. Upload defaults -> Advanced settings -> English (United States)
    adv_tab2 = dlg.locator("tp-yt-paper-tab").filter(has_text=re.compile(r"Advanced settings|Cài đặt nâng cao", re.I)).first
    await adv_tab2.click()
    await asyncio.sleep(1.5)

    adv_selects = dlg.locator("ytcp-select")
    for i in range(await adv_selects.count()):
        sel = adv_selects.nth(i)
        if await sel.is_visible():
            txt = (await sel.inner_text()).strip().lower()
            if any(k in txt for k in ("language", "ngôn ngữ", "english", "tiếng anh")):
                await select_dropdown_option(
                    page,
                    sel.locator("#trigger").first,
                    ["English (United States)", "Tiếng Anh (Hoa Kỳ)"],
                )

    # 5. Save Changes
    save_btns = dlg.locator("ytcp-button#save, ytcp-button#save-button, ytcp-button:has-text('Save'), ytcp-button:has-text('Lưu')")
    for i in range(await save_btns.count()):
        sb = save_btns.nth(i)
        if await sb.is_visible():
            if await sb.get_attribute("aria-disabled") != "true":
                await sb.click()
                await asyncio.sleep(4.0)
            return True
    return False
