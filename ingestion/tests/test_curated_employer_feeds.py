"""Reviewed employers use only exact, public ATS feeds behind Register gating."""
import json
from pathlib import Path
import unittest

from vacature_ingestion.source_batch import routes_for

SPEC = Path(__file__).resolve().parents[1] / "source-specs.deploy.json"
POLICY = {"max_posting_age_days": 14, "target_role_families": "wordpress_ecosystem", "provider_chain": True}
CASES = (
    ("company-storyblok", "Storyblok", "https://www.storyblok.com/jobs",
     "greenhouse", "https://boards.greenhouse.io/", "https://boards-api.greenhouse.io/v1/boards/storyblok/jobs",
     {"content": "true"}),
    ("company-wikimedia-foundation", "Wikimedia Foundation", "https://wikimediafoundation.org/jobs/",
     "greenhouse", "https://job-boards.greenhouse.io/", "https://boards-api.greenhouse.io/v1/boards/wikimedia/jobs",
     {"content": "true"}),
    ("company-brafton", "Brafton", "https://www.brafton.com/careers/",
     "lever", "https://jobs.lever.co/", "https://api.lever.co/v0/postings/brafton",
     {"mode": "json", "limit": 100}),
)


class CuratedEmployerFeedsTest(unittest.TestCase):
    def setUp(self):
        self.specs = json.loads(SPEC.read_text(encoding="utf-8"))

    def records(self, case):
        sid, name, site, pid, portal, url, params = case
        emp = {"source_id": sid, "source_name": name, "source_type": "employer_direct",
               "base_url": site, "access_mode": "official_careers", "status": "active"}
        provider = {"source_id": pid, "source_name": pid, "source_type": "ats",
                    "base_url": portal, "access_mode": "public_web", "status": "active"}
        return emp, provider, url, params

    def test_active_dependencies_use_exact_api_without_implicit_tenant(self):
        for case in CASES:
            emp, provider, url, params = self.records(case)
            with self.subTest(url=url):
                plan = routes_for([provider, emp], self.specs, POLICY)
                result = [t for t in plan["tasks"] if t["base_url"] == url]
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0]["source_ids"], sorted([emp["source_id"], provider["source_id"]]))
                self.assertEqual(result[0]["scope"], "tenant_listing")
                self.assertEqual(result[0]["params"], params)

    def test_no_api_attempt_if_either_registry_dependency_missing_or_retired(self):
        for case in CASES:
            emp, provider, url, _ = self.records(case)
            for rows in ([provider], [emp], [provider, dict(emp, status="retired")]):
                with self.subTest(url=url, rows=rows):
                    tasks = routes_for(rows, self.specs, POLICY)["tasks"]
                    self.assertFalse(any(t["base_url"] == url for t in tasks))
