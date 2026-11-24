import unittest
from alternate_route_review import join_evidence, plan_review


def attempt(name, success, complete=False, failure=None):
    return {"registry_source_ids": ["ats", name], "success": success,
            "complete_snapshot": complete, "failure_category": failure}


class AlternateRouteTests(unittest.TestCase):
    def test_failure_partial_and_complete_control(self):
        attempts = [attempt("company-fail", False, failure="timeout_or_network"),
                    attempt("company-partial", True),
                    attempt("company-complete", True, complete=True),
                    attempt("company-blocked", False, failure="blocked_or_auth_required"),
                    attempt("company-rate", False, failure="rate_limited"),
                    attempt("company-unknown", False, failure="unknown")]
        approved = {a["registry_source_ids"][1] for a in attempts}
        self.assertEqual(plan_review(attempts, approved), [["company-fail", "company-partial"]])
        self.assertEqual(plan_review(attempts, {"company-partial"}), [["company-partial"]])

    def test_denial_and_complete_prevent_repeat_even_with_other_partial_rows(self):
        for second in (attempt("company-a", True, complete=True),
                       attempt("company-a", False, failure="blocked_or_auth_required")):
            self.assertEqual(plan_review([attempt("company-a", True), second], {"company-a"}), [])

    def test_evidence_is_source_bound_and_partial_stays_partial(self):
        rows = join_evidence(["company-a", "company-b"], [
            {"source_id": "company-a", "status": "checked_content", "scope": "partial"},
        ])
        self.assertEqual([(r["status"], r["scope"]) for r in rows],
                         [("checked_content", "partial"), ("not_run", None)])
        for bad in ({"source_id": "wrong", "status": "unavailable"},
                    {"source_id": "company-a", "status": "unavailable", "scope": "verified_listing"}):
            with self.assertRaises(ValueError):
                join_evidence(["company-a"], [bad])
