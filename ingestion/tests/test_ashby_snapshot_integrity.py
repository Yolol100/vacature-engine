import tempfile
import unittest
from pathlib import Path

from vacature_ingestion.models import SourceSpec
from vacature_ingestion.runner import IngestionRunner


class Client:
    def __init__(self, records):
        self.records = records

    def get_json(self, url):
        return {"jobs": self.records}


class AshbySnapshotIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = IngestionRunner(Path(tmp.name) / "state.db")
        self.addCleanup(self.runner.close)
        self.spec = SourceSpec("ashby", "ats", "ashby", "fixture", missing_close_threshold=2)
        self.known = {"title": "Known role", "jobUrl": "https://jobs.ashbyhq.com/fixture/known", "isListed": True}
        self.other = {"title": "Other role", "jobUrl": "https://jobs.ashbyhq.com/fixture/other"}
        self.assertTrue(self.run_source([self.known]).complete_snapshot)

    def run_source(self, records):
        return self.runner.run_source(self.spec, client=Client(records))

    def test_malformed_listed_records_do_not_authorize_missing_or_closed(self):
        malformed = [
            {**self.known, "jobUrl": None},
            {**self.known, "title": " "},
            {**self.known, "jobUrl": "relative"},
            {**self.known, "title": ["not text"]},
            None,
        ]
        for bad in malformed:
            with self.subTest(record=bad):
                result = self.run_source([bad, self.other])
                self.assertTrue(result.success)
                self.assertFalse(result.complete_snapshot)
                self.assertEqual(result.quarantine_count, 1)
                self.assertEqual([r["title"] for r in result.observations], ["Other role"])
                self.assertEqual((result.missing, result.closed), (0, 0))
        status = {row["canonical_url"]: row["status"] for row in self.runner.state.list_jobs()}
        self.assertEqual(status[self.known["jobUrl"]], "active")

    def test_explicitly_unlisted_remains_intentional_absence(self):
        result = self.run_source([{"isListed": False}, self.other])
        self.assertTrue(result.complete_snapshot)
        self.assertEqual(result.quarantine_count, 0)
        self.assertEqual((result.missing, result.closed), (1, 0))
        second = self.run_source([{"isListed": False}, self.other])
        self.assertEqual((second.missing, second.closed), (1, 1))
        self.assertEqual([r["title"] for r in result.observations], ["Other role"])


if __name__ == "__main__":
    unittest.main()
