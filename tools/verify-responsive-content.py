"""Read-only checks for responsive controls, long names and entry screens."""
import asyncio,json,os,re,runpy,sys
from pathlib import Path
from playwright.async_api import async_playwright
ROUTES=runpy.run_path('tools/verify-workspace.py')['ROUTES']
OUTPUT=Path('docs/ui-redesign/responsive-review/content-after')
async def check_extras(page):
    checks=[]
    for width,height in [(320,568),(390,844),(640,360),(768,900),(1440,1000)]:
        await page.set_viewport_size({'width':width,'height':height})
        await page.goto('http://localhost:5044/Chat')
        await page.locator('#chat-input').wait_for()
        await page.wait_for_timeout(250)
        messages=await page.locator('#chat-messages').evaluate('element=>element.clientHeight')
        assert messages>20,(width,height,messages)
        if width<768:
            composer=await page.locator('.chat-composer-wrap').bounding_box()
            assert composer['height']<=120,composer
        # Exercise only local layout: no input event, typing broadcast or send.
        await page.evaluate("const input=document.getElementById('chat-input'); input.value='A local layout check\\n'.repeat(12); _chatAutoGrow(input)")
        await page.wait_for_timeout(100)
        send=await page.locator('#chat-send').bounding_box() if await page.locator('#chat-send').count() else await page.locator('.sk-send').bounding_box()
        nav=await page.locator('.mnav').bounding_box()
        limit=nav['y'] if nav else height
        assert send and send['y']>=0 and send['y']+send['height']<=limit+2,(width,height,send,limit)
        assert not await page.evaluate('document.documentElement.scrollWidth>innerWidth+2')
        await page.evaluate("const input=document.getElementById('chat-input'); input.value=''; _chatAutoGrow(input)")
        await page.screenshot(path=str(OUTPUT/f'chat-{width}x{height}.png'))
        checks.append({'check':'Chat composer and multiline controls fit','width':width,'height':height,'messageArea':messages})
    for width in [320,768,1440]:
        await page.set_viewport_size({'width':width,'height':900})
        await page.goto('http://localhost:5044/Import')
        await page.evaluate("""() => {
            const fixture=document.createElement('section');
            fixture.className='app-card p-6 flex items-center justify-between flex-wrap gap-4';
            fixture.id='import-layout-fixture';
            const filename=document.createElement('p'); filename.className='import-file-name'; filename.textContent='LongImportFilename'.repeat(12)+'.csv';
            const grid=document.createElement('div'); grid.className='import-summary-grid';
            ['Total','Valid','Errors','Created','Skipped','Failed'].forEach(label=>{const item=document.createElement('div');item.textContent=label+' 12345';grid.append(item)});
            fixture.append(filename,grid);document.getElementById('main-content').append(fixture);
        }""")
        grid=page.locator('#import-layout-fixture .import-summary-grid')
        columns=await grid.evaluate("element=>getComputedStyle(element).gridTemplateColumns.split(' ').length")
        assert columns==(6 if width>=1280 else 3),(width,columns)
        assert not await page.evaluate('document.documentElement.scrollWidth>innerWidth+2')
        await page.screenshot(path=str(OUTPUT/f'import-fixture-{width}.png'))
        checks.append({'check':'Applied-import summary and long filename fixture','width':width,'columns':columns})
    return checks

async def main():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    async with async_playwright() as pw:
        browser=await pw.chromium.launch()
        context=await browser.new_context(viewport={'width':320,'height':740},service_workers='block')
        page=await context.new_page()
        await page.goto('http://localhost:5044/Account/Login')
        await page.locator('[name=username]').fill(os.environ['TT_UI_USERNAME'])
        await page.locator('[name=password]').fill(os.environ['TT_UI_PASSWORD'])
        await page.locator('button[type=submit]').click()
        await page.wait_for_url(lambda url:'/Account/Login' not in url)
        await page.goto('http://localhost:5044/Teams/AutoSelect')
        team=page.locator('form[action="/Teams/Switch"] button').first
        if await team.count():
            await team.click()
            await page.wait_for_url(lambda url:'/Teams/' not in url)
        await page.goto('http://localhost:5044/Teams')
        extra=await page.locator('a[href*="/Manage"]').evaluate_all('links=>links.map(link=>link.getAttribute("href"))')
        await page.goto('http://localhost:5044/Import')
        extra+=await page.locator('a[href*="/Import/Preview/"]').evaluate_all('links=>links.map(link=>link.getAttribute("href"))')
        routes=ROUTES+list(dict.fromkeys(extra))
        writes=[]
        async def read_only(route):
            if route.request.method not in ('GET','HEAD','OPTIONS') and '/hubs/' not in route.request.url:
                writes.append(route.request.url.split('?')[0])
                await route.abort()
            else: await route.continue_()
        await context.route('**/*',read_only)
        results=[]
        special=[]
        for width,height in ([] if '--extras-only' in sys.argv else [(320,740),(640,360),(768,900),(1024,900)]):
            await page.set_viewport_size({'width':width,'height':height})
            for route in routes:
                response=await page.goto('http://localhost:5044'+route)
                await page.wait_for_timeout(130)
                if response.status in (401,403):
                    special.append({'check':'Requires another role','route':route,'status':response.status})
                    continue
                assert response.status==200,(route,response.status)
                audit=await page.evaluate("""() => {
                    const visible=el=>{const r=el.getBoundingClientRect();return r.width>0&&r.height>0&&getComputedStyle(el).visibility!=='hidden'&&!el.closest('[inert]')};
                    const scroller=el=>{for(let parent=el.parentElement;parent&&parent!==document.body;parent=parent.parentElement){if(['auto','scroll'].includes(getComputedStyle(parent).overflowX)&&parent.scrollWidth>parent.clientWidth+2)return true}return false};
                    const name=el=>({tag:el.tagName,id:el.id,class:el.className,label:(el.getAttribute('aria-label')||el.textContent||el.getAttribute('name')||'').trim().slice(0,70)});
                    const controls=[...document.querySelectorAll('#main-content input:not([type=hidden]),#main-content select,#main-content textarea,#main-content button,#main-content a.btn')].filter(visible);
                    const out=controls.filter(el=>{const r=el.getBoundingClientRect();return (r.right>innerWidth+2||r.left< -2)&&!scroller(el)}).map(name);
                    const containers=[...document.querySelectorAll('#main-content .app-card,#main-content form,#main-content .page-hd')].filter(visible).filter(el=>el.scrollWidth>el.clientWidth+4&&!scroller(el)&&!['auto','scroll'].includes(getComputedStyle(el).overflowX)).map(el=>({...name(el),overflow:el.scrollWidth-el.clientWidth}));
                    const small=controls.filter(el=>['INPUT','TEXTAREA','SELECT'].includes(el.tagName)&&!['checkbox','radio','file','submit'].includes(el.type)&&parseFloat(getComputedStyle(el).fontSize)<16).map(name);
                    return {bodyOverflow:document.documentElement.scrollWidth>innerWidth+2,controlsOutside:out,overflowContainers:containers,smallInputCount:small.length,smallInputs:small.slice(0,6)};
                }""")
                record={'width':width,'height':height,'route':route,**audit}
                if width==320 and '/Teams/Manage/' in route:
                    toggle=page.locator('button[onclick*=cuForm]')
                    if await toggle.count():
                        await toggle.click()
                        assert await page.locator('#cuForm').is_visible()
                        assert not await page.evaluate('document.documentElement.scrollWidth>innerWidth+2')
                        special.append({'check':'Expanded create-user form','route':route,'width':width})
                title=page.locator('.app-record-card h2,.app-record-card h3').first
                if width==320 and await title.count():
                    await title.evaluate('element=>element.textContent="LongWorkspaceName".repeat(12)')
                    assert not await page.evaluate('document.documentElement.scrollWidth>innerWidth+2'),route
                    special.append({'check':'Long record name wraps','route':route,'width':width})
                if route=='/Activity':
                    assert '@teamLabel' not in await page.locator('.page-hd-left').inner_text()
                if route=='/Forecast':
                    for value in await page.locator('.forecast-metrics .text-2xl').all_text_contents():
                        assert not re.search(r'\.\d{3,}',value),value
                if route=='/Dashboard/Team':
                    assert await page.locator('#main-content h1').count()==0
                results.append(record)
                if width in (320,768) and (route in ['/Activity','/Forecast','/Dashboard/Team'] or '/Teams/Manage/' in route):
                    await page.screenshot(path=str(OUTPUT/('checked-'+str(width)+'-'+re.sub(r'[^a-zA-Z0-9]','-',route)+'.png')))
                if audit['bodyOverflow'] or audit['controlsOutside'] or audit['overflowContainers']:
                    print(json.dumps(record),flush=True)
                    await page.screenshot(path=str(OUTPUT/('issue-'+str(width)+'-'+re.sub(r'[^a-zA-Z0-9]','-',route)+'.png')))
        special+=await check_extras(page)
        public=await browser.new_context(service_workers='block')
        entry=await public.new_page()
        for width in [320,390,768]:
            await entry.set_viewport_size({'width':width,'height':740})
            for route in ['/Account/Login','/Account/Register','/offline.html']:
                response=await entry.goto('http://localhost:5044'+route)
                assert response.status==200,(route,response.status)
                assert not await entry.evaluate('document.documentElement.scrollWidth>innerWidth+2'),(route,width)
                special.append({'check':'Entry page contained','route':route,'width':width})
                if width==320: await entry.screenshot(path=str(OUTPUT/('entry-'+re.sub(r'[^a-zA-Z0-9]','-',route)+'.png')))
        await public.close()
        failures=[record for record in results if record['bodyOverflow'] or record['controlsOutside'] or record['overflowContainers']]
        (OUTPUT/('verification-extras.json' if '--extras-only' in sys.argv else 'verification.json')).write_text(json.dumps({'pages':results,'specialChecks':special,'failures':failures,'blockedWrites':writes},indent=2),encoding='utf-8')
        assert not writes,writes
        assert not failures,failures
        print('PASS: '+str(len(results))+' route/viewport combinations and '+str(len(special))+' focused checks',flush=True)
        await browser.close()
if __name__=='__main__':
    asyncio.run(main())
