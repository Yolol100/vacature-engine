"""Private imported-text handoff and request-saving regressions; synthetic only."""
import copy
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from vacature_ingestion.current_discovery import (
    registered_plan, registered_scan, prepare_registered_review, registered_scan_with_review,
)
from vacature_ingestion.source_batch import task_url
from vacature_ingestion.current_discovery import _imported_listing
from test_current_discovery import config
from test_source_batch import row, FixtureReader

TODAY = datetime.now(ZoneInfo("Europe/Amsterdam")).date()
STATE = {"page": 1, "cursor": None}
URL = "https://boards.greenhouse.io/fixture/jobs/123"
DESCRIPTION = (
    "<h2>Requirements</h2><p>WordPress development experience required.</p>"
    "<p>PHP experience required.</p><p>Fluent English required.</p>"
    "<h2>Responsibilities</h2><p>Build WordPress websites.</p>"
    "<p>Fully remote from the Netherlands.</p>"
    "<p>Guaranteed base salary: EUR 4000 per month.</p>"
)
CLAIM = {"evidence_id": "synthetic-private-id", "claim": "Developed WordPress websites using PHP.",
         "active": "TRUE", "source_type": "user_confirmed", "source_ref": "synthetic-private-ref",
         "source_locator": "synthetic-private-location", "confidence": "high",
         "verified_at": TODAY.isoformat()}


def setup_plan():
    r = [row("greenhouse", "https://boards.greenhouse.io/", "ats", "public_api"),
         row("company-fixture", "https://fixture.example.org/careers", "employer_direct", "official_careers")]
    specs = [{"source_id": "greenhouse", "adapter": "greenhouse", "account": "fixture",
              "options": {"registry_source_id": "company-fixture"}}]
    return registered_plan(r, specs, config())


def imported_report(records=None):
    p = setup_plan()
    t, = p["tasks"]
    default = {"id": 123, "title": "WordPress Developer", "company": "FixtureCo",
               "absolute_url": URL, "content": DESCRIPTION,
               "first_published": TODAY.isoformat()+"T08:00:00Z",
               "updated_at": TODAY.isoformat()+"T12:00:00Z"}
    reader = FixtureReader({task_url(t, STATE): {"jobs": [default] if records is None else records}})
    with tempfile.TemporaryDirectory() as d:
        result = registered_scan(p, d, batches=1, batch_size=8, reader=reader)
        assert json.loads((Path(d)/"coverage_report.json").read_text()) == result
    assert len(reader.urls) == 1
    return result


def prepare(rep, **kwargs):
    inputs = dict(prior_role_urls=[], candidate_evidence=[CLAIM], config=config(), today=TODAY)
    inputs.update(kwargs)
    return prepare_registered_review(rep, **inputs)


class ImportedReviewTests(unittest.TestCase):
    def test_existing_registered_scan_delivers_evidence_map(self):
        rep = imported_report()
        c, = rep["candidate_discovery"]
        needs = c["review_needs"]
        self.assertTrue(needs["reuse_imported_text"])
        self.assertEqual(needs["fields"]["publication"]["original_date_provider_hint"], TODAY.isoformat())
        self.assertEqual(needs["fields"]["remote"]["availability"], "text_mentions")
        self.assertEqual(needs["fields"]["salary"]["availability"], "text_mentions")
        self.assertTrue(needs["fields"]["salary"]["text_lines"])
        self.assertNotIn("complete_role_text", needs["missing_or_unresolved_in_import"])
        self.assertIn("guaranteed_actual_salary_and_hours", needs["still_requires_official_verification"])
        self.assertFalse(needs["final_score_authorized"])
        self.assertEqual(rep["verified_count"], 0)
        self.assertEqual(rep["shortlist"], [])

    def test_private_mapping_reuses_text_without_network_or_claim_disclosure(self):
        rep = imported_report()
        before = copy.deepcopy(rep)
        with patch("vacature_ingestion.current_discovery._imported_listing",
                   wraps=_imported_listing) as validate:
            result = prepare(rep)
            self.assertEqual(validate.call_count, 1)
        c, = result["queue"]
        mapping = c["technical_requirement_review"]
        self.assertGreaterEqual(mapping["explicit_technical_requirements"], 2)
        self.assertGreaterEqual(mapping["requirements_with_candidate_evidence"], 2)
        self.assertEqual(mapping["status"], "imported_text_mapping_only")
        self.assertFalse(mapping["final_score_authorized"])
        self.assertTrue(c["semantic_review_required"])
        self.assertIn("unknown", [v["candidate_evidence"] for v in c["requirement_dimensions"]["dimensions"]["languages"]])
        self.assertEqual(c["listing_evidence"]["text"], before["candidate_discovery"][0]["listing_evidence"]["text"])
        self.assertEqual(result["network_requests"], 0)
        self.assertEqual(result["verified_count"], 0)
        self.assertEqual(rep, before)
        encoded = json.dumps(result)
        self.assertNotIn(CLAIM["claim"], encoded)
        for name in ("evidence_id", "source_ref", "source_locator"):
            self.assertNotIn(CLAIM[name], encoded)

    def test_exact_history_and_duplicate_suppression(self):
        rep = imported_report()
        rep["candidate_discovery"].append(copy.deepcopy(rep["candidate_discovery"][0]))
        res = prepare(rep)
        self.assertEqual(res["counts"]["prior_or_duplicate"], 1)
        self.assertEqual(len(res["queue"]), 1)
        res = prepare(rep, prior_role_urls=[URL])
        self.assertEqual(res["counts"]["prior_or_duplicate"], 2)
        self.assertEqual(res["queue"], [])

    def test_tampered_or_missing_import_remains_review_only(self):
        for change in ("hash", "source", "status", "missing"):
            rep = imported_report()
            c = rep["candidate_discovery"][0]
            if change == "hash":
                c["listing_evidence"]["text"] += " forged requirements"
            elif change == "source":
                c["listing_evidence"]["observed_source_ids"] = ["retired"]
            elif change == "status":
                c["listing_evidence"]["verification_status"] = "verified"
            else:
                c.pop("listing_evidence")
            c["verified_assessment"] = {"reviewer": "vacature-search", "score": 100}
            out, = prepare(rep)["queue"]
            self.assertNotIn("listing_evidence", out)
            self.assertNotIn("verified_assessment", out)
            self.assertFalse(out["review_needs"]["reuse_imported_text"])
            self.assertEqual(out["technical_requirement_review"]["status"], "imported_text_missing")
            self.assertEqual(out["verification_status"], "discovery_only")

    def test_invalid_candidate_provenance_never_counts_as_match(self):
        rep = imported_report()
        for evidence in ([CLAIM, dict(CLAIM)], [dict(CLAIM, active="FALSE")],
                         [dict(CLAIM, source_type="canonical_cv", source_ref="old")]):
            result = prepare(rep, candidate_evidence=evidence)
            c, = result["queue"]
            self.assertEqual(c["technical_requirement_review"]["requirements_with_candidate_evidence"], 0)
            self.assertGreater(c["technical_requirement_review"]["requirements_without_candidate_evidence"], 0)

    def test_updated_and_board_dates_not_original(self):
        rep = imported_report([{"id":123,"title":"WordPress Developer","absolute_url":URL,
                                "content": DESCRIPTION,"updated_at":TODAY.isoformat()}])
        c, = prepare(rep)["queue"]
        self.assertIsNone(c["review_needs"]["fields"]["publication"]["original_date_provider_hint"])
        self.assertIn("original_publication_semantics", c["review_needs"]["missing_or_unresolved_in_import"])

    def test_existing_review_callback_consumes_private_mapped_final_import(self):
        p=setup_plan()
        t,=p["tasks"]
        raw={"jobs":[{"id":123,"title":"WordPress Developer","absolute_url":URL,
                      "content":DESCRIPTION,"first_published":TODAY.isoformat()}]}
        reader=FixtureReader({task_url(t,STATE):raw})
        visited=[]
        def review(item):
            visited.append(item["url"])
            self.assertEqual(item["technical_requirement_review"]["status"],
                             "imported_text_mapping_only")
            self.assertGreaterEqual(item["technical_requirement_review"]["requirements_with_candidate_evidence"],2)
            self.assertEqual(item["review_needs"]["official_role_url_hint"],URL)
            self.assertFalse(item["review_needs"]["automatic_fetch"])
            return {"status":"provisional"}
        with tempfile.TemporaryDirectory() as td:
            rep,log=registered_scan_with_review(p,td,review_candidate=review,
                prior_role_urls=[],private_review_context={"config":config(),
                    "candidate_evidence":[CLAIM],"today":TODAY},
                batches=2,batch_size=8,reader=reader)
            self.assertEqual(log["outcomes"][0]["status"],"review_returned")
            self.assertEqual(len(visited),1)
            self.assertEqual(len(reader.urls),1)
            self.assertNotIn(CLAIM["claim"],(Path(td)/"coverage_report.json").read_text())
            self.assertNotIn("technical_requirement_review",rep["candidate_discovery"][0])
            self.assertEqual(rep["verified_count"],0)

    def test_stale_or_non_current_report_rejected(self):
        rep = imported_report()
        for bad in (dict(rep, finished_at=(TODAY-timedelta(days=1)).isoformat()+"T12:00:00+00:00"),
                    dict(rep, verified_count=1), dict(rep, schema_version="old")):
            with self.assertRaises(ValueError):
                prepare(bad)


if __name__ == "__main__":
    unittest.main()
