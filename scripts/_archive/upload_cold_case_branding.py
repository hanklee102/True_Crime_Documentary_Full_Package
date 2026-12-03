import asyncio
import os
from playwright.async_api import async_playwright

CHANNEL_ID = "UCPWM6mzTAExYC3TF7U6_jYg"
AVATAR_PATH = r"D:\True_Crime_Documentary_Full_Package\channel_branding_cold_case\avatar_cold_case_detective_tv.png"
BANNER_PATH = r"D:\True_Crime_Documentary_Full_Package\channel_branding_cold_case\banner_cold_case_detective_tv.png"
DESCRIPTION = (
    "Cold Case Detective TV brings you full-length 2-hour investigative true crime documentary marathons. "
    "Explore unsolved homicides, cold case files, and criminal mysteries cracked through cutting-edge forensic "
    "science, DNA technology, and dedicated detective work. Subscribe for 24/7 documentary marathons and "
    "deep forensic investigations."
)

async def click_visible_done(page, label=""):
    print(f"Waiting for {label} crop modal Done/Xong button...")
    for _ in range(15):
        await asyncio.sleep(1.0)
        done_btns = page.locator("ytcp-button#done-button, #done-button, button:has-text('Xong'), button:has-text('Done')")
        for i in range(await done_btns.count()):
            btn = done_btns.nth(i)
            if await btn.is_visible():
                print(f"Found visible Done button ({label}): {await btn.inner_text()}")
                await btn.click()
                await asyncio.sleep(3.0)
                return True
    print(f"Warning: No visible Done button found for {label}")
    return False

async def upload_and_publish():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        page = browser.contexts[0].pages[0]
        await page.bring_to_front()
        
        edit_url = f"https://studio.youtube.com/channel/{CHANNEL_ID}/editing/profile"
        print(f"Navigating to {edit_url}...")
        await page.goto(edit_url, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(6.0)
        
        # 1. Dismiss any popup/welcome modal
        welcome_btns = page.locator("button:has-text('Tiếp tục'), button:has-text('Continue'), button:has-text('Đã hiểu'), button:has-text('Got it')")
        for i in range(await welcome_btns.count()):
            wb = welcome_btns.nth(i)
            if await wb.is_visible():
                print(f"Dismissing modal button: {await wb.inner_text()}")
                await wb.click()
                await asyncio.sleep(2.0)
                
        file_inputs = page.locator("input[type='file']")
        print("File inputs count:", await file_inputs.count())
        
        # 2. Upload Banner (nth 0)
        print("Uploading Banner:", BANNER_PATH)
        await file_inputs.nth(0).set_input_files(BANNER_PATH)
        await asyncio.sleep(2.0)
        await click_visible_done(page, "Banner")
        await asyncio.sleep(2.0)
        
        # 3. Upload Avatar (nth 1)
        print("Uploading Avatar:", AVATAR_PATH)
        await file_inputs.nth(1).set_input_files(AVATAR_PATH)
        await asyncio.sleep(2.0)
        await click_visible_done(page, "Avatar")
        await asyncio.sleep(2.0)
        
        # 4. Fill Description
        print("Filling Channel Description...")
        textboxes = page.locator("#textbox[contenteditable='true'], textarea#description-textarea")
        filled = False
        for i in range(await textboxes.count()):
            tb = textboxes.nth(i)
            if await tb.is_visible():
                await tb.click()
                await tb.fill(DESCRIPTION)
                print(f"Filled textbox {i}")
                filled = True
                break
        if not filled:
            print("Trying generic textboxes...")
            tb = page.locator("[contenteditable='true']").last
            if await tb.is_visible():
                await tb.click()
                await tb.fill(DESCRIPTION)
                print("Filled last contenteditable")
                
        await asyncio.sleep(2.0)
        
        # 5. Click Publish / Xuất bản
        pub_btn = page.locator("ytcp-button#publish-button, button:has-text('Xuất bản'), button:has-text('Publish')").first
        print("Publish button visible:", await pub_btn.is_visible())
        print("Publish button aria-disabled:", await pub_btn.get_attribute("aria-disabled"))
        
        if await pub_btn.get_attribute("aria-disabled") != "true":
            print("Clicking Publish...")
            await pub_btn.click()
            for _ in range(15):
                await asyncio.sleep(1.0)
                if await pub_btn.get_attribute("aria-disabled") == "true":
                    print("Publish completed! (aria-disabled == true)")
                    break
        else:
            print("Publish button was already disabled or not ready.")
            
        await asyncio.sleep(3.0)
        print("Branding update finished successfully!")

asyncio.run(upload_and_publish())
