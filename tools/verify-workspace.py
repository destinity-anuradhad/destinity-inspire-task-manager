"""Read-only UI regression checks against a running local Task Tracker.

Requires Python Playwright and Chromium. Supply TT_UI_USERNAME and TT_UI_PASSWORD
through the environment. No tasks, projects or account data are saved by this check.
Usage: python tools/verify-workspace.py --url http://localhost:5044 --screenshots docs/ui-redesign
"""
import argparse
import asyncio
import json
import os
from pathlib import Path

from playwright.async_api import async_playwright


ROUTES = [
    "/Dashboard", "/Dashboard/Team", "/Dashboard/Teams",
    "/Tasks?view=table", "/Tasks?view=kanban", "/Tasks?view=calendar",
    "/Tasks?view=team", "/Tasks?view=backlog", "/Tasks?view=board",
    "/Sprints", "/Projects", "/Templates", "/Recurrence", "/Charts",
    "/Forecast", "/Activity", "/Queries", "/Teams", "/Master",
    "/ApiClients", "/Webhooks", "/Automations", "/EmailOutbox",
    "/Import", "/Sla", "/Portfolio/Dependencies", "/Tasks/RecycleBin",
    "/MyApiKeys", "/Profile/Index", "/Chat",
]
CAPTURES = {"/Dashboard": "dashboard", "/Tasks?view=table": "tasks", "/Sprints": "sprints", "/Projects": "projects", "/Templates": "templates", "/Teams": "teams", "/Automations": "automations", "/Profile/Index": "profile", "/Charts": "charts", "/Chat": "chat"}


async def verify(args):
    username = os.environ.get("TT_UI_USERNAME")
    password = os.environ.get("TT_UI_PASSWORD")
    if not username or not password:
        raise SystemExit("Set TT_UI_USERNAME and TT_UI_PASSWORD before running the UI checks.")
    output = Path(args.screenshots)
    output.mkdir(parents=True, exist_ok=True)
    results = []
    failures = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        context = await browser.new_context(viewport={"width": 1440, "height": 1000}, service_workers="block")
        page = await context.new_page()
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.goto(args.url + "/Account/Login")
        await page.screenshot(path=str(output / "login-desktop.png"))
        await page.get_by_label("Username", exact=True).fill(username)
        await page.get_by_label("Password", exact=True).fill(password)
        await page.locator("button[type=submit]").click()
        await page.wait_for_url(lambda url: "/Account/Login" not in url)
        # Use the normal team chooser so team-only screens (chat/sprints) are covered.
        await page.goto(args.url + "/Teams/AutoSelect")
        team = page.locator('form[action="/Teams/Switch"] button').first
        if await team.count():
            await page.screenshot(path=str(output / "team-selection-desktop.png"))
            await team.click()
            await page.wait_for_url(lambda url: "/Teams/" not in url)
        await page.goto(args.url + "/Dashboard")

        for size, viewport in [("desktop", {"width": 1440, "height": 1000}), ("mobile", {"width": 390, "height": 844})]:
            await page.set_viewport_size(viewport)
            for route in ROUTES:
                errors.clear()
                response = await page.goto(args.url + route)
                await page.wait_for_timeout(350)
                status = response.status if response else 0
                if status in (401, 403):
                    results.append({"size": size, "route": route, "status": status, "skipped": "Requires a different role"})
                    continue
                shell = await page.locator("body.workspace").count() == 1
                if shell:
                    assert await page.locator('.app-topbar .workspace-page-heading').count() == 1, f'{route}: missing topbar heading'
                    assert await page.locator('#main-content > .workspace-page-heading').count() == 0, f'{route}: duplicate content heading'
                    assert await page.locator('.app-topbar .workspace-page-heading h1').is_visible(), f'{route}: heading lost'
                width = await page.evaluate("({viewport: innerWidth, document: document.documentElement.scrollWidth})")
                overflow = width["document"] > width["viewport"] + 2
                result = {"size": size, "route": route, "status": status, "shell": shell, "overflow": overflow, "errors": list(errors)}
                results.append(result)
                if status != 200 or not shell or overflow or errors:
                    failures.append(result)
                if route in CAPTURES:
                    await page.screenshot(path=str(output / f"{CAPTURES[route]}-{size}.png"), full_page=route == "/Dashboard")
                print(json.dumps(result), flush=True)

        # Intermediate breakpoints and narrow phones must also keep the shell contained.
        for width in [320, 360, 768, 1024]:
            await page.set_viewport_size({"width": width, "height": 900})
            for route in ["/Dashboard", "/Tasks?view=table", "/Sprints", "/Templates", "/Teams", "/Automations", "/Profile/Index", "/Master", "/Webhooks"]:
                await page.goto(args.url + route)
                await page.wait_for_timeout(200)
                assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), f"{route} overflows at {width}px"

        await page.set_viewport_size({"width": 1440, "height": 1000})
        await page.goto(args.url + "/Dashboard")
        await page.keyboard.press("/")
        assert await page.locator(".workspace-search input").evaluate("el => el === document.activeElement")
        await page.locator(".workspace-search input").fill("task")
        await page.keyboard.press("Enter")
        await page.wait_for_url("**/Tasks?search=task")
        assert await page.locator("#tb-search").input_value() == "task"

        await page.goto(args.url + "/Dashboard")
        await page.locator("#sbCollapseBtn").click()
        await page.wait_for_timeout(300)
        assert await page.locator("#appSidebar").evaluate("el => el.getBoundingClientRect().width") == 72
        await page.locator("#sbCollapseBtn").click()

        await page.set_viewport_size({"width": 390, "height": 844})
        await page.goto(args.url + "/Dashboard")
        await page.locator(".mnav-fab").click()
        assert await page.locator("#mCreateSheet").evaluate("el => !el.inert && el.classList.contains('open')")
        await page.keyboard.press("Shift+Tab")
        assert await page.locator('#mCreateSheet a').last.evaluate("el => el === document.activeElement")
        await page.keyboard.press("Escape")
        assert await page.locator("#mCreateSheet").evaluate("el => el.inert && !el.classList.contains('open')")
        assert await page.locator(".mnav-fab").evaluate("el => el === document.activeElement")
        await page.locator("#sbHam").click()
        assert await page.locator("#sbHam").get_attribute("aria-expanded") == "true"
        await page.keyboard.press("Escape")
        await page.locator(".mnav-fab").click()
        await page.locator('#mCreateSheet a[href*="/Tasks"]').click()
        await page.wait_for_url("**/Tasks?view=table&new=1")
        await page.wait_for_timeout(500)
        # Opening the existing task editor exercises the create link without saving data.
        assert await page.locator('#task-canvas').count() == 1
        assert await page.locator('#task-canvas').evaluate("el => el.getBoundingClientRect().left < innerWidth - 10")
        await page.screenshot(path=str(output / "create-task-mobile.png"))

        # Every inline create form becomes a keyboard-accessible sheet on a phone.
        for route in ["/Projects", "/Templates", "/Recurrence", "/Automations", "/Webhooks", "/ApiClients", "/MyApiKeys"]:
            await page.goto(args.url + route)
            composer = page.locator('[data-app-composer]').first
            if not await composer.count():
                continue  # A view-only role may not have a creation action.
            summary = composer.locator('summary')
            await summary.click()
            await page.wait_for_timeout(150)
            assert await composer.get_attribute('role') == 'dialog', f"{route}: sheet has no dialog role"
            assert await composer.evaluate('el => el.getBoundingClientRect().bottom <= innerHeight + 2'), route
            assert await page.locator('body').evaluate('el => el.classList.contains("composer-open")')
            assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
            if route == "/Templates":
                await page.screenshot(path=str(output / "template-sheet-mobile.png"))
            await page.keyboard.press('Escape')
            assert not await composer.evaluate('el => el.open'), f"{route}: Escape did not dismiss sheet"
            assert await summary.evaluate('el => el === document.activeElement'), route
            assert await page.locator('.app-composer-backdrop').evaluate('el => el.hidden')

        # Task views are available in the navigation without a duplicate content tab strip.
        await page.goto(args.url + '/Tasks?view=table')
        assert await page.locator('nav[aria-label="Task views"]').count() == 0
        assert await page.locator('#appSidebar a[href="/Tasks?view=kanban"]').count() == 1
        await page.goto(args.url + '/Sprints')
        cards = page.locator('table[data-app-list] tbody tr')
        if await cards.count():
            assert await cards.first.evaluate('el => getComputedStyle(el).display') == 'grid'
            assert await cards.first.locator('.app-list-primary').count() == 1

        # Desktop data pages should use the available width, including wide monitors.
        for width in [1440, 1920, 2560]:
            await page.set_viewport_size({"width": width, "height": 1000})
            for route in ["/Tasks?view=table", "/Teams", "/Profile/Index"]:
                await page.goto(args.url + route)
                dimensions = await page.locator('#main-content').evaluate('el => ({width: el.getBoundingClientRect().width, left: el.getBoundingClientRect().left, right: el.getBoundingClientRect().right})')
                assert abs(dimensions['right'] - width) < 2, f"{route}: centered content at {width}px"
                assert dimensions['width'] >= width - 230, f"{route}: narrow workspace at {width}px"
                if route == "/Tasks?view=table":
                    header_height = await page.locator('[data-task-table] thead').evaluate('el => el.getBoundingClientRect().height')
                    assert header_height <= 34, f"Table header is {header_height}px high"
                    if width == 1920:
                        await page.screenshot(path=str(output / 'tasks-desktop-wide.png'))
        # Resizing keeps the same heading in the top bar, including on phones.
        await page.goto(args.url + '/Tasks?view=table')
        await page.set_viewport_size({'width': 390, 'height': 844})
        assert await page.locator('#main-content > .workspace-page-heading').count() == 0
        await page.locator('.app-topbar .workspace-page-heading h1').wait_for(state='visible')
        await page.screenshot(path=str(output / 'tasks-mobile-after-resize.png'))
        await page.set_viewport_size({'width': 1440, 'height': 1000})
        assert await page.locator('.app-topbar .workspace-page-heading').count() == 1
        await context.close()
        await browser.close()
    (output / "verification.json").write_text(json.dumps({"pages": results, "failures": failures}, indent=2), encoding="utf-8")
    if failures:
        raise SystemExit(f"{len(failures)} page checks need attention. See {output / 'verification.json'}")
    print(f"PASS: {len(results)} page checks, responsive widths and shell interactions", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:5044")
    parser.add_argument("--screenshots", default="docs/ui-redesign")
    asyncio.run(verify(parser.parse_args()))
