import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.source_batch import (
    StopScan, safe_url, safe_public_ipv4, routes_for, task_url, parse_page,
    initial_state, run_batch, report, PublicReader, digest,
)

POLICY={"max_posting_age_days":"7","min_monthly_salary_eur":"3000","target_role_families":"wordpress_ecosystem","language":"en"}
def row(sid, url, source_type="job_board", mode="public_web", status="active"):
    return {"source_id":sid,"source_name":sid,"source_type":source_type,"base_url":url,"access_mode":mode,"status":status}
def plan_for(*rows):
    return routes_for(list(rows),[],POLICY)
def record(n=1, **kwargs):
    return {"id":str(n),"title":"WordPress Developer","company":"Example","url":f"https://jobs.example.com/jobs/{n}",**kwargs}
def encoded(x):return json.dumps(x).encode()
class FixtureReader:
    def __init__(self,responses):
        self.responses=responses
        self.urls=[]
    def get(self,url):
        self.urls.append(url)
        r=self.responses.get(url)
        if isinstance(r,Exception):raise r
        if r is None:raise AssertionError("Unexpected request "+url)
        return {"status":200,"content_type":"application/json"},encoded(r) if not isinstance(r,bytes) else r

class SourceBatchTests(unittest.TestCase):
    def test_plan_all_active_and_user_excluded(self):
        p=plan_for(row("himalayas","https://himalayas.app/jobs"),row("google-jobs","https://www.google.com/search"),row("retired","https://old.example.com",status="retired"),row("generic-ats","https://ats.example.com","ats","official_ats"))
        self.assertEqual(len(p["sources"]),3)
        self.assertEqual(len(p["tasks"]),5)
        self.assertFalse(any("shopify" in json.dumps(t) for t in p["tasks"]))
        self.assertEqual({x["source_id"] for x in p["sources"]},{"himalayas","google-jobs","generic-ats"})
        self.assertEqual(p["sources"][1]["reason"],"user_excluded_google")
    def test_duplicate_live_source_fails(self):
        r=row("test","https://www.example.com/jobs")
        with self.assertRaises(ValueError):plan_for(r,r)
    def test_inactive_tenant_never_fetched_and_shared_route_deduped(self):
        r=row("greenhouse","https://boards.greenhouse.io","ats","official_ats")
        employer=row("company-test","https://www.example.com/jobs","employer_direct","official_careers")
        spec={"source_id":"greenhouse","adapter":"greenhouse","account":"trusted","options":{"registry_source_id":"company-test"}}
        p=routes_for([r,employer],[spec,spec],POLICY)
        self.assertEqual(len(p["tasks"]),1)
        self.assertEqual(set(p["tasks"][0]["source_ids"]),{"greenhouse","company-test"})
        self.assertFalse(routes_for([r],[spec],POLICY)["tasks"])
    def test_new_documented_feed_bindings(self):
        p=plan_for(row("devremotely-public-feed","https://devremotely.com/feed/jobs.json"),row("remowork-europe-rss","https://remowork.life/feeds/jobs?country=europe"),row("remoshift-open-api","https://remoshift.com/api/v1/jobs.open"))
        self.assertEqual({t["kind"] for t in p["tasks"]},{"jsonfeed","rss","remoshift"})
        self.assertEqual(len(p["tasks"]),11)
    def test_bad_urls(self):
        for url in ("http://example.com","https://user:pass@example.com","https://127.0.0.1/a","https://10.0.0.1","https://example.com:444","https://example.com/a?token=x","https://example.com/#a","https://host.local/","https://example.com/a\n"):
            with self.subTest(url=url),self.assertRaises(StopScan):safe_url(url)
    def test_mixed_public_private_dns_rejected(self):
        with patch("vacature_ingestion.source_batch.socket.getaddrinfo",return_value=[(2,1,6,"",("8.8.8.8",443)),(2,1,6,"",("127.0.0.1",443))]):
            with self.assertRaises(StopScan):safe_public_ipv4("example.com")
    def test_robots_denial_stops_before_page(self):
        reader=PublicReader()
        with patch.object(reader,"_raw",return_value=({"status":200,"content_type":"text/plain"},b"User-agent: *\nDisallow: /jobs\n")) as raw:
            with self.assertRaisesRegex(StopScan,"robots_disallow"):reader.get("https://example.com/jobs")
            self.assertEqual(raw.call_count,1)
    def test_robots_403_stops(self):
        reader=PublicReader()
        with patch.object(reader,"_raw",return_value=({"status":403,"content_type":"text/html"},b"")) as raw:
            with self.assertRaises(StopScan):reader.get("https://example.com/jobs")
            self.assertEqual(raw.call_count,1)
    def test_redirect_and_rate_denial_no_retry(self):
        for status in (302,429):
            reader=PublicReader()
            with patch.object(reader,"_raw",side_effect=[({"status":404},b""),({"status":status},b"")]) as raw:
                with self.assertRaises(StopScan):reader.get("https://example.com/jobs")
                self.assertEqual(raw.call_count,2)
    def test_himalayas_requires_empty_page_not_short(self):
        p=plan_for(row("himalayas","https://himalayas.app/jobs"))
        t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]];u=task_url(t,s)
        a=parse_page(t,u,encoded({"jobs":[record()]}),{},s)
        self.assertFalse(a["complete"]);self.assertEqual(a["next"],2)
        self.assertTrue(parse_page(t,u,encoded({"jobs":[]}),{},s)["complete"])
    def test_jobicy_cursor_preserved(self):
        p=plan_for(row("jobicy-api","https://jobicy.com/api/jobs"))
        t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        a=parse_page(t,task_url(t,s),encoded({"jobs":[record()],"nextCursor":"opaque+/="}),{},s)
        self.assertFalse(a["complete"]);self.assertEqual(a["next"],"opaque+/=")
        s.update(page=2,cursor=a["next"])
        self.assertIn("cursor=opaque%2B%2F%3D",task_url(t,s))
        with self.assertRaises(ValueError):parse_page(t,task_url(t,s),encoded({"jobs":[],"hasMore":True}),{},s)
    def test_repeated_page_blocked(self):
        p=plan_for(row("himalayas","https://himalayas.app/jobs"))
        t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]];u=task_url(t,s);raw=encoded({"jobs":[record()]})
        a=parse_page(t,u,raw,{},s);s["page_keys"].append(a["page_key"])
        with self.assertRaisesRegex(StopScan,"repeated_page"):parse_page(t,u,raw,{},s)
    def test_generic_page_not_coverage(self):
        p=plan_for(row("site","https://example.com/jobs"));t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        a=parse_page(t,t["base_url"],b"<html><h1>Careers</h1><a href='/privacy'>Privacy</a></html>",{},s)
        self.assertFalse(a["listing"]);self.assertFalse(a["complete"])
    def test_html_next_scope_and_discovery(self):
        p=plan_for(row("site","https://example.com/jobs"));t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        h=b'<a href="/jobs/123">WordPress Developer</a><link rel="next" href="https://evil.com/jobs?page=2">'
        a=parse_page(t,t["base_url"],h,{},s)
        self.assertEqual(len(a["candidates"]),1);self.assertIsNone(a["next"]);self.assertFalse(a["complete"])
        self.assertEqual(a["candidates"][0]["verification_status"],"discovery_only")
        self.assertEqual(a["candidates"][0]["url"],"https://example.com/jobs/123")
    def test_xml_entity_rejected(self):
        p=plan_for(row("remowork-europe-rss","https://remowork.life/feeds/jobs?country=europe"));t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        with self.assertRaises(StopScan):parse_page(t,t["base_url"],b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>',{},s)
    def test_checkpoint_and_cap_never_claim_complete(self):
        p=plan_for(row("himalayas","https://himalayas.app/jobs"),row("google-jobs","https://www.google.com/search"))
        t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]];u=task_url(t,s)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"checkpoint.json"
            f=FixtureReader({u:{"jobs":[record()]}})
            out=run_batch(p,path,reader=f,limit=1,workers=1,page_cap=1)
            self.assertEqual(out["tasks"][t["task_id"]]["status"],"partial")
            self.assertEqual(out["tasks"][t["task_id"]]["cursor"],2)
            self.assertEqual(out,json.loads(path.read_text(encoding="utf-8")))
            r=report(p,out)
            self.assertEqual(r["coverage_claim"],"partial");self.assertEqual(r["verified_count"],0)
            self.assertFalse(r["sources"][0]["pagination_complete"])
            changed=copy.deepcopy(p);changed["sources"][0]["base_url"]="https://other.com/"
            with self.assertRaises(ValueError):run_batch(changed,path,reader=f,limit=1)
    def test_finished_task_does_not_repeat_on_resume(self):
        p=plan_for(row("one","https://one.example.com/jobs"),row("two","https://two.example.com/jobs"))
        a,b=p["tasks"]
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            f=FixtureReader({a["base_url"]:b"<h1>Careers</h1>",b["base_url"]:b"<h1>Careers</h1>"})
            run_batch(p,path,reader=f,limit=1,workers=1)
            state=run_batch(p,path,reader=f,limit=1,workers=1)
            self.assertEqual(f.urls,[a["base_url"],b["base_url"]])
            self.assertEqual(len(state["tasks"]),2)
    def test_no_verified_matches_from_board(self):
        p=plan_for(row("himalayas","https://himalayas.app/jobs"));t=p["tasks"][0]
        state=initial_state(p);s=state["tasks"][t["task_id"]]
        a=parse_page(t,task_url(t,s),encoded({"jobs":[record(title="WooCommerce Developer and Shopify Developer")]}),{},s)
        self.assertTrue(a["candidates"][0]["shopify_mentioned"])
        self.assertEqual(a["candidates"][0]["verification_status"],"discovery_only")
        self.assertEqual(report(p,state)["shortlist"],[])
    def test_empty_plan_is_not_success(self):
        p=plan_for(row("google-jobs","https://www.google.com/search"))
        r=report(p,initial_state(p));self.assertEqual(r["coverage_claim"],"partial");self.assertEqual(r["source_counts"],{"not_reached":1})

    def test_role_key_not_shared_careers_page(self):
        from vacature_ingestion.source_batch import job_key
        a={"url":"https://example.com/careers","title":"WordPress Developer"}
        self.assertNotEqual(job_key(a),job_key(dict(a,title="WooCommerce Developer")))
        a={"url":"https://boards.greenhouse.io/tenant/jobs/123","title":"WordPress Developer"}
        self.assertEqual(job_key(a),job_key(dict(a,url="https://job-boards.greenhouse.io/tenant/jobs/123/apply")))
        self.assertNotEqual(job_key(a),job_key(dict(a,url="https://boards.greenhouse.io/tenant/jobs/124")))
    def test_retry_one_transient_not_denial(self):
        p=plan_for(row("site","https://example.com/jobs"))
        t=p["tasks"][0];u=t["base_url"]
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            f=FixtureReader({u:TimeoutError()})
            run_batch(p,path,reader=f,workers=1)
            run_batch(p,path,reader=f,workers=1,retry_transient=True)
            run_batch(p,path,reader=f,workers=1,retry_transient=True)
            self.assertEqual(f.urls,[u,u])
            path2=Path(td)/"denial.json"
            f=FixtureReader({u:StopScan("http_403")})
            run_batch(p,path2,reader=f,workers=1)
            run_batch(p,path2,reader=f,workers=1,retry_transient=True)
            self.assertEqual(f.urls,[u])
    def test_resume_from_saved_page(self):
        p=plan_for(row("himalayas","https://himalayas.app/jobs"))
        t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        first=task_url(t,s)
        s.update(page=2,cursor=2)
        second=task_url(t,s)
        self.assertNotEqual(first,second)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            f=FixtureReader({first:{"jobs":[record()]},second:{"jobs":[]}})
            run_batch(p,path,reader=f,workers=1,limit=1,page_cap=1)
            out=run_batch(p,path,reader=f,workers=1,limit=1,page_cap=1,resume_partial=True)
            self.assertEqual(f.urls,[first,second])
            self.assertEqual(out["tasks"][t["task_id"]]["status"],"complete_query")
    def test_exclusive_checkpoint_lock(self):
        p=plan_for(row("site","https://example.com/jobs"))
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            path.with_name(path.name+".lock").write_text("fixture")
            f=FixtureReader({})
            with self.assertRaises(FileExistsError):run_batch(p,path,reader=f)
            self.assertEqual(f.urls,[])
    def test_cli_requires_live_registry_access(self):
        from vacature_ingestion.source_batch import main
        from vacature_ingestion.registry_filter import RegistrySourceError
        with tempfile.TemporaryDirectory() as td, patch.dict("os.environ",{},clear=True):
            with self.assertRaises(RegistrySourceError):
                main(["--spreadsheet-id","fixture","--out-dir",td])

if __name__=="__main__":unittest.main()
