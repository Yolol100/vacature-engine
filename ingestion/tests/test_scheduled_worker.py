"""No-network regression tests for the scheduled public-only worker."""
import importlib.util
import json
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "scheduled_worker.py"
spec = importlib.util.spec_from_file_location("scheduled_worker", PATH)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.src = {"source_id": "company-test", "source_name": "Test Corp",
                    "source_type": "employer_direct", "base_url": "https://jobs.example.com/careers/"}

    def test_transient_transport_and_502_retry_once_then_recover(self):
        src = dict(self.src)
        for initial in ("request_failed", "http_500", "http_502", "http_503"):
            with self.subTest(initial=initial):
                role = {"@type":"JobPosting","title":"Remote WordPress Developer",
                        "url":"https://jobs.example.com/jobs/111",
                        "jobLocationType":"TELECOMMUTE",
                        "applicantLocationRequirements":{"name":"Netherlands"},
                        "datePosted":"2026-11-20",
                        "description":"Build WordPress websites and WooCommerce"}
                html = '<script type="application/ld+json">' + json.dumps(role) + '</script>'
                results = [
                    (initial, "", src["base_url"]),
                    ("http_200", html, src["base_url"])
                ]
                with patch.object(worker, "fetch_public", side_effect=results) as req:
                    status, jobs = worker.source_check(src)
                self.assertEqual(req.call_count, 2)
                self.assertEqual(req.call_args_list[1].kwargs["timeout"], 6)
                self.assertEqual(status["status"], "http_200")
                self.assertEqual(len(jobs), 1)
                self.assertEqual(jobs[0]["review_status"], "unverified")

    def test_403_404_429_never_retried_and_repeated_failures_stay_failed(self):
        src = dict(self.src)
        for denied in ("http_401","http_403","http_404","http_429"):
            with self.subTest(denied=denied):
                with patch.object(worker, "fetch_public",
                                  return_value=(denied, "", src["base_url"])) as fetch:
                    status, jobs = worker.source_check(src)
                self.assertEqual(fetch.call_count, 1)
                self.assertEqual(status["status"], denied)
                self.assertEqual(jobs, [])
        with patch.object(worker, "fetch_public",
                          return_value=("request_failed", "", src["base_url"])) as fetch:
            status, jobs = worker.source_check(src)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(status["status"], "request_failed")
        self.assertEqual(jobs, [])

    def test_public_https_only(self):
        self.assertEqual(worker.safe_url("http://example.com/jobs"), "")
        self.assertEqual(worker.safe_url("https://127.0.0.1/admin"), "")
        self.assertEqual(worker.safe_url("https://10.0.0.5/private"), "")
        self.assertEqual(worker.safe_url("https://localhost/private"), "")
        self.assertEqual(worker.safe_url("https://user:pass@example.com/jobs"), "")
        self.assertEqual(worker.safe_url("https://example.com:4443/jobs"), "")
        self.assertEqual(worker.safe_url("https://example.com/jobs"), "https://example.com/jobs")

    def test_remote_wordpress_schema_job_kept_unverified(self):
        data = {"@context": "https://schema.org", "@type": "JobPosting",
                "title": "WordPress Developer",
                "jobLocationType": "TELECOMMUTE",
                "applicantLocationRequirements": {"name": "Europe"},
                "url": "https://jobs.example.com/careers/123",
                "description": "Build WordPress websites and WooCommerce stores",
                "datePosted": "2026-11-20",
                "hiringOrganization": {"name": "Test Corp"}}
        html = '<script type="application/ld+json">' + json.dumps(data) + "</script>"
        jobs = worker.discover(html, self.src, self.src["base_url"])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "WordPress Developer")
        self.assertEqual(jobs[0]["location"], "Remote - Europe")
        self.assertEqual(jobs[0]["review_status"], "unverified")

    def test_hybrid_us_only_unrelated_not_promoted(self):
        for item in [
            {"title": "WordPress Developer", "jobLocationType": "HYBRID"},
            {"title": "WordPress Developer", "jobLocationType": "TELECOMMUTE",
             "applicantLocationRequirements": {"name": "United States only"}},
            {"title": "AI Automation Engineer", "jobLocationType": "TELECOMMUTE"},
        ]:
            item["url"] = "https://jobs.example.com/jobs/1"
            html = '<script type="application/ld+json">' + json.dumps({"@type": "JobPosting", **item}) + "</script>"
            self.assertEqual(worker.discover(html, self.src, self.src["base_url"]), [], item)

    def test_remote_links_must_be_role_specific(self):
        html = '<a href="/jobs">Remote WordPress Jobs</a>' \
               '<a href="/jobs/123">Remote WordPress Developer</a>' \
               '<a href="/jobs/456">WordPress Developer</a>' \
               '<a href="http://private.local/job">Remote WordPress Developer</a>'
        jobs = worker.discover(html, self.src, self.src["base_url"])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["url"], "https://jobs.example.com/jobs/123")

    def test_google_redirect_query_extracts_public_link(self):
        url = worker.job_url("/url?q=https%3A%2F%2Fjobs.example.com%2Fjobs%2F123%3Futm_source%3Dgoogle",
                             "https://www.google.com/search")
        self.assertEqual(url, "https://jobs.example.com/jobs/123")

    def test_worker_records_every_id_in_complete_mock_run(self):
        path = Path(__file__).resolve().parents[1] / "sources.public-snapshot.json"
        entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
        self.assertEqual(len(entries), json.loads(path.read_text(encoding="utf-8"))["count"])
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(worker, "source_check", lambda s: (
                {"source_id": s["source_id"], "status": "http_200",
                 "checked_at": worker.utc_now(), "browser": "not_attempted",
                 "candidate_count": 0, "coverage": "overview_only", "url": s["base_url"]}, [])):
                result = worker.run(path, Path(tmp) / "latest.json", max_render=0, google=False)
            self.assertEqual(result["source_count"], len(entries))
            self.assertEqual(result["summary"]["attempted"], len(entries))
            self.assertEqual(len(result["sources"]), len(entries))
            self.assertEqual(result["summary"]["saved_in_report"], 0)

    def test_approved_fastlane_sources_are_delegated_without_network(self):
        sources = [
            {"source_id": "wordpress-jobs", "source_name": "WordPress Jobs",
             "source_type": "job_board", "base_url": "https://jobs.wordpress.net/"},
            {"source_id": "company-unique", "source_name": "Independent Employer",
             "source_type": "employer_direct", "base_url": "https://example.org/jobs/"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            registry = root / "registered.json"
            specs = root / "fastlane.json"
            registry.write_text(json.dumps({"entries": sources, "count": 2,
                                            "snapshotted_at": "2026-11-21"}))
            specs.write_text(json.dumps([{"source_id": "wordpress-jobs",
                                          "adapter": "wordpressjobs"}]))
            called = []
            def fetch(source):
                called.append(source["source_id"])
                return ({"source_id": source["source_id"], "status": "http_200",
                         "checked_at": worker.utc_now(), "browser": "not_attempted",
                         "candidate_count": 0, "coverage": "overview_only",
                         "url": source["base_url"]}, [])
            with patch.object(worker, "source_check", fetch):
                result = worker.run(registry, root / "delegated.json", max_render=0,
                                    google=False, delegate_fastlane=True, specs_path=specs)
            self.assertEqual(called, ["company-unique"])
            self.assertEqual(result["summary"]["registered"], 2)
            self.assertEqual(result["summary"]["attempted"], 1)
            self.assertEqual(result["summary"]["delegated_fastlane"], 1)
            self.assertEqual(result["sources"][0]["status"], "delegated_fastlane")
            self.assertEqual(result["sources"][0]["checked_at"], "")
            with patch.object(worker, "source_check", fetch):
                deep = worker.run(registry, root / "deep.json", max_render=0,
                                  google=False)
            self.assertEqual(deep["summary"]["attempted"], 2)
            self.assertEqual(deep["summary"]["delegated_fastlane"], 0)

    def test_supported_delegation_adapters_match_actual_apps_script_switch(self):
        code = (Path(__file__).resolve().parents[2] /
                "automation/google-apps-script/Code.gs").read_text(encoding="utf8")
        self.assertIn("function radarSpecUrl_(spec) {",code)
        function = code.split("function radarSpecUrl_(spec) {",1)[1].split(
            "function radarXmlChildText_",1)[0]
        literal_cases = set(re.findall(r"case '([^']+)':",function))
        self.assertEqual(worker.APPS_SCRIPT_SUPPORTED_ADAPTERS,literal_cases)
        self.assertNotIn("publicfeeds",literal_cases)

    def test_four_unsupported_publicfeeds_are_checked_not_delegated(self):
        root = Path(__file__).resolve().parents[1]
        registry = root / "sources.public-snapshot.json"
        specs = root / "source-specs.deploy.json"
        entries = json.loads(registry.read_text(encoding="utf8"))["entries"]
        self.assertEqual(len(entries),json.loads(registry.read_text(encoding="utf8"))["count"])
        raw_specs = json.loads(specs.read_text(encoding="utf8"))
        self.assertEqual(len(raw_specs),30)
        unsupported = {"remote-landers-api","remotejobs-org",
                       "arbeitnow-api","working-nomads"}
        self.assertEqual({spec["source_id"] for spec in raw_specs
                         if spec.get("adapter") == "publicfeeds"},unsupported)
        queried = []
        def direct(source):
            queried.append(source["source_id"])
            return ({"source_id":source["source_id"],"status":"http_200",
                     "checked_at":worker.utc_now(),"browser":"not_attempted",
                     "candidate_count":0,"coverage":"public_response_only",
                     "url":source["base_url"]},[])
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(worker,"source_check",side_effect=direct):
                report = worker.run(registry,Path(tmp)/"latest.json",
                                    max_render=0,google=False,
                                    delegate_fastlane=True,specs_path=specs)
        self.assertEqual(report["source_count"],len(entries))
        self.assertEqual(report["summary"]["registered"],len(entries))
        self.assertEqual(report["summary"]["delegated_fastlane"],13)
        self.assertEqual(report["summary"]["attempted"],len(entries)-13)
        self.assertEqual(set(queried).__len__(),len(entries)-13)
        status = {row["source_id"]:row for row in report["sources"]}
        for sid in unsupported:
            self.assertIn(sid,queried)
            self.assertEqual(status[sid]["status"],"http_200")
            self.assertTrue(status[sid]["checked_at"])
        for sid in (set(status)-set(queried)):
            self.assertEqual(status[sid]["status"],"delegated_fastlane")
            self.assertEqual(status[sid]["checked_at"],"")

    def test_delegation_fails_closed_when_specs_are_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp) / "registry.json"
            registry.write_text(json.dumps({"entries": [self.src],
                                            "count": 1, "snapshotted_at": "2026-11-21"}))
            with self.assertRaisesRegex(ValueError, "approved deploy"):
                worker.run(registry, Path(tmp) / "out.json", google=False,
                           delegate_fastlane=True)

    def test_public_json_api_remote_role_pending(self):
        raw = json.dumps({"jobs": [
            {"jobTitle": "Remote WordPress Developer",
             "url": "https://jobs.example.com/jobs/431",
             "jobGeo": "Europe", "jobDescription": "Build WooCommerce sites",
             "remote": True},
            {"title": "Elementor Web Designer",
             "url": "https://jobs.example.com/jobs/432",
             "jobGeo": "Hybrid Amsterdam", "remote": False},
        ]})
        rows = worker.discover(raw, self.src, self.src["base_url"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://jobs.example.com/jobs/431")
        self.assertEqual(rows[0]["review_status"], "unverified")

    def test_public_rss_remote_role_pending(self):
        xml = '<rss version="2.0"><channel><item>' \
              '<title>Remote WordPress Developer</title>' \
              '<link>https://jobs.example.com/jobs/501</link>' \
              '<description>Build WooCommerce stores</description>' \
              '<pubDate>Sat, 21 Nov 2026 10:00:00 GMT</pubDate>' \
              '</item></channel></rss>'
        rows = worker.discover(xml, self.src, self.src["base_url"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["location"], "Remote")

    def test_listing_pages_marketing_and_us_based_are_not_job_leads(self):
        titles = [
            ("Remote WordPress Jobs", "https://example.com/remote-jobs/wordpress"),
            ("Browse more remote WordPress jobs", "https://example.com/jobs?skills=WordPress"),
            ("Frontend Developer Remote Jobs", "https://example.com/remote-frontend-developer-jobs"),
            ("Remote Frontend Jobs in USA", "https://example.com/remote-frontend-jobs-usa"),
            ("WordPress Plugin Growth Marketer - Remote", "https://example.com/jobs/marketer"),
            ("WordPress Sales Support Specialist Remote", "https://example.com/jobs/sales"),
            ("Web Developer: WordPress & HubSpot (U.S. Based, Remote Contractor)",
             "https://example.com/jobs/usa"),
            ("Frontend Developer (Remote Friendly)", "https://example.com/jobs/hybrid"),
            ("Applied AI Developer, APIs and Business Intelligence Part time PaperStreet Web Design · Remote Jul 21",
             "https://www.getonbrd.com/jobs/programming/applied-ai-developer-apis-and-business-intelligence-paperstreet-web-design-remote"),
            ("25+ vacatures voor Wordpress Remote en werk: 15 oktober 2026| Indeed",
             "https://nl.indeed.com/q-wordpress-remote-vacatures.html"),
            ("Nuevos trabajos de Diseño web wordpress en Madrid - Remote",
             "https://es.indeed.com/q-diseno-web-wordpress-empleos.html"),
        ]
        for title, url in titles:
            with self.subTest(title=title):
                data = '<a href="' + url + '">' + title + '</a>'
                self.assertEqual(worker.discover(data, self.src, self.src["base_url"]), [])
        ok = '<a href="https://example.com/jobs/123">Remote WordPress Support Specialist</a>'
        self.assertEqual(len(worker.discover(ok, self.src, self.src["base_url"])), 1)
        ai_qa = '<a href="https://example.com/jobs/124">Remote WordPress Developer - Elementor AI QA</a>'
        self.assertEqual(len(worker.discover(ai_qa, self.src, self.src["base_url"])), 1)

    def test_google_account_only_zero_price_free_plan_passes(self):
        free = {
            "account_status": "Active", "plan_id": "free",
            "plan_name": "Free Plan", "plan_monthly_price": 0,
            "searches_per_month": 250, "plan_searches_left": 120,
            "total_searches_left": 120, "extra_credits": 0,
            "account_rate_limit_per_hour": 50, "this_hour_searches": 0
        }
        self.assertEqual(worker.free_serpapi_account_status(free), "free_verified")
        for updates in (
            {"plan_id":"developer"},
            {"plan_monthly_price":25},
            {"plan_searches_left":9},
            {"total_searches_left":9},
            {"extra_credits":1},
            {"searches_per_month":1000},
            {"account_rate_limit_per_hour":10,"this_hour_searches":10},
            {"plan_name":"unknown"},
        ):
            with self.subTest(updates=updates):
                self.assertNotEqual(worker.free_serpapi_account_status({**free,**updates}), "free_verified")
        self.assertNotEqual(worker.free_serpapi_account_status({}), "free_verified")

    def test_google_jobs_uses_free_account_gate_and_official_detail_link(self):
        free = {
            "account_status":"Active","plan_id":"free","plan_name":"Free",
            "plan_monthly_price":0,"searches_per_month":250,
            "plan_searches_left":60,"total_searches_left":60,
            "extra_credits":0,"account_rate_limit_per_hour":50,"this_hour_searches":0
        }
        response = {"search_metadata":{"status":"Success"},
                    "jobs_results":[{"title":"Remote WordPress Developer",
                        "company_name":"Example Team",
                        "location":"Anywhere Europe",
                        "description":"Build WooCommerce storefronts",
                        "job_id":"safe-external-id",
                        "detected_extensions":{"work_from_home":True,"posted_at":"2 days ago"},
                        "apply_options":[{"link":"https://jobs.lever.co/example/123"}]}]}
        with patch.object(worker, "_serpapi_json", side_effect=[free,response]) as req:
            log, found = worker.discover_google_allowed("remote WordPress developer",0,"dummytestkey")
        self.assertEqual(req.call_count,2)
        self.assertEqual(log["status"],"serpapi_google_jobs_success")
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]["url"],"https://jobs.lever.co/example/123")
        self.assertEqual(found[0]["review_status"],"unverified")
        self.assertEqual(found[0]["published_hint"],"")
        self.assertNotIn("dummytestkey",json.dumps(log)+json.dumps(found))
        with patch.object(worker, "_serpapi_json",return_value={**free,"plan_monthly_price":25}) as req:
            denied, rows=worker.discover_google_allowed("remote WordPress",0,"dummytestkey")
        self.assertEqual(req.call_count,1)
        self.assertEqual(rows,[])
        self.assertEqual(denied["status"],"not_verified_free_plan")

    def test_no_google_scraping_or_credit_spend_outside_free_slot(self):
        path=Path(__file__).resolve().parents[1]/"sources.public-snapshot.json"
        def healthy(src):
            return ({
              "source_id":src["source_id"],"url":src["base_url"],"status":"http_200",
              "checked_at":worker.utc_now(),"browser":"not_attempted",
              "candidate_count":0,"coverage":"public_response_only"
            },[])
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(worker.os.environ, {"RADAR_GOOGLE_FREE_SLOT":"false",
                                                "SERPAPI_API_KEY":"some-existing-key"}):
                with patch.object(worker,"source_check",side_effect=healthy), patch.object(
                        worker,"_serpapi_json") as api:
                    result=worker.run(path,Path(tmp)/"result.json",max_render=0,google=True)
            self.assertEqual(api.call_count,0)
            self.assertIn("free_api_not_scheduled_this_round",
                          [x["status"] for x in result["google"]])

    def test_official_remote_rss_parser_scans_beyond_first_200_xml_nodes(self):
        entries=[]
        for i in range(48):
            title="Remote WordPress Developer" if i==40 else "Warehouse Supervisor"
            entries.append("<item><title>"+title+"</title><link>https://example.com/job/"+str(i)+
                           "</link><description>Build WooCommerce storefronts</description>"+
                           "<author>Acme</author><category>Development</category>"+
                           "<pubDate>Sat, 21 Nov 2026 10:00:00 GMT</pubDate></item>")
        xml="<rss><channel>"+"".join(entries)+"</channel></rss>"
        src={**self.src,"source_id":"we-work-remotely"}
        found=worker.discover(xml,src,"https://weworkremotely.com/remote-jobs.rss")
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]["location"],"Remote")
        self.assertEqual(found[0]["review_status"],"unverified")

    def test_remoteok_json_api_uses_explicit_remote_feed_provenance(self):
        data=[{"legal":"source attribution required"},
              {"position":"WordPress Developer","company":"Example",
               "url":"https://remoteok.com/remote-jobs/wordpress-developer-123",
               "location":"Worldwide","description":"Build custom WooCommerce shops"}]
        src={**self.src,"source_id":"remote-ok"}
        found=worker.discover(json.dumps(data),src,"https://remoteok.com/api?tag=dev")
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]["location"],"Remote - Worldwide")

    def test_searxng_multi_engine_aggregates_only_remote_web_roles(self):
        response={
            "results":[
                {"title":"Remote WordPress Developer","url":"https://jobs.lever.co/demo/123",
                 "content":"Build WooCommerce sites. Fully remote Europe.",
                 "engines":["duckduckgo","bing"]},
                {"title":"Remote WordPress Developer","url":"https://jobs.lever.co/demo/123",
                 "content":"Fully remote worldwide.","engine":"brave"},
                {"title":"Remote WordPress Jobs","url":"https://jobs.example.com/jobs",
                 "content":"Browse remote WordPress jobs","engine":"google"},
                {"title":"WordPress Marketing Specialist Remote","url":"https://jobs.example.com/jobs/22",
                 "content":"Remote marketing","engine":"bing"},
                {"title":"Remote Elementor Developer","url":"https://jobs.example.com/jobs/23",
                 "content":"Remote US only","engine":"brave"},
                {"title":"Remote Frontend Developer","url":"http://insecure.test/1",
                 "content":"Remote","engine":"bing"},
            ],
            "unresponsive_engines":[["google","blocked"]]
        }
        with patch.object(worker,"_searxng_json",return_value=response):
            health, jobs=worker.discover_searxng("WordPress remote",0)
        self.assertEqual(health["status"],"searxng_results")
        self.assertEqual(health["blocked_engine_count"],1)
        self.assertEqual(health["candidate_count"],1)
        self.assertIn("bing",health["engines_used"])
        self.assertEqual(jobs[0]["url"],"https://jobs.lever.co/demo/123")
        self.assertEqual(jobs[0]["review_status"],"unverified")
        self.assertEqual(jobs[0]["source_id"],"google-jobs")
        self.assertEqual(jobs[0]["published_hint"],"")

    def test_searxng_does_not_register_listing_pages_or_person_profiles(self):
        titles=[
            ("WooCommerce Freelance Jobs: Work Remote & Earn Online",
             "https://www.upwork.com/freelance-jobs/woocommerce"),
            ("Remote Elementor Jobs (November 2026)",
             "https://arc.dev/remote-jobs/elementor"),
            ("Woocommerce developer jobs in Remote - Indeed",
             "https://www.indeed.com/q-woocommerce-developer-l-remote-jobs.html"),
            ("Looking for a Remote WordPress Developer Job",
             "https://www.facebook.com/groups/509617/posts/123"),
            ("Wesley Smits - Remote Freelance Front-End Developer",
             "https://nl.linkedin.com/in/example-user"),
            ("Remote Website Designer",
             "https://www.example.com/company/webstudio")
        ]
        data={"results":[{"title":title,"url":url,
                          "content":"Fully remote WordPress or Elementor work",
                          "engines":["bing"]} for title,url in titles] + [
            {"title":"Remote WordPress Developer (Europe)",
             "url":"https://jobs.lever.co/webstudio/abc123",
             "content":"Build WordPress websites, 100% remote",
             "engines":["duckduckgo"]}],"unresponsive_engines":[]}
        matches=worker._searxng_candidate_rows(data)
        self.assertEqual(len(matches),1)
        self.assertEqual(matches[0]["url"],"https://jobs.lever.co/webstudio/abc123")

    def test_searxng_does_not_claim_services_catalogues_or_reddit_as_jobs(self):
        rejected=[
            ("Hire Remote WordPress Developer in Europe | Ajay Maanju",
             "https://ajaymaanju.com/hire-wordpress-developer-europe"),
            ("600+ Remote Frontend Developer Roles - WFH & Flexible Schedules",
             "https://jobgether.com/remote-jobs/frontend-developer"),
            ("The Best Freelance Front-End Developers for Hire in Nov 2026",
             "https://arc.dev/hire-developers/front-end"),
            ("Looking for freelance Elementor website designer - Reddit",
             "https://www.reddit.com/r/elementor/comments/example/post"),
        ]
        payload={"results":[{"title":title,"url":url,
                            "content":"WordPress Elementor fully remote website design",
                            "engines":["bing"]} for title,url in rejected] + [
            {"title":"WordPress Front-End Developer - WPZOOM",
             "url":"https://www.wpzoom.com/careers/wordpress-front-end-developer",
             "content":"Fully remote WordPress development of websites",
             "engines":["duckduckgo"]}],"unresponsive_engines":[]}
        jobs=worker._searxng_candidate_rows(payload)
        self.assertEqual(len(jobs),1)
        self.assertEqual(jobs[0]["url"],
                         "https://www.wpzoom.com/careers/wordpress-front-end-developer")

    def test_searxng_errors_and_provider_blocks_not_claimed_as_empty_search(self):
        with patch.object(worker,"_searxng_json",return_value=None):
            status, found=worker.discover_searxng("WordPress remote",1)
        self.assertEqual(found,[])
        self.assertEqual(status["status"],"searxng_unavailable_or_invalid_json")
        with patch.object(worker,"_searxng_json",
                          return_value={"results":[],"unresponsive_engines":[["bing","blocked"]]}):
            status, found=worker.discover_searxng("WordPress remote",1)
        self.assertEqual(status["status"],"searxng_no_results_or_engines_blocked")
        self.assertEqual(found,[])

    def test_searxng_runs_without_paid_google_api_and_marks_all_pending(self):
        path=Path(__file__).resolve().parents[1]/"sources.public-snapshot.json"
        fake={"results":[
            {"title":"Fully Remote Elementor Designer",
             "url":"https://jobs.ashbyhq.com/demo/role123",
             "content":"Build WordPress sites, remote anywhere.",
             "engines":["duckduckgo"]}],"unresponsive_engines":[]}
        def checked(src):
            return ({"source_id":src["source_id"],"url":src["base_url"],
                     "status":"http_200","checked_at":worker.utc_now(),
                     "browser":"not_attempted","candidate_count":0,
                     "coverage":"public_response_only"},[])
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(worker.os.environ,{
                    "SEARXNG_ENABLED":"true","RADAR_GOOGLE_FREE_SLOT":"false",
                    "SERPAPI_API_KEY":"dummy-noncharged"}):
                with patch.object(worker,"source_check",side_effect=checked), patch.object(
                        worker,"_serpapi_json") as paid, patch.object(
                        worker,"_searxng_json",return_value=fake) as search:
                    result=worker.run(path,Path(tmp)/"snapshot.json",
                                      max_render=0,google=True)
            self.assertEqual(paid.call_count,0)
            self.assertEqual(search.call_count,len(worker.SEARXNG_PUBLIC_QUERIES))
            self.assertIn("searxng_results",[x["status"] for x in result["google"]])
            self.assertEqual(result["summary"]["attempted"],len(json.loads(path.read_text(encoding="utf8"))["entries"]))
            self.assertEqual(result["summary"]["discovered"],1)
            self.assertEqual(result["observations"][0]["review_status"],"unverified")

    def test_config_keeps_default_engines_and_json_only_on_private_loopback(self):
        text=(Path(__file__).resolve().parents[2]/"searxng"/"settings.yml").read_text(encoding="utf8")
        self.assertIn("use_default_settings: true",text)
        self.assertIn("    - json",text)
        self.assertNotIn("\nengines:",text)
        self.assertIn("limiter: false",text)
        self.assertIn("public_instance: false",text)
        self.assertEqual(worker.SEARXNG_SEARCH_ENDPOINT,
                         "http://127.0.0.1:8080/search")

    def test_restricted_sources_rotate_safe_site_index_without_bypass(self):
        sources=[
            {"source_id":"employer-blocked","source_type":"employer_direct",
             "base_url":"https://careers.example.com/jobs","source_name":"Company"},
            {"source_id":"board-blocked","source_type":"job_board",
             "base_url":"https://jobboard.example.org/","source_name":"Board"},
            {"source_id":"ats-root","source_type":"ats",
             "base_url":"https://jobs.ats.example.net/","source_name":"ATS"},
            {"source_id":"reachable","source_type":"job_board",
             "base_url":"https://working.example.com/jobs","source_name":"Working"}
        ]
        states={
            "employer-blocked":{"status":"http_403","coverage":"blocked_or_failed"},
            "board-blocked":{"status":"http_429","coverage":"blocked_or_failed"},
            "ats-root":{"status":"http_404","coverage":"blocked_or_failed"},
            "reachable":{"status":"http_200","coverage":"public_response_only"},
        }
        urls=[
            "https://careers.example.com/jobs/wordpress-123",
            "https://www.other.example.com/jobs/word-456"
        ]
        calls=[]
        def index(query,idx):
            calls.append(query)
            return ({"status":"searxng_results","engines_used":["bing","brave"]},
                    [{"url":url,"source_id":"google-jobs",
                      "source_type":"discovery","job_id":url,"title":"Remote WordPress Developer",
                      "evidence":"public index","review_status":"unverified"} for url in urls])
        with patch.object(worker,"discover_searxng",side_effect=index):
            checked,leads=worker.site_index_fallback(sources,states,slot=0,batch_size=2)
        self.assertEqual(len(checked),2)
        self.assertEqual(len(calls),2)
        self.assertTrue(all(query.startswith("site:") for query in calls))
        self.assertEqual(len(leads),1)
        self.assertEqual(leads[0]["source_id"],"employer-blocked")
        self.assertEqual(leads[0]["source_type"],"employer_direct")
        self.assertIn("unverified",leads[0]["evidence"])
        self.assertEqual(states["employer-blocked"]["status"],"http_403")
        self.assertEqual(states["board-blocked"]["status"],"http_429")
        self.assertEqual(states["ats-root"]["status"],"http_404")
        self.assertEqual(states["reachable"]["status"],"http_200")
        self.assertIn("site_index=searxng_results",states["employer-blocked"]["coverage"])
        self.assertNotIn("site_index",states["reachable"]["coverage"])

    def test_targeted_index_rotation_covers_failed_sources_without_clearing_errors(self):
        sources=[{"source_id":f"source-{i:02d}",
                  "source_name":f"Board {i}",
                  "source_type":"job_board",
                  "base_url":f"https://source{i}.example.com/jobs"} for i in range(53)]
        statuses={s["source_id"]:{"status":"http_403","coverage":"blocked_or_failed"}
                  for s in sources}
        batches=[]
        with patch.object(worker,"discover_searxng",
                          return_value=({"status":"searxng_empty","engines_used":[]},[])):
            for slot in range(14):
                log,jobs=worker.site_index_fallback(sources,statuses,slot,batch_size=4)
                self.assertLessEqual(len(log),4)
                self.assertEqual(jobs,[])
                batches.extend(row["source_id"] for row in log)
        self.assertEqual(len(set(batches)),53)
        self.assertEqual(len(batches),56)
        self.assertEqual(sum(s["status"]=="http_403" for s in statuses.values()),53)
        self.assertTrue(all("site_index=" in s["coverage"] for s in statuses.values()))

    def test_restricted_ats_get_one_index_slot_without_starving_other_sources(self):
        ats = [{"source_id":f"ats-{i}", "source_type":"ats",
                "base_url":f"https://ats{i}.example.com/jobs"} for i in range(5)]
        boards = [{"source_id":f"board-{i:02d}", "source_type":"job_board",
                   "base_url":f"https://board{i}.example.org/jobs"} for i in range(37)]
        sources = ats + boards
        statuses = {src["source_id"]:{"status":"http_403",
                    "coverage":"blocked_or_failed"} for src in sources}
        all_ids, all_ats, all_boards = set(), set(), set()
        with patch.object(worker, "discover_searxng",
                          return_value=({"status":"searxng_results",
                                         "engines_used":["bing"]}, [])) as index:
            for slot in range(24):
                index.reset_mock()
                checks, jobs = worker.site_index_fallback(
                    sources, statuses, slot, batch_size=4)
                self.assertEqual(jobs, [])
                self.assertEqual(index.call_count, 4)
                self.assertEqual(len(checks), 4)
                ids = [x["source_id"] for x in checks]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertTrue(any(i.startswith("ats-") for i in ids))
                all_ids.update(ids)
                all_ats.update(i for i in ids if i.startswith("ats-"))
                all_boards.update(i for i in ids if i.startswith("board-"))
        self.assertEqual(len(all_ats), 5)
        self.assertEqual(len(all_boards), 37)
        self.assertEqual(len(all_ids), len(sources))
        self.assertTrue(all(s["status"] == "http_403" for s in statuses.values()))
        self.assertTrue(all("site_index=" in s["coverage"]
                            for s in statuses.values()))

    def test_no_direct_bypass_for_inaccessible_urls_when_index_unavailable(self):
        source={"source_id":"company","source_type":"employer_direct",
                "base_url":"https://company.example.com/careers"}
        status={"company":{"status":"http_403","coverage":"blocked_or_failed"}}
        with patch.object(worker,"discover_searxng",
                          return_value=({"status":"searxng_unavailable_or_invalid_json"},[])):
            checked,jobs=worker.site_index_fallback([source],status,slot=0)
        self.assertEqual(jobs,[])
        self.assertEqual(checked[0]["status"],"searxng_unavailable_or_invalid_json")
        self.assertEqual(status["company"]["status"],"http_403")
        self.assertEqual(status["company"]["site_index_candidates"],0)

    def test_only_registered_ats_tenants_can_recover_indexed_jobs(self):
        families = (
            ("workday", "https://www.myworkdayjobs.com/",
             "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/123",
             "site:myworkdayjobs.com"),
            ("freshteam-ats", "https://freshteam.com/",
             "https://designstudio.freshteam.com/jobs/123",
             "site:freshteam.com"),
            ("softgarden-ats", "https://career.softgarden.de/",
             "https://acme.career.softgarden.de/job/123",
             "site:career.softgarden.de"),
            ("successfactors-ats", "https://career2.successfactors.eu/",
             "https://career5.successfactors.eu/careers/job/123",
             "site:successfactors.eu"),
        )
        for source_id, root, good, prefix in families:
            with self.subTest(source_id=source_id):
                self.assertTrue(worker._same_public_host(good, root, source_id))
                self.assertFalse(worker._same_public_host(good, root, "google-jobs"))
                self.assertFalse(worker._same_public_host(
                    "https://attacker.example.com/" + source_id, root, source_id))
                self.assertFalse(worker._same_public_host(
                    good.replace("https://", "http://"), root, source_id))
                self.assertFalse(worker._same_public_host(
                    good.replace(".com/", ".com.evil.net/")
                        .replace(".de/", ".de.evil.net/")
                        .replace(".eu/", ".eu.evil.net/"),
                    root, source_id))
                source = {"source_id":source_id, "base_url":root}
                self.assertTrue(worker._source_site_index_query(source).startswith(prefix))
        self.assertFalse(worker._same_public_host(
            "https://foo.freshteam.com/jobs/123", "https://freshteam.com/",
            "indeed-nl"))
        self.assertTrue(worker._same_public_host(
            "https://employer.example.com/jobs/123",
            "https://employer.example.com/careers", "company-employer"))
        self.assertFalse(worker._same_public_host(
            "https://jobs.employer.example.com/jobs/123",
            "https://employer.example.com/careers", "company-employer"))

    def test_blocked_ats_site_index_recovers_tenant_roles_without_claiming_access(self):
        source = {"source_id":"freshteam-ats", "source_type":"ats",
                  "base_url":"https://freshteam.com/", "source_name":"Freshteam public ATS"}
        status = {"freshteam-ats":{"status":"http_403","coverage":"blocked_or_failed"}}
        url = "https://designstudio.freshteam.com/jobs/wordpress-role-123"
        candidates = [
            {"url":url,"source_id":"google-jobs","source_type":"discovery",
             "title":"Remote WordPress Developer",
             "review_status":"unverified","evidence":"Public search index"},
            {"url":"https://freshteam.com.evil.example/jobs/123",
             "source_id":"google-jobs","review_status":"unverified"},
            {"url":"https://another.example.com/jobs/123",
             "source_id":"google-jobs","review_status":"unverified"},
        ]
        queries = []
        def search(query, index):
            queries.append(query)
            return ({"status":"searxng_results","engines_used":["bing"]}, candidates)
        with patch.object(worker,"discover_searxng",side_effect=search):
            checked, leads = worker.site_index_fallback([source],status,slot=0)
        self.assertEqual(len(queries),1)
        self.assertIn("site:freshteam.com",queries[0])
        self.assertEqual([lead["url"] for lead in leads],[url])
        self.assertEqual(leads[0]["source_id"],"freshteam-ats")
        self.assertEqual(leads[0]["source_type"],"ats")
        self.assertEqual(leads[0]["review_status"],"unverified")
        self.assertIn("unverified",leads[0]["evidence"])
        self.assertEqual(status["freshteam-ats"]["status"],"http_403")
        self.assertEqual(status["freshteam-ats"]["site_index_candidates"],1)
        self.assertEqual(checked[0]["accepted"],1)

    def test_browser_unavailable_is_honest(self):
        self.assertEqual(worker.render_with_chrome("https://example.com/", ""), ("browser_unavailable", ""))


if __name__ == "__main__":
    unittest.main()
