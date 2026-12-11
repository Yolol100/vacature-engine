from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from vacature_ingestion.source_batch import report, routes_for, run_batch

WALT = "https://walterions.io/career/"
META = {"status":200,"content_type":"text/html"}
CONFIG = {"max_posting_age_days":14,"target_role_families":"wordpress_ecosystem","provider_chain":True}

WALT_HTML = """
<div id="positions" class="elementor-element"><div class="elementor-loop-container elementor-grid">
<div class="e-loop-item jobs type-jobs status-publish"><div><div class="elementor-widget-theme-post-title">
<div class="elementor-widget-container"><h3>WordPress Developer</h3></div></div></div>
<a href="/apply">Apply</a></div></div></div>
"""


class ExactListings(TestCase):
    def check(self, source, url, raw):
        row = dict(source_id=source,source_name=source,base_url=url,source_type="employer_direct",
                   access_mode="official_careers", status="active")
        plan = routes_for([row],[],CONFIG)
        class Fixture:
            def get(self, actual):
                assert actual == url
                return META,raw.encode()
        with TemporaryDirectory() as folder:
            r = report(plan,run_batch(plan,Path(folder)/"state.json",reader=Fixture()))
        self.assertEqual(r["verified_count"],0)
        return r

    def test_walterions_uses_exact_published_loop_not_the_generic_form(self):
        r=self.check("company-walterions",WALT,WALT_HTML)
        self.assertEqual(r["listing_outcome_counts"],{"records_observed":1})
        self.assertFalse(r["candidate_discovery"])
        self.assertFalse(r["sources"][0]["pagination_complete"])
        for a,b in (('id="positions"','id="other"'),('status-publish','status-draft'),
                    ('elementor-widget-theme-post-title','random-title')):
            self.assertEqual(self.check("company-walterions",WALT,WALT_HTML.replace(a,b))["listing_outcome_counts"],
                             {"listing_unconfirmed":1})


    def test_walterions_rejects_hidden_roles_other_employers_and_generic_heading(self):
        for source,body in (
            ("another-employer",WALT_HTML),
            ("company-walterions",WALT_HTML.replace('class="e-loop-item','aria-hidden="true" class="e-loop-item')),
            ("company-walterions",WALT_HTML.replace("<h3>WordPress Developer</h3>","<h3>WordPress Developer</h3><h3>Lead</h3>")),
        ):
            with self.subTest(source=source):
                self.assertEqual(self.check(source,WALT,body)["listing_outcome_counts"],{"listing_unconfirmed":1})
