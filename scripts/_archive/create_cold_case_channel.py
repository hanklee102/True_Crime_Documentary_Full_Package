import asyncio
import re
import sys
from playwright.async_api import async_playwright

async def create_channel():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        page = browser.contexts[0].pages[0]
        await page.bring_to_front()
        
        # Check if creation dialog is already visible
        dialog = page.locator("ytd-channel-creation-dialog-renderer")
        if await dialog.count() == 0 or not await dialog.first.is_visible():
            print("Navigating to account page...")
            await page.goto("https://www.youtube.com/account", wait_until="domcontentloaded")
            await asyncio.sleep(3.0)
            target = page.locator("a:has-text('Tạo kênh'), button:has-text('Tạo kênh')").first
            await target.click()
            await asyncio.sleep(3.0)
            
        dialog = page.locator("ytd-channel-creation-dialog-renderer")
        inputs = dialog.locator("input")
        print("Inputs in dialog:", await inputs.count())
        
        # Input 0: Name, Input 1: Handle
        name_input = inputs.nth(0)
        handle_input = inputs.nth(1)
        
        channel_name = "Cold Case Detective TV"
        fallback_name = "Cold Case Detective 2026 TV"
        handle = "ColdCaseDetectiveTV"
        
        print(f"Filling name: {channel_name}")
        await name_input.click()
        await name_input.fill("")
        await name_input.fill(channel_name)
        await asyncio.sleep(1.5)
        
        print(f"Filling handle: {handle}")
        await handle_input.click()
        await handle_input.fill("")
        await handle_input.fill(handle)
        await asyncio.sleep(2.5)
        
        # Look for create button
        create_btn = dialog.locator("button:has-text('Tạo kênh'), button:has-text('Create channel'), #create-channel-button button").first
        print("Create button visible:", await create_btn.is_visible())
        is_disabled = await create_btn.is_disabled()
        print("Create button disabled:", is_disabled)
        
        if is_disabled:
            print("Button disabled, trying fallback name...")
            await name_input.click()
            await name_input.fill(fallback_name)
            await asyncio.sleep(2.5)
            print("Create button disabled now:", await create_btn.is_disabled())
            
        print("Clicking Create channel button...")
        await create_btn.click()
        
        # Wait up to 15s for creation to process
        print("Waiting for creation...")
        for _ in range(15):
            await asyncio.sleep(1.0)
            if "youtube.com/account" not in page.url or await dialog.count() == 0 or not await dialog.first.is_visible():
                print("Dialog closed or page navigated. Current URL:", page.url)
                break
                
        await asyncio.sleep(5.0)
        print("Final URL:", page.url)
        print("Page title:", await page.title())

asyncio.run(create_channel())
