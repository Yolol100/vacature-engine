"""Regression coverage for the second observed source batch."""
import unittest
from vacature_ingestion.career_listing import PROFILES, official_role_cards, exact_role_url
from vacature_ingestion.career_state import DECLARATIONS
from vacature_ingestion.source_batch import parse_page
from vacature_ingestion.source_recovery import PUBLIC_BOARD_BROWSER_HINTS, OFFICIAL_BROWSER_HINTS
from test_source_recovery import ledger, employer

META={"status":200,"content_type":"text/html; charset=utf-8"}
STATE={"page":1,"cursor":None,"page_keys":[]}
FIXTURES=[["https://careers.team.blue/","/jobs/123456-fixture-role","<ul class=\"company-links\"><li class=\"group\"><div class=\"flex w-full flex-col\"><a class=\"no-company-style wrap-anywhere hyphens-auto\" href=\"{url}\">{title}<span class=\"absolute inset-0\"></span></a></div></li></ul>"],["https://dailyremote.com/","/remote-job/fixture-role-123456","<div class=\"lst-feed\"><article class=\"lst-card js-card\"><h2 class=\"lst-card__title\"><a href=\"{url}\">{title}</a></h2></article></div>"],["https://www.itjobs.pt/emprego","/oferta/123456/fixture-role","<ul class=\"list-unstyled listing\"><li><div class=\"list-title\"><a class=\"title\" href=\"{url}\">{title}</a></div></li></ul>"],["https://remoteyeah.com/","/jobs/remote-fixture-role","<article class=\"job-card\"><div class=\"job-card-inner\"><div class=\"job-card-details\"><a class=\"job-card-title\" href=\"{url}\">{title}</a></div></div></article>"],["https://berrybell.ai/careers/","/careers/fixture-role/","<main><div class=\"grid gap-5 md:grid-cols-2\"><div class=\"bb-rise h-full\"><a class=\"card group flex h-full flex-col\" href=\"{url}\"><h3 class=\"mb-0 mt-4 font-bold\">{title}</h3><p>Example description</p></a></div></div></main>"],["https://www.boldare.com/career/offers/","/career/fixture-role-YxYxy/","<div class=\"offers__container\"><div class=\"offers__container-row\"><a class=\"link offer__container\" href=\"{url}\"><h3 class=\"offer__detail--short\">{title}</h3><div>Example location</div></a></div></div>"],["https://cycles.agency/careers","/careers/fixture-role","<div class=\"grid-3-columns careers w-dyn-items\"><div class=\"w-dyn-item\"><a class=\"card link-card career w-inline-block\" href=\"{url}\"><h3 class=\"heading-h4-size mg-bottom-10px\">{title}</h3></a></div></div>"],["https://ats.rippling.com/domaine-careers/jobs","/domaine-careers/jobs/00000000-0000-4000-8000-000000000001","<div class=\"css-oxhdrx\"><div class=\"css-aapqz6\"><a class=\"css-1f4uuoy epvls061\" href=\"{url}\">{title}</a></div></div>"]]
NEW_BOARDS=["aworkado-nl-remote","consultant-nl-freelance","remote-com","remote-rebellion","remoteleaf","trulyremotework"]
NEW_EMPLOYERS=["company-hostinger","company-barrel","company-designity","company-directus"]


def task(u):
    return {"kind":"html","source_ids":[PROFILES[u].source_id],"base_url":u,"params":{}}


class SecondBatchTests(unittest.TestCase):
    def test_static_profiles_separate_role_evidence_and_candidate_fit(self):
        for url,href,markup in FIXTURES:
            with self.subTest(url=url):
                raw=markup.format(url=href,title="Sales Manager").encode()
                rows=official_role_cards(task(url),url,raw,META,STATE)
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]["title"],"Sales Manager")
                self.assertEqual(rows[0]["url"],exact_role_url(href,url))
                if url in ("https://careers.team.blue/","https://dailyremote.com/","https://www.itjobs.pt/emprego","https://remoteyeah.com/"):
                    self.assertEqual(rows[0]["company"],"")
                r=parse_page(task(url),url,raw,META,STATE)
                self.assertEqual(r["records"],1)
                self.assertTrue(r["listing"])
                self.assertFalse(r["complete"])
                self.assertEqual(r["candidates"],[])
                good=markup.format(url=href,title="WordPress Developer").encode()
                r=parse_page(task(url),url,good,META,STATE)
                self.assertEqual(r["records"],1)
                self.assertEqual(len(r["candidates"]),1)
                self.assertEqual(r["candidates"][0]["verification_status"],"discovery_only")

    def test_static_profiles_reject_hidden_wrong_scope_and_conflicts(self):
        for url,href,markup in FIXTURES:
            with self.subTest(url=url):
                mk=lambda link,title:markup.format(url=link,title=title).encode()
                raw=mk(href,"Sales Manager")
                for bad in (mk("https://unrelated.example"+href,"Sales Manager"),
                            mk(href+"?x=1","Sales Manager"),mk(href+"#apply","Sales Manager"),
                            b'<div hidden>'+raw+b'</div>',b'<div aria-hidden="true">'+raw+b'</div>',
                            raw+mk(href,"Different Title"),
                            ('<a href="'+href+'">Sales Manager</a>').encode()):
                    self.assertEqual(official_role_cards(task(url),url,bad,META,STATE),[])
                self.assertEqual(official_role_cards(dict(task(url),source_ids=["other"]),url,raw,META,STATE),[])
                self.assertEqual(official_role_cards(task(url),url,raw,dict(META,status=403),STATE),[])
        u,_,m=FIXTURES[-1]
        self.assertEqual(official_role_cards(task(u),u,m.format(url="/another-tenant/jobs/00000000-0000-4000-8000-000000000001",title="Sales Manager").encode(),META,STATE),[])

    def test_exact_no_hiring_declarations_are_not_exclusions(self):
        for u in ("https://10clouds.com/careers/","https://bejamas.com/careers"):
            sid,h,p=DECLARATIONS[u]
            t={"kind":"html","source_ids":[sid],"base_url":u,"params":{}}
            raw=("<h2>"+h+"</h2><p>"+p+"</p>").encode()
            out=parse_page(t,u,raw,META,STATE)
            obs=out["official_no_hiring_statement"]
            self.assertFalse(obs["proves_complete_listing"])
            self.assertFalse(obs["employer_exclusion"])
            self.assertFalse(out["complete"])
            for bad in (("<h2>"+h+"</h2>").encode(),b'<div hidden>'+raw+b'</div>',
                        raw+b'<a href="/careers/wp-dev/">WordPress Developer</a>'):
                self.assertNotIn("official_no_hiring_statement",parse_page(t,u,bad,META,STATE))

    def test_exact_board_and_employer_hints_are_nonexecuting(self):
        rows=[]
        for sid in NEW_BOARDS:
            u,mode,target=PUBLIC_BOARD_BROWSER_HINTS[sid]
            rows.append(({"source_id":sid,"source_name":sid,"source_type":"job_board","status":"active","access_mode":mode,"base_url":u},target))
        for sid in NEW_EMPLOYERS:
            u,target,_=OFFICIAL_BROWSER_HINTS[sid]
            rows.append((employer(sid,u),target))
        for row,target in rows:
            sid=row["source_id"]
            with self.subTest(sid=sid):
                rep,r=ledger([row],{sid:("page_only","page_has_no_proven_job_listing")})
                a=r[sid]["controller_recovery"]
                self.assertEqual(a["public_url"],target)
                self.assertFalse(a["automatic_fetch"])
                self.assertTrue(a["verify_original_publication"])
                self.assertEqual(a["coverage_effect"],"none")
                self.assertEqual(rep["verified_count"],0)
                for reason in ("http_403","http_429","robots_disallow","connector_egress_dns_changed"):
                    _,r=ledger([row],{sid:("blocked",reason)})
                    self.assertNotIn("public_url",r[sid]["controller_recovery"])
                _,r=ledger([dict(row,base_url=row["base_url"]+"?changed=1")],{sid:("page_only","page_has_no_proven_job_listing")})
                self.assertNotIn("public_url",r[sid]["controller_recovery"])


if __name__=="__main__":
    unittest.main()
