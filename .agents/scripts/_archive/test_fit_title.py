import asyncio
from playwright.async_api import async_playwright

TITLE = "Forensic Files 2026 💀 He Flew 1,500 Miles to Kill His Father — One Hair 🆘 True Crime Documentary"

async def test_set_title():
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        page = b.contexts[0].pages[0]

        title_box = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await title_box.click()
        await page.wait_for_timeout(200)
        await page.keyboard.press("Control+A")
        await page.wait_for_timeout(200)
        await page.keyboard.press("Backspace")
        await page.wait_for_timeout(200)
        await page.keyboard.insert_text(TITLE)
        await page.wait_for_timeout(1000)

        # check char count label
        char_count = page.locator("ytcp-social-suggestions-textbox#title-textarea .char-counter, ytcp-social-suggestions-textbox#title-textarea #char-counter").first
        if await char_count.count() > 0:
            print("Char counter:", await char_count.inner_text())

        save_btn = page.locator("ytcp-button#save").first
        print("Save button aria-disabled:", await save_btn.get_attribute("aria-disabled"))

asyncio.run(test_set_title())
