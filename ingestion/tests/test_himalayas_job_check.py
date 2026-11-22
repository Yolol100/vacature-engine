"""Himalayas exact-job API contract: no protected HTML, no self-authenticated employer."""
from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import patch

from vacature_ingestion.himalayas_job_check import check_himalayas_job_api
from vacature_ingestion.official_page import probe_discovery_official_ats_link

TODAY = date(2026, 11, 23)
BOARD = "https://himalayas.app/companies/acme/jobs/wordpress-developer"
ENDPOINT = "https://himalayas.app/jobs/api/companies/acme/jobs/wordpress-developer"
ATS = "https://jobs.lever.co/acme/role-123"
JOB = {
    "guid": BOARD,
    "title": "WordPress Developer",
    "companyName": "Acme",
    "locationRestrictions": [{"alpha2": "NL", "name": "Netherlands", "slug": "netherlands"}],
    "pubDate": 1795000000,
    "applicationLink": BOARD,
}


def discovery(sid="himalayas", employer="Acme"):
    return {
        "source_id": sid, "source_type": "discovery_api",
        "canonical_url": BOARD, "title": "WordPress Developer",
        "employer": employer, "apply_url": BOARD,
    }


class HimalayasAPITests(unittest.TestCase):
    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_exact_role_provider_api_only_is_not_employer_verification(self, fetch):
        fetch.return_value = (200, {"job": dict(JOB)})
        result = check_himalayas_job_api(
            discovery(), active_ids={"himalayas"}, fetch_json=fetch,
        )
        fetch.assert_called_once_with(ENDPOINT)
        self.assertEqual(result["board_api_status"], "active_provider_listing_not_official")
        self.assertEqual(result["provider_location_hint"], ["Netherlands"])
        self.assertEqual(result["provider_application_url"], BOARD)
        self.assertIsNone(result["provider_ats_link_hint"])
        self.assertEqual(result["provider_last_updated_at"], JOB["pubDate"])

    @patch("vacature_ingestion.official_page._fetch_html")
    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_runner_never_requests_himalayas_protected_html(self, fetch_json, fetch_html):
        fetch_json.return_value = (200, {"job": dict(JOB)})
        result = probe_discovery_official_ats_link(
            discovery(), active_ids={"himalayas", "lever"}, today=TODAY,
        )
        self.assertTrue(result["attempted"])
        self.assertTrue(result["board_api_checked"])
        self.assertFalse(result["board_page_checked"])
        self.assertEqual(result["board_api_status"], "active_provider_listing_not_official")
        self.assertEqual(result["status"], "board_api_only_unverified")
        self.assertIsNone(result["official_role_url"])
        self.assertEqual(result["provider_application_url"], BOARD)
        self.assertFalse(result["employer_verified"])
        fetch_json.assert_called_once_with(ENDPOINT)
        fetch_html.assert_not_called()

    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_provides_ats_hint_but_not_a_verified_employer(self, fetch):
        fetch.return_value = (200, {"job": {**JOB, "applicationLink": ATS}})
        result = check_himalayas_job_api(
            discovery(), active_ids={"himalayas"}, fetch_json=fetch,
        )
        self.assertEqual(result["provider_ats_link_hint"], ATS)
        self.assertEqual(result["provider_application_url"], ATS)
        self.assertEqual(result["board_api_status"], "active_provider_listing_not_official")

    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_retires_and_foreign_ids_are_not_quietly_promoted(self, fetch):
        for delta in (
            {"guid": "https://himalayas.app/companies/acme/jobs/another"},
            {"companyName": "Wrong Employer"},
            {"title": "Backend Engineer"},
        ):
            with self.subTest(delta=delta):
                fetch.return_value = (200, {"job": {**JOB, **delta}})
                result = check_himalayas_job_api(
                    discovery(), active_ids={"himalayas"}, fetch_json=fetch,
                )
                self.assertEqual(result["board_api_status"], "provider_role_identity_mismatch")
                self.assertIsNone(result["provider_ats_link_hint"])

    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_provider_closed_and_access_failures_do_not_fake_employer_closure(self, fetch):
        for code,expected in (
            (410,"provider_reports_closed"), (404,"provider_status_unknown"),
            (403,"provider_status_unknown"), (429,"provider_status_unknown"),
            (302,"provider_status_unknown"), (0,"provider_status_unknown"),
        ):
            with self.subTest(code=code):
                fetch.return_value = (code, None)
                result = check_himalayas_job_api(
                    discovery(), active_ids={"himalayas"}, fetch_json=fetch,
                )
                self.assertEqual(result["board_api_status"], expected)
                self.assertTrue(result["board_api_checked"])
                self.assertIsNone(result["provider_application_url"])

    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_inactive_source_or_untrusted_page_never_reaches_api(self, fetch):
        cases = [
            (discovery(), {"google-jobs"}),
            (discovery("google-jobs"), {"google-jobs"}),
            (discovery("retired"), {"himalayas"}),
            ({**discovery(), "canonical_url": "https://himalayas.app/jobs"}, {"himalayas"}),
            ({**discovery(), "canonical_url": "https://evil.test/private"}, {"himalayas"}),
            (discovery(employer=None), {"himalayas"}),
        ]
        for row,ids in cases:
            with self.subTest(row=row):
                r = check_himalayas_job_api(row, active_ids=ids, fetch_json=fetch)
                self.assertFalse(r["board_api_checked"])
        fetch.assert_not_called()

    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_google_to_himalayas_requires_both_active(self, fetch):
        fetch.return_value = (200, {"job": dict(JOB)})
        result = check_himalayas_job_api(
            discovery("google-jobs"), active_ids={"google-jobs", "himalayas"},
            fetch_json=fetch,
        )
        self.assertEqual(result["board_api_status"], "active_provider_listing_not_official")
        fetch.assert_called_once_with(ENDPOINT)

    @patch("vacature_ingestion.himalayas_job_check._fetch_job_json")
    def test_no_assumed_worldwide_from_unknown_location_field(self, fetch):
        fetch.return_value = (200, {"job": {**JOB, "locationRestrictions": None}})
        result = check_himalayas_job_api(
            discovery(), active_ids={"himalayas"}, fetch_json=fetch,
        )
        self.assertIsNone(result["provider_location_hint"])
        fetch.return_value = (200, {"job": {**JOB, "locationRestrictions": []}})
        result = check_himalayas_job_api(
            discovery(), active_ids={"himalayas"}, fetch_json=fetch,
        )
        self.assertEqual(result["provider_location_hint"], ["Worldwide"])
        self.assertIsNone(result["provider_ats_link_hint"])


if __name__ == "__main__":
    unittest.main()
