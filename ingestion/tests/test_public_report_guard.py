"""Offline regressions: public-only data, no credentials or applicant data."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from ingestion.public_report_guard import validate_public_report, main


class PublicReportGuardTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "schema_version": 1, "generated_at": "2026-11-22T01:00:00Z",
            "registry_snapshot_date": "2026-11-21", "source_count": 2,
            "sources": [
                {"source_id": "company-remote", "status": "http_200",
                 "checked_at": "2026-11-22T00:59:00Z", "browser": "rendered",
                 "candidate_count": 1, "coverage": "public_response_only",
                 "url": "https://careers.example.org/jobs"},
                {"source_id": "indeed-nl", "status": "http_403",
                 "checked_at": "2026-11-22T00:59:00Z", "browser": "not_attempted",
                 "candidate_count": 0, "coverage": "blocked_or_failed",
                 "url": "https://nl.indeed.com/jobs"},
            ],
            "google": [{"status": "searxng_empty", "browser": "local_searxng",
                        "candidate_count": 0, "engines_used": ["bing"]}],
            "observations": [
                {"source_id": "company-remote", "source_type": "employer_direct",
                 "job_id": "https://careers.example.org/jobs/1",
                 "employer": "Example Employer", "title": "Remote WordPress Developer",
                 "url": "https://careers.example.org/jobs/1",
                 "published_hint": "2026-11-21", "location": "Remote Netherlands",
                 "description": "Build websites with WordPress.",
                 "evidence": "JobPosting on public careers page",
                 "review_status": "unverified"},
            ],
            "summary": {
                "registered": 2, "delegated_fastlane": 0, "attempted": 2,
                "http_ok": 1, "browser_rendered": 1, "discovered": 1,
                "saved_in_report": 1, "elapsed_sec": 1.0,
                "source_error_counts": {"http_403": 1}, "source_error_total": 1,
            },
        }

    def test_valid_public_only_report(self):
        self.assertEqual(validate_public_report(self.report, 2)["source_errors"], 1)

    def test_reject_secret_and_private_fields(self):
        for section, field, value in [
            ("root", "applications", []),
            ("source", "email", "person@example.com"),
            ("source", "access_token", "abcdef"),
            ("observation", "candidate_profile", {"id": 1}),
            ("google", "session", "cookie"),
            ("summary", "applicant_count", 1),
        ]:
            with self.subTest(section=section, field=field):
                data = copy.deepcopy(self.report)
                item = data if section == "root" else (
                    data["summary"] if section == "summary" else
                    data["sources"][0] if section == "source" else
                    data["google"][0] if section == "google" else data["observations"][0])
                item[field] = value
                with self.assertRaises(ValueError):
                    validate_public_report(data)

    def test_reject_secret_in_observation(self):
        for value in ("person@example.org",
                      "Bearer abcdefghijklmnopqrstuvwxyz123",
                      "+31 6 12345678"):
            with self.subTest(value="private_string"):
                data = copy.deepcopy(self.report)
                data["observations"][0]["description"] = value
                with self.assertRaises(ValueError):
                    validate_public_report(data)

    def test_reject_private_query_parameters(self):
        for address in [
            "https://careers.example.org/jobs/1?token=abc",
            "https://user:password@careers.example.org/jobs/1",
            "http://careers.example.org/jobs/1",
            "https://127.0.0.1/jobs",
            "https://careers.example.org/jobs/1?email=private%40example.com",
        ]:
            with self.subTest(url=address):
                data = copy.deepcopy(self.report)
                data["observations"][0]["url"] = address
                with self.assertRaises(ValueError):
                    validate_public_report(data)

    def test_reject_duplicate_sources_and_forged_success(self):
        data = copy.deepcopy(self.report)
        data["sources"][1]["source_id"] = "company-remote"
        with self.assertRaises(ValueError):
            validate_public_report(data)
        data = copy.deepcopy(self.report)
        data["summary"]["http_ok"] = 2
        with self.assertRaises(ValueError):
            validate_public_report(data)
        data = copy.deepcopy(self.report)
        data["summary"]["source_error_counts"] = {}
        with self.assertRaises(ValueError):
            validate_public_report(data)

    def test_unverified_only(self):
        data = copy.deepcopy(self.report)
        data["observations"][0]["review_status"] = "verified"
        with self.assertRaises(ValueError):
            validate_public_report(data)

    def test_no_unrelated_regression(self):
        data = copy.deepcopy(self.report)
        del data["summary"]["source_error_counts"]
        del data["summary"]["source_error_total"]
        self.assertEqual(validate_public_report(data, 2)["sources"], 2)


if __name__ == "__main__":
    unittest.main()
