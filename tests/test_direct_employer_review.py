"""Synthetic same-session direct-employer evidence and ranking tests.

The HTML and candidate claims below are invented. No network, real vacancy,
application submission or private profile is involved.
"""
import copy
import json
import unittest
from datetime import timedelta
from unittest.mock import patch

from scripts.one_pass_vacancies import evaluate_observations
from vacature_engine.simple import policy_from_config
from vacature_ingestion.final_review import assessment_context
from vacature_ingestion.official_page import direct_employer_page, verified_direct_page, extract_ats_page_signals
from vacature_ingestion.requirement_match import compare_requirements
from test_high_income_search_policy import strict_fixture
from test_verified_ranking_flow import TODAY

BASE = "https://fixtureco.example.org/careers"
SOURCE = {"source_id": "company-fixtureco", "source_name": "FixtureCo",
          "source_type": "employer_direct", "status": "active",
          "base_url": BASE, "access_mode": "official_careers", "priority": "1"}


def direct_fixture(index=1, *, form_action="", listing_url=None, salary=60000,
                   days=1, extra_text="", source=None, without_schema=False,
                   replace_text=None, markup_override=None):
    t, row, page, a = strict_fixture()
    source = dict(SOURCE if source is None else source)
    t["Bronnen"].append(source)
    url = BASE + f"/wordpress-developer-{index}"
    title = f"WordPress Developer {index}"
    posted = (TODAY - timedelta(days=days)).isoformat()
    old_salary_quote = a["search_policy_evidence"]["salary_quote"]
    salary_quote = f"Guaranteed actual contract base pay CAD {salary} per year."
    visible = page["visible_text"].replace("WordPress Developer", title, 1)
    visible = visible.replace(old_salary_quote, salary_quote).replace("2026-10-19", posted)
    schema = {"@type": "JobPosting", "title": title,
              "hiringOrganization": {"name": "FixtureCo"},
              "datePosted": posted, "jobLocationType": "TELECOMMUTE",
              "applicantLocationRequirements": {"name": "Netherlands"},
              "baseSalary": {"currency": "CAD", "value": {"@type": "QuantitativeValue",
                             "minValue": salary, "maxValue": 80000, "unitText": "YEAR"}}}
    if replace_text:
        visible = visible.replace(*replace_text)
    script = "" if without_schema else (
        "<script type='application/ld+json'>" + json.dumps(schema) + "</script>")
    if markup_override is not None:
        script = markup_override
    html = ("<html lang='en'>" + script + "<body><h1>" + title
            + "</h1><p>Employer: FixtureCo.</p><p>" + visible + "</p><p>" + extra_text
            + "</p><form method='post' action='" + form_action
            + "'><input type='email'><input type='file' name='resume'>"
              "<button>Apply</button></form></body></html>")
    listing = "<html><body><a href='" + (listing_url or url) + "'>" + title + "</a></body></html>"
    row.update(title=title, url=url, canonical_url=url, apply_url=url,
               source_id=source["source_id"], source_type="employer_direct",
               source_instance=None, source_metadata={}, source_job_id=str(index),
               published_at=posted)
    result = direct_employer_page(row, source, role_html=html,
                                  careers_html=listing, today=TODAY)
    a["canonical_url"] = url
    a["employer_verification"].update(employer_url=BASE, official_role_url=url,
                                      ownership_evidence="Synthetic registered careers link.")
    a["facts"]["original_publication"] = {"value": posted,
                                           "quote": f"Originally posted on {posted}."}
    proof = a["search_policy_evidence"]
    proof.update(geography_evidence_urls=[BASE, url], salary_quote=salary_quote)
    proof["salary_evidence"].update(source_url=url, lower_bound_amount=salary)
    config = {r["key"]: r["value"] for r in t["Config"]}
    if result is not None:
        a.update(assessment_context(row, result, config, t["CandidateEvidence"]))
    return t, row, result, a


def run(t, rows, pages, assessments):
    cfg = {r["key"]: r["value"] for r in t["Config"]}
    with patch("scripts.one_pass_vacancies.fetch_official_page_evidence",
               side_effect=AssertionError("Unexpected fetch")), patch(
                   "scripts.one_pass_vacancies.probe_discovery_official_ats_link",
                   return_value={"attempted": False}):
        return evaluate_observations(rows, t, cfg, policy_from_config(cfg), today=TODAY,
                                     assessments=assessments, page_cache=pages)


class DirectEmployerReviewTests(unittest.TestCase):
    def test_official_dash_variants_preserve_old_date_and_restricted_location(self):
        # Synthetic reproduction of a real H1/JSON-LD punctuation mismatch.
        title = "QA \u2013 WordPress Plugin Tester"
        schema = {"@type": "JobPosting", "title": "QA - WordPress Plugin Tester",
                  "hiringOrganization": {"name": "FixtureCo"},
                  "datePosted": "2023-03-17", "jobLocationType": "TELECOMMUTE",
                  "applicantLocationRequirements": {"name": "USA"}}
        html = ("<html lang='en'><script type='application/ld+json'>" +
                json.dumps(schema) + "</script><h1>" + title + "</h1></html>")
        page = extract_ats_page_signals(html, title=title, employer="FixtureCo", today=TODAY)
        self.assertEqual(page["status"], "matching_first_party_jobposting")
        self.assertEqual(page["structured"]["date_posted"], "2023-03-17")
        self.assertEqual(page["structured"]["applicant_locations"], ["USA"])
        from scripts.one_pass_vacancies import _official_page_exclusion
        t, _, _, _ = strict_fixture()
        cfg = {r["key"]: r["value"] for r in t["Config"]}
        self.assertEqual(_official_page_exclusion(page, policy_from_config(cfg), TODAY),
                         "official_original_post_too_old")
        for different in ("QA \u2013 WordPress Plugin Developer", "QA \u2013 WordPress",
                          "QA \u2013 WordPress Plugin Tester II"):
            with self.subTest(different=different):
                self.assertIsNone(extract_ats_page_signals(
                    html, title=different, employer="FixtureCo", today=TODAY)["structured"])

    def test_positive_direct_role_uses_existing_ranker(self):
        t, row, page, a = direct_fixture()
        self.assertIsNotNone(page)
        self.assertTrue(page["application_form_detected"])
        self.assertTrue(verified_direct_page(row, page, source_rows=t["Bronnen"], today=TODAY))
        self.assertNotEqual(compare_requirements(row, t["CandidateEvidence"], direct_page=page)
                            ["status"], "requirements_unverified")
        result = run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
        self.assertEqual(len(result["final_recommendations"]), 1, result["review_candidates"])
        self.assertEqual(result["final_recommendations"][0]["salary_floor_monthly_eur"], 3250)
        self.assertEqual(result["final_recommendations"][0]["canonical_url"], row["canonical_url"])

    def test_live_config_accepts_strong_fit_salary_exception_and_28_day_window(self):
        t, row, page, assessment = direct_fixture(salary=49999, days=15)
        result = run(t, [row], {row["canonical_url"]: page},
                     {row["canonical_url"]: assessment})
        self.assertEqual(len(result["final_recommendations"]), 1,
                         result["review_candidates"])
        self.assertAlmostEqual(
            result["final_recommendations"][0]["salary_floor_monthly_eur"],
            49999 * 0.65 / 12,
        )

    def test_only_real_private_page_object_and_current_source_can_rank(self):
        for kind in ("plain_mapping", "retired", "changed_source", "duplicate_source", "stale_page"):
            with self.subTest(kind=kind):
                t, row, page, a = direct_fixture()
                if kind == "plain_mapping":
                    page = dict(page)
                elif kind == "retired":
                    t["Bronnen"][-1]["status"] = "retired"
                elif kind == "changed_source":
                    t["Bronnen"][-1]["base_url"] = "https://other.example.org/careers"
                elif kind == "duplicate_source":
                    t["Bronnen"].append(dict(t["Bronnen"][-1]))
                else:
                    page["direct_checked_on"] = (TODAY - timedelta(days=1)).isoformat()
                result = run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
                self.assertEqual(result["final_recommendations"], [])

    def test_missing_listing_link_and_wrong_employer_do_not_build_proof(self):
        self.assertIsNone(direct_fixture(listing_url=BASE + "/different-role")[2])
        self.assertIsNone(direct_fixture(source={**SOURCE, "source_name": "Other"})[2])

    def test_wrong_form_and_hard_gates_still_fail(self):
        for kwargs in (
            {"form_action": "https://other.example.org/submit"},
            {"form_action": BASE + "/different-role/apply"},
            {"extra_text": "<base href='https://other.example.org/'>"},
            {"extra_text": "<button formaction='https://other.example.org/submit'>Other</button>"},
            {"extra_text": "<input form='other' name='email'>"},
            {"salary": 46000},
            {"days": 29},
            {"extra_text": "Candidates must be based in Germany."},
            {"extra_text": "No applicants from the Netherlands."},
        ):
            with self.subTest(kwargs=kwargs):
                t, row, page, a = direct_fixture(**kwargs)
                self.assertIsNotNone(page)
                result = run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
                self.assertEqual(result["final_recommendations"], [])

    def test_required_claim_cannot_be_invented_from_feed_text(self):
        t, row, page, a = direct_fixture()
        row["description"] += " Invented requirement not on the official page."
        a["requirements"][0]["quote"] = "Invented requirement not on the official page."
        cfg = {r["key"]: r["value"] for r in t["Config"]}
        a.update(assessment_context(row, page, cfg, t["CandidateEvidence"]))
        self.assertEqual(run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
                         ["final_recommendations"], [])

    def test_unknown_mandatory_candidate_requirement_remains_pending(self):
        t, row, page, a = direct_fixture()
        a["requirements"][0].update(outcome="unknown", candidate_evidence=[])
        self.assertEqual(run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
                         ["final_recommendations"], [])

    def test_visible_only_positive_uses_same_ranker_and_keeps_schema_absent(self):
        t, row, page, a = direct_fixture(without_schema=True)
        self.assertIsNotNone(page)
        self.assertIsNone(page["structured"])
        self.assertEqual(page["status"], "matching_first_party_visible_role")
        self.assertTrue(page["application_form_detected"])
        self.assertTrue(verified_direct_page(row, page, source_rows=t["Bronnen"], today=TODAY))
        result = run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
        self.assertEqual(len(result["final_recommendations"]), 1, result["review_candidates"])
        self.assertEqual(result["final_recommendations"][0]["salary_floor_monthly_eur"], 3250)

    def test_visible_only_incomplete_or_conflicting_evidence_stays_out(self):
        for kwargs in (
            {"replace_text": ("Originally posted on 2026-10-19.", "Updated on 2026-10-19.")},
            {"replace_text": ("Fully remote role.", "Remote-friendly role.")},
            {"replace_text": ("Work from the Netherlands.", "Work from Europe.")},
            {"replace_text": ("Guaranteed actual contract base pay CAD 60000 per year.",
                              "Competitive salary.")},
            {"replace_text": ("Guaranteed actual contract base pay CAD 60000 per year.",
                              "Estimated compensation CAD 60000 per year.")},
            {"extra_text": "Originally posted on 2026-09-01."},
            {"extra_text": "Originally posted on September 1, 2026."},
            {"extra_text": "Salary CAD 20000 per year."},
            {"extra_text": "Applications are closed."},
            {"extra_text": "Application deadline: 2026-10-01."},
            {"extra_text": "Application deadline: next Friday."},
            {"extra_text": "Application deadline: 2026-11-01. Apply by October 1."},
            {"extra_text": "Hybrid work is required."},
            {"extra_text": "Candidates must be based in Germany."},
            {"extra_text": "No applicants from the Netherlands."},
            {"days": 29},
            {"days": -1},
            {"salary": 46000},
            {"form_action": "https://other.example.org/submit"},
            {"replace_text": ("Originally posted on 2026-10-19.",
                              "<span hidden>Originally posted on 2026-10-19.</span>")},
        ):
            with self.subTest(kwargs=kwargs):
                t, row, page, a = direct_fixture(without_schema=True, **kwargs)
                self.assertIsNotNone(page)
                self.assertEqual(run(t, [row], {row["canonical_url"]: page},
                                     {row["canonical_url"]: a})["final_recommendations"], [])

    def test_visible_fallback_cannot_ignore_invalid_or_other_jobposting(self):
        for script in (
            "<script type='application/ld+json'>{broken</script>",
            "<script type='application/ld+json'>"
            '{"@type":"JobPosting","title":"Other role","hiringOrganization":{"name":"FixtureCo"}}'
            "</script>",
            "<div itemtype='https://schema.org/JobPosting'></div>",
            "<script type='application/ld+json'>"
            r'{"@type":"Job\u0050osting","title":"Other role"}'
            "</script>",
        ):
            with self.subTest(script=script):
                self.assertIsNone(direct_fixture(without_schema=True, markup_override=script)[2])

    def test_visible_contract_amount_cannot_be_increased_by_specialist_input(self):
        t, row, page, a = direct_fixture(without_schema=True)
        a["search_policy_evidence"]["salary_evidence"]["lower_bound_amount"] = 80000
        self.assertEqual(run(t, [row], {row["canonical_url"]: page}, {row["canonical_url"]: a})
                         ["final_recommendations"], [])

    def test_visible_hourly_salary_requires_exact_guaranteed_hours(self):
        for hours in (20, None, 40):
            with self.subTest(hours=hours):
                quote = "Guaranteed actual contract base pay CAD 60 per hour."
                hours_quote = "Guaranteed hours per week: 20."
                t, row, page, a = direct_fixture(
                    without_schema=True,
                    replace_text=("Guaranteed actual contract base pay CAD 60000 per year.", quote),
                    extra_text=hours_quote,
                )
                proof = a["search_policy_evidence"]
                proof.update(salary_quote=quote, guaranteed_hours_quote=hours_quote)
                pay = proof["salary_evidence"]
                pay.update(lower_bound_amount=60, period="hour")
                if hours is not None:
                    pay["guaranteed_hours_per_week"] = hours
                ranked = run(t, [row], {row["canonical_url"]: page},
                             {row["canonical_url"]: a})["final_recommendations"]
                if hours == 20:
                    self.assertEqual(len(ranked), 1)
                    self.assertAlmostEqual(ranked[0]["salary_floor_monthly_eur"], 3380)
                else:
                    self.assertEqual(ranked, [])

    def test_visible_only_top_five_without_duplicate_or_schema(self):
        t, _, _, _ = direct_fixture(without_schema=True)
        rows, pages, assessments = [], {}, {}
        for i in range(1, 7):
            _, row, page, a = direct_fixture(i, days=i, without_schema=True)
            rows.append(row)
            pages[row["canonical_url"]] = page
            assessments[row["canonical_url"]] = a
        result = run(t, rows + [copy.deepcopy(rows[0])], pages, assessments)
        ranked = result["final_recommendations"]
        self.assertEqual(len(ranked), 5, result["review_candidates"])
        self.assertEqual({r["canonical_url"] for r in ranked},
                         {r["canonical_url"] for r in rows[:5]})

    def test_visible_only_plain_mapping_cannot_rank(self):
        t, row, page, a = direct_fixture(without_schema=True)
        self.assertEqual(run(t, [row], {row["canonical_url"]: dict(page)},
                             {row["canonical_url"]: a})["final_recommendations"], [])

    def test_rank_top_five_from_six_distinct_complete_direct_roles(self):
        t, _, _, _ = direct_fixture()
        rows, pages, assessments = [], {}, {}
        for i in range(1, 7):
            _, row, page, a = direct_fixture(i, days=i)
            rows.append(row)
            pages[row["canonical_url"]] = page
            assessments[row["canonical_url"]] = a
        # Add a duplicate observation; it must not create a second rank entry.
        rows.append(copy.deepcopy(rows[0]))
        result = run(t, rows, pages, assessments)
        self.assertEqual(len(result["final_recommendations"]), 5, result["review_candidates"])
        actual = [r["canonical_url"] for r in result["final_recommendations"]]
        self.assertEqual(len(set(actual)), 5)
        self.assertEqual(set(actual), {r["canonical_url"] for r in rows[:5]})


if __name__ == "__main__":
    unittest.main()
