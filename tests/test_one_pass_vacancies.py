"""Offline integration tests: no Google calls, external sites or Register writes."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from vacature_engine.simple import policy_from_config
from vacature_ingestion.models import SourceSpec
from vacature_ingestion.runner import SourceRunResult
from scripts.one_pass_vacancies import (
    _official_page_exclusion, _missing_ranking_evidence,
    _previous_index, _history_url_keys,
    RegisterPreflightError, google_free_gate, live_policy, load_register, parse_table,
    evaluate_observations, plan_free_source_batches, run_once, screen_review_candidates,
    select_free_specs,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = {
    "cross_run_deduplication": "TRUE", "max_posting_age_days": "7",
    "max_output_roles": "5", "min_monthly_salary_eur": "3500",
    "min_output_score": "75", "min_core_fit": "40",
    "min_evidence_fit": "10", "allowed_listing_languages": "nl,en",
    "target_role_families": "wordpress_ecosystem,web_design_development,ai_workflow_automation",
    "direct_discovery_order": "ats,discovery_api,job_board,discovery",
    "dedupe_previous_statuses": "seen,shown,submitted,applied,rejected,excluded",
}
def tables():
    return {
        "Config": [{"key": k, "value": v} for k, v in CONFIG.items()],
        "Bronnen": [
            {"source_id": n, "status": "active", "source_type": kind,
             "priority": "high"} for n, kind in [
                ("google-jobs", "discovery"), ("ashby", "ats"),
                ("greenhouse", "ats"), ("lever", "ats"), ("himalayas", "discovery_api"),
                ("remote-ok", "job_board"), ("we-work-remotely", "job_board"),
            ]
        ],
        "Vacatures": [
            {"vacancy_id": "old", "status": "submitted",
             "canonical_url": "https://jobs.ashbyhq.com/acme/old",
             "official_url": "", "title": "WordPress Developer", "employer": "Acme"}
        ],
        "Applications": [{"vacancy_id": "old", "status": "submitted",
                          "application_url": "https://jobs.ashbyhq.com/acme/old"}],
        "Feedback": [{"vacancy_id": "old", "state": "rejected", "applied": "TRUE"}],
        "ApplicationEvents": [{"vacancy_id": "old", "event_type": "submitted"}],
        "CandidateEvidence": [{"evidence_id": "e1", "claim": "WordPress", "active": "TRUE"}],
        "JobSnapshots": [],
    }
def current_tables():
    t = tables()
    for row in t["Bronnen"]:
        if row["source_id"] == "google-jobs":
            row["status"] = "retired"
    return t


def observation(url, title="WordPress Developer", source_type="ats", **kwargs):
    return {"canonical_url": url, "url": url, "title": title,
            "source_type": source_type, "source_id": "ashby",
            "employer": "Acme", **kwargs}

class OnePassTests(unittest.TestCase):
    def test_current_title_policy_excludes_shopify_and_keeps_acf(self):
        t=tables()
        t["Config"]=[dict(r,value="wordpress_ecosystem") if r["key"]=="target_role_families" else r
                     for r in t["Config"]]
        t["Config"].append({"key":"vacancy_excluded_role_title_terms","value":"shopify"})
        config={r["key"]:r["value"] for r in t["Config"]}
        candidates=[
            observation("https://jobs.ashbyhq.com/acme/shopify-new", title="WordPress and Shopify Developer"),
            observation("https://jobs.ashbyhq.com/acme/acf-new", title="ACF Plugin Developer"),
            observation("https://jobs.ashbyhq.com/acme/other-new", title="ACFT Developer"),
        ]
        selected,counts=screen_review_candidates(candidates,t,policy_from_config(config),today=date(2026,12,3))
        self.assertEqual([r["title"] for r in selected],["ACF Plugin Developer"])
        self.assertGreaterEqual(counts["off_target"],2)

    def test_indexed_review_sort_preserves_original_priority_and_order(self):
        from scripts.one_pass_vacancies import _review_sort_index, _review_sort_key
        fixture = {
            "Config": [{"key": "direct_discovery_order",
                        "value": "ats, job_board, ats, google"}],
            "Bronnen": [
                {"source_id": "a", "status": "retired", "priority": "high"},
                {"source_id": "a", "status": "ACTIVE", "priority": "low"},
                {"source_id": "a", "status": "active", "priority": "high"},
                {"source_id": "b", "status": "active", "priority": "medium"},
                {"source_id": "google-jobs", "status": "active", "priority": "HIGH"},
            ],
        }
        idx = _review_sort_index(fixture)
        rows = [
            {"source_id": "a", "source_type": "ats", "url": "z"},
            {"source_id": "b", "source_type": "job_board", "url": "b"},
            {"source_id": "missing", "source_type": "other", "url": "a"},
            {"source_id": "google-jobs", "source_type": "discovery", "url": "c"},
            {"source_id": "a", "source_type": "ats", "canonical_url": "a", "url": "z"},
            {"source_id": "missing", "source_type": ["invalid"], "url": "d"},
        ]
        expected = [(0, 2, "z"), (1, 1, "b"), (999, 3, "a"),
                    (3, 0, "c"), (0, 2, "a"), (999, 3, "d")]
        self.assertEqual([_review_sort_key(row, fixture, sort_index=idx)
                          for row in rows], expected)
        self.assertEqual([_review_sort_key(row, fixture) for row in rows], expected)
        self.assertEqual(sorted(rows, key=lambda row: _review_sort_key(row, fixture,
                                                                       sort_index=idx)),
                         [rows[i] for i in (4, 0, 1, 3, 2, 5)])

    def _register_batch_response(self, url):
        from scripts.one_pass_vacancies import SHEETS
        self.assertIn("/values:batchGet?", url)
        names = parse_qs(urlsplit(url).query).get("ranges", [])
        result = []
        for ref in names:
            name = ref.split("!", 1)[0]
            self.assertIn(name, SHEETS)
            header = sorted(SHEETS[name])
            row = [
                "active" if col == "status" else
                "test" if col == "source_id" else
                "TRUE" if col in {"value", "active"} else
                "claim" if col == "claim" else
                "evidence-1" if col == "evidence_id" else
                "key" if col == "key" else ""
                for col in header
            ]
            result.append({"range": name + "!A1:AH2000",
                           "values": [header, row]})
        return {"valueRanges": result}

    def test_public_discovery_batch_never_requests_private_evidence(self):
        seen = []

        def fake_request(url, token):
            seen.append(url)
            self.assertNotIn("CandidateEvidence", url)
            return self._register_batch_response(url)

        with patch.dict(os.environ, {"GOOGLE_SERVICE_ACCOUNT_JSON": '{"fake":"secret"}'}), \
             patch("scripts.one_pass_vacancies._service_account_token", return_value="synthetic"), \
             patch("scripts.one_pass_vacancies._request_json", side_effect=fake_request):
            result = load_register(include_candidate_evidence=False)
        self.assertEqual(result["CandidateEvidence"], [])
        self.assertEqual(len(seen), 1)
        self.assertEqual(len(parse_qs(urlsplit(seen[0]).query)["ranges"]), 7)
        self.assertTrue(result["Config"] and result["Bronnen"])

    def test_private_register_batch_includes_only_requested_tabs(self):
        seen = []
        def fake_request(url, token):
            seen.append(url)
            return self._register_batch_response(url)
        with patch.dict(os.environ, {"GOOGLE_SERVICE_ACCOUNT_JSON": '{"fake":"secret"}'}), \
             patch("scripts.one_pass_vacancies._service_account_token", return_value="synthetic"), \
             patch("scripts.one_pass_vacancies._request_json", side_effect=fake_request):
            result = load_register(include_candidate_evidence=True)
        self.assertEqual(len(seen), 1)
        self.assertIn("CandidateEvidence!A1:AH2000",
                      parse_qs(urlsplit(seen[0]).query)["ranges"])
        self.assertEqual(len(parse_qs(urlsplit(seen[0]).query)["ranges"]), 8)
        self.assertEqual(len(result["CandidateEvidence"]), 1)

    def test_register_batch_fails_closed_on_missing_or_wrong_tab(self):
        for kind in ("missing", "mismatch", "malformed"):
            with self.subTest(kind=kind):
                def fake_request(url, token):
                    response = self._register_batch_response(url)
                    if kind == "missing":
                        response["valueRanges"].pop()
                    elif kind == "mismatch":
                        response["valueRanges"][0]["range"] = "Other!A1:AH2000"
                    else:
                        response["valueRanges"][0]["values"] = []
                    return response
                with patch.dict(os.environ, {"GOOGLE_SERVICE_ACCOUNT_JSON": '{"fake":"secret"}'}), \
                     patch("scripts.one_pass_vacancies._service_account_token", return_value="synthetic"), \
                     patch("scripts.one_pass_vacancies._request_json", side_effect=fake_request), \
                     self.assertRaises(RegisterPreflightError):
                    load_register(include_candidate_evidence=False)

    def test_public_run_rejects_private_receipts_or_injected_cv_claims(self):
        t = current_tables()
        with self.assertRaises(ValueError):
            run_once(t, ROOT, "check", private_candidate_evidence_available=False)
        t["CandidateEvidence"] = []
        with self.assertRaises(ValueError):
            run_once(t, ROOT, "check", verified_assessments=[{
                "canonical_url": "https://jobs.example.org/role",
            }], private_candidate_evidence_available=False)
        report = run_once(t, ROOT, "check",
                          private_candidate_evidence_available=False)
        self.assertFalse(report["specialist_handoff"]["private_candidate_evidence_loaded"])
        self.assertEqual(report["source_health"]["proposals"], [])

    def test_missing_table_and_columns_fail_closed(self):
        with self.assertRaises(RegisterPreflightError):
            parse_table([], {"vacancy_id"}, "Vacatures")
        with self.assertRaises(RegisterPreflightError):
            parse_table([["wrong"]], {"vacancy_id"}, "Vacatures")

    def test_policy_reads_live_register(self):
        _, p = live_policy(tables())
        self.assertEqual(p.max_posting_age_days, 7)
        self.assertEqual(p.max_output_roles, 5)

    def test_known_applied_and_rejected_role_suppressed(self):
        rows, c = screen_review_candidates([
            observation("https://jobs.ashbyhq.com/acme/old"),
            observation("https://jobs.ashbyhq.com/acme/new", title="AI Automation Engineer"),
        ], tables(), policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(c["previously_registered"], 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "unverified_review_only")
        self.assertNotIn("application_status", rows[0])

    def test_five_explicit_skip_feedback_urls_remain_suppressed_without_vacature_rows(self):
        t = tables()
        for row in t["Config"]:
            if row["key"] == "dedupe_previous_statuses":
                row["value"] += ",not_interested"
                break
        rejected = [
            ("virtual-colleague-woocommerce-web-developer-20261113-user-skip",
             "WooCommerce Web Developer",
             "https://dailyremote.com/remote-job/woo-commerce-web-developer-with-graphic-design-skills-5906035",
             "feedback_text", "Source"),
            ("builder-studios-webflow-developer-20261119-user-skip",
             "Webflow Developer",
             "https://www.thebuilderstudios.com/job-openings/webflow-developer",
             "notes", "Official URL"),
            ("kosli-frontend-developer-20261119-user-skip",
             "Frontend Developer",
             "https://www.kosli.com/careers/frontend-developer/",
             "notes", "Official URL"),
            ("elevenlabs-website-growth-engineer-20261119-user-skip",
             "Website Growth Engineer",
             "https://jobs.ashbyhq.com/elevenlabs/71992118-5b37-4a4a-a862-99e82e02916f",
             "notes", "Official URL"),
            ("almaviva-uiux-designer-20261119-user-skip",
             "UI/UX Designer",
             "https://almavivadebelgique.be/o/uiux-designer-remote-from-eu-deadline-231126",
             "notes", "Official URL"),
        ]
        for vacancy_id, _, url, column, label in rejected:
            t["Feedback"].append({"vacancy_id": vacancy_id, "state": "not_interested",
                                  column: f"Explicit user skip. {label}: {url}. Do not show again."})
        # Different discovery source and a different candidate ID must not
        # bypass the user's recorded rejection.
        findings = [observation(url, title=title) for _, title, url, _, _ in rejected]
        rows, counts = screen_review_candidates(
            findings, t, policy_from_config(CONFIG), today=date(2026, 11, 22))
        self.assertEqual(rows, [])
        self.assertEqual(counts["previously_registered"], 5)
        historic, _ = _previous_index(t)
        self.assertNotIn("url:https://jobs.ashbyhq.com/elevenlabs/unrelated-role", historic)

    def test_skip_notes_cannot_block_careers_root_or_unlabeled_link(self):
        t = tables()
        for row in t["Config"]:
            if row["key"] == "dedupe_previous_statuses":
                row["value"] += ",not_interested"
        t["Feedback"].extend([
            {"vacancy_id": "skip-landing", "state": "not_interested",
             "notes": "Official URL: https://www.thebuilderstudios.com/job-openings/"},
            {"vacancy_id": "skip-unlabeled", "state": "not_interested",
             "notes": "https://jobs.ashbyhq.com/elevenlabs/unlabeled-role"},
            {"vacancy_id": "skip-not-rejected", "state": "seen",
             "notes": "Official URL: https://jobs.ashbyhq.com/elevenlabs/seen-role"},
        ])
        keys, _ = _previous_index(t)
        for url in ("https://www.thebuilderstudios.com/job-openings/",
                    "https://jobs.ashbyhq.com/elevenlabs/unlabeled-role",
                    "https://jobs.ashbyhq.com/elevenlabs/seen-role"):
            self.assertFalse(_history_url_keys(url) & keys)


    def test_only_configured_history_statuses_are_blocking(self):
        t = tables()
        t["Vacatures"].append({
            "vacancy_id": "unreviewed", "status": "discovered",
            "canonical_url": "https://jobs.ashbyhq.com/acme/unreviewed",
            "official_url": "", "employer": "Other", "title": "Web Developer",
        })
        rows, counts = screen_review_candidates([
            observation("https://jobs.ashbyhq.com/acme/unreviewed",
                        title="Web Developer"),
        ], t, policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(counts["previously_registered"], 0)
        self.assertEqual(len(rows), 1)

    def test_application_history_without_vacancy_row_is_blocked(self):
        t = tables()
        t["Applications"].append({
            "vacancy_id": "orphan", "status": "submitted",
            "application_url": "https://jobs.ashbyhq.com/acme/orphan",
        })
        rows, counts = screen_review_candidates([
            observation("https://jobs.ashbyhq.com/acme/orphan",
                        title="Automation Engineer"),
        ], t, policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(rows, [])
        self.assertEqual(counts["previously_registered"], 1)

    def test_missing_dedupe_config_fails_closed(self):
        t = tables()
        t["Config"] = [r for r in t["Config"] if r["key"] != "dedupe_previous_statuses"]
        with self.assertRaises(RegisterPreflightError):
            screen_review_candidates([], t, policy_from_config(CONFIG),
                                     today=date(2026, 10, 19))

    def test_weak_history_match_is_not_recommended(self):
        rows, c = screen_review_candidates([
            observation("https://jobs.ashbyhq.com/acme/other")
        ], tables(), policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(len(rows), 0)
        self.assertEqual(c["possible_prior_match"], 1)

    def test_google_navigation_urls_never_reach_review_or_specialist_queue(self):
        from scripts.specialist_handoff import public_specialist_handoff

        # Regression for the three generic Google links from a real live run.
        redirect_urls = (
            "https://www.google.com/goto",
            "https://www.google.com/url?url=https://jobs.lever.co/example/42",
            "https://www.google.com/aclk?adurl=https://jobs.lever.co/example/42",
        )
        discovery = [observation(url, source_type="discovery",
                                 source_id="google-jobs", employer=None)
                     for url in redirect_urls]
        real_role = observation("https://jobs.lever.co/new-team/new-web-role",
                                title="Web Developer", source_id="lever",
                                employer="New Team")
        review, counts = screen_review_candidates(
            discovery + [real_role], tables(), policy_from_config(CONFIG),
            today=date(2026, 11, 23), limit=5)
        expected = ["https://jobs.lever.co/new-team/new-web-role"]
        self.assertEqual(counts["unsafe_link"], 3)
        self.assertEqual([row["official_role_candidate_url"] for row in review], expected)
        self.assertEqual([row["official_role_candidate_url"] for row in
                          public_specialist_handoff(review)["queue"]], expected)

    def test_hard_mismatches_and_google_unknowns(self):
        items = [
            observation("https://jobs.ashbyhq.com/acme/closed", remote=False),
            observation("https://jobs.ashbyhq.com/acme/oldposting", published_at="2026-08-01"),
            observation("https://jobs.ashbyhq.com/acme/unknown", title="Web Developer",
                        source_type="discovery", remote=None),
        ]
        rows, c = screen_review_candidates(items, tables(), policy_from_config(CONFIG),
                                           today=date(2026, 10, 19))
        self.assertEqual(c["explicit_mismatch"], 2)
        self.assertEqual(len(rows), 1)
        self.assertIn("official_employer_and_exact_open_role", rows[0]["still_to_verify"])

    def test_off_target_search_pages_cannot_crowd_out_ats(self):
        search_rows = [
            {
                "source_id": "google-jobs",
                "source_type": "discovery",
                "canonical_url": "https://example.org/jobs/list-" + str(i),
                "url": "https://example.org/jobs/list-" + str(i),
                "title": "Thousands of unrelated Engineering Jobs",
                "employer": None,
            }
            for i in range(75)
        ]
        official = observation(
            "https://jobs.ashbyhq.com/acme/genuine",
            title="WooCommerce Developer",
            description="Build WordPress features",
        )
        rows, counts = screen_review_candidates(
            search_rows + [official], tables(), policy_from_config(CONFIG),
            today=date(2026, 10, 19), limit=5,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "WooCommerce Developer")
        self.assertEqual(counts["off_target"], 75)
        self.assertEqual(rows[0]["source_types"], ["ats"])

    def test_wordpress_brand_sales_jobs_are_not_web_developer_roles(self):
        items = [
            observation("https://job-boards.greenhouse.io/automatticcareers/jobs/5867610",
                        title="Account Executive, WordPress VIP",
                        source_type="ats"),
            observation("https://job-boards.greenhouse.io/automatticcareers/jobs/8000156",
                        title="Director of Professional Services, WordPress VIP",
                        source_type="ats"),
            observation("https://jobs.ashbyhq.com/acme/real-dev",
                        title="WordPress VIP Plugin Developer",
                        source_type="ats"),
        ]
        rows, counts = screen_review_candidates(
            items, tables(), policy_from_config(CONFIG), today=date(2026, 10, 19),
        )
        self.assertEqual(counts["off_target"], 2)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "WordPress VIP Plugin Developer")

    def test_unrelated_ats_titles_do_not_pass_on_company_boilerplate(self):
        noise = [
            observation("https://jobs.ashbyhq.com/acme/account", title="Account Manager",
                        description="We build AI automation and n8n workflows."),
            observation("https://jobs.ashbyhq.com/acme/security", title="Security Engineer",
                        description="Our team builds AI agent tools."),
            observation("https://jobs.ashbyhq.com/acme/talent", title="Talent Community",
                        description="Join our WordPress and WooCommerce company."),
        ]
        rows, counts = screen_review_candidates(
            noise, tables(), policy_from_config(CONFIG), today=date(2026, 10, 19),
        )
        self.assertEqual(rows, [])
        self.assertEqual(counts["off_target"], 3)

    def test_generic_engineering_title_can_be_flagged_from_official_ats_body(self):
        rows, _ = screen_review_candidates([
            observation("https://jobs.ashbyhq.com/acme/swe", title="Software Engineer",
                        description="Build WordPress and WooCommerce plugins.")
        ], tables(), policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["role_family_hints"], ["wordpress_ecosystem"])
        self.assertEqual(rows[0]["status"], "unverified_review_only")

    def test_source_restricted_himalayas_roles_are_not_eligible_for_nl(self):
        records = [
            {
                "source_id": "himalayas", "source_type": "discovery_api",
                "canonical_url": "https://himalayas.app/companies/velaio/jobs/wp-1",
                "url": "https://himalayas.app/companies/velaio/jobs/wp-1",
                "title": "WordPress senior developer", "employer": "VELAIO",
                "source_metadata": {"location_restriction_names": ["United States"]},
            },
            {
                "source_id": "himalayas", "source_type": "discovery_api",
                "canonical_url": "https://himalayas.app/companies/acme/jobs/wp-2",
                "url": "https://himalayas.app/companies/acme/jobs/wp-2",
                "title": "WordPress developer", "employer": "OtherCo",
                "source_metadata": {"location_restriction_names": ["European Union"]},
            },
        ]
        rows, counts = screen_review_candidates(
            records, tables(), policy_from_config(CONFIG), today=date(2026, 10, 19),
        )
        self.assertEqual(counts["source_location_restricted"], 1)
        self.assertEqual(len(rows), 1)
        self.assertIn("wp-2", rows[0]["official_role_candidate_url"])
        # Aggregator's EU hint still never verifies the employer.
        self.assertEqual(rows[0]["official_checks"]["official_role"], "unverified")

    def test_live_board_country_exclusion_and_stale_discovery_advisory(self):
        t = tables()
        t["Bronnen"].append({
            "source_id": "remotejobs-org", "status": "active",
            "source_type": "discovery_api", "priority": "medium",
        })
        records = [
            {
                "source_id": "remotejobs-org", "source_type": "discovery_api",
                "canonical_url": "https://remotejobs.org/remote-jobs/full-stack-wordpress-developer-outsourcedin",
                "title": "Full-Stack WordPress Developer", "employer": "OutsourcedIn",
                "location": "Philippines", "description": "WordPress development.",
            },
            {
                "source_id": "remotejobs-org", "source_type": "discovery_api",
                "canonical_url": "https://remotejobs.org/remote-jobs/wordpress-developer-elementor-divi-motum",
                "title": "WordPress Developer (Elementor + Divi)", "employer": "Motum",
                "location": "Remote",
                "description": "WE ARE EXCLUSIVELY CONSIDERING APPLICATIONS "
                               "FROM INDIVIDUALS CURRENTLY RESIDING IN LATAM.",
            },
            {
                "source_id": "remote-ok", "source_type": "job_board",
                "canonical_url": "https://remoteok.com/remote-jobs/remote-senior-backend-engineer-build-ai-agents-salesforge-1137114",
                "title": "Senior Backend Engineer Build AI Agents", "employer": "Salesforge",
                "location": "Remote Europe", "published_at": "2026-08-25",
            },
        ]
        candidates, counts = screen_review_candidates(
            records, t, policy_from_config(CONFIG), today=date(2026, 10, 20),
        )
        self.assertEqual(counts["source_location_restricted"], 2)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["employer"], "Salesforge")
        self.assertEqual(candidates[0]["review_alerts"],
                         ["discovery_date_older_than_policy"])
        self.assertEqual(candidates[0]["official_checks"]["official_role"],
                         "unverified")
        self.assertEqual(candidates[0]["status"], "unverified_review_only")

    def test_missing_remote_board_location_never_proves_nl_eligibility(self):
        t = tables()
        candidate = {
            "source_id": "remote-ok", "source_type": "job_board",
            "canonical_url": "https://remoteok.com/remote-jobs/wp-engineer-1234",
            "title": "WordPress Engineer", "employer": "NewCo",
            "location": "Remote", "published_at": None,
        }
        rows, counts = screen_review_candidates(
            [candidate], t, policy_from_config(CONFIG),
            today=date(2026, 10, 20),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["official_checks"]["netherlands"], "unknown")
        self.assertEqual(rows[0]["review_alerts"], [])
        self.assertEqual(counts["source_location_restricted"], 0)

    def test_retired_or_unknown_board_source_never_enters_review_queue(self):
        t = tables()
        row = {
            "source_id": "unapproved-board", "source_type": "job_board",
            "canonical_url": "https://remotejobs.org/remote-jobs/wordpress-developer",
            "title": "WordPress Developer", "employer": "NotApproved",
        }
        results, counts = screen_review_candidates(
            [row], t, policy_from_config(CONFIG), today=date(2026, 10, 20),
        )
        self.assertEqual(results, [])
        self.assertEqual(counts["unapproved_source"], 1)

    def test_v3_does_not_reject_us_only_official_ats_on_netherlands_signal(self):
        t = tables()
        config = {**CONFIG, "policy_version": "andrew-2026-12-20-v3",
                  "vacancy_policy_revision": "andrew-2026-12-20-v3",
                  "max_posting_age_days": "28", "min_monthly_salary_eur": "0",
                  "max_output_roles": "5", "target_role_families": "wordpress_ecosystem",
                  "allowed_listing_languages": "nl,en",
                  "allowed_work_locations": "REMOTE_GENERAL",
                  "vacancy_allowed_employer_regions": "rich_america_canada_europe",
                  "vacancy_income_classification_id": "world_bank_fy2027",
                  "vacancy_browser_fallback_if_under_target": "TRUE"}
        policy = policy_from_config(config)
        candidate = dict(observation(
            "https://jobs.ashbyhq.com/acme/us-only-wp", title="WordPress Developer",
            location="Remote - United States", remote=True,
            source_metadata={"provider": "ashby", "provider_job_id": "us-only-wp"},
            applicant_locations=["United States"],
        ), source_instance="ashby:acme", employer="Acme")
        rows, counts = screen_review_candidates([candidate], t, policy, today=date(2026, 12, 20))
        self.assertEqual(counts["official_region_rejected"], 0)
        self.assertEqual(counts["source_location_restricted"], 0)

    def test_official_ats_costa_rica_role_excluded(self):
        rows, counts = screen_review_candidates([
            dict(
                observation(
                    "https://job-boards.greenhouse.io/acquia/jobs/8205142",
                    title="AI Automation Manager", location="Remote - Costa Rica", remote=None,
                    source_metadata={"provider": "greenhouse", "provider_job_id": 8205142},
                ),
                source_id="greenhouse", source_instance="greenhouse:acquia",
                employer="Acquia",
            ),
        ], tables() | {
            "Bronnen": tables()["Bronnen"] + [
                {"source_id": "greenhouse", "status": "active", "source_type": "ats", "priority": "high"}
            ],
        }, policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(rows, [])
        self.assertEqual(counts["official_region_rejected"], 1)

    def test_freelancer_available_post_is_not_a_vacancy(self):
        rows, counts = screen_review_candidates([
            {
                "source_id": "google-jobs", "source_type": "discovery",
                "canonical_url": "https://community.n8n.io/t/available-n8n-ai-engineer/322775",
                "url": "https://community.n8n.io/t/available-n8n-ai-engineer/322775",
                "title": "Available n8n engineer", "employer": None,
            },
        ], tables(), policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(rows, [])
        self.assertEqual(counts["non_job_page"], 1)

    def test_google_snippet_is_not_fit_proof(self):
        rows, counts = screen_review_candidates([
            {
                "source_id": "google-jobs", "source_type": "discovery",
                "canonical_url": "https://example.org/job/strong-identity",
                "url": "https://example.org/job/strong-identity",
                "title": "Unrelated Role",
                "description": "WordPress n8n AI automation",
                "employer": None,
            }
        ], tables(), policy_from_config(CONFIG), today=date(2026, 10, 19))
        self.assertEqual(rows, [])
        self.assertEqual(counts["off_target"], 1)

    def test_official_candidate_gets_evidence_coverage_not_a_score(self):
        t = tables()
        t["CandidateEvidence"] = [{
            "evidence_id": "verified-wp",
            "claim": "Private customer project WordPress and WooCommerce",
            "source_type": "canonical_cv", "active": "TRUE", "confidence": "high",
        }]
        row = observation(
            "https://jobs.ashbyhq.com/acme/clear-wp",
            title="WooCommerce Developer",
            description="Requirements:" + chr(10) + "Experience with WordPress and WooCommerce.",
            source_instance="ashby:acme",
            source_metadata={"provider": "ashby"},
            location="Remote - European Union",
            remote=True,
        )
        rows, _counts = screen_review_candidates(
            [row], t, policy_from_config(CONFIG), today=date(2026, 10, 19),
        )
        self.assertEqual(len(rows), 1)
        review = rows[0]["technical_requirement_review"]
        self.assertEqual(review["status"], "mapped_skills_have_evidence")
        self.assertEqual(review["requirements_with_candidate_evidence"], 2)
        self.assertFalse(review["final_score_authorized"])
        self.assertNotIn("Private customer project", str(rows))

    def test_fake_same_host_different_tenant_not_official_or_matched(self):
        t = tables()
        t["CandidateEvidence"] = [{
            "evidence_id": "verified-wp", "claim": "WordPress",
            "source_type": "canonical_cv", "active": "TRUE", "confidence": "high",
        }]
        row = observation(
            "https://jobs.ashbyhq.com/acme/open",
            title="WordPress Engineer",
            source_instance="ashby:another-company",
            source_metadata={"provider": "ashby"},
            description="Requirements: Experience with WordPress.",
        )
        rows, _ = screen_review_candidates(
            [row], t, policy_from_config(CONFIG), today=date(2026, 10, 19),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["official_checks"]["official_role"], "unverified")
        self.assertEqual(
            rows[0]["technical_requirement_review"]["status"], "requirements_unverified"
        )

    def test_first_party_expired_date_and_old_original_are_excluded(self):
        p = policy_from_config(CONFIG)
        today = date(2026, 10, 19)
        page = {"status": "matching_first_party_jobposting",
                "structured": {"expired_by_valid_through": True,
                               "date_posted": "2026-10-18", "date_posted_valid": True}}
        self.assertEqual(
            _official_page_exclusion(page, p, today), "official_job_expired")
        page["structured"]["expired_by_valid_through"] = False
        page["structured"]["date_posted"] = "2026-09-29"
        self.assertEqual(
            _official_page_exclusion(page, p, today), "official_original_post_too_old")
        page["structured"]["date_posted"] = "2026-10-18"
        self.assertIsNone(_official_page_exclusion(page, p, today))

    def test_only_exact_closed_official_job_is_hard_excluded(self):
        p = policy_from_config(CONFIG)
        today = date(2026, 10, 19)
        self.assertEqual(
            _official_page_exclusion({"status": "closed_at_exact_ats_route"},
                                      p, today), "official_job_route_closed")
        self.assertIsNone(_official_page_exclusion(
            {"status": "unverified", "job_http_status": 0},
            p, today))

    def test_live_readiness_does_not_promote_html_lang_or_skill_tokens(self):
        candidate = {
            "official_checks": {
                "official_role": "confirmed_current_public_ats",
                "remote": "confirmed", "netherlands": "allowed",
            },
            "technical_requirement_review": {
                "status": "mapped_skills_have_evidence",
                "explicit_technical_requirements": 2,
            },
        }
        page = {
            "status": "matching_first_party_jobposting",
            "page_language": "en", "application_page_language": "en",
            "application_language": None, "apply_http_status": 200,
            "structured": {
                "date_posted_valid": True, "date_posted": "2026-10-18",
                "remote_signal": True, "applicant_locations": ["Netherlands"],
            },
        }
        missing = _missing_ranking_evidence(
            candidate, page, policy_from_config(CONFIG),
            date(2026, 10, 19),
        )
        self.assertNotIn("original_publication_date", missing)
        self.assertNotIn("fully_remote_from_first_party", missing)
        self.assertNotIn("netherlands_executable_from_employer", missing)
        self.assertIn("verified_application_form_at_exact_route", missing)
        page["application_form_detected"] = True
        with_form = _missing_ranking_evidence(
            candidate, page, policy_from_config(CONFIG),
            date(2026, 10, 19),
        )
        self.assertNotIn("verified_application_form_at_exact_route", with_form)
        self.assertIn("employer_authorized_application_language", missing)
        self.assertIn("verified_core_duties_and_score_anchors", missing)
        self.assertIn("employer_required_work_languages", missing)

    def test_discovery_ats_page_probe_is_bounded_cached_and_not_ranked(self):
        t = tables()
        row = observation(
            "https://jobs.ashbyhq.com/acme/new-role",
            title="WordPress Designer", source_type="discovery",
            source_id="google-jobs", apply_url="https://jobs.ashbyhq.com/acme/new-role/apply",
        )
        policy = policy_from_config(CONFIG)
        config = dict(CONFIG)
        probes = {}
        page_cache = {}
        attempted = {
            "status": "first_party_page_probed_unverified_identity",
            "attempted": True, "official_role_url": row["canonical_url"],
            "first_party_role_match": True, "applicant_locations": ["European Union"],
            "employer_verified": False, "job_http_status": 200,
            "apply_http_status": 200, "application_form_detected": True,
        }
        with patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
                   return_value=attempted) as probe:
            first = evaluate_observations(
                [row], t, config, policy, today=date(2026, 10, 19),
                assessments={}, page_cache=page_cache, probe_cache=probes,
            )
            second = evaluate_observations(
                [row], t, config, policy, today=date(2026, 10, 19),
                assessments={}, page_cache=page_cache, probe_cache=probes,
            )
        probe.assert_called_once()
        self.assertEqual(first["official_pages_checked"], 1)
        self.assertEqual(second["discovery_ats_probes"], 1)
        self.assertEqual(first["final_recommendations"], [])
        self.assertEqual(first["review_count"], 1)
        candidate = first["review_candidates"][0]
        self.assertEqual(candidate["europe_official_scope"], "europe_wide_claim")
        self.assertEqual(candidate["netherlands_official_scope"], "allowed")
        self.assertFalse(candidate["automatic_official_probe"]["employer_verified"])
        self.assertIn("independent_employer_identity_and_specialist_assessment",
                      candidate["still_to_verify"])

    def test_google_indeed_search_page_is_not_an_exact_job(self):
        row = observation(
            "https://www.indeed.com/q-wordpress-specialist-l-remote-jobs.html",
            title="Wordpress specialist jobs in Remote",
            employer=None, source_type="discovery", source_id="google-jobs",
        )
        reviews, counts = screen_review_candidates(
            [row], tables(), policy_from_config(CONFIG),
            today=date(2026, 11, 23),
        )
        self.assertEqual(reviews, [])
        self.assertEqual(counts["non_job_page"], 1)

    def test_editorial_wordpress_article_cannot_enter_vacancy_review(self):
        findings = [
            observation(
                "https://seahawkmedia.com/nl/e-commerce/e-commerce-websites-aangedreven-door-wordpress-woocommerce",
                title="Top e-commerce websites aangedreven door WordPress & WooCommerce",
                source_type="discovery", source_id="google-jobs", employer=None,
            ),
            observation(
                "https://example.org/careers/jobs/top-wordpress-developer",
                title="Top WordPress Developer", source_type="discovery",
                source_id="google-jobs", employer=None,
            ),
        ]
        rows, counts = screen_review_candidates(
            findings, tables(), policy_from_config(CONFIG),
            today=date(2026, 11, 22),
        )
        self.assertEqual(counts["non_job_page"], 1)
        self.assertEqual(len(rows), 1)
        self.assertIn("top-wordpress-developer",
                      rows[0]["official_role_candidate_url"])

    def test_discovery_official_probes_hard_stop_at_page_budget(self):
        t = tables()
        observations = [
            observation(
                "https://jobs.lever.co/new-team/job-" + str(i),
                title="WordPress Designer " + str(i),
                source_type="discovery", source_id="google-jobs",
                employer="New Team",
            )
            for i in range(12)
        ]
        with patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
                   return_value={"status": "first_party_page_probed_unverified_identity",
                                 "attempted": True, "job_http_status": 200,
                                 "first_party_role_match": False}) as probe:
            result = evaluate_observations(
                observations, t, dict(CONFIG), policy_from_config(CONFIG),
                today=date(2026, 10, 19), assessments={}, page_cache={},
            )
        self.assertEqual(probe.call_count, 10)
        self.assertEqual(result["discovery_ats_probes"], 10)
        self.assertEqual(result["official_pages_checked"], 10)
        self.assertEqual(result["review_count"], 12)
        self.assertEqual(sum(
            item["automatic_official_probe"].get("status") == "official_page_budget_reached"
            for item in result["review_candidates"]
        ), 2)
        self.assertEqual(result["final_recommendations"], [])

    def test_board_only_probes_do_not_count_as_official_ats_verification(self):
        t = tables()
        records = [
            observation(
                "https://himalayas.app/companies/acme/jobs/wordpress-designer-" + str(i),
                title="WordPress Designer " + str(i),
                employer="Acme", source_type="discovery_api",
                source_id="himalayas",
            )
            for i in range(12)
        ]
        with patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
                   return_value={"status": "board_only_unverified",
                                 "attempted": True, "board_page_checked": True,
                                 "board_http_status": 200,
                                 "job_http_status": None}) as probe:
            result = evaluate_observations(
                records, t, dict(CONFIG), policy_from_config(CONFIG),
                today=date(2026, 10, 19), assessments={}, page_cache={},
            )
        self.assertEqual(probe.call_count, 10)
        self.assertEqual(result["board_pages_checked"], 10)
        self.assertEqual(result["official_pages_checked"], 0)
        self.assertEqual(result["discovery_ats_probes"], 0)
        self.assertEqual(result["review_count"], 12)
        self.assertEqual(result["final_recommendations"], [])
        self.assertEqual(sum(
            c["automatic_official_probe"].get("status") == "official_page_budget_reached"
            for c in result["review_candidates"]
        ), 2)

    def test_unrelated_discovery_pages_remain_unverified_without_ats_requests(self):
        t = tables()
        row = observation(
            "https://himalayas.app/companies/acme/jobs/wordpress-developer",
            title="WordPress Designer", source_type="discovery_api",
            source_id="himalayas", apply_url=None, location="Remote",
        )
        with patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
                   return_value={"status": "no_approved_exact_ats_role_link",
                                 "attempted": False}) as probe:
            result = evaluate_observations(
                [row], t, dict(CONFIG), policy_from_config(CONFIG),
                today=date(2026, 10, 19), assessments={}, page_cache={},
            )
        probe.assert_called_once()
        self.assertEqual(result["official_pages_checked"], 0)
        self.assertFalse(result["final_recommendations"])
        self.assertEqual(result["review_candidates"][0]["europe_official_scope"], "unknown")

    def test_retired_google_is_not_planned_or_contacted(self):
        t = tables()
        for row in t["Bronnen"]:
            if row["source_id"] == "google-jobs":
                row["status"] = "retired"
        t["Config"].append({"key":"vacancy_google_fallback_timing",
                            "value":"retired_by_user_request_2026-12-01"})
        with patch("scripts.one_pass_vacancies.google_free_gate") as gate:
            result = run_once(t, ROOT, "check")
        gate.assert_not_called()
        self.assertEqual(result["google"], "retired_by_user")
        self.assertEqual(result["coverage"]["google_query_count"], 0)
        self.assertEqual(result["search_requests"], 0)
        for row in t["Bronnen"]:
            if row["source_id"] == "google-jobs":
                row["status"] = "active"
        with patch("scripts.one_pass_vacancies.google_free_gate") as gate:
            with self.assertRaises(RegisterPreflightError):
                run_once(t, ROOT, "page-1")
            gate.assert_not_called()

    def test_missing_key_and_quota_fallback(self):
        s = SourceSpec("google-jobs", "discovery", "serpapi_google", "worldwide",
                       options={"queries": ["WordPress remote"]})
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(google_free_gate(s, 1), "not_configured")
        with patch.dict(os.environ, {"SERPAPI_API_KEY": "test"}), patch(
            "scripts.one_pass_vacancies._get_json",
            return_value={"plan_id": "paid"}
        ):
            self.assertEqual(google_free_gate(s, 1), "not_verified_free_or_insufficient_quota")

    def test_free_source_order_follows_live_priority_and_curated_tenants(self):
        t = tables()
        t["Bronnen"] = [
            {"source_id": name, "status": "active", "source_type": kind,
             "priority": "high" if kind == "job_board" else "medium"}
            for name, kind in [
                ("greenhouse", "ats"), ("ashby", "ats"),
                ("remote-ok", "job_board"), ("we-work-remotely", "job_board"),
            ]
        ]
        config = {**CONFIG,
                  "direct_discovery_order": "ats,job_board",
                  "high_source_order": "we-work-remotely,remote-ok"}
        raw = [
            {"source_id": "greenhouse", "source_type": "ats",
             "adapter": "greenhouse", "account": "wordpress-first"},
            {"source_id": "ashby", "source_type": "ats",
             "adapter": "ashby", "account": "alphabetically-first"},
            {"source_id": "remote-ok", "source_type": "job_board",
             "adapter": "remoteok", "account": "global"},
            {"source_id": "we-work-remotely", "source_type": "job_board",
             "adapter": "weworkremotely", "account": "programming"},
        ]
        selected = select_free_specs(raw, t, config, limit=4)
        self.assertEqual(
            [s.instance_id for s in selected],
            ["greenhouse:wordpress-first", "ashby:alphabetically-first",
             "we-work-remotely:programming", "remote-ok:global"],
        )

    def test_free_source_order_cannot_override_register_status(self):
        t = tables()
        t["Bronnen"] = [
            {"source_id": "ashby", "status": "retired", "source_type": "ats",
             "priority": "high"},
            {"source_id": "greenhouse", "status": "active", "source_type": "ats",
             "priority": "medium"},
        ]
        raw = [
            {"source_id": "ashby", "source_type": "ats",
             "adapter": "ashby", "account": "retired"},
            {"source_id": "greenhouse", "source_type": "ats",
             "adapter": "greenhouse", "account": "active"},
        ]
        selected = select_free_specs(raw, t, CONFIG, limit=2)
        self.assertEqual([s.instance_id for s in selected], ["greenhouse:active"])

    def test_existing_ats_and_feeds_preserved(self):
        specs = json.loads((ROOT / "ingestion/source-specs.deploy.json").read_text())
        selected = select_free_specs(specs, tables(), CONFIG, limit=6)
        self.assertTrue(any(s.source_type == "ats" for s in selected))
        self.assertTrue(any(s.source_type in {"discovery_api", "job_board"} for s in selected))
        self.assertTrue(all(s.adapter != "serpapi_google" for s in selected))

    def test_direct_discovery_after_google_retirement_has_no_final_claims(self):
        t = current_tables()
        class FakeRunner:
            def __init__(self, path): pass
            def close(self): pass
            def run_source(self, source):
                return SourceRunResult(source_instance=source.instance_id,
                    success=True, fetched=1, normalized=1,
                    observations=[observation("https://jobs.ashbyhq.com/acme/unique",
                                              title="AI Automation Engineer")])
        with patch("scripts.one_pass_vacancies.google_free_gate") as gate, \
             patch("scripts.one_pass_vacancies.IngestionRunner", FakeRunner), \
             patch("vacature_ingestion.official_page._fetch_html", return_value=(0, None)) as fetch:
            result = run_once(t, ROOT, "page-1", today=date(2026, 10, 19),
                              max_free_sources=3)
        gate.assert_not_called()
        fetch.assert_called_once_with("https://jobs.ashbyhq.com/acme/unique")
        self.assertEqual(result["google"], "retired_by_user")
        self.assertGreater(result["fallback_sources_successful"], 0)
        self.assertEqual(result["final_recommendations"], [])
        self.assertEqual(result["review_count"], 1)

    def test_all_providers_fail_without_empty_success_claim(self):
        class FailedRunner:
            def __init__(self, path): pass
            def close(self): pass
            def run_source(self, source):
                return SourceRunResult(source_instance=source.instance_id,
                                       success=False, fetched=0, normalized=0)
        with patch("scripts.one_pass_vacancies.google_free_gate", return_value="not_configured"), \
             patch("scripts.one_pass_vacancies.IngestionRunner", FailedRunner):
            with self.assertRaises(RuntimeError):
                run_once(current_tables(), ROOT, "page-1", max_free_sources=3)

    def test_rotating_deploy_instances_reaches_sources_after_twenty(self):
        specs = [s for s in json.loads((ROOT / "ingestion/source-specs.deploy.json").read_text())
                 if s.get("adapter") != "publicfeeds"
                 and not s.get("options", {}).get("release_candidate")]
        t = tables()
        from vacature_ingestion.registry_filter import required_registry_ids
        # ATS tenants are separately gated by employer-specific Register IDs.
        unique = set().union(*(required_registry_ids(spec) for spec in specs))
        t["Bronnen"] = [
            {"source_id": sid, "status": "active", "source_type": "ats",
             "priority": "medium"} for sid in sorted(unique)
        ]
        self.assertGreater(len(specs), 20)
        rounds = (len(specs) + 19) // 20
        plans = [plan_free_source_batches(
            specs, t, CONFIG, max_sources=20, round_index=i)
            for i in range(rounds)]
        windows = [{spec.instance_id for batch in plan for spec in batch}
                   for plan in plans]
        self.assertTrue(all(len(window) == 20 for window in windows))
        self.assertNotEqual(windows[0], windows[1])
        self.assertEqual(len(set().union(*windows)), len(specs))
        self.assertTrue(all(len(batch) <= 8 for plan in plans for batch in plan))
        exhaustive = plan_free_source_batches(
            specs, t, CONFIG, max_sources=20, exhaustive=True)
        self.assertEqual(set().union(*windows),
                         {spec.instance_id for batch in exhaustive for spec in batch})
        self.assertEqual(sum(map(len, exhaustive)), len(specs))
        self.assertTrue(all(len(batch) <= 8 for batch in exhaustive))

    def test_stale_config_cannot_reenable_retired_source(self):
        for sid in ("google-jobs", "serpapi", "searxng"):
            with self.subTest(source_id=sid):
                t = current_tables()
                if sid == "google-jobs":
                    next(r for r in t["Bronnen"] if r["source_id"] == sid)["status"] = "active"
                else:
                    t["Bronnen"].append({"source_id":sid,"source_type":"discovery",
                                        "status":"active","priority":"high"})
                # No retirement timing key: even a stale Config cannot activate a retired source.
                with patch("scripts.one_pass_vacancies.google_free_gate") as gate, \
                     patch("scripts.one_pass_vacancies.IngestionRunner") as runner:
                    with self.assertRaises(RegisterPreflightError):
                        run_once(t, ROOT, "page-1")
                    gate.assert_not_called()
                    runner.assert_not_called()

    def test_legacy_query_argument_does_not_read_optional_manifest_or_call_gate(self):
        t = current_tables()
        with patch("scripts.one_pass_vacancies.google_free_gate") as gate, \
             patch("scripts.one_pass_vacancies.IngestionRunner") as runner:
            result = run_once(t, ROOT, "check", google_queries_per_run=20)
        gate.assert_not_called()
        runner.assert_not_called()
        self.assertEqual(result["coverage"]["google_query_count"], 0)

    def test_manual_script_entrypoint_imports_without_network(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/one_pass_vacancies.py"), "--help"],
            cwd=ROOT, capture_output=True, text=True, timeout=10, check=False)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
        self.assertIn("retired", result.stdout)
        self.assertNotIn("--discovery-round", result.stdout)
        self.assertNotIn("--google-queries-per-run", result.stdout)

    def test_check_never_fetches_vacancies(self):
        with patch("scripts.one_pass_vacancies.google_free_gate", return_value="ready"), \
             patch("scripts.one_pass_vacancies.IngestionRunner") as runner:
            result = run_once(current_tables(), ROOT, "check")
        runner.assert_not_called()
        self.assertEqual(result["search_requests"], 0)
        self.assertTrue(result["coverage"]["sources"])
        self.assertEqual(result["coverage"]["execution_counts"].get(
            "direct_attempt_succeeded", 0), 0)

if __name__ == "__main__":
    unittest.main()
