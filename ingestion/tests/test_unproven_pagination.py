"""Offline regression tests for exact unproven HTML pagination handoff."""
import copy
import tempfile
import unittest
from pathlib import Path

from vacature_ingestion.source_batch import (
    StopScan, routes_for, run_batch, report, task_url, initial_state,
)
from vacature_ingestion.source_recovery import (
    UNPROVEN_PAGINATION_REASON, UNPROVEN_PAGINATION_SOURCES,
    is_unproven_pagination_route,
)
from test_source_batch import FixtureReader, row, POLICY


def plan_for(sid, url, kind):
    return routes_for([row(sid, url, kind)], [], {**POLICY, "provider_chain": True})


def next_page(url):
    return b'<html><head><link rel="next" href="' + url.encode() + b'"></head><body><h1>Jobs</h1></body></html>'


class UnprovenPaginationTests(unittest.TestCase):
    def test_exact_unproven_routes_preserve_cursor_and_do_not_auto_resume(self):
        for sid, (url, kind) in UNPROVEN_PAGINATION_SOURCES.items():
            with self.subTest(sid=sid), tempfile.TemporaryDirectory() as tmp:
                plan = plan_for(sid, url, kind)
                task = plan["tasks"][0]
                self.assertTrue(is_unproven_pagination_route(task))
                nxt = url + "?page=2"
                reader = FixtureReader({url: next_page(nxt)})
                path = Path(tmp) / "checkpoint.json"
                st = run_batch(plan, path, reader=reader, workers=1, page_cap=6, resume_partial=True)
                item = st["tasks"][task["task_id"]]
                self.assertEqual((item["status"], item["reason"], item["cursor"], item["page"]),
                                 ("partial", UNPROVEN_PAGINATION_REASON, nxt, 2))
                self.assertEqual(len(item["pages"]), 1)
                self.assertFalse(item["pages"][0]["listing_content"])
                self.assertEqual(item["candidates"], [])
                self.assertEqual(run_batch(plan, path, reader=reader, resume_partial=True), st)
                self.assertEqual(reader.urls, [url])
                result = report(plan, st)
                s = result["sources"][0]
                self.assertEqual(s["status"], "unavailable")
                self.assertEqual(s["next_cursors"][0]["cursor"], nxt)
                a = s["controller_recovery"]
                self.assertEqual(a["route"], "chatgpt_browser_review_required")
                self.assertEqual(a["public_url"], url)
                self.assertFalse(a["automatic_fetch"])
                self.assertEqual(a["coverage_effect"], "none")
                self.assertEqual(result["coverage_claim"], "partial")
                self.assertEqual(result["verified_count"], 0)

    def test_positive_listing_continues_then_unproven_page_preserves_cursor(self):
        for sid, (url, kind) in UNPROVEN_PAGINATION_SOURCES.items():
            with self.subTest(sid=sid), tempfile.TemporaryDirectory() as tmp:
                p = plan_for(sid, url, kind); t = p["tasks"][0]
                nxt, third = url + "?page=2", url + "?page=3"
                reader = FixtureReader({url: next_page(nxt) +
                    b'<a href="https://example.com/jobs/1">WordPress Developer</a>',
                    nxt: next_page(third)})
                path = Path(tmp) / "checkpoint.json"
                st = run_batch(p, path, reader=reader, workers=1, page_cap=6, resume_partial=True)
                item = st["tasks"][t["task_id"]]
                self.assertEqual(reader.urls, [url, nxt])
                self.assertEqual(item["cursor"], third)
                self.assertEqual(len(item["candidates"]), 1)
                self.assertEqual(item["reason"], UNPROVEN_PAGINATION_REASON)
                result = report(p, st)
                self.assertEqual(result["sources"][0]["status"], "checked_content")
                self.assertFalse(result["sources"][0]["pagination_complete"])
                self.assertEqual(result["sources"][0]["next_cursors"][0]["cursor"], third)
                self.assertEqual(result["verified_count"], 0)

    def test_unknown_and_changed_routes_not_deferred(self):
        p = plan_for("unknown", "https://example.com/jobs", "job_board")
        t = p["tasks"][0]
        self.assertFalse(is_unproven_pagination_route(t))
        for sid, (url, kind) in UNPROVEN_PAGINATION_SOURCES.items():
            t = plan_for(sid, url, kind)["tasks"][0]
            for delta in ({"base_url": "https://example.com/jobs"},
                          {"source_ids": [sid, "other"]}, {"params": {"q": "wordpress"}},
                          {"kind": "rss"}, {"scope": "tenant_listing"}):
                self.assertFalse(is_unproven_pagination_route({**t, **delta}))
        with tempfile.TemporaryDirectory() as tmp:
            url = p["tasks"][0]["base_url"]
            nxt = url + "?page=2"
            reader = FixtureReader({url: next_page(nxt),
                                    nxt: b'<a href="/jobs/1">WordPress Developer</a>'})
            st = run_batch(p, Path(tmp) / "state.json", reader=reader)
            self.assertEqual(reader.urls, [url, nxt])
            self.assertEqual(len(report(p, st)["candidate_discovery"]), 1)

    def test_denial_has_precedence_and_no_browser_replay(self):
        for sid, (url, kind) in UNPROVEN_PAGINATION_SOURCES.items():
            for reason in ("http_403", "http_429", "robots_disallow", "connector_egress_dns_changed"):
                with self.subTest(sid=sid, reason=reason), tempfile.TemporaryDirectory() as tmp:
                    p = plan_for(sid, url, kind)
                    reader = FixtureReader({url: StopScan(reason)})
                    st = run_batch(p, Path(tmp) / "state.json", reader=reader)
                    s = report(p, st)["sources"][0]
                    self.assertEqual(s["status"], "blocked")
                    self.assertNotIn("public_url", s["controller_recovery"])
                    self.assertNotIn("next_cursors", s)
                    self.assertEqual(reader.urls, [url])


if __name__ == "__main__":
    unittest.main()
