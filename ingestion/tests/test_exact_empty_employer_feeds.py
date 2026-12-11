from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vacature_ingestion.source_batch import report, routes_for, run_batch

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
