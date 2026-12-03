import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
VID = "exNuaz-TjME"
NEW_TITLE = "Forensic Files 2026 💀 He Flew 1,500 Miles in Disguise to Ambush His Father — One Hair 🆘 True Crime Documentary"
THUMB_PATH = str(PKG_ROOT / "episodes" / "S13E03" / "thanh_pham_kiem_dinh" / "s13e03_hook_upgraded_2line.jpg")

async def update_video():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405", timeout=30000)
        context = browser.contexts[0]
        page = context.pages[0]

        edit_url = f"https://studio.youtube.com/video/{VID}/edit"
        print(f"Navigating to {edit_url}...")
        await page.goto(edit_url, wait_until="networkidle", timeout=45000)
        await page.wait_for_timeout(2500)

        # 1. Update Title via evaluate + keyboard
        print("Updating Title...")
        await page.evaluate("""(text) => {
            const el = document.querySelector('ytcp-social-suggestions-textbox#title-textarea div#textbox');
            el.focus();
            el.innerText = text;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }""", NEW_TITLE)
        await page.wait_for_timeout(500)

        title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await title_box.click()
        await page.keyboard.press("End")
        await page.keyboard.press("Space")
        await page.keyboard.press("Backspace")
        await page.wait_for_timeout(1000)
        print("Title updated.")

        # 2. Update Thumbnail: Hover over thumbnail first, then click Tùy chọn with force=True
        print("Hovering over thumbnail card...")
        thumb_card = page.locator("button#preview-button, ytcp-thumbnail-editor").first
        if await thumb_card.count() > 0:
            await thumb_card.hover()
            await page.wait_for_timeout(1000)

        opts_btn = page.locator("ytcp-thumbnails-compact-editor-uploader [aria-label='Tùy chọn'], ytcp-thumbnail-uploader [aria-label='Tùy chọn']").first
        print("Clicking Tùy chọn with force=True...")
        async with page.expect_file_chooser() as fc_info:
            await opts_btn.click(force=True)
            await page.wait_for_timeout(1000)
            change_item = page.locator("tp-yt-paper-item:has-text('Thay đổi'), tp-yt-paper-item:has-text('Change')").first
            await change_item.click()

        file_chooser = await fc_info.value
        await file_chooser.set_files(THUMB_PATH)
        print("New thumbnail set via file chooser successfully!")
        await page.wait_for_timeout(4000)

        # 3. Check and click Save button
        save_btn = page.locator("ytcp-entity-page[aria-hidden='false'] ytcp-button#save, ytcp-button#save, #save-button:has-text('Lưu'), #save-button:has-text('Save')").first
        await save_btn.wait_for(state="visible", timeout=10000)
        dis = await save_btn.get_attribute("aria-disabled")
        print(f"Save button aria-disabled: {dis}")
        if dis != "true":
            print("Clicking Save button...")
            await save_btn.click()
            await page.wait_for_timeout(5000)
            print("Saved successfully!")
        else:
            # If still disabled, click inside description or another field to blur
            print("Trying to blur title to trigger form change...")
            desc = page.locator("#description-textarea div#textbox").first
            await desc.click()
            await page.wait_for_timeout(1000)
            dis2 = await save_btn.get_attribute("aria-disabled")
            print(f"Save button aria-disabled after blur: {dis2}")
            if dis2 != "true":
                await save_btn.click()
                await page.wait_for_timeout(5000)
                print("Saved after blur!")

        # Screenshot on edit page
        shot_edit = str(PKG_ROOT / "episodes" / "S13E03" / "thanh_pham_kiem_dinh" / "s13e03_edit_page_updated.png")
        await page.screenshot(path=shot_edit)
        print("Saved edit screenshot:", shot_edit)

        # 4. Check on Videos list page
        await page.goto("https://studio.youtube.com/channel/UCDsIAUUUvQ2nkcahvFoyxAQ/videos/upload", wait_until="networkidle", timeout=45000)
        await page.wait_for_timeout(3000)
        shot_list = str(PKG_ROOT / "episodes" / "S13E03" / "thanh_pham_kiem_dinh" / "videos_list_s13e03_updated_verified.png")
        await page.screenshot(path=shot_list)
        print("Saved list screenshot:", shot_list)

        rows = page.locator("ytcp-video-row")
        for i in range(min(3, await rows.count())):
            r = rows.nth(i)
            t = await r.locator("#video-title").inner_text()
            print(f"Video {i}: {t}")

asyncio.run(update_video())
