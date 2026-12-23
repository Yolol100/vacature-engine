"""V4 policy regression tests; older revisions remain covered by existing tests."""
import unittest
from datetime import date
from vacature_engine.simple import policy_from_config, eligibility, top_vacancies
from vacature_engine.current_search_policy import V4_HIGH_INCOME_CODES, V4_SALARY_QUALIFICATION
from test_strict_v2_policy import STRICT, plan

V4 = {**STRICT, "policy_version": "andrew-2026-12-23-v4",
      "vacancy_policy_revision": "andrew-2026-12-23-v4",
      "min_monthly_salary_eur": "2500",
      "allowed_work_locations": "REMOTE_GENERAL",
      "vacancy_allowed_employer_regions": "high_income_europe_americas",
      "vacancy_salary_qualification": V4_SALARY_QUALIFICATION}

class V4Tests(unittest.TestCase):
    def test_exact_profile_and_deterministic_plan(self):
        p = policy_from_config(V4)
        self.assertTrue(p.v4)
        self.assertEqual(p.max_output_roles, 5)
        a = plan(V4)
        self.assertEqual(a["current_search_policy"], {"target": 5, "max_age": 14, "salary_floor_eur": 2500})
        self.assertEqual(a["plan_sha256"], plan(V4)["plan_sha256"])

    def test_no_weakening(self):
        for key, value in (("min_monthly_salary_eur", "0"), ("min_monthly_salary_eur", "2499"),
                           ("max_posting_age_days", "28"), ("max_output_roles", "6"),
                           ("vacancy_require_verified_salary_for_final", "FALSE"),
                           ("vacancy_income_classification_id", "other"),
                           ("vacancy_allowed_employer_regions", "world_bank_high_income")):
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError):
                    policy_from_config({**V4, key: value})

    def test_americas_only_high_income(self):
        self.assertTrue({"US", "CA", "CL", "UY", "PA", "CR"} <= V4_HIGH_INCOME_CODES)
        self.assertFalse({"IN", "PH", "MX", "BR", "AR", "CN"} & V4_HIGH_INCOME_CODES)

    def test_unknown_salary_cannot_count(self):
        row = {"title": "WordPress developer", "canonical_url": "https://example.com/jobs/wp",
               "posted_date": "2026-12-22", "fully_remote": True, "employment_type": "FULL_TIME",
               "wordpress_related": True, "listing_language": "en", "application_language": "en",
               "required_languages": [], "employer_country_code": "US",
               "hiring_market": "worldwide", "hiring_market_verified": True,
               "employer_region_verified": True, "low_wage_targeted_offshore": False,
               "geography_evidence_urls": ["https://example.com/jobs/wp"],
               "core_fit": 50, "evidence_fit": 25, "workstyle_fit": 15}
        result = eligibility(row, today=date(2026, 12, 23), policy=V4)
        self.assertFalse(result["pass"])
        self.assertIn("verified_actual_monthly_salary_required", result["reasons"])
        self.assertEqual(top_vacancies([row], today=date(2026, 12, 23), policy=V4), [])

class V4OfficialReviewTests(unittest.TestCase):
    def test_final_review_carries_verified_gross_salary_under_v4(self):
        import json
        from test_direct_employer_review import direct_fixture, run
        from test_verified_ranking_flow import TODAY
        from vacature_ingestion.final_review import assessment_context

        for country, basis, amount, currency, rate, expected in (
            ("CL", "gross", 2500, "EUR", 1, 1),
            ("CA", "gross", 2500, "EUR", 1, 1),
            ("CA", "gross", 2499.99, "EUR", 1, 0),
            ("CA", "gross", 2500.01, "EUR", 1, 1),
            ("CA", "net", 2500, "EUR", 1, 0),
            ("CA", "", 2500, "EUR", 1, 0),
            ("CA", "gross", "", "EUR", 1, 0),
            ("CA", "gross", 0, "EUR", 1, 0),
            ("CA", "gross", -2500, "EUR", 1, 0),
            # CAD 5000 × 0.499999 = EUR 2499.995: display rounding
            # must never let an amount below the actual floor qualify.
            ("CA", "gross", 5000, "CAD", 0.499999, 0),
            ("CA", "gross", 5000, "CAD", 0.5, 1),
            ("CA", "gross", 5000, "CAD", 0.500001, 1),
            ("CA", "gross", 5000, "CAD", "", 0),
            ("CA", "gross", 5000, "CAD", -0.5, 0),
            ("BR", "gross", 2500, "EUR", 1, 0),
        ):
            with self.subTest(country=country, basis=basis, amount=amount, currency=currency, rate=rate):
                title = "WordPress Developer 1"
                posted = date.fromordinal(TODAY.toordinal() - 1).isoformat()
                markup = {"@type": "JobPosting", "title": title, "hiringOrganization": {"name": "FixtureCo"},
                          "datePosted": posted, "jobLocationType": "TELECOMMUTE",
                          "employmentType": "PERMANENT", "applicantLocationRequirements": {"name": "Netherlands"},
                          "baseSalary": {"currency": currency, "value": {"@type": "QuantitativeValue",
                                                                       "value": amount, "unitText": "MONTH"}}}
                quote = f"{currency} {amount}{' ' + basis if basis else ''} base pay per month."
                t, row, page, a = direct_fixture(
                    markup_override="<script type='application/ld+json'>" + json.dumps(markup) + "</script>",
                    replace_text=("Guaranteed actual contract base pay CAD 60000 per year.", quote),
                )
                self.assertIsNotNone(page)
                cfg = {**{r["key"]: r["value"] for r in t["Config"]}, **V4}
                t["Config"] = [{"key": k, "value": v} for k, v in cfg.items()]
                a["facts"]["applicant_restrictions"] = {
                    "value": ["Netherlands"], "quote": "Work from the Netherlands.",
                }
                proof = a["search_policy_evidence"]
                proof.update(employer_country_code=country, salary_quote=quote, hiring_market="nl",
                             applicant_restriction_review="Official text limits work to the Netherlands.")
                proof["salary_evidence"].update(currency=currency, period="month",
                                                lower_bound_amount=amount, eur_per_currency_unit=rate)
                a.update(assessment_context(row, page, cfg, t["CandidateEvidence"]))
                result = run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
                self.assertEqual(len(result["final_recommendations"]), expected, result["review_candidates"])
