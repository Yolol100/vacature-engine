import copy
import hashlib
import json
import ssl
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
        self.assertEqual(p["sources"][1]["reason"],"retired_by_user")
    def test_retired_providers_cannot_be_planned_as_generic_html(self):
        p=plan_for(*(row(sid,"https://example.com/jobs") for sid in
                     ("google-jobs","serpapi","searxng")))
        self.assertEqual(p["tasks"],[])
        result=report(p,initial_state(p))
        self.assertEqual(len(result["active_source_ids"]),3)
        self.assertTrue(all(s["status"]=="not_reached" and s["reason"]=="retired_by_user"
                            for s in result["sources"]))
        self.assertFalse(result["review_complete"])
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
        for url in ("http://example.com","https://user:pass@example.com","https://@example.com/jobs","https://:@example.com/jobs","https://127.0.0.1/a","https://10.0.0.1","https://example.com:444","https://example.com/a?token=x","https://example.com/#a","https://host.local/","https://example.com/a\n"):
            with self.subTest(url=url),self.assertRaises(StopScan):safe_url(url)
    def test_encoded_credential_query_keys_rejected_before_network(self):
        for query in ("%74oken=secret","api%5Fkey=secret","%41UTH=secret","access%5ftoken=secret","token","ok=1&%73ecret=x","token%5B%5D=secret","api%5Fkey%5Bnested%5D=secret","%61uth%5B0%5D=x","token%00=secret","ok=1;api_key%5B%5D=x","access-token=x","api.key=x"):
            with self.subTest(query=query),self.assertRaises(StopScan):
                safe_url("https://example.com/jobs?"+query)
        for query in ("client_secret=x","refresh_token=x","authorization=Bearer+x",
                      "oauth_token=x","X-Amz-Credential=x","apiKey=x","clientSecret=x",
                      "AWSAccessKeyId=x","signature=x","access_key=x","private_key=x",
                      "id_token=x","x-api-key=x","oauth_code=x","code_verifier=x",
                      "x-functions-key=x","webhook_secret=x","cookie=x"):
            with self.subTest(query=query),self.assertRaises(StopScan):
                safe_url("https://example.com/jobs?"+query)
        safe_url("https://example.com/jobs?job_id=123&keyword=api%5Fkey&job_key=public-id")
        reader=PublicReader()
        with patch.object(reader,"_raw") as raw:
            with self.assertRaises(StopScan):
                reader.get("https://example.com/jobs?%74oken=secret")
            raw.assert_not_called()

    def test_nested_credentials_never_reach_public_reader(self):
        reader=PublicReader()
        for query in ("params%5Bclient_secret%5D=synthetic",
                      "params%5BapiKey%5D=synthetic",
                      "params%5Bapi%5D%5Bkey%5D=synthetic",
                      "request[oauth][refresh_token]=synthetic"):
            with self.subTest(query=query),patch.object(reader,"_raw") as raw:
                with self.assertRaises(StopScan):
                    reader.get("https://example.com/jobs?"+query)
                raw.assert_not_called()
        safe_url("https://example.com/jobs?job[id]=123&filter[category]=wordpress")

    def test_query_navigation_is_not_source_bound_job_evidence(self):
        p=plan_for(row("site","https://example.com/jobs"))
        t=p["tasks"][0]; s=initial_state(p)["tasks"][t["task_id"]]
        raw=b"""<a href="/jobs?category=wordpress">WordPress Developer</a>
        <a href="/jobs?%73earch=developer">WordPress Developer</a>
        <a href="/jobs?filters%5Bcategory%5D=wordpress">WordPress Engineer</a>
        <a href="/jobs?q=wordpress">WordPress Developer</a>
        <a href="/jobs?page=2">WordPress Engineer</a>
        <a href="/jobs/%63ategory/wordpress">WordPress Engineer</a>
        <a href="/jobs?filter.category=wordpress">WordPress Developer</a>
        <a href="/jobs?page.number=2">WordPress Engineer</a>
        <a href="/jobs?category.parent=web">WordPress Engineer</a>
        <a href="/jobs?search.term=developer">WordPress Developer</a>
        <a href="/jobs?sort.by=recent">WordPress Engineer</a>
        <a href="/jobs?filter%2Eworkplace=remote">WordPress Developer</a>
        <a href="/jobs?job_category=wordpress">WordPress Developer</a>
        <a href="/jobs?job-category=wordpress">WordPress Engineer</a>
        <a href="/jobs?jobCategory.parent=wordpress">WordPress Developer</a>
        <a href="/jobs?params%5Bfilter%5D%5Bcategory%5D=wordpress">WordPress Engineer</a>
        <a href="/jobs?job_id=123">WordPress Developer</a>
        <a href="/jobs/456?ref=careers">WordPress Engineer</a>"""
        a=parse_page(t,task_url(t,s),raw,{},s)
        self.assertEqual({c["url"] for c in a["candidates"]},{"https://example.com/jobs?job_id=123","https://example.com/jobs/456?ref=careers"})

    def test_direct_report_never_claims_browser_visits(self):
        p=plan_for(row("site","https://example.com/jobs"))
        with tempfile.TemporaryDirectory() as td:
            s=run_batch(p,Path(td)/"state.json",reader=FixtureReader({"https://example.com/jobs":b'<a href="/jobs/1">WordPress Developer</a>'}),workers=1)
            r=report(p,s)
            browser=r["discovery_stages"][1]
            self.assertEqual(browser["status"],"not_reached")
            self.assertFalse(browser.get("visited_urls"))
            self.assertEqual(r["discovery_stages"][2], {"provider":"google","status":"not_reached","reason":"retired_by_user"})
            self.assertIs(r["review_complete"], False)
            self.assertEqual(r["sources"][0]["listing_urls_checked"],["https://example.com/jobs"])

    def test_working_nomads_exact_link_and_provider_date(self):
        p=plan_for(row("working-nomads","https://www.workingnomads.com/api/exposed_jobs/"))
        t=p["tasks"][0]; s=initial_state(p)["tasks"][t["task_id"]]
        good=record(url="https://www.workingnomads.com/job/go/123/",pub_date="2026-11-29",location="Europe")
        bad=[record(n=i+2,url=u,apply_url="https://example.com/jobs/9") for i,u in enumerate(("https://evil.example.com/jobs/1","https://www.workingnomads.com/job/go/abc","https://www.workingnomads.com/job/go/123?x=1","https://www.workingnomads.com:443/job/go/123","https://www.workingnomads.com/job/go/123#fragment","https://@www.workingnomads.com/job/go/123"))]
        a=parse_page(t,task_url(t,s),encoded([good]+bad),{},s)
        self.assertEqual(len(a["candidates"]),1)
        self.assertEqual(a["candidates"][0]["provider_date"],"2026-11-29")
        self.assertEqual(a["candidates"][0]["url"],good["url"])
        self.assertIsNone(a["candidates"][0]["apply_url_hint"])

    def test_remotive_provider_date_and_geography_are_hints(self):
        p=plan_for(row("remotive","https://remotive.com/api/remote-jobs"))
        t=p["tasks"][0]; s=initial_state(p)["tasks"][t["task_id"]]
        a=parse_page(t,task_url(t,s),encoded({"jobs":[record(publication_date="2026-11-29",candidate_required_location="Europe")]}),{},s)
        self.assertEqual(a["candidates"][0]["provider_date"],"2026-11-29")
        self.assertEqual(a["candidates"][0]["location_hint"],"Europe")
        self.assertEqual(a["candidates"][0]["verification_status"],"discovery_only")

    def test_public_feed_candidate_urls_match_registered_provider_host(self):
        cases=(
            ("arbeitnow-api","https://www.arbeitnow.com/api/job-board-api","arbeitnow",
             {"id":"1","title":"WordPress Developer","url":"https://www.arbeitnow.com/jobs/1"}),
            ("remotejobs-org","https://remotejobs.org/api/v1/jobs","remotejobs",
             {"id":"2","title":"WordPress Engineer","url":"https://remotejobs.org/jobs/2"}),
            ("remote-landers-api","https://remotelanders.com/api/jobs","remotelanders",
             {"id":"3","title":"WooCommerce Developer","url":"https://remotelanders.com/jobs/3"}),
        )
        for sid,base,kind,job in cases:
            with self.subTest(provider=sid):
                p=plan_for(row(sid,base,"discovery_api","public_api"))
                task=next(t for t in p["tasks"] if t["kind"]==kind)
                state=initial_state(p)["tasks"][task["task_id"]]
                if kind=="arbeitnow":
                    wrap=lambda jobs:{"data":jobs,"links":{"next":None}}
                elif kind=="remotejobs":
                    wrap=lambda jobs:{"data":jobs,"pagination":{"has_more":False,"offset":0,"total":len(jobs)}}
                else:
                    wrap=lambda jobs:{"jobs":jobs}
                accepted=parse_page(task,task_url(task,state),encoded(wrap([job])),{},state)
                self.assertEqual(len(accepted["candidates"]),1)
                evil={**job,"url":"https://evil.example/jobs/123","apply_url":job["url"]}
                rejected=parse_page(task,task_url(task,state),encoded(wrap([evil])),{},state)
                self.assertEqual(rejected["candidates"],[])
                polluted={**job,"apply_url":"https://evil.example/collect"}
                safe=parse_page(task,task_url(task,state),encoded(wrap([polluted])),{},state)
                self.assertNotIn("evil.example",json.dumps(safe["candidates"]))

    def test_mixed_public_private_dns_rejected(self):
        with patch("vacature_ingestion.source_batch.socket.getaddrinfo",return_value=[(2,1,6,"",("8.8.8.8",443)),(2,1,6,"",("127.0.0.1",443))]):
            with self.assertRaises(StopScan):safe_public_ipv4("example.com")
    def test_public_reader_requires_modern_tls_and_certificate_validation(self):
        context=PublicReader().context
        self.assertGreaterEqual(context.minimum_version,ssl.TLSVersion.TLSv1_2)
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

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
    def test_public_jobicy_family_batch_has_one_page_cap_and_no_resume(self):
        from vacature_ingestion.source_batch import PUBLIC_ROLE_FAMILY_SCOPE
        p=plan_for(row("jobicy-api","https://jobicy.com/api/jobs"))
        t=p["tasks"][0]
        t.update(scope=PUBLIC_ROLE_FAMILY_SCOPE,public_github_collection=True,params={"tag":"WordPress developer,WooCommerce developer","count":100})
        p["tasks"]=[t]
        p["plan_sha256"]=digest({k:v for k,v in p.items() if k!="plan_sha256"})
        first=task_url(t,{"cursor":None})
        reader=FixtureReader({first:{"jobs":[record()],"nextCursor":"opaque+/="}})
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            state=run_batch(p,path,reader=reader,limit=1,workers=1,page_cap=6,resume_partial=True)
            result=state["tasks"][t["task_id"]]
            self.assertEqual(result["status"],"partial")
            self.assertEqual(result["reason"],"provider_page_cap_reached_cursor_preserved")
            self.assertEqual(result["cursor"],"opaque+/=")
            run_batch(p,path,reader=reader,limit=1,workers=1,page_cap=6,resume_partial=True)
            self.assertEqual(reader.urls,[first])

    def test_repeated_page_blocked(self):
        p=plan_for(row("himalayas","https://himalayas.app/jobs"))
        t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]];u=task_url(t,s);raw=encoded({"jobs":[record()]})
        a=parse_page(t,u,raw,{},s);s["page_keys"].append(a["page_key"])
        with self.assertRaisesRegex(StopScan,"repeated_page"):parse_page(t,u,raw,{},s)
    def test_generic_page_not_coverage(self):
        p=plan_for(row("site","https://example.com/jobs"));t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        a=parse_page(t,t["base_url"],b"<html><h1>Careers</h1><a href='/privacy'>Privacy</a></html>",{},s)
        self.assertFalse(a["listing"]);self.assertFalse(a["complete"])
    def test_category_navigation_is_not_job_listing(self):
        p=plan_for(row("site","https://example.com/jobs"));t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        h=b'<a href="/categories/wordpress-developer">Freelance WordPress Developer</a><a href="/categories/wordpress-specialist">WordPress Specialist</a>'
        a=parse_page(t,t["base_url"],h,{},s)
        self.assertFalse(a["listing"]);self.assertEqual(a["records"],0);self.assertEqual(a["candidates"],[])
        a=parse_page(t,t["base_url"],h+b'<a href="/jobs/123">WordPress Developer</a>',{},s)
        self.assertTrue(a["listing"]);self.assertEqual(a["records"],1)
        self.assertEqual(a["candidates"][0]["url"],"https://example.com/jobs/123")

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
    def test_provider_chain_attempts_fresh_tasks_before_extra_pages(self):
        p=routes_for([row("himalayas","https://himalayas.app/jobs"),row("site","https://example.com/jobs")],[],
                     {**POLICY,"provider_chain":True,"excluded_providers":["google"]})
        tasks=p["tasks"]
        with tempfile.TemporaryDirectory() as td:
            state=initial_state(p)
            responses={task_url(t,state["tasks"][t["task_id"]]):{"jobs":[record()]} if t["kind"]=="himalayas" else b"<h1>Careers</h1>" for t in tasks}
            f=FixtureReader(responses)
            for _ in tasks:
                state=run_batch(p,Path(td)/"state.json",reader=f,workers=1,limit=1,page_cap=1,resume_partial=True)
            self.assertEqual(len(f.urls),len(tasks))
            self.assertEqual(set(f.urls),set(responses))
            self.assertTrue(all(x["status"]!="not_reached" for x in state["tasks"].values()))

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


class TenantBatchFollowupTests(unittest.TestCase):
    def tenant_plan(self, adapter, account, **kwargs):
        provider=row(adapter,"https://ats.example.com","ats","official_ats")
        employer=row("company-test","https://www.example.com/jobs","employer_direct","official_careers")
        spec={"source_id":adapter,"adapter":adapter,"account":account,
              "options":{"registry_source_id":"company-test"},**kwargs}
        return routes_for([provider,employer],[spec],POLICY)

    def test_tenant_routes_active_and_bound(self):
        for kind, account in (("workable","trusted"),("personio","trusted")):
            with self.subTest(kind=kind):
                p=self.tenant_plan(kind,account)
                self.assertEqual(len(p["tasks"]),1)
                self.assertEqual(p["tasks"][0]["kind"],kind)
                self.assertEqual(set(p["tasks"][0]["source_ids"]),{kind,"company-test"})
        p=self.tenant_plan("workable","trusted",endpoint="https://evil.example.com/jobs")
        self.assertFalse(any(t["kind"]=="workable" for t in p["tasks"]))

    def test_ashby_unlisted_roles_not_emitted(self):
        p=self.tenant_plan("ashby","trusted")
        t=p["tasks"][0];s=initial_state(p)["tasks"][t["task_id"]]
        listed=record(jobUrl="https://jobs.ashbyhq.com/trusted/listed",isListed=True)
        hidden=record(n=2,jobUrl="https://jobs.ashbyhq.com/trusted/hidden",isListed=False)
        a=parse_page(t,task_url(t,s),encoded({"jobs":[listed,hidden]}),{},s)
        self.assertTrue(a["complete"])
        self.assertEqual(a["records"],2)
        self.assertEqual([c["url"] for c in a["candidates"]],[listed["jobUrl"]])

    def test_workable_published_collection(self):
        p=self.tenant_plan("workable","trusted")
        t=p["tasks"][0]; s=initial_state(p)["tasks"][t["task_id"]]
        r=record(shortcode="ABC123",shortlink="https://apply.workable.com/j/ABC123",published_on="2026-11-25")
        a=parse_page(t,task_url(t,s),encoded({"jobs":[r]}),{},s)
        self.assertTrue(a["complete"])
        self.assertEqual(a["candidates"][0]["url"],r["shortlink"])
        self.assertEqual(a["candidates"][0]["provider_date"],"2026-11-25")
        self.assertFalse(parse_page(t,task_url(t,s),encoded({"jobs":[r],"hasMore":True}),{},s)["complete"])
        for bad in ({},{"jobs":[{}]},{"jobs":[{**r,"shortlink":"https://evil.com/job","state":"draft"}]}):
            with self.assertRaises(ValueError):parse_page(t,task_url(t,s),encoded(bad),{},s)

    def test_workable_widget_tenant_bound(self):
        p=self.tenant_plan("workable","rocket-dot-n-et",employer="Rocket.net",endpoint="https://apply.workable.com/api/v1/widget/accounts/587418")
        t=p["tasks"][0]; s=initial_state(p)["tasks"][t["task_id"]]
        r=record(shortcode="ABC123",url="https://apply.workable.com/j/ABC123",state="Florida")
        self.assertTrue(parse_page(t,task_url(t,s),encoded({"name":"Rocket.net","jobs":[r]}),{},s)["complete"])
        for bad in ({"name":"Other","jobs":[r]},{"name":"Rocket.net","jobs":[r,r]}):
            with self.assertRaises(ValueError):parse_page(t,task_url(t,s),encoded(bad),{},s)

    def test_humanmade_widget_and_location_duplicates(self):
        p=self.tenant_plan("workable","humanmade",employer="Human Made")
        task=p["tasks"][0]; state=initial_state(p)["tasks"][task["task_id"]]
        self.assertEqual(task_url(task,state),"https://apply.workable.com/api/v1/widget/accounts/humanmade?details=true")
        first=record(shortcode="ABC123",url="https://apply.workable.com/j/ABC123",state="")
        second={**first,"url":"https://apply.workable.com/humanmade/j/ABC123","state":"London"}
        raw=encoded({"name":"Human Made, makers of Altis DXP","jobs":[first,second]})
        parsed=parse_page(task,task_url(task,state),raw,{},state)
        self.assertTrue(parsed["complete"])
        self.assertEqual(parsed["records"],2)
        self.assertEqual(parsed["candidates"][0]["url"],parsed["candidates"][1]["url"])
        with self.assertRaises(ValueError):parse_page(task,task_url(task,state),encoded({"name":"Other","jobs":[first]}),{},state)
        with self.assertRaises(ValueError):parse_page(task,task_url(task,state),encoded({"name":"Human Made, makers of Altis DXP","jobs":[{**first,"state":"draft"}]}),{},state)

    def test_public_workable_preserves_only_explicit_tenant_url(self):
        p=self.tenant_plan("workable","humanmade",employer="Human Made")
        task=p["tasks"][0]; state=initial_state(p)["tasks"][task["task_id"]]
        task=dict(task,public_github_collection=True)
        opaque="https://apply.workable.com/j/ABC123"
        scoped="https://apply.workable.com/humanmade/j/ABC123"
        r=record(shortcode="ABC123",shortlink=opaque,url=scoped)
        def parse(item):
            return parse_page(task,task_url(task,state),encoded({"name":"Human Made, makers of Altis DXP","jobs":[item]}),{},state)["candidates"][0]
        self.assertEqual(parse(r)["url"],scoped)
        self.assertEqual(parse(dict(r,url=opaque))["url"],opaque)
        self.assertEqual(parse(dict(r,detail_url="https://example.org/careers/fake"))["url"],scoped)
        self.assertEqual(parse(dict(r,url="https://apply.workable.com/wrong/j/ABC123"))["url"],opaque)
        for bad in ("https://apply.workable.com/wrong/j/ABC123","http://apply.workable.com/humanmade/j/ABC123"):
            with self.assertRaises(ValueError):parse(dict(r,shortlink=bad,url=bad))

    def test_verified_employer_route_bindings(self):
        source=row("company-netguru","https://apply.workable.com/netguru/","employer_direct","official_careers")
        provider=row("workable","https://apply.workable.com/","ats","public_api")
        p=routes_for([source,provider],[],POLICY)
        self.assertEqual(len(p["tasks"]),1)
        self.assertEqual(p["tasks"][0]["source_ids"],["company-netguru"])
        self.assertEqual(p["tasks"][0]["kind"],"workable")
        self.assertEqual(p["tasks"][0]["base_url"],"https://apply.workable.com/api/v1/widget/accounts/netguru")
        self.assertEqual(routes_for([source],[],POLICY)["tasks"][0]["kind"],"html")
        spoofed={**provider,"base_url":"https://other.example.com/"}
        self.assertEqual(routes_for([source,spoofed],[],POLICY)["tasks"][0]["kind"],"html")
        changed={**source,"base_url":"https://example.com/careers"}
        self.assertEqual(routes_for([changed,provider],[],POLICY)["tasks"][0]["kind"],"html")
        task=p["tasks"][0]; state=initial_state(p)["tasks"][task["task_id"]]
        r=record(shortcode="ABC123",url="https://apply.workable.com/j/ABC123")
        self.assertTrue(parse_page(task,task_url(task,state),encoded({"name":"Netguru","jobs":[r]}),{},state)["complete"])
        with self.assertRaises(ValueError):parse_page(task,task_url(task,state),encoded({"name":"Other","jobs":[r]}),{},state)

    def test_superside_bound_exact_role_identity(self):
        p=routes_for([row("company-superside","https://api.lever.co/v0/postings/superside?mode=json","employer_direct","official_careers"),
                      row("lever","https://jobs.lever.co","ats","public_api")],[],POLICY)
        task=p["tasks"][0];state=initial_state(p)["tasks"][task["task_id"]]
        self.assertEqual(task["kind"],"lever");self.assertEqual(task["source_ids"],["company-superside"])
        rid="12345678-1234-1234-1234-123456789abc"
        r={"id":rid,"text":"WordPress Developer","hostedUrl":"https://jobs.lever.co/superside/"+rid}
        self.assertTrue(parse_page(task,task_url(task,state),encoded([r]),{},state)["complete"])
        for payload in ([{**r,"hostedUrl":"https://jobs.lever.co/other/"+rid}],[r,r]):
            with self.assertRaises(ValueError):parse_page(task,task_url(task,state),encoded(payload),{},state)

    def test_hostinger_exact_canonical_listing_and_visible_cards(self):
        old="https://www.hostinger.com/career"
        new="https://www.hostinger.com/careers"
        source=row("company-hostinger",old,"employer_direct","official_careers")
        plan=plan_for(source)
        task=plan["tasks"][0]; state=initial_state(plan)["tasks"][task["task_id"]]
        self.assertEqual(task_url(task,state),new)
        for bad in (row("company-hostinger",old,"employer_direct","public_web"),
                    row("company-hostinger",old+"/","employer_direct","official_careers"),
                    row("another-company",old,"employer_direct","official_careers")):
            self.assertNotEqual(plan_for(bad)["tasks"][0]["base_url"],new)
        href="https://jobs.ashbyhq.com/hostinger/12345678-1234-1234-1234-123456789abc"
        card='<div class="careers-positions-section__position"><a class="careers-positions-section__position-item" href="{}"><div class="careers-positions-section__position-title">WordPress Developer</div></a></div>'
        raw=(card.format(href)+card.format("https://jobs.ashbyhq.com/other/12345678-1234-1234-1234-123456789abc")
             +card.format(href+"?redirect=1")+'<a href="/marketing">WordPress Developer</a>').encode()
        meta={"status":200,"content_type":"text/html"}
        result=parse_page(task,new,raw,meta,state)
        self.assertTrue(result["listing"])
        self.assertFalse(result["complete"])
        self.assertEqual(result["records"],1)
        self.assertEqual([x["url"] for x in result["candidates"]],[href])
        self.assertEqual(result["candidates"][0]["verification_status"],"discovery_only")
        self.assertFalse(parse_page(task,new,raw,{"status":403,"content_type":"text/html"},state)["listing"])
        with self.assertRaises(StopScan):
            parse_page(task,new,b"<p>Access denied</p>",meta,state)

    def test_hostinger_scans_only_proven_numbered_public_pagination(self):
        plan=plan_for(row("company-hostinger","https://www.hostinger.com/career","employer_direct","official_careers"))
        task=plan["tasks"][0]; state=initial_state(plan)["tasks"][task["task_id"]]
        url=task_url(task,state)
        def card(n, attr=""):
            style="display:none;" if n>=10 else ""
            return (f'<div class="careers-positions-section__position" data-qa="careers-page-positions-section-position-item-{n}" style="{style}" {attr}>'
                    '<a class="careers-positions-section__position-item" href="https://jobs.ashbyhq.com/hostinger/'
                    f'12345678-1234-1234-1234-{n:012x}"><div class="careers-positions-section__position-title">WordPress Developer {n}</div></a></div>')
        pagination=''.join(f'<button class="templates-pagination__button" data-qa="pagination-page-{n}" aria-label="{n}">{n}</button>' for n in (1,2))
        plain=''.join(card(n) for n in range(11))
        meta={"status":200,"content_type":"text/html"}
        def get(html):
            return parse_page(task,url,html.encode(),meta,state)
        self.assertEqual(get(plain)["records"],10)
        result=get(plain+pagination)
        self.assertEqual(result["records"],11)
        self.assertFalse(result["complete"])
        private=''.join(card(n, 'aria-hidden="true"' if n==10 else "") for n in range(11))
        self.assertEqual(get(private+pagination)["records"],10)
        self.assertEqual(get(plain.replace("display:none;","visibility:hidden;")+pagination)["records"],10)
        self.assertEqual(get(plain.replace("position-item-10","position-item-11")+pagination)["records"],10)

    def test_godaddy_route_exact_and_bounded(self):
        p=routes_for([row("company-godaddy","https://careers.godaddy/","employer_direct","official_careers")],[],POLICY)
        task=p["tasks"][0]
        self.assertEqual(task["base_url"],"https://careers.godaddy/jobs/search")
        self.assertEqual(task["scope"],"bounded_discovery")

    def test_personio_xml_empty_and_unsafe(self):
        p=self.tenant_plan("personio","trusted")
        t=p["tasks"][0]; s=initial_state(p)["tasks"][t["task_id"]]
        xml=b"<workzag-jobs><position><id>123</id><name>WordPress Developer</name><office>Remote</office><createdAt>2026-11-25</createdAt></position></workzag-jobs>"
        a=parse_page(t,task_url(t,s),xml,{},s)
        self.assertTrue(a["complete"])
        self.assertEqual(a["candidates"][0]["url"],"https://trusted.jobs.personio.com/job/123")
        self.assertEqual(a["candidates"][0]["provider_date"],"2026-11-25")
        self.assertFalse(parse_page(t,task_url(t,s),b"<workzag-jobs/>",{},s)["complete"])
        with self.assertRaises(ValueError):parse_page(t,task_url(t,s),b"<html/>",{},s)
        with self.assertRaises(StopScan):parse_page(t,task_url(t,s),b"<!DOCTYPE workzag-jobs><workzag-jobs/>",{},s)

    def test_ats_subset_not_global_and_language_not_full(self):
        for kind in ("personio","workable"):
            p=self.tenant_plan(kind,"trusted")
            t=p["tasks"][0]; state=initial_state(p); item=state["tasks"][t["task_id"]]
            item.update(status="complete_query",pages=[{"url":t["base_url"],"checked_at":"2026-11-30T00:00:00Z","listing_content":True,"record_count":1}])
            r=report(p,state)
            self.assertFalse(next(x for x in r["sources"] if x["source_id"]==kind)["pagination_complete"])
            if kind=="personio":self.assertFalse(next(x for x in r["sources"] if x["source_id"]=="company-test")["pagination_complete"])



    def test_shared_ats_route_rejected_if_any_bound_source_is_marketplace(self):
        ats=row("greenhouse","https://boards.greenhouse.io","ats","public_api")
        safe=row("company-safe","https://safe.example.com/careers","employer_direct","official_careers")
        market=row("company-market","https://www.upwork.com/jobs","employer_direct","official_careers")
        spec={"source_id":"greenhouse","adapter":"greenhouse","account":"trusted",
              "options":{"registry_source_id":["company-safe","company-market"]}}
        p=routes_for([ats,safe,market],[spec],{**POLICY,"provider_chain":True})
        self.assertFalse(any(t["kind"]=="greenhouse" for t in p["tasks"]))
        self.assertEqual(next(s for s in p["sources"] if s["source_id"]=="company-market")["reason"],"excluded_marketplace")

    def test_remotejobs_pins_total_and_rejects_changed_catalog(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        state=initial_state(p)["tasks"][task["task_id"]]
        first={"data":[record()],"pagination":{"has_more":True,"offset":0,"total":100}}
        parsed=parse_page(task,task_url(task,state),encoded(first),{},state)
        state["remotejobs_total"]=parsed["remotejobs_total"]
        state["cursor"]=parsed["next"]
        with self.assertRaisesRegex(ValueError,"pagination_total_mismatch"):
            parse_page(task,task_url(task,state),encoded({"data":[record(2)],
                "pagination":{"has_more":False,"offset":1,"total":90}}),{},state)

    def test_remotejobs_direct_batch_never_exceeds_two_pages(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        urls=[task_url(task,{"cursor":0}),task_url(task,{"cursor":1})]
        responses={}
        for offset,url in enumerate(urls):
            responses[url]={"data":[record(offset+1)],"pagination":{
                "has_more":True,"offset":offset,"total":200}}
        with tempfile.TemporaryDirectory() as td:
            reader=FixtureReader(responses)
            state=run_batch(p,Path(td)/"state.json",reader=reader,limit=1,workers=1,page_cap=6)
            item=state["tasks"][task["task_id"]]
            self.assertEqual(len(reader.urls),2)
            self.assertEqual(item["status"],"partial")
            self.assertEqual(item["reason"],"provider_page_cap_reached_cursor_preserved")
            self.assertEqual(item["cursor"],2)
            self.assertEqual(item["remotejobs_total"],200)

    def test_remotejobs_page_cap_one_resumes_to_second_page(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        first=task_url(task,{"cursor":None})
        second=task_url(task,{"cursor":1})
        reader=FixtureReader({
            first:{"data":[record(1)],"pagination":{"has_more":True,"offset":0,"total":2}},
            second:{"data":[record(2)],"pagination":{"has_more":False,"offset":1,"total":2}},
        })
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            one=run_batch(p,path,reader=reader,limit=1,workers=1,page_cap=1)
            item=one["tasks"][task["task_id"]]
            self.assertEqual(item["status"],"partial")
            self.assertEqual(item["reason"],"page_budget_reached_cursor_preserved")
            self.assertEqual(item["cursor"],1)
            two=run_batch(p,path,reader=reader,limit=1,workers=1,page_cap=1,resume_partial=True)
            item=two["tasks"][task["task_id"]]
            self.assertEqual(item["status"],"complete_query")
            self.assertEqual(len(item["pages"]),2)
            self.assertEqual(reader.urls,[first,second])

    def test_remotejobs_legacy_checkpoint_without_total_is_not_resumed(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            state=initial_state(p)
            item=state["tasks"][task["task_id"]]
            item.update(status="partial",page=2,cursor=1,
                        reason="page_budget_reached_cursor_preserved",
                        pages=[{"url":task_url(task,{"cursor":None}),"record_count":50}])
            for key,other in state["tasks"].items():
                if key != task["task_id"]:
                    other["status"]="complete_query"
            path.write_text(json.dumps(state),encoding="utf-8")
            reader=FixtureReader({})
            resumed=run_batch(p,path,reader=reader,limit=1,workers=1,
                              page_cap=1,resume_partial=True)
            item=resumed["tasks"][task["task_id"]]
            self.assertEqual(reader.urls,[])
            self.assertEqual(item["status"],"unavailable")
            self.assertEqual(item["reason"],"legacy_remotejobs_checkpoint_missing_total")
            self.assertEqual(item["cursor"],1)


    def test_remotejobs_legacy_one_page_checkpoint_is_hash_migrated_before_resume(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        first=task_url(task,{"cursor":None})
        second=task_url(task,{"cursor":1})
        first_raw=encoded({"data":[{"id":"1","title":"WordPress Developer",
            "url":"https://remotejobs.org/jobs/1"}],
            "pagination":{"has_more":True,"offset":0,"total":2}})
        second_raw=encoded({"data":[{"id":"2","title":"WooCommerce Developer",
            "url":"https://remotejobs.org/jobs/2"}],
            "pagination":{"has_more":False,"offset":1,"total":2}})
        first_state=initial_state(p)["tasks"][task["task_id"]]
        first_page=parse_page(task,first,first_raw,{},first_state)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            state=initial_state(p)
            item=state["tasks"][task["task_id"]]
            item.update(status="partial",page=2,cursor=1,remotejobs_total=2,
                pages=[{"url":first,"body_sha256":hashlib.sha256(first_raw).hexdigest(),
                        "record_count":1,"listing_content":True}],
                page_keys=[first_page["page_key"]],
                reason="provider_page_cap_reached_cursor_preserved")
            for key,other in state["tasks"].items():
                if key != task["task_id"]:
                    other["status"]="complete_query"
            path.write_text(json.dumps(state),encoding="utf-8")
            reader=FixtureReader({first:first_raw,second:second_raw})
            migrated=run_batch(p,path,reader=reader,limit=1,workers=1,
                               page_cap=1,resume_partial=True)
            item=migrated["tasks"][task["task_id"]]
            self.assertEqual(reader.urls,[first])
            self.assertEqual(item["status"],"partial")
            self.assertEqual(item["remotejobs_ids"],["1"])
            self.assertEqual(item["remotejobs_migration"]["status"],"validated")
            resumed=run_batch(p,path,reader=reader,limit=1,workers=1,
                              page_cap=1,resume_partial=True)
            item=resumed["tasks"][task["task_id"]]
            self.assertEqual(reader.urls,[first,second])
            self.assertEqual(item["status"],"complete_query")
            self.assertEqual(item["remotejobs_ids"],["1","2"])
            self.assertEqual(len(item["pages"]),2)

    def test_remotejobs_rejects_page_above_requested_limit(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        state=initial_state(p)["tasks"][task["task_id"]]
        records=[{"id":str(i),"title":"WordPress Developer",
                  "url":f"https://remotejobs.org/jobs/{i}"} for i in range(51)]
        payload={"data":records,"pagination":{"has_more":False,"offset":0,"total":51}}
        with self.assertRaisesRegex(ValueError,"remotejobs_page_limit"):
            parse_page(task,task_url(task,state),encoded(payload),{},state)

    def test_remotejobs_rejects_duplicate_ids_across_pages(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        first=task_url(task,{"cursor":None})
        second=task_url(task,{"cursor":2})
        reader=FixtureReader({
            first:{"data":[
                {"id":"1","title":"WordPress Developer","url":"https://remotejobs.org/jobs/1"},
                {"id":"2","title":"WooCommerce Developer","url":"https://remotejobs.org/jobs/2"}],
                "pagination":{"has_more":True,"offset":0,"total":4}},
            second:{"data":[
                {"id":"2","title":"WooCommerce Developer","url":"https://remotejobs.org/jobs/2"},
                {"id":"3","title":"WordPress Developer","url":"https://remotejobs.org/jobs/3"}],
                "pagination":{"has_more":False,"offset":2,"total":4}},
        })
        with tempfile.TemporaryDirectory() as td:
            state=run_batch(p,Path(td)/"state.json",reader=reader,limit=1,workers=1,page_cap=2)
            item=state["tasks"][task["task_id"]]
            self.assertEqual(reader.urls,[first,second])
            self.assertEqual(item["status"],"unavailable")
            self.assertEqual(item["reason"],"invalid_provider_payload_or_pagination")
            self.assertEqual(item["remotejobs_ids"],["1","2"])
            self.assertEqual(len(item["pages"]),1)

    def test_remotejobs_legacy_checkpoint_changed_page_is_not_resumed(self):
        p=plan_for(row("remotejobs-org","https://remotejobs.org/api/v1/jobs","discovery_api","public_api"))
        task=next(t for t in p["tasks"] if t["kind"]=="remotejobs")
        first=task_url(task,{"cursor":None})
        second=task_url(task,{"cursor":1})
        saved_raw=encoded({"data":[{"id":"1","title":"WordPress Developer",
            "url":"https://remotejobs.org/jobs/1"}],
            "pagination":{"has_more":True,"offset":0,"total":2}})
        changed_raw=encoded({"data":[{"id":"9","title":"WordPress Developer",
            "url":"https://remotejobs.org/jobs/9"}],
            "pagination":{"has_more":True,"offset":0,"total":2}})
        saved=parse_page(task,first,saved_raw,{},initial_state(p)["tasks"][task["task_id"]])
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"state.json"
            state=initial_state(p)
            item=state["tasks"][task["task_id"]]
            item.update(status="partial",page=2,cursor=1,remotejobs_total=2,
                pages=[{"url":first,"body_sha256":hashlib.sha256(saved_raw).hexdigest(),
                        "record_count":1,"listing_content":True}],
                page_keys=[saved["page_key"]],reason="provider_page_cap_reached_cursor_preserved")
            for key,other in state["tasks"].items():
                if key != task["task_id"]:
                    other["status"]="complete_query"
            path.write_text(json.dumps(state),encoding="utf-8")
            reader=FixtureReader({first:changed_raw,second:encoded({"data":[{"id":"2"}],
                "pagination":{"has_more":False,"offset":1,"total":2}})})
            resumed=run_batch(p,path,reader=reader,limit=1,workers=1,
                              page_cap=1,resume_partial=True)
            item=resumed["tasks"][task["task_id"]]
            self.assertEqual(reader.urls,[first])
            self.assertEqual(item["status"],"unavailable")
            self.assertEqual(item["reason"],"legacy_remotejobs_checkpoint_unverifiable")
            self.assertEqual(item["cursor"],1)

    def test_arbeitnow_malformed_links_do_not_abort_batch(self):
        p=plan_for(row("arbeitnow-api","https://www.arbeitnow.com/api/job-board-api","discovery_api","public_api"),
                   row("site","https://example.com/jobs"))
        tasks={t["kind"]:t for t in p["tasks"]}
        arbeitnow=tasks["arbeitnow"]
        html=tasks["html"]
        state=initial_state(p)
        arbeitnow_url=task_url(arbeitnow,state["tasks"][arbeitnow["task_id"]])
        html_url=task_url(html,state["tasks"][html["task_id"]])
        reader=FixtureReader({
            arbeitnow_url:{"data":[],"links":"malformed"},
            html_url:b'<a href="/jobs/1">WordPress Developer</a>'
        })
        with tempfile.TemporaryDirectory() as td:
            out=run_batch(p,Path(td)/"state.json",reader=reader,limit=2,workers=1)
            bad=out["tasks"][arbeitnow["task_id"]]
            good=out["tasks"][html["task_id"]]
            self.assertEqual(set(reader.urls),{arbeitnow_url,html_url})
            self.assertEqual(bad["status"],"unavailable")
            self.assertEqual(bad["reason"],"invalid_provider_payload_or_pagination")
            self.assertEqual(bad["pages"],[])
            self.assertEqual(good["status"],"partial")
            self.assertEqual(len(good["pages"]),1)

if __name__=="__main__":unittest.main()
