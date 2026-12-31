"""Read-only task search and density checks. Requires Playwright and TT_UI_* credentials."""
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
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto(base + "/Account/Login")
        await page.get_by_label("Username", exact=True).fill(os.environ["TT_UI_USERNAME"])
        await page.get_by_label("Password", exact=True).fill(os.environ["TT_UI_PASSWORD"])
        await page.locator('button[type="submit"]').click()
        await page.wait_for_url(lambda url: "/Account/Login" not in url)
        await page.goto(base + "/Teams/AutoSelect")
        team = page.locator('form[action="/Teams/Switch"] button').first
        if await team.count():
            await team.click()
            await page.wait_for_url(lambda url: "/Teams/" not in url)

        async def read_only(route):
            if route.request.method not in ("GET", "HEAD", "OPTIONS") and "/hubs/" not in route.request.url:
                await route.abort()
            else:
                await route.continue_()
        await context.route("**/*", read_only)
        await page.goto(base + "/Tasks?view=table&owner=__all__")
        await page.wait_for_function("typeof window.taskSearch === 'function'")
        assert await page.locator('.app-pager select[name="pageSize"]').input_value() == "50"
        assert await page.locator('#filter-bar-wrap').is_hidden()
        checks.append("50 rows by default; filters collapsed")
        titles = await page.locator('[data-task-table] tbody tr[data-task] .task-title').all_text_contents()
        assert titles, "This check requires existing tasks in the selected team"
        query = next(word for word in re.findall(r"[\w-]+", titles[0]) if len(word) >= 3)
        await page.evaluate("window.searchInputBefore = document.getElementById('tb-search'); window.searchDocumentBefore = document")
        fetches = []
        page.on("request", lambda request: fetches.append(request.url) if request.resource_type == "fetch" and "/Tasks?" in request.url else None)

        async def settled(value):
            await page.wait_for_function("value => new URL(location.href).searchParams.get('search') === (value || null) && !document.getElementById('task-results').hasAttribute('aria-busy')", arg=value)

        await page.locator('#tb-search').press_sequentially(query, delay=40)
        await settled(query)
        assert len(fetches) == 1, fetches
        assert await page.evaluate("document === window.searchDocumentBefore && document.activeElement === window.searchInputBefore")
        assert parse_qs(urlparse(page.url).query)["page"] == ["1"]
        assert parse_qs(urlparse(page.url).query)["owner"] == ["__all__"]
        checks.append("Typing debounced into one request; focus, document, scope retained; page reset")

        response = await context.request.get(page.url)
        expected = await page.evaluate("html => [...new DOMParser().parseFromString(html, 'text/html').querySelectorAll('[data-task-table] tbody tr[data-task]')].map(row => JSON.parse(row.dataset.task).id)", await response.text())
        actual = await page.locator('[data-task-table] tbody tr[data-task]').evaluate_all("rows => rows.map(row => JSON.parse(row.dataset.task).id)")
        assert actual == expected
        assert await page.locator('#adv-search-carry').input_value() == query
        assert query.lower() in (await page.locator('.task-toolbar-actions a[title="Export to CSV"]').get_attribute('href')).lower()
        checks.append("Live results equal server search; export and advanced filters carry query")

        await page.locator('.task-toolbar-actions details summary').click()
        await page.locator('[data-table-column-toggle="module"]').uncheck()
        await page.locator('.task-toolbar-actions details summary').click()
        await page.locator('#tb-search').fill(query + "__no_match_7319")
        await settled(query + "__no_match_7319")
        assert await page.locator('[data-task-table] tbody tr[data-task]').count() == 0
        assert await page.get_by_text("No tasks found", exact=True).first.is_visible()
        await page.get_by_role('button', name='Clear search', exact=True).click()
        await settled("")
        assert await page.locator('[data-task-table] th[data-table-column="module"]').is_hidden()
        assert await page.locator('[data-task-table] tbody tr[data-task]').count() > 0
        checks.append("Empty results and clear recover; column preferences survive refresh")

        # A slow earlier request must not overwrite the latest typed query.
        async def delay_search(route):
            if "search=slow_search_7319" in route.request.url:
                await asyncio.sleep(1)
            await route.fallback()
        await page.route("**/Tasks?*", delay_search)
        await page.locator('#tb-search').fill('slow_search_7319')
        await page.wait_for_timeout(400)
        await page.locator('#tb-search').fill(query)
        await settled(query)
        await page.wait_for_timeout(1100)
        assert parse_qs(urlparse(page.url).query)["search"] == [query]
        checks.append("Delayed earlier search cannot overwrite newer results")
        await page.unroute("**/Tasks?*", delay_search)

        async def fail_search(route):
            if "search=network_failure_7319" in route.request.url:
                await route.abort()
            else:
                await route.fallback()
        await page.route("**/Tasks?*", fail_search)
        await page.locator('#tb-search').fill('network_failure_7319')
        await page.locator('.task-search-error').wait_for()
        assert await page.locator('[data-task-table] tbody tr[data-task]').count() > 0
        await page.unroute("**/Tasks?*", fail_search)
        await page.locator('#tb-search').press('Enter')
        await settled('network_failure_7319')
        checks.append("Network failure retains old results; Enter retries successfully")
        await page.get_by_role('button', name='Clear search', exact=True).click()
        await settled("")

        # A new result must retain its editor and selection controls.
        first = page.locator('[data-task-table] tbody tr[data-task]').first
        await first.locator('.bl-row-check').check()
        assert await page.locator('#bulk-bar').is_visible()
        await page.locator('#tb-search').fill(query)
        await settled(query)
        assert await page.locator('#bulk-bar').is_hidden()
        await page.locator('[data-task-table] tbody tr[data-task]').first.locator('.task-title').click()
        await page.wait_for_function("!document.getElementById('task-canvas').classList.contains('translate-x-full')")
        await page.keyboard.press('Escape')
        checks.append("Refreshed tasks open editor; selection resets on new result set")

        await page.get_by_role('button', name='Clear search', exact=True).click()
        await settled("")
        await page.locator('.task-toolbar-actions details summary').click()
        await page.locator('[data-table-columns-reset]').click()
        await page.locator('.task-toolbar-actions details summary').click()
        for width in (1440, 1920):
            await page.set_viewport_size({"width": width, "height": 1000})
            dimensions = await page.locator('[data-task-table]').evaluate("table => ({ header: table.tHead.getBoundingClientRect().height, row: table.querySelector('tbody tr[data-task]').getBoundingClientRect().height, visibleRows: [...table.querySelectorAll('tbody tr[data-task]')].filter(row => row.getBoundingClientRect().bottom < innerHeight).length, overflow: document.documentElement.scrollWidth > innerWidth })")
            assert dimensions["header"] <= 30, dimensions
            assert dimensions["row"] <= 36, dimensions
            assert dimensions["visibleRows"] >= 20, dimensions
            assert not dimensions["overflow"], dimensions
            checks.append({"desktop": width, **dimensions})
            await page.screenshot(path=str(output / f'tasks-desktop-{width}.png'))

        for width in (320, 360, 390, 767):
            await page.set_viewport_size({"width": width, "height": 844})
            await page.locator('#tb-search').fill(query)
            await settled(query)
            assert await page.locator('.task-card-list').is_visible()
            assert await page.locator('#tb-search').evaluate('input => input === document.activeElement')
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth')
            await page.screenshot(path=str(output / f'tasks-mobile-{width}.png'))
            card = page.locator('.task-mobile-card').first
            disclosure = card.locator('details')
            summary = card.locator('summary')
            assert not await disclosure.evaluate('details => details.open')
            collapsed = await card.evaluate('card => card.getBoundingClientRect().height')
            assert collapsed <= 110, collapsed
            assert await card.locator('.task-mobile-assignee').is_visible()
            assert await card.locator('.task-mobile-due').is_visible()
            await card.locator('.bl-row-check').check()
            assert not await disclosure.evaluate('details => details.open')
            assert await page.locator('#bulk-bar').is_visible()
            await card.locator('.bl-row-check').uncheck()
            await summary.focus()
            await page.keyboard.press('Enter')
            assert await disclosure.evaluate('details => details.open')
            assert await card.locator('.task-mobile-content').is_visible()
            fields = await card.locator('.task-mobile-fields dt').all_text_contents()
            assert all(field in fields for field in ['Sprint', 'Estimated', 'Actual', 'Priority', 'Module', 'Client'])
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth')
            await page.screenshot(path=str(output / f'tasks-mobile-expanded-{width}.png'))
            await card.get_by_role('button', name='Open task', exact=True).click()
            await page.wait_for_function("!document.getElementById('task-canvas').classList.contains('translate-x-full')")
            await page.keyboard.press('Escape')
            await page.wait_for_function("document.getElementById('task-canvas').classList.contains('translate-x-full')")
            delete = card.locator('.task-mobile-delete')
            if await delete.count():
                await delete.click()
                await page.locator('.swal2-popup').wait_for()
                await page.locator('.swal2-cancel').click()
                assert await card.count() == 1
            second = page.locator('.task-mobile-card').nth(1)
            if await second.count():
                await second.locator('summary').click()
                assert not await disclosure.evaluate('details => details.open')
                assert await second.locator('details').evaluate('details => details.open')
            await page.get_by_role('button', name='Clear search', exact=True).click()
            await settled("")
            assert await page.locator('.task-card-disclosure[open]').count() == 0
            checks.append(f"Mobile {width}: live search; compact {collapsed}px cards; keyboard expansion; separate selection; fields and editor; delete cancellation; single-card expansion; refresh resets; no overflow")

        await page.set_viewport_size({"width": 768, "height": 1000})
        assert await page.locator('.task-card-list').is_hidden()
        assert await page.locator('[data-task-table]').is_visible()
        checks.append("768px breakpoint retains desktop table")

        await page.goto(base + '/Tasks?view=kanban&owner=__all__')
        await page.locator('#tb-search').fill(query)
        await page.wait_for_url(lambda url: 'search=' in url)
        await page.wait_for_function("document.activeElement === document.getElementById('tb-search')")
        assert await page.locator('[data-kanban-col]').count() > 0
        checks.append("Kanban searches while typing and restores input focus")

        await page.set_viewport_size({"width": 1440, "height": 1000})
        await page.goto(base + '/Tasks?view=table&owner=__all__&sprint=__none__&page=2&pageSize=10&sort=goal&sortDir=asc')
        title = await page.locator('[data-task-table] tbody tr[data-task] .task-title').first.text_content()
        filtered_query = next(word for word in re.findall(r"[\w-]+", title) if len(word) >= 3)
        # Composition input must finish before a search is issued.
        before = len(fetches)
        await page.locator('#tb-search').dispatch_event('compositionstart')
        await page.locator('#tb-search').fill(filtered_query)
        await page.wait_for_timeout(450)
        assert len(fetches) == before
        await page.locator('#tb-search').dispatch_event('compositionend')
        await settled(filtered_query)
        params = parse_qs(urlparse(page.url).query)
        for key, value in {"sprint": "__none__", "owner": "__all__", "pageSize": "10", "sort": "goal", "sortDir": "asc", "page": "1"}.items():
            assert params[key] == [value], params
        form = page.locator('.app-pager form')
        assert await form.locator('[name="owner"]').input_value() == '__all__'
        assert await form.locator('[name="sprint"]').input_value() == '__none__'
        sort_url = await page.locator('[data-task-table] th[data-table-column="status"] a').get_attribute('href')
        assert parse_qs(urlparse(sort_url).query)['owner'] == ['__all__']
        assert parse_qs(urlparse(sort_url).query)['sprint'] == ['__none__']
        checks.append("IME waits for composition; filters, sort and page size preserved; page 2 resets to page 1; pager/sort retain All and sprint")
        assert not errors, errors
        report = {"checks": checks, "browserErrors": errors}
        (output / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
        await browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://localhost:5044')
    parser.add_argument('--output', type=Path, default=Path('docs/ui-redesign/task-search'))
    args = parser.parse_args()
    asyncio.run(verify(args.url, args.output))
