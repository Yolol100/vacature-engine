"""Official listing evidence must not be confused with a matching vacancy."""
import tempfile
import unittest
from pathlib import Path
from vacature_ingestion.career_listing import BINDINGS, official_role_cards
from vacature_ingestion.source_batch import parse_page, routes_for, run_batch, report

META={"status":200,"content_type":"text/html; charset=utf-8"}
STATE={"page":1,"cursor":None,"page_keys":[]}
W="https://inside.wpriders.com/careers/"
P="https://pressable.com/careers/"
POLICY={"max_posting_age_days":"14","min_monthly_salary_eur":"3000",
        "target_role_families":"wordpress_ecosystem","language":"en"}


def task(u):
    return {"kind":"html","base_url":u,"source_ids":[BINDINGS[u][0]],"params":{}}


def wcard(title, href="/careers/fixture-role/", extra=""):
    return ('<div class="careers-main-items"><div class="careercardbig">'
            '<a class="careercardbig-con-title" href="'+href+'" '+extra+'>'
            +title+'</a></div></div>').encode()


def pcard(title, href="/careers/fixture-role/", status="Open position", extra=""):
    return ('<div class="job-listings-container"><a class="job-listing" href="'+href+'" '+extra+'>'
            '<h2 class="job-title" class="content-heading">'+title+'</h2>'
            '<span class="tag status-open">'+status+'</span></a></div>').encode()


class OfficialListingTests(unittest.TestCase):
    def parse(self, u, raw, t=None, meta=None, state=None):
        return parse_page(t or task(u),u,raw,meta or META,state or STATE)

    def test_real_card_outside_scope_counts_content_not_candidate(self):
        for u,raw in [(W,wcard("Growth Marketer")), (P,pcard("Business Development Representative"))]:
            with self.subTest(u=u):
                r=self.parse(u,raw)
                self.assertEqual(r["records"],1)
                self.assertTrue(r["listing"])
                self.assertFalse(r["complete"])
                self.assertEqual(r["candidates"],[])

    def test_no_duplicate_existing_wordpress_candidate(self):
        for u, raw in [(W,wcard("WordPress Developer")), (P,pcard("WordPress Developer"))]:
            r=self.parse(u,raw)
            self.assertEqual(r["records"],1)
            self.assertEqual(len(r["candidates"]),1)
            self.assertEqual(r["candidates"][0]["verification_status"],"discovery_only")

    def test_foreign_query_generic_hidden_and_conflicting_cards(self):
        for u,make in [(W,wcard),(P,pcard)]:
            for raw in (make("Sales",href="https://unrelated.example/careers/foo/"),
                        make("Sales",href="/careers/"),
                        make("Sales",href="/careers/foo/?token=fixture"),
                        make("Sales",href="/careers/foo/#apply"),
                        make("Sales",extra="hidden"),
                        b'<div aria-hidden="true">'+make("Sales")+b'</div>',
                        make("Sales")+make("Another Role"),
                        b'<a href="/careers/fixture-role/">Sales</a>'):
                with self.subTest(u=u,raw=raw):
                    self.assertEqual(official_role_cards(task(u),u,raw,META,STATE),[])
        self.assertEqual(official_role_cards(task(P),P,pcard("Sales",status="Closed"),META,STATE),[])

    def test_exact_binding_and_successful_first_page_required(self):
        raw=wcard("Sales")
        for t,u,meta,state in [(dict(task(W),source_ids=["another"]),W,META,STATE),
                (dict(task(W),params={"x":1}),W,META,STATE),
                (task(W),W+"?page=2",META,STATE),
                (task(W),W,dict(META,status=403),STATE),
                (task(W),W,dict(META,content_type="application/json"),STATE),
                (task(W),W,META,dict(STATE,page=2))]:
            self.assertEqual(official_role_cards(t,u,raw,meta,state),[])

    def test_checkpoint_content_partial_and_no_verification(self):
        p=routes_for([{"source_id":BINDINGS[u][0],"source_name":BINDINGS[u][1],
                       "source_type":"employer_direct","base_url":u,
                       "access_mode":"official_careers","status":"active"} for u in (W,P)],[],POLICY)
        class Reader:
            def get(self,u):
                return META,{W:wcard("Sales"),P:pcard("Sales")}[u]
        with tempfile.TemporaryDirectory() as d:
            s=run_batch(p,Path(d)/"checkpoint.json",reader=Reader(),limit=2,page_cap=1)
            r=report(p,s)
            self.assertEqual(r["source_counts"],{"checked_content":2})
            self.assertEqual(r["verified_count"],0)
            self.assertEqual(r["shortlist"],[])
            self.assertTrue(all(not x["pagination_complete"] for x in r["sources"]))
            self.assertEqual(r["coverage_claim"],"partial")


if __name__=="__main__":
    unittest.main()
