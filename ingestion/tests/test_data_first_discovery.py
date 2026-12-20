"""Data-first replacement: no legacy source input, no HTML auto-discovery."""
import copy
import csv
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.current_discovery import (
    data_first_plan, registered_scan, external_query_plan, prepare_external_hits, prepare_ats_catalog_hints, prepare_ats_catalog_csv,
    _listing_review_needs, main as discovery_main,
)
from vacature_ingestion.source_batch import StopScan, main as batch_main, parse_page, task_url, job_key, run_batch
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
        self.assertGreaterEqual(len(p["sources"]), 30)
        self.assertGreaterEqual(len(p["tasks"]), 51)
        source_ids = {s["source_id"] for s in p["sources"]}
        self.assertTrue({"himalayas", "jobicy-api", "we-work-remotely", "remotive",
                         "arbeitnow-api", "wordpress-jobs", "remote-ok",
                         "working-nomads", "remote-landers-api", "remotejobs-org"} <= source_ids)
        wp_careers = [s for s in SPECS if s.get("source_id") == "wp-careers-jobs"]
        self.assertEqual(wp_careers, [])
        self.assertNotIn("wp-careers-jobs", source_ids)
        self.assertEqual(p["source_strategy"], "api_ats_feed_first")
        self.assertFalse(p["legacy_register_used_for_primary"])
        self.assertTrue(all(s["task_ids"] for s in p["sources"]))
        self.assertFalse(any(t["kind"] == "html" for t in p["tasks"]))
        self.assertFalse({"google-jobs", "serpapi", "searxng",
                          "company-webflow"} & source_ids)
        self.assertEqual(p, data_first_plan(config(), SPECS, today=TODAY))
        with self.assertRaises(TypeError):
            data_first_plan(config(), SPECS, rows=[row("legacy", "https://example.org/jobs")])
        new = dict(config(), vacancy_search_mode="api_ats_feed_first")
        self.assertEqual(data_first_plan(new,SPECS,today=TODAY)["tasks"],p["tasks"])

    def test_v3_public_api_routes_do_not_filter_himalayas_or_remoshift_to_nl(self):
        cfg = dict(config(), vacancy_policy_revision="andrew-2026-12-20-v3",
                   allowed_work_locations="REMOTE_GENERAL",
                   vacancy_allowed_employer_regions="rich_america_canada_europe",
                   vacancy_search_mode="api_ats_feed_first",
                   max_posting_age_days="28", min_monthly_salary_eur="0")
        p = data_first_plan(cfg, SPECS, today=TODAY)
        scoped = [t for t in p["tasks"] if t["kind"] in {"himalayas", "remoshift"}]
        self.assertTrue(scoped)
        self.assertTrue(all("country" not in t["params"] for t in scoped))
        legacy = data_first_plan(config(), SPECS, today=TODAY)
        legacy_himalayas = [t for t in legacy["tasks"] if t["kind"] == "himalayas"]
        self.assertTrue(all(t["params"].get("country") == "NL" for t in legacy_himalayas))

    def test_verified_dynamic_tenant_does_not_require_register_row(self):
        p = data_first_plan(config(), SPECS, today=TODAY, bindings=[
            binding(), binding("https://jobs.eu.lever.co/fictional"),
            binding("https://jobs.ashbyhq.com/fictional"),
        ])
        self.assertEqual(len(p["tasks"]), len(data_first_plan(config(), SPECS, today=TODAY)["tasks"]) + 3)
        self.assertEqual(len(p["discovered_bindings"]), 3)
        urls = {t["base_url"] for t in p["tasks"]}
        self.assertIn("https://boards-api.greenhouse.io/v1/boards/fictional/jobs", urls)
        self.assertIn("https://api.eu.lever.co/v0/postings/fictional", urls)
        self.assertIn("https://api.ashbyhq.com/posting-api/job-board/fictional", urls)
        self.assertTrue(all("ownership_evidence" not in b for b in p["discovered_bindings"]))
        self.assertFalse(any(t["kind"]=="html" for t in p["tasks"]))

    def test_reviewed_additional_platforms_plan_without_default_expansion(self):
        boards = ["https://apply.workable.com/fictional",
                  "https://fictional.jobs.personio.de",
                  "https://fictional.teamtailor.com",
                  "https://jobs.smartrecruiters.com/Fictional",
                  "https://fictional.pinpointhq.com",
                  "https://jobs.smartrecruiters.com/AnotherFictional"]
        p = data_first_plan(config(), SPECS, today=TODAY,
                            bindings=[binding(b) for b in boards])
        self.assertEqual(len(p["discovered_bindings"]), 6)
        self.assertEqual(len(p["tasks"]), len(data_first_plan(config(), SPECS, today=TODAY)["tasks"]) + 7)
        urls = {t["base_url"] for t in p["tasks"]}
        self.assertTrue({"https://www.workable.com/api/accounts/fictional",
                         "https://fictional.jobs.personio.de/xml",
                         "https://fictional.teamtailor.com/jobs.rss",
                         "https://api.smartrecruiters.com/v1/companies/Fictional/postings",
                         "https://api.smartrecruiters.com/v1/companies/AnotherFictional/postings",
                         "https://fictional.pinpointhq.com/postings.json"} <= urls)
        self.assertEqual({t["params"]["language"] for t in p["tasks"]
                          if t["base_url"] == "https://fictional.jobs.personio.de/xml"}, {"en", "nl"})
        self.assertFalse(any(t["kind"] == "html" for t in p["tasks"]))
        self.assertGreaterEqual(len(data_first_plan(config(), SPECS, today=TODAY)["tasks"]), 51)
        with self.assertRaises(ValueError):
            data_first_plan(config(), SPECS, today=TODAY, bindings=[binding("https://apply.workable.com/j")])

    def test_gem_polymer_official_dynamic_routes(self):
        p = data_first_plan(config(), SPECS, today=TODAY, bindings=[
            binding("https://jobs.gem.com/fictional"),
            binding("https://jobs.polymer.co/fictional"),
        ])
        self.assertEqual(len(p["tasks"]), len(data_first_plan(config(), SPECS, today=TODAY)["tasks"]) + 2)
        tasks = {t["kind"]:t for t in p["tasks"]}
        self.assertEqual(tasks["gem"]["base_url"], "https://api.gem.com/job_board/v0/fictional/job_posts/")
        self.assertEqual(tasks["polymer"]["base_url"], "https://api.polymer.co/v1/hire/organizations/fictional/jobs")
        state = {"page":1,"cursor":None,"page_keys":[]}
        gem = {"id":"aBc123", "title":"WordPress Engineer",
               "absolute_url":"https://jobs.gem.com/fictional/aBc123",
               "content_plain":"Maintain WordPress plugins", "first_published_at":"2026-12-01"}
        polymer = {"id":15394,"job_id":15394,"title":"Web Designer",
                   "job_post_url":"https://jobs.polymer.co/fictional/15394",
                   "remoteness_pretty":"Remote","remote_restriction_country_list":["NL"]}
        for kind,payload in (("gem",[gem]),("polymer",{"items":[polymer],
                "meta":{"is_first":True,"is_last":True,"page":1,"total":1}})):
            with self.subTest(kind=kind):
                task=tasks[kind]
                obs=parse_page(task,task_url(task,state),json.dumps(payload).encode(),{"status":200},state)
                self.assertTrue(obs["complete"])
                self.assertEqual(len(obs["candidates"]),1)
                self.assertEqual(obs["candidates"][0]["verification_status"],"discovery_only")
        # Validated provider URLs must win over every unchecked alias.
        aliases = ("detail_url", "absolute_url", "hostedUrl", "jobUrl", "url",
                   "link", "redirect_url", "guid", "applicationLink", "apply_url", "applyUrl")
        for kind, row, role_field in (("gem", gem, "absolute_url"),
                                       ("polymer", polymer, "job_post_url")):
            mixed = {**row, **{key: "https://other.example/jobs/foreign" for key in aliases if key != role_field}}
            payload = [mixed] if kind == "gem" else {"items":[mixed],
                "meta":{"is_first":True,"is_last":True,"page":1,"total":1}}
            task = tasks[kind]
            c, = parse_page(task, task_url(task,state), json.dumps(payload).encode(), {"status":200}, state)["candidates"]
            self.assertEqual(c["url"], row[role_field])
            self.assertIsNone(c["apply_url_hint"])
        bad = dict(gem, absolute_url="https://jobs.gem.com/other/aBc123")
        with self.assertRaises(ValueError):
            parse_page(tasks["gem"],task_url(tasks["gem"],state),json.dumps([bad]).encode(),{"status":200},state)
        partial={"items":[polymer],"meta":{"is_first":True,"is_last":False,"page":1,"total":2}}
        obs=parse_page(tasks["polymer"],task_url(tasks["polymer"],state),json.dumps(partial).encode(),{"status":200},state)
        self.assertFalse(obs["complete"])
        self.assertIsNone(obs["next"])  # no undocumented public continuation

    def test_catalog_hints_never_activate_or_guess(self):
        out=prepare_ats_catalog_hints([
            "https://jobs.gem.com/fictional",
            "https://jobs.gem.com/fictional/",
            "https://jobs.polymer.co/fictional",
            "https://fictional.recruitee.com",
            "https://fictional.wd5.myworkdayjobs.com/Careers",
            "https://jobs.lever.co/blocked",
            "https://jobs.gem.com/fictional?token=secret",
            "https://127.0.0.1/jobs",
            "https://upwork.com/jobs",
        ],blocked_route_prefixes=["https://jobs.lever.co/blocked"])
        self.assertEqual(out["counts"]["reviewable"],3)
        self.assertEqual(out["counts"]["research_only"],1)
        self.assertEqual(out["counts"]["duplicates"],1)
        self.assertEqual(out["counts"]["invalid_or_denied"],4)
        self.assertTrue(all(not h["automatic_fetch"] for h in out["ats_board_hints"]))
        self.assertEqual(out["verified_count"],0)
        self.assertEqual(out["register_writes"],0)
        with self.assertRaises(ValueError):
            data_first_plan(config(),SPECS,today=TODAY,bindings=out["ats_board_hints"][:1])

    def test_real_directory_board_shape_and_global_csv_deduplication(self):
        teamtailor = "https://fictional.teamtailor.com"
        urls = [teamtailor + "/jobs"] + [
            "https://jobs.lever.co/company" + str(i) for i in range(4999)
        ] + [teamtailor, "https://fictional.bamboohr.com/careers"]
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"boards.csv", Path(tmp)/"hints.json"
            with src.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["ats", "board_url", "api_url"])
                for url in urls:
                    w.writerow(["untrusted provider", url, "https://127.0.0.1/private"])
            result = prepare_ats_catalog_csv(src)
            self.assertEqual(result["counts"], {"raw_urls":5002,"invalid_or_denied":0,
                "duplicates":1,"reviewable":5000,"research_only":1})
            self.assertEqual(result["batches"], 2)
            hint = result["ats_board_hints"][0]
            self.assertEqual(hint["careers_url"], teamtailor)
            self.assertEqual(hint["catalog_board_url"], teamtailor + "/jobs")
            self.assertFalse(any(h["automatic_fetch"] for h in result["ats_board_hints"]))
            self.assertEqual(discovery_main(["catalog","--input",str(src),"--out",str(dst)]),0)
            self.assertEqual(json.loads(dst.read_text()),result)
            denied=prepare_ats_catalog_csv(src,blocked_route_prefixes=[teamtailor])
            self.assertEqual(denied["counts"]["invalid_or_denied"],2)
            self.assertEqual(denied["counts"]["reviewable"],4999)
            with self.assertRaises(ValueError):
                src.write_text("ats,api_url\nfixture,https://127.0.0.1/private\n")
                prepare_ats_catalog_csv(src)

    def test_smartrecruiters_exact_page_and_duplicate_guard(self):
        p = data_first_plan(config(), SPECS, today=TODAY,
                            bindings=[binding("https://jobs.smartrecruiters.com/Fictional")])
        t = next(t for t in p["tasks"] if t["kind"] == "smartrecruiters")
        state = {"page": 1, "cursor": None, "page_keys": []}
        row = {"id": "123", "name": "WordPress Developer",
               "company": {"identifier": "Fictional", "name": "Fictional Employer"},
               "ref": "https://api.smartrecruiters.com/v1/companies/Fictional/postings/123"}
        data = {"limit": 100, "offset": 0, "totalFound": 2, "content": [row]}
        obs = parse_page(t, task_url(t,state), json.dumps(data).encode(), {"status":200}, state)
        self.assertFalse(obs["complete"])
        self.assertEqual(obs["next"], 1)
        self.assertEqual(obs["candidates"][0]["verification_status"], "discovery_only")
        self.assertEqual(job_key(obs["candidates"][0]), job_key({
            "url":"https://jobs.smartrecruiters.com/Fictional/123-wordpress-developer",
            "title":"WordPress Developer"}))
        nxt = {"page":2,"cursor":1,"page_keys":[obs["page_key"]],
               "smartrecruiters_total":2,"smartrecruiters_ids":["123"]}
        with self.assertRaises(ValueError):
            parse_page(t,task_url(t,nxt),json.dumps(dict(data,offset=1)).encode(),{"status":200},nxt)
        bad = dict(row,ref="https://api.smartrecruiters.com/v1/companies/other/postings/123")
        with self.assertRaises(ValueError):
            parse_page(t,task_url(t,state),json.dumps(dict(data,content=[bad])).encode(),{"status":200},state)

    def test_pinpoint_preserves_exact_posting_and_not_hidden_salary(self):
        p = data_first_plan(config(), SPECS, today=TODAY,
                            bindings=[binding("https://fictional.pinpointhq.com")])
        t = next(t for t in p["tasks"] if t["kind"] == "pinpoint")
        role = "https://fictional.pinpointhq.com/en/postings/01234567-89ab-cdef-0123-456789abcdef"
        row = {"id":"123", "title":"WordPress Developer","url":role,
               "description":"Maintain websites", "key_responsibilities":"Develop WooCommerce plugins",
               "compensation_visible":False,"compensation":"EUR 6000 / month"}
        state = {"page":1,"cursor":None,"page_keys":[]}
        obs = parse_page(t,task_url(t,state),json.dumps({"data":[row]}).encode(),{"status":200},state)
        self.assertTrue(obs["complete"])
        self.assertEqual(obs["candidates"][0]["salary_hint"], "")
        self.assertIn("WooCommerce", obs["candidates"][0]["listing_evidence"]["text"])
        self.assertEqual(obs["candidates"][0]["url"], role)
        self.assertEqual(obs["candidates"][0]["verification_status"], "discovery_only")
        salary = {"compensation_minimum": 50000, "compensation_maximum": 65000,
                  "compensation_currency": "EUR", "compensation_frequency": "annual"}
        foreign = {key: "https://other.example/jobs/foreign" for key in
                   ("detail_url", "absolute_url", "hostedUrl", "jobUrl", "link", "redirect_url",
                    "guid", "applicationLink", "apply_url", "applyUrl")}
        for visible in (True, False, "true"):
            mixed = {**row, **salary, **foreign, "compensation_visible": visible}
            mixed.pop("compensation", None)
            if visible is not True:
                mixed.update({"salary_text": "secret", "baseSalary": 999999,
                              "salary_min": 888888, "_job": {"salary": "hidden"}})
            c, = parse_page(t,task_url(t,state),json.dumps({"data":[mixed]}).encode(),
                            {"status":200},state)["candidates"]
            self.assertEqual(c["url"], role)
            self.assertIsNone(c["apply_url_hint"])
            self.assertEqual(c["verification_status"], "discovery_only")
            fields = c["listing_evidence"]["provider_fields"]
            review = _listing_review_needs(c, set(c["source_ids"]))
            if visible is True:
                self.assertEqual({k: fields[k] for k in salary}, salary)
                self.assertIn("50000", c["salary_hint"])
                self.assertIn("EUR", c["salary_hint"])
                self.assertEqual(review["fields"]["salary"]["availability"], "provider_fields_present")
            else:
                self.assertFalse(set(fields) & (set(salary) | {"salary_text", "baseSalary", "salary_min"}))
                self.assertEqual(c["salary_hint"], "")
                self.assertEqual(review["fields"]["salary"]["availability"], "not_found_in_import")
            self.assertFalse(review["final_score_authorized"])
        with self.assertRaises(ValueError):
            parse_page(t,task_url(t,state),json.dumps({"data":[dict(row,url=role.replace("fictional.","other."))]}).encode(),{"status":200},state)

    def test_recognized_nonimplemented_board_is_research_only(self):
        out = prepare_external_hits([{"url":"https://fictional.bamboohr.com/careers/123",
                                     "title":"WordPress Developer"}],
                    registered_role_urls=[],prior_role_urls=[],seen_external_urls=[])
        hint, = out["ats_board_hints"]
        self.assertFalse(hint["automatic_fetch"])
        self.assertEqual(hint["status"], "research_only_provider_not_implemented")
        with self.assertRaises(ValueError):
            data_first_plan(config(),SPECS,today=TODAY,bindings=[binding(hint["careers_url"])])

    def test_reviewed_dotted_ashby_lever_boards(self):
        boards = ["https://jobs.ashbyhq.com/fictional.example",
                  "https://jobs.lever.co/fictional.example",
                  "https://jobs.eu.lever.co/fictional.example"]
        hints = prepare_ats_catalog_hints(boards)
        self.assertEqual(hints["counts"]["reviewable"], 3)
        self.assertEqual(hints["verified_count"], 0)
        p = data_first_plan(config(), SPECS, today=TODAY, bindings=[binding(b) for b in boards])
        self.assertEqual(len(p["tasks"]), len(data_first_plan(config(), SPECS, today=TODAY)["tasks"]) + 3)
        uuid = "01234567-89ab-cdef-0123-456789abcdef"
        state = {"page": 1, "cursor": None, "page_keys": []}
        for b, endpoint, kind in zip(boards, [
            "https://api.ashbyhq.com/posting-api/job-board/fictional.example",
            "https://api.lever.co/v0/postings/fictional.example",
            "https://api.eu.lever.co/v0/postings/fictional.example"], ["ashby", "lever", "lever"]):
            task, = [t for t in p["tasks"] if t["base_url"] == endpoint]
            self.assertEqual(task["kind"], kind)
            role = b + "/" + uuid
            apply = role + ("/application" if kind == "ashby" else "/apply")
            self.assertEqual(job_key({"url": role, "title": "WordPress Engineer"}),
                             job_key({"url": apply, "title": ""}))
            if kind == "ashby":
                record = {"title": "WordPress Engineer", "jobUrl": role, "applyUrl": apply,
                          "isListed": True, "descriptionPlain": "Build WordPress websites"}
                payload = {"jobs": [record]}
                field = "jobUrl"
            else:
                record = {"id": uuid, "text": "WordPress Engineer", "hostedUrl": role,
                          "applyUrl": apply, "descriptionPlain": "Build WordPress websites"}
                payload = [record]
                field = "hostedUrl"
            url = task_url(task, state)
            obs = parse_page(task, url, json.dumps(payload).encode(), {"status": 200}, state)
            self.assertEqual(len(obs["candidates"]), 1)
            self.assertEqual(obs["candidates"][0]["verification_status"], "discovery_only")
            record.update({key: "https://other.example/jobs/foreign" for key in
                           ("detail_url", "absolute_url", "url", "link", "redirect_url",
                            "guid", "applicationLink", "apply_url")})
            c, = parse_page(task, url, json.dumps(payload).encode(), {"status": 200}, state)["candidates"]
            self.assertEqual(c["url"], role)
            self.assertEqual(c["apply_url_hint"], apply)
            record[field] = role.replace("fictional.example", "other.example")
            with self.assertRaises(ValueError):
                parse_page(task, url, json.dumps(payload).encode(), {"status": 200}, state)
        for board in ["https://jobs.ashbyhq.com/fictional..example",
                      "https://jobs.lever.co/fictional.",
                      "https://jobs.lever.co/fictional%2Eexample",
                      "https://jobs.lever.co/fictional%2Fexample",
                      "https://apply.workable.com/fictional.example",
                      "https://job-boards.greenhouse.io/fictional.example"]:
            with self.subTest(board=board), self.assertRaises(ValueError):
                data_first_plan(config(), SPECS, today=TODAY, bindings=[binding(board)])

    def test_reviewed_recruitee_uses_public_xml_not_token_api(self):
        board = "https://fictional.recruitee.com"
        p = data_first_plan(config(), SPECS, today=TODAY, bindings=[binding(board)])
        self.assertEqual(len(p["tasks"]), len(data_first_plan(config(), SPECS, today=TODAY)["tasks"]) + 1)
        task, = [t for t in p["tasks"] if t["kind"] == "recruitee_official_xml"]
        url = board + "/api/feeds/offers.xml"
        self.assertEqual(task["base_url"], url)
        state = {"page": 1, "cursor": None, "page_keys": []}
        raw = b"""<offers><offer><id>123</id><title>WordPress Engineer</title>
            <careers_url>https://fictional.recruitee.com/o/wordpress-engineer</careers_url>
            <slug>wordpress-engineer</slug><description>Build WordPress websites</description>
            <published_at>2026-12-01T00:00:00Z</published_at>
            <country_code>NL</country_code><remote>true</remote><hybrid>false</hybrid>
            <on_site>false</on_site></offer></offers>"""
        meta = {"status": 200, "content_type": "application/xml"}
        out = parse_page(task, task_url(task, state), raw, meta, state)
        self.assertTrue(out["complete"])
        self.assertEqual(len(out["candidates"]), 1)
        self.assertEqual(out["candidates"][0]["verification_status"], "discovery_only")
        self.assertEqual(out["candidates"][0]["url"], board + "/o/wordpress-engineer")
        with self.assertRaises(ValueError):
            parse_page(task, url, raw.replace(b"fictional.recruitee.com", b"other.recruitee.com"), meta, state)
        with self.assertRaises(ValueError):
            parse_page(task, url, b"<!DOCTYPE offers><offers/>", meta, state)
        empty = parse_page(task, url, b"<offers/>", meta, state)
        self.assertNotIn("official_no_hiring_statement", empty)
        for bad in ("https://www.recruitee.com", board + "/api/offers", board + "?token=x"):
            with self.assertRaises(ValueError):
                data_first_plan(config(), SPECS, today=TODAY, bindings=[binding(bad)])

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
        with tempfile.TemporaryDirectory() as td, \
             patch("vacature_ingestion.current_discovery.run_batch", wraps=run_batch) as batch:
            out=registered_scan(p,td,batches=10,batch_size=64,reader=r)
            self.assertEqual(batch.call_count, (len(p["tasks"]) + 7) // 8)
            self.assertTrue(all(c.kwargs["limit"] <= 8 for c in batch.call_args_list))
        self.assertEqual(len(r.urls), len(p["tasks"]))
        self.assertEqual(out["source_counts"], {"blocked": len(p["sources"])})
        self.assertEqual(out["task_counts"], {"blocked": len(p["tasks"])})
        self.assertEqual(out["verified_count"],0)
        self.assertFalse(out["legacy_register_used_for_primary"])
        self.assertNotIn("controller_recovery_counts",out)
        self.assertEqual(out["source_strategy"],"api_ats_feed_first")
        self.assertEqual(out["candidate_discovery"],[])

    def test_no_empty_batch_after_all_planned_tasks_are_accounted_for(self):
        p = data_first_plan(config(), SPECS, today=TODAY)
        class Reader:
            def __init__(self):
                self.urls = []
            def get(self, url):
                self.urls.append(url)
                if url == "https://authenticjobs.com/job-feed.xml":
                    raise StopScan("bounded_feed_or_unproven_listing_end", "partial")
                raise StopScan("http_403", http_status=403)
        for size in (64, 32, 8, 4):
            with self.subTest(size=size), tempfile.TemporaryDirectory() as td, \
                 patch("vacature_ingestion.current_discovery.run_batch", wraps=run_batch) as batch:
                reader = Reader()
                callbacks = []
                out = registered_scan(p, td, batches=20, batch_size=size,
                                      reader=reader, on_batch=callbacks.append)
                expected_batches = (len(p["tasks"]) + 7) // 8 if size >= 8 else (len(p["tasks"]) + 3) // 4
                self.assertEqual(batch.call_count, expected_batches)
                self.assertEqual(len(callbacks), expected_batches)
                self.assertEqual(len(reader.urls), len(p["tasks"]))
                self.assertEqual(out["task_counts"], {"blocked": len(p["tasks"]) - 1, "partial": 1})
                self.assertEqual(out["verified_count"], 0)
                self.assertEqual(json.loads((Path(td)/"coverage_report.json").read_text()), out)

    def test_terminal_failure_and_explicit_retry_do_not_trigger_empty_batch(self):
        p = data_first_plan(config(), SPECS, today=TODAY)
        class Reader:
            def __init__(self):
                self.urls = []
            def get(self, url):
                self.urls.append(url)
                if url == "https://authenticjobs.com/job-feed.xml":
                    raise TimeoutError("fixture")
                if url == "https://trulyremotework.com/feed.json":
                    raise ValueError("malformed fixture")
                raise StopScan("http_403", http_status=403)
        for retry in (False, True):
            with self.subTest(retry=retry), tempfile.TemporaryDirectory() as td, \
                 patch("vacature_ingestion.current_discovery.run_batch", wraps=run_batch) as batch:
                reader = Reader()
                out = registered_scan(p, td, batches=10, batch_size=64,
                                      reader=reader, retry_transient=retry)
                self.assertGreaterEqual(batch.call_count, (len(p["tasks"]) + 7) // 8)
                self.assertTrue(all(c.kwargs["limit"] <= 8 for c in batch.call_args_list))
                self.assertEqual(reader.urls.count("https://authenticjobs.com/job-feed.xml"), 2 if retry else 1)
                self.assertEqual(reader.urls.count("https://trulyremotework.com/feed.json"), 1)
                self.assertEqual(out["task_counts"], {"blocked": len(p["tasks"]) - 2, "unavailable": 2})
                self.assertEqual(out["verified_count"], 0)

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
