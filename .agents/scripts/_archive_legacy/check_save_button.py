import asyncio
from playwright.async_api import async_playwright

async def inspect():
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        ctx = b.contexts[0]
        page = ctx.pages[0]
        if "exNuaz-TjME/edit" not in page.url:
            await page.goto("https://studio.youtube.com/video/exNuaz-TjME/edit", wait_until="networkidle")
            await asyncio.sleep(2)

        # Check all save buttons
        btns = page.locator("#save, ytcp-button#save, #save-button")
        print(f"Save buttons count: {await btns.count()}")
        for i in range(await btns.count()):
            btn = btns.nth(i)
            tag = await btn.evaluate("el => el.tagName")
            txt = await btn.inner_text()
            dis = await btn.get_attribute("aria-disabled")
            vis = await btn.is_visible()
            print(f"Btn {i}: tag={tag}, text='{txt}', aria-disabled={dis}, visible={vis}")

        # Check title box
        tb = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox")
        print("Title box text:", await tb.inner_text())

asyncio.run(inspect())
