#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core/cdp_helper.py
==================
Playwright CDP session utilities and raw Chrome DevTools Protocol helpers.
Enables transferring multi-GB video files (>50MB to 10+ GB) bypassing Playwright websocket limits,
robust text entry, and automatic dismissal of modal dialog overlays.
"""
import asyncio
import re
import sys
from typing import List, Optional, Tuple
from playwright.async_api import BrowserContext, Page

sys.stdout.reconfigure(encoding="utf-8")


async def get_safe_page(context: BrowserContext) -> Page:
    """Finds an existing YouTube Studio page or creates a new page without touching user tabs."""
    for pg in context.pages:
        if "studio.youtube.com" in pg.url:
            return pg
    for pg in context.pages:
        if all(x not in pg.url for x in ("suno.com", "mail.google.com", "downloads")):
            return pg
    return await context.new_page()


def find_file_inputs(node: dict, results: list):
    """Recursively search DOM tree and Shadow DOM for input[type='file']."""
    if node.get("nodeName") == "INPUT":
        attrs = node.get("attributes", [])
        attr_dict = {attrs[i]: attrs[i + 1] for i in range(0, len(attrs), 2)}
        if attr_dict.get("type") == "file":
            results.append((node["nodeId"], attr_dict))
    for child in node.get("children", []):
        find_file_inputs(child, results)
    for sr in node.get("shadowRoots", []):
        find_file_inputs(sr, results)


async def attach_large_file_via_cdp(context: BrowserContext, page: Page, file_path: str, is_image: bool = False) -> bool:
    """
    Attaches files of arbitrary size (50MB to 10+ GB) via raw CDP session DOM.setFileInputFiles.
    Completely avoids Playwright's 'Cannot transfer files larger than 50Mb' limitation.
    """
    cdp = await context.new_cdp_session(page)
    await cdp.send("DOM.enable")
    doc = await cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
    inputs = []
    find_file_inputs(doc["root"], inputs)
    if not inputs:
        raise RuntimeError("No input[type='file'] found in DOM")

    target_node_id = None
    if is_image:
        for nid, attrs in inputs:
            if "image" in attrs.get("accept", ""):
                target_node_id = nid
                break
    if target_node_id is None:
        target_node_id = inputs[0][0]

    await cdp.send("DOM.setFileInputFiles", {"files": [file_path], "nodeId": target_node_id})
    return True


async def fill_textbox(page: Page, locator, text: str):
    """Fills contenteditable or standard textbox with full keyboard event dispatch."""
    await locator.wait_for(state="visible", timeout=25000)
    await locator.scroll_into_view_if_needed()
    await locator.click()
    await page.wait_for_timeout(300)
    await page.keyboard.press("Control+A")
    await page.keyboard.press("Backspace")
    await page.wait_for_timeout(200)
    await page.keyboard.insert_text(text)
    await page.wait_for_timeout(300)
    await locator.evaluate("""el => {
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
    }""")
    await page.wait_for_timeout(300)


async def dismiss_studio_overlays(page: Page, timeout_seconds: float = 10.0):
    """Automatically dismisses any YouTube Studio notification or feature popups."""
    dismiss_patterns = re.compile(r"Đã hiểu|Got it|Tiếp tục|Continue|Close|Đóng", re.I)
    btns = page.locator("tp-yt-paper-dialog button, ytcp-dialog button, button").filter(has_text=dismiss_patterns)
    count = await btns.count()
    for i in range(count):
        btn = btns.nth(i)
        if await btn.is_visible():
            try:
                print(f"[CDP] Dismissing overlay popup: {(await btn.inner_text()).strip()}", flush=True)
                await btn.click()
                await asyncio.sleep(1.0)
            except Exception:
                pass


async def select_dropdown_option(page: Page, trigger_locator, candidates: List[str]) -> bool:
    """Selects an item from a ytcp-select dropdown list matching any candidate text."""
    await trigger_locator.click()
    await asyncio.sleep(1.2)
    items = page.locator("tp-yt-paper-item")
    count = await items.count()
    for target in candidates:
        for i in range(count):
            item = items.nth(i)
            if await item.is_visible():
                txt = (await item.inner_text()).strip()
                if txt.lower() == target.lower():
                    await item.scroll_into_view_if_needed()
                    await item.click()
                    await asyncio.sleep(0.8)
                    return True
    for target in candidates:
        for i in range(count):
            item = items.nth(i)
            if await item.is_visible():
                txt = (await item.inner_text()).strip()
                if target.lower() in txt.lower():
                    await item.scroll_into_view_if_needed()
                    await item.click()
                    await asyncio.sleep(0.8)
                    return True
    await page.keyboard.press("Escape")
    await asyncio.sleep(0.5)
    return False
