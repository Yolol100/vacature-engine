from email.utils import formatdate
from pathlib import Path
from time import time
from tempfile import TemporaryDirectory
from unittest import TestCase

from vacature_ingestion.source_batch import (
    SYDE_FEED, SYDE_LISTING, StopScan, report, routes_for, run_batch, task_continuation,
)

EURL = "https://elementor.careers/wp-json/wp/v2/internal-jobs"
SURL = "https://syde.jobs.personio.com/xml"
CONFIG = {"max_posting_age_days": 14, "target_role_families": "wordpress_ecosystem", "provider_chain": True}


def row(sid,url,kind="employer_direct"):
    return dict(source_id=sid,source_name=sid,base_url=url, source_type=kind,
                access_mode="official_careers" if kind=="employer_direct" else "official_ats",status="active")


class ScopedEmptyTests(TestCase):
    def run_fixture(self, rows, specs, meta, data):
        plan=routes_for(rows,specs,CONFIG)
        class Reader:
            calls = 0

            def get(self, _url):
                self.calls += 1
                return meta,data
        reader = Reader()
        with TemporaryDirectory() as path:
            result=report(plan,run_batch(plan,Path(path)/"state.json",reader=reader))
        self.assertEqual(reader.calls,1)
        self.assertEqual(result["verified_count"],0)
        return {x["source_id"]:x for x in result["sources"]}

    def test_elementor_requires_exact_public_feed_and_zero_pages(self):
        meta={"status":200,"content_type":"application/json; charset=UTF-8","x_wp_total_pages":"0"}
        rows=[row("company-elementor",EURL)]
        result=self.run_fixture(rows,[],meta,b"[]")["company-elementor"]
        self.assertEqual(result["listing_outcome"],"empty_scoped_feed")
        self.assertEqual(result["empty_feed_observation"]["scope"],"public_internal_jobs_feed")
        self.assertFalse(result["pagination_complete"])
        uncertain=self.run_fixture(rows,[],dict(meta,x_wp_total_pages=None),b"[]")["company-elementor"]
        self.assertEqual(uncertain["listing_outcome"],"listing_unconfirmed")
        bad=self.run_fixture(rows,[],meta,b'{"error":"blocked"}')["company-elementor"]
        self.assertNotEqual(bad["listing_outcome"],"empty_scoped_feed")

    def test_cobound_personio_is_not_empty_from_one_english_feed(self):
        rows=[row("personio","https://www.personio.com/","ats"),row("company-syde","https://syde.com/career/")]
        specs=[dict(source_id="personio",adapter="personio",account="syde",
                    options={"registry_source_id":"company-syde","language":"en"})]
        meta={"status":200,"content_type":"text/xml"}
        result=self.run_fixture(rows,specs,meta,b"<workzag-jobs/>")
        self.assertEqual(result["company-syde"]["listing_outcome"],"empty_scoped_feed")
        self.assertEqual(result["company-syde"]["empty_feed_observation"]["scope"],"public_english_employer_feed")
        self.assertFalse(result["company-syde"]["pagination_complete"])
        self.assertEqual(result["personio"]["listing_outcome"],"listing_unconfirmed")
        self.assertNotIn("empty_feed_observation",result["personio"])

    def test_xml_error_or_having_a_record_never_implies_zero(self):
        rows=[row("personio","https://www.personio.com/","ats"),row("company-syde","https://syde.com/career/")]
        specs=[dict(source_id="personio",adapter="personio",account="syde",
                    options={"registry_source_id":"company-syde","language":"en"})]
        for raw in (b"<error/>",b"<workzag-jobs>temporarily unavailable</workzag-jobs>",
                    b"<workzag-jobs><position><id>1</id><name>Designer</name></position></workzag-jobs>"):
            result=self.run_fixture(rows,specs,{"status":200,"content_type":"text/xml"},raw)
            self.assertNotEqual(result["company-syde"]["listing_outcome"],"empty_scoped_feed")


class SydeCurrentWitnessTests(TestCase):
    BOARD = (b'<!doctype html><html lang="en"><head><title>Jobs at Syde GmbH</title>'
             b'</head><body><main><h1>Open positions</h1>'
             b'<p>No open positions at the moment</p></main></body></html>')

    def scan(self, board, *, board_age=None, page_cap=6, feed_age=None):
        rows = [row("personio", "https://www.personio.com/", "ats"),
                row("company-syde", "https://syde.com/career/")]
        specs = [dict(source_id="personio", adapter="personio", account="syde",
                      options={"registry_source_id": "company-syde", "language": "en"})]
        plan = routes_for(rows, specs, CONFIG)
        calls = []
        date = formatdate(time(), usegmt=True)
        class Reader:
            def get(self, url):
                calls.append(url)
                if url == SYDE_FEED:
                    return {"status": 200, "content_type": "text/xml", "date": date,
                            "age": feed_age}, b"<workzag-jobs/>"
                if url != SYDE_LISTING:
                    raise AssertionError("Unexpected URL: " + url)
                if isinstance(board, Exception):
                    raise board
                return {"status": 200, "content_type": "text/html", "date": date,
                        "age": board_age}, board
        reader = Reader()
        with TemporaryDirectory() as path:
            cp = Path(path) / "state.json"
            state = run_batch(plan, cp, reader=reader, page_cap=page_cap)
            if page_cap == 1 and feed_age is None:
                self.assertEqual(next(iter(state["tasks"].values()))["cursor"], SYDE_LISTING)
                state = run_batch(plan, cp, reader=reader, page_cap=1, resume_partial=True)
            again = run_batch(plan, cp, reader=reader, resume_partial=True)
        self.assertEqual(state, again)
        self.assertEqual(calls, [SYDE_FEED] if feed_age is not None else [SYDE_FEED, SYDE_LISTING])
        return (next(iter(state["tasks"].values())), report(plan, state),
                task_continuation(plan, state))

    def test_exact_fresh_english_confirmation_completes_only_scoped_query(self):
        state, result, continuation = self.scan(self.BOARD, page_cap=1)
        self.assertEqual(state["status"], "complete_query")
        self.assertEqual(state["reason"], "syde_empty_english_feed_confirmed")
        self.assertIsNone(state["cursor"])
        self.assertEqual(continuation["counts"], {"complete": 1})
        self.assertEqual(result["verified_count"], 0)
        sources = {r["source_id"]: r for r in result["sources"]}
        employer = sources["company-syde"]
        self.assertEqual(employer["listing_outcome"], "empty_scoped_feed")
        self.assertFalse(employer["pagination_complete"])
        self.assertEqual(employer["empty_feed_observation"]["scope"], "public_english_employer_feed")
        witness = employer["syde_listing_witnesses"][0]
        self.assertTrue(witness["confirmed"])
        self.assertFalse(witness["employer_exclusion"])
        self.assertEqual(witness["feed_body_sha256"], state["pages"][0]["body_sha256"])
        self.assertFalse(sources["personio"]["pagination_complete"])
        self.assertNotIn("syde_listing_witnesses", sources["personio"])

    def test_conflicting_hidden_wrong_language_or_wrong_identity_stays_partial(self):
        for body in (
            self.BOARD.replace(b"<p>", b"<p hidden>"),
            self.BOARD.replace(b"<p>", b'<p class="d-none">'),
            self.BOARD.replace(b'lang="en"', b'lang="de"'),
            self.BOARD.replace(b"Syde GmbH", b"Other Employer"),
            self.BOARD.replace(b"</main>", b'<a href="/job/123">Active role</a></main>'),
            self.BOARD.replace(b"</main>", b'<a rel="next" href="?page=2">Next</a></main>'),
            self.BOARD.replace(b"</main>", b"<h2>Engineering - 1 position</h2></main>"),
            self.BOARD.replace(b"</main>", b"<h2>2 open positions</h2></main>"),
            self.BOARD.replace(b"</main>", b"<p>3 vacancies</p></main>"),
            self.BOARD.replace(b"</main>", b"<p>Open positions: 2</p></main>"),
            self.BOARD.replace(b"</main>", b"<p>Available roles (4)</p></main>"),
            self.BOARD.replace(b"</main>", b'<script type="application/ld+json">{"@type":"JobPosting"}</script></main>'),
        ):
            with self.subTest(body=body):
                state, _, continuation = self.scan(body)
                self.assertEqual(state["status"], "partial")
                self.assertIsNone(state["cursor"])
                self.assertFalse(state["pages"][1]["syde_listing_witness"]["confirmed"])
                self.assertEqual(continuation["items"][0]["required_evidence"],
                                 "current_official_employer_confirmation_empty_language_feed")

    def test_denial_timeout_and_challenge_preserve_feed_without_replay(self):
        for error in (StopScan("robots_disallow"), TimeoutError("fixture"),
                      b"<html>Verify you are human</html>"):
            with self.subTest(error=error):
                state, _, _ = self.scan(error)
                self.assertEqual(state["status"], "partial")
                self.assertEqual(len(state["pages"]), 1)
                self.assertIsNone(state["cursor"])
                self.assertEqual(state["pages"][0]["empty_employer_feed"]["source_id"], "company-syde")

    def test_stale_board_never_completes(self):
        state, _, _ = self.scan(self.BOARD, board_age="1200")
        self.assertEqual(state["status"], "partial")
        self.assertFalse(state["pages"][1]["syde_listing_witness"]["fresh_responses"])

    def test_stale_empty_feed_does_not_fetch_board(self):
        state, _, continuation = self.scan(self.BOARD, feed_age="1200")
        self.assertEqual(state["status"], "partial")
        self.assertEqual(len(state["pages"]), 1)
        self.assertIsNone(state["cursor"])
        self.assertEqual(continuation["items"][0]["required_evidence"],
                         "current_official_employer_confirmation_empty_language_feed")
