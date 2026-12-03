import asyncio
from playwright.async_api import async_playwright

async def dismiss_and_reload():
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp('http://127.0.0.1:64405')
        ctx = b.contexts[0]
        page = ctx.pages[0]

        btn = page.locator('button:has-text("Đã hiểu"), ytcp-button:has-text("Đã hiểu"), button:has-text("Got it")')
        for i in range(await btn.count()):
            b_el = btn.nth(i)
            if await b_el.is_visible():
                print('Clicking dismiss button:', await b_el.inner_text())
                await b_el.click()
                await asyncio.sleep(2)
                break

        print('Reloading page...')
        await page.goto('https://studio.youtube.com/channel/UCDsIAUUUvQ2nkcahvFoyxAQ/videos/upload', wait_until='networkidle')
        await asyncio.sleep(3)
        print('Reloaded. Page URL:', page.url)

asyncio.run(dismiss_and_reload())
