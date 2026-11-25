import tempfile
import unittest
from pathlib import Path

from vacature_ingestion.models import SourceSpec
from vacature_ingestion.runner import IngestionRunner


class WorkableSnapshotIntegrity(unittest.TestCase):
    spec = SourceSpec("workable", "ats", "workable", "fixture")
    known = {"id": 10, "title": "Known role", "url": "https://apply.workable.com/fixture/j/ABC"}
    sibling = {"shortcode": "XYZ", "title": "Another role", "shortlink": "https://apply.workable.com/j/XYZ"}

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runner = IngestionRunner(Path(temp.name) / "state.db")
        self.addCleanup(self.runner.close)
        self.assertTrue(self.read({"jobs": [self.known]}).complete_snapshot)

    def read(self, payload):
        class Client:
            def get_json(self, url):
                return payload
        return self.runner.run_source(self.spec, client=Client())

    def test_malformed_rows_do_not_close_known_vacancies(self):
        for bad in (None, {**self.known, "title": ["invalid"]}, {**self.known, "id": False},
                    {**self.known, "url": "relative"}, {**self.known, "title": " "}):
            with self.subTest(bad=bad):
                result = self.read({"jobs": [bad, self.sibling]})
                self.assertTrue(result.success)
                self.assertEqual(result.quarantine_count, 1)
                self.assertFalse(result.complete_snapshot)
                self.assertEqual((result.missing, result.closed), (0, 0))
                self.assertEqual([r["title"] for r in result.observations], ["Another role"])
        known = next(r for r in self.runner.state.list_jobs() if r["canonical_url"] == self.known["url"])
        self.assertEqual(known["status"], "active")

    def test_unexpected_continuation_must_not_claim_complete(self):
        for metadata in ({"next": "page-2"}, {"hasMore": True}, {"links": {"next": "page-2"}}):
            with self.subTest(metadata=metadata):
                result = self.read({"jobs": [], **metadata})
                self.assertFalse(result.success)
                self.assertFalse(result.complete_snapshot)
                self.assertEqual((result.missing, result.closed), (0, 0))

    def test_explicit_empty_still_closes_after_two_complete_runs(self):
        a = self.read({"jobs": [], "hasMore": False, "links": {"next": None}})
        b = self.read({"jobs": []})
        self.assertTrue(a.complete_snapshot and b.complete_snapshot)
        self.assertEqual((a.missing, a.closed, b.missing, b.closed), (1, 0, 1, 1))

    def test_repeated_locations_are_not_malformed(self):
        other_location = {**self.known, "location": "NL"}
        result = self.read({"jobs": [self.known, other_location]})
        self.assertTrue(result.complete_snapshot)
        self.assertEqual((result.fetched, result.quarantine_count), (2, 0))
