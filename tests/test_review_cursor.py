import unittest
from datetime import date
from unittest.mock import patch

from scripts.one_pass_vacancies import evaluate_observations, run_once, RegisterPreflightError
from test_one_pass_vacancies import ROOT, observation, tables
from vacature_engine.simple import policy_from_config


class ReviewCursorTests(unittest.TestCase):
    def setUp(self):
        self.tables = tables()
        self.tables["Config"] += [
            {"key": "vacancy_search_mode", "value": "exhaustive_all_active_sources"},
            {"key": "vacancy_exhaustive_official_page_budget", "value": "2"},
        ]
        self.tables["Bronnen"].append({
            "source_id": "company-probe", "status": "active", "priority": "high",
            "source_type": "employer_direct", "base_url": "https://example.org/careers",
        })
        self.config = {x["key"]: x["value"] for x in self.tables["Config"]}
        self.rows = [
            observation(f"https://example.org/careers/jobs/wordpress-{i}",
                        title=f"WordPress Developer {i}", employer=f"Studio {i}",
                        source_type="employer_direct", source_id="company-probe")
            for i in range(5)
        ]

    def evaluate(self, cursor, rows=None, today=date(2026, 10, 20)):
        return evaluate_observations(
            self.rows if rows is None else rows, self.tables, self.config,
            policy_from_config(self.config), today=today, assessments={},
            page_cache={}, review_cursor=cursor,
        )

    @patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
           return_value={"status": "unverified", "attempted": True, "job_http_status": 200})
    def test_resume_distinct_candidates_and_stays_within_budget(self, probe):
        cursor = "start"
        urls = set()
        for offset, size in ((0, 2), (2, 2), (4, 1)):
            report = self.evaluate(cursor, rows=list(reversed(self.rows)) if offset else self.rows)
            window = report["review_window"]
            self.assertEqual(window["before_window"], offset)
            self.assertEqual(window["in_window"], size)
            self.assertEqual(window["after_window"], 5 - offset - size)
            self.assertEqual(report["official_pages_checked"], size)
            self.assertFalse(report["final_recommendations"])
            new = {row["official_role_candidate_url"] for row in report["review_candidates"]}
            self.assertEqual(len(new), size)
            self.assertFalse(new & urls)
            urls.update(new)
            cursor = window["next_cursor"]
        self.assertIsNone(cursor)
        self.assertEqual(probe.call_count, 5)

    @patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
           return_value={"status": "unverified", "attempted": True})
    def test_changed_queue_and_new_day_fail_before_checks(self, probe):
        cursor = self.evaluate("start")["review_window"]["next_cursor"]
        probe.reset_mock()
        with self.assertRaises(RegisterPreflightError):
            self.evaluate(cursor, rows=self.rows[1:])
        with self.assertRaises(RegisterPreflightError):
            self.evaluate(cursor, today=date(2026, 10, 21))
        probe.assert_not_called()

    @patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link")
    def test_malformed_cursor_never_checks(self, probe):
        with self.assertRaises(ValueError):
            self.evaluate("v1:invalid:2")
        probe.assert_not_called()

    def test_check_mode_rejects_cursor_before_discovery(self):
        self.tables["Config"].append({
            "key": "vacancy_search_stop_when_target_verified", "value": "FALSE",
        })
        with self.assertRaisesRegex(ValueError, "exhaustive discovery"):
            run_once(self.tables, ROOT, "check", review_cursor="start")

    @patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
           return_value={"status": "unverified", "attempted": True})
    @patch("scripts.one_pass_vacancies.plan_free_source_batches", return_value=[])
    @patch("scripts.one_pass_vacancies.google_free_gate", return_value="disabled")
    def test_run_once_passes_cursor_to_real_evaluator(self, _google, _batches, probe):
        self.tables["Config"].append({
            "key": "vacancy_search_stop_when_target_verified", "value": "FALSE",
        })
        with patch("scripts.one_pass_vacancies.scan_unadapted_public_job_links",
                   return_value=([], self.rows)):
            first = run_once(self.tables, ROOT, "page-1", today=date(2026, 10, 20),
                             review_cursor="start")
            second = run_once(self.tables, ROOT, "page-1", today=date(2026, 10, 20),
                              review_cursor=first["review_window"]["next_cursor"])
        self.assertEqual(first["review_window"]["in_window"], 2)
        self.assertEqual(second["review_window"]["before_window"], 2)
        self.assertEqual(second["review_window"]["after_window"], 1)
        self.assertEqual(probe.call_count, 4)

    @patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
           return_value={"status": "unverified", "attempted": True, "job_http_status": 200})
    @patch("scripts.one_pass_vacancies.plan_free_source_batches", return_value=[])
    def test_batch_processing_reuses_one_discovery_and_respects_live_limit(self, _batches, probe):
        self.tables["Config"].append({
            "key": "vacancy_search_stop_when_target_verified", "value": "FALSE",
        })
        for item in self.tables["Config"]:
            if item["key"] == "vacancy_exhaustive_official_page_budget":
                item["value"] = "5"
        sixth = observation("https://example.org/careers/jobs/wordpress-6",
                            title="WordPress Developer 6", employer="Studio 6",
                            source_type="employer_direct", source_id="company-probe")
        with patch("scripts.one_pass_vacancies.scan_unadapted_public_job_links",
                   return_value=([], self.rows + [sixth])) as discover:
            report = run_once(self.tables, ROOT, "page-1", today=date(2026, 10, 20),
                              review_batch_size=2)
        discover.assert_called_once()
        self.assertEqual(report["review_window"]["batch_sizes"], [2, 2, 1])
        self.assertEqual(report["review_window"]["after_window"], 1)
        self.assertIsNotNone(report["review_window"]["next_cursor"])
        self.assertEqual(probe.call_count, 5)
        self.assertEqual(len({call.args[0]["canonical_url"] for call in probe.call_args_list}), 5)
        self.assertFalse(report["final_recommendations"])

    @patch("scripts.one_pass_vacancies.scan_unadapted_public_job_links")
    def test_invalid_batch_size_is_rejected_before_discovery(self, discover):
        self.tables["Config"].append({
            "key": "vacancy_search_stop_when_target_verified", "value": "FALSE",
        })
        for size in (0, 21, True):
            with self.assertRaisesRegex(ValueError, "between 1 and 20"):
                run_once(self.tables, ROOT, "page-1", review_batch_size=size)
        discover.assert_not_called()
