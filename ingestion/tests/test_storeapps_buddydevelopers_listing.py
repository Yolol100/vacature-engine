import unittest

from vacature_ingestion.source_batch import parse_page


STORE = "https://www.storeapps.org/careers/"
BUDDY = "https://buddydevelopers.com/career/"
META = {"status": 200, "content_type": "text/html"}
STATE = {"page": 1, "cursor": None, "page_keys": []}
FORM = b"""<form><select><option>WordPress Developer</option></select></form>"""
STORE_LIST = b"""<section class="wide"><div class="row">
  <div class="column one-half"><aside><h3>Customer Success Engineer</h3>
  <a href="#apply">Apply Now</a></aside></div>
  <div class="column one-half last"><aside><h3>WordPress &amp; WooCommerce Plugin Developer</h3>
  <a href="#apply">Apply Now</a></aside></div></div></section>"""
BUDDY_LIST = b"""<section class="section bg-white"><div class="section-inner">
  <div class="grid grid-cols-1 md:grid-cols-2 gap-6 mb-14 max-w-4xl mx-auto">
  <div class="card p-8 flex flex-col"><h3>Business Development Expert</h3></div>
  <div class="card p-8 flex flex-col"><h3>Sales &amp; Marketing Specialist</h3></div>
  </div></div></section>"""


def parse(source, url, page):
    task = {"kind": "html", "base_url": url, "source_ids": [source], "params": {}}
    return parse_page(task, url, page, META, STATE)


class StoreAppsBuddyDevelopersTests(unittest.TestCase):
    def test_exact_listings_not_candidates(self):
        for source, url, raw in (("company-storeapps",STORE,STORE_LIST),
                                 ("company-buddydevelopers",BUDDY,BUDDY_LIST)):
            with self.subTest(url=url):
                result = parse(source, url, raw + FORM)
                self.assertTrue(result["listing"])
                self.assertEqual(result["records"], 2)
                self.assertFalse(result["complete"])
                self.assertEqual(result["candidates"], [])

    def test_forms_hidden_lists_wrong_scope_and_ambiguity(self):
        for source, url, raw in (("company-storeapps",STORE,STORE_LIST),
                                 ("company-buddydevelopers",BUDDY,BUDDY_LIST)):
            with self.subTest(url=url):
                for invalid in (FORM, b"<div hidden>" + raw + b"</div>", raw + raw,
                                raw.replace(b"<h3>", b"<h3 hidden>")):
                    self.assertEqual(parse(source, url, invalid)["records"], 0)
                self.assertEqual(parse("unrelated-company", url, raw)["records"], 0)
                self.assertEqual(parse(source, url + "?other=true", raw)["records"], 0)
