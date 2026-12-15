"""Exact first-party ATS checks; never an automatic employer/NL verdict."""
from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import patch

from vacature_ingestion.ats_resolver import resolve_ats_url
from vacature_ingestion.official_page import (
    _same_exact_role_application, _trusted_tenant_url,
    fetch_official_page_evidence, probe_discovery_official_ats_link,
)

TODAY = date(2026, 11, 23)
ROLE_HTML = (
    '<html lang="en"><script type="application/ld+json">'
    '{"@type":"JobPosting","title":"WordPress Developer",'
    '"hiringOrganization":{"name":"Acme"},"datePosted":"2026-11-22",'
    '"jobLocationType":"TELECOMMUTE",'
    '"applicantLocationRequirements":{"name":"Netherlands"}}'
    '</script><body><h1>WordPress Developer</h1></body></html>'
)
FORM = ("<html lang='en'><form><input name='email' type='email'>"
        "<input name='resume' type='file'>"
        "<button type='submit'>Apply</button></form></html>")
RECRUITEE = "https://acme.recruitee.com/o/wordpress-developer"
JOBYLON = "https://emp.jobylon.com/jobs/8471-wordpress-developer"
JOBYLON_APPLY = "https://emp.jobylon.com/applications/jobs/8471/create"


def candidate(source_id, instance, url, apply):
    return {
        "source_type": "ats", "source_id": source_id,
        "source_instance": instance, "source_metadata": {"provider": source_id},
        "canonical_url": url, "apply_url": apply,
        "employer": "Acme", "title": "WordPress Developer",
    }


class NewATSProbeTests(unittest.TestCase):
    def test_recruitee_exact_role_but_not_tenant_root(self):
        self.assertEqual(resolve_ats_url(RECRUITEE)["account"], "acme")
        self.assertTrue(_trusted_tenant_url(RECRUITEE, provider="recruitee", account="acme"))
        self.assertTrue(_trusted_tenant_url(RECRUITEE+"/apply", provider="recruitee", account="acme"))
        for url in (
            "https://acme.recruitee.com", "https://acme.recruitee.com/o",
            "https://acme.recruitee.com/jobs", "https://other.recruitee.com/o/wordpress-developer",
            "https://jobs.channable.com/o/senior-engineering-manager-core",
            "https://acme.recruitee.com.evil.test/o/wordpress-developer",
            "https://acme.recruitee.com@evil.test/o/wordpress-developer",
            "http://acme.recruitee.com/o/wordpress-developer",
            "https://acme.recruitee.com/o/wordpress-developer/../other",
            "https://acme.recruitee.com/o/wordpress-developer/candidates/new",
            "https://acme.recruitee.com/o/wordpress-developer%2fother",
        ):
            with self.subTest(url=url):
                self.assertFalse(_trusted_tenant_url(url, provider="recruitee", account="acme"))

    def test_jobylon_exact_role_id_not_generic_or_other_job(self):
        self.assertEqual(resolve_ats_url(JOBYLON), {
            "provider": "jobylon-ats", "account": "8471",
            "careers_url": JOBYLON,
        })
        self.assertTrue(_trusted_tenant_url(JOBYLON, provider="jobylon-ats", account="8471"))
        self.assertTrue(_trusted_tenant_url(JOBYLON_APPLY, provider="jobylon-ats", account="8471"))
        self.assertTrue(_same_exact_role_application(
            JOBYLON, JOBYLON_APPLY, provider="jobylon-ats", account="8471"
        ))
        for url in (
            "https://emp.jobylon.com/jobs",
            "https://emp.jobylon.com/jobs/8471",
            "https://emp.jobylon.com/jobs/not-a-number-slug",
            "https://emp.jobylon.com/jobs/8471-evil%2fother",
            "https://emp.jobylon.com@evil.test/jobs/8471-wordpress-developer",
            "http://emp.jobylon.com/jobs/8471-wordpress-developer",
            "https://emp.jobylon.com/applications/jobs/8471/create",
        ):
            with self.subTest(url=url):
                self.assertIsNone(resolve_ats_url(url))
        self.assertFalse(_trusted_tenant_url(
            JOBYLON, provider="jobylon-ats", account="9999"
        ))
        self.assertFalse(_trusted_tenant_url(
            "https://emp.jobylon.com/applications/jobs/9999/create",
            provider="jobylon-ats", account="8471",
        ))

    def test_talentlyft_specific_tenant_and_exact_role_path(self):
        role = "https://addiko-ag.talentlyft.com/jobs/wordpress-developer-7b"
        self.assertEqual(resolve_ats_url(role)["provider"], "talentlyft-ats")
        self.assertEqual(resolve_ats_url(role)["account"], "addiko-ag")
        self.assertTrue(_trusted_tenant_url(
            role, provider="talentlyft-ats", account="addiko-ag",
        ))
        self.assertTrue(_trusted_tenant_url(
            "https://bornfight.talentlyft.com/swen/jobs/swen-open-application-eea",
            provider="talentlyft-ats", account="bornfight",
        ))
        for url in (
            "https://addiko-ag.talentlyft.com/",
            "https://addiko-ag.talentlyft.com/jobs",
            "https://addiko-ag.talentlyft.com/our-team",
            "https://addiko-ag.talentlyft.com/jobs/wordpress-developer-7b/apply",
            "https://addiko-ag.talentlyft.com/jobs/wordpress-developer-7b?job=other",
            "https://addiko-ag.talentlyft.com/jobs/wordpress-developer-7b%2fapply",
            "https://addiko-ag.talentlyft.com@evil.test/jobs/wordpress-developer-7b",
            "http://addiko-ag.talentlyft.com/jobs/wordpress-developer-7b",
            "https://other.talentlyft.com/jobs/wordpress-developer-7b",
            "https://addiko-ag.talentlyft.com/jobs/../jobs/wordpress-developer-7b",
        ):
            with self.subTest(url=url):
                self.assertFalse(_trusted_tenant_url(
                    url, provider="talentlyft-ats", account="addiko-ag",
                ))

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_talentlyft_job_requires_embedded_candidate_form(self, fetch):
        role = "https://addiko-ag.talentlyft.com/jobs/wordpress-developer-7b"
        html = ROLE_HTML.replace("</body>", FORM.replace(
            "<html lang='en'>", "").replace("</html>", "") + "</body>")
        fetch.return_value = (200, html)
        row = candidate("talentlyft-ats", "talentlyft-ats:addiko-ag", role, role)
        verified = fetch_official_page_evidence(row, active_ids={"talentlyft-ats"}, today=TODAY)
        self.assertTrue(verified["application_form_detected"])
        self.assertEqual(verified["apply_http_status"], 200)
        self.assertEqual(verified["status"], "matching_first_party_jobposting")
        fetch.assert_called_once_with(role)
        missing = fetch_official_page_evidence(
            {**row, "canonical_url": role, "apply_url": role},
            active_ids={"talentlyft-ats"}, today=TODAY,
        )
        self.assertTrue(missing["application_form_detected"])
        # A schema-only page without a visible role never verifies employer.
        fetch.return_value = (200, ROLE_HTML.replace(
            "<h1>WordPress Developer</h1>", "<h1>Different Job</h1>"))
        mismatch = fetch_official_page_evidence(row, active_ids={"talentlyft-ats"}, today=TODAY)
        self.assertNotEqual(mismatch["status"], "matching_first_party_jobposting")

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_recruitee_embedded_role_form_requires_candidate_fields(self, fetch):
        form = FORM.replace("<html lang='en'>", "").replace("</html>", "")
        fetch.return_value = (200, ROLE_HTML.replace("</body>", form+"</body>"))
        result = fetch_official_page_evidence(
            candidate("recruitee", "recruitee:acme", RECRUITEE, RECRUITEE),
            active_ids={"recruitee"}, today=TODAY,
        )
        self.assertEqual(result["status"], "matching_first_party_jobposting")
        self.assertTrue(result["application_form_detected"])
        self.assertEqual(result["apply_http_status"], 200)
        fetch.assert_called_once_with(RECRUITEE)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_recruitee_documented_exact_role_candidate_form_path(self, fetch):
        apply = RECRUITEE + "/c/new"
        self.assertTrue(_trusted_tenant_url(
            apply, provider="recruitee", account="acme",
        ))
        self.assertTrue(_same_exact_role_application(
            RECRUITEE, apply, provider="recruitee", account="acme",
        ))
        fetch.side_effect = [(200, ROLE_HTML), (200, FORM)]
        result = fetch_official_page_evidence(
            candidate("recruitee", "recruitee:acme", RECRUITEE, apply),
            active_ids={"recruitee"}, today=TODAY,
        )
        self.assertTrue(result["application_form_detected"])
        self.assertEqual(result["apply_http_status"], 200)
        self.assertEqual([x.args[0] for x in fetch.call_args_list], [RECRUITEE, apply])

        wrong = "https://acme.recruitee.com/o/unrelated-role/c/new"
        fetch.reset_mock()
        fetch.side_effect = None
        fetch.return_value = (200, ROLE_HTML)
        rejected = fetch_official_page_evidence(
            candidate("recruitee", "recruitee:acme", RECRUITEE, wrong),
            active_ids={"recruitee"}, today=TODAY,
        )
        self.assertEqual(rejected["status"], "application_route_unverified")
        self.assertFalse(rejected["application_form_detected"])
        fetch.assert_called_once_with(RECRUITEE)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_jobylon_official_role_and_exact_cross_path_form(self, fetch):
        fetch.side_effect = [(200, ROLE_HTML), (200, FORM)]
        result = fetch_official_page_evidence(
            candidate("jobylon-ats", "jobylon-ats:8471", JOBYLON, JOBYLON_APPLY),
            active_ids={"jobylon-ats"}, today=TODAY,
        )
        self.assertEqual(result["status"], "matching_first_party_jobposting")
        self.assertEqual(result["job_http_status"], 200)
        self.assertEqual(result["apply_http_status"], 200)
        self.assertTrue(result["application_form_detected"])
        self.assertEqual([x.args[0] for x in fetch.call_args_list], [JOBYLON, JOBYLON_APPLY])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_cross_job_jobylon_apply_cannot_be_verified(self, fetch):
        fetch.return_value = (200, ROLE_HTML)
        result = fetch_official_page_evidence(
            candidate("jobylon-ats", "jobylon-ats:8471", JOBYLON,
                      "https://emp.jobylon.com/applications/jobs/9999/create"),
            active_ids={"jobylon-ats"}, today=TODAY,
        )
        self.assertEqual(result["status"], "application_route_unverified")
        self.assertFalse(result["application_form_detected"])
        fetch.assert_called_once_with(JOBYLON)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_discovery_jobylon_preserves_pending_employer_evidence(self, fetch):
        fetch.side_effect = [(200, ROLE_HTML), (200, FORM)]
        row = {
            "source_type": "discovery", "source_id": "google-jobs",
            "canonical_url": JOBYLON, "apply_url": JOBYLON_APPLY,
            "employer": "Acme", "title": "WordPress Developer",
        }
        report = probe_discovery_official_ats_link(
            row, active_ids={"google-jobs", "jobylon-ats"}, today=TODAY,
        )
        self.assertEqual(report["official_role_url"], JOBYLON)
        self.assertEqual(report["official_apply_url"], JOBYLON_APPLY)
        self.assertTrue(report["first_party_role_match"])
        self.assertTrue(report["application_form_detected"])
        self.assertFalse(report["employer_verified"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_inactive_ats_and_redirecting_pages_fail_closed(self, fetch):
        row = {
            "source_type": "discovery", "source_id": "google-jobs",
            "canonical_url": JOBYLON, "apply_url": JOBYLON_APPLY,
            "employer": "Acme", "title": "WordPress Developer",
        }
        inactive = probe_discovery_official_ats_link(
            row, active_ids={"google-jobs"}, today=TODAY,
        )
        self.assertFalse(inactive["attempted"])
        fetch.assert_not_called()
        fetch.return_value = (302, None)
        redirect = probe_discovery_official_ats_link(
            row, active_ids={"google-jobs", "jobylon-ats"}, today=TODAY,
        )
        self.assertFalse(redirect["first_party_role_match"])
        self.assertIsNone(redirect["official_apply_url"])
        self.assertEqual(redirect["job_http_status"], 302)
        fetch.assert_called_once_with(JOBYLON)


    @patch("vacature_ingestion.official_page._fetch_html")
    def test_expired_first_party_role_skips_separate_application_fetch(self, fetch):
        old = ROLE_HTML.replace('"datePosted":"2026-11-22"', '"datePosted":"2026-10-01"')
        fetch.return_value = (200, old)
        row = {
            "source_type": "discovery", "source_id": "google-jobs",
            "canonical_url": JOBYLON, "apply_url": JOBYLON_APPLY,
            "employer": "Acme", "title": "WordPress Developer",
        }
        result = probe_discovery_official_ats_link(
            row, active_ids={"google-jobs", "jobylon-ats"}, today=TODAY,
            max_posting_age_days=14,
        )
        self.assertEqual(result["application_check_skipped"],
                         "official_original_post_too_old")
        self.assertEqual(result["original_publication_date"], "2026-10-01")
        self.assertTrue(result["first_party_role_match"])
        self.assertEqual(result["job_http_status"], 200)
        self.assertIsNone(result["official_apply_url"])
        fetch.assert_called_once_with(JOBYLON)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_current_first_party_role_keeps_exact_application_check(self, fetch):
        fetch.side_effect = [(200, ROLE_HTML), (200, FORM)]
        row = {
            "source_type": "discovery", "source_id": "google-jobs",
            "canonical_url": JOBYLON, "apply_url": JOBYLON_APPLY,
            "employer": "Acme", "title": "WordPress Developer",
        }
        result = probe_discovery_official_ats_link(
            row, active_ids={"google-jobs", "jobylon-ats"}, today=TODAY,
            max_posting_age_days=14,
        )
        self.assertIsNone(result["application_check_skipped"])
        self.assertTrue(result["application_form_detected"])
        self.assertEqual(result["official_apply_url"], JOBYLON_APPLY)
        self.assertEqual(fetch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
