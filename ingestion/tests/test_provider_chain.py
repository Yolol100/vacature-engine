"""Offline chain tests. No provider or external employer is contacted."""
import copy
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.provider_chain import advance, searxng_search, ORDER, _local_index, _google, _candidate, _public_url
from vacature_ingestion.source_batch import routes_for, StopScan, run_batch

POLICY = {"max_posting_age_days":"7","min_monthly_salary_eur":"3000",
          "target_role_families":"wordpress_ecosystem","excluded_providers":[]}
QUERIES = ["WordPress Developer remote", "WooCommerce Engineer Europe"]
URL = "https://apply.workable.com/j/ABC123"


def row(sid, url, source_type="job_board", mode="public_web"):
    return dict(source_id=sid,source_name=sid,base_url=url,source_type=source_type,
                access_mode=mode,status="active")


def plan():
    return routes_for([row("site","https://example.com/jobs"),
                       row("google-jobs","https://www.google.com/search","discovery")],[],POLICY)


def hit(url=URL,title="WordPress Developer",**extra):
    return dict(url=url,title=title,**extra)


def response(provider,status="completed",hits=(),**extra):
    return dict(provider=provider,status=status,reason="fixture",
                queries=QUERIES if status!="not_reached" else [],
                visited_urls=["https://example.com/jobs"] if status!="not_reached" else [],
                hits=list(hits),**extra)


class Reader:
    def __init__(self, payload=None):
        self.urls=[]
        self.payload=payload or b'<a href="/jobs/123">WordPress Developer</a>'
    def get(self,url):
        self.urls.append(url)
        if isinstance(self.payload, Exception):
            raise self.payload
        return {"status":200,"content_type":"text/html"},self.payload


class ChainTests(unittest.TestCase):
    def test_historical_public_feed_host_contract_is_revalidated(self):
        active={"arbeitnow-api","remotejobs-org","remote-landers-api","working-nomads"}
        cases=(
            ("arbeitnow","arbeitnow-api","https://www.arbeitnow.com/jobs/1"),
            ("remotejobs","remotejobs-org","https://remotejobs.org/jobs/2"),
            ("remotelanders","remote-landers-api","https://remotelanders.com/jobs/3"),
            ("workingnomads","working-nomads","https://www.workingnomads.com/job/go/123/"),
        )
        for provider,sid,url in cases:
            with self.subTest(provider=provider):
                raw={"title":"WordPress Developer","url":url,"source_ids":[sid],
                     "provider":provider,"verification_status":"discovery_only"}
                found=_candidate(raw,"local_index",active,historical=True)
                self.assertIsNotNone(found)
                self.assertEqual(found["apply_url_hint"],None if provider=="workingnomads" else url)
                evil={**raw,"url":"https://evil.example/jobs/123",
                      "apply_url_hint":"https://"+url.split("/")[2]+"/apply"}
                self.assertIsNone(_candidate(evil,"local_index",active,historical=True))
        for suffix in ("?utm_source=feed","#fragment","?job_id=123"):
            raw={"title":"WordPress Developer","url":"https://www.workingnomads.com/job/go/123/"+suffix,
                 "source_ids":["working-nomads"],"provider":"workingnomads",
                 "verification_status":"discovery_only"}
            self.assertIsNone(_candidate(raw,"local_index",active,historical=True))

    def test_historical_serialized_chain_records_revalidate_source_ids(self):
        active={"arbeitnow-api","remotejobs-org","remote-landers-api","working-nomads","site"}
        cases=(
            ("arbeitnow-api","https://www.arbeitnow.com/jobs/1"),
            ("remotejobs-org","https://remotejobs.org/jobs/2"),
            ("remote-landers-api","https://remotelanders.com/jobs/3"),
            ("working-nomads","https://www.workingnomads.com/job/go/123/"),
        )
        with tempfile.TemporaryDirectory() as td:
            for sid,url in cases:
                with self.subTest(source_id=sid):
                    valid=hit(url,source_ids=[sid],providers=["direct_sources"],
                              verification_status="discovery_only")
                    bad={**valid,"url":"https://evil.example/jobs/999",
                         "apply_url_hint":url}
                    p=Path(td)/"old.json"
                    p.write_text(json.dumps({"candidate_discovery":[valid,bad]}))
                    indexed=_local_index([p],active)
                    self.assertEqual(len(indexed),1)
                    self.assertEqual(indexed[0]["url"],url)
                    self.assertEqual(indexed[0]["source_ids"],[sid])
                    self.assertEqual(indexed[0]["apply_url_hint"],
                                     None if sid=="working-nomads" else url)
        for url in ("https://www.workingnomads.com:443/job/go/123/",
                    "https://www.workingnomads.com/job/go/123/?utm_source=feed",
                    "https://www.workingnomads.com/job/go/123/#fragment"):
            raw=hit(url,source_ids=["working-nomads"],providers=["direct_sources"],
                    verification_status="discovery_only")
            self.assertIsNone(_candidate(raw,"local_index",active,historical=True))
        mixed=hit("https://remotejobs.org/jobs/2",
                  source_ids=["remotejobs-org","arbeitnow-api"],
                  providers=["direct_sources"],verification_status="discovery_only")
        self.assertIsNone(_candidate(mixed,"local_index",active,historical=True))

    def test_public_url_rejects_oauth_credential_aliases(self):
        for key in ("client_secret","refresh_token","authorization","oauth_token",
                    "X-Amz-Credential","apiKey","clientSecret","AWSAccessKeyId",
                    "signature","access_key","private_key","id_token","x-api-key"):
            with self.subTest(key=key):
                self.assertIsNone(_public_url("https://example.com/jobs?"+key+"=secret"))
        self.assertIsNotNone(_public_url("https://example.com/jobs?job_id=123&job_key=public-id"))


    def test_order_pause_resume_exhausted_provider_and_no_early_stop(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            reader=Reader()
            args=dict(reader=reader,direct_batches=2)
            s=advance(p,td,QUERIES,**args)
            self.assertEqual(s["pending"]["provider"],"exa")
            self.assertEqual(reader.urls,[])
            s=advance(p,td,QUERIES,response=response("exa","blocked"),**args)
            self.assertEqual(s["pending"]["provider"],"chatgpt_web_browser")
            s=advance(p,td,QUERIES,response=response("chatgpt_web_browser",hits=[hit(),hit(URL+"?utm_source=a"),hit("https://apply.workable.com/j/ABC123/apply")]),**args)
            self.assertIsNone(s["pending"])
            self.assertEqual(tuple(x["provider"] for x in s["stages"]),ORDER)
            self.assertEqual([x["status"] for x in s["stages"][:4]],["blocked","completed","not_reached","not_reached"])
            self.assertEqual(s["stages"][2]["reason"],"retired_by_user")
            self.assertEqual(len(reader.urls),1)
            self.assertEqual(len(s["candidate_discovery"]),2)
            r=json.loads((Path(td)/"coverage_report.json").read_text())
            self.assertEqual(r["coverage_claim"],"partial")
            self.assertEqual(r["verified_count"],0)
            self.assertEqual(r["register_writes"],0)
            s2=advance(p,td,QUERIES,**args)
            self.assertEqual(s,s2)
            self.assertEqual(len(reader.urls),1)

    def test_pending_external_interruption_is_not_reissued(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            args=dict(excluded=["google","searxng","direct_sources","local_index"])
            first=advance(p,td,QUERIES,**args)
            self.assertEqual(first["pending"]["provider"],"exa")
            resumed=advance(p,td,QUERIES,**args)
            self.assertEqual(resumed["stages"][0]["reason"],"interrupted_stage_no_automatic_replay")
            self.assertEqual(resumed["pending"]["provider"],"chatgpt_web_browser")
            finished=advance(p,td,QUERIES,**args)
            self.assertIsNone(finished["pending"])
            self.assertEqual(finished["stages"][1]["reason"],"interrupted_stage_no_automatic_replay")
            with self.assertRaises(ValueError):
                advance(p,td,QUERIES,response=response("exa"),**args)

    def test_historical_report_content_change_rejects_resume(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            path=root/"old.json"
            path.write_text(json.dumps({"candidate_discovery":[]}))
            args=dict(historical_reports=[path],excluded=list(ORDER[1:5]))
            p=plan()
            advance(p,root/"run",QUERIES,**args)
            path.write_text(json.dumps({"candidate_discovery":[hit(source_ids=["site"])]}))
            with self.assertRaisesRegex(ValueError,"inputs changed"):
                advance(p,root/"run",QUERIES,response=response("exa"),**args)

    def test_history_is_rechecked_at_index_boundary(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            path=root/"old.json"
            path.write_text(json.dumps({"candidate_discovery":[]}))
            args=dict(historical_reports=[path],excluded=["exa","chatgpt_web_browser"],reader=Reader(),direct_batches=1)
            def changed(*args):
                path.write_text(json.dumps({"candidate_discovery":[hit(source_ids=["site"])]}))
                return {"status":"completed","reason":"fixture","queries":[],"visited_urls":[],"hits":[]}
            with patch("vacature_ingestion.provider_chain._direct_result",side_effect=changed):
                s=advance(plan(),root/"run",QUERIES,**args)
            self.assertEqual(s["stages"][-1]["status"],"unavailable")
            self.assertEqual(s["candidate_discovery"],[])

    def test_no_paid_providers_without_explicit_approval(self):
        with tempfile.TemporaryDirectory() as td, patch("vacature_ingestion.provider_chain._google") as google, patch("vacature_ingestion.provider_chain.searxng_search") as sx:
            s=advance(plan(),td,QUERIES,wait_external=False,reader=Reader(),direct_batches=1)
            self.assertEqual([x["status"] for x in s["stages"][:4]],["not_reached"]*4)
            google.assert_not_called()
            sx.assert_not_called()

    def test_source_and_exclusion_policy_change_requires_new_run(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            advance(p,td,QUERIES)
            with self.assertRaises(ValueError):
                advance(p,td,QUERIES,excluded=["exa"])
            with self.assertRaises(ValueError):
                advance(p,td,QUERIES,response=response("google"))
            with self.assertRaises(ValueError):
                advance(p,td,["new query"])
            bad=copy.deepcopy(p)
            bad["sources"][0]["status"]="retired"
            with self.assertRaises(ValueError):
                advance(bad,td,QUERIES)

    def test_unsafe_marketplace_and_false_verified_results_never_promoted(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            args=dict(excluded=["exa","google","searxng","direct_sources","local_index"])
            advance(p,td,QUERIES,**args)
            s=advance(p,td,QUERIES,response=response("chatgpt_web_browser",hits=[
                hit("https://www.upwork.com/jobs/123"),hit("https://www.freelance.nl/opdracht/123"),
                hit("https://www.freelancer.in/jobs/wordpress/"),
                hit("https://www.freelancer.co.uk/jobs/wordpress/"),
                hit("https://www.vworker.com/jobs/woocommerce/"),
                hit("https://www.rentacoder.com/jobs/wordpress"),
                hit("https://127.0.0.1/job"),hit("https://google.com/url?q=word"),
                hit("https://example.com/jobs/123?token=secret"),hit("https://example.com/jobs/123?%74oken=secret"),
                hit(source_ids=["site"],verification_status="verified",salary_hint="999999",provider_date="2026-11-30"),
                hit("https://example.com/jobs",title="React Engineer"),
                hit("https://example.com/jobs",title="WordPress Engineer"),
                hit("https://example.com/jobs",title="WordPress Designer")]),**args)
            candidates=s["candidate_discovery"]
            self.assertEqual(len(candidates),3)
            self.assertTrue(all(c["verification_status"]=="discovery_only" and c["source_ids"]==[] for c in candidates))
            self.assertTrue(all(not c["salary_hint"] and not c["provider_date"] for c in candidates))

    def test_distinct_job_ids_and_direct_evidence_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            p=routes_for([row("site","https://example.com/jobs")],[],POLICY)
            r=Reader(b'<a href="https://apply.workable.com/j/ABC123">WordPress Developer</a><a href="https://apply.workable.com/j/ABC124">WordPress Developer</a>')
            args=dict(excluded=["exa","searxng","local_index"],reader=r,direct_batches=1)
            advance(p,td,QUERIES,**args)
            s=advance(p,td,QUERIES,response=response("chatgpt_web_browser",hits=[hit()]),**args)
            self.assertEqual(len(s["candidate_discovery"]),2)
            c=next(c for c in s["candidate_discovery"] if "ABC123" in c["url"])
            self.assertEqual(c["source_ids"],["site"])
            self.assertEqual(set(c["providers"]),{"chatgpt_web_browser","direct_sources"})

    def test_lock_conflict_and_interrupted_local_stage_no_replay(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            root=Path(td)
            (root/"provider-chain.lock").write_text("existing owner")
            with self.assertRaises(FileExistsError):
                advance(p,td,QUERIES)
            (root/"provider-chain.lock").unlink()
            args=dict(excluded=["exa","chatgpt_web_browser","google","searxng","local_index"],direct_batches=1)
            with patch("vacature_ingestion.provider_chain.run_batch",side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    advance(p,td,QUERIES,**args)
            with patch("vacature_ingestion.provider_chain.run_batch") as run:
                s=advance(p,td,QUERIES,**args)
                run.assert_not_called()
                self.assertEqual(s["stages"][4]["reason"],"interrupted_stage_no_automatic_replay")

    def test_local_historical_index_scope_and_staleness(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"old.json"
            path.write_text(json.dumps({"candidate_discovery":[hit(source_ids=["site"],verification_status="discovery_only"),hit("https://example.com/jobs/2",source_ids=["retired"]),hit("https://example.com/jobs/3",title="Other",source_ids=["site"])]}))
            indexed=_local_index([path],{"site"})
            self.assertEqual(len(indexed),1)
            self.assertTrue(indexed[0]["historical_only"])
            s=advance(plan(),Path(td)/"new",QUERIES,excluded=list(ORDER[:-1]),historical_reports=[path])
            self.assertTrue(s["candidate_discovery"][0]["historical_only"])
            self.assertEqual(s["stages"][-1]["reason"],"historical_discovery_only")

    def test_failed_source_keeps_partial_and_no_provider_retry(self):
        with tempfile.TemporaryDirectory() as td:
            r=Reader(StopScan("http_429",http_status=429))
            s=advance(plan(),td,QUERIES,excluded=["exa","chatgpt_web_browser","google","searxng","local_index"],reader=r,direct_batches=4)
            self.assertEqual(len(r.urls),1)
            self.assertEqual(s["stages"][4]["status"],"partial")

    def test_shared_dns_failure_stops_route_without_replaying_unreached_sources(self):
        rows=[row("site-"+str(i),f"https://host{i}.example.com/jobs") for i in range(12)]
        p=routes_for(rows,[],POLICY)
        reader=Reader(socket.gaierror(socket.EAI_AGAIN,"temporary DNS fixture"))
        with tempfile.TemporaryDirectory() as td:
            result=advance(p,td,QUERIES,excluded=["exa","chatgpt_web_browser","local_index"],
                           reader=reader,batch_size=3,direct_batches=8)
            self.assertEqual(len(reader.urls),3)
            stage=result["stages"][4]
            self.assertEqual(stage["status"],"partial")
            self.assertEqual(stage["reason"],"shared_dns_route_unavailable")
            report=json.loads((Path(td)/"coverage_report.json").read_text())
            self.assertEqual(report["source_counts"],{"unavailable":3,"not_reached":9})
            self.assertFalse(report["review_complete"])

    def test_one_dns_failure_does_not_disable_other_sources(self):
        rows=[row("site-"+str(i),f"https://host{i}.example.com/jobs") for i in range(5)]
        p=routes_for(rows,[],POLICY)
        class MixedReader(Reader):
            def get(self,url):
                self.urls.append(url)
                if url.startswith("https://host0."):
                    raise socket.gaierror(socket.EAI_AGAIN,"temporary DNS fixture")
                return {"status":200,"content_type":"text/html"}, self.payload
        reader=MixedReader()
        with tempfile.TemporaryDirectory() as td:
            result=advance(p,td,QUERIES,excluded=["exa","chatgpt_web_browser","local_index"],
                           reader=reader,batch_size=3,direct_batches=8)
            self.assertEqual(len(set(reader.urls)),5)
            self.assertNotEqual(result["stages"][4]["reason"],"shared_dns_route_unavailable")

    def test_local_searxng_is_preferred_over_paid_and_browser_search(self):
        with tempfile.TemporaryDirectory() as td, patch("vacature_ingestion.provider_chain.searxng_search") as search:
            search.return_value={"status":"completed","reason":"bounded_search_only","queries":QUERIES,
                                 "visited_urls":[],"result_urls":[URL],"hits":[hit()]}
            state=advance(plan(),td,QUERIES,searxng={"port":18080,"engines":["bing"]},
                          wait_external=False,reader=Reader(),direct_batches=1)
            search.assert_called_once_with(QUERIES,18080,["bing"])
            self.assertEqual(state["stages"][0]["reason"],"local_searxng_selected")
            self.assertEqual(state["stages"][1]["reason"],"local_searxng_selected")
            self.assertEqual(state["stages"][3]["status"],"completed")
            self.assertTrue(any("searxng" in x["providers"] for x in state["candidate_discovery"]))

    def test_unconfigured_searxng_never_contacts_local_server(self):
        with tempfile.TemporaryDirectory() as td, patch("vacature_ingestion.provider_chain.searxng_search") as search:
            state=advance(plan(),td,QUERIES,excluded=["exa","chatgpt_web_browser"],
                          wait_external=False,reader=Reader(),direct_batches=1)
            search.assert_not_called()
            self.assertEqual(state["stages"][3]["reason"],"local_searxng_not_configured")

    def test_google_remains_retired_when_searxng_is_enabled(self):
        with tempfile.TemporaryDirectory() as td, patch("vacature_ingestion.provider_chain._google") as google, patch("vacature_ingestion.provider_chain.searxng_search") as sx:
            sx.return_value={"status":"completed","reason":"bounded_search_only","queries":QUERIES,
                             "visited_urls":[],"result_urls":[URL],"hits":[hit()]}
            state=advance(plan(),td,QUERIES,excluded=["exa","chatgpt_web_browser","local_index"],
                          allow_free_google=True,searxng={"port":18080,"engines":["bing"]},
                          reader=Reader(),direct_batches=1)
            google.assert_not_called()
            sx.assert_called_once()
            self.assertEqual(state["stages"][2]["reason"],"retired_by_user")
            self.assertEqual(state["stages"][3]["status"],"completed")

    def test_searxng_refuses_excluded_google_and_stops_on_http_429(self):
        for engines in (["google"],["startpage"]):
            with self.assertRaises(ValueError):
                searxng_search(QUERIES,8888,engines,excluded=["google"])
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            conn=cls.return_value
            conn.getresponse.return_value.status=429
            res=searxng_search(QUERIES,8888,["mojeek"])
            self.assertEqual(res["status"],"blocked")
            cls.assert_called_once_with("127.0.0.1",8888,timeout=8)
            conn.request.assert_called_once()

    def test_searxng_schema_unresponsive_upstream_and_no_redirect(self):
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            conn=cls.return_value
            r=conn.getresponse.return_value
            r.status=200
            r.read.return_value=json.dumps({"results":[{"url":URL,"title":"WordPress Developer","engines":["mojeek"]}],"unresponsive_engines":[["mojeek","rate limit"]]}).encode()
            out=searxng_search(QUERIES,8888,["mojeek"])
            self.assertEqual(out["status"],"blocked")
            self.assertEqual(len(out["hits"]),1)
            self.assertEqual(out["visited_urls"],[])
            self.assertEqual(out["result_urls"],[URL])
            cls.assert_called_once()
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            cls.return_value.getresponse.return_value.status=302
            self.assertEqual(searxng_search(QUERIES,8888,["mojeek"])["status"],"unavailable")
            cls.assert_called_once()

    def test_skipped_provider_cannot_inject_fake_hits(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            advance(p,td,QUERIES)
            s=advance(p,td,QUERIES,response=response("exa","not_reached",hits=[hit()]))
            self.assertEqual(s["stages"][0]["status"],"unavailable")
            self.assertEqual(s["candidate_discovery"],[])
            self.assertEqual(s["pending"]["provider"],"chatgpt_web_browser")

    def test_bound_exclusions_cannot_be_reenabled(self):
        with tempfile.TemporaryDirectory() as td, patch("vacature_ingestion.provider_chain._google") as g:
            p=routes_for([row("google-jobs","https://www.google.com/search","discovery")],[],
                         {**POLICY,"provider_chain":True,"excluded_providers":["exa","google"]})
            s=advance(p,td,QUERIES,excluded=["chatgpt_web_browser","searxng","direct_sources","local_index"],allow_free_google=True,target=9)
            g.assert_not_called()
            self.assertEqual(s["stages"][0]["status"],"not_reached")
            self.assertEqual(s["stages"][2]["status"],"not_reached")
            self.assertEqual(json.loads((Path(td)/"coverage_report.json").read_text())["target_count"],9)

    def test_marketplace_is_not_requested_and_remains_in_ledger(self):
        rows = [row("site","https://example.com/jobs"),
                row("market","https://www.upwork.com/jobs")]
        p = routes_for(rows, [], {**POLICY, "provider_chain":True})
        self.assertEqual(len(p["tasks"]),1)
        market = next(r for r in p["sources"] if r["source_id"]=="market")
        self.assertEqual(market["reason"],"excluded_marketplace")
        with tempfile.TemporaryDirectory() as td:
            r=Reader()
            s=advance(p,td,QUERIES,excluded=list(ORDER[:4])+["local_index"],reader=r,direct_batches=1)
            self.assertEqual(r.urls,["https://example.com/jobs"])
            out=json.loads((Path(td)/"coverage_report.json").read_text())
            self.assertEqual(next(x for x in out["sources"] if x["source_id"]=="market")["status"],"not_reached")
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                advance(routes_for(rows,[],POLICY),td,QUERIES)

    def test_marketplace_aliases_excluded_without_substring_false_positives(self):
        from vacature_ingestion.source_batch import is_marketplace
        for host in ("www.freelancer.in","freelancer.co.uk","freelancer.com.au",
                     "www.vworker.com","www.rentacoder.com","www.malt.fr"):
            with self.subTest(host=host):
                self.assertTrue(is_marketplace("https://"+host+"/jobs"))
        for host in ("freelancer.example.com","notfreelancer.com",
                     "freelancer.in.example.com","careers.example.org"):
            with self.subTest(host=host):
                self.assertFalse(is_marketplace("https://"+host+"/jobs"))
        p=routes_for([row("market","https://www.freelancer.in/jobs"),
                      row("site","https://freelancer.example.com/jobs")],[],
                     {**POLICY,"provider_chain":True})
        self.assertEqual(len(p["tasks"]),1)
        self.assertEqual(p["tasks"][0]["base_url"],"https://freelancer.example.com/jobs")

    def test_searxng_pages_end_on_duplicate_without_retry(self):
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            conn=cls.return_value
            response=conn.getresponse.return_value
            response.status=200
            response.read.return_value=json.dumps({"results":[{"url":URL,"title":"WordPress Developer","engines":["mojeek"]}]}).encode()
            out=searxng_search(QUERIES[:1],8888,["mojeek"])
            self.assertEqual(out["status"],"completed")
            self.assertEqual(len(out["hits"]),1)
            self.assertEqual(conn.request.call_count,2)
            self.assertIn("pageno=2",conn.request.call_args.args[1])

    def test_google_mid_batch_failure_retains_first_query_hits(self):
        from vacature_ingestion.http import FetchError
        from test_free_google_discovery import free_account
        first={"organic_results":[{"title":"WordPress Developer","link":URL}]}
        with patch.dict("os.environ",{"SERPAPI_API_KEY":"fixture"},clear=True), patch(
            "vacature_ingestion.adapters.serpapi_google._get_json",
            side_effect=[free_account(),first,FetchError("provider_http_error","fixture",status=429)]) as get:
            result=_google(QUERIES,{"google-jobs"})
        self.assertEqual(result["status"],"blocked")
        self.assertEqual(result["queries"],QUERIES[:1])
        self.assertEqual([x["url"] for x in result["hits"]],[URL])
        self.assertEqual(get.call_count,3)

    def test_independent_upstream_continues_after_upstream_refusal(self):
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            conn=cls.return_value
            r=conn.getresponse.return_value
            r.status=200
            r.read.side_effect=[
                json.dumps({"results":[],"unresponsive_engines":[["mojeek","rate limit"]]}).encode(),
                json.dumps({"results":[{"url":URL,"title":"WordPress Developer","engines":["brave"]}]}).encode(),
                json.dumps({"results":[]}).encode()]
            out=searxng_search(QUERIES[:1],8888,["mojeek","brave"])
            self.assertEqual(out["status"],"partial")
            self.assertEqual(len(out["hits"]),1)
            self.assertEqual([x["status"] for x in out["engine_outcomes"]],["blocked","completed"])
            self.assertEqual(out["result_urls"],[URL])
            self.assertEqual(out["visited_urls"],[])
            self.assertEqual(conn.request.call_count,3)
            self.assertIn("engines=mojeek",conn.request.call_args_list[0].args[1])
            self.assertIn("engines=brave",conn.request.call_args_list[1].args[1])

    def test_searxng_keeps_non_candidate_urls_and_partial_evidence(self):
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            conn=cls.return_value
            r=conn.getresponse.return_value
            r.status=200
            other="https://example.com/about"
            r.read.side_effect=[
                json.dumps({"results":[{"url":other,"title":"About","engines":["mojeek"]}]}).encode(),
                json.dumps({"results":[]}).encode(),
                json.dumps({"results":[{"url":URL,"title":"WordPress Developer","engines":["brave"]}],"unresponsive_engines":[["brave","rate limit"]]}).encode()]
            # Keep historical low-level parser/receipt behavior covered offline.
            stage=searxng_search(QUERIES[:1],8888,["mojeek","brave"])
            self.assertEqual(stage["status"],"partial")
            self.assertEqual(stage["result_urls"],[other,URL])
            self.assertEqual(stage["visited_urls"],[])
            self.assertEqual(len(stage["hits"]),2)
            candidates=[_candidate(raw,"searxng",{"site"}) for raw in stage["hits"]]
            self.assertEqual([c["url"] for c in candidates if c],[URL])

    def test_local_refusal_does_not_rotate_upstream_and_bang_is_rejected(self):
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            cls.return_value.getresponse.return_value.status=403
            out=searxng_search(QUERIES,8888,["mojeek","brave"])
            self.assertEqual(out["status"],"blocked")
            cls.assert_called_once()
        with patch("vacature_ingestion.provider_chain.http.client.HTTPConnection") as cls:
            for engines,queries in ((["google"],QUERIES),(["mojeek"],["!google WordPress"])):
                with self.assertRaises(ValueError):
                    searxng_search(queries,8888,engines)
            cls.assert_not_called()

    def test_interruption_preserves_direct_checkpoint_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            root=Path(td)
            args=dict(excluded=["exa","chatgpt_web_browser","google","searxng","local_index"],direct_batches=1)
            def interrupted(plan,path,**kwargs):
                run_batch(plan,path,reader=Reader(),workers=1)
                raise KeyboardInterrupt
            with patch("vacature_ingestion.provider_chain.run_batch",side_effect=interrupted):
                with self.assertRaises(KeyboardInterrupt):
                    advance(p,td,QUERIES,**args)
            with patch("vacature_ingestion.provider_chain.run_batch") as again:
                out=advance(p,td,QUERIES,**args)
            again.assert_not_called()
            self.assertEqual(out["stages"][4]["reason"],"interrupted_direct_pages_preserved")
            self.assertEqual(len(out["candidate_discovery"]),1)
            final=json.loads((root/"coverage_report.json").read_text())
            self.assertEqual(final["network_pages"],1)
            self.assertEqual(final["coverage_claim"],"partial")

    def test_resumes_unused_batch_budget_without_repeating_completed_source(self):
        with tempfile.TemporaryDirectory() as td:
            p=routes_for([row("one","https://one.example.com/jobs"),
                          row("two","https://two.example.com/jobs")],[],POLICY)
            reader=Reader()
            args=dict(excluded=["exa","chatgpt_web_browser","google","searxng","local_index"],
                      direct_batches=2,batch_size=1,reader=reader)
            def interrupted(plan,path,**kwargs):
                run_batch(plan,path,**kwargs)
                raise KeyboardInterrupt
            with patch("vacature_ingestion.provider_chain.run_batch",side_effect=interrupted):
                with self.assertRaises(KeyboardInterrupt):
                    advance(p,td,QUERIES,**args)
            out=advance(p,td,QUERIES,**args)
            self.assertEqual(len(reader.urls),2)
            self.assertEqual(set(reader.urls),{t["base_url"] for t in p["tasks"]})
            self.assertEqual(len(out["candidate_discovery"]),2)
            self.assertEqual(out["stages"][4]["reason"],"interrupted_direct_pages_preserved")

    def test_interrupted_inflight_request_is_not_replayed(self):
        with tempfile.TemporaryDirectory() as td:
            p=routes_for([row("one","https://one.example.com/jobs"),
                          row("two","https://two.example.com/jobs")],[],POLICY)
            class InterruptedReader(Reader):
                def get(self,url):
                    self.urls.append(url)
                    if len(self.urls)==1:
                        raise KeyboardInterrupt
                    return {"status":200,"content_type":"text/html"},self.payload
            r=InterruptedReader()
            args=dict(excluded=["exa","chatgpt_web_browser","google","searxng","local_index"],
                      direct_batches=2,batch_size=1,reader=r)
            with self.assertRaises(KeyboardInterrupt):
                advance(p,td,QUERIES,**args)
            out=advance(p,td,QUERIES,**args)
            self.assertEqual(len(r.urls),2)
            self.assertEqual(len(set(r.urls)),2)
            self.assertEqual(len(out["candidate_discovery"]),1)
            final=json.loads((Path(td)/"coverage_report.json").read_text())
            self.assertIn("interrupted_request_not_replayed",[s.get("reason") for s in final["sources"]])

    def test_runtime_failure_preserves_direct_checkpoint_candidates(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            def interrupted(plan,path,**kwargs):
                run_batch(plan,path,reader=Reader(),workers=1)
                raise OSError("fixture")
            with patch("vacature_ingestion.provider_chain.run_batch",side_effect=interrupted):
                out=advance(p,td,QUERIES,excluded=["exa","chatgpt_web_browser","google","searxng","local_index"],direct_batches=1)
            self.assertEqual(out["stages"][4]["reason"],"direct_stage_failed_pages_preserved")
            self.assertEqual(len(out["candidate_discovery"]),1)

    def test_new_chain_refuses_unrelated_direct_checkpoint(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            run_batch(p,Path(td)/"source-checkpoint.json",reader=Reader(),workers=1)
            with self.assertRaisesRegex(ValueError,"unrelated source checkpoint"):
                advance(p,td,QUERIES)

    def test_partial_query_batch_is_not_completed(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            advance(p,td,QUERIES)
            r=response("exa",hits=[hit()])
            r["queries"]=QUERIES[:1]
            s=advance(p,td,QUERIES,response=r)
            self.assertEqual(s["stages"][0]["status"],"unavailable")
            self.assertEqual(s["stages"][0]["reason"],"incomplete_provider_query_batch")
            self.assertEqual(len(s["candidate_discovery"]),1)


if __name__=="__main__":
    unittest.main()
