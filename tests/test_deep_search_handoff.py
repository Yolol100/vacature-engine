"""Offline evidence tests: a 195-source root probe is NOT a deep vacancy scan."""
from __future__ import annotations

import unittest

from scripts.deep_search_handoff import audit_deep_coverage


def source(sid: str, *, status: str = "active", kind: str = "employer_direct") -> dict:
    return {
        "source_id": sid, "status": status, "source_type": kind,
        "priority": "high", "base_url": f"https://jobs.example.org/{sid}",
    }


def complete(sid: str) -> dict:
    return {
        "source_id": sid, "status": "checked_content",
        "listing_urls_checked": [f"https://jobs.example.org/{sid}"],
        "listing_pages_checked": 2, "pagination_complete": True,
        "content_evidence": "Specific current job cards and final relevant cursor read.",
    }


class DeepSearchHandoffTests(unittest.TestCase):
    def test_195_homepages_attempted_but_zero_full_listing_scans(self):
        sources = [source("employer-" + str(n)) for n in range(195)]
        ledger = [
            {"source_id": s["source_id"], "status": "unavailable",
             "reason": "HTML homepage fetched; actual jobs missing"}
            for s in sources
        ]
        out = audit_deep_coverage(
            sources, ledger, verified_count=0, target_count=5,
            exa_attempted=True, chatgpt_web_attempted=False,
        )
        self.assertTrue(out["all_registered_attempted"])
        self.assertEqual(195, out["registered_active"])
        self.assertEqual(0, out["listing_scanned_completely"])
        self.assertEqual("partial", out["coverage_claim"])
        self.assertEqual(195, len(out["next_source_queue"]))
        self.assertTrue(out["chatgpt_web_fallback_required"])
        self.assertFalse(out["browser_fallback_required"])

    def test_exa_but_no_chatgpt_web_requires_chatgpt_web(self):
        s = [source("company-one")]
        x = audit_deep_coverage(s, [complete("company-one")],
                                verified_count=0, exa_attempted=True)
        self.assertEqual("complete", x["coverage_claim"])
        self.assertTrue(x["chatgpt_web_fallback_required"])
        self.assertFalse(x["browser_fallback_required"])
        self.assertEqual("not_run", x["chatgpt_web_fallback_status"])

    def test_no_early_exit_after_five_verified_roles(self):
        s = [source("company-one"), source("company-two")]
        x = audit_deep_coverage(s, [complete("company-one")],
                                verified_count=5)
        self.assertEqual("partial", x["coverage_claim"])
        self.assertEqual(["company-two"],
                         [i["source_id"] for i in x["next_source_queue"]])
        self.assertFalse(x["chatgpt_web_fallback_required"])

    def test_retired_providers_never_enter_deep_search_queue(self):
        x = audit_deep_coverage(
            [source("company-one"), source("google-jobs"), source("searxng")],
            [complete("company-one"), complete("google-jobs")], verified_count=0)
        self.assertEqual(x["searchable_active"], 1)
        self.assertEqual(x["retired_provider_source_ids"], ["google-jobs","searxng"])
        self.assertEqual(x["next_source_queue"], [])
        self.assertEqual(x["listing_scanned_completely"], 1)
        self.assertFalse(x["all_registered_attempted"])
        self.assertTrue(x["all_searchable_attempted"])

    def test_incomplete_listing_not_a_success(self):
        l = complete("example")
        l["pagination_complete"] = False
        x = audit_deep_coverage([source("example")], [l], verified_count=0)
        self.assertEqual(0, x["listing_scanned_completely"])
        self.assertEqual(1, x["source_status_counts"]["incomplete_listing"])

    def test_exact_tenant_required_for_ats_not_provider_homepage(self):
        x = audit_deep_coverage(
            [source("greenhouse", kind="ats")],
            [{"source_id": "greenhouse", "status": "unavailable",
              "reason": "Only vendor homepage was visible"}],
            verified_count=0,
        )
        self.assertEqual("find exact employer/tenant job board",
                         x["next_source_queue"][0]["next_action"])

    def test_unsafe_or_retired_ids_rejected(self):
        for sources, ledger in (
            ([source("one", status="retired")], []),
            ([source("one"), source("one")], []),
            ([source("one")], [{"source_id": "unknown", "status": "blocked"}]),
            ([source("one")], [{"source_id": "one", "status": "success"}]),
        ):
            with self.subTest(sources=sources, ledger=ledger):
                with self.assertRaises(ValueError):
                    audit_deep_coverage(sources, ledger, verified_count=0)

    def test_exa_unavailable_triggers_chatgpt_web_alternative(self):
        x = audit_deep_coverage([source("one")], [],
                                verified_count=0, exa_unavailable=True)
        self.assertTrue(x["chatgpt_web_fallback_required"])
        self.assertEqual("unavailable", x["exa_fallback_status"])

    def test_chatgpt_web_attempt_without_browser_requires_browser(self):
        x = audit_deep_coverage([source("one")], [], verified_count=0,
                                exa_unavailable=True, chatgpt_web_attempted=True)
        self.assertTrue(x["browser_fallback_required"])
        self.assertEqual(x["browser_fallback_status"], "not_run")

    def test_invalid_count_and_bool_inputs_rejected(self):
        for count in (-1, True, 1.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                audit_deep_coverage([source("one")], [],
                                    verified_count=count)
        with self.assertRaises(ValueError):
            audit_deep_coverage([source("one")], [],
                                verified_count=0, exa_attempted="yes")


if __name__ == "__main__":
    unittest.main()
