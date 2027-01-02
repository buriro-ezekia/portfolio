import functools, http.server, threading
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright
from hashlib import sha256

root=Path(__file__).resolve().parent
pages=['','about-me/','contact/','cv/','experience/','projects/','research/','technical-skills/']
widths=[(375,812),(768,1024),(1024,768),(1440,900)]
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=str(root)))
base=f'http://127.0.0.1:{server.server_port}/'
threading.Thread(target=server.serve_forever,daemon=True).start()
def load(ctx, path, date, expected, dynamic=False):
    p=ctx.new_page()
    errors=[]; bad=[]; blocked=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('response',lambda r:bad.append((r.status,r.url)) if r.status>=400 else None)
    def route(r):
        if r.request.url.startswith((base,'data:','blob:')): r.continue_()
        else: blocked.append(r.request.url); r.abort()
    p.route('**/*',route)
    p.clock.set_fixed_time(datetime.fromisoformat(date))
    assert p.goto(base+path,wait_until='load').status==200,path
    p.evaluate('document.fonts.ready')
    footer=p.locator('footer')
    assert footer.count()==1
    text=footer.inner_text()
    assert f'© {expected} Buriro Chimodoi Ezekia' in text,(path,date,text)
    if dynamic:
        assert p.locator('[data-copyright-year]').count()==1
        assert p.locator('[data-copyright-year]').inner_text()==str(expected)
    links=footer.locator('a').evaluate_all('(els)=>els.map(a=>[a.textContent,a.getAttribute("href")])')
    assert len(links)==5
    layout=p.evaluate('''() => ({scroll:document.documentElement.scrollWidth,client:document.documentElement.clientWidth})''')
    assert layout['scroll']<=layout['client']+1,(path,layout)
    assert not errors and not bad and not blocked,(path,errors,bad,blocked)
    return p,footer,text,links
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    visual=0
    for w,h in widths:
        ctx=browser.new_context(viewport={'width':w,'height':h},timezone_id='Africa/Dar_es_Salaam',device_scale_factor=1)
        for slug in pages:
            previous,old,oldtext,oldlinks=load(ctx,'original-docs/'+slug,'2026-12-31T23:59:59+03:00',2026)
            candidate,new,newtext,newlinks=load(ctx,'base/docs/'+slug,'2026-12-31T23:59:59+03:00',2026,True)
            assert oldtext==newtext and oldlinks==newlinks
            before=old.screenshot(animations='disabled'); after=new.screenshot(animations='disabled')
            assert before==after,(slug,w,'footer pixels differ')
            previous.close();candidate.close();visual+=1
            print('FOOTER_PIXEL_MATCH',slug or 'home',w,flush=True)
        ctx.close()
    dates=0
    ctx=browser.new_context(timezone_id='Africa/Dar_es_Salaam')
    for slug in pages:
        for date,year in [('2027-01-01T00:00:00+03:00',2027),('2028-01-01T00:00:00+03:00',2028)]:
            p,*_=load(ctx,'base/docs/'+slug,date,year,True)
            p.close();dates+=1
        # Actual baseline is static even in 2027.
        p,*_=load(ctx,'original-docs/'+slug,'2027-01-01T00:00:00+03:00',2026)
        p.close()
    ctx.close()
    fallback=0
    ctx=browser.new_context(java_script_enabled=False,timezone_id='Africa/Dar_es_Salaam')
    for slug in pages:
        p=ctx.new_page()
        assert p.goto(base+'base/docs/'+slug).status==200
        assert '© 2027 Buriro Chimodoi Ezekia' in p.locator('footer').inner_text()
        p.close();fallback+=1
    ctx.close();browser.close()
print(f'VISUAL_MATCHES={visual}/32; ROLLOVER={dates}/16; BASELINE_STATIC=8/8; NO_JS_FALLBACK={fallback}/8')
server.shutdown();server.server_close()
