"""Offline regression cases for current WordPress review hints.

These are invented, non-private scenarios, not independent empirical job labels.
"""
import unittest

from scripts.one_pass_vacancies import _role_hints
from vacature_engine.simple import VacancyPolicy
from vacature_ingestion.source_batch import candidate


CURRENT = VacancyPolicy(3000, 14, 5, 75, 40, 10, frozenset({"nl", "en"}),
                        high_income_required=True)
LEGACY = VacancyPolicy(3000, 14, 5, 75, 40, 10, frozenset({"nl", "en"}))


class CurrentWordPressScopeTests(unittest.TestCase):
    def test_generic_titles_with_material_duties_on_both_official_source_types(self):
        cases = (
            ("Web Engineer", "Maintain WordPress sites and custom themes."),
            ("Generalist Engineer", "Build and maintain WooCommerce infrastructure."),
            ("Support Wizard", "Troubleshoot problems in WordPress plugins."),
            ("Developer (Remote)", "Implement integrations for our WordPress platform."),
            ("QA Automation", "Test Elementor products and report regressions."),
            ("Front-End Team Lead", "Review code for WordPress themes."),
            ("Web Developer", "Required Qualifications\nDemonstrated experience using CMS (CMS)\nand web technologies such as WordPress."),
            ("PHP Developer", "Nice to have:\n- Docker\nResponsibilities:\n- Develop WooCommerce plugins."),
            ("ACF Developer", ""),
        )
        for source_type in ("ats", "employer_direct"):
            for title, description in cases:
                with self.subTest(source_type=source_type, title=title):
                    self.assertEqual(_role_hints({"title": title, "description": description,
                                                 "source_type": source_type}, CURRENT),
                                     ["wordpress_ecosystem"])

    def test_optional_and_incidental_words_are_not_domain_evidence(self):
        cases = (
            ("Frontend Developer", "Desirable skills\n- WordPress development\nResponsibilities:\n- Build React apps."),
            ("Software Engineer", "Experience with WordPress is a plus. Build payment APIs."),
            ("Software Engineer", "Our customers include WordPress and several other platforms."),
            ("Security Engineer", "Our company uses WordPress."),
            ("Account Executive, WordPress VIP", "Sell software and negotiate contracts."),
            ("WordPress and Shopify Developer", "Maintain both stores."),
            ("ACFT Developer", "No domain work is stated."),
        )
        for source_type in ("ats", "employer_direct"):
            for title, description in cases:
                with self.subTest(source_type=source_type, title=title):
                    self.assertEqual(_role_hints({"title": title, "description": description,
                                                 "source_type": source_type}, CURRENT), [])

    def test_board_description_is_not_official_body_authority(self):
        row = {"title": "Developer", "description": "Maintain WordPress sites",
               "source_type": "job_board"}
        self.assertEqual(_role_hints(row, CURRENT), [])

    def test_legacy_generic_direct_route_remains_unchanged(self):
        row = {"title": "Web Engineer", "description": "Maintain WordPress sites",
               "source_type": "employer_direct"}
        self.assertEqual(_role_hints(row, LEGACY), [])
        self.assertEqual(_role_hints(row, CURRENT), ["wordpress_ecosystem"])

    def test_registered_qa_and_technical_leads_remain_discovery_only(self):
        task = {"kind": "html", "source_ids": ["fixture"],
                "base_url": "https://fixture.example.org/careers"}
        for i, title in enumerate(("QA Automation", "Front-End Team Lead")):
            with self.subTest(title=title):
                record = {"id": str(i), "title": title,
                          "description": "Test WordPress plugins and Gutenberg blocks.",
                          "url": f"https://fixture.example.org/jobs/{i}"}
                result = candidate(record, task)
                self.assertIsNotNone(result)
                self.assertEqual(result["verification_status"], "discovery_only")
                record["description"] = "Develop unrelated database tools."
                self.assertIsNone(candidate(record, task))


if __name__ == "__main__":
    unittest.main()
