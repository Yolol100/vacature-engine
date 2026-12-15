"""Data-first checkpoint handoff: no network or synthetic coverage promotion."""
import unittest

from vacature_ingestion.source_batch import task_continuation, task_ready


class TaskContinuationTests(unittest.TestCase):
    def test_recovery_classes_are_distinct_and_no_network_authority(self):
        cases = [
            ("complete_query", None, None, "complete"),
            ("partial", "page_budget_reached_cursor_preserved", 2, "resume_saved_cursor"),
            ("partial", "page_budget_reached_cursor_preserved", None, "unproven_listing_end_no_cursor"),
            ("partial", "bounded_feed_or_unproven_listing_end", None, "unproven_listing_end_no_cursor"),
            ("partial", "provider_page_cap_reached_cursor_preserved", 50, "provider_cap_no_replay"),
            ("partial", "unproven_pagination", "https://example.org/page/2", "manual_evidence_review_no_replay"),
            ("blocked", "connector_egress_dns_changed", None, "network_policy_review_required"),
            ("blocked", "connector_egress_host_not_approved", None, "network_policy_review_required"),
            ("blocked", "http_429", 3, "access_denied_no_replay"),
            ("not_reached", None, None, "existing_plan_task_not_reached"),
            ("in_progress", None, 3, "interrupted_or_active_no_replay"),
            ("unavailable", "interrupted_request_not_replayed", 3, "manual_evidence_review_no_replay"),
        ]
        plan = {"plan_sha256": "fixture", "tasks": []}
        state = {"tasks": {}}
        for i, (status, reason, cursor, _) in enumerate(cases):
            key = str(i)
            plan["tasks"].append({"task_id": key})
            state["tasks"][key] = dict(status=status, reason=reason, cursor=cursor)
        result = task_continuation(plan, state)
        self.assertEqual([x["action"] for x in result["items"]], [c[3] for c in cases])
        self.assertEqual(sum(result["counts"].values()), len(cases))
        self.assertEqual(result["plan_sha256"], "fixture")
        self.assertFalse(result["automatic_fetch"])
        self.assertTrue(all("cursor" not in x for x in result["items"]))

    def test_readiness_preserves_exact_cursor_and_retry_rules(self):
        for item, expected in (
            ({"status": "not_reached"}, (True, True, True)),
            ({"status": "complete_query"}, (False, False, False)),
            ({"status": "page_only"}, (False, False, False)),
            ({"status": "partial", "reason": "page_budget_reached_cursor_preserved",
              "cursor": 2}, (False, True, True)),
            ({"status": "partial", "reason": "page_budget_reached_cursor_preserved",
              "cursor": None}, (False, False, False)),
            ({"status": "partial", "reason": "provider_page_cap_reached_cursor_preserved",
              "cursor": 2}, (False, False, False)),
            ({"status": "unavailable", "reason": "timeout_or_reset"}, (False, False, True)),
            ({"status": "unavailable", "reason": "timeout_or_reset",
              "retry_count": 1}, (False, False, False)),
            ({"status": "unavailable", "reason": "invalid_provider_payload_or_pagination"},
             (False, False, False)),
            ({"status": "blocked", "reason": "http_429"}, (False, False, False)),
        ):
            with self.subTest(item=item):
                self.assertEqual((task_ready(item),
                                  task_ready(item, resume_partial=True),
                                  task_ready(item, resume_partial=True, retry_transient=True)),
                                 expected)

    def test_retry_exhaustion_is_not_a_resume(self):
        plan = {"plan_sha256": "fixture", "tasks": [{"task_id": "a"}, {"task_id": "b"}]}
        state = {"tasks": {
            "a": {"status": "unavailable", "reason": "timeout_or_reset", "retry_count": 0},
            "b": {"status": "unavailable", "reason": "timeout_or_reset", "retry_count": 1},
        }}
        actions = [x["action"] for x in task_continuation(plan, state)["items"]]
        self.assertEqual(actions, ["bounded_transient_retry_requires_decision",
                                   "manual_evidence_review_no_replay"])
