import asyncio
from playwright.async_api import async_playwright

async def check():
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        ctx = b.contexts[0]
        page = ctx.pages[0]

        # Check save button
        save_btn = page.locator("ytcp-button#save").first
        print("Initial Save button aria-disabled:", await save_btn.get_attribute("aria-disabled"))

        # Try typing a character into title using page.keyboard.type
        title = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox").first
        await title.click()
        await page.wait_for_timeout(300)
        await page.keyboard.press("End")
        await page.wait_for_timeout(200)
        await page.keyboard.type(" ")
        await page.wait_for_timeout(500)
        print("After typing space in title, aria-disabled:", await save_btn.get_attribute("aria-disabled"))

        # Try blurring title
        desc = page.locator("#description-textarea div#textbox").first
        await desc.click()
        await page.wait_for_timeout(500)
        print("After clicking desc (blur), aria-disabled:", await save_btn.get_attribute("aria-disabled"))

asyncio.run(check())
