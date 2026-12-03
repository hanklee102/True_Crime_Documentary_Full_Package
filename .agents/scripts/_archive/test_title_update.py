import asyncio
from pathlib import Path
from playwright.async_api import async_playwright

NEW_TITLE = "Forensic Files 2026 💀 He Flew 1,500 Miles in Disguise to Ambush His Father — One Hair 🆘 True Crime Documentary"

async def test_title():
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        ctx = b.contexts[0]
        page = ctx.pages[0]
        if "exNuaz-TjME/edit" not in page.url:
            await page.goto("https://studio.youtube.com/video/exNuaz-TjME/edit", wait_until="networkidle")
            await asyncio.sleep(2)

        title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await title_box.scroll_into_view_if_needed()
        await title_box.click()
        await page.wait_for_timeout(300)
        await page.keyboard.press("Control+A")
        await page.wait_for_timeout(200)
        await page.keyboard.press("Backspace")
        await page.wait_for_timeout(200)
        await page.keyboard.insert_text(NEW_TITLE)
        await page.wait_for_timeout(1000)

        # Check title in box
        print("Title box now:", await title_box.inner_text())

        # Check save button
        save_btn = page.locator("ytcp-entity-page[aria-hidden='false'] ytcp-button#save, ytcp-button#save, #save-button").first
        dis = await save_btn.get_attribute("aria-disabled")
        print(f"Save button aria-disabled after typing title: {dis}")

asyncio.run(test_title())
