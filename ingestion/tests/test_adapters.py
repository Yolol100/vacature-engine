import unittest

from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.http import FetchError
from vacature_ingestion.models import SourceSpec
from vacature_ingestion.normalize import normalize_canonical_url, strong_identity_keys


class AdapterTests(unittest.TestCase):
    def test_greenhouse_identity_and_date_semantics(self):
        spec = SourceSpec("greenhouse", "ats", "greenhouse", "acme", "Acme")
        row = {"id":123,"title":"Developer","location":{"name":"Remote"},"content":"<p>Hello</p>","absolute_url":"https://boards.greenhouse.io/acme/jobs/123?utm_source=x","updated_at":"2026-09-05T12:00:00Z"}
        out = ADAPTERS["greenhouse"].normalize_records([row], spec)[0]
        self.assertEqual(out["canonical_url"], "https://boards.greenhouse.io/acme/jobs/123")
        self.assertEqual(out["source_job_id"], "acme:123")
        self.assertIsNone(out["published_at"])

    def test_ashby_maps_published_remote_salary(self):
        spec = SourceSpec("ashby", "ats", "ashby", "Acme", "Acme")
        row = {"id":"abc","title":"WordPress Engineer","location":"Remote","descriptionPlain":"Build WP","publishedAt":"2026-09-01T00:00:00Z","isRemote":True,"workplaceType":"Remote","jobUrl":"https://jobs.ashbyhq.com/Acme/abc","compensation":{"scrapeableCompensationSalarySummary":"$80K - $100K","summaryComponents":[]}}
        out = ADAPTERS["ashby"].normalize_records([row], spec)[0]
        self.assertTrue(out["remote"])
        self.assertEqual(out["salary"]["summary"], "$80K - $100K")

    def test_weak_fingerprint_not_strong_identity(self):
        row={"source_id":"board","canonical_url":"https://example.com/jobs/1","employer":"Acme","title":"Developer","location":"Remote"}
        self.assertEqual(strong_identity_keys(row), ("url:https://example.com/jobs/1",))

    def test_malformed_port_fails_closed(self):
        self.assertIsNone(normalize_canonical_url("https://example.com:abc/jobs/1"))

    def test_smartrecruiters_api_ref_not_canonical(self):
        spec=SourceSpec("smartrecruiters","ats","smartrecruiters","acme")
        row={"id":"42","name":"Developer","ref":"https://api.smartrecruiters.com/v1/companies/acme/postings/42","location":{"remote":True}}
        out=ADAPTERS["smartrecruiters"].normalize_records([row],spec)[0]
        self.assertIsNone(out["canonical_url"])
        self.assertEqual(out["source_job_id"],"acme:42")

    def test_ashby_unlisted_not_emitted(self):
        spec=SourceSpec("ashby","ats","ashby","acme")
        self.assertEqual(ADAPTERS["ashby"].normalize_records([{"id":"x","title":"Hidden","jobUrl":"https://jobs.ashbyhq.com/acme/x","isListed":False}],spec),[])

    def test_lever_remote_salary(self):
        spec=SourceSpec("lever","ats","lever","acme")
        row={"id":"x","text":"Remote Dev","hostedUrl":"https://jobs.lever.co/acme/x","categories":{"location":"Remote"},"workplaceType":"remote","salaryRange":{"currency":"EUR","min":60000,"max":80000}}
        out=ADAPTERS["lever"].normalize_records([row],spec)[0]
        self.assertTrue(out["remote"])
        self.assertEqual(out["salary"]["currency"],"EUR")

    def test_personio_public_xml_and_normalization(self):
        class Client:
            def get_text(self, url, *, headers=None):
                self.url = url
                self.headers = headers
                return """<?xml version=\"1.0\" encoding=\"UTF-8\"?>
                <workzag-jobs><position>
                  <id>12345</id><subcompany>Syde</subcompany><office>100% Remote</office>
                  <department>Engineering</department><name>Senior WordPress Engineer</name>
                  <employmentType>permanent</employmentType><schedule>full-time</schedule>
                  <createdAt>2026-09-01</createdAt>
                  <jobDescriptions><jobDescription><name>About the role</name><value><![CDATA[<p>Build WordPress products.</p>]]></value></jobDescription></jobDescriptions>
                </position></workzag-jobs>"""

        spec=SourceSpec("personio","ats","personio","syde","Syde",listing_language="en",options={"language":"en"})
        client=Client()
        rows=ADAPTERS["personio"].fetch(client,spec)
        self.assertEqual(len(rows),1)
        self.assertEqual(client.url,"https://syde.jobs.personio.com/xml?language=en")
        out=ADAPTERS["personio"].normalize_records(rows,spec)[0]
        self.assertEqual(out["canonical_url"],"https://syde.jobs.personio.com/job/12345")
        self.assertEqual(out["source_job_id"],"syde:12345")
        self.assertTrue(out["remote"])
        self.assertEqual(out["listing_language"],"en")
        self.assertIn("Build WordPress products.",out["description"])

    def test_himalayas_nl_pagination_continues_short_pages_and_obeys_cap(self):
        from unittest.mock import patch
        from urllib.parse import parse_qs, urlsplit
        class Client:
            def __init__(self): self.params = []
            def get_json(self, url):
                params = parse_qs(urlsplit(url).query)
                self.params.append(params)
                return {"jobs": [{"guid": str(len(self.params))}]}
        client = Client()
        spec = SourceSpec("himalayas", "discovery_api", "himalayas", "shopify",
                          max_jobs=100, options={"query": "shopify", "country": "NL", "max_pages": 3})
        with patch("vacature_ingestion.adapters.himalayas.time.sleep"):
            rows = ADAPTERS["himalayas"].fetch(client, spec)
        self.assertEqual(3, len(rows))
        self.assertEqual(["1", "2", "3"], [p["page"][0] for p in client.params])
        self.assertTrue(all(p["country"] == ["NL"] for p in client.params))
        self.assertFalse(ADAPTERS["himalayas"].is_complete_snapshot(spec, rows))

    def test_himalayas_browse_uses_current_documented_cursor(self):
        from unittest.mock import patch
        from urllib.parse import parse_qs, urlsplit
        class Client:
            def __init__(self): self.cursors = []
            def get_json(self, url):
                q = parse_qs(urlsplit(url).query)
                if "offset" in q:
                    raise AssertionError("deprecated offset must not be sent")
                cursor = q.get("cursor", [None])[0]
                self.cursors.append(cursor)
                start = {None: 0, "page-2": 20, "page-3": 40}[cursor]
                end = min(start + int(q["limit"][0]), 45)
                return {"jobs": [{"guid": str(n)} for n in range(start, end)],
                        "nextCursor": {20: "page-2", 40: "page-3"}.get(end)}
        client = Client()
        spec = SourceSpec("himalayas", "discovery_api", "himalayas", "global",
                          max_jobs=60)
        with patch("vacature_ingestion.adapters.himalayas.time.sleep"):
            rows = ADAPTERS["himalayas"].fetch(client, spec)
        self.assertEqual([None, "page-2", "page-3"], client.cursors)
        self.assertEqual(45, len(rows))

    def test_himalayas_missing_location_is_not_worldwide_and_epoch_is_iso(self):
        spec = SourceSpec("himalayas", "discovery_api", "himalayas", "global")
        row = {"guid": "h1", "title": "Shopify Developer",
               "applicationLink": "https://himalayas.app/jobs/shopify",
               "pubDate": 1795000000, "timezoneRestriction": ["UTC+1"],
               "category": ["Engineering"]}
        out = ADAPTERS["himalayas"].normalize_records([row], spec)[0]
        self.assertEqual("Remote", out["location"])
        self.assertEqual("2026-11-18T11:06:40+00:00", out["published_at"])
        self.assertEqual(["UTC+1"], out["source_metadata"]["timezone_restrictions"])
        self.assertEqual(["Engineering"], out["source_metadata"]["categories"])

    def test_himalayas_malformed_payload_is_not_empty_success(self):
        class Client:
            def get_json(self, url): return {"error": "invalid"}
        spec = SourceSpec("himalayas", "discovery_api", "himalayas", "global",
                          options={"query": "wordpress"})
        with self.assertRaisesRegex(ValueError, "jobs must be a list"):
            ADAPTERS["himalayas"].fetch(Client(), spec)

    def test_jobicy_uses_current_documented_count_limit(self):
        from urllib.parse import parse_qs, urlsplit
        class Client:
            def get_json(self, url):
                self.params = parse_qs(urlsplit(url).query)
                return {"jobs": []}
        client = Client()
        spec = SourceSpec("jobicy-api", "discovery_api", "jobicy", "shopify",
                          max_jobs=200, options={"tag": "shopify"})
        ADAPTERS["jobicy"].fetch(client, spec)
        self.assertEqual(["100"], client.params["count"])
        self.assertEqual(["shopify"], client.params["tag"])

    def test_jobicy_current_public_route_and_page_count(self):
        from urllib.parse import urlsplit
        class Client:
            def __init__(self, payload): self.payload = payload
            def get_json(self, url):
                self.url = url
                return self.payload
        spec = SourceSpec("jobicy-api", "discovery_api", "jobicy", "global")
        good = Client({"success": True, "statusCode": 200, "jobCount": 1,
                       "jobs": [{"id": 1}], "nextCursor": None, "hasMore": False})
        self.assertEqual(1, len(ADAPTERS["jobicy"].fetch(good, spec)))
        self.assertEqual("/api/jobs", urlsplit(good.url).path)
        bad = Client({"success": True, "jobCount": 2, "jobs": [{"id": 1}]})
        with self.assertRaisesRegex(ValueError, "jobCount"):
            ADAPTERS["jobicy"].fetch(bad, spec)

    def test_jobicy_denial_in_successful_http_payload_does_not_fallback(self):
        class Client:
            def get_json(self, url):
                return {"success": False, "statusCode": 429, "jobs": []}
            def get_text(self, url, headers=None):
                raise AssertionError("rate-limit response must not switch routes")
        spec = SourceSpec("jobicy-api", "discovery_api", "jobicy", "global",
                          options={"rss_fallback_url": "https://jobicy.com/jobs/feed"})
        with self.assertRaises(FetchError):
            ADAPTERS["jobicy"].fetch(Client(), spec)

    def test_jobicy_cursor_keeps_filters_and_deduplicates(self):
        from unittest.mock import patch
        from urllib.parse import parse_qs, urlsplit
        class Client:
            def __init__(self): self.calls = []
            def get_json(self, url):
                self.calls.append(parse_qs(urlsplit(url).query))
                if len(self.calls) == 1:
                    return {"jobs": [{"id": 1}], "hasMore": True, "nextCursor": "opaque+/="}
                return {"jobs": [{"id": 1}, {"id": 2}], "hasMore": False, "nextCursor": None}
        client = Client()
        spec = SourceSpec("jobicy-api", "discovery_api", "jobicy", "shopify",
                          max_jobs=300, options={"tag": "shopify", "max_pages": 3})
        with patch("vacature_ingestion.adapters.jobicy.time.sleep") as sleep:
            result = ADAPTERS["jobicy"].fetch(client, spec)
        self.assertEqual([1, 2], [j["id"] for j in result])
        self.assertEqual(["opaque+/="], client.calls[1]["cursor"])
        self.assertTrue(all(q["count"] == ["100"] and q["tag"] == ["shopify"] for q in client.calls))
        sleep.assert_called_once_with(1)
        self.assertFalse(ADAPTERS["jobicy"].is_complete_snapshot(spec, result))

    def test_jobicy_repeated_or_missing_cursor_is_not_success(self):
        from unittest.mock import patch
        class Client:
            def __init__(self, payload): self.payload = payload
            def get_json(self, url): return self.payload
        spec = SourceSpec("jobicy-api", "discovery_api", "jobicy", "global",
                          max_jobs=300, options={"max_pages": 3})
        for cursor in ("repeat", None):
            with self.subTest(cursor=cursor), patch("vacature_ingestion.adapters.jobicy.time.sleep"):
                with self.assertRaises(ValueError):
                    ADAPTERS["jobicy"].fetch(Client({"jobs": [{"id": 1}], "hasMore": True, "nextCursor": cursor}), spec)

    def test_jobicy_never_falls_back_after_denial_or_rate_limit(self):
        class Client:
            def __init__(self, status): self.status = status
            def get_json(self, url):
                raise FetchError("blocked", "no permission", status=self.status)
            def get_text(self, url, headers=None):
                raise AssertionError("must not bypass access limits")
        spec = SourceSpec("jobicy-api", "discovery_api", "jobicy", "global",
                          options={"rss_fallback_url": "https://jobicy.com/jobs/feed"})
        for status in (401, 403, 429):
            with self.subTest(status=status), self.assertRaises(FetchError):
                ADAPTERS["jobicy"].fetch(Client(status), spec)

    def test_himalayas_maps_remote_restrictions_and_salary(self):
        spec=SourceSpec("himalayas","discovery_api","himalayas","global")
        row={"guid":"h1","title":"WordPress Engineer","companyName":"Acme","applicationLink":"https://himalayas.app/jobs/acme-wordpress","description":"<p>Build WordPress</p>","pubDate":"2026-09-04T00:00:00Z","expiryDate":"2026-10-04T00:00:00Z","employmentType":"Full Time","minSalary":60000,"maxSalary":80000,"currency":"EUR","salaryPeriod":"annual","locationRestrictions":[]}
        out=ADAPTERS["himalayas"].normalize_records([row],spec)[0]
        self.assertEqual(out["source_job_id"],"global:h1")
        self.assertTrue(out["remote"])
        self.assertEqual(out["location"],"Worldwide")
        self.assertEqual(out["salary"]["currency"],"EUR")

    def test_himalayas_keeps_string_location_restrictions(self):
        spec=SourceSpec("himalayas","discovery_api","himalayas","global")
        row={"guid":"h2","title":"WordPress Developer","companyName":"Acme","applicationLink":"https://himalayas.app/jobs/acme-wp","description":"WordPress","locationRestrictions":["Philippines"]}
        out=ADAPTERS["himalayas"].normalize_records([row],spec)[0]
        self.assertEqual(out["location"],"Philippines")
        self.assertEqual(out["source_metadata"]["location_restriction_names"],["Philippines"])

    def test_himalayas_keeps_object_location_restrictions(self):
        spec=SourceSpec("himalayas","discovery_api","himalayas","global")
        row={"guid":"h3","title":"WordPress Developer","companyName":"Acme","applicationLink":"https://himalayas.app/jobs/acme-wp-eu","description":"WordPress","locationRestrictions":[{"name":"Europe"}]}
        out=ADAPTERS["himalayas"].normalize_records([row],spec)[0]
        self.assertEqual(out["location"],"Europe")
        self.assertEqual(out["source_metadata"]["location_restriction_names"],["Europe"])

    def test_jobicy_maps_public_job(self):
        spec=SourceSpec("jobicy-api","discovery_api","jobicy","global")
        row={"id":9,"url":"https://jobicy.com/jobs/9","jobTitle":"WP Developer","companyName":"Acme","jobGeo":"Anywhere","jobDescription":"<p>WordPress</p>","pubDate":"2026-09-04T00:00:00Z","jobType":["full-time"]}
        out=ADAPTERS["jobicy"].normalize_records([row],spec)[0]
        self.assertEqual(out["source_job_id"],"global:9")
        self.assertEqual(out["employment_type"],"full-time")

    def test_jobicy_head_only_closes_404_410(self):
        class Client:
            def get_json(self, url):
                return {"jobs":[
                    {"id":1,"url":"https://jobicy.com/jobs/open","jobTitle":"WordPress Developer","companyName":"A"},
                    {"id":2,"url":"https://jobicy.com/jobs/closed","jobTitle":"WordPress Developer","companyName":"B"},
                    {"id":3,"url":"https://jobicy.com/jobs/unknown","jobTitle":"WordPress Developer","companyName":"C"},
                ]}
            def head_status(self, url):
                if url.endswith("closed"): return 410
                if url.endswith("unknown"): raise FetchError("timeout_or_network","timeout")
                return 200
        spec=SourceSpec("jobicy-api","discovery_api","jobicy","global",options={"tag":"wordpress","verify_active_head":True})
        rows=ADAPTERS["jobicy"].fetch(Client(),spec)
        self.assertEqual([row["id"] for row in rows],[1,3])
        self.assertEqual(rows[0]["_head_status"],200)
        self.assertEqual(rows[1]["_head_error"],"FetchError")

    def test_jobicy_rss_fallback_when_api_fails(self):
        rss='''<rss version="2.0"><channel><item><guid>r1</guid><title>Senior WordPress Engineer</title><link>https://jobicy.com/jobs/r1</link><description><![CDATA[<p>Build WordPress sites.</p>]]></description><pubDate>Thu, 17 Sep 2026 12:00:00 +0000</pubDate><author>Acme</author><location>Anywhere</location></item><item><guid>r2</guid><title>Python Engineer</title><link>https://jobicy.com/jobs/r2</link><description>Python</description></item></channel></rss>'''
        class Client:
            def get_json(self,url): raise FetchError("upstream_transient","api down",status=503)
            def get_text(self,url,headers=None): self.rss_url=url; return rss
        client=Client()
        spec=SourceSpec("jobicy-api","discovery_api","jobicy","global",options={"tag":"wordpress","attribution_required":True,"rss_fallback_url":"https://jobicy.com/jobs/feed"})
        rows=ADAPTERS["jobicy"].fetch(client,spec)
        self.assertEqual(client.rss_url,"https://jobicy.com/jobs/feed")
        self.assertEqual(len(rows),1)
        out=ADAPTERS["jobicy"].normalize_records(rows,spec)[0]
        self.assertEqual(out["source_metadata"]["discovery_mode"],"rss_fallback")
        self.assertEqual(out["source_url"],"https://jobicy.com/jobs/feed")
        self.assertTrue(out["source_metadata"]["attribution_required"])

    def test_jobicy_rss_fallback_on_malformed_provider_payload(self):
        rss='''<rss version="2.0"><channel><item><guid>r1</guid><title>WordPress Engineer</title><link>https://jobicy.com/jobs/r1</link><description>WordPress</description></item></channel></rss>'''
        class Client:
            def get_json(self,url): return {"jobs":"not-a-list"}
            def get_text(self,url,headers=None): return rss
        spec=SourceSpec("jobicy-api","discovery_api","jobicy","global",options={"tag":"wordpress","rss_fallback_url":"https://jobicy.com/jobs/feed"})
        rows=ADAPTERS["jobicy"].fetch(Client(),spec)
        self.assertEqual([row["id"] for row in rows],["r1"])

    def test_jobicy_does_not_hide_unexpected_adapter_bug_with_rss(self):
        class Client:
            def get_json(self,url): raise RuntimeError("programming bug")
            def get_text(self,url,headers=None): raise AssertionError("RSS fallback must not run")
        spec=SourceSpec("jobicy-api","discovery_api","jobicy","global",options={"rss_fallback_url":"https://jobicy.com/jobs/feed"})
        with self.assertRaisesRegex(RuntimeError,"programming bug"):
            ADAPTERS["jobicy"].fetch(Client(),spec)

    def test_remotive_marks_delayed_attributed_feed(self):
        spec=SourceSpec("remotive","discovery_api","remotive","global")
        row={"id":5,"url":"https://remotive.com/remote-jobs/5","title":"WP Developer","company_name":"Acme","candidate_required_location":"Worldwide","description":"<p>WordPress</p>","publication_date":"2026-09-04T00:00:00Z"}
        out=ADAPTERS["remotive"].normalize_records([row],spec)[0]
        self.assertTrue(out["source_metadata"]["attribution_required"])
        self.assertTrue(out["source_metadata"]["delayed_feed"])

if __name__ == "__main__": unittest.main()
