"""Synthetic regression checks for the second data-first source conversion."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.source_batch import (
    FOURDAY_API, FOURDAY_SOURCE, PublicReader, StopScan, parse_page,
    routes_for, task_url, run_batch, report,
)
from vacature_ingestion.recruitee_public import SHOPWARE_SOURCE, SHOPWARE_CAREERS, SHOPWARE_FEED
from test_source_batch import row, FixtureReader
from test_current_discovery import config
from vacature_ingestion.current_discovery import registered_plan

STATE = {"page":1,"cursor":None,"page_keys":[]}
XML = {"status":200,"content_type":"text/xml"}
JSON = {"status":200,"content_type":"application/json"}


def plan(rows):
    return registered_plan(rows, [], config())


def fourday():
    return row(FOURDAY_SOURCE,"https://4dayweek.io/jobs","job_board","public_web+account_optional")


def item(i=1, **kwargs):
    slug = "fixture-role-"+str(i)
    return {"id":str(i),"slug":slug,"title":"WordPress Developer",
            "description":"WordPress, PHP, ACF and WooCommerce.",
            "url":"https://4dayweek.io/job/"+slug,
            "company":{"name":"Fixture Employer"},"posted_at":"2026-12-10T12:00:00Z",
            "work_arrangement":"remote","locations":[{"country":"Netherlands"}],
            "salary_min":3600000,"salary_currency":"EUR","salary_period":"year",**kwargs}


def payload(records, page=1,total=None,has_more=False):
    return json.dumps({"data":records,"page":page,"limit":25,
                       "total":len(records) if total is None else total,
                       "has_more":has_more}).encode()


class DataRouteAuditTests(unittest.TestCase):
    def setUp(self):
        self.task=next(t for t in plan([fourday()])["tasks"] if t["params"]["q"]=="wordpress")
        self.url=task_url(self.task,STATE)

    def test_api_query_keeps_raw_cents_and_unverified_date(self):
        result=parse_page(self.task,self.url,payload([item()]),JSON,STATE)
        self.assertTrue(result["complete"])
        c,=result["candidates"]
        self.assertEqual(c["employer"],"Fixture Employer")
        self.assertEqual(c["listing_evidence"]["provider_fields"]["salary_min"],3600000)
        self.assertEqual(c["listing_evidence"]["provider_fields"]["salary_currency"],"EUR")
        self.assertEqual(c["verification_status"],"discovery_only")
        self.assertIsNone(c["apply_url_hint"])
        self.assertEqual(c["provider_date"],"2026-12-10T12:00:00Z")

    def test_nullable_company_does_not_discard_valid_page_or_invent_employer(self):
        result=parse_page(self.task,self.url,payload([item(),item(2,company=None)]),JSON,STATE)
        self.assertEqual(result["records"],2)
        self.assertEqual(len(result["candidates"]),2)
        self.assertEqual(result["candidates"][1]["employer"],"")
        self.assertEqual(result["candidates"][1]["verification_status"],"discovery_only")
        self.assertEqual(result["candidates"][0]["employer"],"Fixture Employer")
        with self.assertRaises(ValueError):
            parse_page(self.task,self.url,payload([item(company="not-an-object")]),JSON,STATE)

    def test_api_pagination_and_repeat_guard(self):
        first=payload([item(i) for i in range(1,26)],total=26,has_more=True)
        a=parse_page(self.task,self.url,first,JSON,STATE)
        self.assertEqual(a["next"],2)
        state={"page":2,"cursor":2,"page_keys":[a["page_key"]]}
        next_url=task_url(self.task,state)
        b=parse_page(self.task,next_url,payload([item(26)],page=2,total=26),JSON,state)
        self.assertTrue(b["complete"])
        self.assertIsNone(b["next"])
        with self.assertRaises(StopScan):
            parse_page(self.task,next_url,payload([item(i) for i in range(1,26)],
                       page=2,total=50),JSON,state)

    def test_api_rejects_foreign_link_duplicate_and_inconsistent_page(self):
        for raw in (payload([item(url="https://foreign.example/jobs/1")]),
                    payload([item(),item()]),
                    payload([item()],total=2),
                    payload([item()],page=2),
                    payload([item()],total=5,has_more=True)):
            with self.subTest(raw=raw[:100]),self.assertRaises(ValueError):
                parse_page(self.task,self.url,raw,JSON,STATE)
        with self.assertRaises(ValueError):
            parse_page(dict(self.task,source_ids=["other"]),self.url,payload([item()]),JSON,STATE)

    def test_no_automated_html_for_restricted_host(self):
        p=plan([row("alias","https://4dayweek.io/jobs")])
        self.assertEqual(p["tasks"],[])
        with patch.object(PublicReader,"_raw") as raw:
            with self.assertRaises(StopScan) as raised:
                PublicReader().get("https://4dayweek.io/jobs")
            self.assertEqual(raised.exception.reason,"terms_disallow")
            raw.assert_not_called()

    def test_query_completion_not_source_completeness(self):
        p=plan([fourday()])
        responses={task_url(t,STATE):json.loads(payload([item()])) for t in p["tasks"]}
        with tempfile.TemporaryDirectory() as d:
            rep=report(p,run_batch(p,Path(d)/"state.json",reader=FixtureReader(responses)))
        self.assertEqual(rep["verified_count"],0)
        self.assertEqual(len(rep["candidate_discovery"]),1)
        self.assertFalse(rep["sources"][0]["pagination_complete"])

    def test_wpmu_feed_uses_exact_role_and_richer_encoded_text(self):
        r=row("company-wpmu-dev","https://wpmudev.com/careers/","employer_direct","official_careers")
        t,=plan([r])["tasks"]
        self.assertEqual(t["base_url"],"https://wpmudev.com/careers/feed/")
        xml=('<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'
             '<title>Jobs – WPMU DEV – Your All-in-One WordPress Platform</title>'
             '<item><title>WordPress Developer</title><link>https://wpmudev.com/career/fixture/</link>'
             '<guid>1</guid><description>Excerpt</description><content:encoded><![CDATA['
             '<p>Fuller supplied text with ACF and PHP</p>]]></content:encoded></item></channel></rss>').encode()
        out=parse_page(t,t["base_url"],xml,XML,STATE)
        c,=out["candidates"]
        self.assertEqual(c["listing_evidence"]["text"],"Fuller supplied text with ACF and PHP")
        self.assertEqual(c["employer"],"WPMU DEV")
        self.assertFalse(out["complete"])
        with self.assertRaises(ValueError):
            parse_page(t,t["base_url"],xml.replace(b"/career/",b"/blog/"),XML,STATE)

    def test_shopware_uses_bound_xml_and_does_not_infer_no_hiring(self):
        r=row(SHOPWARE_SOURCE,SHOPWARE_CAREERS,"employer_direct","official_careers")
        t,=plan([r])["tasks"]
        self.assertEqual(t["base_url"],SHOPWARE_FEED)
        body=b"""<offers><offer><id>1</id><title>WordPress Developer</title>
          <company_name>shopware AG</company_name><slug>fixture</slug>
          <careers_url>https://shopwareag.recruitee.com/o/fixture</careers_url>
          <description>Build WordPress.</description><requirements>ACF and PHP</requirements>
          <mailbox_email>not-for-export@example.invalid</mailbox_email></offer></offers>"""
        out=parse_page(t,SHOPWARE_FEED,body,XML,STATE)
        c,=out["candidates"]
        self.assertEqual(c["employer"],"shopware AG")
        self.assertIn("ACF and PHP",c["listing_evidence"]["text"])
        self.assertNotIn("not-for-export",str(c))
        self.assertFalse(out["complete"])
        empty=parse_page(t,SHOPWARE_FEED,b"<offers/>",XML,STATE)
        self.assertFalse(empty["complete"])
        self.assertNotIn("official_no_hiring_statement",empty)
        with self.assertRaises(ValueError):
            parse_page(t,SHOPWARE_FEED,body.replace(b"shopware AG",b"Other Company"),XML,STATE)

    def test_board_feeds_exactly_bound_and_not_articles(self):
        a=row("authentic-jobs","https://authenticjobs.com/")
        b=row("trulyremotework","https://trulyremotework.com/")
        tasks=plan([a,b])["tasks"]
        for t in tasks:
            self.assertEqual(t["scope"],"bounded_discovery")
            if t["kind"]=="rss":
                raw=b"<rss><channel><title>Authentic Jobs</title><item><title>WordPress Developer</title><link>https://authenticjobs.com/job/123/fixture/</link><description>WordPress.</description></item></channel></rss>"
                bad=raw.replace(b"/job/123/",b"/blog/")
            else:
                raw=json.dumps({"version":"https://jsonfeed.org/version/1.1","items":[
                    {"id":"1","title":"WordPress Developer","url":"https://trulyremotework.com/jobs/fixture",
                     "content_text":"WordPress."}]}).encode()
                bad=raw.replace(b"/jobs/",b"/articles/")
            out=parse_page(t,t["base_url"],raw,XML if t["kind"]=="rss" else JSON,STATE)
            self.assertEqual(len(out["candidates"]),1)
            self.assertFalse(out["complete"])
            with self.assertRaises(ValueError):
                parse_page(t,t["base_url"],bad,JSON,STATE)


if __name__=="__main__":
    unittest.main()
