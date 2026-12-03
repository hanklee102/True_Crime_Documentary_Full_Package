import asyncio
import json
import shutil
from pathlib import Path
from playwright.async_api import async_playwright

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
VID = "exNuaz-TjME"
NEW_TITLE = "Forensic Files 2026 💀 He Flew 1,500 Miles to Kill His Father — One Hair 🆘 True Crime Documentary"
NEW_THUMB = str(PKG_ROOT / "episodes" / "S13E03" / "thanh_pham_kiem_dinh" / "s13e03_hook_upgraded_2line.jpg")

# Sync local files
dst1 = PKG_ROOT / "episodes" / "S13E03" / "thanh_pham_kiem_dinh" / "s13e03_youtube_thumbnail_1280x720.jpg"
dst2 = PKG_ROOT / "episodes" / "S13E03" / "ho_so_tai_lieu" / "s13e03_youtube_thumbnail_1280x720.jpg"
shutil.copy2(NEW_THUMB, dst1)
shutil.copy2(NEW_THUMB, dst2)
print("Synced local thumbnail copies")

pkg_json = PKG_ROOT / "episodes" / "S13E03" / "ho_so_tai_lieu" / "youtube_packaging.json"
if pkg_json.is_file():
    d = json.loads(pkg_json.read_text(encoding="utf-8"))
    d["title"] = NEW_TITLE
    d["thumbnail_hook"] = "1,500-MILE ALIBI"
    pkg_json.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    print("Updated youtube_packaging.json")

async def update_all():
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp("http://127.0.0.1:64405", timeout=30000)
        page = b.contexts[0].pages[0]

        if f"{VID}/edit" not in page.url:
            await page.goto(f"https://studio.youtube.com/video/{VID}/edit", wait_until="networkidle", timeout=45000)
            await page.wait_for_timeout(2500)

        # 1. Title
        title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await title_box.scroll_into_view_if_needed()
        await title_box.click()
        await page.wait_for_timeout(200)
        await page.keyboard.press("Control+A")
        await page.wait_for_timeout(200)
        await page.keyboard.press("Backspace")
        await page.wait_for_timeout(200)
        await page.keyboard.insert_text(NEW_TITLE)
        await page.wait_for_timeout(1000)
        print("Updated Title in DOM")

        # 2. Thumbnail
        thumb_card = page.locator("button#preview-button, ytcp-thumbnail-editor").first
        if await thumb_card.count() > 0:
            await thumb_card.hover()
            await page.wait_for_timeout(500)

        opts_btn = page.locator("ytcp-thumbnails-compact-editor-uploader [aria-label='Tùy chọn'], ytcp-thumbnail-uploader [aria-label='Tùy chọn']").first
        if await opts_btn.count() > 0 and await opts_btn.is_visible():
            async with page.expect_file_chooser() as fc_info:
                await opts_btn.click(force=True)
                await page.wait_for_timeout(500)
                change_item = page.locator("tp-yt-paper-item:has-text('Thay đổi'), tp-yt-paper-item:has-text('Change')").first
                await change_item.click()
            fc = await fc_info.value
            await fc.set_files(NEW_THUMB)
            print("Thumbnail set via file chooser")
        else:
            file_input = page.locator("ytcp-video-thumbnail-editor input#file-loader, input#file-loader[type='file'], input[type='file']").first
            await file_input.set_input_files(NEW_THUMB)
            print("Thumbnail set via direct file input")

        await page.wait_for_timeout(3000)

        # 3. Check Save button
        save_btn = page.locator("ytcp-entity-page[aria-hidden='false'] ytcp-button#save, ytcp-button#save").first
        dis = await save_btn.get_attribute("aria-disabled")
        print(f"Save button aria-disabled: {dis}")
        if dis != "true":
            print("Clicking Save button...")
            await save_btn.click()
            # Wait for save completion (aria-disabled becomes true)
            for _ in range(15):
                await page.wait_for_timeout(1000)
                d_check = await save_btn.get_attribute("aria-disabled")
                if d_check == "true":
                    print("Changes successfully saved to YouTube!")
                    break

        await page.wait_for_timeout(2000)
        # Screenshot of edit page
        shot_edit = str(PKG_ROOT / "episodes" / "S13E03" / "thanh_pham_kiem_dinh" / "s13e03_edit_page_saved_final.png")
        await page.screenshot(path=shot_edit)
        print("Saved edit screenshot:", shot_edit)

        # 4. Check on Videos list page
        await page.goto("https://studio.youtube.com/channel/UCDsIAUUUvQ2nkcahvFoyxAQ/videos/upload", wait_until="networkidle", timeout=45000)
        await page.wait_for_timeout(3000)
        shot_list = str(PKG_ROOT / "episodes" / "S13E03" / "thanh_pham_kiem_dinh" / "videos_list_s13e03_final_verified.png")
        await page.screenshot(path=shot_list)
        print("Saved list screenshot:", shot_list)

        rows = page.locator("ytcp-video-row")
        for i in range(min(3, await rows.count())):
            r = rows.nth(i)
            t = await r.locator("#video-title").inner_text()
            print(f"Video {i}: {t}")

asyncio.run(update_all())
