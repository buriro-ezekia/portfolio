"""Run browser QA on a private candidate; creates a receipt tied to its hashes."""
import argparse, functools, hashlib, http.server, json, threading
from pathlib import Path
from urllib.parse import urlsplit, urljoin, unquote
import portfolio as m
from playwright.sync_api import sync_playwright

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args): pass

def run(repo,draft,axe_path):
    repo=repo.resolve(); draft=draft.resolve()
    result=m.verify(repo,draft)
    if not axe_path.is_file(): raise RuntimeError('Existing axe-core script required.')
    output=draft/'browser-evidence'; output.mkdir(exist_ok=False)
    site=draft/'candidate'/'docs'
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(QuietHandler,directory=str(site)))
    base=f'http://127.0.0.1:{server.server_port}/'
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    cases=[]; external=set(); internal=set()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True)
            for width,height in [(375,812),(768,1024),(1024,768),(1440,900)]:
                context=browser.new_context(viewport={'width':width,'height':height},accept_downloads=True)
                # Never load third-party resources during draft review.
                blocked=[]
                def route(req):
                    if req.request.url.startswith(base) or req.request.url.startswith(('data:','blob:')):
                        req.continue_()
                    else:
                        blocked.append(req.request.url); req.abort()
                context.route('**/*',route)
                for name,rel in m.PAGES.items():
                    slug='' if name=='home' else name+'/'
                    page=context.new_page()
                    errors=[]; page.on('pageerror',lambda e: errors.append(str(e)))
                    bad=[]; page.on('response',lambda r: bad.append(r.url) if r.status>=400 else None)
                    resp=page.goto(base+slug,wait_until='load',timeout=30000)
                    m.need(resp and resp.status==200,'Page unavailable: '+name)
                    page.evaluate('document.fonts.ready')
                    footer=page.locator('footer')
                    m.need(footer.count()==1 and footer.get_by_role('link',name='YouTube',exact=True).get_attribute('href')=='https://www.youtube.com/@BuriroEzekia','Footer regression: '+name)
                    nav=page.locator('#masthead')
                    m.need(nav.count()==1,'Header missing: '+name)
                    layout=page.evaluate('''() => ({scroll:document.documentElement.scrollWidth,client:document.documentElement.clientWidth})''')
                    m.need(layout['scroll']<=layout['client']+1,'Horizontal overflow: '+name)
                    page.add_script_tag(path=str(axe_path))
                    audit=page.evaluate('''async ()=>{const r=await axe.run({runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});return {violations:r.violations.map(x=>x.id),incomplete:r.incomplete.map(x=>x.id)}}''')
                    m.need(not audit['violations'] and not audit['incomplete'],f'Accessibility finding: {name} {width} {audit}')
                    for href in page.locator('a[href]').evaluate_all('(els)=>els.map(a=>a.getAttribute("href"))'):
                        if not href or href.startswith('#'): continue
                        url=urljoin(base+slug,href); u=urlsplit(url)
                        if url.startswith(base):
                            internal.add(u.path)
                        else:
                            external.add(url)
                    if name=='cv' and width==1440:
                        download=page.locator('a[download]').first
                        with page.expect_download() as event:
                            download.click()
                        got=Path(event.value.path()).read_bytes()
                        expected=(draft/'candidate'/m.PDF).read_bytes()
                        m.need(hashlib.sha256(got).digest()==hashlib.sha256(expected).digest(),'CV download bytes differ.')
                    m.need(not errors and not bad and not blocked,f'Page/resource error: {name}: {errors} {bad} {blocked}')
                    page.screenshot(path=str(output/f'{name}-{width}.png'),full_page=True)
                    cases.append({'page':name,'width':width,'status':'PASS','violations':0,'incomplete':0})
                    print(f'{name}-{width}=PASS',flush=True)
                    page.close()
                # Verify all relative link targets against a loopback server.
                for path in sorted(internal):
                    resp=context.request.get(base.rstrip('/')+path)
                    m.need(resp.status==200,'Broken internal link: '+path)
                context.close()
            browser.close()
        m.need(m.verify(repo,draft)==result,'Draft changed during QA.')
        receipt={'receipt_sha256':result['receipt_sha256'],'passed_cases':len(cases),'cases':cases,
                 'cv_download':'PASS','internal_links':len(internal),'internal_link_failures':0,
                 'external_links_for_manual_review':sorted(external),'status':'PASS'}
        (draft/'browser-qa.json').write_bytes(m.canonical(receipt))
        print(json.dumps(receipt,ensure_ascii=False,indent=2))
        print('BROWSER_QA=PASS')
    finally: server.shutdown(); thread.join(); server.server_close()

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('draft',type=Path)
    ap.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[1])
    ap.add_argument('--axe',type=Path,default=Path.home()/'Portfolio-Automation'/'portfolio-qa'/'node_modules'/'axe-core'/'axe.min.js')
    a=ap.parse_args(); run(a.repo,a.draft,a.axe)
