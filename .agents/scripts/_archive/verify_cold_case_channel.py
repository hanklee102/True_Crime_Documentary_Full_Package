import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

CHANNEL_ID = "UCPWM6mzTAExYC3TF7U6_jYg"
PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
OUT_DIR = PKG_ROOT / "channel_branding_cold_case"

async def verify_and_capture():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        page = browser.contexts[0].pages[0]
        await page.bring_to_front()
        
        # 1. Public Channel page
        pub_url = f"https://www.youtube.com/channel/{CHANNEL_ID}"
        print(f"Navigating to public channel: {pub_url}...")
        await page.goto(pub_url, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(4.0)
        
        pub_shot = OUT_DIR / "cold_case_public_channel_proof.png"
        await page.screenshot(path=str(pub_shot), full_page=False)
        print(f"Captured public channel screenshot: {pub_shot}")
        
        # 2. Studio customization page
        studio_url = f"https://studio.youtube.com/channel/{CHANNEL_ID}/editing/profile"
        print(f"Navigating to studio profile: {studio_url}...")
        await page.goto(studio_url, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(4.0)
        
        studio_shot = OUT_DIR / "cold_case_studio_profile_proof.png"
        await page.screenshot(path=str(studio_shot), full_page=False)
        print(f"Captured studio profile screenshot: {studio_shot}")

asyncio.run(verify_and_capture())
