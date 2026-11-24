import unittest

from teamtailor_feed_review import endpoint, parse_page

TEAM_BLUE = "company-team-blue"
VAIMO = "company-vaimo"


def make_rss(*items):
    rows = "".join(
        f"<item><guid>{key}</guid><title>Web developer</title><link>{url}</link>"
        "<pubDate>Tue, 24 Nov 2026 09:00:00 GMT</pubDate></item>" for key, url in items
    )
    return f"<rss><channel><title>Jobs</title>{rows}</channel></rss>".encode()


class TeamtailorFeedTests(unittest.TestCase):
    def test_route_is_pinned_and_offset_bounded(self):
        self.assertEqual(endpoint(TEAM_BLUE, offset=100),
                         "https://careers.team.blue/jobs.rss?per_page=100&offset=100")
        for name, offset in ((TEAM_BLUE, 200), (VAIMO, False), ("lookalike", 0)):
            with self.assertRaises(ValueError):
                endpoint(name, offset=offset)

    def test_external_role_and_provider_date_are_not_promoted(self):
        sample = make_rss(("abc", "https://careers.vaimo.com/jobs/123-web"),
                          ("def", "https://different.example/jobs/124-web"))
        one, two = parse_page(VAIMO, sample)
        self.assertEqual(one["canonical_url"], "https://careers.vaimo.com/jobs/123-web")
        self.assertIsNotNone(one["provider_pub_date"])
        self.assertIsNone(one["original_published_at"])
        self.assertIsNone(two["canonical_url"])

    def test_bad_page_is_never_explicit_empty(self):
        repeated = make_rss(("x","https://careers.vaimo.com/jobs/123"),
                            ("x","https://careers.vaimo.com/jobs/124"))
        for bad in (b"<html/>", b"<rss><channel/></rss>", b"<!DOCTYPE rss><rss/>", repeated):
            with self.assertRaises(ValueError):
                parse_page(VAIMO, bad)
        self.assertEqual(parse_page(VAIMO, make_rss()), [])
