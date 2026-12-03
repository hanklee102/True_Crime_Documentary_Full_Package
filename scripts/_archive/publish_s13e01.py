import asyncio
from playwright.async_api import async_playwright

async def run():
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp('http://127.0.0.1:63139')
        ctx = browser.contexts[0]
        page = None
        for pg in ctx.pages:
            if 'studio.youtube.com' in pg.url:
                page = pg
                break
        if not page:
            print('Studio page not found')
            return

        print('Initial URL:', page.url)
        if 'hs03GG3gtY8/edit' not in page.url:
            await page.goto('https://studio.youtube.com/video/hs03GG3gtY8/edit', wait_until='networkidle')
            await asyncio.sleep(2)

        # Look for visibility trigger
        vis_container = page.locator('ytcp-video-metadata-visibility')
        if await vis_container.count() > 0:
            print('Found ytcp-video-metadata-visibility')
            text = await vis_container.inner_text()
            print('Visibility inner text:', text.replace('\n', ' | '))
            
            # Click trigger
            trigger = vis_container.locator('#trigger, #select-button, [role="button"]').first
            print('Clicking visibility trigger...')
            await trigger.click()
            await asyncio.sleep(1.5)
            
            # Look for PUBLIC radio button
            pub_radio = page.locator('tp-yt-paper-radio-button[name="PUBLIC"], ytcp-paper-radio-button[name="PUBLIC"]').first
            if await pub_radio.count() == 0:
                pub_radio = page.locator('tp-yt-paper-radio-button:has-text("Công khai"), tp-yt-paper-radio-button:has-text("Public")').first
            
            print('Public radio found count:', await pub_radio.count())
            if await pub_radio.count() > 0:
                await pub_radio.click()
                print('Clicked PUBLIC radio button')
                await asyncio.sleep(1)
            
            # Click Save/Done button inside visibility dialog
            dialog_done = page.locator('ytcp-video-metadata-visibility-dialog #done-button, ytcp-video-metadata-visibility-dialog #save-button, ytcp-video-visibility-select #done-button, ytcp-button:has-text("Xong"), ytcp-button:has-text("Done")')
            done_clicked = False
            for i in range(await dialog_done.count()):
                btn = dialog_done.nth(i)
                if await btn.is_visible():
                    print(f'Clicking dialog done button: {await btn.inner_text()}')
                    await btn.click()
                    done_clicked = True
                    await asyncio.sleep(1.5)
                    break
            if not done_clicked:
                print('Dialog done button not found or not visible')
        else:
            print('ytcp-video-metadata-visibility not found!')

        # Now check top-level save button: ytcp-button#save
        save_btn = page.locator('ytcp-entity-page[aria-hidden="false"] ytcp-button#save, ytcp-button#save, #save-button:has-text("Lưu"), #save-button:has-text("Save")')
        print(f'Found {await save_btn.count()} save buttons')
        for i in range(await save_btn.count()):
            btn = save_btn.nth(i)
            if await btn.is_visible():
                dis = await btn.get_attribute('aria-disabled')
                txt = await btn.inner_text()
                print(f'Save button {i}: text="{txt}", aria-disabled={dis}')
                if dis != 'true':
                    print(f'Clicking save button {i}...')
                    await btn.click()
                    print('Clicked save button!')
                    await asyncio.sleep(3)
                    break

        await asyncio.sleep(3)
        # Take confirmation screenshot
        shot_path = 'D:/True_Crime_Documentary_Full_Package/episodes/S13E01/thanh_pham_kiem_dinh/edit_page_after_publish.png'
        await page.screenshot(path=shot_path)
        print(f'Saved {shot_path}')

asyncio.run(run())
