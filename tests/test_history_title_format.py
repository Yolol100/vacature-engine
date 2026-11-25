"""Synthetic no-URL application history controls, no real mailbox data."""
import unittest
from datetime import date

from scripts.one_pass_vacancies import _previous_index, screen_review_candidates
from test_one_pass_vacancies import CONFIG, observation, tables
from vacature_engine.simple import policy_from_config


class HistoryTitleFormatTests(unittest.TestCase):
    def setUp(self):
        self.tables = tables()
        self.tables["Vacatures"] = [{
            "vacancy_id": "synthetic-1", "status": "submitted",
            "employer": "Sample Web Studio", "title": "Webmaster (WordPress / Elementor)",
            "canonical_url": "", "official_url": "",
        }]
        self.tables["Applications"] = [
            {"vacancy_id": "synthetic-1", "status": "submitted", "application_url": ""},
            {"vacancy_id": "synthetic-1", "status": "submitted", "application_url": ""},
        ]
        self.tables["JobSnapshots"] = []

    def screen(self, title, employer="Sample Web Studio"):
        return screen_review_candidates([
            observation("https://jobs.ashbyhq.com/sample/role-new", title=title,
                        employer=employer, source_instance="ashby:sample",
                        source_job_id="role-new", source_metadata={"provider": "ashby"}),
        ], self.tables, policy_from_config(CONFIG), today=date(2026, 10, 20))

    def test_duplicate_outbound_records_keep_one_exact_weak_title_key(self):
        _, weak = _previous_index(self.tables)
        self.assertEqual(1, len(weak))
        candidates, counts = self.screen("Webmaster (WordPress / Elementor)")
        self.assertEqual([], candidates)
        self.assertEqual(1, counts["possible_prior_match"])
        self.assertEqual(0, counts["previously_registered"])

    def test_typography_cannot_evade_the_weak_hold(self):
        candidates, counts = self.screen("webmaster ( WordPress/Elementor )",
                                         employer="Sample\u00a0Web   Studio")
        self.assertEqual([], candidates)
        self.assertEqual(1, counts["possible_prior_match"])

    def test_meaningful_retitle_needs_strong_identity(self):
        candidates, counts = self.screen("WordPress Developer")
        self.assertEqual(1, len(candidates))
        self.assertEqual(0, counts["possible_prior_match"])
        self.tables["JobSnapshots"].append({
            "vacancy_id": "synthetic-1",
            "canonical_url": "https://jobs.ashbyhq.com/sample/role-new",
        })
        candidates, counts = self.screen("WordPress Developer")
        self.assertEqual([], candidates)
        self.assertEqual(1, counts["previously_registered"])

    def test_distinct_roles_and_employers_are_not_held(self):
        for title, employer in (
            ("WooCommerce Engineer", "Sample Web Studio"),
            ("Webmaster (WordPress / Elementor)", "Sample Design Studio"),
        ):
            with self.subTest(title=title, employer=employer):
                candidates, counts = self.screen(title, employer)
                self.assertEqual(1, len(candidates))
                self.assertEqual(0, counts["possible_prior_match"])
