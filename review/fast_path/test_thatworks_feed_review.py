import unittest

from thatworks_feed_review import HOST, parse_listing


def job(slug="shopify-developer"):
    return {
        "title": "Shopify Developer", "slug": slug, "summary": "Description",
        "location": "Remote (Worldwide)", "type": "Full-time",
        "department": "Development", "applyUrl": f"{HOST}/jobs/{slug}/apply",
    }


def payload(*jobs):
    return {"jobs": list(jobs), "total": len(jobs), "lastUpdated": "2026-11-25T00:00:00Z"}


class ThatWorksFeedReview(unittest.TestCase):
    def test_does_not_reinterpret_feed_timestamp_as_publication(self):
        result = parse_listing({**payload(job()), "additiveMetadata": "ignored"})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["canonical_url"], f"{HOST}/jobs/shopify-developer")
        self.assertIsNone(result[0]["published_at"])
        self.assertIsNone(result[0]["salary"])

    def test_only_explicit_empty_collection_is_empty(self):
        self.assertEqual(parse_listing(payload()), [])
        for envelope in ({}, {**payload(job()), "total": 2}, {**payload(job()), "next": "p2"}):
            with self.subTest(envelope=envelope), self.assertRaises(ValueError):
                parse_listing(envelope)

    def test_rejects_duplicate_or_mismatched_identities(self):
        for envelope in (
            payload(job(), job()),
            payload(job("../different")),
            payload({**job(), "applyUrl": f"{HOST}/jobs/unrelated/apply"}),
            payload({**job(), "applyUrl": "https://elsewhere.example/jobs/shopify-developer/apply"}),
        ):
            with self.subTest(envelope=envelope), self.assertRaises(ValueError):
                parse_listing(envelope)
