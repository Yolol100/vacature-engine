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

from vacature_engine.current_search_policy import assessment_fields
from vacature_engine.simple import eligibility, top_vacancies


class StrictV2SalaryAndRankingTests(unittest.TestCase):
    employer = "https://company.example.com"
    role = employer + "/jobs/wordpress-developer"
    market_quote = "Applicants may work from the Netherlands."

    def assess(self, quote, *, official_text=None, structured_salary=None, **changes):
        pay = {"guaranteed_base_pay": True, "amount_is_actual_contract": True,
               "source_url": self.role, "lower_bound_amount": 3000, "currency": "EUR",
               "period": "month", "eur_per_currency_unit": 1}
        proof = {"employer_country_code": "NL", "hiring_market": "nl", "employer_region_verified": True,
                 "hiring_market_verified": True, "low_wage_targeted_offshore": False,
                 "geography_evidence_urls": [self.employer, self.role],
                 "contracting_employer_evidence": "Legal employer statement reviewed.",
                 "offshore_review": "No low wage targeting in employer listing.",
                 "hiring_market_quote": self.market_quote, "salary_quote": quote, "salary_evidence": pay}
        structured = structured_salary if structured_salary is not None else {"base_salary_present": True,
            "base_salary_value": 3000, "base_salary_currency": "EUR", "base_salary_unit": "MONTH"}
        return assessment_fields(proof, visible=self.market_quote + " " + (official_text or quote),
                                 employer_url=self.employer, role_url=self.role, today=TODAY, floor=3000,
                                 structured=structured, **changes)

    def row(self, pay):
        return {"title": "WordPress developer", "canonical_url": self.role, "posted_date": "2026-12-20",
                "fully_remote": True, "geography_compatible": True, "role_families": ["wordpress_ecosystem"],
                "listing_language": "en", "application_language": "en", "required_languages": [],
                "core_fit": 50, "evidence_fit": 25, "workstyle_fit": 15, **pay}

    def test_only_explicit_gross_amount_from_official_quote_passes(self):
        for invalid in ("EUR 3000 netto per maand", "EUR 3000 base pay per month",
                        "EUR 3000 gross or net per month", "EUR 3000 not gross per month"):
            with self.subTest(invalid=invalid):
                fields, reasons = self.assess(invalid, require_gross_salary=True)
                self.assertFalse(fields)
                self.assertIn("verified_gross_salary_basis_required", reasons)
        for valid in ("EUR 3000 gross base pay per month", "EUR 3000 bruto per maand"):
            with self.subTest(valid=valid):
                fields, reasons = self.assess(valid, require_gross_salary=True)
                self.assertFalse(reasons)
                self.assertEqual(fields["salary_evidence"]["gross_salary_quote"], valid)
                self.assertTrue(eligibility(self.row(fields), today=TODAY, policy=STRICT)["pass"])
                del fields["salary_evidence"]["gross_salary_quote"]
                self.assertIn("verified_gross_salary_basis_required",
                              eligibility(self.row(fields), today=TODAY, policy=STRICT)["reasons"])

    def test_strict_gross_quote_binds_amount_currency_period_and_whole_clause(self):
        cases = [
            ("€2.900 bruto per maand. Andere vergoeding €3.000 per maand.", None),
            ("€3.000 bruto per maand, niet gegarandeerd.", None),
            ("€3.000 bruto per maand", "€3.000 bruto per maand, niet gegarandeerd."),
            ("€3.000 bruto per maand.", "€3.000 bruto per maand. Dit bedrag is niet gegarandeerd."),
            ("€2.900 bruto per maand.", None),
            ("USD 3000 gross per month.", None),
            ("EUR 3000 gross per year.", None),
            ("€3.000 bruto per maand.", "€3.000 bruto per maand. €2.900 bruto per maand."),
        ]
        for quote, visible in cases:
            with self.subTest(quote=quote, visible=visible):
                fields, reasons = self.assess(quote, official_text=visible, require_gross_salary=True)
                self.assertFalse(fields)
                self.assertIn("verified_gross_salary_basis_required", reasons)

    def test_strict_gross_range_uses_exact_official_lower_bound(self):
        quote = "Gegarandeerd bruto basissalaris voor dit contract: €3.000–€3.500 per maand."
        structured = {"base_salary_present": True, "base_salary_min_value": 3000,
                      "base_salary_max_value": 3500, "base_salary_currency": "EUR", "base_salary_unit": "MONTH"}
        fields, reasons = self.assess(quote, structured_salary=structured, require_gross_salary=True)
        self.assertFalse(reasons)
        self.assertEqual(fields["salary_floor_monthly_eur"], 3000)
        self.assertTrue(eligibility(self.row(fields), today=TODAY, policy=STRICT)["pass"])
        fields["salary_evidence"]["gross_salary_quote"] = "€2.900–€3.500 bruto per maand."
        self.assertIn("verified_gross_salary_basis_required",
                      eligibility(self.row(fields), today=TODAY, policy=STRICT)["reasons"])
        fields, reasons = self.assess(quote, structured_salary={**structured, "base_salary_max_value": 3400},
                                      require_gross_salary=True)
        self.assertFalse(fields)
        self.assertIn("verified_gross_salary_basis_required", reasons)

    def test_strict_rank_excludes_history_marketplace_low_wage_and_duplicates(self):
        fields, reasons = self.assess("EUR 3000 gross base pay per month", require_gross_salary=True)
        self.assertFalse(reasons)
        vacancy = self.row(fields)
        examples = (
            ({"already_applied": True}, "already_applied"),
            ({"canonical_url": "https://www.upwork.com/jobs/wordpress-developer_"}, "freelance_marketplace"),
            ({"clearly_too_low_wage": True}, "clearly_too_low_wage"),
            ({"low_wage_targeted_offshore": True}, "low_wage_country_targeted"),
        )
        for extra, reason in examples:
            with self.subTest(reason=reason):
                self.assertIn(reason, eligibility({**vacancy, **extra}, today=TODAY, policy=STRICT)["reasons"])
        duplicate = {**vacancy, "canonical_url": self.role + "?utm_source=example"}
        distinct = {**vacancy, "canonical_url": self.role + "-2"}
        self.assertEqual(len(top_vacancies([vacancy, duplicate, distinct], today=TODAY, policy=STRICT)), 2)
