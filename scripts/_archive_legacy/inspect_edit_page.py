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

        # Check thumbnail elements
        thumb_editor = page.locator("ytcp-thumbnails-compact-editor-uploader, ytcp-thumbnail-uploader")
        print("Thumb editor count:", await thumb_editor.count())

        # Check options button on the active thumbnail
        opts_btn = page.locator("ytcp-thumbnails-compact-editor-uploader ytcp-icon-button#options-menu, ytcp-thumbnail-uploader ytcp-icon-button#options-menu, ytcp-thumbnails-compact-editor-uploader button, ytcp-thumbnail-uploader button")
        print("Opts btn count:", await opts_btn.count())
        for i in range(await opts_btn.count()):
            b_i = opts_btn.nth(i)
            lbl = await b_i.get_attribute("aria-label")
            vis = await b_i.is_visible()
            print(f"Opt btn {i}: aria-label={lbl}, visible={vis}")

        # Check title
        tb = page.locator("ytcp-social-suggestions-textbox#title-textarea div#textbox")
        print("Title text:", await tb.inner_text())

asyncio.run(inspect())
