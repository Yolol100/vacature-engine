"""Two-stage orchestration with synthetic official data and no network."""
import copy
import unittest
from contextlib import ExitStack
from datetime import timedelta
from unittest.mock import patch

from scripts.one_pass_vacancies import (
    RegisterPreflightError, discover_local_role, finalize_local_role, run_once,
)
from test_verified_ranking_flow import ROOT, TODAY, URL, fixture
from vacature_ingestion.models import SourceSpec
from vacature_ingestion.runner import SourceRunResult


PREFIX = "scripts.one_pass_vacancies."


class LocalRoleFinalizationTests(unittest.TestCase):
    def setUp(self):
        tables, row, self.page, self.assessment = fixture()
        self.tables = tables
        self.fresh = copy.deepcopy(tables)
        self.detail = copy.deepcopy(self.page)
        self.catalogue_calls = []
        spec = SourceSpec.from_dict({
            "source_id": "ashby", "account": "fixtureco", "source_type": "ats",
            "adapter": "ashby", "max_jobs": 10,
        })

        class Runner:
            def __init__(inner, _): pass
            def close(inner): pass
            def run_source(inner, source):
                self.catalogue_calls.append(source.instance_id)
                return SourceRunResult(source.instance_id, True, 1, 1, observations=[row])

        stack = self.enterContext(ExitStack())
        for name, kwargs in (
            ("IngestionRunner", {"new": Runner}),
            ("plan_free_source_batches", {"return_value": [[spec]]}),
            ("google_free_gate", {"return_value": "disabled"}),
            ("fetch_official_page_evidence", {"side_effect": lambda *_, **__: self.detail}),
            ("load_register", {"side_effect": lambda **_: self.fresh}),
        ):
            setattr(self, "mock_" + name, stack.enter_context(patch(PREFIX + name, **kwargs)))

    def discover(self):
        report, role = discover_local_role(self.tables, ROOT, "page-1", URL, today=TODAY)
        self.assertIsNotNone(role)
        self.assertEqual([], report["final_recommendations"])
        self.assertEqual(self.catalogue_calls, ["ashby:fixtureco"])
        self.assertEqual(1, self.mock_fetch_official_page_evidence.call_count)
        return role

    def test_equal_ranking_with_no_second_catalogue(self):
        role = self.discover()
        comparison = run_once(self.tables, ROOT, "page-1", today=TODAY,
                              verified_assessments=[self.assessment])
        self.assertEqual(self.catalogue_calls, ["ashby:fixtureco"] * 2)
        self.mock_plan_free_source_batches.reset_mock()
        result = finalize_local_role(role, self.assessment, today=TODAY)
        self.mock_load_register.assert_called_once_with(include_candidate_evidence=True)
        self.mock_plan_free_source_batches.assert_not_called()
        self.assertEqual(2, len(self.catalogue_calls))
        self.assertEqual(3, self.mock_fetch_official_page_evidence.call_count)
        self.assertEqual(1, result["official_pages_checked"])
        self.assertEqual(1, result["verified_results_ranked"])
        self.assertEqual(result["final_recommendations"], comparison["final_recommendations"])

    def test_same_url_changed_salary_invalidates_prior_assessment(self):
        role = self.discover()
        self.detail["structured"]["base_salary_value"] = 3200
        result = finalize_local_role(role, self.assessment, today=TODAY)
        self.assertEqual([], result["final_recommendations"])
        self.assertTrue(result["review_candidates"][0]["still_to_verify"])
        self.assertEqual(1, len(self.catalogue_calls))

    def test_temporary_detail_failure_cannot_reuse_old_verified_page(self):
        role = self.discover()
        self.detail = {"status": "unverified", "job_http_status": 0,
                       "page_language": None, "application_language": None}
        result = finalize_local_role(role, self.assessment, today=TODAY)
        self.assertEqual([], result["final_recommendations"])
        self.assertEqual(1, len(result["review_candidates"]))
        self.assertEqual(0, result["official_exclusion_counts"]["official_job_route_closed"])
        self.assertEqual(1, len(self.catalogue_calls))

    def test_fresh_history_suppresses_new_application_before_detail_fetch(self):
        role = self.discover()
        self.fresh["Vacatures"].append({"vacancy_id": "new", "status": "submitted",
                                       "canonical_url": URL, "title": "WordPress Developer",
                                       "employer": "FixtureCo"})
        self.fresh["Applications"].append({"vacancy_id": "new", "status": "submitted",
                                           "application_url": URL})
        result = finalize_local_role(role, self.assessment, today=TODAY)
        self.assertEqual(1, result["preflight_counts"]["previously_registered"])
        self.assertEqual([], result["final_recommendations"])
        self.assertEqual(1, self.mock_fetch_official_page_evidence.call_count)

    def test_rejects_inactive_source_and_stale_or_unbound_review_before_fetch(self):
        role = self.discover()
        with self.assertRaises(ValueError):
            finalize_local_role(role, self.assessment, today=TODAY + timedelta(days=1))
        with self.assertRaises(ValueError):
            finalize_local_role(role, {**self.assessment, "canonical_url": URL + "-different"},
                                today=TODAY)
        next(r for r in self.fresh["Bronnen"] if r["source_id"] == "ashby")["status"] = "inactive"
        with self.assertRaises(RegisterPreflightError):
            finalize_local_role(role, self.assessment, today=TODAY)
        self.assertEqual(1, self.mock_fetch_official_page_evidence.call_count)

    def test_fresh_policy_and_candidate_evidence_cannot_be_replaced_by_old_context(self):
        role = self.discover()
        next(r for r in self.fresh["Config"] if r["key"] == "min_output_score")["value"] = "90"
        result = finalize_local_role(role, self.assessment, today=TODAY)
        self.assertEqual([], result["final_recommendations"])
        self.assertEqual(1, len(result["review_candidates"]))
        self.fresh = copy.deepcopy(self.tables)
        self.fresh["CandidateEvidence"][0]["active"] = "FALSE"
        result = finalize_local_role(role, self.assessment, today=TODAY)
        self.assertEqual([], result["final_recommendations"])
        self.assertEqual(1, len(self.catalogue_calls))
