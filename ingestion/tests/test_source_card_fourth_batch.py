"""Fourth public-board batch: exact scoped discovery, never verified eligibility."""
import unittest
from vacature_ingestion.career_listing import PROFILES, official_role_cards, exact_role_url
from vacature_ingestion.source_batch import parse_page
from vacature_ingestion.source_recovery import PUBLIC_BOARD_BROWSER_HINTS, PUBLIC_DISCOVERY_BROWSER_HINTS
from test_source_recovery import ledger

META = {"status": 200, "content_type": "text/html; charset=utf-8"}
STATE = {"page": 1, "cursor": None, "page_keys": []}
FIXTURES = [
    ("https://www.getonbrd.com/jobs-remote", "/jobs/programacion/fixture-role",
     '<div class="main-container"><ul class="gb-results-list"><a class="results-item tooltipster" href="{url}"><h4 class="results-list-title"><strong class="pr-3">{title}</strong><span>Full time</span></h4></a></ul></div>'),
    ("https://www.jobbird.com/nl/dienstverband/thuiswerk", "/nl/vacature/123456-fixture-role",
     '<h2 class="fw-bold"><a class="job-search__result-list__result__title" href="{url}">{title}</a></h2>'),
    ("https://builtin.com/jobs", "/job/fixture-role/123456",
     '<div class="left-side-tile-item-3"><h2 class="font-barlow fw-medium"><a class="card-alias-after-overlay text-break" href="{url}">{title}</a></h2></div>'),
    ("https://www.ycombinator.com/jobs", "/companies/fixture-company/jobs/AbC1234-fixture-role",
     '<div class="flex flex-col justify-start gap-x-2 gap-y-2 md:flex-row"><div class="flex flex-col items-start gap-y-1"><a class="font-semibold leading-tight text-linkColor" href="{url}">{title}</a></div></div>'),
    ("https://www.iamexpat.nl/career/jobs-netherlands", "/career/jobs-netherlands/other-positions/fixture-role/AbCdEfGhIjKlMnOpQrStUv",
     '<div class="relative flex flex-col gap-[18px]"><div class="flex flex-col gap-6 w-full"><a class="JobBoardItemCard_cardWrapper__zmd_i" href="{url}"><span class="title-7 line-clamp-3 break-words">{title}</span></a></div></div>'),
    ("https://designbetter.com/jobs", "/jobs/c123456789012345678901234",
     '<ol class="fg-board"><li><div class="fg-board-row"><span><h3 class="fg-board-title"><a class="fg-board-link" href="{url}">{title}</a></h3></span></div></li></ol>'),
    ("https://www.karriere.at/jobs", "/jobs/123456",
     '<div class="m-jobsListItem__dataContainer"><h2 class="m-jobsListItem__title"><a class="m-jobsListItem__titleLink" href="{url}">{title}</a></h2></div>'),
    ("https://www.ifyoucouldjobs.com/", "/jobs/123456",
     '<article class="job-item"><a class="job-link" href="{url}"><h2 class="heading-2">{title}</h2></a></article>'),
    ("https://www.youngcapital.nl/thuiswerk-vacatures", "/vacatures/123456-fixture-role",
     '<div class="job-opening-grouping-extended"><div class="card--job-opening"><a class="card__body job-opening__item" href="{url}"><h3>{title}</h3></a></div></div>'),
    ("https://remotehunt.app/jobs", "/job/fixture-role-01234567-0123-4567-89ab-0123456789ab",
     '<main><ul class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3"><li><a class="flex w-full flex-col rounded-xl border border-line" href="{url}"><span class="font-display text-base font-bold leading-snug text-ink">{title}</span></a></li></ul></main>'),
]
HINT_IDS = ("alfred-is","arbeidsplassen-no","dou-ua-jobs","eures","hellowork-fr","jobindex-dk",
            "jobnet-dk","net-empregos-pt","powertofly","the-hub","together-abroad","undutchables")
DISCOVERY_IDS = ("jobdex-eu", "openjobseu")


def task(url):
    return {"kind": "html", "source_ids": [PROFILES[url].source_id], "base_url": url, "params": {}}


class FourthBatchTests(unittest.TestCase):
    def test_exact_board_cards_never_assign_board_as_employer(self):
        for url, href, markup in FIXTURES:
            with self.subTest(url=url):
                for title, count in (("Sales Manager", 0), ("WordPress Developer", 1)):
                    raw = markup.format(url=href, title=title).encode()
                    cards = official_role_cards(task(url), url, raw, META, STATE)
                    self.assertEqual(cards, [{"title": title, "url": exact_role_url(href, url), "company": ""}])
                    result = parse_page(task(url), url, raw, META, STATE)
                    self.assertTrue(result["listing"])
                    self.assertFalse(result["complete"])
                    self.assertEqual(result["records"], 1)
                    self.assertEqual(len(result["candidates"]), count)
                    self.assertTrue(all(c["verification_status"] == "discovery_only" for c in result["candidates"]))

    def test_cards_reject_hidden_navigation_and_untrusted_urls(self):
        for url, href, markup in FIXTURES:
            with self.subTest(url=url):
                make = lambda link, title: markup.format(url=link, title=title).encode()
                raw = make(href, "WordPress Developer")
                for bad in (make("https://unrelated.example"+href, "WordPress Developer"),
                            make(href+"?track=x", "WordPress Developer"),
                            make(href+"#apply", "WordPress Developer"),
                            b'<div hidden>'+raw+b'</div>',
                            b'<div style="visibility: hidden">'+raw+b'</div>',
                            b'<div aria-hidden="true">'+raw+b'</div>',
                            raw+make(href, "Conflicting title"),
                            ('<a href="'+href+'">WordPress Developer</a>').encode()):
                    self.assertEqual(official_role_cards(task(url),url,bad,META,STATE), [])
                for t, meta, state in ((dict(task(url),source_ids=["other"]),META,STATE),
                                       (dict(task(url),params={"q":"wordpress"}),META,STATE),
                                       (task(url),dict(META,status=403),STATE),
                                       (task(url),META,dict(STATE,page=2))):
                    self.assertEqual(official_role_cards(t,url,raw,meta,state), [])

    def test_exact_hints_do_not_fetch_or_increase_coverage(self):
        for kind, ids, hints in (("job_board",HINT_IDS,PUBLIC_BOARD_BROWSER_HINTS),
                                  ("discovery",DISCOVERY_IDS,PUBLIC_DISCOVERY_BROWSER_HINTS)):
            for sid in ids:
                with self.subTest(sid=sid):
                    url, mode, target = hints[sid]
                    row = {"source_id":sid,"source_name":sid,"source_type":kind,
                           "status":"active","access_mode":mode,"base_url":url}
                    rep, rows = ledger([row], {sid:("page_only","page_has_no_proven_job_listing")})
                    action = rows[sid]["controller_recovery"]
                    self.assertEqual(action["public_url"],target)
                    self.assertEqual(action["coverage_effect"],"none")
                    self.assertFalse(action["automatic_fetch"])
                    self.assertTrue(action["verify_exact_employer"])
                    self.assertTrue(action["verify_original_publication"])
                    self.assertEqual(rep["verified_count"],0)
                    for reason in ("http_403","http_429","robots_disallow","connector_egress_dns_changed"):
                        _, denied = ledger([row], {sid:("blocked",reason)})
                        self.assertNotIn("public_url",denied[sid]["controller_recovery"])
                    for wrong in (dict(row,source_type="discovery" if kind=="job_board" else "job_board"),
                                  dict(row,base_url=url+"?other=1"),dict(row,access_mode="public_api")):
                        _, denied = ledger([wrong], {sid:("page_only","page_has_no_proven_job_listing")})
                        self.assertNotIn("public_url",denied[sid]["controller_recovery"])

if __name__=="__main__":
    unittest.main()
