"""Offline chain tests. No provider or external employer is contacted."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.provider_chain import advance, ORDER, _local_index, _candidate, _public_url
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
            self.assertEqual([x["status"] for x in s["stages"][:2]],["blocked","completed"])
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
            args=dict(historical_reports=[path],excluded=list(ORDER[1:3]))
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
            def changed(*args, **kwargs):
                path.write_text(json.dumps({"candidate_discovery":[hit(source_ids=["site"])]}))
                return run_batch(*args, **kwargs)
            with patch("vacature_ingestion.provider_chain.run_batch",side_effect=changed):
                s=advance(plan(),root/"run",QUERIES,**args)
            self.assertEqual(s["stages"][-1]["status"],"unavailable")
            self.assertFalse(any(c["historical_only"] for c in s["candidate_discovery"]))

    def test_no_paid_providers_without_explicit_approval(self):
        with tempfile.TemporaryDirectory() as td:
            s=advance(plan(),td,QUERIES,wait_external=False,reader=Reader(),direct_batches=1)
            self.assertEqual([x["status"] for x in s["stages"][:2]],["not_reached"]*2)
            self.assertEqual(tuple(x["provider"] for x in s["stages"]),ORDER)
            self.assertFalse({"google","searxng"} & set(ORDER))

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
                self.assertEqual(s["stages"][2]["reason"],"interrupted_stage_no_automatic_replay")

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
            self.assertEqual(s["stages"][2]["status"],"partial")




    def test_skipped_provider_cannot_inject_fake_hits(self):
        with tempfile.TemporaryDirectory() as td:
            p=plan()
            advance(p,td,QUERIES)
            s=advance(p,td,QUERIES,response=response("exa","not_reached",hits=[hit()]))
            self.assertEqual(s["stages"][0]["status"],"unavailable")
            self.assertEqual(s["candidate_discovery"],[])
            self.assertEqual(s["pending"]["provider"],"chatgpt_web_browser")

    def test_bound_exclusions_cannot_be_reenabled(self):
        with tempfile.TemporaryDirectory() as td:
            p=routes_for([row("google-jobs","https://www.google.com/search","discovery")],[],
                         {**POLICY,"provider_chain":True,"excluded_providers":["exa","google"]})
            s=advance(p,td,QUERIES,excluded=["chatgpt_web_browser","direct_sources","local_index"],target=9)
            self.assertEqual(s["stages"][0]["status"],"not_reached")
            report=json.loads((Path(td)/"coverage_report.json").read_text())
            self.assertEqual(report["target_count"],9)
            self.assertEqual([x["provider"] for x in report["discovery_stages"]],
                             ["exa","chatgpt_web_browser"])
            self.assertNotIn("google", [x["provider"] for x in report["discovery_stages"]])

    def test_marketplace_is_not_requested_and_remains_in_ledger(self):
        rows = [row("site","https://example.com/jobs"),
                row("market","https://www.upwork.com/jobs")]
        p = routes_for(rows, [], {**POLICY, "provider_chain":True})
        self.assertEqual(len(p["tasks"]),1)
        market = next(r for r in p["sources"] if r["source_id"]=="market")
        self.assertEqual(market["reason"],"excluded_marketplace")
        with tempfile.TemporaryDirectory() as td:
            r=Reader()
            s=advance(p,td,QUERIES,excluded=list(ORDER[:2])+["local_index"],reader=r,direct_batches=1)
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
            self.assertEqual(out["stages"][2]["reason"],"interrupted_direct_pages_preserved")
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
            self.assertEqual(out["stages"][2]["reason"],"interrupted_direct_pages_preserved")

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
            self.assertEqual(out["stages"][2]["reason"],"direct_stage_failed_pages_preserved")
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
