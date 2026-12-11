import unittest
from vacature_ingestion.source_batch import parse_page

URL = "https://theme.co/careers"
TASK = {"base_url":URL, "kind":"html", "source_ids":["company-themeco"], "params":{}}
META = {"status":200,"content_type":"text/html"}
STATE = {"page":1,"cursor":None,"page_keys":[]}
TEMPLATE = b"""<section class="tco-careers-section"><div><h2>Openings</h2>
<ul class="tco-careers-available-positions">
<li><div><header class="tco-flex"><h3>Frontend Developer</h3>
<a href="https://go.theme.co/careers">Apply</a></header><ul><li>Skill</li></ul></div></li>
<li><div><header class="tco-flex"><h3>Backend Developer</h3></header></div></li>
</ul></div></section>"""

class ThemecoListingTests(unittest.TestCase):
    def test_counts_roles_without_turning_shared_form_into_candidate(self):
        x=parse_page(TASK,URL,TEMPLATE,META,STATE)
        self.assertEqual(x["records"],2)
        self.assertFalse(x["complete"])
        self.assertEqual(x["candidates"],[])

    def test_wrong_section_missing_hidden_and_wrong_source_fail_closed(self):
        for t, html in [
            (TASK,TEMPLATE.replace(b'tco-careers-section',b'about')),
            (TASK,TEMPLATE.replace(b'<h3>Backend',b'<h3 hidden>Backend')),
            (TASK,TEMPLATE.replace(b'<header class="tco-flex"><h3>',b'<header><h3>')),
            ({**TASK,"source_ids":["other"]},TEMPLATE),
        ]:
            self.assertEqual(parse_page(t,URL,html,META,STATE)["records"],0)
