import asyncio
from playwright.async_api import async_playwright

async def inspect():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp("http://127.0.0.1:64405")
        page = browser.contexts[0].pages[0]
        
        # Check the dialog content
        dialog = page.locator("ytd-channel-creation-dialog-renderer")
        if await dialog.count() > 0:
            print("Found ytd-channel-creation-dialog-renderer")
            inputs = dialog.locator("input")
            print("Inputs in dialog:", await inputs.count())
            for i in range(await inputs.count()):
                inp = inputs.nth(i)
                vis = await inp.is_visible()
                val = await inp.input_value() if vis else "N/A"
                print(f"Dialog Input {i}: visible={vis}, val='{val}'")
                
            btns = dialog.locator("button, ytd-button-renderer")
            for i in range(await btns.count()):
                b = btns.nth(i)
                if await b.is_visible():
                    print(f"Dialog Button {i}: '{(await b.inner_text()).strip()}'")

asyncio.run(inspect())
