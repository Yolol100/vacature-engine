"""Independent reduced fixtures for the third employer-card batch."""
import unittest
from vacature_ingestion.career_listing import PROFILES, official_role_cards, exact_role_url
from vacature_ingestion.career_state import DECLARATIONS
from vacature_ingestion.source_batch import parse_page
from vacature_ingestion.source_recovery import OFFICIAL_BROWSER_HINTS
from test_source_recovery import ledger, employer

META={"status":200,"content_type":"text/html; charset=utf-8"}
STATE={"page":1,"cursor":None,"page_keys":[]}
FIXTURES=[["https://encelyte.com/careers","/careers/fixture-role","<main><div class=\"overflow-hidden divide-y\"><a class=\"group flex w-full scroll-mt-28 items-center justify-between\" href=\"{url}\"><h3 class=\"font-sans font-semibold text-white\">{title}</h3><p>Remote</p></a></div></main>"],["https://infinum.com/careers/","/careers/fixture-role/","<ul class=\"block-jobs-filter__jobs-wrapper js-block-jobs-filter-container\"><li class=\"job-item js-block-jobs-filter-job\"><a class=\"job-item__link\" href=\"{url}\"><p class=\"job-item__title\">{title}</p></a></li></ul>"],["https://www.ivlcreatives.com/team/careers","/careers/fixture-role","<div class=\"open_positions_component w-dyn-items\"><div class=\"row w-dyn-item\"><a class=\"job_title_link w-inline-block\" href=\"{url}\"><div class=\"text-size-large-n\">{title}</div></a></div></div>"],["https://parachutedesign.ca/careers/","/careers/fixture-role/","<section class=\"career-intro-section\"><ul class=\"accordion-list\"><li><a class=\"smart-animation animation--from-bottom-fade\" href=\"{url}\">{title}</a></li></ul></section>"],["https://www.sanity.io/careers","/careers/fixture-role","<ul class=\"flex flex-col md:col-span-8\"><li class=\"group relative border-t border-border-base py-24\"><a class=\"absolute inset-0\" href=\"{url}\"><span class=\"sr-only\">{title}</span></a></li></ul>"],["https://careers.thatworks.agency/","/jobs/fixture-role","<main><div class=\"scroll-mt-24\"><aside class=\"bg-white shadow-panel\"><a class=\"group flex items-center justify-between no-underline\" href=\"{url}\"><h3 class=\"font-semibold\">{title}</h3></a></aside></div></main>"],["https://careers.vaimo.com/jobs","/jobs/123456-fixture-role","<div class=\"jobs-list-container\"><ul class=\"company-links\"><li class=\"w-full\"><a class=\"@sm:line-clamp-2 flex wrap-anywhere\" href=\"{url}\">{title}</a></li></ul></div>"],["https://saytar.net/careers/","/career/fixture-role/","<div class=\"e-con-inner\"><div class=\"sx-card card-shadow\"><div><h3 class=\"elementor-heading-title elementor-size-default\">{title}</h3></div><div><a class=\"elementor-button elementor-button-link elementor-size-sm\" href=\"{url}\"><span>View role</span></a></div></div></div>"]]
HINTS=["company-flowout","company-foursets","company-framer","company-hygraph","company-kortingscodeheld","company-mmg-studio","company-monterail","company-proof-of-work-studio","company-refokus","company-shopware","company-storyblok","company-sylius","company-walterions"]
SAYTAR=FIXTURES[-1]

def task(u):
    return {"kind":"html","source_ids":[PROFILES[u].source_id],"base_url":u,"params":{}}

class ThirdBatchTests(unittest.TestCase):
    def test_profiles_and_candidate_fit(self):
        for u,href,m in FIXTURES:
            with self.subTest(url=u):
                for title,count in (("Sales Manager",0),("WordPress Developer",1)):
                    raw=m.format(url=href,title=title).encode()
                    cards=official_role_cards(task(u),u,raw,META,STATE)
                    self.assertEqual(len(cards),1)
                    self.assertEqual(cards[0]["title"],title)
                    self.assertEqual(cards[0]["url"],exact_role_url(href,u))
                    out=parse_page(task(u),u,raw,META,STATE)
                    self.assertEqual(out["records"],1)
                    self.assertTrue(out["listing"])
                    self.assertFalse(out["complete"])
                    self.assertEqual(len(out["candidates"]),count)
                    self.assertTrue(all(c["verification_status"]=="discovery_only" for c in out["candidates"]))

    def test_exact_scope_and_hidden_cards(self):
        for u,href,m in FIXTURES:
            with self.subTest(url=u):
                mk=lambda link,title:m.format(url=link,title=title).encode()
                raw=mk(href,"Sales Manager")
                for bad in (mk("https://unrelated.example"+href,"Sales Manager"),
                            mk(href+"?token=x","Sales Manager"),mk(href+"#apply","Sales Manager"),
                            b'<div hidden>'+raw+b'</div>',b'<div aria-hidden="true">'+raw+b'</div>',
                            raw+mk(href,"Different Manager"),
                            ('<a href="'+href+'">Sales Manager</a>').encode()):
                    self.assertEqual(official_role_cards(task(u),u,bad,META,STATE),[])
                for t,meta,state in ((dict(task(u),source_ids=["other"]),META,STATE),
                                    (dict(task(u),params={"q":"other"}),META,STATE),
                                    (task(u),dict(META,status=403),STATE),
                                    (task(u),META,dict(STATE,page=2))):
                    self.assertEqual(official_role_cards(t,u,raw,meta,state),[])

    def test_general_application_is_not_role_card(self):
        u,_,m=FIXTURES[1]
        raw=m.format(url="/careers/open-job-application/",title="Open Job Application").encode()
        self.assertEqual(official_role_cards(task(u),u,raw,META,STATE),[])
        self.assertFalse(parse_page(task(u),u,raw,META,STATE)["listing"])

    def test_sibling_title_and_link_must_be_unique_in_same_closed_card(self):
        u,href,m=SAYTAR
        raw=m.format(url=href,title="WordPress Developer").encode()
        cases=(raw.replace(b"<h3 class=",b"<h3 hidden class="),
               raw.replace(b"<a class=",b"<a hidden class="),
               raw.replace(b"</h3>",b'</h3><h3 class="elementor-heading-title elementor-size-default">Other Title</h3>'),
               raw.replace(b"</a>",b'</a><a class="elementor-button elementor-button-link elementor-size-sm" href="/career/other-role/">View role</a>'),
               raw.replace(b"</h3></div><div>",b'</h3></div></div><div class="sx-card card-shadow"><div>'),
               raw.replace(b"<span>View role</span>",b'<div class="sx-card card-shadow">Nested card</div>'),
               raw[:-12])
        for bad in cases:
            self.assertEqual(official_role_cards(task(u),u,bad,META,STATE),[])

    def test_new_no_hiring_observations_not_exclusion(self):
        for u in ("https://evoex.eu/en/careers/","https://finsweet.com/jobs/home","https://litzdigital.com/about/careers/"):
            sid,h,p=DECLARATIONS[u]
            t={"kind":"html","source_ids":[sid],"base_url":u,"params":{}}
            raw=("<h2>"+h+"</h2><p>"+p+"</p>").encode()
            x=parse_page(t,u,raw,META,STATE)
            obs=x["official_no_hiring_statement"]
            self.assertFalse(obs["proves_complete_listing"])
            self.assertFalse(obs["employer_exclusion"])
            self.assertFalse(x["complete"])
            self.assertNotIn("official_no_hiring_statement",parse_page(t,u,b'<div hidden>'+raw+b'</div>',META,STATE))

    def test_new_hints_nonexecuting_and_denials(self):
        for sid in HINTS:
            u,target,_=OFFICIAL_BROWSER_HINTS[sid]
            row=employer(sid,u)
            rep,rows=ledger([row],{sid:("page_only","page_has_no_proven_job_listing")})
            a=rows[sid]["controller_recovery"]
            self.assertEqual(a["public_url"],target)
            self.assertFalse(a["automatic_fetch"])
            self.assertEqual(a["coverage_effect"],"none")
            self.assertEqual(rep["verified_count"],0)
            for reason in ("http_403","http_429","robots_disallow","connector_egress_dns_changed"):
                _,r=ledger([row],{sid:("blocked",reason)})
                self.assertNotIn("public_url",r[sid]["controller_recovery"])

if __name__=="__main__":
    unittest.main()
