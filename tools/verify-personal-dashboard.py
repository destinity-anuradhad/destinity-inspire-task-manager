"""Read-only personal dashboard layout, consistency and navigation checks."""
import argparse
import asyncio
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright


async def verify(base, output):
    output.mkdir(parents=True, exist_ok=True)
    checks = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        context = await browser.new_context(viewport={"width": 1440, "height": 1000}, service_workers="block")
        page = await context.new_page()
        errors = []
        writes = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        await page.goto(base + '/Account/Login')
        await page.get_by_label('Username', exact=True).fill(os.environ['TT_UI_USERNAME'])
        await page.get_by_label('Password', exact=True).fill(os.environ['TT_UI_PASSWORD'])
        await page.locator('button[type=submit]').click()
        await page.wait_for_url(lambda url: '/Account/Login' not in url)
        await page.goto(base + '/Teams/AutoSelect')
        team = page.locator('form[action="/Teams/Switch"] button').first
        if await team.count():
            await team.click()
            await page.wait_for_url(lambda url: '/Teams/' not in url)

        async def read_only(route):
            request = route.request
            if request.method not in ('GET', 'HEAD', 'OPTIONS') and '/hubs/' not in request.url:
                writes.append(request.url)
                await route.abort()
            else:
                await route.continue_()
        await context.route('**/*', read_only)

        for width, height in [(1440, 1000), (1920, 1000), (2560, 1100), (1024, 900), (768, 900), (390, 844), (360, 800), (320, 640), (640, 360)]:
            await page.set_viewport_size({'width': width, 'height': height})
            response = await page.goto(base + '/Dashboard')
            await page.locator('.pd-metric').first.wait_for()
            assert response.status == 200
            assert await page.locator('.pd-metric').count() == 6
            assert await page.locator('.pd-day').count() == 7
            assert await page.locator('.pd-day[aria-current="date"]').count() == 1
            assert await page.locator('.app-topbar h1').is_visible()
            assert await page.locator('#main-content > .workspace-page-heading').count() == 0
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth + 1'), width
            values = {}
            for key in ['total', 'active', 'done', 'overdue', 'today', 'blocked']:
                values[key] = int(re.sub(r'[^0-9]', '', await page.locator(f'[data-metric="{key}"] .pd-metric-value').inner_text()))
            status_counts = [int(value) for value in await page.locator('.pd-status-list strong').all_text_contents()]
            assert sum(status_counts) == values['total']
            count = await page.locator('.pd-task-row').count()
            assert count <= 12
            assert count <= values['total'] - values['done']
            assert await page.locator('.pd-task-row').count() or await page.locator('.pd-focus .pd-empty').is_visible()
            assert not await page.locator('.personal-dashboard').evaluate("root => /NaN|Infinity/.test(root.innerHTML)")
            for link in await page.locator('.pd-day').evaluate_all('links => links.map(link => link.href)'):
                params = parse_qs(urlparse(link).query)
                assert 'owner' in params and params['dateFrom'] == params['dateTo']
            if width >= 1440:
                assert await page.locator('.pd-metrics').evaluate("element => getComputedStyle(element).gridTemplateColumns.split(' ').length") == 6
                assert await page.locator('.pd-main').evaluate('element => element.getBoundingClientRect().right') < await page.locator('.pd-side').evaluate('element => element.getBoundingClientRect().left')
            if width < 768:
                assert await page.locator('.pd-task-list').count() == 0 or await page.locator('.pd-task-list').evaluate("element => getComputedStyle(element).maxHeight") == 'none'
            await page.screenshot(path=str(output / f'dashboard-{width}x{height}.png'))
            if width in (1920, 390):
                await page.screenshot(path=str(output / f'dashboard-full-{width}.png'), full_page=True)
            checks.append({'width': width, 'height': height, 'metrics': values, 'visibleFocusTasks': count, 'overflow': False})

        await page.set_viewport_size({'width': 390, 'height': 844})
        await page.goto(base + '/Dashboard')
        await page.locator('.pd-create').click()
        await page.wait_for_url(lambda url: '/Tasks' in url)
        await page.wait_for_function("document.getElementById('task-canvas') && !document.getElementById('task-canvas').classList.contains('translate-x-full')")
        await page.keyboard.press('Escape')
        checks.append('New task opens the existing editor on a phone')

        await page.goto(base + '/Dashboard')
        task = page.locator('.pd-task-row').first
        if await task.count():
            task_id = await task.get_attribute('data-task-id')
            await task.click()
            await page.wait_for_function("document.getElementById('task-canvas') && !document.getElementById('task-canvas').classList.contains('translate-x-full')")
            assert await page.locator('#cf-id').input_value() == task_id
            await page.keyboard.press('Escape')
            checks.append('Task focus deep link opens the selected task')

        await page.goto(base + '/Dashboard')
        status = page.locator('.pd-status-list a').first
        if await status.count():
            expected = parse_qs(urlparse(await status.get_attribute('href')).query)
            await status.click()
            await page.wait_for_url(lambda url: '/Tasks' in url)
            actual = parse_qs(urlparse(page.url).query)
            assert actual['owner'] == expected['owner']
            assert actual.get('status') == expected.get('status')
            checks.append('Workflow links retain owner and selected status')

        await page.goto(base + '/Dashboard')
        client = page.locator('.pd-property').first
        if await client.count():
            expected = parse_qs(urlparse(await client.get_attribute('href')).query)
            await client.click()
            await page.wait_for_url(lambda url: '/Tasks' in url)
            actual = parse_qs(urlparse(page.url).query)
            assert actual['owner'] == expected['owner']
            assert actual['property'] == expected['property']
            checks.append('Client cards retain owner and selected client')

        assert not errors, errors
        assert not writes, writes
        report = {'checks': checks, 'errors': errors, 'blockedWrites': writes}
        (output / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
        await browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://localhost:5044')
    parser.add_argument('--output', type=Path, default=Path('docs/ui-redesign/personal-dashboard'))
    args = parser.parse_args()
    asyncio.run(verify(args.url, args.output))
