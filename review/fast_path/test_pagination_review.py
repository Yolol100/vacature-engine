import unittest
from pagination_review import verify_listing


class PaginationReviewTests(unittest.TestCase):
    def test_completion_requires_same_run_boundary_and_distinct_ids(self):
        first = {"url": "first", "next": "second", "ids": ["1", "2"], "status": "checked_content"}
        last = {"url": "second", "next": None, "ids": ["3"], "status": "checked_content"}
        self.assertTrue(verify_listing([first, last], 3))
        self.assertFalse(verify_listing([first, last], 4))
        self.assertFalse(verify_listing([first], 2))
        self.assertFalse(verify_listing([first, {**last, "ids": ["2"]}], 2))
        self.assertFalse(verify_listing([first, {**last, "status": "blocked"}], 2))

    def test_unknown_empty_is_not_verified_zero(self):
        self.assertFalse(verify_listing([], 0))
        self.assertFalse(verify_listing([{"url":"x", "status":"checked_content", "ids":[]}], 0))
        self.assertTrue(verify_listing([{"url":"x", "next":None, "status":"checked_content", "ids":[]}], 0))
