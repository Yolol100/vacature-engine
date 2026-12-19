"""No-network exact-employer NL/EU eligibility regressions.

A remote-EU location hint never overrides an explicit contradictory
residency/application instruction on the same official role page.
"""
from __future__ import annotations

from datetime import date
import unittest

from vacature_engine.simple import policy_from_config
from vacature_ingestion.final_review import (
    _has_exclusive_non_nl_residency,
    _has_explicit_nl_applicant_exclusion,
    automated_ranking_blockers,
)

TODAY = date(2026, 11, 23)
POLICY = policy_from_config({
    "max_posting_age_days": "7",
    "min_monthly_salary_eur": "3500",
    "max_output_roles": "5", "min_output_score": "75",
    "min_core_fit": "40", "min_evidence_fit": "10",
    "allowed_listing_languages": "nl,en",
    "target_role_families": "wordpress_ecosystem,web_design_development",
})
CANDIDATE = {
    "official_checks": {
        "official_role": "confirmed_current_public_ats",
        "remote": "confirmed", "netherlands": "allowed",
    },
    "technical_requirement_review": {
        "status": "mapped_skills_have_evidence",
        "explicit_technical_requirements": 2,
    },
}
BASE_PAGE = {
    "status": "matching_first_party_jobposting",
    "visible_text": "WordPress Developer. Fully remote from Europe. Applicants from the Netherlands welcome.",
    "structured": {
        "date_posted": "2026-11-22", "date_posted_valid": True,
        "remote_signal": True, "applicant_locations": ["European Union"],
        "expired_by_valid_through": False,
    },
    "apply_http_status": 200, "application_form_detected": True,
    "page_language": "en", "application_language": "en",
}


class OfficialNLAndEURestrictions(unittest.TestCase):
    def test_exclusive_foreign_eu_residency_blocks_broad_eu_tag(self):
        cases = (
            "Applicants must be based in Germany.",
            "Only hiring candidates based in Spain.",
            "Only applicants residing in Poland are eligible.",
            "Candidates must currently reside in France.",
            "Only accepting applicants located in Portugal.",
            "Applicants must be based in the United Kingdom.",
        )
        for instruction in cases:
            with self.subTest(instruction=instruction):
                page = {**BASE_PAGE, "visible_text": instruction}
                self.assertTrue(_has_exclusive_non_nl_residency(page))
                missing = automated_ranking_blockers(
                    CANDIDATE, page, POLICY, TODAY,
                )
                self.assertIn(
                    "exclusive_non_nl_residence_on_official_page", missing,
                )
                # Positive EU structured location is not sufficient for NL.
                self.assertNotIn("netherlands_executable_from_employer", missing)

    def test_explicit_nl_exclusions_block_even_when_eu_schema_is_positive(self):
        for instruction in (
            "No applicants from the Netherlands.",
            "No candidates in Nederland.",
            "We do not accept applicants from the Netherlands.",
            "We don't hire candidates from Nederland.",
            "Not hiring from the Netherlands.",
            "Not available to candidates in the Netherlands.",
            "Remote Europe, except Netherlands.",
            "European Union excluding the Netherlands.",
            "EU excluding NL.",
            "Remote Europe, except NL.",
        ):
            with self.subTest(instruction=instruction):
                page = {**BASE_PAGE, "visible_text": instruction}
                self.assertTrue(_has_explicit_nl_applicant_exclusion(page))
                self.assertIn(
                    "explicit_nl_applicant_exclusion_on_official_page",
                    automated_ranking_blockers(CANDIDATE, page, POLICY, TODAY),
                )

    def test_company_location_and_clients_are_not_residency_exclusions(self):
        for sentence in (
            "Our headquarters are in Germany. Fully remote across the EU.",
            "We serve clients in Spain and Portugal.",
            "Our development team is located in France.",
            "Applicants from Netherlands may work from anywhere in the EU.",
            "WordPress Europe engineer, office in Poland.",
        ):
            with self.subTest(sentence=sentence):
                page = {**BASE_PAGE, "visible_text": sentence}
                self.assertFalse(_has_exclusive_non_nl_residency(page))
                self.assertFalse(_has_explicit_nl_applicant_exclusion(page))
                blockers = automated_ranking_blockers(
                    CANDIDATE, page, POLICY, TODAY,
                )
                self.assertNotIn(
                    "exclusive_non_nl_residence_on_official_page", blockers,
                )
                self.assertNotIn(
                    "explicit_nl_applicant_exclusion_on_official_page", blockers,
                )

    def test_nl_eea_region_hint_and_exception_order(self):
        from vacature_ingestion.official_review import geography_signal
        self.assertEqual(geography_signal("Remote from NL"), "allowed")
        self.assertEqual(geography_signal("Remote EEA"), "allowed")
        self.assertEqual(geography_signal("Remote EU excluding NL"), "restricted")
        self.assertEqual(geography_signal("EEA excluding Netherlands"), "restricted")
        self.assertEqual(geography_signal("Remote Europe"), "allowed")

    def test_discovery_and_unmatched_pages_cannot_be_employer_proof(self):
        page = {**BASE_PAGE,
                "visible_text": "Applicants must be based in Germany",
                "status": "no_unique_matching_first_party_jobposting"}
        blockers = automated_ranking_blockers(CANDIDATE, page, POLICY, TODAY)
        self.assertNotIn("exclusive_non_nl_residence_on_official_page", blockers)
        self.assertIn("matching_visible_first_party_job_page", blockers)


if __name__ == "__main__":
    unittest.main()


class RemoteGeneralV3Tests(unittest.TestCase):
    def test_explicit_foreign_country_restriction_is_recorded_not_rejected(self):
        policy = policy_from_config({
            "vacancy_policy_revision": "andrew-2026-12-20-v3",
            "vacancy_allowed_employer_regions": "rich_america_canada_europe",
            "vacancy_income_classification_id": "world_bank_fy2027",
            "allowed_work_locations": "REMOTE_GENERAL",
            "vacancy_require_verified_salary_for_final": "FALSE",
            "vacancy_browser_fallback_if_under_target": "TRUE",
            "min_monthly_salary_eur": "0", "max_posting_age_days": "28",
            "max_output_roles": "5", "min_output_score": "0",
            "min_core_fit": "0", "min_evidence_fit": "0",
            "allowed_listing_languages": "nl,en",
            "target_role_families": "wordpress_ecosystem",
        })
        page = {**BASE_PAGE,
                "visible_text": "WordPress Developer. Fully remote. Applicants must be based in the United States.",
                "structured": {**BASE_PAGE["structured"], "applicant_locations": ["United States"]}}
        candidate = {**CANDIDATE, "official_checks": {**CANDIDATE["official_checks"], "netherlands": "restricted"}}
        missing = automated_ranking_blockers(candidate, page, policy, TODAY)
        self.assertNotIn("exclusive_non_nl_residence_on_official_page", missing)
        self.assertNotIn("explicit_nl_applicant_exclusion_on_official_page", missing)
        self.assertNotIn("netherlands_executable_from_employer", missing)
        self.assertNotIn("applicant_restriction_data_invalid", missing)

    def test_v3_still_requires_genuinely_fully_remote(self):
        policy = policy_from_config({
            "vacancy_policy_revision": "andrew-2026-12-20-v3",
            "vacancy_allowed_employer_regions": "rich_america_canada_europe",
            "vacancy_income_classification_id": "world_bank_fy2027",
            "allowed_work_locations": "REMOTE_GENERAL",
            "vacancy_require_verified_salary_for_final": "FALSE",
            "vacancy_browser_fallback_if_under_target": "TRUE",
            "min_monthly_salary_eur": "0", "max_posting_age_days": "28",
            "max_output_roles": "5", "min_output_score": "0",
            "min_core_fit": "0", "min_evidence_fit": "0",
            "allowed_listing_languages": "nl,en",
            "target_role_families": "wordpress_ecosystem",
        })
        page = {**BASE_PAGE, "visible_text": "WordPress Developer. Hybrid, 3 days in office.",
                "structured": {**BASE_PAGE["structured"], "remote_signal": False}}
        candidate = {**CANDIDATE, "official_checks": {**CANDIDATE["official_checks"], "remote": "not_confirmed"}}
        self.assertIn("fully_remote_from_first_party", automated_ranking_blockers(candidate, page, policy, TODAY))


class DiscoveryRemoteGeneralV3Tests(unittest.TestCase):
    def test_foreign_country_restriction_is_not_a_discovery_blocker_in_v3(self):
        from vacature_ingestion.official_review import discovery_region_conflict
        row = {"source_type": "discovery", "location": "Remote US only",
               "description": "Applicants must be based in the United States."}
        self.assertIsNone(discovery_region_conflict(row, remote_general=True))
