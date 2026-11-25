import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from scripts.one_pass_vacancies import evaluate_observations, plan_free_source_batches, run_once
from test_one_pass_vacancies import ROOT, tables, observation
from test_verified_ranking_flow import fixture
from vacature_engine.simple import policy_from_config


class WideBoardBudgetRegressions(unittest.TestCase):
    def test_run_once_reaches_gitlab_role_251_in_exhaustive_mode(self):
        raw = json.loads((ROOT / "ingestion/source-specs.deploy.json").read_text())
        spec, = (x for x in raw if x["adapter"] == "greenhouse" and x["account"] == "gitlab")
        fixture_jobs = [
            {"id": n, "internal_job_id": n,
             "title": "WordPress Developer" if n == 251 else f"Finance analyst {n}",
             "absolute_url": f"https://boards.greenhouse.io/gitlab/jobs/{n}",
             "first_published": "2026-11-24T00:00:00Z"}
            for n in range(1, 253)
        ]
        tab = tables()
        tab["Bronnen"] = [
            {"source_id": sid, "status": "active", "priority": "high", "source_type": "ats",
             "base_url": "https://job-boards.greenhouse.io/gitlab"}
            for sid in ("greenhouse", "company-gitlab")
        ]
        tab["Config"] += [
            {"key": "vacancy_search_mode", "value": "exhaustive_all_active_sources"},
            {"key": "vacancy_search_stop_when_target_verified", "value": "FALSE"},
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ingestion").mkdir()
            (root / "ingestion/source-specs.deploy.json").write_text(json.dumps([spec]))
            (root / "ingestion/source-specs.google-optional.json").write_text("[]")
            with patch("vacature_ingestion.http.HttpClient.get_json",
                       return_value={"jobs": fixture_jobs, "meta": {"total": 252}}) as http,                  patch("scripts.one_pass_vacancies.scan_unadapted_public_job_links", return_value=([], [])),                  patch("scripts.one_pass_vacancies.evaluate_observations",
                       return_value={"review_candidates": [], "final_recommendations": []}) as evaluate:
                report = run_once(tab, root, "page-1", today=date(2026, 11, 25))
        http.assert_called_once()
        rows = evaluate.call_args.args[0]
        self.assertEqual(len(rows), 252)
        self.assertTrue(any(x["source_job_id"] == "gitlab:251" for x in rows))
        self.assertTrue(report["source_attempts"][0]["complete_snapshot"])

    def test_fallback_then_direct_checks_respect_one_shared_budget(self):
        t, row, page, _ = fixture()
        t["Config"] += [
            {"key": "vacancy_search_mode", "value": "exhaustive_all_active_sources"},
            {"key": "vacancy_exhaustive_official_page_budget", "value": "2"},
            {"key": "direct_discovery_order", "value": "employer_direct,ats"},
        ]
        t["Bronnen"].append(
            {"source_id": "company-probe", "status": "active", "priority": "high",
             "source_type": "employer_direct", "base_url": "https://example.org/careers"}
        )
        findings = [
            observation(f"https://example.org/careers/jobs/wordpress-{i}",
                        title=title, employer=employer,
                        source_type="employer_direct", source_id="company-probe")
            for i, (title, employer) in enumerate((("WooCommerce Designer", "Baker Studio"),
                                                  ("WordPress Frontend Engineer", "Owl Design")))
        ]
        cfg = {x["key"]: x["value"] for x in t["Config"]}
        with patch("scripts.one_pass_vacancies.probe_discovery_official_ats_link",
                   return_value={"status": "unverified", "attempted": True,
                                 "job_http_status": 200}) as probe,              patch("scripts.one_pass_vacancies.fetch_official_page_evidence",
                   return_value=page) as fetch:
            cache, probes = {}, {}
            first = evaluate_observations(
                findings, t, cfg, policy_from_config(cfg),
                today=date(2026, 10, 20), assessments={}, page_cache=cache, probe_cache=probes,
            )
            result = evaluate_observations(
                findings + [row], t, cfg, policy_from_config(cfg),
                today=date(2026, 10, 20), assessments={}, page_cache=cache, probe_cache=probes,
            )
        self.assertEqual(first["official_pages_checked"], 2)
        self.assertEqual(probe.call_count, 2)
        self.assertEqual(result["official_pages_checked"], 2)
        fetch.assert_not_called()

    def test_wide_cap_is_exhaustive_only_and_does_not_raise_stricter_specs(self):
        raw = [
            {"source_id": "greenhouse", "source_type": "ats", "adapter": "greenhouse",
             "account": account, "max_jobs": cap}
            for account, cap in (("large", 20_000), ("strict", 25))
        ]
        t = {"Bronnen": [{"source_id": "greenhouse", "status": "active"}]}
        for exhaustive, upper in ((False, 80), (True, 400)):
            batches = plan_free_source_batches(raw, t, {}, max_sources=2, exhaustive=exhaustive)
            self.assertEqual({r.account: r.max_jobs for b in batches for r in b},
                             {"large": upper, "strict": 25})
