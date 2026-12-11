"""Exact recovery routing and ATS review reuse are never coverage promotion."""
import copy
import unittest

from vacature_ingestion.source_batch import routes_for, initial_state, report
from vacature_ingestion.source_recovery import (
    EXACT_REVIEW_HINTS, REGISTERED_TENANT_REVIEW, annotate_recovery,
)

POLICY = {"max_posting_age_days": 14, "target_role_families": "wordpress_ecosystem",
          "provider_chain": True}


def row(sid, kind, url, mode):
    return dict(source_id=sid, source_name=sid, source_type=kind,
                base_url=url, access_mode=mode, status="active")


def fixture(rows):
    plan = routes_for(rows, [], POLICY)
    state = initial_state(plan)
    for t in plan["tasks"]:
        state["tasks"][t["task_id"]].update(
            status="page_only", reason="page_has_no_proven_job_listing",
            attempted_at=state["started_at"], finished_at=state["started_at"])
    return plan, state


def ledger(plan, state):
    before = copy.deepcopy(state)
    result = report(plan, state, target=5)
    assert state == before
    assert result["verified_count"] == result["network_pages"] == 0
    assert result["candidate_discovery"] == []
    assert result["coverage_claim"] == "partial"
    return {s["source_id"]: s for s in result["sources"]}


class RegisteredRecoveryBatchTests(unittest.TestCase):
    def test_exact_hints_and_no_promotion(self):
        for sid, (kind, base, mode, task_url, target) in EXACT_REVIEW_HINTS.items():
            with self.subTest(sid=sid):
                p, st = fixture([row(sid, kind, base, mode)])
                self.assertEqual(p["tasks"][0]["base_url"], task_url)
                s = ledger(p, st)[sid]
                self.assertEqual(s["status"], "unavailable")
                a = s["controller_recovery"]
                self.assertEqual(a["public_url"], target)
                self.assertEqual(a["review_key"], sid)
                self.assertFalse(a["automatic_fetch"])
                self.assertEqual(a["coverage_effect"], "none")
                self.assertTrue(a["verify_original_publication"])
                self.assertTrue(a["verify_exact_employer"])

    def test_changed_task_or_register_never_earns_hint(self):
        for sid, (kind, base, mode, _, _) in EXACT_REVIEW_HINTS.items():
            p, st = fixture([row(sid, kind, base, mode)])
            for delta in ({"base_url": "https://example.com/jobs"},
                          {"params": {"q": "wordpress"}}, {"kind": "rss"},
                          {"scope": "tenant_listing"}, {"source_ids": [sid, "other"]}):
                with self.subTest(sid=sid, delta=delta):
                    changed = copy.deepcopy(p)
                    changed["tasks"][0].update(delta)
                    self.assertNotIn("public_url", ledger(changed, st)[sid]["controller_recovery"])
            changed = copy.deepcopy(p)
            changed["sources"][0]["access_mode"] = "auth_required"
            self.assertNotIn("public_url", ledger(changed, st)[sid]["controller_recovery"])

    def test_no_hint_after_refusal(self):
        for sid, (kind, base, mode, _, _) in EXACT_REVIEW_HINTS.items():
            for reason in ("http_403", "http_429", "robots_disallow",
                           "connector_egress_dns_changed"):
                p, st = fixture([row(sid, kind, base, mode)])
                st["tasks"][p["tasks"][0]["task_id"]].update(status="blocked", reason=reason)
                self.assertNotIn("public_url", ledger(p, st)[sid]["controller_recovery"])

    def test_linked_ats_reuses_existing_employer_review_only(self):
        for sid, (url, mode, bindings) in REGISTERED_TENANT_REVIEW.items():
            rows = [row(sid, "ats", url, mode)]
            rows += [row(e, "employer_direct", b, "official_careers") for e, b, _ in bindings]
            p, st = fixture(rows)
            if sid == "rippling-ats":
                t = next(t for t in p["tasks"] if t["source_ids"] == ["company-domaine"])
                st["tasks"][t["task_id"]]["pages"] = [
                    {"listing_content": True, "checked_at": st["started_at"],
                     "record_count": 1, "url": t["base_url"]}]
                result = report(p, st, target=5)
                out = {s["source_id"]: s for s in result["sources"]}
                self.assertEqual(result["network_pages"], 1)
            else:
                out = ledger(p, st)
            s = out[sid]
            a = s["controller_recovery"]
            self.assertEqual(s["status"], "not_reached")
            self.assertEqual(a["route"], "review_registered_tenant_evidence")
            self.assertEqual([x["source_id"] for x in a["related_sources"]],
                             [e for e, _, _ in bindings])
            self.assertTrue(a["reuse_existing_review"])
            self.assertFalse(a["provider_coverage_complete"])
            self.assertFalse(a["automatic_fetch"])
            self.assertEqual(a["coverage_effect"], "none")
            self.assertNotIn("public_url", a)
            for t in p["tasks"]:
                st["tasks"][t["task_id"]].update(status="blocked", reason="http_403", pages=[])
            self.assertEqual(ledger(p, st)[sid]["controller_recovery"]["route"],
                             "exact_source_or_tenant_review_required")

    def test_no_guessing_tenants_or_linking_changed_employer(self):
        for sid, (url, mode, bindings) in REGISTERED_TENANT_REVIEW.items():
            p, st = fixture([row(sid, "ats", url, mode)])
            self.assertEqual(ledger(p, st)[sid]["controller_recovery"]["route"],
                             "exact_source_or_tenant_review_required")
            e, _, _ = bindings[0]
            p, st = fixture([row(sid, "ats", url, mode),
                             row(e, "employer_direct", "https://example.com/jobs", "official_careers")])
            self.assertEqual(ledger(p, st)[sid]["controller_recovery"]["route"],
                             "exact_source_or_tenant_review_required")

    def test_reed_supplement_preserves_cursor_and_is_review_only(self):
        p, st = fixture([row("reed-uk", "job_board", "https://www.reed.co.uk/jobs", "public_web")])
        t = p["tasks"][0]
        st["tasks"][t["task_id"]].update(status="partial",
            reason="unproven_html_pagination_cursor_preserved",
            cursor="https://www.reed.co.uk/jobs?pageno=2")
        s = ledger(p, st)["reed-uk"]
        a = s["controller_recovery"]
        self.assertEqual(s["next_cursors"][0]["cursor"], "https://www.reed.co.uk/jobs?pageno=2")
        self.assertEqual(a["review_search_url"], "https://www.reed.co.uk/jobs/wordpress-jobs")
        self.assertEqual(a["review_priority"], "targeted_wordpress")
        self.assertFalse(a["automatic_fetch"])


if __name__ == "__main__":
    unittest.main()
