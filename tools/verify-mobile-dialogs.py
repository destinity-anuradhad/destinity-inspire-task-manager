"""Inspect real app dialogs without saving data. Requires Python Playwright.

Set TT_UI_USERNAME and TT_UI_PASSWORD. All non-authentication application writes
are blocked after sign-in. Run against a local instance with representative data.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path

from playwright.async_api import async_playwright


async def verify(args):
    output = Path(args.screenshots)
    output.mkdir(parents=True, exist_ok=True)
    results, errors, writes = [], [], []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        context = await browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
        page = await context.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto(args.url + '/Account/Login')
        await page.locator('[name=username]').fill(os.environ['TT_UI_USERNAME'])
        await page.locator('[name=password]').fill(os.environ['TT_UI_PASSWORD'])
        await page.locator('button[type=submit]').click()
        await page.wait_for_url(lambda url: '/Account/Login' not in url)
        await page.goto(args.url + '/Teams/AutoSelect')
        team = page.locator('form[action="/Teams/Switch"] button').first
        if await team.count():
            await team.click()
            await page.wait_for_url(lambda url: '/Teams/' not in url)

        async def block_writes(route):
            request = route.request
            if request.method not in ('GET', 'HEAD', 'OPTIONS') and '/hubs/' not in request.url:
                writes.append(request.url.split('?')[0])
                await route.abort()
            else:
                await route.continue_()
        await context.route('**/*', block_writes)

        async def check(name, selector, footer=None, focus=False):
            await page.locator(selector).wait_for(state='visible')
            await page.wait_for_timeout(400)
            dimensions = await page.locator(selector).evaluate('''el => {
                const r = el.getBoundingClientRect();
                return {x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom,
                    viewportWidth:innerWidth,viewportHeight:innerHeight,
                    overflow:el.scrollWidth > el.clientWidth + 2};
            }''')
            assert dimensions['x'] >= -2 and dimensions['y'] >= -2, (name, dimensions)
            assert dimensions['right'] <= dimensions['viewportWidth'] + 2, (name, dimensions)
            assert dimensions['bottom'] <= dimensions['viewportHeight'] + 2, (name, dimensions)
            assert not dimensions['overflow'], (name, dimensions)
            if footer:
                bounds = await page.locator(footer).bounding_box()
                assert bounds and bounds['y'] >= 0 and bounds['y'] + bounds['height'] <= dimensions['viewportHeight'] + 2, (name, 'footer', bounds)
            if focus:
                assert await page.locator(selector).evaluate('el => el.contains(document.activeElement)'), (name, 'focus outside dialog')
                assert await page.locator(selector).get_attribute('role') == 'dialog'
            result = {"name": name, "viewport": [dimensions['viewportWidth'], dimensions['viewportHeight']], "passed": True}
            results.append(result)
            print(json.dumps(result), flush=True)
            if dimensions['viewportWidth'] == 360 and dimensions['viewportHeight'] == 640:
                await page.screenshot(path=str(output / (name + '.png')))

        for width, height in [(320, 568), (360, 640), (390, 844), (640, 360), (390, 420)]:
            await page.set_viewport_size({'width': width, 'height': height})
            await page.goto(args.url + '/Teams')
            await page.locator('button[onclick*="createModal"]').first.click()
            await check('create-team', '#createModal > .app-modal', '#createModal .app-modal-ft', True)
            await page.keyboard.press('Escape')
            assert not await page.locator('#createModal').is_visible()

            await page.goto(args.url + '/Master')
            await page.locator('button[onclick*="newUserModal"]').first.click()
            await check('create-user', '#newUserModal > .app-modal', '#newUserModal .app-modal-ft', True)
            await page.locator('#newUserModal .app-modal-body').evaluate('el => el.scrollTop = el.scrollHeight')
            await check('create-user-scrolled', '#newUserModal > .app-modal', '#newUserModal .app-modal-ft')
            await page.keyboard.press('Escape')
            edit = page.locator('button[onclick^="openMcCanvas("]').first
            if await edit.count():
                await edit.click()
                await check('edit-user', '#mc-canvas', '#mc-canvas .app-canvas-ft', True)
                await page.keyboard.press('Escape')

            await page.goto(args.url + '/Sprints')
            await page.locator('button[onclick="openSprintPanel(null)"]').first.click()
            await check('create-sprint', '#sprint-panel', '#sprint-panel .app-canvas-ft', True)
            await page.keyboard.press('Escape')
            capacity = page.locator('button[onclick^="openCapacity("]').first
            if await capacity.count():
                await capacity.click()
                await page.locator('#cap-body .cap-data-table').wait_for()
                await check('capacity', '#cap-modal > .capacity-dialog', '#cap-add-footer', True)
                await page.locator('#cap-scroll').evaluate('el => el.scrollTop = el.scrollHeight')
                await check('capacity-scrolled', '#cap-modal > .capacity-dialog', '#cap-add-footer')
                await page.keyboard.press('Escape')
            complete = page.locator('button[onclick^="completeSprint("]').first
            if await complete.count():
                await complete.click()
                await check('complete-sprint', '.swal2-popup', '.swal2-actions')
                assert await page.locator('.swal2-deny').is_visible() is False
                assert await page.locator('.swal2-cancel').is_visible() is False
                rows = page.locator('.sc-task-row')
                if await rows.count():
                    assert await rows.first.locator('.sc-task-title').evaluate('el => el.clientWidth') >= 120
                    await rows.first.locator('.sc-split-btn').click()
                    assert await page.locator('.sc-split-fields').first.is_visible()
                    for selector in ['.sc-dest', '.sc-split-btn', '.sc-apply-btn']:
                        assert await rows.first.locator(selector).evaluate('el => {const r=el.getBoundingClientRect();return r.left>=0 && r.right<=innerWidth;}')
                await page.locator('.swal2-close').click()

            await page.goto(args.url + '/Tasks?view=table&new=1')
            await check('create-task', '#task-canvas', '#task-canvas .app-canvas-ft', True)
            owner = page.locator('#cf-owner-trigger')
            if await owner.count():
                await owner.click()
                await check('assignee-picker', '#cf-owner-panel')
                await page.keyboard.press('Escape')
                assert not await page.locator('#cf-owner-panel').is_visible()
                assert await page.locator('#task-canvas').evaluate('el => !el.classList.contains("translate-x-full")')
            trigger = page.locator('#cf-priority + button')
            await trigger.click()
            await check('searchable-select', '.tt-select-panel[data-open="true"]')
            await page.keyboard.press('Escape')
            assert await page.locator('#task-canvas').evaluate('el => !el.classList.contains("translate-x-full")')
            await page.keyboard.press('Escape')
            await page.locator('button[onclick="impOpen()"]').click()
            await check('import-tasks', '#imp-drawer', focus=True)
            await page.keyboard.press('Escape')
            assert await page.locator('#imp-drawer').evaluate('el => el.classList.contains("translate-x-full")')

            task = page.locator('.task-card-list [data-task]').first
            if await task.count():
                await task.locator('summary').click()
                await task.get_by_role('button', name='Open task', exact=True).click()
                await page.wait_for_timeout(400)
                await page.evaluate('void openSplitDialog()')
                await check('split-task', '.swal2-popup', '.swal2-actions')
                await page.keyboard.press('Escape')  # This dialog explicitly requires Cancel.
                assert await page.locator('.swal2-popup').is_visible()
                assert await page.locator('#task-canvas').evaluate('el => !el.classList.contains("translate-x-full")')
                await page.locator('.swal2-cancel').click()
                assert await page.locator('#task-canvas').evaluate('el => !el.classList.contains("translate-x-full")')
                await page.keyboard.press('Escape')

            # These prompts only save after confirmation; always cancel them here.
            await page.evaluate('void saveCurrentQuery()')
            await check('save-query', '.swal2-popup', '.swal2-actions')
            await page.locator('.swal2-cancel').click()
            await page.evaluate('void _promptActualHours()')
            await check('log-time', '.swal2-popup', '.swal2-actions')
            await page.locator('.swal2-cancel').click()

            await page.goto(args.url + '/Chat')
            await page.locator('button[onclick="_chatToggleSettings(event)"]').click()
            await check('chat-settings', '#chat-settings')
            await page.locator('button[onclick="_chatToggleSettings(event)"]').click()
            await page.locator('button[onclick="_chatToggleMembers()"]').first.click()
            await check('chat-members', '#chat-members-panel')
            await page.locator('#chat-members-panel button').click()

        assert not writes, f'Unexpected writes were blocked: {writes}'
        assert not errors, f'Browser errors: {errors}'
        report = {'checks': results, 'errors': errors, 'blockedWrites': writes}
        (output / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        await browser.close()
    print(f'PASS: {len(results)} dialog checks across phone, landscape and keyboard-sized viewports.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://localhost:5044')
    parser.add_argument('--screenshots', default='docs/ui-redesign/mobile-dialogs')
    asyncio.run(verify(parser.parse_args()))
