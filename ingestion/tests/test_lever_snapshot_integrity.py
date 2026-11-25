import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from vacature_ingestion.models import SourceSpec
from vacature_ingestion.runner import IngestionRunner


def role(value):
    return {"id": value, "text": f"Role {value}", "hostedUrl": f"https://jobs.lever.co/fixture/{value}"}


class Client:
    def __init__(self, pages):
        self.pages = list(pages)
        self.offsets = []

    def get_json(self, url):
        self.offsets.append(int(parse_qs(urlsplit(url).query)["skip"][0]))
        return self.pages.pop(0)


class LeverIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.runner = IngestionRunner(Path(tmp.name) / "state.db")
        self.addCleanup(self.runner.close)
        self.spec = SourceSpec("lever", "ats", "lever", "fixture", options={"page_size": 2})
        self.assertTrue(self.runner.run_source(self.spec, client=Client([[role("previous")]])).complete_snapshot)

    def run_pages(self, *pages):
        c = Client(pages)
        r = self.runner.run_source(self.spec, client=c)
        self.assertTrue(r.success)
        return r, c.offsets

    def assert_partial(self, r):
        self.assertFalse(r.complete_snapshot)
        self.assertEqual((r.missing, r.closed), (0, 0))
        self.assertGreater(r.quarantine_count, 0)

    def test_invalid_row_does_not_end_a_full_page_or_change_raw_offset(self):
        r, offsets = self.run_pages([role("a"), None], [role("b")])
        self.assertEqual(offsets, [0, 2])
        self.assert_partial(r)
        self.assertEqual([row["title"] for row in r.observations], ["Role a", "Role b"])

    def test_repeated_full_page_stops_at_the_first_no_progress_page(self):
        r, offsets = self.run_pages([role("a"), role("b")], [role("b"), role("a")], [])
        self.assertEqual(offsets, [0, 2])
        self.assert_partial(r)
        self.assertEqual(len(r.observations), 2)

    def test_overlap_keeps_valid_later_rows_but_not_closure_authority(self):
        r, offsets = self.run_pages([role("a"), role("b")], [role("b"), role("c")], [])
        self.assertEqual(offsets, [0, 2, 4])
        self.assert_partial(r)
        self.assertEqual(len(r.observations), 3)

    def test_unique_short_terminal_page_can_still_be_complete(self):
        r, offsets = self.run_pages([role("a"), role("b")], [role("c")])
        self.assertEqual(offsets, [0, 2])
        self.assertTrue(r.complete_snapshot)
        self.assertEqual((r.quarantine_count, len(r.observations)), (0, 3))
