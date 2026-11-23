"""Offline safety regression for unresolved vacancy source recovery."""
from __future__ import annotations

import unittest
from scripts.source_recovery import _public_domain, build_source_recovery_handoff


class RecoveryTests(unittest.TestCase):
    def test_active_sources_are_queued_even_after_successful_adapter_get(self):
        rows = [
            {"source_id": "active-a", "status": "active", "base_url": "https://example.com/jobs"},
            {"source_id": "active-b", "status": "active", "base_url": "https://jobs.example.org"},
            {"source_id": "adapter", "status": "active", "base_url": "https://example.org/jobs"},
            {"source_id": "retired", "status": "retired", "base_url": "https://example.org"},
        ]
        coverage = {"sources": [
            {"source_id": "active-a", "execution": "public_landing_reachable_listing_unverified"},
            {"source_id": "active-b", "execution": "public_landing_probe_failed"},
            {"source_id": "adapter", "execution": "direct_attempt_succeeded"},
            {"source_id": "retired", "execution": "not_attempted"},
        ]}
        attempts = [{"registry_source_ids": ["active-b"], "failure_category": "blocked_or_login_required"}]
        report = build_source_recovery_handoff(rows, coverage, attempts, limit=1)
        self.assertEqual(report["unresolved_active_sources"], 3)
        self.assertEqual(report["first_batch"][0]["source_id"], "active-a")
        self.assertEqual(report["next_source_id"], "active-b")
        self.assertEqual(report["queries_executed"], 0)
        self.assertEqual(report["remaining_after_batch"], 2)
        report = build_source_recovery_handoff(rows, coverage, attempts)
        by_id = {x["source_id"]: x for x in report["first_batch"]}
        self.assertEqual(by_id["active-b"]["recommended_route"],
                         "public_search_only_no_access_bypass")
        self.assertEqual(by_id["adapter"]["recommended_route"],
                         "verify_listing_pagination_and_exact_official_roles")
        self.assertEqual(by_id["active-a"]["status"], "followup_not_executed")

    def test_unsafe_domains_never_enter_suggested_search_queries(self):
        for bad in ("http://127.0.0.1", "file:///etc/passwd",
                    "https://user@host.com", "https://example.local",
                    "https://a.com:444/"):
            self.assertIsNone(_public_domain(bad))
        self.assertEqual(_public_domain("https://example.org/jobs"), "example.org")
        report = build_source_recovery_handoff(
            [{"source_id": "bad", "status": "active", "base_url": "http://localhost/admin"}],
            {"sources": [{"source_id": "bad", "execution": "not_attempted"}]}, [],
        )
        self.assertEqual(report["first_batch"][0]["suggested_public_queries_not_executed"], [])

    def test_no_duplicates_or_bad_limits(self):
        with self.assertRaises(ValueError):
            build_source_recovery_handoff(
                [{"source_id": "a", "status": "active"},
                 {"source_id": "a", "status": "active"}],
                {"sources": []}, [],
            )
        with self.assertRaises(ValueError):
            build_source_recovery_handoff([], {"sources": []}, [], limit=0)


if __name__ == "__main__":
    unittest.main()
