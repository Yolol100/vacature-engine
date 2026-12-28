import unittest
from datetime import date
from unittest.mock import MagicMock, patch
from vacature_ingestion.official_page import (
    _trusted_tenant_url, verified_source_account, extract_ats_page_signals,
    _LIMIT, _fetch_html, fetch_official_page_evidence, probe_discovery_official_ats_link,
)
TODAY=date(2026,10,19)
def row():
    return {"source_type":"ats","source_id":"ashby","source_instance":"ashby:acme",
      "source_metadata":{"provider":"ashby"},"canonical_url":"https://jobs.ashbyhq.com/acme/job-123",
      "apply_url":"https://jobs.ashbyhq.com/acme/job-123/apply","title":"WordPress Developer","employer":"Acme"}
HTML='''<html lang="en"><script type="application/ld+json">{"@type":"JobPosting","title":"WordPress Developer","hiringOrganization":{"name":"Acme"},"datePosted":"2026-10-18","jobLocationType":"TELECOMMUTE","applicantLocationRequirements":{"name":"Netherlands"}}</script><body><h1>WordPress Developer</h1><p>Apply for our open engineering role.</p></body></html>'''
class OfficialPageTests(unittest.TestCase):
    @patch("vacature_ingestion.official_page.build_opener")
    def test_html_cap_handles_realistic_730kb_ats_without_unbounded_reads(self, build):
        response = MagicMock()
        response.status = 200
        response.headers.get.return_value = "text/html; charset=utf-8"
        build.return_value.open.return_value.__enter__.return_value = response
        self.assertGreaterEqual(_LIMIT, 730110)
        response.read.return_value = b"<html>" + b"x" * (730110 - 13) + b"</html>"
        status, body = _fetch_html("https://jobs.lever.co/acme/job-123")
        self.assertEqual(status, 200)
        self.assertEqual(len(body), 730110)
        response.read.assert_called_with(_LIMIT + 1)

        response.read.return_value = b"x" * (_LIMIT + 1)
        status, body = _fetch_html("https://jobs.lever.co/acme/job-123")
        self.assertEqual(status, 200)
        self.assertIsNone(body)

    def test_account_bound_and_invalid_domain_rejected(self):
        self.assertEqual(verified_source_account(row(),active_ids={"ashby"}),("ashby","acme"))
        for url in ("https://evil.example/acme/job-123","https://jobs.ashbyhq.com/other/job-123",
                    "https://jobs.ashbyhq.com@evil.example/acme/job-123","http://jobs.ashbyhq.com/acme/job-123"):
            with self.subTest(url=url):
                self.assertFalse(_trusted_tenant_url(url,provider="ashby",account="acme"))
    def test_visible_only_employment_type_is_normalized_and_conservative(self):
        from vacature_ingestion.official_page import _DirectMarkup, _visible_role_facts
        markup = _DirectMarkup()
        markup._visible = ["Employment type: Full-time employee"]
        facts = _visible_role_facts(markup, date(2026, 12, 20))
        self.assertEqual(facts["employment_types"], ["FULL_TIME", "EMPLOYEE"])
        self.assertEqual(facts["employment_quote"], "Employment type: Full-time employee")

        markup._visible = ["Employment type: Freelance"]
        facts = _visible_role_facts(markup, date(2026, 12, 20))
        self.assertEqual(facts["employment_types"], ["CONTRACTOR"])

        markup._visible = ["Employment type: Internship"]
        facts = _visible_role_facts(markup, date(2026, 12, 20))
        self.assertEqual(facts["employment_types"], ["INTERN"])

        markup._visible = ["Employment type: Contractor", "Employment type: Full-time employee"]
        facts = _visible_role_facts(markup, date(2026, 12, 20))
        self.assertIsNone(facts["employment_types"])

    def test_structured_same_employer_and_title(self):
        result=extract_ats_page_signals(HTML,title="WordPress Developer",employer="Acme",today=TODAY)
        self.assertEqual(result["status"],"matching_first_party_jobposting")
        self.assertEqual(result["structured"]["applicant_locations"],["Netherlands"])
        self.assertEqual(result["page_language"],"en")
    def test_schema_without_visible_role_is_not_official_page_proof(self):
        hidden = HTML.replace("<h1>WordPress Developer</h1>", "<h1>Some other job</h1>")
        result = extract_ats_page_signals(
            hidden, title="WordPress Developer", employer="Acme", today=TODAY
        )
        self.assertIsNone(result["structured"])
        self.assertEqual(result["status"], "structured_role_not_visible_on_page")

    def test_hidden_script_or_style_title_is_not_visible_proof(self):
        no_body = HTML.replace("<h1>WordPress Developer</h1>", "")
        no_body = no_body.replace("<p>Apply", "<style>WordPress Developer</style><p>Apply")
        result = extract_ats_page_signals(
            no_body, title="WordPress Developer", employer="Acme", today=TODAY
        )
        self.assertIsNone(result["structured"])

    def test_wrong_employer_not_authoritative(self):
        result=extract_ats_page_signals(HTML,title="WordPress Developer",employer="Other",today=TODAY)
        self.assertIsNone(result["structured"])
    def test_untrusted_link_never_fetched(self):
        bad={**row(),"canonical_url":"https://evil.example/job"}
        with patch("vacature_ingestion.official_page._fetch_html") as fetch:
            result=fetch_official_page_evidence(bad,active_ids={"ashby"},today=TODAY)
        fetch.assert_not_called()
        self.assertEqual(result["status"],"unverified")
    @patch("vacature_ingestion.official_page._fetch_html")
    def test_old_exact_role_skips_separate_application_read(self,fetch):
        old = HTML.replace("2026-10-18", "2026-09-01")
        fetch.return_value = (200,old)
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY,
                                            max_posting_age_days=14)
        self.assertEqual(result["application_check_skipped"],"official_original_post_too_old")
        self.assertEqual(result["status"],"matching_first_party_jobposting")
        self.assertEqual(result["structured"]["date_posted"],"2026-09-01")
        self.assertIsNone(result["apply_http_status"])
        fetch.assert_called_once_with(row()["canonical_url"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_expired_exact_role_skips_separate_application_read(self,fetch):
        expired=HTML.replace('"datePosted":"2026-10-18"', '"datePosted":"2026-10-18","validThrough":"2026-10-18"')
        fetch.return_value=(200,expired)
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY,
                                            max_posting_age_days=14)
        self.assertEqual(result["application_check_skipped"],"official_job_expired")
        fetch.assert_called_once_with(row()["canonical_url"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_unknown_or_current_date_does_not_skip_application_read(self,fetch):
        for body in (HTML,HTML.replace('"datePosted":"2026-10-18",',''),
                     HTML.replace('"hiringOrganization":{"name":"Acme"}',
                                  '"hiringOrganization":{"name":"Different Employer"}')
                         .replace("2026-10-18","2026-09-01")):
            with self.subTest(body=body):
                fetch.reset_mock()
                fetch.side_effect=[(200,body),(200,"<html lang='en'><body>Apply</body></html>")]
                result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY,
                                                    max_posting_age_days=14)
                self.assertNotIn("application_check_skipped",result)
                self.assertEqual(fetch.call_count,2)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_application_language_from_separate_page(self,fetch):
        fetch.side_effect=[(200,HTML),(200,"<html lang='en'><body>Apply</body></html>")]
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY)
        self.assertIsNone(result["application_language"])
        self.assertEqual(result["application_page_language"],"en")
        self.assertEqual(fetch.call_count,2)
    @patch("vacature_ingestion.official_page._fetch_html")
    def test_exact_application_form_requires_input_and_submit(self,fetch):
        fetch.side_effect=[
            (200,HTML),
            (200,"<html lang='en'><body><form>"
                 "<input name='email' type='email'>"
                 "<input name='resume' type='file'>"
                 "<button type='submit'>Apply</button>"
                 "</form></body></html>"),
        ]
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY)
        self.assertTrue(result["application_form_detected"])
        self.assertIsNone(result["application_language"])
        self.assertEqual(result["application_page_language"],"en")

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_200_ok_without_real_application_form_not_proof(self,fetch):
        fetch.side_effect=[
            (200,HTML),(200,"<html lang='en'><body>Applications coming soon</body></html>"),
        ]
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY)
        self.assertEqual(result["apply_http_status"],200)
        self.assertFalse(result["application_form_detected"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_hidden_template_form_not_application_proof(self,fetch):
        fetch.side_effect=[
            (200,HTML),(200,"<html lang='en'><template><form>"
                        "<input type='email'><input name='resume' type='file'>"
                        "<button type='submit'>Send</button>"
                        "</form></template></html>"),
        ]
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY)
        self.assertFalse(result["application_form_detected"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_missing_separate_apply_page_remains_unknown(self,fetch):
        item={**row(),"apply_url":row()["canonical_url"]}
        fetch.return_value=(200,HTML)
        result=fetch_official_page_evidence(item,active_ids={"ashby"},today=TODAY)
        self.assertIsNone(result["application_language"])
        self.assertEqual(fetch.call_count,1)
    @patch("vacature_ingestion.official_page._fetch_html")
    def test_404_only_strong_closure(self,fetch):
        fetch.return_value=(404,None)
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY)
        self.assertEqual(result["status"],"closed_at_exact_ats_route")

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_embedded_application_form_is_verified_without_second_request(self,fetch):
        item={**row(),"apply_url":row()["canonical_url"]}
        form="<form><input type='email'><input type='file' name='resume'><button>Apply</button></form>"
        fetch.return_value=(200,HTML.replace("</body>",form+"</body>"))
        result=fetch_official_page_evidence(item,active_ids={"ashby"},today=TODAY)
        self.assertTrue(result["application_form_detected"])
        self.assertEqual(result["apply_http_status"],200)
        self.assertIsNone(result["application_language"])
        self.assertEqual(fetch.call_count,1)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_same_tenant_different_job_application_is_not_requested(self,fetch):
        item={**row(),"apply_url":"https://jobs.ashbyhq.com/acme/other-job/apply"}
        fetch.return_value=(200,HTML)
        result=fetch_official_page_evidence(item,active_ids={"ashby"},today=TODAY)
        self.assertEqual(result["status"],"application_route_unverified")
        self.assertFalse(result["application_form_detected"])
        self.assertEqual(fetch.call_count,1)

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_newsletter_and_hidden_forms_never_prove_embedded_application(self,fetch):
        item={**row(),"apply_url":row()["canonical_url"]}
        form="<form><input type='email'><input type='file' name='resume'><button>Apply</button></form>"
        for hidden in ("<div hidden>"+form+"</div>",
                       "<div style='display: none'>"+form+"</div>",
                       "<div aria-hidden='true'>"+form+"</div>",
                       "<form><input type='email'><button>Subscribe</button></form>",
                       form.replace("<button>","<button disabled>")):
            fetch.return_value=(200,HTML.replace("</body>",hidden+"</body>"))
            result=fetch_official_page_evidence(item,active_ids={"ashby"},today=TODAY)
            self.assertFalse(result["application_form_detected"])

    def test_hidden_attributes_do_not_prove_visible_role_title(self):
        for opening in ("<div hidden>","<div style='display:none'>","<div aria-hidden='true'>"):
            html=HTML.replace("<h1>WordPress Developer</h1>",opening+"WordPress Developer</div>")
            result=extract_ats_page_signals(html,title="WordPress Developer",employer="Acme",today=TODAY)
            self.assertIsNone(result["structured"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_hidden_candidate_inputs_never_prove_application_form(self,fetch):
        for embedded in (True,False):
            for name in ("first_name","full_name","resume","cv"):
                with self.subTest(embedded=embedded,name=name):
                    form=("<form><input type='email'>"
                          f"<input type='hidden' name='{name}'>"
                          "<button>Subscribe</button></form>")
                    item=row()
                    if embedded:
                        item["apply_url"]=item["canonical_url"]
                        fetch.side_effect=[(200,HTML.replace("</body>",form+"</body>"))]
                    else:
                        fetch.side_effect=[(200,HTML),(200,"<html lang='en'>"+form+"</html>")]
                    result=fetch_official_page_evidence(item,active_ids={"ashby"},today=TODAY)
                    self.assertFalse(result["application_form_detected"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_disabled_fieldset_controls_never_prove_application_form(self,fetch):
        forms=(
            "<form><fieldset disabled><input type='email'><input name='first_name'>"
            "<button>Apply</button></fieldset></form>",
            "<form><input type='email'><fieldset disabled><fieldset>"
            "<input type='file' name='resume'></fieldset></fieldset><button>Apply</button></form>",
            "<form><fieldset disabled><input type='email'></fieldset>"
            "<input type='file' name='resume'><button>Apply</button></form>",
            "<form><input type='email'><input name='first_name'>"
            "<fieldset disabled><button>Apply</button></fieldset></form>",
        )
        for embedded in (True,False):
            for form in forms:
                with self.subTest(embedded=embedded,form=form):
                    item=row()
                    if embedded:
                        item["apply_url"]=item["canonical_url"]
                        fetch.side_effect=[(200,HTML.replace("</body>",form+"</body>"))]
                    else:
                        fetch.side_effect=[(200,HTML),(200,"<html lang='en'>"+form+"</html>")]
                    result=fetch_official_page_evidence(item,active_ids={"ashby"},today=TODAY)
                    self.assertFalse(result["application_form_detected"])

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_separate_apply_newsletter_requires_candidate_fields(self,fetch):
        fetch.side_effect=[(200,HTML),(200,"<html lang='en'><body>Apply here"
                          "<footer><form><input type='email'>"
                          "<button>Subscribe</button></form></footer></body></html>")]
        result=fetch_official_page_evidence(row(),active_ids={"ashby"},today=TODAY)
        self.assertEqual(result["apply_http_status"],200)
        self.assertFalse(result["application_form_detected"])

    def test_servebolt_teamtailor_requires_both_registered_sources_and_exact_role_url(self):
        item = {
            "source_type": "ats",
            "source_id": "teamtailor",
            "source_instance": "teamtailor:servebolt",
            "source_metadata": {
                "provider": "teamtailor",
                "registry_source_id": "company-servebolt",
            },
            "canonical_url": "https://careers.servebolt.com/jobs/123-wordpress-developer",
            "title": "WordPress Developer",
            "employer": "Servebolt",
        }
        active = {"teamtailor", "company-servebolt"}
        self.assertEqual(
            verified_source_account(item, active_ids=active), ("teamtailor", "servebolt")
        )
        self.assertIsNone(verified_source_account(item, active_ids={"teamtailor"}))
        self.assertIsNone(verified_source_account(item, active_ids={"company-servebolt"}))
        for url in (
            "https://careers.servebolt.com/jobs/",
            "https://careers.servebolt.com/jobs/123",
            "https://careers.servebolt.com/jobs/123-wordpress-developer/apply",
            "https://evil.example/jobs/123-wordpress-developer",
            "https://careers.servebolt.com/other/123-wordpress-developer",
        ):
            with self.subTest(url=url):
                self.assertIsNone(verified_source_account(
                    {**item, "canonical_url": url}, active_ids=active
                ))
        self.assertIsNone(verified_source_account(
            {**item, "source_metadata": {"provider": "teamtailor"}},
            active_ids=active,
        ))

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_enabled_form_after_disabled_fieldset_still_proves_application(self,fetch):
        form=("<fieldset disabled><fieldset><input name='unused'></fieldset></fieldset>"
              "<form><fieldset><input type='email'><input name='full_name'>"
              "<button>Apply</button></fieldset></form>")
        for embedded in (True,False):
            with self.subTest(embedded=embedded):
                item=row()
                if embedded:
                    item["apply_url"]=item["canonical_url"]
                    fetch.side_effect=[(200,HTML.replace("</body>",form+"</body>"))]
                else:
                    fetch.side_effect=[(200,HTML),(200,"<html lang='en'>"+form+"</html>")]
                result=fetch_official_page_evidence(item,active_ids={"ashby"},today=TODAY)
                self.assertTrue(result["application_form_detected"])
    @patch("vacature_ingestion.official_page._fetch_html")
    def test_discovered_ats_exact_job_and_apply_route_are_probed_without_promotion(self, fetch):
        form = ("<html lang='en'><form><input type='email' name='email'>"
                "<input type='file' name='resume'><button type='submit'>Apply</button>"
                "</form></html>")
        fetch.side_effect = [(200, HTML), (200, form)]
        discovered = {
            **row(), "source_type": "discovery", "source_id": "google-jobs",
            "source_instance": "google-jobs:worldwide",
            "source_metadata": {"provider": "serpapi_google"},
        }
        report = probe_discovery_official_ats_link(
            discovered, active_ids={"ashby", "google-jobs"}, today=TODAY,
        )
        self.assertEqual(fetch.call_count, 2)
        self.assertTrue(report["attempted"])
        self.assertTrue(report["first_party_role_match"])
        self.assertTrue(report["application_form_detected"])
        self.assertEqual(report["job_http_status"], 200)
        self.assertEqual(report["apply_http_status"], 200)
        self.assertEqual(report["applicant_locations"], ["Netherlands"])
        self.assertEqual(report["official_apply_url"], "https://jobs.ashbyhq.com/acme/job-123/apply")
        self.assertFalse(report["employer_verified"])
        self.assertEqual(report["status"], "first_party_page_probed_unverified_identity")

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_board_url_without_exact_approved_ats_link_is_not_fetched(self, fetch):
        discovered = {
            "canonical_url": "https://himalayas.app/companies/acme/jobs/wordpress-developer",
            "apply_url": "https://himalayas.app/jobs/apply",
            "title": "WordPress Developer", "employer": "Acme",
        }
        report = probe_discovery_official_ats_link(
            discovered, active_ids={"ashby", "himalayas"}, today=TODAY,
        )
        self.assertFalse(report["attempted"])
        self.assertEqual(report["status"], "no_approved_exact_ats_role_link")
        self.assertIsNone(report["official_apply_url"])
        fetch.assert_not_called()

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_unapproved_or_unsafe_ats_discovery_links_are_not_fetched(self, fetch):
        for link in (
            "https://jobs.ashbyhq.com/acme",
            "https://evil.test/acme/job-123",
            "https://jobs.ashbyhq.com.evil.com/acme/job-123",
            "https://jobs.ashbyhq.com@evil.com/acme/job-123",
            "http://jobs.ashbyhq.com/acme/job-123",
            "https://jobs.ashbyhq.com:8443/acme/job-123",
        ):
            with self.subTest(link=link):
                report = probe_discovery_official_ats_link({
                    "canonical_url": link, "title": "WordPress Developer",
                    "employer": "Acme",
                }, active_ids={"ashby"}, today=TODAY)
                self.assertFalse(report["attempted"])
        report = probe_discovery_official_ats_link(
            row(), active_ids={"google-jobs"}, today=TODAY,
        )
        self.assertFalse(report["attempted"])
        fetch.assert_not_called()

    @patch("vacature_ingestion.official_page._fetch_html")
    def test_lever_exact_apply_route_probed_if_missing_or_wrong_on_discovery(self, fetch):
        form = ("<html lang='en'><form><input type='email'>"
                "<input name='resume' type='file'><button type='submit'>Apply</button>"
                "</form></html>")
        discovered = {
            **row(), "source_type": "discovery",
            "source_id": "google-jobs",
            "canonical_url": "https://jobs.lever.co/acme/job-123",
            "apply_url": "https://jobs.lever.co/acme/different-role/apply",
        }
        fetch.side_effect = [(200, HTML), (200, form)]
        report = probe_discovery_official_ats_link(
            discovered, active_ids={"lever", "google-jobs"}, today=TODAY,
        )
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args_list[0].args[0],
                         "https://jobs.lever.co/acme/job-123")
        self.assertEqual(fetch.call_args_list[1].args[0],
                         "https://jobs.lever.co/acme/job-123/apply")
        self.assertTrue(report["application_form_detected"])
        self.assertEqual(report["apply_http_status"], 200)
        self.assertEqual(report["official_apply_url"], "https://jobs.lever.co/acme/job-123/apply")
        self.assertFalse(report["employer_verified"])

    @patch("vacature_ingestion.official_page._fetch_html", return_value=(200, HTML))
    def test_missing_employer_on_search_hit_does_not_establish_identity(self, fetch):
        discovered = {
            "canonical_url": "https://jobs.ashbyhq.com/acme/job-123",
            "title": "WordPress Developer", "employer": None,
        }
        report = probe_discovery_official_ats_link(
            discovered, active_ids={"ashby"}, today=TODAY,
        )
        self.assertTrue(report["attempted"])
        self.assertFalse(report["first_party_role_match"])
        self.assertFalse(report["employer_verified"])
        self.assertIsNone(report["original_publication_date"])

if __name__=="__main__": unittest.main()
