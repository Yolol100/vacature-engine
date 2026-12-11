import unittest

from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.models import SourceSpec


class WorkableAdapterTests(unittest.TestCase):
    def test_public_feed_and_normalization(self):
        class Client:
            def get_json(self, url):
                self.url = url
                return {
                    "jobs": [{
                        "id": "job-1",
                        "shortcode": "ABC123",
                        "title": "WordPress Developer",
                        "url": "https://apply.workable.com/awesomemotive/j/ABC123/",
                        "application_url": "https://apply.workable.com/awesomemotive/j/ABC123/apply/",
                        "published_on": "2026-09-05T12:00:00Z",
                        "location": {"location_str": "Remote", "telecommuting": True, "workplace_type": "remote"},
                        "description": "Build WordPress products",
                        "salary": {"salary_from": 60000, "salary_to": 80000, "salary_currency": "USD"}
                    }]
                }

        spec = SourceSpec("workable", "ats", "workable", "awesomemotive", "Awesome Motive", listing_language="en")
        client = Client()
        rows = ADAPTERS["workable"].fetch(client, spec)
        self.assertEqual(client.url, "https://www.workable.com/api/accounts/awesomemotive?details=true")
        self.assertEqual(len(rows), 1)
        out = ADAPTERS["workable"].normalize_records(rows, spec)[0]
        self.assertEqual(out["source_job_id"], "awesomemotive:job-1")
        self.assertEqual(out["canonical_url"], "https://apply.workable.com/awesomemotive/j/ABC123")
        self.assertTrue(out["remote"])
        self.assertEqual(out["salary"]["currency"], "USD")

    def test_pinned_rocket_widget_contract(self):
        from copy import deepcopy
        import json
        from pathlib import Path
        manifest = Path(__file__).resolve().parents[1] / "source-specs.deploy.json"
        spec = SourceSpec.from_dict(next(row for row in json.loads(manifest.read_text(encoding="utf-8")) if row["account"] == "rocket-dot-n-et"))
        class Client:
            def get_json(self, url):
                self.url = url
                return self.payload
        client = Client()
        good = {"name": "Rocket.net", "jobs": [{"shortcode": "ABC123", "title": "WordPress Support Engineer", "url": "https://apply.workable.com/j/ABC123", "published_on": "2026-06-18", "telecommuting": True, "locations": [{"city": "Jupiter", "region": "Florida", "country": "United States"}]}]}
        adapter = ADAPTERS["workable"]
        client.payload = good
        rows = adapter.fetch(client, spec)
        self.assertEqual(spec.endpoint, client.url)
        normalized = adapter.normalize_records(rows, spec)[0]
        self.assertEqual("rocket-dot-n-et:ABC123", normalized["source_job_id"])
        self.assertEqual("Jupiter, Florida, United States", normalized["location"])
        self.assertTrue(normalized["remote"])
        self.assertEqual("2026-06-18", normalized["published_at"])
        for mutation in ({"name": "Different tenant"}, {"next": "page2"}, {"jobs": [None]}, {"jobs": good["jobs"] * 2}, {"jobs": [{**good["jobs"][0], "url": "https://other.example/j/ABC123"}]}):
            with self.subTest(mutation=mutation):
                client.payload = {**deepcopy(good), **mutation}
                with self.assertRaises(ValueError):
                    adapter.fetch(client, spec)


if __name__ == "__main__":
    unittest.main()
