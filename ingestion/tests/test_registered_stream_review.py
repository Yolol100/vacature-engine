"""Synthetic integration tests; no live sources, credentials or user data."""
import tempfile
import threading
import unittest

from vacature_ingestion.current_discovery import registered_plan, registered_scan, registered_scan_with_review
from vacature_ingestion.source_batch import StopScan

URL = "https://company.example.org/careers/wordpress-developer"
OTHER = "https://other.example.org/jobs/wordpress-developer"

def plan():
    rows = [{"source_id": "fixture-" + str(i), "source_name": "Fixture",
             "source_type": "employer_direct", "base_url": f"https://site{i}.example.org/careers",
             "access_mode": "official_careers", "status": "active"} for i in range(3)]
    config = {"policy_version": "current-high-income",
              "vacancy_allowed_employer_regions": "world_bank_high_income",
              "vacancy_income_classification_id": "world_bank_fy2027",
              "allowed_work_locations": "NL", "vacancy_require_verified_salary_for_final": "TRUE",
              "vacancy_browser_fallback_if_under_target": "TRUE",
              "vacancy_external_browser_fallback_min_verified": "5",
              "max_output_roles": "5", "max_posting_age_days": "14",
              "min_monthly_salary_eur": "3000", "target_role_families": "wordpress_ecosystem",
              "allowed_listing_languages": "en,nl",
              "vacancy_search_mode": "exhaustive_all_active_sources",
              "vacancy_search_stop_when_target_verified": "FALSE"}
    return registered_plan(rows, [], config)

class Reader:
    def __init__(self, review_started=None):
        self.calls = []
        self.review_started = review_started
        self.second_started = threading.Event()

    def get(self, url):
        self.calls.append(url)
        n = len(self.calls)
        if n == 2:
            if self.review_started is not None and not self.review_started.wait(5):
                raise AssertionError("Review did not start before next discovery batch")
            self.second_started.set()
        if n == 3:
            raise StopScan("robots_disallow")
        links = [(URL, "WordPress Developer")]
        if n == 2:
            links.append((OTHER, "WordPress Developer"))
        raw = "".join(f'<a href="{u}">{t}</a>' for u, t in links).encode()
        return {"status": 200, "content_type": "text/html"}, raw

class RegisteredStreamingTests(unittest.TestCase):
    def test_overlap_and_final_report_parity(self):
        p = plan()
        start = threading.Event()
        reader = Reader(start)
        visited = []
        def review(candidate):
            visited.append(candidate["url"])
            if candidate["url"] == URL:
                start.set()
                if not reader.second_started.wait(5):
                    raise AssertionError("Discovery waited for review")
            candidate["source_ids"].clear()
            return {"verified": True}  # deliberately untrusted, never promoted
        with tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as new:
            baseline = registered_scan(p, old, batches=5, batch_size=1, reader=Reader())
            result, review_log = registered_scan_with_review(
                p, new, review_candidate=review, prior_role_urls=[], batches=5,
                batch_size=1, reader=reader)
        self.assertEqual(len(reader.calls), 3)
        self.assertEqual(result["source_counts"], baseline["source_counts"])
        self.assertEqual(result["candidate_discovery"], baseline["candidate_discovery"])
        self.assertEqual(result["active_source_ids"], baseline["active_source_ids"])
        self.assertEqual(result["controller_recovery_counts"],
                         baseline["controller_recovery_counts"])
        self.assertEqual(
            {s["source_id"]: s["controller_recovery"] for s in result["sources"]},
            {s["source_id"]: s["controller_recovery"] for s in baseline["sources"]})
        self.assertTrue(all(not s["controller_recovery"]["automatic_fetch"]
                            for s in result["sources"]))
        self.assertEqual(sum(result["controller_recovery_counts"].values()), 3)
        self.assertEqual(result["verified_count"], 0)
        self.assertEqual(result["shortlist"], [])
        self.assertEqual(review_log["verified_count"], 0)
        self.assertCountEqual(visited, [URL, OTHER])
        self.assertTrue(all(x["status"] == "review_returned" for x in review_log["outcomes"]))
        self.assertIn("blocked", result["source_counts"])

    def test_history_and_review_error_do_not_stop_discovery(self):
        reader = Reader()
        def review(candidate):
            raise RuntimeError("synthetic failure")
        with tempfile.TemporaryDirectory() as td:
            result, log = registered_scan_with_review(
                plan(), td, review_candidate=review, prior_role_urls=[URL],
                batches=5, batch_size=1, reader=reader)
        self.assertEqual(len(reader.calls), 3)
        self.assertEqual(log["skipped"]["history"], 1)
        self.assertEqual(log["outcomes"], [{"url": OTHER, "status": "review_error",
                                           "error_type": "RuntimeError"}])
        self.assertEqual(result["verified_count"], 0)

    def test_queue_cap_keeps_all_discovery(self):
        with tempfile.TemporaryDirectory() as td:
            report, log = registered_scan_with_review(
                plan(), td, review_candidate=lambda candidate: None,
                prior_role_urls=[], max_review_candidates=1,
                batches=5, batch_size=1, reader=Reader())
        self.assertEqual(len(report["candidate_discovery"]), 2)
        self.assertEqual(log["skipped"]["deferred"], 1)
        self.assertEqual(len(log["outcomes"]), 1)
        self.assertEqual(report["verified_count"], 0)

if __name__ == "__main__":
    unittest.main()
