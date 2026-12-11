"""Browser and public ATS query hints must not promote coverage or access."""
import unittest
import copy
from vacature_ingestion.source_batch import routes_for, initial_state, report
from vacature_ingestion.source_recovery import PUBLIC_ATS_INDEX_HINTS, PUBLIC_PREVIEW_HINTS
from test_registered_recovery_batch import row, fixture, ledger, POLICY


class PublicRecoverySurfaceTests(unittest.TestCase):
    def test_exact_public_index_hints_are_only_queries(self):
        for sid, (url, mode, domain) in PUBLIC_ATS_INDEX_HINTS.items():
            p, st = fixture([row(sid, "ats", url, mode)])
            x = ledger(p, st)[sid]; a = x["controller_recovery"]
            self.assertEqual(x["status"], "not_reached")
            self.assertEqual(a["route"], "review_public_ats_index")
            self.assertEqual(a["query_domain"], domain)
            self.assertEqual(len(a["review_queries"]), 3)
            self.assertTrue(all(q.startswith("site:" + domain + " ") for q in a["review_queries"]))
            self.assertTrue(a["verify_work_location"] and a["verify_salary"])
            for k in ("automatic_fetch", "provider_coverage_complete", "allow_login", "allow_paid_access"):
                self.assertFalse(a[k])
            self.assertEqual(a["coverage_effect"], "none")
            self.assertNotIn("public_url", a)
            self.assertEqual(p["tasks"], [])
            for key, val in (("base_url", "https://example.com/"), ("access_mode", "auth_required")):
                altered = copy.deepcopy(p); altered["sources"][0][key] = val
                self.assertEqual(ledger(altered, st)[sid]["controller_recovery"]["route"],
                                 "exact_source_or_tenant_review_required")

    def test_free_preview_preserves_limits_and_denial_precedence(self):
        for sid, (kind, url, mode, task_url) in PUBLIC_PREVIEW_HINTS.items():
            p, st = fixture([row(sid, kind, url, mode)])
            t = p["tasks"][0]; x = ledger(p, st)[sid]; a = x["controller_recovery"]
            self.assertEqual(x["status"], "unavailable")
            self.assertEqual(a["route"], "public_preview_only_review")
            self.assertEqual(a["scope"], "visible_free_preview_only")
            self.assertFalse(a["allow_login"] or a["allow_paid_access"] or a["automatic_fetch"])
            self.assertFalse(a["provider_coverage_complete"])
            for reason in ("http_403", "http_429", "robots_disallow", "connector_egress_dns_changed"):
                st["tasks"][t["task_id"]].update(status="blocked", reason=reason)
                self.assertNotIn("public_url", ledger(p, st)[sid]["controller_recovery"])

    def test_distinct_surfaces_do_not_imply_current_listings(self):
        cases = [
            ("cord-tech","job_board","https://cord.com/","public_web+account_optional","rendered_javascript_required"),
            ("huzzle","discovery","https://www.huzzle.com/","public_web","candidate_landing_requires_exact_posting"),
            ("vdab-be","job_board","https://www.vdab.be/vindeenjob/vacatures","public_web","public_search_form"),
        ]
        for sid,kind,url,mode,surface in cases:
            p,st=fixture([row(sid,kind,url,mode)])
            x=ledger(p,st)[sid];a=x["controller_recovery"]
            self.assertEqual(x["status"],"unavailable")
            self.assertEqual(a["review_surface"],surface)
            self.assertFalse(a["allow_login"] or a["allow_paid_access"] or a["automatic_fetch"])

if __name__ == "__main__":
    unittest.main()
