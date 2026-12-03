import asyncio
import json
import shutil
from pathlib import Path
from playwright.async_api import async_playwright

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
EP = "S13E03"
VID = "exNuaz-TjME"
NEW_TITLE = "Forensic Files 2026 💀 He Flew 1,500 Miles in Disguise to Ambush His Father — One Hair 🆘 True Crime Documentary"
NEW_THUMB = PKG_ROOT / "episodes" / EP / "thanh_pham_kiem_dinh" / "s13e03_hook_upgraded_2line.jpg"
DST_THUMB_1 = PKG_ROOT / "episodes" / EP / "thanh_pham_kiem_dinh" / "s13e03_youtube_thumbnail_1280x720.jpg"
DST_THUMB_2 = PKG_ROOT / "episodes" / EP / "ho_so_tai_lieu" / "s13e03_youtube_thumbnail_1280x720.jpg"
PKG_JSON = PKG_ROOT / "episodes" / EP / "ho_so_tai_lieu" / "youtube_packaging.json"

# 1. Sync local thumbnail files
if NEW_THUMB.is_file():
    shutil.copy2(NEW_THUMB, DST_THUMB_1)
    shutil.copy2(NEW_THUMB, DST_THUMB_2)
    print("Synced local thumbnails to S13E03 folders")

# 2. Sync youtube_packaging.json
if PKG_JSON.is_file():
    data = json.loads(PKG_JSON.read_text(encoding="utf-8"))
    data["title"] = NEW_TITLE
    data["thumbnail_hook"] = "1,500-MILE ALIBI"
    PKG_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Updated youtube_packaging.json")

async def update_studio():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405", timeout=30000)
        context = browser.contexts[0]
        # find studio page
        page = None
        for pg in context.pages:
            if "studio.youtube.com" in pg.url:
                page = pg
                break
        if not page:
            page = context.pages[0]

        edit_url = f"https://studio.youtube.com/video/{VID}/edit"
        print(f"Navigating to {edit_url}...")
        await page.goto(edit_url, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(3000)

        # Update Title
        title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await title_box.wait_for(state="visible", timeout=25000)
        await title_box.click()
        await page.wait_for_timeout(300)
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        await page.wait_for_timeout(300)
        await page.keyboard.insert_text(NEW_TITLE)
        print("Updated Title textbox")
        await page.wait_for_timeout(1000)

        # Update Thumbnail
        file_input = page.locator("ytcp-video-thumbnail-editor input#file-loader, input#file-loader[type='file'], input[type='file']").first
        if await file_input.count() > 0:
            print("Setting thumbnail file via input...")
            await file_input.set_input_files(str(DST_THUMB_1))
        else:
            # check options button on thumbnail
            opts = page.locator("ytcp-thumbnails-compact-editor-uploader ytcp-icon-button#options-menu, ytcp-thumbnail-uploader ytcp-icon-button#options-menu").first
            if await opts.count() > 0:
                await opts.click()
                await page.wait_for_timeout(500)
                change_item = page.locator("tp-yt-paper-item:has-text('Thay đổi'), tp-yt-paper-item:has-text('Change')").first
                await change_item.click()
                await page.wait_for_timeout(1000)
                await file_input.set_input_files(str(DST_THUMB_1))
        print("Attached new upgraded thumbnail")
        await page.wait_for_timeout(2500)

        # Click Save
        save_btn = page.locator("ytcp-entity-page[aria-hidden='false'] ytcp-button#save, ytcp-button#save, #save-button").first
        await save_btn.wait_for(state="visible", timeout=15000)
        dis = await save_btn.get_attribute("aria-disabled")
        print(f"Save button aria-disabled before click: {dis}")
        if dis != "true":
            await save_btn.click()
            print("Clicked Save button!")
            await page.wait_for_timeout(4000)

        # Take confirmation screenshot on edit page
        shot_edit = str(PKG_ROOT / "episodes" / EP / "thanh_pham_kiem_dinh" / "s13e03_edit_saved_confirmation.png")
        await page.screenshot(path=shot_edit)
        print("Saved edit screenshot:", shot_edit)

        # Navigate to videos list and capture proof
        await page.goto("https://studio.youtube.com/channel/UCDsIAUUUvQ2nkcahvFoyxAQ/videos/upload", wait_until="networkidle", timeout=45000)
        await page.wait_for_timeout(3000)
        shot_list = str(PKG_ROOT / "episodes" / EP / "thanh_pham_kiem_dinh" / "videos_list_s13e03_hook_upgraded_verified.png")
        await page.screenshot(path=shot_list)
        print("Saved videos list screenshot:", shot_list)

        rows = page.locator("ytcp-video-row")
        print(f"Videos list row count: {await rows.count()}")
        for i in range(min(3, await rows.count())):
            r = rows.nth(i)
            t = await r.locator("#video-title").inner_text()
            print(f"Row {i}: {t}")

asyncio.run(update_studio())
