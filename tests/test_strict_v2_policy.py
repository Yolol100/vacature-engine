"""Compatibility coverage for the approved strict V2 vacancy profile."""

import json
from datetime import date
from pathlib import Path
import unittest

from vacature_engine.current_search_policy import (
    CONDITIONAL_SALARY_QUALIFICATION,
    SUPPORTED_V3_SALARY_QUALIFICATION,
    current_role_errors,
)
from vacature_engine.simple import policy_from_config
from vacature_ingestion.current_discovery import data_first_plan


TODAY = date(2026, 12, 21)
V2 = "andrew-2026-12-19-v2"
V3 = "andrew-2026-12-20-v3"
STRICT = {
    "policy_version": V2,
    "vacancy_policy_revision": V2,
    "max_posting_age_days": "14",
    "min_monthly_salary_eur": "3000",
    "max_output_roles": "5",
    "min_output_score": "0",
    "min_core_fit": "40",
    "min_evidence_fit": "10",
    "allowed_listing_languages": "nl,en",
    "target_role_families": "wordpress_ecosystem",
    "vacancy_allowed_employer_regions": "world_bank_high_income",
    "vacancy_income_classification_id": "world_bank_fy2027",
    "allowed_work_locations": "NL",
    "vacancy_require_verified_salary_for_final": "TRUE",
    "vacancy_browser_fallback_if_under_target": "TRUE",
    "vacancy_external_browser_fallback_min_verified": "5",
    "vacancy_search_mode": "api_ats_feed_first",
    "vacancy_search_stop_when_target_verified": "FALSE",
    "vacancy_salary_qualification": CONDITIONAL_SALARY_QUALIFICATION,
}


def plan(config):
    manifest = Path("ingestion/source-specs.deploy.json")
    specs = json.loads(manifest.read_text(encoding="utf-8"))
    connector_config = {k: v for k, v in config.items() if k not in {
        "vacancy_salary_qualification", "min_output_score", "min_core_fit", "min_evidence_fit",
    }}
    return data_first_plan(connector_config, specs, bindings=[], today=TODAY)


class StrictV2PolicyTests(unittest.TestCase):
    def test_strict_v2_applies_to_planner_and_review(self):
        policy = policy_from_config(STRICT)
        self.assertFalse(policy.conditional_salary_exception)
        self.assertFalse(policy.revised_review_policy)
        self.assertIn(
            "verified_actual_monthly_salary_required",
            current_role_errors({}, TODAY, policy.min_monthly_salary_eur, revised=policy.revised_review_policy),
        )
        first = plan(STRICT)
        self.assertEqual(first["current_search_policy"], {"target": 5, "max_age": 14, "salary_floor_eur": 3000})
        self.assertTrue(first["sources"])
        self.assertTrue(all(task["kind"] != "html" for task in first["tasks"]))
        self.assertEqual(first["plan_sha256"], plan(STRICT)["plan_sha256"])

    def test_weakened_or_non_nl_profile_fails_closed(self):
        for key, value in (("max_posting_age_days", "15"), ("min_monthly_salary_eur", "2999"),
                           ("allowed_work_locations", "REMOTE_GENERAL"),
                           ("vacancy_require_verified_salary_for_final", "FALSE")):
            for entry in (policy_from_config, plan):
                with self.subTest(key=key, entry=entry.__name__):
                    with self.assertRaises(ValueError):
                        entry({**STRICT, key: value})

    def test_legacy_v2_and_v3_keep_existing_distinct_semantics(self):
        legacy = {**STRICT, "max_posting_age_days": "28", "min_monthly_salary_eur": "0"}
        self.assertTrue(policy_from_config(legacy).conditional_salary_exception)
        self.assertEqual(plan(legacy)["current_search_policy"]["max_age"], 28)
        v3 = {**legacy, "policy_version": V3, "vacancy_policy_revision": V3,
              "allowed_work_locations": "REMOTE_GENERAL",
              "vacancy_allowed_employer_regions": "rich_america_canada_europe",
              "vacancy_salary_qualification": SUPPORTED_V3_SALARY_QUALIFICATION}
        self.assertTrue(policy_from_config(v3).remote_general)
        self.assertFalse(policy_from_config(v3).conditional_salary_exception)
        self.assertEqual(plan(v3)["current_search_policy"]["salary_floor_eur"], 0)
