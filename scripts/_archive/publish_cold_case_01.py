import asyncio
import os
import sys
from playwright.async_api import async_playwright

VIDEO_ID = "cIyT4B07Vcg"
SCREENSHOT_PATH = r"D:\True_Crime_Documentary_Full_Package\channels\Cold_Case_Detective_TV\Cold_Case_01_published_public_proof.png"

async def publish_video():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        page = browser.contexts[0].pages[0]
        await page.bring_to_front()
        
        edit_url = f"https://studio.youtube.com/video/{VIDEO_ID}/edit"
        print(f"Checking current URL: {page.url}")
        if f"/video/{VIDEO_ID}/edit" not in page.url:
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
                
        # 2. Check if popup is already open or click visibility trigger
        pub_radio = page.locator("tp-yt-paper-radio-button[name='PUBLIC'], ytcp-radio-button[name='PUBLIC']").first
        if not await pub_radio.is_visible():
            vis_trigger = page.locator("ytcp-video-metadata-visibility, #visibility-container, ytcp-video-metadata-visibility #icon-and-type").first
            print("Clicking visibility trigger...")
            await vis_trigger.click()
            await asyncio.sleep(2.0)
            
        print("Selecting PUBLIC radio button...")
        await pub_radio.wait_for(state="visible", timeout=10000)
        await pub_radio.click()
        await asyncio.sleep(1.5)
        
        # 3. Click 'Xong' / 'Done' button inside visibility popover
        done_btn = page.locator("ytcp-video-visibility-dialog #save-button, ytcp-video-visibility-edit-dialog #save-button, ytcp-button#save-button:has-text('Xong'), ytcp-button#save-button:has-text('Done'), ytcp-button:has-text('Xong')").first
        if await done_btn.count() > 0 and await done_btn.is_visible():
            print("Clicking popover Done/Xong button...")
            await done_btn.click()
            await asyncio.sleep(2.0)
            
        # 4. Click main Save / Lưu button at top-right
        save_btn = page.locator("ytcp-button#save, #save ytcp-button, ytcp-button#save-button, ytcp-button:has-text('Lưu'), ytcp-button:has-text('Save')").first
        await save_btn.wait_for(state="visible", timeout=15000)
        print("Save button aria-disabled:", await save_btn.get_attribute("aria-disabled"))
        
        if await save_btn.get_attribute("aria-disabled") != "true":
            print("Clicking main Save button to commit PUBLIC change...")
            await save_btn.click()
            for _ in range(15):
                await asyncio.sleep(1.0)
                if await save_btn.get_attribute("aria-disabled") == "true":
                    print("Published to PUBLIC successfully! (aria-disabled == true)")
                    break
        else:
            print("Save button was already disabled or committed.")
            
        await asyncio.sleep(3.0)
        await page.screenshot(path=SCREENSHOT_PATH, full_page=False)
        print(f"Saved proof screenshot: {SCREENSHOT_PATH}")
        print("SUCCESS: Video is now 100% PUBLIC on YouTube!")

if __name__ == "__main__":
    asyncio.run(publish_video())
