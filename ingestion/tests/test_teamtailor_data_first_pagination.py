"""Teamtailor paging: isolated fixture tests, no network."""
import json
import tempfile
import unittest
from pathlib import Path
from xml.sax.saxutils import escape
from vacature_ingestion.current_discovery import data_first_plan
from vacature_ingestion.source_batch import (
    TEAMTAILOR_FEEDS, TEAMTAILOR_PAGE_SIZE, digest, parse_page,
    run_batch, task_url, teamtailor_paged, StopScan,
)
from test_current_discovery import config, TODAY
from test_source_batch import FixtureReader

SPECS = json.loads((Path(__file__).resolve().parents[1] / "source-specs.deploy.json").read_text())


def plan_for():
    plan = data_first_plan(config(), SPECS, today=TODAY)
    plan["tasks"] = [t for t in plan["tasks"] if teamtailor_paged(t)]
    plan["plan_sha256"] = digest({k: v for k, v in plan.items() if k != "plan_sha256"})
    return plan


def feed(task, numbers, *, channel=None, duplicate_link=False, guid=True):
    name = TEAMTAILOR_FEEDS[task["base_url"]][1] if channel is None else channel
    base = task["base_url"].removesuffix("/jobs.rss")
    rows = []
    for n in numbers:
        role = 1 if duplicate_link else n
        rows.append("<item><title>WordPress Developer</title>"
                    + (f"<guid>job-{n}</guid>" if guid else "")
                    + f"<link>{base}/jobs/{role}-developer</link>"
                    + "<description>WordPress PHP</description></item>")
    return ("<rss><channel><title>" + escape(name) + "</title>" + "".join(rows)
            + "</channel></rss>").encode()


def url(task, offset):
    return task["base_url"] + f"?per_page={TEAMTAILOR_PAGE_SIZE}&offset={offset}"


class TeamtailorDataFirstPaginationTests(unittest.TestCase):
    def test_exact_three_routes_plan(self):
        full = data_first_plan(config(), SPECS, today=TODAY)
        self.assertEqual(len(full["tasks"]), 41)
        self.assertEqual(len(full["sources"]), 25)
        tasks = plan_for()["tasks"]
        self.assertEqual({t["base_url"] for t in tasks}, set(TEAMTAILOR_FEEDS))
        self.assertFalse(teamtailor_paged(dict(tasks[0], source_ids=["teamtailor"])))
        self.assertFalse(teamtailor_paged(dict(tasks[0], params={})))

    def test_all_routes_full_short_empty_pages(self):
        p = plan_for()
        responses = {}
        for t in p["tasks"]:
            responses.update({url(t, 0): feed(t, range(1, 21)),
                              url(t, 20): feed(t, [21, 22]),
                              url(t, 22): feed(t, [])})
        reader = FixtureReader(responses)
        with tempfile.TemporaryDirectory() as td:
            result = run_batch(p, Path(td) / "checkpoint.json", reader=reader,
                               page_cap=6, workers=1)
        for t in p["tasks"]:
            s = result["tasks"][t["task_id"]]
            self.assertEqual(s["status"], "complete_query")
            self.assertEqual([x["record_count"] for x in s["pages"]], [20, 2, 0])
            self.assertEqual(len(s["teamtailor_ids"]), 22)
            self.assertEqual(len(s["teamtailor_roles"]), 22)
            self.assertIsNone(s["cursor"])
            self.assertEqual(len(s["candidates"]), 22)
            self.assertTrue(all(c["verification_status"] == "discovery_only" for c in s["candidates"]))
        self.assertEqual(len(reader.urls), 9)

    def test_resume_exact_cursor(self):
        p = plan_for()
        t = p["tasks"][0]
        p["tasks"] = [t]
        p["plan_sha256"] = digest({k: v for k, v in p.items() if k != "plan_sha256"})
        reader = FixtureReader({url(t, 0): feed(t, [1, 2]), url(t, 2): feed(t, [])})
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "checkpoint.json"
            s = run_batch(p, cp, reader=reader, page_cap=1)["tasks"][t["task_id"]]
            self.assertEqual(s["status"], "partial")
            self.assertEqual(s["cursor"], 2)
            s = run_batch(p, cp, reader=reader, page_cap=1, resume_partial=True)["tasks"][t["task_id"]]
        self.assertEqual(s["status"], "complete_query")
        self.assertEqual(reader.urls, [url(t, 0), url(t, 2)])

    def test_empty_wrong_channel_oversize_missing_guid(self):
        t = plan_for()["tasks"][0]
        state = {"page": 1, "cursor": None, "page_keys": [], "pages": []}
        result = parse_page(t, url(t, 0), feed(t, []), {"status": 200}, state)
        self.assertFalse(result["complete"])
        self.assertIsNone(result["next"])
        for bad in (feed(t, [], channel="Wrong"), feed(t, range(1, 22)),
                    feed(t, [1], guid=False)):
            with self.assertRaises(ValueError):
                parse_page(t, url(t, 0), bad, {"status": 200}, state)

    def test_overlap_and_duplicate_link(self):
        t = plan_for()["tasks"][0]
        s = {"page": 2, "cursor": 1, "page_keys": [], "pages": [{"record_count": 1}],
             "teamtailor_ids": ["job-1"],
             "teamtailor_roles": [t["base_url"].split("://")[1].removesuffix("/jobs.rss") + "/jobs/1-developer"]}
        for raw in (feed(t, [1, 2]), feed(t, [2, 3], duplicate_link=True)):
            with self.assertRaisesRegex(StopScan, "teamtailor_overlapping_page"):
                parse_page(t, url(t, 1), raw, {"status": 200}, s)

    def test_legacy_checkpoint_no_invented_offset(self):
        t = plan_for()["tasks"][0]
        for s in ({"cursor": None, "pages": [{"record_count": 3}]},
                  {"cursor": 3, "pages": [{"record_count": 3}]},
                  {"cursor": 10, "pages": [{"record_count": 3}]}):
            with self.assertRaises(ValueError):
                task_url(t, s)
