from datetime import date, timedelta
import math
import unittest

from vacature_engine.simple import VacancyPolicy, eligibility, policy_from_config, score, top_vacancies

TODAY = date(2026, 8, 31)
POLICY = {
    "min_monthly_salary_eur": 3500,
    "max_posting_age_days": 0,
    "max_output_roles": 10,
    "min_output_score": 75,
    "min_core_fit": 40,
    "min_evidence_fit": 10,
    "allowed_listing_languages": "nl,en",
    "target_role_families": "wordpress_ecosystem,web_design_development,ai_workflow_automation",
}


def vacancy(**overrides):
    data = {
        "title": "WordPress Web Developer",
        "url": "https://example.com/job",
        "posted_date": "2026-08-20",
        "fully_remote": True,
        "geography_compatible": True,
        "wordpress_related": True,
        "ai_workflow_related": False,
        "web_design_related": False,
        "central_hard_mismatch": False,
        "listing_language": "en",
        "application_language": "en",
        "required_languages": [],
        "salary_monthly_eur": 4500,
        "core_fit": 50,
        "evidence_fit": 18,
        "workstyle_fit": 10,
    }
    data.update(overrides)
    return data


class RemoteFirstPolicyTests(unittest.TestCase):
    def test_policy_zero_age_means_unlimited(self):
        gate = eligibility(vacancy(posted_date="2025-01-01"), today=TODAY, policy=POLICY)
        self.assertTrue(gate["pass"])
        self.assertNotIn("older_than_max_age", gate["reasons"])

    def test_remote_general_rejects_contractor_and_intern_even_with_hours_labels(self):
        from vacature_engine.simple import VacancyPolicy
        remote_general = VacancyPolicy(
            min_monthly_salary_eur=0, max_posting_age_days=28, max_output_roles=5,
            min_output_score=0, min_core_fit=0, min_evidence_fit=0,
            allowed_listing_languages=frozenset({"en", "nl"}),
            target_role_families=frozenset({"wordpress_ecosystem"}),
            high_income_required=False, revised_review_policy=True, remote_general=True,
        )
        base = vacancy(posted_date="2026-08-20")
        for employment, expected in (
            (["FULL_TIME"], True),
            (["PART_TIME"], True),
            (["FULL_TIME", "CONTRACTOR"], False),
            (["PART_TIME", "INTERN"], False),
            (["PERMANENT", "EMPLOYEE"], True),
            (["CONTRACTOR"], False),
        ):
            with self.subTest(employment=employment):
                gate = eligibility({**base, "employment_type": employment},
                                   today=TODAY, policy=remote_general)
                self.assertEqual("non_regular_employment" in gate["reasons"], not expected, gate)

    def test_positive_age_limit_still_works(self):
        limited = {**POLICY, "max_posting_age_days": 30}
        item = vacancy(posted_date=(TODAY - timedelta(days=31)).isoformat())
        self.assertFalse(eligibility(item, today=TODAY, policy=limited)["pass"])

    def test_remote_remains_hard_gate(self):
        for item in [vacancy(fully_remote=False), vacancy(fully_remote=None)]:
            with self.subTest(item=item):
                self.assertIn("not_remote", eligibility(item, today=TODAY, policy=POLICY)["reasons"])

    def test_geography_compatibility_remains_hard_gate(self):
        gate = eligibility(vacancy(geography_compatible=False), today=TODAY, policy=POLICY)
        self.assertFalse(gate["pass"])
        self.assertIn("country_restriction", gate["reasons"])

    def test_target_role_family_remains_required(self):
        gate = eligibility(
            vacancy(wordpress_related=False, ai_workflow_related=False),
            today=TODAY,
            policy=POLICY,
        )
        self.assertFalse(gate["pass"])
        self.assertIn("not_target_role_family", gate["reasons"])

    def test_ai_workflow_family_is_allowed(self):
        gate = eligibility(
            vacancy(
                title="AI Workflow Automation Specialist",
                wordpress_related=False,
                ai_workflow_related=True,
            ),
            today=TODAY,
            policy=POLICY,
        )
        self.assertTrue(gate["pass"])

    def test_web_design_development_family_is_allowed(self):
        gate = eligibility(
            vacancy(
                title="Web Designer / Frontend Developer",
                wordpress_related=False,
                ai_workflow_related=False,
                web_design_related=True,
            ),
            today=TODAY,
            policy=POLICY,
        )
        self.assertTrue(gate["pass"])

    def test_explicit_web_design_family_is_allowed(self):
        gate = eligibility(
            vacancy(
                title="UX Web Designer",
                wordpress_related=False,
                ai_workflow_related=False,
                role_families=["web_design_development"],
            ),
            today=TODAY,
            policy=POLICY,
        )
        self.assertTrue(gate["pass"])

    def test_generic_product_design_without_web_materiality_is_rejected(self):
        gate = eligibility(
            vacancy(
                title="Product Designer",
                wordpress_related=False,
                ai_workflow_related=False,
                web_design_related=False,
            ),
            today=TODAY,
            policy=POLICY,
        )
        self.assertFalse(gate["pass"])
        self.assertIn("not_target_role_family", gate["reasons"])

    def test_generic_ai_role_without_workflow_materiality_is_rejected(self):
        gate = eligibility(
            vacancy(
                title="Machine Learning Engineer",
                wordpress_related=False,
                ai_workflow_related=False,
            ),
            today=TODAY,
            policy=POLICY,
        )
        self.assertFalse(gate["pass"])
        self.assertIn("not_target_role_family", gate["reasons"])

    def test_explicit_normalized_ai_role_family_is_allowed(self):
        gate = eligibility(
            vacancy(
                title="Generative AI Integration Specialist",
                wordpress_related=False,
                ai_workflow_related=False,
                role_families=["ai_workflow_automation"],
            ),
            today=TODAY,
            policy=POLICY,
        )
        self.assertTrue(gate["pass"])

    def test_legacy_policy_remains_wordpress_only(self):
        legacy_policy = {key: value for key, value in POLICY.items() if key != "target_role_families"}
        ai_gate = eligibility(
            vacancy(
                title="AI Workflow Automation Specialist",
                wordpress_related=False,
                ai_workflow_related=True,
            ),
            today=TODAY,
            policy=legacy_policy,
        )
        self.assertFalse(ai_gate["pass"])
        self.assertIn("not_wordpress_related", ai_gate["reasons"])
        self.assertTrue(eligibility(vacancy(), today=TODAY, policy=legacy_policy)["pass"])

    def test_broader_wordpress_title_is_allowed(self):
        self.assertTrue(eligibility(vacancy(title="Ecommerce Web Developer"), today=TODAY, policy=POLICY)["pass"])

    def test_salary_below_preference_is_warning_not_rejection(self):
        gate = eligibility(vacancy(salary_monthly_eur=2500), today=TODAY, policy=POLICY)
        self.assertTrue(gate["pass"])
        self.assertIn("salary_below_preference", gate["warnings"])

    def test_revised_salary_floor_and_strong_fit_exception(self):
        revised = VacancyPolicy(
            min_monthly_salary_eur=0, max_posting_age_days=28, max_output_roles=5,
            min_output_score=0, min_core_fit=0, min_evidence_fit=0,
            allowed_listing_languages=frozenset({"nl", "en"}),
            target_role_families=frozenset({"wordpress_ecosystem"}),
            revised_review_policy=True,
        )
        strong = vacancy(core_fit=40, evidence_fit=18, workstyle_fit=10)

        self.assertEqual([], top_vacancies(
            [vacancy(salary_monthly_eur=2499, core_fit=50, evidence_fit=25)],
            today=TODAY, policy=revised,
        ))
        self.assertEqual([], top_vacancies(
            [vacancy(salary_monthly_eur=2500, core_fit=25, evidence_fit=10)],
            today=TODAY, policy=revised,
        ))
        self.assertEqual(1, len(top_vacancies(
            [{**strong, "salary_monthly_eur": 2500}],
            today=TODAY, policy=revised,
        )))
        self.assertEqual(1, len(top_vacancies(
            [vacancy(salary_monthly_eur=3000, core_fit=25, evidence_fit=10)],
            today=TODAY, policy=revised,
        )))

    def test_revised_salary_range_uses_guaranteed_minimum(self):
        from vacature_engine.simple import VacancyPolicy
        revised = VacancyPolicy(
            min_monthly_salary_eur=0, max_posting_age_days=28, max_output_roles=5,
            min_output_score=0, min_core_fit=0, min_evidence_fit=0,
            allowed_listing_languages=frozenset({"nl", "en"}),
            target_role_families=frozenset({"wordpress_ecosystem"}),
            revised_review_policy=True,
        )
        candidate = vacancy(salary_monthly_eur=None, salary_min_monthly_eur=2500, salary_max_monthly_eur=4000)
        self.assertEqual(1, len(top_vacancies([candidate], today=TODAY, policy=revised)))
        max_only = vacancy(salary_monthly_eur=None, salary_max_monthly_eur=4000)
        ranked = top_vacancies([max_only], today=TODAY, policy=revised)
        self.assertEqual(1, len(ranked))
        self.assertFalse(ranked[0]["salary_known"])
        self.assertIn("SALARY_UNKNOWN", ranked[0]["warnings"])

    def test_current_config_conditional_salary_requires_strong_fit_and_mandatory_proof(self):
        conditional = VacancyPolicy(
            min_monthly_salary_eur=3000, max_posting_age_days=14, max_output_roles=5,
            min_output_score=0, min_core_fit=0, min_evidence_fit=0,
            allowed_listing_languages=frozenset({"nl", "en"}),
            target_role_families=frozenset({"wordpress_ecosystem"}),
            conditional_salary_exception=True,
            revised_review_policy=True,
        )
        strong = vacancy(core_fit=40, evidence_fit=18, workstyle_fit=15,
                         mandatory_requirements_verified=True)
        self.assertEqual([], top_vacancies(
            [vacancy(salary_monthly_eur=2499, core_fit=50, evidence_fit=25,
                     mandatory_requirements_verified=True)],
            today=TODAY, policy=conditional,
        ))
        self.assertEqual([], top_vacancies(
            [{**strong, "salary_monthly_eur": 2500,
              "mandatory_requirements_verified": False}],
            today=TODAY, policy=conditional,
        ))
        self.assertEqual([], top_vacancies(
            [{**strong, "salary_monthly_eur": 2500, "core_fit": 25}],
            today=TODAY, policy=conditional,
        ))
        accepted = top_vacancies(
            [{**strong, "salary_monthly_eur": 2500}],
            today=TODAY, policy=conditional,
        )
        self.assertEqual(1, len(accepted))
        self.assertTrue(accepted[0]["mandatory_requirements_verified"])
        self.assertEqual(1, len(top_vacancies(
            [vacancy(salary_monthly_eur=3000, core_fit=25, evidence_fit=10)],
            today=TODAY, policy=conditional,
        )))

    def test_current_config_salary_qualification_activates_only_on_exact_match(self):
        from vacature_engine.current_search_policy import CONDITIONAL_SALARY_QUALIFICATION
        config = {
            "policy_version": "andrew-2026-12-19-v2",
            "vacancy_policy_revision": "andrew-2026-12-19-v2",
            "max_posting_age_days": "28", "min_monthly_salary_eur": "0",
            "max_output_roles": "5", "min_output_score": "0",
            "min_core_fit": "0", "min_evidence_fit": "0",
            "allowed_listing_languages": "nl,en",
            "target_role_families": "wordpress_ecosystem",
            "vacancy_allowed_employer_regions": "world_bank_high_income",
            "vacancy_income_classification_id": "world_bank_fy2027",
            "allowed_work_locations": "NL",
            "vacancy_require_verified_salary_for_final": "TRUE",
            "vacancy_browser_fallback_if_under_target": "TRUE",
            "vacancy_salary_qualification": CONDITIONAL_SALARY_QUALIFICATION,
        }
        policy = policy_from_config(config)
        self.assertTrue(policy.conditional_salary_exception)
        self.assertTrue(policy.revised_review_policy)
        self.assertTrue(policy.conditional_salary_exception)
        v3 = {
            **config,
            "policy_version": "andrew-2026-12-20-v3",
            "vacancy_policy_revision": "andrew-2026-12-20-v3",
            "vacancy_allowed_employer_regions": "rich_america_canada_europe",
            "allowed_work_locations": "REMOTE_GENERAL",
            "vacancy_salary_qualification":
                "evidence_based_low_wage_exclusion; SALARY_UNKNOWN_separate; "
                "no_undocumented_numeric_floor",
        }
        v3_policy = policy_from_config(v3)
        self.assertTrue(v3_policy.revised_review_policy)
        self.assertFalse(v3_policy.conditional_salary_exception)
        for altered_config in (
            {**config, "vacancy_salary_qualification": "near match"},
            {**config, "min_monthly_salary_eur": "3000"},
            {**config, "vacancy_policy_revision": "unknown"},
        ):
            with self.assertRaisesRegex(ValueError, "Current salary qualification"):
                policy_from_config(altered_config)

    def test_unknown_salary_is_warning_not_rejection(self):
        gate = eligibility(vacancy(salary_monthly_eur=None), today=TODAY, policy=POLICY)
        self.assertTrue(gate["pass"])
        self.assertIn("salary_unknown", gate["warnings"])

    def test_invalid_salary_remains_fail_closed(self):
        for salary in [math.nan, math.inf, -math.inf, True, "4500", object()]:
            with self.subTest(salary=salary):
                gate = eligibility(vacancy(salary_monthly_eur=salary), today=TODAY, policy=POLICY)
                self.assertFalse(gate["pass"])
                self.assertIn("salary_invalid", gate["reasons"])

    def test_missing_date_is_warning_not_rejection(self):
        gate = eligibility(vacancy(posted_date=None), today=TODAY, policy=POLICY)
        self.assertTrue(gate["pass"])
        self.assertIn("date_missing", gate["warnings"])

    def test_missing_date_cannot_reach_final_output_at_maximum_fit(self):
        item = vacancy(posted_date=None, core_fit=50, evidence_fit=25, workstyle_fit=15)
        self.assertEqual([], top_vacancies([item], today=TODAY, policy=POLICY))

    def test_malformed_and_future_dates_rejected(self):
        malformed = eligibility(vacancy(posted_date="2026-08-20Z"), today=TODAY, policy=POLICY)
        future = eligibility(vacancy(posted_date="2026-09-01"), today=TODAY, policy=POLICY)
        self.assertIn("date_invalid", malformed["reasons"])
        self.assertIn("future_date", future["reasons"])

    def test_invalid_datetime_suffix_does_not_enter_final_ranking(self):
        invalid = ["2026-08-31Tgarbage", "2026-08-31T99:99:99", "2026-08-31T", "2026-08-31 12:99", "2026-08-31T12:00:00Zgarbage", "2026-08-31T25:12:34", "2026-08-31T12:60:00", "2026-08-31T12:15:60", "2026-08-31T12:34:56+99:00", "2026-08-31T12:34:56+02:99", "2026-08-31T12:34:56+00:00junk", "2026-08-31T2026-08-31", "2026-08-31 midnight"]
        for posted in invalid:
            with self.subTest(posted=posted):
                row = vacancy(posted_date=posted, core_fit=50, evidence_fit=25, workstyle_fit=15)
                gate = eligibility(row, today=TODAY, policy=POLICY)
                self.assertIn("date_invalid", gate["reasons"])
                self.assertEqual([], top_vacancies([row], today=TODAY, policy=POLICY))
        for posted in ["2026-08-31", "2026-08-31T00:00:00Z", "2026-08-31 12:34:56+02:00", "2026-08-31T12:00:00.500+02:00"]:
            with self.subTest(valid=posted):
                self.assertTrue(eligibility(vacancy(posted_date=posted), today=TODAY, policy=POLICY)["pass"])

    def test_missing_date_gets_low_recency_not_fresh_bonus(self):
        missing = vacancy(title="Missing date", posted_date=None)
        fresh = vacancy(title="Fresh", posted_date=TODAY.isoformat())
        ranked = top_vacancies([missing, fresh], today=TODAY, policy=POLICY)
        self.assertEqual("Fresh", ranked[0]["title"])

    def test_score_anchors_unchanged(self):
        item = vacancy(core_fit=40, evidence_fit=10, workstyle_fit=15)
        self.assertEqual(75, score(item, age_days=0))
        with self.assertRaises(ValueError):
            score(vacancy(core_fit=45), age_days=0)

    def test_output_threshold_boundaries_pass(self):
        item = vacancy(
            core_fit=40,
            evidence_fit=10,
            workstyle_fit=15,
            posted_date=TODAY.isoformat(),
        )
        ranked = top_vacancies([item], today=TODAY, policy=POLICY)
        self.assertEqual(1, len(ranked))
        self.assertEqual(75, ranked[0]["score"])

    def test_known_salary_precedes_unknown_salary(self):
        known = vacancy(
            title="Known",
            url="https://example.com/known",
            salary_monthly_eur=4000,
            core_fit=40,
            evidence_fit=10,
            workstyle_fit=15,
            posted_date=TODAY.isoformat(),
        )
        unknown = vacancy(
            title="Unknown",
            url="https://example.com/unknown",
            salary_monthly_eur=None,
            core_fit=50,
            evidence_fit=25,
            workstyle_fit=15,
            posted_date=TODAY.isoformat(),
        )
        ranked = top_vacancies([unknown, known], today=TODAY, policy=POLICY)
        self.assertEqual(["Known", "Unknown"], [row["title"] for row in ranked])

    def test_output_thresholds_remain(self):
        weak_core = vacancy(core_fit=25, evidence_fit=25, workstyle_fit=15)
        weak_evidence = vacancy(core_fit=50, evidence_fit=0, workstyle_fit=15)
        self.assertEqual([], top_vacancies([weak_core, weak_evidence], today=TODAY, policy=POLICY))

    def test_simple_five_contract_caps_real_results_at_five(self):
        simple_five_policy = {**POLICY, "max_output_roles": 5}
        candidates = [
            vacancy(
                title=f"WordPress Developer {index}",
                url=f"https://example.com/job-{index}",
                posted_date=TODAY.isoformat(),
            )
            for index in range(7)
        ]
        ranked = top_vacancies(candidates, today=TODAY, policy=simple_five_policy)
        self.assertEqual(5, len(ranked))

    def test_simple_five_contract_never_invents_filler(self):
        simple_five_policy = {**POLICY, "max_output_roles": 5}
        candidates = [
            vacancy(
                title=f"WordPress Developer {index}",
                url=f"https://example.com/job-{index}",
                posted_date=TODAY.isoformat(),
            )
            for index in range(3)
        ]
        ranked = top_vacancies(candidates, today=TODAY, policy=simple_five_policy)
        self.assertEqual(3, len(ranked))
        self.assertEqual(
            {"WordPress Developer 0", "WordPress Developer 1", "WordPress Developer 2"},
            {row["title"] for row in ranked},
        )

    def test_policy_validation(self):
        parsed = policy_from_config({key: str(value) for key, value in POLICY.items()})
        self.assertEqual(0, parsed.max_posting_age_days)
        self.assertEqual(frozenset({"nl", "en"}), parsed.allowed_listing_languages)
        self.assertEqual(
            frozenset({"wordpress_ecosystem", "web_design_development", "ai_workflow_automation"}),
            parsed.target_role_families,
        )

    def test_unknown_target_role_family_fails_closed(self):
        invalid = {**POLICY, "target_role_families": "wordpress_ecosystem,generic_ai"}
        with self.assertRaises(ValueError):
            policy_from_config(invalid)


if __name__ == "__main__":
    unittest.main()