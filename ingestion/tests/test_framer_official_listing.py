from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vacature_ingestion.career_listing import official_role_cards
from vacature_ingestion.source_batch import initial_state, report, routes_for, run_batch

PAGE = "https://www.framer.com/careers/"
ROW = {"source_id": "company-framer", "source_name": "Framer", "source_type": "employer_direct",
       "base_url": PAGE, "access_mode": "official_careers", "status": "active"}
META = {"status": 200, "content_type": "text/html"}


def card(href="./product-designer", title="Product Designer", extra=""):
    return (f'<a class="framer-1jjs129 framer-15ri6b4" href="{href}" {extra}>'
            f'<div class="framer-lrntck"><p>{title}</p></div><div>Product</div><div>Remote</div></a>')


def listing(*cards):
    return ('<div id="positions" class="framer-qb8tyw"><div class="framer-i6kktg">'
            + "".join(cards) + '</div></div>').encode()


class FramerOfficialListing(TestCase):
    def setUp(self):
        self.plan = routes_for([ROW], [], {"max_posting_age_days": 14,
                              "target_role_families": "wordpress_ecosystem", "provider_chain": True})
        self.task, = self.plan["tasks"]
        self.state = initial_state(self.plan)["tasks"][self.task["task_id"]]

    def extract(self, html, *, task=None, url=PAGE):
        return official_role_cards(task or self.task, url, html, META, self.state)

    def test_resolves_relative_public_cards_with_exact_title(self):
        cards = self.extract(listing(card(), card("./tech-lead", "Tech Lead")))
        self.assertEqual({x["url"]: x["title"] for x in cards},
                         {PAGE+"product-designer": "Product Designer", PAGE+"tech-lead": "Tech Lead"})

    def test_rejects_navigation_and_external_or_ambiguous_links(self):
        rows = [card(url) for url in ("../product-designer", "/product-designer", "./product-designer?preview=1",
                "./product-designer#about", "https://other.example/careers/product-designer",
                "//www.framer.com/careers/product-designer")]
        cases = [listing(*rows), card().encode(), listing(card(extra='aria-hidden="true"')),
                 listing(card(),card(title="Different title"))]
        for payload in cases:
            with self.subTest(payload=payload):
                self.assertFalse(self.extract(payload))
        self.assertFalse(self.extract(listing(card()), task=dict(self.task, source_ids=["other"])))
        self.assertFalse(self.extract(listing(card()), url=PAGE+"?test=1"))

    def test_one_network_page_in_fixture_is_not_complete_catalog_or_match(self):
        class Reader:
            def get(self, url):
                assert url == PAGE
                return META, listing(card())
        with TemporaryDirectory() as d:
            r = report(self.plan, run_batch(self.plan, Path(d)/"checkpoint.json", reader=Reader()))
        self.assertEqual(r["listing_outcome_counts"], {"records_observed": 1})
        self.assertFalse(r["sources"][0]["pagination_complete"])
        self.assertEqual(r["verified_count"], 0)
        self.assertEqual(r["network_pages"], 1)
