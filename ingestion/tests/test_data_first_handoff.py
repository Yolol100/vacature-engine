"""Data-first handoff regression tests: public synthetic records only."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from datetime import date

from vacature_ingestion.normalize import listing_text, LISTING_TEXT_BYTES
from vacature_ingestion.source_batch import (
    candidate, parse_page, report, initial_state, routes_for, run_batch,
    task_url, digest,
)
from vacature_ingestion.current_discovery import registered_plan, registered_scan, hydrate_external
from test_source_batch import row, POLICY, FixtureReader
from test_current_discovery import config


def task(kind, *, scope="tenant_listing", sources=None, base=None):
    return {"kind": kind, "scope": scope, "source_ids": sources or ["fixture"],
            "base_url": base or "https://example.org/jobs", "params": {}}


def record(**kwargs):
    return {"id": "1", "title": "WordPress Developer", "company": "Fixture",
            "url": "https://example.org/jobs/1", **kwargs}


class DataFirstHandoffTests(unittest.TestCase):
    def test_encoded_html_and_hidden_text(self):
        value = "&lt;h2&gt;Requirements&lt;/h2&gt;&lt;p&gt;WordPress &amp;amp; PHP&lt;/p&gt;"
        value += '<script>invented requirement</script><div hidden>hidden</div>'
        value += '<ul><li>ACF</li><li>WooCommerce</li></ul>'
        text, clipped = listing_text(value)
        self.assertFalse(clipped)
        self.assertIn("Requirements\nWordPress & PHP", text)
        self.assertIn("ACF\nWooCommerce", text)
        self.assertNotIn("invented", text)
        self.assertNotIn("hidden", text)

    def test_unicode_byte_cap_explicit(self):
        text, clipped = listing_text("€" * 25000)
        self.assertTrue(clipped)
        self.assertLessEqual(len(text.encode("utf-8")), LISTING_TEXT_BYTES)
        self.assertNotIn("\ufffd", text)

    def test_lever_extra_requirements_and_pay_fields_preserved(self):
        r = record(descriptionPlain="Develop websites.", lists=[
            {"text": "Required", "content": "<ul><li>WordPress</li><li>PHP</li></ul>"}],
            additionalPlain="Remote from Netherlands.", salaryRange={
                "min": 36000, "max": 45000, "interval": "per-year-salary", "currency": "EUR"},
            createdAt=1770000000000, workplaceType="remote")
        r["title"] = "Web Developer"
        c = candidate(r, task("lever"))
        ev = c["listing_evidence"]
        self.assertIn("Required\n\nWordPress\nPHP", ev["text"])
        self.assertIn("Remote from Netherlands.", ev["text"])
        self.assertEqual(ev["provider_fields"]["salaryRange"]["min"], 36000)
        self.assertEqual(ev["provider_fields"]["createdAt"], 1770000000000)
        self.assertEqual(ev["provider_fields"]["workplaceType"], "remote")
        self.assertEqual(ev["text_sha256"], hashlib.sha256(ev["text"].encode()).hexdigest())
        self.assertEqual(c["verification_status"], "discovery_only")

    def test_ashby_date_and_compensation_are_preserved_not_verified(self):
        c = candidate(record(descriptionPlain="WordPress", publishedAt="2026-12-10T10:00:00Z",
            compensation={"summaryComponents": [{"compensationType": "Salary", "minValue": 36000,
                "currencyCode": "EUR", "interval": "1 YEAR"}]}, isRemote=True, workplaceType="Hybrid"),
            task("ashby"))
        self.assertEqual(c["listing_evidence"]["provider_fields"]["publishedAt"], "2026-12-10T10:00:00Z")
        self.assertEqual(c["listing_evidence"]["provider_fields"]["workplaceType"], "Hybrid")
        self.assertEqual(c["listing_evidence"]["verification_status"], "untrusted_listing_evidence")
        self.assertIsNone(candidate(record(isListed=False), task("ashby")))

    def test_summary_and_missing_and_clipping_explicit(self):
        for payload, status in (({"summary": "Short description"}, "summary_only"),
                                ({}, "missing"),
                                ({"description": "WordPress " + "a" * 100000}, "truncated")):
            with self.subTest(status=status):
                e = candidate(record(**payload), task("rss"))["listing_evidence"]
                self.assertEqual(e["text_status"], status)
        e = candidate(record(description="WordPress", compensation={"x":"a"*6000}),task("ashby"))["listing_evidence"]
        self.assertIn("compensation", e["omitted_fields"])
        self.assertNotIn("compensation", e["provider_fields"])

    def test_parse_response_provenance_and_content_kept(self):
        t = task("greenhouse", base="https://boards-api.greenhouse.io/v1/boards/fixture/jobs")
        raw = json.dumps({"jobs":[record(content="<h2>Requirements</h2><p>WordPress</p>",
                                            first_published="2026-12-10T10:00:00Z",
                                            updated_at="2026-12-12T10:00:00Z")]}).encode()
        r = parse_page(t,t["base_url"],raw,{"status":200},{"page":1,"cursor":None,"page_keys":[]})
        e = r["candidates"][0]["listing_evidence"]
        self.assertEqual(e["response_url"], t["base_url"])
        self.assertEqual(e["response_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(e["text"], "Requirements\nWordPress")
        self.assertEqual(e["provider_fields"]["first_published"], "2026-12-10T10:00:00Z")

    def test_data_first_order_and_group_feed_replacement(self):
        rows = [
            row("company-team-blue","https://careers.team.blue/","employer_direct","public_rss"),
            row("company-vaimo","https://careers.vaimo.com/jobs","employer_direct","official_careers"),
            row("teamtailor","https://www.teamtailor.com/","ats","official_ats"),
            row("board","https://example.org/jobs"),
        ]
        p = registered_plan(rows,[],config())
        self.assertEqual(len(p["sources"]),4)
        self.assertEqual([t["kind"] for t in p["tasks"]],["rss","rss","html"])
        self.assertEqual({t["base_url"] for t in p["tasks"] if t["kind"]=="rss"},
                         {"https://careers.team.blue/jobs.rss","https://careers.vaimo.com/jobs.rss"})
        group = next(t for t in p["tasks"] if t["scope"]=="bounded_group_feed")
        self.assertEqual(set(group["source_ids"]), {"teamtailor","company-team-blue"})
        without = registered_plan([r for r in rows if r["source_id"]!="teamtailor"],[],config())
        self.assertFalse(any(t["kind"]=="rss" for t in without["tasks"]))

    def test_group_feed_uses_subsidiary_not_group_and_never_certifies_complete(self):
        rows = [row("company-team-blue","https://careers.team.blue/","employer_direct","public_rss"),
                row("teamtailor","https://www.teamtailor.com/","ats","official_ats")]
        p = registered_plan(rows,[],config())
        url = "https://careers.team.blue/jobs.rss"
        raw = b"<rss><channel><title>team.blue Global</title><item><title>WordPress Developer</title><guid>1</guid><link>https://subsidiary.example.org/jobs/1</link><company_name>Subsidiary</company_name><description>WordPress and PHP.</description><pubDate>Sat, 12 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>"
        reader = FixtureReader({url:raw})
        with tempfile.TemporaryDirectory() as td:
            rep = registered_scan(p,td,batches=2,batch_size=4,reader=reader)
        self.assertEqual(reader.urls,[url])
        self.assertEqual(rep["candidate_discovery"][0]["employer"],"Subsidiary")
        self.assertEqual(rep["candidate_discovery"][0]["listing_evidence"]["scope"],"bounded_group_feed")
        self.assertFalse(any(s.get("pagination_complete") for s in rep["sources"]))
        self.assertEqual(rep["verified_count"],0)

    def test_registered_employer_hint_is_bound_and_not_used_for_groups(self):
        employer = row("company-fixture","https://fixture.example.org/careers",
                       "employer_direct","official_careers")
        employer["source_name"] = "Registered Fixture"
        rows = [employer, row("lever","https://jobs.lever.co/","ats","public_api")]
        specs = [{"source_id":"lever","adapter":"lever","account":"fixture",
                  "options":{"registry_source_id":"company-fixture"}}]
        p = registered_plan(rows,specs,config())
        t = p["tasks"][0]
        c = candidate(record(company=None, descriptionPlain="WordPress"),t)
        self.assertEqual(c["employer"], "Registered Fixture")
        self.assertEqual(c["listing_evidence"]["registered_employer_hint"]["source_id"],
                         "company-fixture")
        c2 = candidate(record(company="Provider employer"),t)
        self.assertEqual(c2["employer"], "Provider employer")
        group = task("rss",scope="bounded_group_feed")
        self.assertEqual(candidate(record(company=None),group)["employer"],"")

    def test_dedupe_keeps_primary_tenant_payload_and_all_discovery_ids(self):
        rows = [row("board","https://example.org/jobs"),
                row("greenhouse","https://boards.greenhouse.io/","ats","official_ats"),
                row("company-fixture","https://fixture.example.org/careers","employer_direct","official_careers")]
        spec = {"source_id":"greenhouse","adapter":"greenhouse","account":"fixture",
                "options":{"registry_source_id":"company-fixture"}}
        p = routes_for(rows,[spec],POLICY)
        state = initial_state(p)
        raw = record(url="https://boards.greenhouse.io/fixture/jobs/1")
        board = next(t for t in p["tasks"] if t["kind"]=="html")
        ats = next(t for t in p["tasks"] if t["kind"]=="greenhouse")
        # Force board first regardless of planning priority.
        state["tasks"] = {board["task_id"]:state["tasks"][board["task_id"]],
                          ats["task_id"]:state["tasks"][ats["task_id"]]}
        state["tasks"][board["task_id"]]["candidates"] = [candidate({**raw,"description":"Board copy"},board)]
        state["tasks"][ats["task_id"]]["candidates"] = [candidate({**raw,"content":"Employer text"},ats)]
        rep = report(p,state)
        self.assertEqual(len(rep["candidate_discovery"]),1)
        c = rep["candidate_discovery"][0]
        self.assertEqual(c["listing_evidence"]["text"],"Employer text")
        self.assertEqual(set(c["source_ids"]),{"board","greenhouse","company-fixture"})
        self.assertEqual(set(c["listing_evidence"]["observed_source_ids"]),{"greenhouse","company-fixture"})
        self.assertEqual(rep["verified_count"],0)

    def test_external_page_text_from_same_approved_read(self):
        from test_current_discovery import URL, Reader, hit, prepare, page
        queue = prepare([hit()])["queue"]
        reader = Reader(raw=page())
        out = hydrate_external(queue,approved_urls=[URL],today=date(2026,12,13),reader=reader)
        self.assertEqual(reader.visited,[URL])
        item = out["queue"][0]
        self.assertIn("WordPress", item["page_text"])
        self.assertEqual(item["page_text_sha256"],hashlib.sha256(item["page_text"].encode()).hexdigest())
        self.assertFalse(item["verified"])
        self.assertEqual(out["verified_count"],0)


if __name__ == "__main__":
    unittest.main()
