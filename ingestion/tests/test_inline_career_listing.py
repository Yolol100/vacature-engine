from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vacature_ingestion.career_listing import MALLARD_CAREERS, official_inline_card_records
from vacature_ingestion.source_batch import initial_state, report, routes_for, run_batch

META = {"status": 200, "content_type": "text/html"}
ROW = {"source_id": "company-mallard-claret", "source_name": "Mallard & Claret",
       "source_type": "employer_direct", "base_url": MALLARD_CAREERS,
       "access_mode": "official_careers", "status": "active"}


def card(title, mask=""):
    return f'<li class="open-positions__list__item" {mask}><h3>{title}</h3><div>Remote available</div></li>'


def html(*cards, count="02"):
    return ('<section class="open-positions" id="open-positions">'
            f'<h3>Open positions <span class="open-positions__count">({count})</span></h3>'
            '<ul class="open-positions__list">' + "".join(cards) + '</ul></section>').encode()


class InlineProof(TestCase):
    def setUp(self):
        self.p = routes_for([ROW], [], {"max_posting_age_days": 14, "target_role_families": "wordpress_ecosystem"})
        self.task, = self.p["tasks"]
        self.state = initial_state(self.p)["tasks"][self.task["task_id"]]

    def check(self, payload, task=None, url=MALLARD_CAREERS):
        return official_inline_card_records(task or self.task, url, payload, META, self.state)

    def test_real_titles_count_without_invented_apply_links(self):
        data = self.check(html(card("WordPress Developer"), card("Creative Developer")))
        self.assertEqual([x["title"] for x in data], ["WordPress Developer", "Creative Developer"])
        self.assertTrue(all("url" not in x for x in data))

    def test_explicit_scope_and_count_are_required(self):
        valid = html(card("WordPress Developer"), card("Creative Developer"))
        for source in (dict(self.task, source_ids=["other"]), dict(self.task, params={"preview": True})):
            self.assertEqual(self.check(valid, source), [])
        self.assertEqual(self.check(valid, url=MALLARD_CAREERS+"?sort=1"), [])
        for data in (html(card("WordPress Developer"),count="02"),
                     html(card("WordPress Developer"),card("WordPress Developer")),
                     html(card("WordPress Developer"),card("Creative Developer",'hidden')),
                     html(card("WordPress Developer</h3><h3>Creative Developer"),card("placeholder").replace("<h3>placeholder</h3>","")),
                     valid.replace(b'id="open-positions"',b'id="other"')):
            self.assertEqual(self.check(data), [])

    def test_report_distinguishes_listing_from_candidates(self):
        class Fixture:
            def get(self, url):
                assert url == MALLARD_CAREERS
                return META, html(card("WordPress Developer"), card("Creative Developer"))
        with TemporaryDirectory() as d:
            r = report(self.p, run_batch(self.p, Path(d)/"state.json", reader=Fixture()))
        self.assertEqual(r["listing_outcome_counts"], {"records_observed": 1})
        self.assertFalse(r["sources"][0]["pagination_complete"])
        self.assertEqual(r["candidate_discovery"], [])
        self.assertEqual(r["verified_count"], 0)


class ExtraInlineProof(TestCase):
    def extract(self, key, url, payload):
        task={"base_url":url,"kind":"html","source_ids":[key]}
        return official_inline_card_records(task,url,payload.encode(),META,{"page":1,"cursor":None})

    def test_wpbay_ignores_marketplace_promotion_and_uses_visible_count(self):
        url="https://wpbay.com/careers/"
        payload=("""<section class="wpbay-careers"><h3>Sell plugins</h3>
            <span class="wpbay-count">1 positions</span><div class="wpbay-grid">
            <article class="wpbay-role"><h3>Full Stack WordPress Developer</h3></article>
            </div></section>""")
        r=self.extract("company-wpbay",url,payload)
        self.assertEqual(r,[{"title":"Full Stack WordPress Developer","company":"WPBay"}])
        self.assertEqual(self.extract("company-wpbay",url,payload.replace("1 positions","2 positions")),[])
        self.assertEqual(self.extract("other",url,payload),[])

    def test_superbthemes_counts_only_exact_role_section_after_marker(self):
        url="https://superbthemes.com/careers/"
        payload=("""<div class="superbthemes-careers-page-inner"><h3>Open positions</h3>
            <div class="superbthemes-job-wrapper"><div class="superbthemes-job">
            <div class="superbthemes-job-description"><h3>Gutenberg-Focused Designer</h3></div>
            <a href="mailto:test@example.invalid">Apply</a></div></div></div>
            <div class="superbthemes-careers-page-inner"><h3>About us</h3></div>""")
        r=self.extract("company-superbthemes",url,payload)
        self.assertEqual(r,[{"title":"Gutenberg-Focused Designer","company":"SuperbThemes"}])
        self.assertEqual(self.extract("company-superbthemes",url,payload.replace("Open positions","Other")),[])
        self.assertEqual(self.extract("company-superbthemes",url,payload.replace('class="superbthemes-job"','hidden class="superbthemes-job"')),[])
