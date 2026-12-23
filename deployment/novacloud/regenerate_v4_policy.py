#!/usr/bin/env python3
"""Atomically switch run-flow.py to V4, regenerate the connector plan and egress pin, then run offline tests.

Run as root from the installed release. The supplied connector-input.json must be a
fresh controller-issued connector-data-first-v1 snapshot; bindings are preserved.
"""
from __future__ import annotations
import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

POLICY = {
    "policy_version": "andrew-2026-12-23-v4",
    "vacancy_policy_revision": "andrew-2026-12-23-v4",
    "vacancy_salary_qualification": "verified_guaranteed_actual_contract_gross_monthly_eur_gte_2500_no_OTE_bonus_FTE_or_estimates",
    "max_posting_age_days": "14",
    "min_monthly_salary_eur": "2500",
    "max_output_roles": "5",
    "allowed_listing_languages": "nl,en",
    "target_role_families": "wordpress_ecosystem",
    "vacancy_allowed_employer_regions": "high_income_europe_americas",
    "vacancy_income_classification_id": "world_bank_fy2027",
    "allowed_work_locations": "REMOTE_GENERAL",
    "vacancy_require_verified_salary_for_final": "TRUE",
    "vacancy_browser_fallback_if_under_target": "TRUE",
    "vacancy_external_browser_fallback_min_verified": "5",
    "vacancy_search_mode": "api_ats_feed_first",
    "vacancy_search_stop_when_target_verified": "FALSE",
}

def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, 0o600)
        os.replace(name, path)
    except BaseException:
        try: os.unlink(name)
        except FileNotFoundError: pass
        raise

def update_run_flow(path: Path, *, policy=POLICY) -> dict:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    matches = []
    required = {"policy_version", "max_posting_age_days", "min_monthly_salary_eur",
                "target_role_families", "allowed_listing_languages"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            if isinstance(value, ast.Dict):
                try: current = ast.literal_eval(value)
                except (ValueError, TypeError): continue
                if isinstance(current, dict) and required <= set(current):
                    matches.append((value, current))
    if len(matches) != 1:
        raise RuntimeError("run_flow_policy_config_not_unique")
    node, current = matches[0]
    current.update(policy)
    replacement = repr(current)
    lines = source.splitlines(keepends=True)
    start = sum(len(x) for x in lines[:node.lineno-1]) + node.col_offset
    end = sum(len(x) for x in lines[:node.end_lineno-1]) + node.end_col_offset
    updated = source[:start] + replacement + source[end:]
    ast.parse(updated, filename=str(path))
    atomic_write(path, updated.encode("utf-8"))
    return current

def validate_selected_snapshot(raw: bytes, policy: dict) -> dict:
    """The selected active revision must come from a fresh exact controller input."""
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate_snapshot_key")
            result[key] = value
        return result
    snapshot = json.loads(raw, object_pairs_hook=unique_pairs)
    if (not isinstance(snapshot, dict)
            or set(snapshot) != {"schema", "run_id", "issued_at", "bindings", "config"}
            or snapshot.get("schema") != "connector-data-first-v1"
            or snapshot.get("config") != policy
            or not isinstance(snapshot.get("bindings"), list)
            or not isinstance(snapshot.get("run_id"), str)
            or not re.fullmatch("[0-9a-f]{32}", snapshot["run_id"])):
        raise RuntimeError("exact_controller_policy_snapshot_required")
    try:
        stamp = datetime.fromisoformat(snapshot["issued_at"])
        if stamp.tzinfo is None or not -60 <= (datetime.now(timezone.utc)-stamp).total_seconds() <= 600:
            raise ValueError("stale")
    except (ValueError, TypeError) as exc:
        raise RuntimeError("fresh_controller_snapshot_required") from exc
    return snapshot


def main(*, policy=POLICY, expected_plan=None, ready_state="v4_ready", plan_name="plan-local-v4.json",
         exact_egress_hosts=False, require_exact_snapshot=False) -> int:
    if expected_plan is None:
        expected_plan = {"target": 5, "max_age": 14, "salary_floor_eur": 2500.0}
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-flow", type=Path, default=Path("/opt/novacloud-vacancy/run-flow.py"))
    ap.add_argument("--connector-input", type=Path, required=True)
    ap.add_argument("--plan-output", type=Path, default=Path("/opt/novacloud-vacancy") / plan_name)
    ap.add_argument("--egress-policy", type=Path, default=Path("/opt/novacloud-vacancy/egress-policy.json"))
    ap.add_argument("--revision", required=True, help="Registered connector_task revision installed by the release")
    ap.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    args = ap.parse_args()

    if os.geteuid() != 0:
        raise RuntimeError("run_as_root_required")
    run_flow_backup = args.run_flow.read_bytes()
    egress_backup = args.egress_policy.read_bytes()
    plan_existed = args.plan_output.exists()
    plan_backup = args.plan_output.read_bytes() if plan_existed else None
    raw = args.connector_input.read_bytes()
    snapshot = validate_selected_snapshot(raw, policy) if require_exact_snapshot else json.loads(raw)
    if snapshot.get("schema") != "connector-data-first-v1" or not isinstance(snapshot.get("bindings"), list):
        raise RuntimeError("fresh_controller_snapshot_required")
    try:
        config = update_run_flow(args.run_flow, policy=policy)
        if require_exact_snapshot:
            if any(config.get(k) != v for k, v in policy.items()):
                raise RuntimeError("controller_run_flow_policy_mismatch")
        else:
            snapshot["run_id"] = uuid.uuid4().hex
            snapshot["issued_at"] = datetime.now(timezone.utc).isoformat()
            snapshot["config"] = {k: str(v) for k, v in config.items()
                                  if k in {"policy_version", "vacancy_policy_revision", "vacancy_salary_qualification",
                                    "max_posting_age_days", "min_monthly_salary_eur", "max_output_roles",
                                    "allowed_listing_languages", "target_role_families", "vacancy_allowed_employer_regions",
                                    "vacancy_income_classification_id", "allowed_work_locations",
                                    "vacancy_require_verified_salary_for_final", "vacancy_browser_fallback_if_under_target",
                                    "vacancy_external_browser_fallback_min_verified", "vacancy_search_mode",
                                    "vacancy_search_stop_when_target_verified"}}
            raw = (json.dumps(snapshot, sort_keys=True, separators=(",", ":")) + "\n").encode()
        input_sha = hashlib.sha256(raw).hexdigest()

        sys.path[:0] = [str(args.repo_root / "deployment" / "novacloud"),
                        str(args.repo_root / "src"), str(args.repo_root / "ingestion" / "src")]
        import connector_task
        result = connector_task.execute("plan", args.revision, snapshot["run_id"], input_sha, raw)
        if result.get("state") != "plan_only" or not isinstance(result.get("plan"), dict):
            raise RuntimeError("engine_did_not_return_complete_plan")
        plan = result["plan"]
        if plan.get("current_search_policy") != expected_plan:
            raise RuntimeError("plan_policy_mismatch")

        egress = json.loads(egress_backup)
        if egress.get("schema") != "novacloud-vacancy-egress-v1":
            raise RuntimeError("invalid_existing_egress_schema")
        if egress.get("engine_commit") != result["engine_commit"]:
            raise RuntimeError("egress_engine_commit_does_not_match_installed_revision")
        required_hosts = {__import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(t["base_url"]).hostname
                          for t in plan["tasks"]}
        approved_hosts = set(egress.get("hosts", {}))
        if not required_hosts <= approved_hosts:
            raise RuntimeError("new_plan_contains_unapproved_egress_hosts")
        if exact_egress_hosts and required_hosts != approved_hosts:
            raise RuntimeError("approved_host_set_changed")
        egress["plan_sha256"] = plan["plan_sha256"]
        egress["engine_commit"] = result["engine_commit"]
        egress["created_at"] = datetime.now(timezone.utc).isoformat()

        atomic_write(args.plan_output, (json.dumps(plan, sort_keys=True, indent=2) + "\n").encode())
        atomic_write(args.egress_policy, (json.dumps(egress, sort_keys=True, indent=2) + "\n").encode())
        egress_hash = hashlib.sha256(args.egress_policy.read_bytes()).hexdigest()
        written_plan = json.loads(args.plan_output.read_text(encoding="utf-8"))
        from vacature_ingestion.source_batch import digest
        if (written_plan != plan or written_plan.get("plan_sha256") != digest(
                {k: v for k, v in written_plan.items() if k != "plan_sha256"})):
            raise RuntimeError("plan_write_verification_failed")
        written_egress = json.loads(args.egress_policy.read_text(encoding="utf-8"))
        if written_egress.get("plan_sha256") != written_plan.get("plan_sha256"):
            raise RuntimeError("egress_plan_hash_mismatch_after_write")

        for suite in ("tests", "ingestion/tests"):
            subprocess.run([sys.executable, str(args.repo_root / "scripts" / "run_offline_tests.py"),
                            "-s", str(args.repo_root / suite)], cwd=args.repo_root, check=True)
        print(json.dumps({"state":ready_state, "engine_commit":result["engine_commit"],
                          "plan_sha256":plan["plan_sha256"], "egress_sha256":egress_hash,
                          "plan_path":str(args.plan_output), "egress_path":str(args.egress_policy)},
                         sort_keys=True))
        return 0
    except BaseException:
        atomic_write(args.run_flow, run_flow_backup)
        atomic_write(args.egress_policy, egress_backup)
        if plan_existed: atomic_write(args.plan_output, plan_backup)
        elif args.plan_output.exists(): args.plan_output.unlink()
        raise

if __name__ == "__main__":
    raise SystemExit(main())
