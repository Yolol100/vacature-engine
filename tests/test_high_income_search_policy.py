"""Synthetic current-policy regression fixtures, no live provider calls."""
import copy
import itertools
import unittest
from datetime import timedelta

from vacature_engine.current_search_policy import (
    CONDITIONAL_SALARY_QUALIFICATION, HIGH_INCOME_COUNTRY_CODES,
    external_browser_handoff, salary_monthly,
)
from vacature_engine.simple import policy_from_config
from vacature_ingestion.final_review import assessment_context
from scripts.deep_search_handoff import audit_deep_coverage
from test_verified_ranking_flow import fixture, evaluate, TODAY, URL


def config_set(t, key, value):
    for row in t["Config"]:
        if row["key"] == key:
            row["value"] = value
            return
    t["Config"].append({"key": key, "value": value})


def strict_fixture():
    t, row, page, assessment = fixture()
    for k, v in {
        "vacancy_allowed_employer_regions": "world_bank_high_income",
        "vacancy_income_classification_id": "world_bank_fy2027",
        "allowed_work_locations": "NL",
        "target_role_families": "wordpress_ecosystem",
        "vacancy_require_verified_salary_for_final": "TRUE",
        "vacancy_browser_fallback_if_under_target": "TRUE",
        "policy_version": "andrew-2026-12-19-v2",
        "vacancy_policy_revision": "andrew-2026-12-19-v2",
        "vacancy_salary_qualification": CONDITIONAL_SALARY_QUALIFICATION,
        "min_monthly_salary_eur": "0",
        "max_posting_age_days": "28", "max_output_roles": "5",
    }.items():
        config_set(t, k, v)
    employer_url = assessment["employer_verification"]["employer_url"]
    quote = "Guaranteed actual contract base pay CAD 60000 per year."
    page["visible_text"] += " " + quote
    page["structured"].update({
        "base_salary_present": True, "base_salary_currency": "CAD",
        "base_salary_unit": "YEAR", "base_salary_min_value": 60000,
        "base_salary_max_value": 80000, "base_salary_value": None,
    })
    assessment["search_policy_evidence"] = {
        "employer_country_code": "CA", "hiring_market": "nl",
        "employer_region_verified": True, "hiring_market_verified": True,
        "low_wage_targeted_offshore": False, "geography_evidence_urls": [employer_url, URL],
        "contracting_employer_evidence": "Synthetic Canadian legal employer.",
        "hiring_market_quote": "Work from the Netherlands.",
        "offshore_review": "Synthetic direct employer; NL contract explicitly permitted.",
        "salary_quote": quote,
        "salary_evidence": {
            "guaranteed_base_pay": True, "amount_is_actual_contract": True,
            "source_url": URL, "lower_bound_amount": 60000, "currency": "CAD",
            "period": "year", "eur_per_currency_unit": 0.65,
            "fx_checked_on": TODAY.isoformat(), "fx_source_url": "https://fx.example.org/rates",
        },
    }
    return t, row, page, assessment


def run(t, row, page, assessment):
    cfg = {r["key"]: r["value"] for r in t["Config"]}
    assessment.update(assessment_context(row, page, cfg, t["CandidateEvidence"]))
    return evaluate(t, row, page, assessment)


class HighIncomePolicyTests(unittest.TestCase):
    def test_classification_includes_high_income_excludes_lower_income(self):
        self.assertTrue({"CA", "US", "AU", "NZ", "NL", "JP", "SG", "KR"}.issubset(HIGH_INCOME_COUNTRY_CODES))
        self.assertFalse({"PH", "TH", "VN", "IN"} & HIGH_INCOME_COUNTRY_CODES)

    def test_verified_cad_role_flows_through_existing_ranking(self):
        result = run(*strict_fixture())
        self.assertEqual(len(result["final_recommendations"]), 1)
        role = result["final_recommendations"][0]
        self.assertEqual(role["employer_country_code"], "CA")
        self.assertEqual(role["salary_floor_monthly_eur"], 3250)

    def test_exact_official_structured_original_date_without_redundant_visible_quote(self):
        # Existing fully eligible synthetic high-income role. The date is
        # taken from its exact, already matched first-party JobPosting.
        t, row, page, a = strict_fixture()
        page["visible_text"] = page["visible_text"].replace("Originally posted on 2026-10-19.", "")
        a["facts"]["original_publication"] = {
            "value": "2026-10-19", "source": "official_jobposting_datePosted",
            "visible_date_review": "consistent_or_not_displayed",
        }
        result = run(t, row, page, a)
        self.assertEqual(len(result["final_recommendations"]), 1, result["review_candidates"])
        self.assertEqual(result["final_recommendations"][0]["salary_floor_monthly_eur"], 3250)

    def test_structured_date_proof_preserves_all_negative_gates(self):
        cases = ("missing_review", "wrong_source", "fabricated_quote", "mismatch",
                 "unknown_date", "malformed_date", "old_date", "future_date",
                 "not_exact_role", "wrong_http_status", "not_jobposting",
                 "visible_conflict", "ambiguous_visible_date", "unknown_salary",
                 "wrong_geo", "mandatory_unknown", "changed_page")
        for case in cases:
            with self.subTest(case=case):
                t, row, page, a = strict_fixture()
                page["visible_text"] = page["visible_text"].replace(
                    "Originally posted on 2026-10-19.", "")
                fact = {"value": "2026-10-19", "source": "official_jobposting_datePosted",
                        "visible_date_review": "consistent_or_not_displayed"}
                a["facts"]["original_publication"] = fact
                if case == "missing_review": fact.pop("visible_date_review")
                if case == "wrong_source": fact["source"] = "feed_updated_at"
                if case == "fabricated_quote": fact["quote"] = "Invented publication statement"
                if case == "mismatch": fact["value"] = "2026-10-18"
                if case == "unknown_date": page["structured"]["date_posted_valid"] = False
                if case in ("malformed_date", "old_date", "future_date"):
                    value = {"malformed_date": "2026-99-99", "old_date": "2026-09-01",
                             "future_date": "2026-10-21"}[case]
                    page["structured"]["date_posted"] = fact["value"] = value
                if case == "not_exact_role": page["status"] = "no_unique_matching_first_party_jobposting"
                if case == "wrong_http_status": page["job_http_status"] = 404
                if case == "not_jobposting": page["structured"]["is_job_posting"] = False
                if case == "visible_conflict":
                    page["visible_text"] += " Originally posted on 2026-09-01."
                if case == "ambiguous_visible_date":
                    page["visible_text"] += " Posted on October 19, 2026."
                if case == "unknown_salary":
                    a["search_policy_evidence"].pop("salary_evidence")
                if case == "wrong_geo":
                    a["search_policy_evidence"]["hiring_market"] = "usa_only"
                if case == "mandatory_unknown":
                    a["requirements"][0].update(outcome="unknown", candidate_evidence=[])
                if case == "changed_page":
                    cfg = {r["key"]: r["value"] for r in t["Config"]}
                    a.update(assessment_context(row, page, cfg, t["CandidateEvidence"]))
                    page["visible_text"] += " Changed after review."
                    result = evaluate(t, row, page, a)
                else:
                    result = run(t, row, page, a)
                self.assertEqual(result["final_recommendations"], [], case)

    def test_geo_and_offshore_cannot_be_relaxed(self):
        for key, value in (
            ("employer_country_code", "PH"), ("employer_country_code", "VN"),
            ("employer_country_code", "TH"), ("employer_country_code", None),
            ("hiring_market", "usa_only"), ("low_wage_targeted_offshore", True),
            ("hiring_market_verified", False), ("geography_evidence_urls", []),
        ):
            with self.subTest(key=key, value=value):
                t, row, page, a = strict_fixture()
                a["search_policy_evidence"][key] = value
                self.assertEqual(run(t, row, page, a)["final_recommendations"], [])

    def test_missing_new_assessment_blocks_current_mode(self):
        t, row, page, a = strict_fixture()
        del a["search_policy_evidence"]
        self.assertEqual(run(t, row, page, a)["final_recommendations"], [])

    def test_invalid_or_insufficient_salary_never_passes(self):
        for key, value in (
            ("lower_bound_amount", 80000), ("eur_per_currency_unit", 0.4),
            ("fx_checked_on", (TODAY - timedelta(days=8)).isoformat()),
            ("guaranteed_base_pay", False), ("amount_is_actual_contract", False),
            ("currency", "USD"), ("period", "hour"),
            ("source_url", "https://other.example.org/job"),
        ):
            with self.subTest(key=key, value=value):
                t, row, page, a = strict_fixture()
                a["search_policy_evidence"]["salary_evidence"][key] = value
                self.assertEqual(run(t, row, page, a)["final_recommendations"], [])

    def test_hourly_requires_actual_guaranteed_hours(self):
        _, _, _, a = strict_fixture()
        e = a["search_policy_evidence"]["salary_evidence"]
        e.update(currency="EUR", eur_per_currency_unit=1, period="hour", lower_bound_amount=60)
        self.assertIsNone(salary_monthly(e, TODAY))
        e["guaranteed_hours_per_week"] = 20
        self.assertEqual(float(salary_monthly(e, TODAY)), 5200.0)
        e["guaranteed_hours_per_week"] = 200
        self.assertIsNone(salary_monthly(e, TODAY))

    def test_policy_config_drift_fails_closed(self):
        for key, val in (("vacancy_income_classification_id", "future"),
                         ("min_monthly_salary_eur", "2999"),
                         ("max_posting_age_days", "15"),
                         ("vacancy_browser_fallback_if_under_target", "FALSE"),
                         ("allowed_work_locations", "US"),
                         ("target_role_families", "ai_workflow_automation"),
                         ("target_role_families", "wordpress_ecosystem,web_design_development"),
                         ("allowed_listing_languages", "en,de")):
            t, _, _, _ = strict_fixture()
            config_set(t, key, val)
            with self.subTest(key=key), self.assertRaises(ValueError):
                policy_from_config({r["key"]: r["value"] for r in t["Config"]})

    def test_current_policy_cross_product_of_240_prelabelled_synthetic_cases(self):
        # Independent hand-written pass/fail labels for each scenario dimension.
        # Synthetic gate regression, not empirical precision/recall or live evidence.
        geo = (
            ({"employer_country_code": "CA"}, True),
            ({"employer_country_code": "PH"}, False),
            ({"hiring_market": "usa_only"}, False),
            ({"hiring_market_verified": False}, False),
            ({"low_wage_targeted_offshore": True}, False),
        )
        salary = (
            ({"eur_per_currency_unit": 0.65}, True),
            ({"eur_per_currency_unit": 0.6}, True),  # exactly EUR 3000/month
            ({"eur_per_currency_unit": 0.5998}, True),  # strong-fit exception under the live Config rule
            ({"eur_per_currency_unit": 0.4998}, False),  # below the €2,500 hard floor
            ({"guaranteed_base_pay": False}, False),
            ({"amount_is_actual_contract": False}, False),
        )
        requirements = (
            ("complete", True),
            ("incomplete", False),
            ("unknown_mandatory", False),
            ("invented_quote", False),
        )
        ownership = (("verified", True), ("unknown", False))
        base = strict_fixture()
        count = 0
        for (g, g_ok), (s, s_ok), (req, r_ok), (owner, o_ok) in itertools.product(
                geo, salary, requirements, ownership):
            count += 1
            with self.subTest(geo=g, salary=s, requirement=req, ownership=owner):
                t, row, page, a = copy.deepcopy(base)
                proof = a["search_policy_evidence"]
                proof.update(g)
                proof["salary_evidence"].update(s)
                a["employer_verification"]["status"] = owner
                if req == "incomplete":
                    a["requirements_complete"] = False
                elif req == "unknown_mandatory":
                    a["requirements"][0].update(outcome="unknown", candidate_evidence=[])
                elif req == "invented_quote":
                    a["requirements"][0]["quote"] = "A requirement absent from the official page."
                expected = g_ok and s_ok and r_ok and o_ok
                result = run(t, row, page, a)
                self.assertEqual(len(result["final_recommendations"]), int(expected))
        self.assertEqual(count, 200)

    def test_external_fallback_counts_unique_roles_and_never_claims_run(self):
        row = {"canonical_url": URL}
        result = external_browser_handoff([row] * 5, 5, all_active_attempted=True)
        self.assertTrue(result["external_browser_required"])
        self.assertEqual(result["registered_verified_count"], 1)
        self.assertEqual(result["status"], "required_not_run")
        result = external_browser_handoff(
            [{"canonical_url": "https://jobs.example.org/role/" + str(i)} for i in range(5)],
            5, all_active_attempted=False)
        self.assertFalse(result["external_browser_required"])
        self.assertTrue(result["registered_pagination_and_external_evidence_required"])

    def test_current_deep_handoff_no_google_and_no_fake_completion(self):
        sources = [{"source_id": "one", "status": "active", "base_url": "https://jobs.example.org/roles"}]
        out = audit_deep_coverage(sources, [], verified_count=0, current_policy=True)
        self.assertFalse(out["google_search_required"])
        self.assertTrue(out["browser_fallback_required"])
        self.assertEqual(out["coverage_claim"], "partial")
        with self.assertRaises(ValueError):
            audit_deep_coverage(sources, [], verified_count=0,
                                current_policy=True, google_attempted=True)


if __name__ == "__main__":
    unittest.main()
