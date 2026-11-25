import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.models import SourceSpec
from vacature_ingestion.runner import IngestionRunner


def role(posting_id, *, internal=100, title=None):
    return {"id": posting_id, "internal_job_id": internal,
            "title": title or f"Role {posting_id}",
            "absolute_url": f"https://boards.greenhouse.io/fixture/jobs/{posting_id}"}


class Client:
    def __init__(self, payload):
        self.payload = payload
        self.urls = []

    def get_json(self, url):
        self.urls.append(url)
        return self.payload


class GreenhouseSnapshotIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = IngestionRunner(Path(tmp.name) / "state.db")
        self.addCleanup(self.runner.close)
        self.spec = SourceSpec("greenhouse", "ats", "greenhouse", "fixture",
                               options={"original_date_detail_limit": 2})
        result, _ = self.scan([role(1)], {"total": 1})
        self.assertTrue(result.complete_snapshot)

    def scan(self, jobs, meta=None):
        client = Client({"jobs": jobs, **({"meta": meta} if meta is not None else {})})
        result = self.runner.run_source(self.spec, client=client)
        self.assertTrue(result.success)
        return result, client.urls

    def assert_no_absence(self, result):
        self.assertFalse(result.complete_snapshot)
        self.assertEqual((result.missing, result.closed), (0, 0))

    def test_mismatched_or_missing_count_keeps_valid_siblings_but_authorizes_no_absence(self):
        for meta in ({"total": 2}, {"total": 0}, {"total": True}, {}, None):
            with self.subTest(meta=meta):
                result, _ = self.scan([role(2)], meta)
                self.assertEqual(result.normalized, 1)
                self.assert_no_absence(result)
        self.assertTrue(all(item["status"] == "active" for item in self.runner.state.list_jobs()))

    def test_repeated_public_post_id_and_malformed_row_are_quarantined(self):
        result, _ = self.scan([role(2), role(2), {"id": 3, "title": "No URL"}, None], {"total": 4})
        self.assertEqual((result.normalized, result.quarantine_count), (1, 3))
        self.assert_no_absence(result)

    def test_distinct_post_ids_may_share_one_internal_job(self):
        result, _ = self.scan([role(2), role(3)], {"total": 2})
        self.assertEqual((result.normalized, result.quarantine_count), (2, 0))
        self.assertTrue(result.complete_snapshot)

    def test_prospect_is_not_a_job_and_uses_no_detail_request(self):
        result, urls = self.scan([role(2, internal=None, title="WordPress Talent Pool"), role(3)], {"total": 2})
        self.assertEqual((result.normalized, result.quarantine_count, len(urls)), (1, 0, 1))
        self.assertTrue(result.complete_snapshot)
        self.assertEqual(result.observations[0]["title"], "Role 3")

    def test_counted_empty_response_retains_existing_two_snapshot_policy(self):
        first, _ = self.scan([], {"total": 0})
        second, _ = self.scan([], {"total": 0})
        self.assertTrue(first.complete_snapshot and second.complete_snapshot)
        self.assertEqual((first.missing, first.closed, second.missing, second.closed), (1, 0, 1, 1))

    def test_parallel_prefetch_keeps_the_inventory_evidence(self):
        client = Client({"jobs": [role(2)], "meta": {"total": 2}})
        with patch("vacature_ingestion.runner.HttpClient", return_value=client):
            result, = self.runner.run_many_parallel([self.spec], max_workers=1)
        self.assertTrue(result.success)
        self.assertEqual(result.normalized, 1)
        self.assert_no_absence(result)
