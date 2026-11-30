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

    def test_retired_source_excluded_even_if_coverage_record_missing(self):
        rows = [{"source_id":sid,"status":"active","base_url":"https://example.org/jobs"}
                for sid in ("google-jobs","serpapi","searxng")]
        report = build_source_recovery_handoff(rows, {"sources":[]}, [])
        self.assertEqual(report["queued_source_ids"], [])
        self.assertEqual(report["missing_coverage_source_ids"], [])

    def test_retired_provider_is_not_queued_or_recovered(self):
        report = build_source_recovery_handoff(
            [{"source_id":"google-jobs","status":"active",
              "base_url":"https://www.google.com/search"}],
            {"sources":[{"source_id":"google-jobs",
                         "coverage_route":"retired_provider",
                         "execution":"not_reached_retired_by_user"}]},
            [],
        )
        self.assertEqual(report["unresolved_active_sources"],0)
        self.assertEqual(report["queued_source_ids"],[])
        self.assertEqual(report["first_batch"],[])
        self.assertEqual(report["status"],"no_followup_required")

    def test_known_recheck_is_only_suggested_for_exact_permitted_route(self):
        source = {"source_id": "the-hub", "status": "active", "base_url": "https://thehub.io/jobs"}
        coverage = {"sources": [{"source_id": "the-hub", "execution": "not_attempted"}]}
        def available(row, attempts):
            return build_source_recovery_handoff([row], coverage, attempts)["first_batch"][0]["public_listing_recheck_available"]
        self.assertTrue(available(source, []))
        self.assertFalse(available({**source, "base_url": "https://example.org/jobs"}, []))
        self.assertFalse(available(source, [{"registry_source_ids": ["the-hub"], "failure_category": "blocked_or_login_required"}]))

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

    def test_missing_coverage_source_is_never_silently_dropped(self):
        sources = [
            {"source_id": "first", "status": "active", "base_url": "https://example.com/jobs"},
            {"source_id": "omitted", "status": "active", "base_url": "https://example.org/jobs"},
            {"source_id": "evidence", "status": "active", "source_type": "application_evidence"},
        ]
        report = build_source_recovery_handoff(
            sources, {"sources": [{"source_id": "first", "execution": "direct_attempt_succeeded"}]},
            [],
        )
        self.assertEqual(report["missing_coverage_source_ids"], ["omitted"])
        self.assertEqual(report["non_vacancy_sources_excluded"], 1)
        self.assertEqual(set(report["queued_source_ids"]), {"first", "omitted"})
        self.assertEqual(report["unresolved_active_sources"], 2)

    def test_only_complete_substantive_listing_evidence_skips_recovery(self):
        source = [{"source_id": "verified", "status": "active",
                   "base_url": "https://example.com/jobs"}]
        record = {
            "source_id": "verified", "execution": "checked_content",
            "checked_at": "2026-11-24T09:00:00Z",
            "listing_url_checked": "https://example.com/jobs",
            "reason_or_content_evidence": "All public role pages checked; no matches",
            "pagination_complete": True,
        }
        good = build_source_recovery_handoff(source, {"sources": [record]}, [])
        self.assertEqual(good["unresolved_active_sources"], 0)
        self.assertEqual(good["status"], "no_followup_required")
        for missing in ("checked_at", "listing_url_checked", "reason_or_content_evidence",
                        "pagination_complete"):
            incomplete = dict(record)
            incomplete.pop(missing)
            report = build_source_recovery_handoff(
                source, {"sources": [incomplete]}, [],
            )
            self.assertEqual(report["unresolved_active_sources"], 1, missing)

    def test_duplicate_coverage_source_rejected(self):
        with self.assertRaises(ValueError):
            build_source_recovery_handoff(
                [{"source_id": "same", "status": "active"}],
                {"sources": [{"source_id": "same"}, {"source_id": "same"}]}, [],
            )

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
