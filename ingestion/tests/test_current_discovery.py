"""Current registered-first handoff and external hydration; synthetic only."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from datetime import date

from vacature_ingestion.current_discovery import (
    external_query_plan, prepare_external_hits, hydrate_external,
    registered_plan, registered_scan,
)
from vacature_ingestion.source_batch import StopScan

TODAY = date(2026, 12, 8)
URL = "https://company.example.org/careers/wordpress-developer"
OTHER = "https://other.example.org/jobs/wordpress-developer"
LEVER = "https://jobs.lever.co/fictional/12345678-1234-1234-1234-123456789012"


def report():
    return {
        "run_id": "synthetic-run", "registry_snapshot_sha256": "a" * 64,
        "config_snapshot_sha256": "b" * 64,
        "active_source_ids": ["source-a", "source-b"],
        "sources": [
            {"source_id": "source-a", "status": "checked_content", "pagination_complete": True,
             "listing_pages_checked": 1, "listing_urls_checked": ["https://example.org/jobs"],
             "content_evidence": "Synthetic complete employer listing."},
            {"source_id": "source-b", "status": "blocked", "reason": "robots_disallow"},
        ],
        "candidate_discovery": [{"url": URL}] * 20,
    }


def plan(rep=None, **kwargs):
    values = dict(reviewed_role_urls=[], registered_phase_closed=True,
                  documented_gaps={"source-b": "robots disallow on listing"}, today=TODAY)
    values.update(kwargs)
    return external_query_plan(rep or report(), **values)


def prepare(hits, **kwargs):
    values = dict(registered_role_urls=[], prior_role_urls=[], seen_external_urls=[])
    values.update(kwargs)
    return prepare_external_hits(hits, **values)


def hit(url=URL):
    return {"url": url, "title": "WordPress Developer", "employer": "Synthetic Employer",
            "publishedDate": "2026-12-07", "source_ids": ["spoofed"], "verified": True}


class Reader:
    def __init__(self, raw=None, denied=False):
        self.raw = raw
        self.denied = denied
        self.visited = []

    def get(self, url):
        self.visited.append(url)
        if self.denied:
            raise StopScan("robots_disallow")
        return {"status": 200, "content_type": "text/html"}, self.raw


def page(posted="2026-12-06"):
    node = {
        "@type": "JobPosting", "title": "WordPress Developer",
        "hiringOrganization": {"name": "Synthetic Employer"},
        "datePosted": posted, "jobLocationType": "TELECOMMUTE",
        "applicantLocationRequirements": {"name": "Netherlands"},
        "baseSalary": {"currency": "CAD", "value": {"minValue": 60000, "unitText": "YEAR"}},
    }
    return ("<html lang='en'><script type='application/ld+json'>" + json.dumps(node)
            + "</script><body>WordPress Developer</body></html>").encode()


def config():
    return {
        "policy_version": "current-high-income",
        "vacancy_allowed_employer_regions": "world_bank_high_income",
        "vacancy_income_classification_id": "world_bank_fy2027",
        "allowed_work_locations": "NL",
        "vacancy_require_verified_salary_for_final": "TRUE",
        "vacancy_browser_fallback_if_under_target": "TRUE",
        "vacancy_external_browser_fallback_min_verified": "5",
        "max_output_roles": "5", "max_posting_age_days": "14",
        "min_monthly_salary_eur": "3000", "target_role_families": "wordpress_ecosystem",
        "allowed_listing_languages": "en,nl",
        "vacancy_search_mode": "exhaustive_all_active_sources",
        "vacancy_search_stop_when_target_verified": "FALSE",
    }


def sources():
    return [
        {"source_id": "fixture-site", "source_name": "Fixture", "source_type": "employer_direct",
         "base_url": "https://example.org/careers", "access_mode": "official_careers", "status": "active"},
        {"source_id": "retired-site", "source_name": "Retired", "source_type": "employer_direct",
         "base_url": "https://retired.example.org/careers", "access_mode": "official_careers", "status": "retired"},
    ]


class CurrentDiscoveryTests(unittest.TestCase):
    def test_registered_plan_uses_current_policy_and_active_only(self):
        p = registered_plan(sources(), [], config())
        self.assertEqual([x["source_id"] for x in p["sources"]], ["fixture-site"])
        self.assertEqual(p["current_search_policy"]["target"], 5)
        for k, value in (("min_monthly_salary_eur", "NaN"),
                         ("min_monthly_salary_eur", "2999"),
                         ("vacancy_external_browser_fallback_min_verified", "4"),
                         ("max_posting_age_days", "15"),
                         ("vacancy_search_stop_when_target_verified", "TRUE")):
            bad = config()
            bad[k] = value
            with self.subTest(key=k), self.assertRaises(ValueError):
                registered_plan(sources(), [], bad)

    def test_registered_limits_reject_truncation_and_nonfinite_values(self):
        cases = (
            ("max_posting_age_days", 14.9),
            ("max_posting_age_days", True),
            ("max_posting_age_days", float("inf")),
            ("max_posting_age_days", None),
            ("vacancy_external_browser_fallback_min_verified", 5.9),
            ("vacancy_external_browser_fallback_min_verified", float("nan")),
            ("vacancy_external_browser_fallback_min_verified", False),
            ("max_output_roles", 5.9),
            ("max_output_roles", float("inf")),
            ("min_monthly_salary_eur", "2999.999999999999999999"),
            ("min_monthly_salary_eur", "Infinity"),
            ("min_monthly_salary_eur", None),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                bad = config()
                bad[key] = value
                with self.assertRaises(ValueError):
                    registered_plan(sources(), [], bad)

    def test_registered_integral_config_numbers_remain_compatible(self):
        for age, target, output in ((14, 5, 5), (14.0, 5.0, 5.0), ("14", "5", "5")):
            with self.subTest(age=age, target=target):
                cfg = config()
                cfg.update(max_posting_age_days=age,
                           vacancy_external_browser_fallback_min_verified=target,
                           max_output_roles=output)
                self.assertEqual(registered_plan(sources(), [], cfg)["current_search_policy"],
                                 {"target": 5, "max_age": 14, "salary_floor_eur": 3000.0})

    def test_registered_scan_pins_plan_and_does_not_promote_raw_hits(self):
        p = registered_plan(sources(), [], config())
        class FixtureReader:
            def __init__(self):
                self.visited = []
            def get(self, url):
                self.visited.append(url)
                return {"status": 200, "content_type": "text/html"}, (
                    b'<a href="/careers/wordpress-developer">WordPress Developer</a>')
        reader = FixtureReader()
        with tempfile.TemporaryDirectory() as td:
            out = registered_scan(p, td, batches=4, reader=reader)
            self.assertEqual(out["active_source_ids"], ["fixture-site"])
            self.assertEqual(out["verified_count"], 0)
            self.assertEqual(out["coverage_claim"], "partial")
            self.assertEqual(len(reader.visited), 1)
            self.assertTrue((Path(td) / "coverage_report.json").is_file())
            with self.assertRaises(ValueError):
                registered_scan(p, td, target=6, reader=reader)
            changed = copy.deepcopy(p)
            changed["sources"][0]["base_url"] = "https://other.example.org/careers"
            with self.assertRaises(ValueError):
                registered_scan(changed, td, reader=reader)

    def test_current_registered_first_external_queries_use_reviewed_count_not_raw_count(self):
        result = plan()
        self.assertTrue(result["external_required"])
        self.assertEqual(result["reviewed_unique_count"], 0)
        self.assertEqual(result["registered_coverage"], "partial")
        self.assertEqual(result["status"], "external_requested_not_run")
        self.assertEqual(len(result["queries"]), 4)
        self.assertEqual(result["queries"][0]["startPublishedDate"], "2026-11-24T00:00:00Z")
        self.assertFalse(result["paid_api_allowed"])

    def test_external_query_plan_varies_language_and_remote_geography_without_legacy_provider(self):
        queries = []
        for i in range(4):
            result = plan(round_index=i)
            self.assertEqual(result["provider_preference"], ["searxng", "chatgpt_web_browser"])
            self.assertEqual(result["searxng_execution"], "trusted_controller_only")
            self.assertEqual(result["searxng_result_status"], "discovery_only")
            self.assertEqual(result["status"], "external_requested_not_run")
            self.assertFalse(result["paid_api_allowed"])
            self.assertEqual(len(result["queries"]), 4)
            for item in result["queries"]:
                self.assertEqual(item["startPublishedDate"], "2026-11-24T00:00:00Z")
                self.assertEqual(item["numResults"], 10)
                queries.append(item["query"])
        self.assertEqual(len(set(queries)), 16)
        self.assertTrue(any("WordPress" in x for x in queries))
        self.assertTrue(any("WooCommerce" in x for x in queries))
        self.assertTrue(any("fully remote" in x for x in queries))
        self.assertTrue(any("US" in x for x in queries))
        self.assertTrue(any("UK" in x for x in queries))
        self.assertFalse(any("Netherlands" in x or "Nederland" in x
                            or "Europe" in x or "EMEA" in x for x in queries))

    def test_unresolved_registry_never_requests_external_stage(self):
        for kwargs in ({"registered_phase_closed": False}, {"documented_gaps": {}}):
            with self.subTest(kwargs=kwargs):
                result = plan(**kwargs)
                self.assertEqual(result["queries"], [])
                self.assertEqual(result["status"], "registered_review_or_gap_resolution_required")

    def test_every_registered_source_accounted_for_and_pinned(self):
        for mutate in (
            lambda r: r["sources"].pop(),
            lambda r: r["sources"].append(r["sources"][0]),
            lambda r: r.update(registry_snapshot_sha256="bad"),
        ):
            with self.subTest(mutate=mutate):
                rep = report()
                mutate(rep)
                with self.assertRaises(ValueError):
                    plan(rep)
        rep = report()
        rep["sources"][0]["listing_pages_checked"] = 0
        self.assertEqual(plan(rep)["unresolved_gap_ids"], ["source-a"])

    def test_five_unique_reviewed_roles_are_needed(self):
        self.assertEqual(plan(reviewed_role_urls=[LEVER, LEVER + "/apply"] * 3)["reviewed_unique_count"], 1)
        urls = [f"https://example.org/jobs/wordpress-{i}" for i in range(5)]
        self.assertEqual(plan(reviewed_role_urls=urls)["queries"], [])
        self.assertEqual(plan(reviewed_role_urls=urls)["registered_coverage"], "partial")

    def test_current_window_and_target_never_relaxed(self):
        for kwargs in ({"target": 4}, {"max_age": 15}, {"round_index": 4}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                plan(**kwargs)

    def test_external_prior_aliases_and_denied_routes_are_suppressed(self):
        result = prepare(
            [hit(LEVER + "/apply"), hit(URL + "?utm_source=foo"), hit(URL + "/"),
             hit("https://denied.example.org/careers/wordpress-developer"), hit(OTHER),
             hit("https://company.example.org/careers"), hit("http://example.org/jobs/role"),
             hit("https://company.example.org/jobs/role?token=secret")],
            prior_role_urls=[LEVER], registered_role_urls=[URL],
            blocked_route_prefixes=["https://denied.example.org/careers"])
        self.assertEqual([x["url"] for x in result["queue"]], [OTHER])
        self.assertEqual(result["counts"]["duplicate_or_prior"], 3)
        self.assertEqual(result["counts"]["denied_route"], 1)
        self.assertEqual(result["queue"][0]["source_ids"], [])
        self.assertEqual(result["verified_count"], 0)

    def test_prepare_deduplicates_query_order_and_preserves_semantic_ids(self):
        result = prepare([hit(URL + "?job=1&lang=en"), hit(URL + "?lang=en&job=1"),
                          hit(URL + "?job=2&lang=en")])
        self.assertEqual(len(result["queue"]), 2)

    def test_hydrate_only_approved_pages_and_never_marks_verified(self):
        queue = prepare([hit(), hit(OTHER)])["queue"]
        reader = Reader(page())
        result = hydrate_external(queue, approved_urls=[URL], today=TODAY, reader=reader)
        self.assertEqual(reader.visited, [URL])
        self.assertEqual(result["verified_count"], 0)
        row = result["queue"][0]
        self.assertFalse(row["verified"])
        self.assertEqual(row["structured"]["base_salary_currency"], "CAD")
        self.assertEqual(row["structured"]["date_posted"], "2026-12-06")
        self.assertEqual(result["queue"][1]["review_status"], "access_review_required")
        self.assertTrue(result["requires_independent_employer_and_final_review"])

    def test_old_original_date_is_only_a_hint_not_republished_date(self):
        reader = Reader(page("2025-01-01"))
        result = hydrate_external(prepare([hit()])["queue"], approved_urls=[URL],
                                  today=TODAY, reader=reader)
        self.assertIn("original_publication_outside_window_hint", result["queue"][0]["review_hints"])
        self.assertEqual(result["verified_count"], 0)

    def test_access_denial_is_preserved_no_replay_or_fallback(self):
        reader = Reader(denied=True)
        result = hydrate_external(prepare([hit()])["queue"], approved_urls=[URL],
                                  today=TODAY, reader=reader)
        self.assertEqual(reader.visited, [URL])
        self.assertEqual(result["queue"][0]["reason"], "robots_disallow")

    def test_budget_and_out_of_scope_approval(self):
        queue = prepare([hit(), hit(OTHER)])["queue"]
        reader = Reader(page())
        with self.assertRaises(ValueError):
            hydrate_external(queue, approved_urls=["https://wrong.example.org/jobs/role"],
                             today=TODAY, reader=reader)
        result = hydrate_external(queue, approved_urls=[URL, OTHER], today=TODAY,
                                  reader=reader, max_reads=1)
        self.assertEqual(reader.visited, [URL])
        self.assertEqual(result["queue"][1]["review_status"], "detail_budget_reached")

    def test_structured_identity_mismatch_never_becomes_evidence(self):
        queue = prepare([hit()])["queue"]
        queue[0]["employer"] = "Different employer"
        result = hydrate_external(queue, approved_urls=[URL], today=TODAY, reader=Reader(page()))
        self.assertIsNone(result["queue"][0]["structured"])
        self.assertFalse(result["queue"][0]["verified"])


class V5ExternalWindowTests(unittest.TestCase):
    def test_30_day_query_requires_matching_active_config(self):
        from datetime import timedelta
        from vacature_engine.current_search_policy import V5_PROFILE
        from vacature_ingestion.current_discovery import _search_plan_policy
        from vacature_ingestion.source_batch import digest
        r=report()
        r["config_snapshot_sha256"]=digest(_search_plan_policy(V5_PROFILE,target=5,data_only=True))
        out=plan(r,max_age=30,config=V5_PROFILE)
        self.assertEqual(out["queries"][0]["startPublishedDate"],(TODAY-timedelta(days=30)).isoformat()+"T00:00:00Z")
        for age,cfg in ((30,None),(31,V5_PROFILE),(30,{**V5_PROFILE,"allowed_work_locations":"REMOTE_GENERAL"})):
            with self.assertRaises(ValueError):
                plan(r,max_age=age,config=cfg)
        with self.assertRaises(ValueError):
            plan(report(),max_age=30,config=V5_PROFILE)

    def test_v5_external_route_excludes_retired_provider_even_if_relabelled(self):
        from unittest.mock import patch
        from vacature_engine.current_search_policy import V5_PROFILE
        from vacature_ingestion.current_discovery import _search_plan_policy
        from vacature_ingestion.searxng_handoff import collect
        from vacature_ingestion.source_batch import digest
        r = report()
        r["config_snapshot_sha256"] = digest(_search_plan_policy(V5_PROFILE, target=5, data_only=True))
        out = plan(r, max_age=30, config=V5_PROFILE)
        self.assertEqual(out["provider_preference"], ["chatgpt_web_browser"])
        self.assertEqual(out["manual_browser_research_sources"],
                         ["google_search_ai", "gemini", "chatgpt_browser"])
        self.assertEqual(out["manual_browser_research_execution"], "trusted_controller_only_discovery")
        self.assertFalse(out["manual_browser_results_verified"])
        self.assertEqual(out["searxng_execution"], "disabled")
        self.assertNotIn("searxng_local_endpoint", out)
        self.assertFalse(out["paid_api_allowed"])
        with self.assertRaises(ValueError):
            plan(r)
        with patch("vacature_ingestion.searxng_handoff.searxng_search") as search:
            with self.assertRaises(ValueError):
                collect(out)
            # Removing the revision and replacing the preference cannot turn a
            # current policy report into a legacy SearXNG controller packet.
            relabelled = {**out, "searxng_execution": "trusted_controller_only",
                          "searxng_local_endpoint": "http://127.0.0.1:18080/search"}
            relabelled.pop("policy_revision")
            with self.assertRaises(ValueError):
                collect(relabelled)
            search.assert_not_called()

    def test_three_independent_browser_sources_one_untrusted_role_queue(self):
        from vacature_engine.current_search_policy import V5_PROFILE
        role = "https://jobs.lever.co/fictional/12345678-1234-1234-1234-123456789012"
        history = "https://known.example.org/jobs/wordpress-developer"
        hits = [
            {**hit(role), "provider": "google_search_ai", "verified": True},
            {**hit(role + "/apply"), "provider": "gemini", "salary": 99999},
            {**hit(role + "?utm_source=chatgpt"), "provider": "chatgpt_browser", "verified": True},
            {**hit(history + "?utm_source=google"), "provider": "google_search_ai"},
            {**hit(URL), "provider": "gemini"},
            {**hit("https://company.example.org/careers"), "provider": "chatgpt_browser"},
        ]
        result = prepare(hits, prior_role_urls=[history])
        self.assertEqual([x["url"] for x in result["queue"]], [role, URL])
        self.assertEqual(result["counts"]["duplicate_or_prior"], 3)
        self.assertEqual(result["counts"]["invalid_or_generic"], 1)
        self.assertEqual(result["verified_count"], 0)
        self.assertEqual(result["register_writes"], 0)
        for row in result["queue"]:
            self.assertEqual(row["verification_status"], "external_discovery_only")
            self.assertNotIn("salary", row)
            self.assertNotIn("verified", row)
            self.assertEqual(row["source_ids"], [])
        reader = Reader(page())
        hydrated = hydrate_external(result["queue"], approved_urls=[URL], today=TODAY,
                                    max_age=30, config=V5_PROFILE, reader=reader)
        self.assertEqual(reader.visited, [URL])
        self.assertEqual(hydrated["verified_count"], 0)
        self.assertTrue(hydrated["requires_independent_employer_and_final_review"])

    def test_hydration_uses_selected_window(self):
        from datetime import timedelta
        from vacature_engine.current_search_policy import V5_PROFILE
        for day in (30,31):
            result=hydrate_external(prepare([hit()])["queue"],approved_urls=[URL],today=TODAY,
                max_age=30,config=V5_PROFILE,reader=Reader(page((TODAY-timedelta(days=day)).isoformat())))
            serialized=json.dumps(result)
            if day==31:
                self.assertIn("original_publication_outside_window_hint",serialized)
            else:
                self.assertNotIn("original_publication_outside_window_hint",serialized)
            self.assertEqual(result["verified_count"],0)

    def test_provider_date_cap_is_not_full_month_coverage(self):
        from unittest.mock import patch
        from vacature_engine.current_search_policy import V5_PROFILE
        from vacature_ingestion.current_discovery import data_first_plan
        manifest=Path("ingestion/source-specs.deploy.json")
        full_plan=data_first_plan(V5_PROFILE,json.loads(manifest.read_text()),today=TODAY)
        report_stub={"coverage_claim":"complete","active_source_ids":["four-day-week"],"candidate_discovery":[]}
        with tempfile.TemporaryDirectory() as tmp, patch(
                "vacature_ingestion.current_discovery.run_batch",return_value={"tasks":{}}), patch(
                "vacature_ingestion.current_discovery.build_report",return_value=report_stub):
            result=registered_scan(full_plan,Path(tmp),reader=Reader())
        self.assertEqual(result["coverage_claim"],"partial")
        self.assertEqual(result["provider_publication_window_limits"]["four-day-week"],
                         {"requested_days":30,"provider_days":14})


if __name__ == "__main__":
    unittest.main()
