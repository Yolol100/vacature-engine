"""Offline proof that gap handoff preserves coverage and denial gates."""
import copy
import unittest

from vacature_ingestion.source_batch import routes_for, initial_state, report
from vacature_ingestion.source_recovery import OFFICIAL_BROWSER_HINTS


POLICY = {"max_posting_age_days": 14, "target_role_families": "wordpress_ecosystem",
          "provider_chain": True}


def employer(sid, url, mode="official_careers", status="active"):
    return {"source_id": sid, "source_name": sid, "source_type": "employer_direct",
            "base_url": url, "access_mode": mode, "status": status}


def ledger(rows, outcomes, specs=(), planner=routes_for):
    p = planner(rows, specs, POLICY)
    st = initial_state(p)
    for t in p["tasks"]:
        for sid in t["source_ids"]:
            if sid in outcomes:
                status, reason = outcomes[sid]
                st["tasks"][t["task_id"]].update(status=status, reason=reason,
                    attempted_at=st["started_at"], finished_at=st["started_at"])
    before = copy.deepcopy(st)
    rep = report(p, st, target=5)
    assert st == before
    return rep, {s["source_id"]: s for s in rep["sources"]}


class SourceRecoveryTests(unittest.TestCase):
    def test_known_bindings_are_browser_hints_not_coverage(self):
        for sid, (registered, target, scope) in OFFICIAL_BROWSER_HINTS.items():
            with self.subTest(sid=sid):
                rep, rows = ledger([employer(sid, registered)],
                                   {sid: ("page_only", "page_has_no_proven_job_listing")})
                s = rows[sid]
                self.assertEqual(s["status"], "unavailable")
                a = s["controller_recovery"]
                self.assertEqual(a["route"], "chatgpt_browser_review_required")
                self.assertEqual(a["public_url"], target)
                self.assertEqual(a["scope"], scope)
                self.assertFalse(a["automatic_fetch"])
                self.assertTrue(a["verify_exact_employer"])
                self.assertEqual(a["network_requests"], 0)
                self.assertEqual(a["coverage_effect"], "none")
                self.assertEqual(rep["verified_count"], 0)
                self.assertEqual(rep["shortlist"], [])
                self.assertEqual(rep["network_pages"], 0)
                self.assertEqual(rep["coverage_claim"], "partial")

    def test_refusal_and_network_pin_do_not_produce_browser_url(self):
        sid = "company-wpmu-dev"
        for reason in ("http_401", "http_403", "http_429", "robots_disallow",
                       "robots_unavailable_or_denied", "challenge_or_access_denied",
                       "connector_egress_dns_changed", "connector_egress_host_not_approved"):
            with self.subTest(reason=reason):
                _, rows = ledger([employer(sid, OFFICIAL_BROWSER_HINTS[sid][0])],
                                 {sid: ("blocked", reason)})
                a = rows[sid]["controller_recovery"]
                self.assertIn(a["route"], {"provider_refused_do_not_retry",
                                          "network_policy_review_required"})
                self.assertNotIn("public_url", a)
                self.assertFalse(a["automatic_fetch"])

    def test_additional_rendered_listings_keep_denials_and_original_date_gates(self):
        for sid, url in (
                ("company-sitecare", "https://sitecare.com/careers/"),
                ("company-brainstorm-force", "https://brainstormforce.com/join/")):
            with self.subTest(source=sid):
                rep, rows = ledger([employer(sid, url)],
                                   {sid: ("page_only", "page_has_no_proven_job_listing")})
                a = rows[sid]["controller_recovery"]
                self.assertEqual(a["public_url"], url)
                self.assertTrue(a["verify_original_publication"])
                self.assertTrue(a["verify_exact_employer"])
                self.assertEqual(rep["verified_count"], 0)
                self.assertEqual(rep["network_pages"], 0)
                for reason in ("http_403", "http_429", "robots_disallow",
                               "connector_egress_dns_changed"):
                    _, rows = ledger([employer(sid, url)],
                                     {sid: ("blocked", reason)})
                    self.assertNotIn("public_url", rows[sid]["controller_recovery"])
                _, rows = ledger([employer(sid, url, mode="public_web")],
                                 {sid: ("page_only", "page_has_no_proven_job_listing")})
                self.assertNotIn("public_url", rows[sid]["controller_recovery"])

    def test_unknown_or_changed_binding_is_not_redirected(self):
        sid = "company-wp-media"
        for row in (employer(sid, "https://example.org/jobs"),
                    employer("unknown-employer", "https://wp-media.me/"),
                    employer(sid, "https://wp-media.me/", mode="public_web")):
            with self.subTest(row=row):
                _, rows = ledger([row], {row["source_id"]: ("page_only",
                                                    "page_has_no_proven_job_listing")})
                self.assertNotIn("public_url", rows[row["source_id"]]["controller_recovery"])

    def test_pending_retired_and_transport_are_not_replayed(self):
        sid = "company-wp-engine"
        row = employer(sid, OFFICIAL_BROWSER_HINTS[sid][0])
        _, rows = ledger([row], {})
        self.assertEqual(rows[sid]["controller_recovery"]["route"],
                         "existing_engine_batch_pending")
        _, rows = ledger([row], {sid: ("unavailable", "timeout_or_reset")})
        self.assertNotIn("public_url", rows[sid]["controller_recovery"])
        _, rows = ledger([row], {sid: ("unavailable", "http_307_no_redirect_or_retry")})
        self.assertEqual(rows[sid]["controller_recovery"]["public_url"],
                         "https://wpengine.com/careers")
        _, rows = ledger([dict(row, status="retired"),
                          employer("other", "https://example.org/jobs")], {})
        self.assertNotIn(sid, rows)

    def test_hostinger_permanent_redirect_is_review_only_and_exact(self):
        sid = "company-hostinger"
        old = "https://www.hostinger.com/career"
        target = "https://www.hostinger.com/careers"
        def legacy_plan(rows, specs, policy):
            plan = routes_for(rows, specs, policy)
            for task in plan["tasks"]:
                if task["source_ids"] == [sid] and task["base_url"] == target:
                    task["base_url"] = old
            return plan
        rep, rows = ledger([employer(sid, old)],
                           {sid: ("unavailable", "http_301_no_redirect_or_retry")},
                           planner=legacy_plan)
        result = rows[sid]
        hint = result["controller_recovery"]
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(hint["route"], "chatgpt_browser_review_required")
        self.assertEqual(hint["public_url"], target)
        self.assertTrue(hint["no_redirect_replay"])
        self.assertTrue(hint["verify_exact_employer"])
        self.assertTrue(hint["verify_original_publication"])
        self.assertFalse(hint["automatic_fetch"])
        self.assertEqual(hint["coverage_effect"], "none")
        self.assertEqual(rep["network_pages"], 0)
        self.assertEqual(rep["verified_count"], 0)
        for url, mode, status, reason in (
                (old, "official_careers", "blocked", "http_403"),
                (old, "official_careers", "blocked", "connector_egress_dns_changed"),
                (old, "official_careers", "blocked", "robots_disallow"),
                (old, "official_careers", "unavailable", "http_302_no_redirect_or_retry"),
                (old + "/", "official_careers", "unavailable", "http_301_no_redirect_or_retry"),
                (old, "public_web", "unavailable", "http_301_no_redirect_or_retry")):
            with self.subTest(url=url, mode=mode, state=status, reason=reason):
                _, rows = ledger([employer(sid, url, mode)],
                                 {sid: (status, reason)})
                self.assertNotIn("public_url", rows[sid]["controller_recovery"])

    def test_automattic_404_uses_independent_exact_official_listing(self):
        sid = "company-automattic"
        provider = {"source_id": "greenhouse", "source_name": "Greenhouse",
                    "source_type": "ats", "status": "active",
                    "access_mode": "public_api", "base_url": "https://boards.greenhouse.io"}
        spec = {"source_id": "greenhouse", "adapter": "greenhouse",
                "account": "automatticcareers", "options": {"registry_source_id": sid}}
        _, rows = ledger([provider, employer(sid, OFFICIAL_BROWSER_HINTS[sid][0])],
                         {sid: ("unavailable", "http_404_no_redirect_or_retry")}, [spec])
        self.assertEqual(rows[sid]["controller_recovery"]["public_url"],
                         OFFICIAL_BROWSER_HINTS[sid][1])
        self.assertNotIn("public_url", rows["greenhouse"]["controller_recovery"])

    def test_rendered_board_hint_preserves_scope_and_denials(self):
        sid = "four-day-week"
        url = "https://4dayweek.io/jobs"
        row = {"source_id": sid, "source_name": "4dayweek",
               "source_type": "job_board", "status": "active",
               "access_mode": "public_web+account_optional", "base_url": url}
        rep, rows = ledger([row], {sid: ("page_only", "page_has_no_proven_job_listing")})
        a = rows[sid]["controller_recovery"]
        self.assertEqual(a["public_url"], url)
        self.assertEqual(a["scope"], "rendered_public_board_verify_individual_role")
        self.assertEqual(rows[sid]["status"], "unavailable")
        self.assertFalse(a["automatic_fetch"])
        self.assertTrue(a["verify_exact_employer"])
        self.assertTrue(a["verify_original_publication"])
        self.assertEqual(a["network_requests"], 0)
        self.assertEqual(a["coverage_effect"], "none")
        self.assertEqual(rep["verified_count"], 0)
        for reason in ("http_403", "http_429", "robots_disallow",
                       "connector_egress_dns_changed"):
            _, rows = ledger([row], {sid: ("blocked", reason)})
            self.assertNotIn("public_url", rows[sid]["controller_recovery"])
        for wrong in (dict(row, base_url=url+"/"),
                      dict(row, source_type="employer_direct"),
                      dict(row, access_mode="public_api")):
            _, rows = ledger([wrong], {sid: ("page_only", "page_has_no_proven_job_listing")})
            self.assertNotIn("public_url", rows[sid]["controller_recovery"])
        _, rows = ledger([row], {})
        self.assertNotIn("public_url", rows[sid]["controller_recovery"])

    def test_unmapped_eneba_keeps_ashby_refusal(self):
        provider = {"source_id": "ashby", "source_name": "Ashby", "source_type": "ats",
                    "status": "active", "access_mode": "public_api",
                    "base_url": "https://jobs.ashbyhq.com"}
        eneba = employer("eneba-ashby-careers", "https://jobs.ashbyhq.com/eneba",
                         mode="official_ats")
        spec = {"source_id": "ashby", "adapter": "ashby", "account": "fixture"}
        _, rows = ledger([provider, eneba], {"ashby": ("blocked", "robots_unavailable_or_denied")}, [spec])
        a = rows["eneba-ashby-careers"]["controller_recovery"]
        self.assertEqual(a["route"], "provider_refused_do_not_retry")
        self.assertNotIn("public_url", a)
        _, rows = ledger([provider, eneba], {}, [])
        self.assertEqual(rows["eneba-ashby-careers"]["controller_recovery"]["route"],
                         "exact_source_or_tenant_review_required")


    def test_updated_employer_recovery_is_source_bound_not_coverage(self):
        cases = (
            ("company-yoast", "https://yoast.com/careers/",
             "https://yoast.com/careers/", "shared_group_listing_verify_exact_employer",
             "page_only", "page_has_no_proven_job_listing"),
            ("company-wp-engine", "https://wpengine.com/careers/",
             "https://wpengine.com/careers", "official_listing_review_linked_roles",
             "unavailable", "http_307_no_redirect_or_retry"),
            ("company-genips", "https://genips.nl/werken-bij",
             "https://genips.nl/werken-bij", "exact_registered_listing_review",
             "page_only", "page_has_no_proven_job_listing"),
        )
        for sid, registered, target, scope, status, reason in cases:
            with self.subTest(sid=sid):
                rep, rows = ledger([employer(sid, registered)], {sid: (status, reason)})
                source = rows[sid]
                action = source["controller_recovery"]
                self.assertEqual(source["status"], "unavailable")
                self.assertIsNot(source.get("pagination_complete"), True)
                self.assertEqual(source["listing_outcome"], "listing_unconfirmed")
                self.assertEqual(action["route"], "chatgpt_browser_review_required")
                self.assertEqual(action["public_url"], target)
                self.assertEqual(action["scope"], scope)
                self.assertEqual(action["state"], "not_run")
                self.assertEqual(action["coverage_effect"], "none")
                self.assertEqual(action["network_requests"], 0)
                self.assertFalse(action["automatic_fetch"])
                self.assertTrue(action["no_redirect_replay"])
                self.assertTrue(action["verify_exact_employer"])
                self.assertTrue(action["verify_original_publication"])
                self.assertFalse(action["allow_login"])
                self.assertFalse(action["allow_paid_access"])
                self.assertEqual(rep["network_pages"], 0)
                self.assertEqual(rep["verified_count"], 0)
                self.assertEqual(rep["candidate_discovery"], [])
                self.assertEqual(rep["coverage_claim"], "partial")
            for denial, expected in (
                ("robots_unavailable_or_denied", "provider_refused_do_not_retry"),
                ("connector_egress_dns_changed", "network_policy_review_required"),
                ("http_429", "provider_refused_do_not_retry"),
            ):
                with self.subTest(sid=sid, denial=denial):
                    _, rows = ledger([employer(sid, registered)], {sid: ("blocked", denial)})
                    action = rows[sid]["controller_recovery"]
                    self.assertEqual(action["route"], expected)
                    self.assertNotIn("public_url", action)
            for wrong in (employer(sid, registered + "?view=changed"),
                          employer(sid, registered, mode="public_web")):
                with self.subTest(sid=sid, wrong=wrong):
                    _, rows = ledger([wrong], {sid: (status, reason)})
                    self.assertNotIn("public_url", rows[sid]["controller_recovery"])
            _, rows = ledger([employer(sid, registered)], {})
            self.assertNotIn("public_url", rows[sid]["controller_recovery"])


if __name__ == "__main__":
    unittest.main()
