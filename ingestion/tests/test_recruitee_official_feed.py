"""Exact source and read-only discovery tests for the public Recruitee feed."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vacature_ingestion.recruitee_public import CAREERS, FEED, KIND, SOURCE
from vacature_ingestion.source_batch import candidate, parse_page, report, routes_for, run_batch


META = {"status": 200, "content_type": "text/xml; charset=utf-8"}
STATE = {"page": 1, "cursor": None, "page_keys": []}
ROW = {"source_id": SOURCE, "source_name": "All Your BI", "source_type": "employer_direct",
       "base_url": CAREERS, "access_mode": "official_careers", "status": "active"}
POLICY = {"max_posting_age_days": 14, "target_role_families": "wordpress_ecosystem", "provider_chain": True}
REC = b"""<offer><id>1</id><title>Senior UX/UI Designer</title>
<careers_url>https://allyourbi.recruitee.com/o/ux-designer-demo</careers_url>
<apply_url>https://external.invalid/not-the-careers-page</apply_url>
<country_code>NL</country_code><remote>true</remote><hybrid>false</hybrid><on_site>false</on_site>
<salary><min>85000</min><max>112000</max><currency>EUR</currency><period>yearly</period></salary>
<published_at>2026-12-07 22:48:27 UTC</published_at><updated_at>2026-12-11 11:00:00 UTC</updated_at>
<description>Design an accessible product.</description><mailbox_email>do-not-store@example.invalid</mailbox_email>
</offer>"""


class OfficialRecruiteeFeedTests(unittest.TestCase):
    def setUp(self):
        self.plan = routes_for([ROW], [], POLICY)
        self.task, = self.plan["tasks"]

    def parse(self, body):
        return parse_page(self.task, FEED, body, META, STATE)

    def test_exact_public_route_only(self):
        self.assertEqual(self.task["kind"], KIND)
        self.assertEqual(self.task["base_url"], FEED)
        for changed in ({"status": "retired"}, {"base_url": "https://other.recruitee.com/jobs"},
                        {"source_type": "ats"}, {"access_mode": "manual"}):
            with self.subTest(changed=changed):
                other = dict(ROW, source_id="other-company", base_url="https://example.org/careers")
                tasks = routes_for([other, dict(ROW, **changed)], [], POLICY)["tasks"]
                self.assertFalse(any(t["base_url"] == FEED or SOURCE in t["source_ids"] for t in tasks))

    def test_ux_title_discovery_and_safe_fields(self):
        result = self.parse(b"<offers>"+REC+b"</offers>")
        self.assertTrue(result["complete"])
        self.assertEqual(result["records"], 1)
        c, = result["candidates"]
        self.assertEqual(c["url"], "https://allyourbi.recruitee.com/o/ux-designer-demo")
        self.assertEqual(c["employer"], "All Your BI")
        self.assertEqual(c["location_hint"], "Remote Netherlands")
        self.assertEqual(c["provider_date"], "2026-12-07")
        self.assertEqual(c["salary_hint"], "EUR 85000–112000/year (provider range)")
        self.assertEqual(c["verification_status"], "discovery_only")
        self.assertNotIn("external.invalid", str(c))
        self.assertNotIn("do-not-store", str(c))

    def test_empty_is_proven_only_for_this_feed(self):
        class Reader:
            def get(self, url):
                assert url == FEED
                return META, b"<offers/>"
        with TemporaryDirectory() as d:
            r = report(self.plan, run_batch(self.plan, Path(d)/"check.json", reader=Reader()))
        row, = r["sources"]
        self.assertEqual(row["reason"], "official_no_active_hiring_statement_observed")
        self.assertEqual(row["official_no_hiring_observations"][0]["evidence_kind"], "validated_empty_xml_offers")
        self.assertEqual(r["verified_count"], 0)

    def test_invalid_or_mismatched_public_feeds_never_report_empty(self):
        for xml in (b"<hash><offers/></hash>", b"<offers><entry/></offers>",
                    b"<offers>"+REC+REC+b"</offers>",
                    b"<offers>"+REC.replace(b"allyourbi.recruitee.com/o/", b"other.recruitee.com/o/")+b"</offers>",
                    b"<?xml version='1.0'?><!DOCTYPE offers><offers/>"):
            with self.subTest(xml=xml):
                with self.assertRaises(ValueError):
                    self.parse(xml)

    def test_unrelated_and_open_application_not_surfaced(self):
        opened = REC.replace(b"Senior UX/UI Designer", b"Open application")
        unrelated = REC.replace(b"Senior UX/UI Designer", b"Engineering Manager")
        for xml,n in ((opened,0),(unrelated,1)):
            result = self.parse(b"<offers>"+xml+b"</offers>")
            self.assertEqual(result["candidates"], [])
            self.assertEqual(result["records"],n)

    def test_hybrid_not_relabelled_as_remote(self):
        result = self.parse(b"<offers>"+REC.replace(b"<hybrid>false", b"<hybrid>true")+b"</offers>")
        self.assertEqual(result["candidates"][0]["location_hint"], "Hybrid Netherlands")

    def test_greenhouse_first_date_not_updated_date(self):
        task = {"kind":"greenhouse","base_url":"https://boards-api.greenhouse.io/v1/boards/example/jobs",
                "source_ids":["greenhouse"]}
        row = {"id":123,"title":"WordPress Developer","absolute_url":"https://boards.greenhouse.io/example/jobs/123",
               "first_published":"2026-04-01T08:00:00Z","updated_at":"2026-12-11T08:00:00Z"}
        value = candidate(row,task)
        self.assertEqual(value["provider_date"], "2026-04-01")
        self.assertEqual(value["verification_status"], "discovery_only")
        self.assertFalse(candidate({k:v for k,v in row.items() if k!="first_published"},task)["provider_date"])
