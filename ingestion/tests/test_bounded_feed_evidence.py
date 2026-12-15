"""WPMU employer-list cross-check and bounded-feed handoff; no network."""
import json
import tempfile
import unittest
from pathlib import Path
from vacature_ingestion.source_batch import (
    EXPLICIT_FEED_SOURCES, FeedContractError, StopScan, WPMU_FEED, WPMU_LISTING,
    run_batch, task_continuation, task_url, initial_state, report,
)
from test_explicit_feed_repair import plan_for, SPECS
from test_current_discovery import config, TODAY
from vacature_ingestion.current_discovery import data_first_plan
from test_source_batch import FixtureReader


def rss(roles):
    return ("<rss><channel><title>Jobs – WPMU DEV – Your All-in-One WordPress Platform</title>" +
            "".join(f"<item><title>WordPress Developer {n}</title><guid>role-{n}</guid>"
                    f"<link>https://wpmudev.com/career/role-{n}/</link>"
                    "<description>WordPress PHP</description></item>" for n in roles)
            + "</channel></rss>").encode()


def html(roles):
    return ('<div class="dev-jobs__items">' +
            "".join(f'<div class="dev-jobs__item"><a class="dev-jobs__item-link" href="/career/role-{n}/"></a>'
                    f'<div><h4>WordPress Developer {n}</h4></div></div>' for n in roles)
            + '</div>').encode()


class Reader(FixtureReader):
    def get(self, url):
        meta, raw = super().get(url)
        return {**meta, "content_type": "text/html" if url == WPMU_LISTING else "application/rss+xml"}, raw


class BoundedFeedTests(unittest.TestCase):
    def scan(self, body, feed_roles=(1, 2), page_cap=6):
        p = plan_for(WPMU_FEED)
        t = p["tasks"][0]
        reader = Reader({WPMU_FEED: rss(feed_roles), WPMU_LISTING: body})
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "checkpoint.json"
            s = run_batch(p, cp, reader=reader, page_cap=page_cap)
            if page_cap == 1:
                self.assertEqual(s["tasks"][t["task_id"]]["cursor"], WPMU_LISTING)
                s = run_batch(p, cp, reader=reader, page_cap=1, resume_partial=True)
            first = s["tasks"][t["task_id"]]
            again = run_batch(p, cp, reader=reader, resume_partial=True)["tasks"][t["task_id"]]
        self.assertEqual(first, again)
        self.assertEqual(first["status"], "partial")
        self.assertIsNone(first["cursor"])
        self.assertEqual(reader.urls, [WPMU_FEED, WPMU_LISTING])
        return first

    def test_exact_match_stays_bounded(self):
        s = self.scan(html([1, 2]), page_cap=1)
        w = s["pages"][1]["wpmu_listing_witness"]
        self.assertTrue(w["exact_roles_matched"])
        self.assertFalse(w["catalogue_complete"])
        self.assertEqual(s["reason"], "wpmu_visible_listing_matches_feed")
        self.assertEqual(len(s["candidates"]), 2)

    def test_missing_feed_role_is_recovered_once_and_retained(self):
        s = self.scan(html([2, 3]))
        w = s["pages"][1]["wpmu_listing_witness"]
        self.assertEqual(w["additional_visible_roles"], 1)
        self.assertEqual(w["feed_roles_not_visible"], 1)
        self.assertFalse(w["exact_roles_matched"])
        self.assertEqual(s["reason"], "wpmu_visible_listing_differs_from_feed")
        self.assertEqual({r["url"] for r in s["candidates"]}, {
            "https://wpmudev.com/career/role-1/", "https://wpmudev.com/career/role-2/",
            "https://wpmudev.com/career/role-3/"})
        recovered = next(r for r in s["candidates"] if r["url"].endswith("role-3/"))
        self.assertEqual(recovered["listing_evidence"]["response_url"], WPMU_LISTING)
        self.assertEqual(recovered["verification_status"], "discovery_only")

    def test_invalid_or_hidden_card_does_not_promote_candidate(self):
        for body in (html([1, 2, 3]).replace(b'<div class="dev-jobs__item">', b'<div hidden class="dev-jobs__item">', 1),
                     html([1, 2]) + b'<a href="/career/role-3/">Unbound role</a>',
                     b"<html>No current roles</html>"):
            with self.subTest(body=body):
                s = self.scan(body)
                self.assertFalse(s["pages"][1]["wpmu_listing_witness"]["usable"])
                self.assertEqual(len(s["candidates"]), 2)

    def test_denial_or_timeout_preserves_feed(self):
        for error in (StopScan("robots_disallow"), TimeoutError("fixture")):
            with self.subTest(error=error):
                s = self.scan(error)
                self.assertEqual(len(s["pages"]), 1)
                self.assertEqual(len(s["candidates"]), 2)

    def test_exact_checkpoint_required(self):
        t = plan_for(WPMU_FEED)["tasks"][0]
        with self.assertRaises(FeedContractError):
            task_url(t, {"cursor": WPMU_LISTING, "pages": []})

    def test_source_specific_limitations_do_not_grant_access(self):
        p = data_first_plan(config(), SPECS, today=TODAY)
        st = initial_state(p)
        for t in p["tasks"]:
            s = st["tasks"][t["task_id"]]
            s.update(status="complete_query")
            if t["base_url"] in {WPMU_FEED, "https://trulyremotework.com/feed.json",
                                 "https://authenticjobs.com/job-feed.xml"} or (
                                     EXPLICIT_FEED_SOURCES.get(t["base_url"]) == ("rss", "we-work-remotely")):
                s.update(status="partial", reason="bounded_feed_or_unproven_listing_end")
            if t["base_url"] == "https://syde.jobs.personio.com/xml":
                s.update(status="partial", reason="bounded_feed_or_unproven_listing_end",
                         pages=[{"empty_employer_feed": {"evidence_kind": "empty_validated_personio_xml"}}])
        x = task_continuation(p, st)
        self.assertEqual(x["counts"], {"complete": 33, "unproven_listing_end_no_cursor": 8})
        self.assertEqual(sum("required_evidence" in r for r in x["items"]), 8)
        self.assertFalse(x["automatic_fetch"])

    def test_blocked_status_cannot_resume_even_with_stale_page_budget_reason(self):
        p = plan_for(WPMU_FEED)
        t = p["tasks"][0]
        st = initial_state(p)
        st["tasks"][t["task_id"]].update(status="blocked",
            reason="page_budget_reached_cursor_preserved", cursor=WPMU_LISTING)
        reader = Reader({})
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "checkpoint.json"
            cp.write_text(json.dumps(st))
            run_batch(p, cp, reader=reader, resume_partial=True)
        self.assertEqual(reader.urls, [])
