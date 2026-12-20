import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
import unittest
import uuid

TASK = Path(__file__).resolve().parents[1] / "deployment" / "novacloud" / "connector_task.py"
SPEC = importlib.util.spec_from_file_location("novacloud_connector_task", TASK)
TASK_MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TASK_MODULE)

CONFIG = {
    "policy_version": "andrew-2026-12-19-v2",
    "max_posting_age_days": "14",
    "min_monthly_salary_eur": "3000",
    "target_role_families": "wordpress_ecosystem",
    "allowed_listing_languages": "nl,en",
    "vacancy_search_mode": "api_ats_feed_first",
    "vacancy_search_stop_when_target_verified": "FALSE",
    "vacancy_allowed_employer_regions": "world_bank_high_income",
    "vacancy_income_classification_id": "world_bank_fy2027",
    "allowed_work_locations": "NL",
    "vacancy_require_verified_salary_for_final": "TRUE",
    "vacancy_browser_fallback_if_under_target": "TRUE",
    "vacancy_external_browser_fallback_min_verified": "5",
    "max_output_roles": "5",
    "vacancy_salary_qualification": (
        "standard_verified_actual_monthly_eur_gte_3000; "
        "conditional_exception_2500_to_2999_only_if_total_fit_score_gte_75_core_fit_gte_40_evidence_fit_gte_18_and_all_mandatory_requirements_verified; "
        "below_2500_exclude; unknown_or_unconfirmed_pending_salary_not_counted; "
        "convert_currency_and_guaranteed_actual_contract_hours; "
        "exclude_OTE_bonus_FTE_inflation_and_estimates"
    ),
}

def payload(config):
    run_id = uuid.uuid4().hex
    data = {
        "schema": "connector-data-first-v1", "run_id": run_id,
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "bindings": [], "config": config,
    }
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=True).encode()
    return run_id, raw, hashlib.sha256(raw).hexdigest()

class ConnectorTaskSnapshotTests(unittest.TestCase):
    def test_validate_snapshot_accepts_current_salary_policy_field(self):
        run_id, raw, sha = payload(CONFIG)
        parsed = TASK_MODULE.validate_snapshot(raw, sha, run_id, check_fresh=False)
        self.assertEqual(parsed["config"]["vacancy_salary_qualification"],
                         CONFIG["vacancy_salary_qualification"])

    def test_validate_snapshot_rejects_unrecognized_policy_field(self):
        run_id, raw, sha = payload({**CONFIG, "unrecognized_policy": "ignored"})
        with self.assertRaisesRegex(ValueError, "invalid_policy_fields"):
            TASK_MODULE.validate_snapshot(raw, sha, run_id, check_fresh=False)

if __name__ == "__main__":
    unittest.main()