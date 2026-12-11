"""Coverage is scoped to visible official evidence, not complete listings."""
import unittest
from vacature_ingestion.career_listing import PROFILES, official_role_cards
from vacature_ingestion.career_state import official_no_hiring_statement
from vacature_ingestion.source_batch import initial_state, parse_page, report, routes_for

META = {"status": 200, "content_type": "text/html"}
STATE = {"page": 1, "cursor": None, "page_keys": []}
FIXTURES = [
    ("https://wp-media.me/", "https://saasglobal.teamtailor.com/jobs/123456-fixture-role",
     '<section class="main-section section-gray-light section-with-shadow"><a class="job-item" href="{href}"><h3 class="job-title">WordPress Developer</h3></a><a class="job-item join-us" href="https://saasglobal.teamtailor.com/">Join us</a></section>'),
    ("https://www.mmg.studio/careers", "/careers/fixture-role",
     '<div class="careers-cms_list w-dyn-items"><div class="careers-card_wrapper"><h3 class="heading-style-h5">WordPress Developer</h3><a class="button is-link w-inline-block" href="{href}">Learn more</a><a class="absolute-link w-inline-block" href="{href}">Remote</a></div></div>'),
    ("https://www.monterail.com/careers", "/careers/fixture-role",
     '<div class="flex flex-col items-start gap-24 border-b border-gray-700 py-32"><h3 class="font-dr text-24">WordPress Developer</h3><a class="button button--primary button--white" href="{href}">More</a></div>'),
]

class AllSourcesShapeTests(unittest.TestCase):
    def test_exact_profiles_are_only_discovery(self):
        for url, href, markup in FIXTURES:
            with self.subTest(url=url):
                task = {"kind": "html", "base_url": url, "params": {}, "source_ids": [PROFILES[url].source_id]}
                raw = markup.format(href=href).encode()
                cards = official_role_cards(task, url, raw, META, STATE)
                self.assertEqual(len(cards), 1)
                self.assertEqual(cards[0]["title"], "WordPress Developer")
                result = parse_page(task, url, raw, META, STATE)
                self.assertTrue(result["listing"])
                self.assertFalse(result["complete"])
                self.assertEqual(result["records"], 1)
                self.assertEqual(result["candidates"][0]["verification_status"], "discovery_only")
                for bad in (markup.format(href=href+"?next=x").encode(), b'<div hidden>'+raw+b'</div>',
                            raw+raw.replace(b"WordPress Developer",b"Contradictory role"),
                            markup.format(href="https://example.org/role").encode()):
                    self.assertEqual(official_role_cards(task,url,bad,META,STATE),[])
                self.assertEqual(official_role_cards(dict(task,source_ids=["wrong"]),url,raw,META,STATE),[])

    def test_duplicate_presentation_link_must_match(self):
        url, href, markup = FIXTURES[1]
        task = {"kind":"html", "base_url":url, "source_ids":["company-mmg-studio"]}
        raw = markup.format(href=href).replace('absolute-link w-inline-block" href="/careers/fixture-role','absolute-link w-inline-block" href="/careers/different-role').encode()
        self.assertEqual(official_role_cards(task,url,raw,META,STATE),[])

    def test_no_hiring_is_not_complete_and_requires_exact_visible_marker(self):
        fixtures = [
            ("https://poststatus.com/jobs/", "post-status-jobs", b'<h2>Open WordPress Vacancies</h2><p>There are currently no vacancies.</p>'),
            ("https://www.wpzoom.com/careers/", "company-wpzoom", b'<h2>Current Openings</h2><p>No available positions at the moment.</p>'),
            ("https://codeable.applytojob.com/", "company-codeable", b'<h2>There are no open positions at this time.</h2>'),
        ]
        for url, sid, raw in fixtures:
            with self.subTest(url=url):
                task = {"kind":"html", "base_url":url, "source_ids":[sid]}
                marker = official_no_hiring_statement(task,url,raw,META,STATE,[],[])
                self.assertEqual(marker["scope"],"static_careers_page_only")
                self.assertFalse(marker["proves_complete_listing"])
                for html, records, nexts in ((b'<div hidden>'+raw+b'</div>',[],[]),(raw,[{"title":"Live role"}],[]),(raw,[],["/next"])):
                    self.assertIsNone(official_no_hiring_statement(task,url,html,META,STATE,records,nexts))

    def test_restricted_and_closed_sources_have_no_automated_requests(self):
        raw = {
            "jobdex-eu": "https://jobdex.io/",
            "remote-rocketship": "https://www.remoterocketship.com/",
            "jobspresso": "https://jobspresso.co/find-a-job/",
            "remote-com": "https://remote.com/jobs",
            "control": "https://example.org/jobs",
        }
        rows = [{"source_id": sid, "source_name": sid, "source_type":"discovery",
                 "access_mode":"public_web", "base_url":url, "status":"active"}
                for sid, url in raw.items()]
        plan = routes_for(rows, [], {"max_posting_age_days": 14,
                                    "target_role_families": "wordpress_ecosystem", "provider_chain": True})
        findings = {row["source_id"]: row for row in plan["sources"]}
        self.assertEqual(set(findings), set(raw))
        self.assertEqual([row["source_ids"] for row in plan["tasks"]], [["control"]])
        for sid in tuple(raw)[:3]:
            self.assertEqual(findings[sid]["reason"], "provider_terms_no_automated_collection")
        self.assertEqual(findings["remote-com"]["reason"], "provider_catalog_closed")
        result = report(plan, initial_state(plan))
        for row in result["sources"]:
            if row["source_id"] == "control":
                continue
            self.assertEqual(row["status"], "not_reached")
            recovery = row["controller_recovery"]
            self.assertEqual(recovery["route"], "do_not_reactivate")
            self.assertFalse(recovery["automatic_fetch"])
            self.assertNotIn("public_url", recovery)
