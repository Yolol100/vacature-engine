"""Data-first replacement: no legacy source input, no HTML auto-discovery."""
import copy
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.current_discovery import (
    data_first_plan, registered_scan, external_query_plan, prepare_external_hits,
)
from vacature_ingestion.source_batch import StopScan, main as batch_main
from vacature_ingestion.registry_filter import RegistrySourceError
from test_current_discovery import config, report, TODAY
from test_source_batch import row

SPECS = json.loads((Path(__file__).resolve().parents[1] / "source-specs.deploy.json").read_text())


def binding(board="https://job-boards.greenhouse.io/fictional"):
    return {"employer": "Fictional Employer", "employer_url": "https://example.org/careers",
            "board_url": board, "checked_on": TODAY.isoformat(),
            "ownership_evidence": "Synthetic reviewed first-party link; fixture only."}


class DataFirstTests(unittest.TestCase):
    def test_primary_plan_independent_of_legacy_source_register(self):
        p = data_first_plan(config(), SPECS, today=TODAY)
        self.assertEqual(len(p["sources"]), 25)
        self.assertEqual(len(p["tasks"]), 41)
        self.assertEqual(p["source_strategy"], "api_ats_feed_first")
        self.assertFalse(p["legacy_register_used_for_primary"])
        self.assertTrue(all(s["task_ids"] for s in p["sources"]))
        self.assertFalse(any(t["kind"] == "html" for t in p["tasks"]))
        self.assertFalse({"remotejobs-org", "arbeitnow-api", "google-jobs", "serpapi",
                          "searxng", "company-automattic", "company-webflow"} &
                         {s["source_id"] for s in p["sources"]})
        self.assertEqual(p, data_first_plan(config(), SPECS, today=TODAY))
        with self.assertRaises(TypeError):
            data_first_plan(config(), SPECS, rows=[row("legacy", "https://example.org/jobs")])
        new = dict(config(), vacancy_search_mode="api_ats_feed_first")
        self.assertEqual(data_first_plan(new,SPECS,today=TODAY)["tasks"],p["tasks"])

    def test_verified_dynamic_tenant_does_not_require_register_row(self):
        p = data_first_plan(config(), SPECS, today=TODAY, bindings=[
            binding(), binding("https://jobs.eu.lever.co/fictional"),
            binding("https://jobs.ashbyhq.com/fictional"),
        ])
        self.assertEqual(len(p["tasks"]), 44)
        self.assertEqual(len(p["discovered_bindings"]), 3)
        urls = {t["base_url"] for t in p["tasks"]}
        self.assertIn("https://boards-api.greenhouse.io/v1/boards/fictional/jobs", urls)
        self.assertIn("https://api.eu.lever.co/v0/postings/fictional", urls)
        self.assertIn("https://api.ashbyhq.com/posting-api/job-board/fictional", urls)
        self.assertTrue(all("ownership_evidence" not in b for b in p["discovered_bindings"]))
        self.assertFalse(any(t["kind"]=="html" for t in p["tasks"]))

    def test_untrusted_or_unsupported_dynamic_bindings_fail_closed(self):
        bad = [
            {"url":"https://jobs.ashbyhq.com/fictional", "title":"WordPress Developer"},
            dict(binding(),checked_on=(TODAY-timedelta(days=1)).isoformat()),
            dict(binding(),employer_url="https://job-boards.greenhouse.io/another"),
            dict(binding(),board_url="https://job-boards.greenhouse.io/fictional/jobs/123"),
            dict(binding(),board_url="https://job-boards.greenhouse.io/fictional?token=secret"),
            dict(binding(),board_url="https://job-boards.eu.greenhouse.io/fictional"),
            dict(binding(),board_url="https://api.lever.co/v0/postings/fictional"),
            dict(binding(),board_url="https://fictional.example.org/jobs/feed"),
            dict(binding(),board_url="https://127.0.0.1/fictional"),
            dict(binding(),board_url="https://jobs.lever.co/fictional%2Fother"),
            dict(binding(),ownership_evidence="unverified"),
        ]
        for v in bad:
            with self.subTest(value=v), self.assertRaises(ValueError):
                data_first_plan(config(),SPECS,today=TODAY,bindings=[v])
        with self.assertRaises(ValueError):
            data_first_plan(config(),SPECS,today=TODAY,bindings=[binding(),binding()])
        with self.assertRaises(ValueError):
            data_first_plan(config(),SPECS,today=TODAY,
                            bindings=[binding("https://job-boards.greenhouse.io/fueledcareers")])

    def test_live_policy_unchanged(self):
        for k,v in (("min_monthly_salary_eur","2999"),("max_posting_age_days","15"),
                    ("allowed_work_locations","VN"),("vacancy_require_verified_salary_for_final","FALSE")):
            with self.subTest(key=k),self.assertRaises(ValueError):
                data_first_plan(dict(config(),**{k:v}),SPECS,today=TODAY)

    def test_primary_scan_cannot_schedule_html_after_provider_refusal(self):
        p=data_first_plan(config(),SPECS,today=TODAY)
        class Reader:
            def __init__(self): self.urls=[]
            def get(self,url):
                self.urls.append(url)
                raise StopScan("http_403",http_status=403)
        r=Reader()
        with tempfile.TemporaryDirectory() as td:
            out=registered_scan(p,td,batches=2,batch_size=64,reader=r)
        self.assertEqual(len(r.urls),41)
        self.assertEqual(out["source_counts"],{"blocked":25})
        self.assertEqual(out["task_counts"],{"blocked":41})
        self.assertEqual(out["verified_count"],0)
        self.assertFalse(out["legacy_register_used_for_primary"])
        self.assertNotIn("controller_recovery_counts",out)
        self.assertEqual(out["source_strategy"],"api_ats_feed_first")
        self.assertEqual(out["candidate_discovery"],[])

    def test_legacy_only_manual_research_after_zero_verified(self):
        rep=report();rep["source_strategy"]="api_ats_feed_first"
        rows=[row("old-site","https://legacy.example.org/careers"),
              row("google-jobs","https://google.example.org/jobs"),
              row("source-b","https://blocked.example.org/jobs")]
        for r in rows:r["source_name"]="Fixture"
        kwargs=dict(reviewed_role_urls=[],registered_phase_closed=True,
                    documented_gaps={"source-b":"provider access denied"},today=TODAY)
        result=external_query_plan(rep,legacy_research_sources=rows,**kwargs)
        self.assertEqual(len(result["legacy_research_hints"]),1)
        self.assertFalse(result["legacy_research_hints"][0]["automatic_fetch"])
        self.assertEqual(result["legacy_research_hints"][0]["source_id"],"old-site")
        for change in ({"registered_phase_closed":False},{"reviewed_role_urls":["https://example.org/jobs/wordpress-developer"]}):
            with self.assertRaises(ValueError):
                external_query_plan(rep,legacy_research_sources=rows,**{**kwargs,**change})

    def test_external_role_discovers_board_hint_not_activation(self):
        role = "https://job-boards.greenhouse.io/fictional/jobs/123"
        args = dict(registered_role_urls=[],prior_role_urls=[],seen_external_urls=[])
        out = prepare_external_hits([{"url":role,"title":"WordPress Developer"}],**args)
        hint, = out["ats_board_hints"]
        self.assertEqual(hint["careers_url"],"https://job-boards.greenhouse.io/fictional")
        self.assertFalse(hint["automatic_fetch"])
        self.assertEqual(hint["status"],"independent_employer_binding_required")
        self.assertEqual(out["verified_count"],0)
        denied = prepare_external_hits([{"url":role,"title":"WordPress Developer"}],
            blocked_route_prefixes=["https://job-boards.greenhouse.io/fictional"],**args)
        self.assertEqual(denied["ats_board_hints"],[])
        with self.assertRaises(ValueError):
            data_first_plan(config(),SPECS,today=TODAY,bindings=out["ats_board_hints"])

    def test_current_cli_reads_config_only(self):
        calls=[]
        def response(url,token):
            calls.append(url)
            if "Config" not in url:
                raise AssertionError("legacy source list requested")
            return {"values":[["key","value"],*[list(x) for x in config().items()]]}
        with tempfile.TemporaryDirectory() as td, \
             patch.dict("os.environ",{"GOOGLE_SERVICE_ACCOUNT_JSON":"{}"},clear=True), \
             patch("vacature_ingestion.registry_filter._service_account_token",return_value="fixture"), \
             patch("vacature_ingestion.registry_filter._request_json",side_effect=response), \
             patch("vacature_ingestion.current_discovery.registered_scan",
                   return_value={"source_strategy":"api_ats_feed_first","source_counts":{},
                                 "task_counts":{},"candidate_discovery":[]}) as scan:
            self.assertEqual(batch_main(["--spreadsheet-id","fixture","--out-dir",td]),2)
        self.assertEqual(len(calls),1)
        self.assertTrue(scan.call_args.args[0]["source_strategy"]=="api_ats_feed_first")
        self.assertFalse(scan.call_args.args[0]["legacy_register_used_for_primary"])
