"""Offline regression of board-to-first-party ATS link discovery.

No provider/network calls or private candidate evidence are permitted.
"""
from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import Mock, patch

from vacature_ingestion.board_ats_discovery import resolve_board_role_link
from vacature_ingestion.official_page import probe_discovery_official_ats_link

TODAY = date(2026, 11, 23)
ATS = "https://jobs.lever.co/acme/role-123"
BOARD = "https://remotejobs.org/remote-jobs/wordpress-developer"
HTML = (
    '<html lang="en"><script type="application/ld+json">'
    '{"@type":"JobPosting","title":"WordPress Developer",'
    '"hiringOrganization":{"name":"Acme"},"datePosted":"2026-11-22",'
    '"jobLocationType":"TELECOMMUTE",'
    '"applicantLocationRequirements":{"name":"European Union"}}'
    '</script><body><h1>WordPress Developer</h1></body></html>'
)
FORM = (
    '<html lang="en"><form><input type="email" name="email">'
    '<input type="file" name="resume"><button type="submit">Apply</button>'
    '</form></html>'
)


def discovery(url: str = BOARD, sid: str = "remotejobs-org") -> dict:
    return {
        "canonical_url": url, "source_id": sid, "source_type": "discovery_api",
        "title": "WordPress Developer", "employer": "Acme", "apply_url": url,
    }


class BoardATSDiscoveryTests(unittest.TestCase):
    def test_unique_known_ats_link_from_exact_board_role(self):
        fetched = Mock(return_value=(200, '<a href="' + ATS + '">Apply</a>'))
        result = resolve_board_role_link(
            discovery(), active_ids={"remotejobs-org", "lever"}, fetch_html=fetched,
        )
        self.assertEqual(result["official_role_url"], ATS)
        self.assertEqual(result["board_resolution_status"], "single_exact_ats_link_unverified")
        self.assertTrue(result["board_page_checked"])
        fetched.assert_called_once_with(BOARD)

    def test_google_discovered_board_requires_both_sources_active(self):
        google_row = discovery(BOARD, "google-jobs")
        fetch = Mock(return_value=(200, '<a href="' + ATS + '">Apply</a>'))
        enabled = resolve_board_role_link(
            google_row, active_ids={"google-jobs", "remotejobs-org", "lever"},
            fetch_html=fetch,
        )
        self.assertEqual(enabled["official_role_url"], ATS)
        fetch.assert_called_once_with(BOARD)
        fetch.reset_mock()
        disabled = resolve_board_role_link(
            google_row, active_ids={"google-jobs", "lever"},
            fetch_html=fetch,
        )
        self.assertFalse(disabled["board_page_checked"])
        fetch.assert_not_called()

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_full_board_to_exact_ats_and_application_route(self, fetch):
        fetch.side_effect = [
            (200, '<a href="' + ATS + '">Apply for this position</a>'),
            (200, HTML),
            (200, FORM),
        ]
        result = probe_discovery_official_ats_link(
            discovery(), active_ids={"remotejobs-org", "lever"}, today=TODAY,
        )
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual([item.args[0] for item in fetch.call_args_list],
                         [BOARD, ATS, ATS + "/apply"])
        self.assertEqual(result["official_role_url"], ATS)
        self.assertEqual(result["official_apply_url"], ATS + "/apply")
        self.assertTrue(result["first_party_role_match"])
        self.assertTrue(result["application_form_detected"])
        self.assertEqual(result["original_publication_date"], "2026-11-22")
        self.assertEqual(result["applicant_locations"], ["European Union"])
        self.assertTrue(result["board_page_checked"])
        self.assertEqual(result["board_http_status"], 200)
        # Even exact live ATS page + form is not independent employer proof.
        self.assertFalse(result["employer_verified"])
        self.assertEqual(result["status"], "first_party_page_probed_unverified_identity")

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_wrong_employer_in_ats_does_not_verify_role(self, fetch):
        wrong = HTML.replace('"name":"Acme"', '"name":"Another Firm"')
        fetch.side_effect = [
            (200, '<a href="' + ATS + '">Apply</a>'),
            (200, wrong),
            (200, FORM),
        ]
        result = probe_discovery_official_ats_link(
            discovery(), active_ids={"remotejobs-org", "lever"}, today=TODAY,
        )
        self.assertFalse(result["first_party_role_match"])
        self.assertFalse(result["employer_verified"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_multiple_unrelated_role_ids_cannot_be_chosen(self, fetch):
        fetch.return_value = (
            200, '<a href="' + ATS + '">Apply</a>'
                 '<a href="https://jobs.lever.co/acme/another-role">Other</a>',
        )
        result = probe_discovery_official_ats_link(
            discovery(), active_ids={"remotejobs-org", "lever"}, today=TODAY,
        )
        self.assertTrue(result["board_page_checked"])
        self.assertEqual(result["board_resolution_status"], "ambiguous_official_role_links")
        self.assertEqual(result["status"], "board_only_unverified")
        self.assertIsNone(result["official_apply_url"])
        fetch.assert_called_once_with(BOARD)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_hidden_redirects_unknown_ats_and_stale_provider_never_fetched(self, fetch):
        fetch.return_value = (
            200, '<a href="https://jobs.lever.co.evil.example/acme/job">Apply</a>'
                 '<a href="https://www.google.com/url?url=' + ATS + '">Redirect</a>'
                 '<a href="http://169.254.169.254/latest/meta-data">Internal</a>'
                 '<a href="' + ATS + '">Official</a>',
        )
        result = probe_discovery_official_ats_link(
            discovery(), active_ids={"remotejobs-org"}, today=TODAY,
        )
        self.assertEqual(result["board_resolution_status"], "no_exact_approved_ats_link")
        self.assertFalse(result["first_party_role_match"])
        fetch.assert_called_once_with(BOARD)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_only_exact_approved_board_source_can_be_opened(self, fetch):
        cases = [
            discovery("https://himalayas.app/companies/acme", "remotejobs-org"),
            discovery("https://evil.example/companies/acme/jobs/wordpress-developer"),
            discovery("http://himalayas.app/companies/acme/jobs/wordpress-developer"),
            discovery("https://himalayas.app.evil.example/companies/acme/jobs/test"),
            discovery(BOARD, "retired-source"),
            discovery("https://himalayas.app/companies/acme/jobs/wordpress-developer", "remotejobs-org"),
        ]
        for row in cases:
            with self.subTest(row=row):
                result = probe_discovery_official_ats_link(
                    row, active_ids={"remotejobs-org", "lever"}, today=TODAY,
                )
                self.assertFalse(result["board_page_checked"])
        result = probe_discovery_official_ats_link(
            discovery(), active_ids={"lever"}, today=TODAY,
        )
        self.assertFalse(result["board_page_checked"])
        fetch.assert_not_called()

    @patch("vacature_ingestion.official_page._fetch_html", return_value=(403, None))
    def test_board_unavailable_is_unknown_not_closed(self, fetch):
        result = probe_discovery_official_ats_link(
            discovery(), active_ids={"remotejobs-org", "lever"}, today=TODAY,
        )
        self.assertTrue(result["attempted"])
        self.assertEqual(result["board_http_status"], 403)
        self.assertFalse(result["employer_verified"])
        self.assertIsNone(result["official_role_url"])
        self.assertEqual(result["status"], "board_only_unverified")

    def test_recognizes_existing_wordpress_and_remotejobs_job_paths(self):
        for sid, url in (
            ("wordpress-jobs", "https://jobs.wordpress.net/job/wordpress-developer"),
            ("remotejobs-org", "https://remotejobs.org/remote-jobs/wordpress-developer"),
        ):
            with self.subTest(sid=sid):
                fetch = Mock(return_value=(200, '<a href="' + ATS + '">Apply</a>'))
                result = resolve_board_role_link(
                    discovery(url, sid), active_ids={sid, "lever"}, fetch_html=fetch,
                )
                self.assertEqual(result["official_role_url"], ATS)
                fetch.assert_called_once_with(url)

    def test_application_suffix_and_detail_url_are_one_identity(self):
        html = '<a href="' + ATS + '">Role</a><a href="' + ATS + '/apply">Apply</a>'
        result = resolve_board_role_link(
            discovery(), active_ids={"remotejobs-org", "lever"},
            fetch_html=Mock(return_value=(200, html)),
        )
        self.assertEqual(result["official_role_url"], ATS)


if __name__ == "__main__":
    unittest.main()
