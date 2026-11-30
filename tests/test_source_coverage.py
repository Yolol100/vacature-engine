"""Offline tests for the read-only, non-Google source inventory."""
import unittest
from scripts.source_coverage import build_source_coverage, complete_source_coverage


def row(sid, *, status="active", kind="employer_direct", url="https://careers.example.org/jobs"):
    return {"source_id": sid, "status": status, "source_type": kind,
            "priority": "high", "base_url": url}


def fixture():
    rows = [
        row("ashby", kind="ats", url="https://jobs.ashbyhq.com/"),
        row("google-jobs", kind="discovery", url="https://www.google.com/search"),
        row("old-board", status="retired", kind="job_board"),
        row("merged-board", status="consolidated", kind="job_board"),
        row("mail-evidence", kind="application_evidence"),
        row("unsafe-internal", kind="job_board", url="https://internal.local/jobs"),
        row("employer-a"), row("employer-b"),
    ]
    specs = [{"source_id":"ashby","adapter":"ashby",
              "options":{"registry_source_id":"company-ashby"}}]
    rows.append(row("company-ashby"))
    return rows, specs


class SourceCoverageTests(unittest.TestCase):
    def test_all_register_rows_classified_without_search_plan(self):
        rows, specs = fixture()
        plan = build_source_coverage(rows, specs, {}, round_index=3)
        self.assertEqual(plan["schema"], "registered-source-coverage.v2")
        self.assertEqual(plan["summary"]["registered_total"], 9)
        self.assertEqual(plan["summary"]["active_total"], 7)
        self.assertEqual(plan["summary"]["adapter_registered"], 2)
        self.assertEqual(plan["summary"]["public_page_fallback"], 2)
        self.assertEqual(plan["summary"]["retired_provider"], 1)
        self.assertEqual(plan["summary"]["non_vacancy"], 1)
        self.assertEqual(plan["summary"]["unavailable_public_site"], 1)
        self.assertNotIn("query_plan", plan)
        self.assertNotIn("google_query_count", plan)
        byid = {x["source_id"]: x for x in plan["sources"]}
        self.assertEqual(byid["google-jobs"]["execution"], "not_reached_retired_by_user")
        self.assertEqual(byid["old-board"]["execution"], "excluded")
        self.assertEqual(byid["mail-evidence"]["execution"], "not_applicable")
        self.assertEqual(byid["ashby"]["execution"], "not_attempted")
        self.assertEqual(byid["company-ashby"]["coverage_route"], "public_adapter")

    def test_adapter_tenant_requires_every_register_id_active(self):
        rows, specs = fixture()
        rows[-1]["status"] = "retired"
        plan = build_source_coverage(rows, specs, {})
        byid = {x["source_id"]: x for x in plan["sources"]}
        self.assertEqual(byid["ashby"]["coverage_route"], "public_page_fallback")
        self.assertEqual(byid["company-ashby"]["execution"], "excluded")

    def test_retired_search_provider_cannot_be_reenabled_by_attempt(self):
        rows, specs = fixture()
        plan = build_source_coverage(rows, specs, {})
        done = complete_source_coverage(plan, source_attempts=[
            {"registry_source_ids":["google-jobs"],"success":True,
             "candidate_links_unverified":12}
        ], mode="scan")
        item = next(x for x in done["sources"] if x["source_id"]=="google-jobs")
        self.assertEqual(item["coverage_route"], "retired_provider")
        self.assertEqual(item["execution"], "not_reached_retired_by_user")

    def test_direct_attempt_success_and_failure_are_separate(self):
        rows, specs = fixture()
        plan = build_source_coverage(rows, specs, {})
        done = complete_source_coverage(plan, source_attempts=[
            {"registry_source_ids":["ashby","company-ashby"],"success":True},
            {"registry_source_ids":["employer-a"],"success":False},
        ], mode="scan")
        byid = {x["source_id"]:x for x in done["sources"]}
        self.assertEqual(byid["ashby"]["execution"], "direct_attempt_succeeded")
        self.assertEqual(byid["company-ashby"]["execution"], "direct_attempt_succeeded")
        self.assertEqual(byid["employer-a"]["execution"], "public_landing_probe_failed")
        self.assertEqual(byid["employer-b"]["execution"], "not_selected_within_round_limit")

    def test_public_listing_links_are_never_called_verified(self):
        rows, specs = fixture()
        plan = build_source_coverage(rows, specs, {})
        done = complete_source_coverage(plan, source_attempts=[
            {"registry_source_ids":["employer-a"],"success":True,
             "attempt_kind":"public_html_job_link_discovery",
             "candidate_links_unverified":4}
        ], mode="scan")
        item = next(x for x in done["sources"] if x["source_id"]=="employer-a")
        self.assertEqual(item["execution"], "public_job_links_discovered_unverified")

    def test_check_mode_has_no_attempts(self):
        rows, specs = fixture()
        plan = build_source_coverage(rows, specs, {})
        done = complete_source_coverage(plan, source_attempts=[], mode="check")
        self.assertTrue(all(x["execution"] in {
            "not_attempted","not_reached_retired_by_user","excluded","not_applicable"
        } for x in done["sources"]))

    def test_unsafe_public_urls_are_not_routable(self):
        rows = [
            row("credentials", url="https://user:pass@example.org/jobs"),
            row("private-ip", url="https://127.0.0.1/jobs"),
            row("bad-port", url="https://example.org:8443/jobs"),
            row("local", url="https://foo.local/jobs"),
            row("good", url="https://careers.example.org/jobs"),
        ]
        plan = build_source_coverage(rows, [], {})
        byid = {x["source_id"]:x for x in plan["sources"]}
        for sid in ("credentials","private-ip","bad-port","local"):
            self.assertEqual(byid[sid]["coverage_route"],"missing_safe_public_site")
        self.assertEqual(byid["good"]["coverage_route"],"public_page_fallback")

    def test_duplicate_ids_and_invalid_round_fail_closed(self):
        rows, specs = fixture()
        with self.assertRaises(ValueError):
            build_source_coverage(rows+[dict(rows[0])],specs,{})
        for value in (-1, True, "1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_source_coverage(rows,specs,{},round_index=value)


if __name__ == "__main__":
    unittest.main()
