"""Reviewed vacancy cards remain bounded discovery, never verified matches."""
import unittest
from vacature_ingestion.career_listing import PROFILES, official_role_cards
from vacature_ingestion.source_batch import parse_page

META = {"status": 200, "content_type": "text/html"}
STATE = {"page": 1, "cursor": None, "page_keys": []}
FIXTURES = [
    ("https://sitecare.com/careers/", "https://sitecare.applytojob.com/apply/AbC0123456/Fixture-Role?source=Our%20Career%20Page%20Widget",
     '<div class="sitecare-careers"><details class="sitecare-job"><summary><span class="sitecare-job-title">{title}</span></summary><div><a class="wp-block-button__link wp-element-button" href="{href}">Apply</a></div></details></div>'),
    ("https://sylius.com/company/join/", "/job-offer/fixture-role/",
     '<div class="post-type-page"><div class="wp-block-group alignwide"><a class="lead-bold text-lead mb-2 d-inline-block" href="{href}">{title}</a><a href="{href}">Read more</a></div></div>'),
    ("https://careers.shopware.com/en/", "https://shopwareag.recruitee.com/l/en/o/fixture-role",
     '<ul class="collapsible--content"><li><a class="tw-group tw-relative tw-flex tw-flex-col tw-gap-2" href="{href}"><span class="type-body-lg tw-font-semibold">{title}</span><span>Remote</span></a></li></ul>'),
    ("https://wpmudev.com/careers/", "/career/fixture-role/",
     '<div class="dev-jobs__items"><div class="dev-jobs__item"><a class="dev-jobs__item-link" href="{href}" aria-label="Visit job posting page"></a><div><h4>{title}</h4></div></div></div>'),
    ("https://www.refokus.com/careers", "/careers/fixture-role",
     '<div class="c-roles_list w-dyn-items"><div class="c-role_item w-dyn-item"><h3 class="c-heading-7">{title}</h3><div><a class="c-button cc-main w-inline-block" href="{href}">Apply now</a></div></div></div>'),
    ("https://careers.godaddy/jobs/search", "/jobs/fixture-role",
     '<article class="job-search-results-card-col"><h3 class="card-title job-search-results-card-title"><a href="{href}">{title}</a></h3><a href="{href}">Read more</a></article>'),
    ("https://directus.com/careers", "./careers/fixture-role",
     '<div class="framer-1aj2m11-container"><div class="framer-hh9m2w"><div class="framer-1v5vf84"><p>{title}</p></div><div><a class="framer-1b5emzg framer-1ei4roq" href="{href}">Learn more</a></div></div></div>'),
]

class ReviewedCoverageTests(unittest.TestCase):
    def test_role_cards(self):
        for url, href, markup in FIXTURES:
            with self.subTest(url=url):
                profile = PROFILES[url]
                task = {"kind": "html", "base_url": url, "params": {}, "source_ids": [profile.source_id]}
                make = lambda h, t: markup.format(href=h, title=t).encode()
                raw = make(href, "WordPress Developer")
                cards = official_role_cards(task, url, raw, META, STATE)
                self.assertEqual(len(cards), 1)
                self.assertEqual(cards[0]["title"], "WordPress Developer")
                self.assertEqual(cards[0]["company"], profile.company)
                self.assertNotIn("?", cards[0]["url"])
                result = parse_page(task, url, raw, META, STATE)
                self.assertTrue(result["listing"])
                self.assertFalse(result["complete"])
                self.assertEqual(result["records"], 1)
                self.assertEqual(len(result["candidates"]), 1)
                self.assertEqual(result["candidates"][0]["verification_status"], "discovery_only")
                for bad in (make("https://other.example/fixture", "WordPress Developer"),
                            make(href + "?redirect=/other", "WordPress Developer"),
                            make(href + "#fake", "WordPress Developer"),
                            b'<div hidden>'+raw+b'</div>', b'<a href="/jobs/a">navigation</a>',
                            raw+make(href, "Conflicting title")):
                    self.assertEqual(official_role_cards(task, url, bad, META, STATE), [])
                self.assertEqual(official_role_cards(dict(task, source_ids=["wrong"]), url, raw, META, STATE), [])
                self.assertEqual(official_role_cards(task, url, raw, dict(META,status=403), STATE), [])

    def test_non_wordpress_roles_improve_readability_not_match_count(self):
        for url, href, markup in FIXTURES:
            with self.subTest(url=url):
                task = {"kind": "html", "base_url": url, "params": {}, "source_ids": [PROFILES[url].source_id]}
                raw = markup.format(href=href,title="Regional Sales Director").encode()
                result = parse_page(task, url, raw, META, STATE)
                self.assertEqual(result["records"], 1)
                self.assertEqual(result["candidates"], [])
                self.assertFalse(result["complete"])
