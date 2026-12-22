"""Offline portfolio update builder. No network requests, commits or pushes."""
from __future__ import annotations
import argparse, datetime as dt, difflib, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from urllib.parse import urlsplit

PAGES = {name: ('docs/index.html' if name == 'home' else f'docs/{name}/index.html')
         for name in ['home','about-me','research','projects','technical-skills','experience','cv','contact']}
ROUTES = {
    'employment': ('home','about-me','experience','cv'),
    'fellowship': ('about-me','experience','cv'),
    'project': ('home','projects','cv'),
    'publication': ('research','cv'),
    'qualification': ('home','about-me','cv'),
    'certification': ('technical-skills','cv'),
    'award': ('about-me','experience','cv'),
    'professional-link': ('contact',),
}
STATUSES = {
    'employment': {'appointed','ongoing','ended'},
    'fellowship': {'ongoing','completed'},
    'project': {'in development','prototype','tested','completed','released'},
    'publication': {'published','accepted'},
    'qualification': {'completed','awarded'},
    'certification': {'awarded','completed'},
    'award': {'awarded'},
    'professional-link': {'active'},
}
LEDGER = 'maintenance/records.json'
PDF = 'docs/wp-content/uploads/2026/12/Portfolio_CV_Privacy_Review.pdf'
START = '<!-- portfolio-maintenance:begin -->'
END = '<!-- portfolio-maintenance:end -->'
ALLOWED = set(PAGES.values()) | {LEDGER, PDF}
EXPECTED_REMOTE = 'https://github.com/buriro-ezekia/portfolio.git'
MAIN = re.compile(r'<main\b[^>]*>[\s\S]*?</main>', re.I)
FLAG = re.compile(r'\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|\b(?:password|api.key|access.token|passport.number|referee.phone)\s*[:=]', re.I)
class Invalid(ValueError): pass

def need(condition, message):
    if not condition: raise Invalid(message)

def sha(data): return hashlib.sha256(data).hexdigest()
def canonical(obj): return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)+'\n').encode('utf-8')
def read_json(path): return json.loads(path.read_text(encoding='utf-8-sig'))
def git(repo,*args): return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.PIPE)
def gittext(repo,*args): return git(repo,*args).decode('utf-8').strip()
def tracked(repo,base,path): return git(repo,'show',base+':'+path)
def identity(repo):
    need(gittext(repo,'remote','get-url','origin') in {EXPECTED_REMOTE, 'git@github.com:buriro-ezekia/portfolio.git'},'Unexpected repository origin.')
    need(gittext(repo,'branch','--show-current')=='main','Run from the clean main checkout.')
    need(gittext(repo,'status','--porcelain','--untracked-files=all')=='','Working tree is not clean. Review existing changes first.')
    return gittext(repo,'rev-parse','HEAD')
def external_dir(repo,path):
    path=path.resolve()
    need(path != repo and repo not in path.parents,'Draft and evidence must be outside the Git repository.')
    return path

def text(value,label,limit=1200,blank=False):
    need(isinstance(value,str) and (blank or value.strip()) and value==value.strip() and len(value)<=limit,label+' is invalid.')
    need(not re.search(r'[<>\x00-\x1f]',value) and not FLAG.search(value),label+' contains markup, controls or a privacy-pattern flag.')
    return value

def validate_record(r):
    need(isinstance(r,dict) and set(r)=={'id','category','title','organisation','date','status','description','url'},'Unexpected/missing milestone fields.')
    need(isinstance(r['id'],str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{2,63}',r['id']),'Invalid stable milestone ID.')
    cat=r['category']; need(isinstance(cat,str) and cat in ROUTES,'Unknown milestone category.')
    for k,m in [('title',180),('organisation',180),('description',1200)]: text(r[k],k,m,blank=k=='organisation')
    need(r['status'] in STATUSES[cat],'Status is invalid for category.')
    need(isinstance(r['date'],str) and re.fullmatch(r'\d{4}-\d{2}(?:-\d{2})?',r['date']),'Use YYYY-MM or YYYY-MM-DD.')
    dt.date.fromisoformat(r['date'] if len(r['date'])==10 else r['date']+'-01')
    url=text(r['url'],'url',500,blank=True)
    if url:
        u=urlsplit(url)
        need(u.scheme=='https' and bool(u.hostname) and not (u.username or u.password or u.query or u.fragment) and u.port in (None,443) and not any(c.isspace() for c in url),'Use a clean public HTTPS URL without credentials, query or fragment.')
        need(u.hostname!='localhost' and '.' in u.hostname and not re.fullmatch(r'[\d.]+',u.hostname),'URL must use a public hostname.')
    if cat=='professional-link': need(bool(url),'A professional link requires its URL.')
    return r

def ledger(raw):
    data=json.loads(raw); need(set(data)=={'schema','records'} and data['schema']==1 and isinstance(data['records'],list),'Invalid records ledger.')
    rows=[validate_record(r) for r in data['records']]
    need(len({r['id'] for r in rows})==len(rows),'Duplicate milestone ID in ledger.')
    return rows

def main_of(source):
    m=list(MAIN.finditer(source)); need(len(m)==1,'Expected one main element.'); return m[0]

def strip_managed(main):
    a,b=main.count(START),main.count(END)
    need(a==b and a<=1,'Invalid managed section markers.')
    if a:
        start=main.index(START); end=main.index(END)+len(END)
        need(start<end-len(END),'Misordered managed markers.')
        newline='\r\n' if '\r\n' in main else '\n'
        if main[end:end+len(newline)]==newline: end+=len(newline)
        return main[:start]+main[end:]
    return main

def escaped(s): return html.escape(s,quote=False)
def replace_text(main,old,new):
    old,new=escaped(old),escaped(new)
    pattern=re.compile(r'(?<=>)[^<>]+(?=<)')
    matches=[m for m in pattern.finditer(main) if old in m.group()]
    need(len(matches)==1 and matches[0].group().count(old)==1,'Replacement must match exactly one main-content text node.')
    m=matches[0]; return main[:m.start()]+m.group().replace(old,new,1)+main[m.end():]

def render(records, page, nl):
    rows=sorted((r for r in records if page in ROUTES[r['category']]), key=lambda r:(r['date'],r['id']),reverse=True)
    if not rows: return ''
    home=page=='home'; head='h2' if home else 'h2 class="wp-block-heading"'
    parts=[START, '<section class="portfolio-section">' if home else '<section class="portfolio-maintained-updates">',f'<{head}>Professional updates</h2>']
    for r in rows:
        label=r['title']+(' — '+r['organisation'] if r['organisation'] else '')
        parts.append(f'<h3 class="wp-block-heading">{escaped(label)}</h3>')
        parts.append(f'<p class="wp-block-paragraph"><strong>{escaped(r["status"].capitalize())} | {escaped(r["date"])}</strong></p>')
        parts.append(f'<p class="wp-block-paragraph">{escaped(r["description"])}</p>')
        if r['url']: parts.append(f'<p class="wp-block-paragraph"><a href="{html.escape(r["url"],quote=True)}">View {escaped(r["title"])}</a></p>')
    parts.extend(['</section>',END,''])
    return nl.join(parts)

def modify(source,page,records,replacements):
    m=main_of(source); main=strip_managed(m.group())
    for op in replacements:
        if op['page']==page: main=replace_text(main,op['old'],op['new'])
    nl='\r\n' if '\r\n' in main else '\n'
    block=render(records,page,nl)
    if block:
        anchor={'home':'<section class="portfolio-contact">','cv':'<h2 class="wp-block-heading">Download Curriculum Vitae</h2>'}.get(page,'</div><!-- .entry-content .clear -->')
        need(main.count(anchor)==1,'Managed section anchor missing or ambiguous: '+page)
        main=main.replace(anchor,block+anchor,1)
    return source[:m.start()]+main+source[m.end():]

def plan_validate(plan,rows):
    need(isinstance(plan,dict) and set(plan)=={'schema','operation','milestone','replacements','existing_claims_reviewed','cv'},'Invalid proposal schema.')
    need(plan['schema']==1 and plan['existing_claims_reviewed'] is True,'Review existing claims before preparing.')
    r=validate_record(plan['milestone']); operation=plan['operation']; previous=[x for x in rows if x['id']==r['id']]
    need(operation in ('new','update-managed','update-existing'),'Unknown operation.')
    if operation=='update-managed':
        need(len(previous)==1 and previous[0]['category']==r['category'],'Managed updates require same existing ID and category.')
    else: need(not previous,'Use update-managed for an existing ledger ID.')
    replacements=plan['replacements']; need(isinstance(replacements,list),'Replacements must be a list.')
    if operation=='update-existing': need(bool(replacements),'Existing claims require explicit replacements to prevent contradictory wording.')
    if operation=='new': need(not replacements,'Use update-existing to revise legacy content.')
    for item in replacements:
        need(isinstance(item,dict) and set(item)=={'page','old','new'} and item['page'] in PAGES,'Invalid replacement.')
        text(item['old'],'old text',2000); text(item['new'],'new text',2000)
        need(item['old']!=item['new'],'Replacement is a no-op.')
    cv=plan['cv']; need(isinstance(cv,dict) and cv.get('action') in ('retain','replace'),'Record the CV decision.')
    if cv['action']=='retain':
        need(set(cv)=={'action','reason'},'Invalid retain decision.'); text(cv['reason'],'CV retain reason',500)
    else:
        need(set(cv)=={'action','path','reviewed'} and cv['reviewed'] is True and isinstance(cv['path'],str) and cv['path'],'Review the replacement PDF first.')
    return sorted([x for x in rows if x['id']!=r['id']]+[r],key=lambda x:x['id'])

def pdf_check(path):
    need(path.is_file() and path.suffix.lower()=='.pdf' and path.read_bytes().startswith(b'%PDF-'),'CV must be a valid PDF file.')
    def tool(*args):
        return subprocess.check_output([*args,str(path)],stderr=subprocess.STDOUT).decode('utf-8',errors='replace')
    info=tool('pdfinfo'); fonts=tool('pdffonts'); embeds=tool('pdfdetach','-list')
    need(re.search(r'^Pages:\s+[123]\s*$',info,re.M) and re.search(r'^Page size:.*\(A4\)',info,re.M),'CV must be A4 and no longer than three pages.')
    need(re.search(r'^Encrypted:\s+no',info,re.M) and re.search(r'^JavaScript:\s+no',info,re.M),'CV must not be encrypted or contain JavaScript.')
    need(re.search(r'^0 embedded files',embeds,re.M),'CV contains an embedded attachment.')
    font_rows=[x for x in fonts.splitlines()[2:] if x.strip()]
    need(font_rows and all('TimesNewRoman' in x and re.search(r'\byes\s+(?:yes|no)\s+(?:yes|no)\s+\d+\s+\d+\s*$',x) for x in font_rows),'Expected only embedded genuine Times New Roman fonts.')
    return path.read_bytes()

def files_at(repo,base):
    paths=git(repo,'ls-tree','-r','--name-only','-z',base,'docs',LEDGER).decode().split('\0')
    need(all(p.startswith('docs/') or p==LEDGER for p in paths if p),'Unexpected tracked path.')
    return {p:tracked(repo,base,p) for p in paths if p}

def manifest(files): return {p:sha(b) for p,b in sorted(files.items())}
def write_file(root,p,content):
    dest=root/p; dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(content)

def prepare(repo,proposal,dest):
    base=identity(repo); dest=external_dir(repo,dest)
    need(not dest.exists(),'Destination must be a new directory.')
    original=files_at(repo,base); need(ALLOWED<=set(original),'Baseline pages, PDF or ledger missing.')
    plan=read_json(proposal); rows=plan_validate(plan,ledger(original[LEDGER]))
    candidate=dict(original); candidate[LEDGER]=canonical({'schema':1,'records':rows})
    for page,path in PAGES.items():
        candidate[path]=modify(original[path].decode('utf-8'),page,rows,plan['replacements']).encode('utf-8')
    cv=plan['cv']
    if cv['action']=='replace':
        candidate[PDF]=pdf_check(external_dir(repo,Path(cv['path'])))
        need(candidate[PDF]!=original[PDF],'Replacement CV is identical.')
    changed=sorted(p for p in original if original[p]!=candidate[p])
    need(changed and set(changed)<=ALLOWED,'No change or non-allowlisted modification.')
    report=[]
    for p in changed:
        if p==PDF: report.append(f'PDF {sha(original[p])} -> {sha(candidate[p])}\n')
        else:
            report.extend(difflib.unified_diff(original[p].decode().splitlines(True),candidate[p].decode().splitlines(True),fromfile='before/'+p,tofile='after/'+p,n=2))
    diff=''.join(report).encode('utf-8')
    dest.mkdir(parents=True)
    for p,b in candidate.items(): write_file(dest/'candidate',p,b)
    receipt={'schema':1,'base':base,'changed':changed,'baseline':manifest(original),'candidate':manifest(candidate),
             'review_diff_sha256':sha(diff),'milestone_id':plan['milestone']['id'],'cv_action':cv['action']}
    (dest/'review.diff').write_bytes(diff)
    (dest/'receipt.json').write_bytes(canonical(receipt))
    return verify(repo,dest)

def verify(repo,dest):
    dest=external_dir(repo,dest); raw=(dest/'receipt.json').read_bytes(); receipt=json.loads(raw)
    need(identity(repo)==receipt['base'],'Base changed; regenerate proposal.')
    old=files_at(repo,receipt['base']); need(manifest(old)==receipt['baseline'],'Baseline hash mismatch.')
    root=dest/'candidate'; files=list(root.rglob('*'))
    need(not any(p.is_symlink() for p in files),'Unexpected symbolic link in draft.')
    candidate={p.relative_to(root).as_posix():p.read_bytes() for p in files if p.is_file()}
    need(set(candidate)==set(old) and manifest(candidate)==receipt['candidate'],'Candidate file integrity mismatch.')
    need(sha((dest/'review.diff').read_bytes())==receipt['review_diff_sha256'],'Review diff integrity mismatch.')
    changes=sorted(p for p in old if old[p]!=candidate[p]); need(changes==receipt['changed'] and set(changes)<=ALLOWED,'Changed file inventory mismatch.')
    rows=ledger(candidate[LEDGER])
    for page,path in PAGES.items():
        before,after=old[path].decode(),candidate[path].decode()
        b,a=main_of(before),main_of(after)
        need(before[:b.start()]==after[:a.start()] and before[b.end():]==after[a.end():],'Content outside main changed: '+page)
        expected=render(rows,page,'\r\n' if '\r\n' in a.group() else '\n')
        if expected:
            need(expected in a.group() and a.group().count(START)==a.group().count(END)==1,'Managed content mismatch: '+page)
        else: need(START not in a.group() and END not in a.group(),'Unexpected managed content: '+page)
    return {'receipt_sha256':sha(raw),'base':receipt['base'],'changed':changes,'cv_action':receipt['cv_action'],'verification':'PASS'}

def apply(repo,dest,approval):
    result=verify(repo,dest); need(approval==result['receipt_sha256'],'Approval must match the exact reviewed receipt SHA-256.')
    qa=read_json(dest/'browser-qa.json')
    expected={(name,width) for name in PAGES for width in (375,768,1024,1440)}
    cases=qa.get('cases',[])
    need(qa.get('receipt_sha256')==approval and qa.get('status')=='PASS' and qa.get('passed_cases')==32 and
         qa.get('cv_download')=='PASS' and qa.get('internal_link_failures')==0 and len(cases)==32 and
         {(c['page'],c['width']) for c in cases}==expected and
         all(c['status']=='PASS' and c['violations']==c['incomplete']==0 for c in cases),
         'Passing browser QA bound to this exact draft is required.')
    receipt=read_json(dest/'receipt.json')
    need(sha((dest/'receipt.json').read_bytes())==approval,'Review receipt changed during application.')
    # No commit, push, external transmission or WordPress changes. Restore on write error.
    old=files_at(repo,result['base']); changed=result['changed']; written=[]; working={}
    try:
        for p in changed:
            target=repo/p
            need(target.is_file() and not target.is_symlink(),'Working copy differs: '+p)
            working[p]=target.read_bytes()
            # Git compares canonical blobs; Windows may legitimately check out CRLF.
            need(working[p]==old[p] or (p!=PDF and working[p].replace(b'\r\n',b'\n')==old[p]),'Working copy differs: '+p)
        for p in changed:
            target=repo/p; data=(dest/'candidate'/p).read_bytes()
            need(sha(data)==receipt['candidate'][p],'Draft changed during application.')
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as tmp:
                tmp.write(data); name=tmp.name
            try: os.replace(name,target)
            finally:
                if os.path.exists(name): os.unlink(name)
            written.append(p)
        # Check write scope before allowing the subsequent human-controlled Git commit.
        actual=set(gittext(repo,'diff','--name-only').splitlines())
        need(actual==set(changed),'Unexpected working tree diff.')
    except Exception:
        for p in written: (repo/p).write_bytes(working[p])
        raise
    return dict(result,application='LOCAL_WORKTREE_ONLY',publication='NOT_STARTED')

def cli():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[1])
    sub=p.add_subparsers(dest='command',required=True)
    q=sub.add_parser('prepare'); q.add_argument('proposal',type=Path); q.add_argument('destination',type=Path)
    q=sub.add_parser('verify'); q.add_argument('destination',type=Path)
    q=sub.add_parser('apply'); q.add_argument('destination',type=Path); q.add_argument('--approve',required=True)
    args=p.parse_args(); repo=args.repo.resolve()
    try:
        if args.command=='prepare': result=prepare(repo,external_dir(repo,args.proposal),args.destination)
        elif args.command=='verify': result=verify(repo,args.destination)
        else: result=apply(repo,args.destination.resolve(),args.approve)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (Invalid,ValueError,OSError,subprocess.CalledProcessError,KeyError,TypeError) as error:
        print('MAINTENANCE_BLOCKED: '+str(error),file=sys.stderr); return 1
    return 0
if __name__=='__main__': raise SystemExit(cli())
