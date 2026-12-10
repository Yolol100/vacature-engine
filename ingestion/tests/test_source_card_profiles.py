"""Independent fixtures for the batched source-card profiles."""
import unittest
from vacature_ingestion.career_listing import PROFILES, official_role_cards
from vacature_ingestion.source_batch import parse_page

META={"status":200,"content_type":"text/html; charset=utf-8"}
STATE={"page":1,"cursor":None,"page_keys":[]}
# Actual structure reduced to synthetic role titles and identifiers.
FIXTURES = (
    ("https://careers.multidots.com/", "/careers/fixture-role/",
     '<div class="job-listing-details"><div class="job-listing-box"><h3 class="name"><a href="{url}">{title}</a></h3></div></div>'),
    ("https://zenwp.co/careers/", "/careers/junior-support-engineer-non-usa/",
     '<div class="entry-content-wrapper"><section class="av_textblock_section"><div class="avia_textblock"><p><a href="{url}">{title}</a></p></div></section></div>'),
    ("https://authenticjobs.com/", "/job/1234/fixture-role/",
     '<ol class="job-list"><li class="job-card"><a class="job-card__link" href="{url}"><span><h3>{title}</h3></span><span>Example employer</span></a></li></ol>'),
    ("https://wpcareerhub.com/jobs/", "/job/fixture-role/",
     '<div class="wch-jobs-list"><article class="wch-job-row"><h2 class="wch-job-title"><a href="{url}">{title}</a></h2></article></div>'),
    ("https://nodesk.co/remote-jobs/europe/", "/remote-jobs/fixture-role/",
     '<ul class="list mv0 pl0"><li class="dt-s dt-ns pa3 w-100"><h2 class="fw6 lh-title"><a href="{url}">{title}</a></h2></li></ul>'),
    ("https://4dayweek.io/jobs", "/job/fixture-role-at-employer-a123b456",
     '<div class="group relative grid"><h3 class="line-clamp-2 font-bold"><a class="group-hover:underline" href="{url}">{title}</a></h3></div>'),
    ("https://euremotejobs.com/", "/job/fixture-role/",
     '<div class="job-listings-container"><a class="job-card-link" href="{url}"><h2 class="job-title">{title}</h2><div>Example employer</div></a></div>'),
    ("https://www.awwwards.com/jobs/", "/jobs/fixture-role.html",
     '<ul class="grid-cards js-ajax-entries"><li><div class="card-job"><h3 class="card-job__title"><a href="{url}">{title}</a></h3></div></li></ul>'),
)


def task(url):
    return {"kind":"html","source_ids":[PROFILES[url].source_id],"base_url":url,"params":{}}


class SourceCardBatchTests(unittest.TestCase):
    def test_eight_profiles_recognize_content_without_promoting_roles(self):
        for url, href, markup in FIXTURES:
            with self.subTest(url=url):
                raw=markup.format(url=href,title="Sales Manager").encode()
                rows=official_role_cards(task(url),url,raw,META,STATE)
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]["title"],"Sales Manager")
                if not PROFILES[url].source_id.startswith("company-"):
                    self.assertEqual(rows[0]["company"],"")
                out=parse_page(task(url),url,raw,META,STATE)
                self.assertEqual(out["records"],1)
                self.assertTrue(out["listing"])
                self.assertFalse(out["complete"])
                self.assertEqual(out["candidates"],[])

    def test_existing_wordpress_candidates_are_not_duplicated(self):
        for url,href,markup in FIXTURES:
            with self.subTest(url=url):
                raw=markup.format(url=href,title="WordPress Developer").encode()
                out=parse_page(task(url),url,raw,META,STATE)
                self.assertEqual(out["records"],1)
                self.assertEqual(len(out["candidates"]),1)
                self.assertEqual(out["candidates"][0]["verification_status"],"discovery_only")
                self.assertFalse(out["complete"])

    def test_negative_scope_visibility_identity_and_conflicting_cards(self):
        for url,href,markup in FIXTURES:
            with self.subTest(url=url):
                mk=lambda link,title:markup.format(url=link,title=title).encode()
                raw=mk(href,"Sales Manager")
                for bad in (mk("https://unrelated.example"+href,"Sales Manager"),
                            mk(href+"?other=1","Sales Manager"),
                            mk(href+"#apply","Sales Manager"),
                            b"<div hidden>"+raw+b"</div>",
                            b'<div style="display:none">'+raw+b"</div>",
                            raw+mk(href,"Different Manager"),
                            ('<a href="'+href+'">Sales Manager</a>').encode(),
                            mk("/careers/","Sales Manager")):
                    self.assertEqual(official_role_cards(task(url),url,bad,META,STATE),[])
                for t,meta,state in ((dict(task(url),source_ids=["unrelated"]),META,STATE),
                                     (dict(task(url),params={"q":"other"}),META,STATE),
                                     (task(url),dict(META,status=403),STATE),
                                     (task(url),META,dict(STATE,page=2))):
                    self.assertEqual(official_role_cards(t,url,raw,meta,state),[])

    def test_streamed_hidden_cards_are_not_static_listing_evidence(self):
        url, href, markup = FIXTURES[5]
        raw = ('<div hidden id="S:0">'+markup.format(url=href,title="Sales Manager")+'</div>').encode()
        self.assertEqual(official_role_cards(task(url),url,raw,META,STATE),[])
        out=parse_page(task(url),url,raw,META,STATE)
        self.assertFalse(out["listing"])
        self.assertFalse(out["complete"])
        self.assertEqual(out["candidates"],[])

    def test_node_title_ambiguity_and_board_navigation(self):
        url="https://authenticjobs.com/"
        markup=FIXTURES[2][2]
        raw=markup.format(url="/job/1234/fixture-role/",title="Sales Manager").replace("</h3>","</h3><h3>Other role</h3>")
        self.assertEqual(official_role_cards(task(url),url,raw.encode(),META,STATE),[])
        u="https://nodesk.co/remote-jobs/europe/"
        raw=b'<ul class="list mv0 pl0"><li><h2 class="fw6 lh-title"><a href="/remote-jobs/engineering/">Engineering</a></h2></li></ul>'
        self.assertEqual(official_role_cards(task(u),u,raw,META,STATE),[])


if __name__=="__main__":
    unittest.main()
