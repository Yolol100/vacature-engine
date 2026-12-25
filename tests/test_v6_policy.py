"""V6 no age/salary gate; strict first-party, NL and employee proof remains."""
from datetime import date
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from vacature_engine.current_search_policy import V6_POLICY_REVISION, V6_SALARY_QUALIFICATION
from vacature_engine.simple import eligibility, top_vacancies, policy_from_config
from vacature_ingestion.current_discovery import data_first_plan, external_query_plan
from vacature_ingestion.review_worklist import requirements
from deployment.novacloud.plan_v6_candidate import preflight
from test_strict_v2_policy import STRICT
from test_v4_policy import V4
from test_high_income_search_policy import config_set
from test_direct_employer_review import direct_fixture, run, TODAY
from vacature_ingestion.final_review import assessment_context

V6 = {**STRICT, "policy_version": V6_POLICY_REVISION,
      "vacancy_policy_revision": V6_POLICY_REVISION,
      "vacancy_salary_qualification": V6_SALARY_QUALIFICATION,
      "max_posting_age_days": "0", "min_monthly_salary_eur": "0",
      "vacancy_allowed_employer_regions": "europe_high_income_americas",
      "vacancy_require_verified_salary_for_final": "FALSE"}
ROW = {"title": "WordPress developer", "canonical_url": "https://example.com/jobs/wp",
       "posted_date": None, "fully_remote": True, "role_open": True,
       "geography_compatible": True, "employment_type": "FULL_TIME",
       "wordpress_related": True, "listing_language": "de", "application_language": "en",
       "required_languages": ["en"], "employer_country_code": "AL",
       "hiring_market": "worldwide_including_nl", "hiring_market_verified": True,
       "employer_region_verified": True, "low_wage_targeted_offshore": False,
       "geography_evidence_urls": ["https://example.com/jobs/wp"],
       "core_fit": 50, "evidence_fit": 25, "workstyle_fit": 15}

def plan(cfg):
    manifest = json.loads(Path("ingestion/source-specs.deploy.json").read_text())
    return data_first_plan(cfg, manifest, bindings=[], today=date(2026, 12, 25))

class V6Tests(unittest.TestCase):
    def test_exact_profile_and_bounded_same_host_source_optimization(self):
        p = policy_from_config(V6)
        self.assertTrue(p.v6)
        self.assertFalse(p.remote_general)
        first, old = plan(V6), plan(V4)
        self.assertEqual(first["current_search_policy"], {"target": 5, "max_age": 0, "salary_floor_eur": 0})
        self.assertEqual(first["policy_revision"], V6_POLICY_REVISION)
        self.assertEqual(first["plan_sha256"], plan(V6)["plan_sha256"])
        self.assertEqual(len(first["tasks"]),len(old["tasks"])+2)
        self.assertEqual(len(first["sources"]),len(old["sources"]))
        self.assertEqual(len([t for t in first["tasks"] if t["kind"]=="fourdayweek" and "posted_after" not in t["params"]]),5)
        self.assertTrue(all("posted_after" in t["params"] for t in old["tasks"] if t["kind"]=="fourdayweek"))
        self.assertEqual({urlsplit(t["base_url"]).hostname for t in first["tasks"]},
                         {urlsplit(t["base_url"]).hostname for t in old["tasks"]})

    def test_offline_egress_preflight_requires_exact_active_pin_and_preserves_hosts(self):
        old = plan(V4)
        hosts = {urlsplit(t["base_url"]).hostname: ["192.0.2.1"] for t in old["tasks"]}
        egress = {"schema": "novacloud-vacancy-egress-v1", "engine_commit": "a"*40,
                  "plan_sha256": old["plan_sha256"], "hosts": hosts}
        specs = json.loads(Path("ingestion/source-specs.deploy.json").read_text())
        snapshot = {"schema": "connector-data-first-v1", "config": V4, "bindings": []}
        kwargs = dict(today=date(2026,12,25), installed_commit="a"*40, candidate_commit="b"*40)
        # Original V4->V6 migration required unchanged routes. Do not
        # silently reuse that authorization for this separate source expansion.
        with self.assertRaisesRegex(ValueError, "candidate_changes_existing_discovery_routes"):
            preflight(snapshot, egress, specs, **kwargs)
        for bad in ({**egress, "plan_sha256": "0"*64}, {**egress, "hosts": {}},
                    {**egress, "engine_commit": "0"*40}):
            with self.assertRaises(ValueError):
                preflight(snapshot, bad, specs, **kwargs)

    def test_drift_rejected(self):
        for key, value in (("policy_version", "v5"), ("vacancy_policy_revision", "v5"),
                           ("max_posting_age_days", "28"), ("min_monthly_salary_eur", "1"),
                           ("max_output_roles", "6"), ("allowed_work_locations", "REMOTE_GENERAL"),
                           ("vacancy_require_verified_salary_for_final", "TRUE"),
                           ("vacancy_salary_qualification", "anything"),
                           ("vacancy_allowed_employer_regions", "world_bank_high_income")):
            for load in (policy_from_config, plan):
                with self.subTest(key=key, load=load):
                    with self.assertRaises(ValueError):
                        load({**V6, key: value})

    def test_age_pay_information_not_gate_or_rank(self):
        candidates = [{**ROW, "canonical_url": "https://example.com/jobs/" + str(i), **delta}
                      for i, delta in enumerate(({}, {"posted_date": "2022-01-01", "salary_monthly_eur": 100},
                                                 {"posted_date": "2026-12-24", "salary_monthly_eur": 8000}))]
        ranked = top_vacancies(candidates + candidates, today=date(2026, 12, 25), policy=V6)
        self.assertEqual(len(ranked), 3)
        self.assertEqual({r["score"] for r in ranked}, {100.0})
        self.assertTrue(any(r["age_days"] is None for r in ranked))
        self.assertTrue(all(eligibility(r, today=date(2026, 12, 25), policy=V6)["pass"] for r in candidates))

    def test_hard_boundaries_unchanged(self):
        for delta in ({"role_open": False}, {"fully_remote": False}, {"geography_compatible": False},
                      {"hiring_market": "us_only"}, {"hiring_market_verified": False},
                      {"employer_country_code": "BR"}, {"employer_country_code": "IN"},
                      {"employer_region_verified": False}, {"low_wage_targeted_offshore": True},
                      {"employment_type": "CONTRACTOR"}, {"employment_type": ["FULL_TIME", "CONTRACTOR"]},
                      {"application_language": "es"}, {"required_languages": ["es"]},
                      {"wordpress_related": False}, {"already_applied": True},
                      {"canonical_url": "https://upwork.com/jobs/wordpress-developer"}):
            with self.subTest(delta=delta):
                self.assertFalse(eligibility({**ROW, **delta}, today=date(2026, 12, 25), policy=V6)["pass"])

    def test_existing_external_plan_no_age_filter_or_duplicate_stage(self):
        report = {"run_id": "synthetic", "registry_snapshot_sha256": "a" * 64,
                  "config_snapshot_sha256": "b" * 64, "policy_revision": V6_POLICY_REVISION,
                  "active_source_ids": ["a"], "sources": [{"source_id": "a",
                  "status": "checked_content", "pagination_complete": True, "listing_pages_checked": 1,
                  "listing_urls_checked": ["https://example.org/jobs"],
                  "content_evidence": "Synthetic full listing."}]}
        kwargs = dict(reviewed_role_urls=[], registered_phase_closed=True, documented_gaps={},
                      today=date(2026, 12, 25), max_age=0)
        result = external_query_plan(report, **kwargs)
        self.assertEqual(result["provider_preference"], ["searxng", "chatgpt_web_browser"])
        self.assertTrue(result["queries"])
        self.assertTrue(all("startPublishedDate" not in x and "endPublishedDate" not in x for x in result["queries"]))
        with self.assertRaises(ValueError):
            external_query_plan({**report, "policy_revision": "legacy"}, **kwargs)

    def test_review_worklist_no_age_or_salary_rejection(self):
        obs = {"status": "official_content_retrieved", "visible_text": "Date posted: 2023-01-01",
               "structured": {"is_job_posting": True, "date_posted_valid": True, "date_posted": "2023-01-01"},
               "identity_matched": True, "visible_text_cap_reached": False}
        result = requirements(obs, date(2026, 12, 25), 0, 0, policy_revision=V6_POLICY_REVISION)
        self.assertFalse(result["verified"])
        self.assertEqual(result["state"], "evidence_incomplete")
        self.assertNotIn("original_publication_date", result["missing"])
        self.assertNotIn("guaranteed_actual_salary_and_hours", result["missing"])
        with self.assertRaises(ValueError):
            requirements(obs, date(2026, 12, 25), 0, 0)

    def direct(self, **kwargs):
        t, row, page, assessment = direct_fixture(without_schema=True, **kwargs)
        for key, value in V6.items():
            config_set(t, key, value)
        cfg = {r["key"]: r["value"] for r in t["Config"]}
        assessment.update(assessment_context(row, page, cfg, t["CandidateEvidence"]))
        return run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: assessment})

    def test_full_first_party_pipeline_old_low_salary(self):
        result = self.direct(days=180, salary=15000, extra_text="Employment type: full-time employee")
        ranked = result["final_recommendations"]
        self.assertEqual(len(ranked), 1, result["review_candidates"])
        self.assertEqual(ranked[0]["official_salary_quote"], "Guaranteed actual contract base pay CAD 15000 per year.")

    def test_full_first_party_pipeline_undated(self):
        result = self.direct(replace_text=("Originally posted on 2026-10-19.", "Publication date not specified."),
                             extra_text="Employment type: full-time employee")
        ranked = result["final_recommendations"]
        self.assertEqual(len(ranked), 1, result["review_candidates"])
        self.assertIsNone(ranked[0]["posted_date"])

    def test_full_first_party_pipeline_no_salary(self):
        result = self.direct(replace_text=("Guaranteed actual contract base pay CAD 60000 per year.", "Details available on request."),
                             extra_text="Employment type: full-time employee")
        ranked = result["final_recommendations"]
        self.assertEqual(len(ranked), 1, result["review_candidates"])
        self.assertEqual(ranked[0]["salary_status"], "SALARY_UNKNOWN")

    def test_full_first_party_pipeline_closed_and_contractor(self):
        for extra in ("Employment type: contractor", "Employment type: full-time employee. Applications are closed."):
            self.assertEqual(self.direct(extra_text=extra)["final_recommendations"], [])


if __name__ == "__main__":
    unittest.main()
