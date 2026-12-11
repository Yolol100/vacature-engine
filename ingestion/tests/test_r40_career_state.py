import json
import tempfile
import unittest
from pathlib import Path
from vacature_ingestion.source_batch import parse_page, run_batch, report, routes_for
from vacature_ingestion.career_state import DECLARATIONS, HYGRAPH_CAREERS

META = {"status":200,"content_type":"text/html; charset=utf-8"}
STATE = {"page":1,"cursor":None,"page_keys":[]}
POLICY = {"max_posting_age_days":"14","min_monthly_salary_eur":"3000",
          "target_role_families":"wordpress_ecosystem","language":"en"}
def task(url):
    return {"kind":"html","base_url":url,"source_ids":[DECLARATIONS[url][0]],"params":{}}
def body(url):
    h = DECLARATIONS[url][1]
    supporting = DECLARATIONS[url][2] or ""
    paragraph = "<p>"+supporting+"</p>"
    if url == "https://melapress.com/careers/":
        paragraph = ('<section class="wp-block-mls-block-current-vacancies">'
                     '<p class="mls-current-vacancies-not-found">'+supporting+'</p></section>')
    if url == HYGRAPH_CAREERS:
        return ('<div data-scroll-point="section-jobs-c88dea0d"><h3>'+h+'</h3>'
                '<div class="sc-745l0q-0 other">'+supporting+'</div></div>').encode()
    return ("<html><body><h2>"+h+"</h2>"+paragraph+"</body></html>").encode()
URL = "https://www.elegantthemes.com/careers/"
class CareerStateTests(unittest.TestCase):
    def parse(self, raw=None, t=None, url=URL, meta=None, state=None):
        return parse_page(t or task(URL),url,raw if raw is not None else body(URL),
                          meta if meta is not None else META,state if state is not None else STATE)
    def test_exact_registered_declarations(self):
        for u in DECLARATIONS:
            with self.subTest(u=u):
                x=self.parse(body(u),task(u),u)
                self.assertEqual(x["official_no_hiring_statement"]["source_id"],DECLARATIONS[u][0])
                self.assertFalse(x["listing"])
                self.assertFalse(x["complete"])
                self.assertFalse(x["official_no_hiring_statement"]["proves_complete_listing"])
                self.assertEqual(x["records"],0)
    def test_additional_declarations_are_observations_only(self):
        for u in ("https://melapress.com/careers/",
                  "https://www.wpbeaverbuilder.com/jobs/"):
            with self.subTest(url=u):
                raw = body(u)
                x = self.parse(raw, task(u), u)
                obs = x["official_no_hiring_statement"]
                self.assertFalse(obs["proves_complete_listing"])
                self.assertFalse(obs["employer_exclusion"])
                self.assertFalse(x["listing"])
                self.assertFalse(x["complete"])
                self.assertNotIn("official_no_hiring_statement",
                    self.parse(b'<div hidden>'+raw+b'</div>', task(u), u))
                self.assertNotIn("official_no_hiring_statement",
                    self.parse(raw+b'<a href="/careers/wp-dev/">WordPress Developer</a>', task(u), u))
        u = "https://melapress.com/careers/"
        self.assertNotIn("official_no_hiring_statement",
                         self.parse(b"<h2>Current vacancies</h2>", task(u), u))
        self.assertNotIn("official_no_hiring_statement",
                         self.parse(b"<h2>Current vacancies</h2><p>We currently have no open vacancies.</p>", task(u), u))
        self.assertNotIn("official_no_hiring_statement",
                         self.parse(body(u).replace(b'<p class=', b'<p hidden class='), task(u), u))

    def test_hygraph_only_observes_visible_jobs_section(self):
        u=HYGRAPH_CAREERS
        raw=body(u)
        cases=[raw.replace(b'data-scroll-point=',b'class='),
               raw.replace(b'sc-745l0q-0',b'talent-pool'),
               raw.replace(b'<div class=',b'<div hidden class='),
               raw.replace(b'open positions.',b'open positions. Browse our jobs'),
               raw+raw,
               raw[:-6]+b'<a href="/o/engineer">Engineer</a></div>',
               raw+b'<script type="application/ld+json">{"@type":"JobPosting","title":"Engineer"}</script>']
        for case in cases:
            with self.subTest(case=case):
                self.assertNotIn("official_no_hiring_statement",self.parse(case,task(u),u))

    def test_wrong_source(self):
        t=task(URL);t["source_ids"]=["different-company"]
        self.assertNotIn("official_no_hiring_statement",self.parse(t=t))
    def test_other_url(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(url="https://example.org/careers/"))
    def test_status(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(meta={**META,"status":503}))
    def test_content_type(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(meta={**META,"content_type":"application/json"}))
    def test_second_page(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(state={**STATE,"page":2}))
    def test_hidden(self):
        for a in ('hidden','aria-hidden="true"','style="display:none"'):
            raw=('<div '+a+'><h2>No Open Positions</h2><p>We don\'t have any open positions at this time</p></div>').encode()
            self.assertNotIn("official_no_hiring_statement",self.parse(raw))
    def test_script(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(b'<script><h2>No Open Positions</h2></script>'))
    def test_missing_support(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(b"<h2>No Open Positions</h2>"))
    def test_generic_text(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(b"<p>No Open Positions. We don't have any open positions at this time</p>"))
    def test_active_role(self):
        x=self.parse(body(URL)+b'<a href="/careers/wordpress-developer">WordPress Developer</a>')
        self.assertNotIn("official_no_hiring_statement",x)
        self.assertTrue(x["listing"])
        self.assertEqual(len(x["candidates"]),1)
    def test_jobposting_other_role(self):
        raw=body(URL)+b'<script type="application/ld+json">{"@type":"JobPosting","title":"Accountant"}</script>'
        x=self.parse(raw)
        self.assertNotIn("official_no_hiring_statement",x)
        self.assertEqual(x["records"],1)
    def test_next(self):
        self.assertNotIn("official_no_hiring_statement",self.parse(body(URL)+b'<a rel="next" href="?page=2">Next</a>'))
    def test_checkpoint_report_no_false_completion(self):
        p=routes_for([{"source_id":DECLARATIONS[URL][0],"source_name":"Example",
                       "source_type":"employer_direct","base_url":URL,
                       "access_mode":"official_careers","status":"active"}],[],POLICY)
        class Reader:
            def get(self,url):
                if url!=URL:raise AssertionError(url)
                return META,body(URL)
        with tempfile.TemporaryDirectory() as d:
            s=run_batch(p,Path(d)/"checkpoint.json",reader=Reader(),limit=1,page_cap=1)
            t=next(iter(s["tasks"].values()))
            self.assertEqual(t["status"],"page_only")
            self.assertEqual(t["reason"],"official_no_active_hiring_statement_observed")
            self.assertFalse(t["pages"][0]["listing_content"])
            x=report(p,s)
            self.assertEqual(x["coverage_claim"],"partial")
            self.assertEqual(x["verified_count"],0)
            self.assertEqual(len(x["sources"][0]["official_no_hiring_observations"]),1)
            self.assertFalse(x["sources"][0].get("pagination_complete",False))
