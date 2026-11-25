import copy
import unittest
from threading import Event, Timer
from time import monotonic
from unittest.mock import patch

from scripts.one_pass_vacancies import evaluate_observations, validate_assessment
from test_verified_ranking_flow import TODAY, URL, fixture
from vacature_engine.simple import policy_from_config
from vacature_ingestion.final_review import assessment_context


def measure(*, batched: bool, hold: float, release_on_verify: bool = False):
    tables, fast, page, review = fixture()
    tables["Config"] += [
        {"key": "vacancy_search_mode", "value": "exhaustive_all_active_sources"},
        {"key": "vacancy_exhaustive_official_page_budget", "value": "6"},
    ]
    config = {r["key"]: r["value"] for r in tables["Config"]}
    review.update(assessment_context(fast, page, config, tables["CandidateEvidence"]))
    rows = [fast]
    for i in range(5):
        url = f"https://jobs.ashbyhq.com/fixtureco/role-00{i}"
        rows.append({**fast, "canonical_url": url, "url": url, "apply_url": url + "/apply",
                     "source_job_id": f"role-00{i}", "title": f"WordPress Developer {i}",
                     "employer": f"Fixture Business {i}"})
    events = {}
    fast_checked = Event()
    slow_started = Event()
    release_slow = Event()

    def fetch(row, **_):
        url = row["canonical_url"]
        if url.endswith("role-000"):
            slow_started.set()
            release_slow.wait(timeout=3)
            events["slow_done"] = monotonic() - start
            return {"status": "closed_at_exact_ats_route",
                    "page_language": None, "application_language": None}
        if url == URL:
            if not slow_started.wait(timeout=3):
                raise AssertionError("held fixture did not start")
            events["fast_done"] = monotonic() - start
        return copy.deepcopy(page)

    def validate(row, *args, **kwargs):
        result = validate_assessment(row, *args, **kwargs)
        if row["canonical_url"] == URL and result["status"] == "verified":
            events["first_verified"] = monotonic() - start
            fast_checked.set()
            if release_on_verify:
                release_slow.set()
        return result

    start = monotonic()
    with patch("scripts.one_pass_vacancies.fetch_official_page_evidence", side_effect=fetch) as checks, \
            patch("scripts.one_pass_vacancies.validate_assessment", side_effect=validate):
        timer = Timer(hold, release_slow.set)
        timer.start()
        try:
            result = evaluate_observations(
                rows, tables, config, policy_from_config(config), today=TODAY,
                assessments={URL: review}, page_cache={}, review_cursor="start",
                review_batch_size=6 if batched else None,
            )
        finally:
            timer.cancel()
            timer.join()
        events["report_ready"] = monotonic() - start
        events["requests"] = checks.call_count
    if not fast_checked.is_set():
        raise AssertionError("fixture never passed the actual verification gates")
    return result, events


class BatchedVerificationLatencyTests(unittest.TestCase):
    def test_isolates_hold_and_preserves_checks_and_report(self):
        baseline, old = measure(batched=False, hold=0.2)
        batched, new = measure(batched=True, hold=2.0, release_on_verify=True)
        self.assertLess(old["fast_done"], old["slow_done"])
        self.assertLessEqual(old["slow_done"], old["first_verified"])
        self.assertLess(new["first_verified"], new["slow_done"])
        self.assertEqual(old["requests"], 6)
        self.assertEqual(new["requests"], 6)
        self.assertEqual(batched["verified_results_ranked"], 1)
        self.assertEqual(batched["review_window"].pop("batch_sizes"), [6])
        self.assertEqual(baseline, batched)
