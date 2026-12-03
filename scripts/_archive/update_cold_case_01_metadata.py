import asyncio
import os
import sys
from playwright.async_api import async_playwright

VIDEO_ID = "cIyT4B07Vcg"
THUMB_PATH = r"D:\True_Crime_Documentary_Full_Package\channels\Cold_Case_Detective_TV\thumbnails\Cold_Case_01_S13E19_single_case_1280x720.jpg"
DESC_PATH = r"D:\True_Crime_Documentary_Full_Package\channels\Cold_Case_Detective_TV\metadata\Cold_Case_01_description_single_case.txt"
TITLE = "Forensic Files 2026 💀 9-Year-Old July 4th Mystery — 2 Tiny Seeds 🆘 True Crime Documentary"
SCREENSHOT_PATH = r"D:\True_Crime_Documentary_Full_Package\channels\Cold_Case_Detective_TV\Cold_Case_01_single_case_update_proof.png"

with open(DESC_PATH, "r", encoding="utf-8") as f:
    DESCRIPTION = f.read().strip()

async def fill_textbox(page, locator, text: str):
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

async def update_video():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        page = browser.contexts[0].pages[0]
        await page.bring_to_front()
        
        edit_url = f"https://studio.youtube.com/video/{VIDEO_ID}/edit"
        print(f"Navigating to {edit_url}...")
        await page.goto(edit_url, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(5.0)
        
        # 1. Dismiss any overlay popups
        dismiss_btns = page.locator("tp-yt-paper-dialog button:has-text('Đã hiểu'), tp-yt-paper-dialog button:has-text('Got it'), ytcp-dialog button:has-text('Đã hiểu'), ytcp-dialog button:has-text('Got it')")
        for i in range(await dismiss_btns.count()):
            d = dismiss_btns.nth(i)
            if await d.is_visible():
                print(f"Dismissing overlay: {await d.inner_text()}")
                await d.click()
                await asyncio.sleep(1.5)
                
        # 2. Update Title
        print(f"Updating Title to ({len(TITLE)} chars): {TITLE}")
        title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await fill_textbox(page, title_box, TITLE)
        await asyncio.sleep(1.5)
        
        # 3. Update Description
        print("Updating Description...")
        desc_box = page.locator("ytcp-social-suggestions-textbox#description-textarea div#textbox").first
        await fill_textbox(page, desc_box, DESCRIPTION)
        await asyncio.sleep(1.5)
        
        # 4. Update Thumbnail
        print(f"Updating Thumbnail to: {THUMB_PATH}")
        # Find thumbnail cards on edit page
        # Usually ytcp-thumbnails-compact-editor or ytcp-thumbnail-editor
        thumb_card = page.locator("ytcp-thumbnails-compact-editor ytcp-thumbnail-editor, ytcp-thumbnail-editor, ytcp-thumbnails-compact-editor-uploader").first
        if await thumb_card.count() > 0:
            await thumb_card.scroll_into_view_if_needed()
            await thumb_card.hover()
            await asyncio.sleep(1.0)
            
            # Click options 3-dots button
            options_btn = thumb_card.locator("button#options-button, ytcp-icon-button#options-button, [aria-label*='Tùy chọn'], [aria-label*='Options']").first
            if await options_btn.count() > 0 and await options_btn.is_visible():
                print("Clicking Options button on thumbnail card...")
                await options_btn.click(force=True)
                await asyncio.sleep(1.5)
                
                # Menu item "Thay đổi" or "Change"
                change_item = page.locator("tp-yt-paper-item:has-text('Thay đổi'), tp-yt-paper-item:has-text('Change'), ytcp-text-menu-item:has-text('Thay đổi'), ytcp-text-menu-item:has-text('Change')").first
                if await change_item.count() > 0 and await change_item.is_visible():
                    print("Clicking Change thumbnail item with file chooser...")
                    async with page.expect_file_chooser() as fc_info:
                        await change_item.click()
                    file_chooser = await fc_info.value
                    await file_chooser.set_files(THUMB_PATH)
                    print("Thumbnail file set via file chooser successfully!")
                    await asyncio.sleep(3.0)
            else:
                print("Options button not found, trying raw file input...")
                thumb_inp = page.locator("input[type='file']#file-loader, ytcp-thumbnails-compact-editor input[type='file']").first
                if await thumb_inp.count() > 0:
                    await thumb_inp.set_input_files(THUMB_PATH)
                    print("Set via raw file input.")
                    await asyncio.sleep(3.0)
        else:
            print("Thumbnail container not found directly.")
            
        # 5. Save Changes
        save_btn = page.locator("ytcp-button#save, #save ytcp-button, ytcp-button#save-button, ytcp-button:has-text('Lưu'), ytcp-button:has-text('Save')").first
        await save_btn.wait_for(state="visible", timeout=15000)
        print("Save button visible:", await save_btn.is_visible())
        print("Save button aria-disabled:", await save_btn.get_attribute("aria-disabled"))
        
        if await save_btn.get_attribute("aria-disabled") != "true":
            print("Clicking Save button...")
            await save_btn.click()
            for _ in range(15):
                await asyncio.sleep(1.0)
                if await save_btn.get_attribute("aria-disabled") == "true":
                    print("Saved successfully! (aria-disabled == true)")
                    break
        else:
            print("Save button was already disabled.")
            
        await asyncio.sleep(3.0)
        
        # 6. Take Screenshot Proof
        await page.screenshot(path=SCREENSHOT_PATH, full_page=False)
        print(f"Captured screenshot proof: {SCREENSHOT_PATH}")
        print("Update complete!")

asyncio.run(update_video())
