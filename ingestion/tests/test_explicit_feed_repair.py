"""Exact Servebolt alias and provider-supplied feed continuation."""
import json
import tempfile
import unittest
from pathlib import Path
from xml.sax.saxutils import escape

from vacature_ingestion.current_discovery import data_first_plan
from vacature_ingestion.source_batch import (
    EXPLICIT_FEED_SOURCES, FeedContractError, StopScan, digest,
    explicit_feed_task, parse_page, run_batch, task_url,
)
from test_current_discovery import config, TODAY
from test_source_batch import FixtureReader
from test_teamtailor_data_first_pagination import feed, url

SPECS = json.loads((Path(__file__).resolve().parents[1] / "source-specs.deploy.json").read_text())
META = {"status": 200}


def plan_for(base):
    p = data_first_plan(config(), SPECS, today=TODAY)
    p["tasks"] = [t for t in p["tasks"] if t["base_url"] == base]
    assert len(p["tasks"]) == 1
    p["plan_sha256"] = digest({k: v for k, v in p.items() if k != "plan_sha256"})
    return p


def state():
    return {"page": 1, "cursor": None, "pages": [], "page_keys": []}


def rss(base, number=1, following=None, title="WordPress Jobs"):
    link = "" if following is None else ('<atom:link rel="next" href="' + escape(following, {'"': '&quot;'}) + '"/>')
    item = (f"<item><title>WordPress Developer</title><guid>job-{number}</guid>"
            f"<link>https://jobs.wordpress.net/job/fixture-{number}/</link>"
            "<description>WordPress PHP</description></item>")
    return (f'<rss xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{title}</title>'
            + link + item + "</channel></rss>").encode()


def jf(number, **extra):
    return json.dumps({"version": "https://jsonfeed.org/version/1.1",
                       "items": [{"id": str(number), "title": "WordPress Developer",
                                  "url": f"https://trulyremotework.com/jobs/fixture-{number}",
                                  "content_text": "WordPress PHP"}], **extra}).encode()


class ExplicitFeedRepairTests(unittest.TestCase):
    def test_servebolt_exact_brand_alias_and_empty_tail(self):
        base = "https://careers.servebolt.com/jobs.rss"
        p = plan_for(base)
        t = p["tasks"][0]
        reader = FixtureReader({url(t, 0): feed(t, [1, 2], channel="Servebolt.com"),
                                url(t, 2): feed(t, [], channel="Servebolt.com")})
        with tempfile.TemporaryDirectory() as td:
            s = run_batch(p, Path(td) / "checkpoint.json", reader=reader)["tasks"][t["task_id"]]
        self.assertEqual(s["status"], "complete_query")
        self.assertEqual([x["record_count"] for x in s["pages"]], [2, 0])
        self.assertEqual(len(s["candidates"]), 2)
        self.assertTrue(all(c["employer"] == "Servebolt" for c in s["candidates"]))
        self.assertEqual(reader.urls, [url(t, 0), url(t, 2)])

    def test_servebolt_other_title_and_external_role_rejected(self):
        t = plan_for("https://careers.servebolt.com/jobs.rss")["tasks"][0]
        with self.assertRaisesRegex(FeedContractError, "teamtailor_channel_identity"):
            parse_page(t, url(t, 0), feed(t, [1], channel="Other Servebolt"), META, state())
        raw = feed(t, [1], channel="Servebolt.com").replace(b"careers.servebolt.com", b"elsewhere.example.org")
        with self.assertRaisesRegex(FeedContractError, "teamtailor_invalid_role_link"):
            parse_page(t, url(t, 0), raw, META, state())

    def test_exact_thirteen_routes(self):
        p = data_first_plan(config(), SPECS, today=TODAY)
        self.assertEqual({t["base_url"] for t in p["tasks"] if explicit_feed_task(t)}, set(EXPLICIT_FEED_SOURCES))
        self.assertEqual(len(p["tasks"]), 41)
        self.assertEqual(len(p["sources"]), 25)

    def test_rss_publisher_cursor_resume_no_catalog_claim(self):
        base = "https://jobs.wordpress.net/job_category/development/feed/"
        p = plan_for(base)
        t = p["tasks"][0]
        nxt = base + "?paged=2"
        reader = FixtureReader({base: rss(base, following=nxt), nxt: rss(base, number=2)})
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "checkpoint.json"
            first = run_batch(p, cp, reader=reader, page_cap=1)["tasks"][t["task_id"]]
            self.assertEqual(first["cursor"], nxt)
            self.assertEqual(first["reason"], "page_budget_reached_cursor_preserved")
            end = run_batch(p, cp, reader=reader, page_cap=1, resume_partial=True)["tasks"][t["task_id"]]
        self.assertEqual(reader.urls, [base, nxt])
        self.assertEqual(end["status"], "partial")
        self.assertIsNone(end["cursor"])
        self.assertEqual(len(end["pages"]), 2)

    def test_jsonfeed_explicit_next_url_only(self):
        base = "https://trulyremotework.com/feed.json"
        p = plan_for(base)
        t = p["tasks"][0]
        nxt = base + "?page=2"
        reader = FixtureReader({base: jf(1, next_url=nxt), nxt: jf(2)})
        with tempfile.TemporaryDirectory() as td:
            s = run_batch(p, Path(td) / "checkpoint.json", reader=reader)["tasks"][t["task_id"]]
        self.assertEqual(reader.urls, [base, nxt])
        self.assertEqual(s["status"], "partial")
        self.assertEqual(len(s["candidates"]), 2)
        self.assertIsNone(s["cursor"])

    def test_bad_cursor_never_sent(self):
        base = "https://trulyremotework.com/feed.json"
        t = plan_for(base)["tasks"][0]
        for nxt in ("https://elsewhere.example.org/feed.json?page=2", "https://trulyremotework.com/jobs?page=2",
                    base + "?api_key=abc", base + "?page=2&page=3", base + "?category=other",
                    base + "?page=", base, "http://trulyremotework.com/feed.json?page=2"):
            with self.subTest(nxt=nxt), self.assertRaises((FeedContractError, StopScan)):
                parse_page(t, base, jf(1, next_url=nxt), META, state())
        with self.assertRaises((FeedContractError, StopScan)):
            task_url(t, {"cursor": "https://elsewhere.example.org/feed.json?page=2"})

    def test_missing_next_is_not_replayed_and_complete_not_inferred(self):
        base = "https://trulyremotework.com/feed.json"
        p = plan_for(base)
        t = p["tasks"][0]
        reader = FixtureReader({base: jf(1)})
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "checkpoint.json"
            s = run_batch(p, cp, reader=reader)["tasks"][t["task_id"]]
            again = run_batch(p, cp, reader=reader, resume_partial=True)["tasks"][t["task_id"]]
        self.assertEqual(reader.urls, [base])
        self.assertEqual(s["status"], "partial")
        self.assertEqual(s, again)
