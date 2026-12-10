"""NoDesk card binding regression: no claims of first-party freshness."""
import unittest
from vacature_ingestion.source_nodesk import LISTING, nodesk_card_dates
from vacature_ingestion.source_batch import parse_page

TASK = {"kind": "html", "source_ids": ["nodesk-wordpress"],
        "base_url": LISTING}
URL = "https://nodesk.co/remote-jobs/"


def card(slug, date=None, extra="", href=None):
    target = href or "/remote-jobs/" + slug + "/"
    time = '<div><span><time datetime="'+date+'">6w</time></span></div>' if date else ""
    return ('<li class="dt-s dt-ns bt b--indigo-050 bg-white pa3 pv4 pa5-l w-100">'
            '<div class="dtc-ns v-top pl3-s pl3-ns"><h2><a href="'+target+'">'
            'WordPress Developer</a></h2></div>'+extra+time+'</li>')


def page(*cards):
    return ('<ul class="list mv0 pl0">'+"".join(cards)+"</ul>").encode()


class NoDeskDateTests(unittest.TestCase):
    def test_exact_card_dates_keep_old_and_new_candidates(self):
        raw=page(card("old","2025-09-30T08:00:00"),
                 card("new","2026-12-08T08:00:00"),
                 card("unknown"))
        dates=nodesk_card_dates(TASK,LISTING,raw)
        self.assertEqual(dates,{URL+"old/":"2025-09-30T08:00:00",
                                URL+"new/":"2026-12-08T08:00:00"})
        state={"page_keys":[],"cursor":None}
        out=parse_page(TASK,LISTING,raw,{"status":200},state)
        candidates={c["url"]:c for c in out["candidates"]}
        self.assertEqual(len(candidates),3)
        self.assertEqual(candidates[URL+"old/"]["provider_date"],dates[URL+"old/"])
        self.assertEqual(candidates[URL+"new/"]["provider_date"],dates[URL+"new/"])
        self.assertEqual(candidates[URL+"unknown/"]["provider_date"],"")
        self.assertTrue(all(c["verification_status"]=="discovery_only" for c in candidates.values()))
        self.assertFalse(out["complete"])

    def test_conflicts_missing_and_nested_cards_do_not_transfer_dates(self):
        raw=page(card("same","2025-09-30T08:00:00"),card("same","2026-12-08T08:00:00"),
                 card("invalid","2026-02-31T08:00:00"),
                 card("two","2026-12-08T08:00:00",'<time datetime="2026-12-07T08:00:00">x</time>'),
                 card("extra","2026-12-08T08:00:00",'<h2><a href="/remote-jobs/other/">Other</a></h2>'),
                 card("nested",None,'<ul><li><time datetime="2026-12-08T08:00:00">x</time></li></ul>'),
                 card("missing"))+b'<time datetime="2026-12-09T08:00:00">outside</time>'
        self.assertEqual(nodesk_card_dates(TASK,LISTING,raw),{})

    def test_only_exact_register_route_and_safe_role_links(self):
        valid=card("good","2026-12-08T08:00:00")
        raw=page(valid,card("foreign","2026-12-08T08:00:00",href="https://other.example/remote-jobs/fake/"),
                 card("query","2026-12-08T08:00:00",href="/remote-jobs/query/?other=1"))
        self.assertEqual(nodesk_card_dates(TASK,LISTING,raw),{URL+"good/":"2026-12-08T08:00:00"})
        for task,u in [(dict(TASK,source_ids=["other"]),LISTING),
                       (dict(TASK,base_url=LISTING+"?other=1"),LISTING),
                       (TASK,LISTING+"?page=2")]:
            self.assertEqual(nodesk_card_dates(task,u,raw),{})


if __name__=="__main__":
    unittest.main()
