import json, subprocess, tempfile, unittest
from pathlib import Path
import portfolio as m

def put(root,p,data):
    m.write_file(root,p,data if isinstance(data,bytes) else data.encode())
def run(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.STDOUT)
def record(**changes):
    r={'id':'fictional-fellowship','category':'fellowship','title':'Fictional Fellowship',
       'organisation':'Example Organisation','date':'2027-01','status':'completed',
       'description':'Synthetic test only, never publish.','url':'https://example.org/fellowship'}
    r.update(changes); return r
def proposal(**changes):
    p={'schema':1,'operation':'new','milestone':record(),'replacements':[],
       'existing_claims_reviewed':True,'cv':{'action':'retain','reason':'Fictional test only.'}}
    p.update(changes); return p

class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name); self.repo=self.root/'repo'; self.repo.mkdir()
        run(self.repo,'init','-b','main'); run(self.repo,'config','user.name','Test'); run(self.repo,'config','user.email','test@example.invalid')
        run(self.repo,'remote','add','origin',m.EXPECTED_REMOTE)
        run(self.repo,'config','core.autocrlf','true')
        for page,path in m.PAGES.items():
            anchor={'home':'<section class="portfolio-contact"></section>',
                    'cv':'<h2 class="wp-block-heading">Download Curriculum Vitae</h2>'}.get(page,'</div><!-- .entry-content .clear -->')
            put(self.repo,path,'<html><head>stable</head>\r\n<main><p>Legacy ongoing</p>\r\n'+anchor+'\r\n</main><footer>stable</footer></html>')
        put(self.repo,m.LEDGER,m.canonical({'schema':1,'records':[]}))
        put(self.repo,m.PDF,b'%PDF-fictional')
        put(self.repo,'docs/asset.css','body {color:black}')
        run(self.repo,'add','.'); run(self.repo,'commit','-m','Synthetic baseline')
        self.base=m.identity(self.repo); self.input=self.root/'proposal.json'; self.dest=self.root/'draft'
    def tearDown(self): self.tmp.cleanup()
    def prepare(self,p=None,dest=None):
        self.input.write_bytes(m.canonical(p or proposal()))
        return m.prepare(self.repo,self.input,dest or self.dest)
    def mock_qa(self, dest, result):
        # Unit-test fixture only; actual browser QA is separately run on real HTML.
        (dest/'browser-qa.json').write_bytes(m.canonical({'receipt_sha256':result['receipt_sha256'],
          'status':'PASS','passed_cases':32,'cv_download':'PASS','internal_link_failures':0,
          'cases':[{'page':page,'width':width,'status':'PASS','violations':0,'incomplete':0}
          for page in m.PAGES for width in (375,768,1024,1440)]}))
    def test_new_records_routes_and_stable_design(self):
        result=self.prepare()
        self.assertEqual(set(result['changed']),{m.LEDGER,*[m.PAGES[p] for p in m.ROUTES['fellowship']]})
        for page,path in m.PAGES.items():
            before=m.tracked(self.repo,self.base,path); after=(self.dest/'candidate'/path).read_bytes()
            self.assertEqual(b'Fictional Fellowship' in after,page in m.ROUTES['fellowship'])
            self.assertEqual(before.split(b'<main>')[0],after.split(b'<main>')[0])
            self.assertEqual(before.split(b'</main>')[1],after.split(b'</main>')[1])
        self.assertEqual(m.identity(self.repo),self.base)
        self.assertEqual((self.dest/'candidate'/m.PDF).read_bytes(),(self.repo/m.PDF).read_bytes())
    def test_exact_receipt_required_and_local_only_apply(self):
        result=self.prepare()
        with self.assertRaises(m.Invalid): m.apply(self.repo,self.dest,'wrong')
        self.assertEqual(m.identity(self.repo),self.base)
        self.mock_qa(self.dest,result)
        out=m.apply(self.repo,self.dest,result['receipt_sha256'])
        self.assertEqual(out['publication'],'NOT_STARTED')
        self.assertEqual(m.gittext(self.repo,'rev-parse','HEAD'),self.base)
        self.assertEqual(set(m.gittext(self.repo,'diff','--name-only').splitlines()),set(result['changed']))
    def test_apply_requires_bound_qa(self):
        result=self.prepare()
        with self.assertRaises(OSError): m.apply(self.repo,self.dest,result['receipt_sha256'])
        self.mock_qa(self.dest,{'receipt_sha256':'another-draft'})
        with self.assertRaises(m.Invalid): m.apply(self.repo,self.dest,result['receipt_sha256'])
        self.assertEqual(m.identity(self.repo),self.base)
    def test_detect_modified_draft_and_diff(self):
        self.prepare()
        p=self.dest/'candidate'/m.PAGES['experience']; p.write_bytes(p.read_bytes()+b'tamper')
        with self.assertRaises(m.Invalid): m.verify(self.repo,self.dest)
        self.assertEqual(m.identity(self.repo),self.base)
    def test_bad_link_and_markup_rejected(self):
        for changes in ({'url':'https://user:secret@example.org/'},{'url':'http://example.org/'},{'description':'<script>alert(1)</script>'},{'description':'Email example@example.org'}):
            with self.subTest(changes=changes),self.assertRaises(m.Invalid): m.validate_record(record(**changes))
    def test_unreviewed_and_legacy_without_replacement_rejected(self):
        for p in [proposal(existing_claims_reviewed=False),proposal(operation='update-existing')]:
            with self.assertRaises(m.Invalid): self.prepare(p)
    def test_existing_claim_edited_only_inside_main(self):
        result=self.prepare(proposal(operation='update-existing',replacements=[{'page':'experience','old':'Legacy ongoing','new':'Legacy completed'}]))
        s=(self.dest/'candidate'/m.PAGES['experience']).read_text()
        self.assertIn('Legacy completed',s); self.assertNotIn('Legacy ongoing',s)
        self.assertIn(m.PAGES['experience'],result['changed'])
    def test_replacement_must_be_unique(self):
        with self.assertRaises(m.Invalid):
            self.prepare(proposal(operation='update-existing',replacements=[{'page':'experience','old':'not present','new':'revised'}]))
    def test_update_managed_rerenders_without_duplicates(self):
        a=self.prepare(); self.mock_qa(self.dest,a); m.apply(self.repo,self.dest,a['receipt_sha256'])
        run(self.repo,'add','.'); run(self.repo,'commit','-m','Synthetic first update')
        b=self.root/'draft2'
        self.prepare(proposal(operation='update-managed',milestone=record(title='Revised Fictional Fellowship')),b)
        s=(b/'candidate'/m.PAGES['experience']).read_text()
        self.assertEqual(s.count(m.START),1); self.assertEqual(s.count('Revised Fictional Fellowship'),2) # title and link
        self.assertNotIn('>Fictional Fellowship —',s)
    def test_dirty_baseline_rejected(self):
        (self.repo/'docs/asset.css').write_text('changed')
        with self.assertRaises(m.Invalid): self.prepare()
    def test_private_draft_cannot_be_in_repo(self):
        with self.assertRaises(m.Invalid): self.prepare(dest=self.repo/'draft')
    def test_review_diff_tamper_rejected(self):
        self.prepare(); (self.dest/'review.diff').write_text('changed')
        with self.assertRaises(m.Invalid): m.verify(self.repo,self.dest)
    def test_changed_base_rejected(self):
        self.prepare(); put(self.repo,'docs/asset.css','new'); run(self.repo,'add','.'); run(self.repo,'commit','-m','new baseline')
        with self.assertRaises(m.Invalid): m.verify(self.repo,self.dest)
if __name__=='__main__': unittest.main()
