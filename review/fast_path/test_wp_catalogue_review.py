import unittest
from wp_catalogue_review import assess_first_page, endpoint


class WpCatalogueTests(unittest.TestCase):
    source = "company-elementor"
    def row(self, number):
        return {"id": number, "title": {"rendered": "Example"},
                "link": f"https://elementor.careers/jobs/{number}/", "date": "2026-11-24"}
    def test_single_page_and_explicit_empty_are_bound_to_headers(self):
        self.assertEqual(assess_first_page(self.source, [self.row(1)], "1", "1"),
                         {"observed_count": 1, "reported_total": 1,
                          "scope": "verified_listing", "original_employer_publication_verified": False})
        self.assertEqual(assess_first_page(self.source, [], "0", "0")["observed_count"], 0)
    def test_multiple_pages_are_incomplete_and_known_route_only(self):
        rows = [self.row(i) for i in range(1, 101)]
        self.assertEqual(assess_first_page(self.source, rows, "101", "2")["scope"], "partial")
        self.assertIn("/internal-jobs?", endpoint(self.source))
        with self.assertRaises(KeyError):
            endpoint("not-registered")
    def test_inconsistent_and_forged_pages_never_become_empty(self):
        for args in (([], None, None), ([], "1", "1"), ([self.row(1)]*2, "2", "1"),
                     ([{**self.row(1), "link":"https://elsewhere.example/job/1"}], "1", "1")):
            with self.assertRaises(ValueError):
                assess_first_page(self.source, *args)
