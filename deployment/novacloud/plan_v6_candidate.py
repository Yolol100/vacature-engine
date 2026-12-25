#!/usr/bin/env python3
"""Offline V6 preflight: derive a candidate plan from one controller snapshot.

No network, writes, privilege changes, release registration or service restart.
The administrator separately chooses the release, verifies hashes and rolls back.
"""
from datetime import date, datetime, timezone
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from vacature_engine.current_search_policy import V6_POLICY_REVISION, V6_SALARY_QUALIFICATION
from vacature_ingestion.current_discovery import data_first_plan

POLICY = {
    "policy_version": V6_POLICY_REVISION,
    "vacancy_policy_revision": V6_POLICY_REVISION,
    "vacancy_salary_qualification": V6_SALARY_QUALIFICATION,
    "max_posting_age_days": "0",
    "min_monthly_salary_eur": "0",
    "max_output_roles": "5",
    "allowed_listing_languages": "nl,en",
    "target_role_families": "wordpress_ecosystem",
    "vacancy_allowed_employer_regions": "europe_high_income_americas",
    "vacancy_income_classification_id": "world_bank_fy2027",
    "allowed_work_locations": "NL",
    "vacancy_require_verified_salary_for_final": "FALSE",
    "vacancy_browser_fallback_if_under_target": "TRUE",
    "vacancy_external_browser_fallback_min_verified": "5",
    "vacancy_search_mode": "api_ats_feed_first",
    "vacancy_search_stop_when_target_verified": "FALSE",
}

def preflight(snapshot, existing_egress, specs, *, today, installed_commit, candidate_commit):
    if (not all(isinstance(x,str) and re.fullmatch(r"[a-f0-9]{40}", x)
                for x in (installed_commit,candidate_commit))
            or installed_commit == candidate_commit):
        raise ValueError("distinct_exact_engine_commits_required")
    if (snapshot.get("schema") != "connector-data-first-v1"
            or not isinstance(snapshot.get("config"),dict)
            or not isinstance(snapshot.get("bindings"),list)):
        raise ValueError("trusted_controller_snapshot_required")
    if (existing_egress.get("schema") != "novacloud-vacancy-egress-v1"
            or existing_egress.get("engine_commit") != installed_commit
            or not isinstance(existing_egress.get("hosts"),dict)):
        raise ValueError("existing_egress_pin_mismatch")
    before = data_first_plan(snapshot["config"], specs, bindings=snapshot["bindings"], today=today)
    if before["plan_sha256"] != existing_egress.get("plan_sha256"):
        raise ValueError("reconstructed_old_plan_does_not_match_active_egress")
    config = {**snapshot["config"], **POLICY}
    after = data_first_plan(config, specs, bindings=snapshot["bindings"], today=today)
    if before["tasks"] != after["tasks"] or before["sources"] != after["sources"]:
        raise ValueError("candidate_changes_existing_discovery_routes")
    hosts = {urlsplit(t["base_url"]).hostname for t in after["tasks"]}
    if not hosts <= existing_egress["hosts"].keys():
        raise ValueError("candidate_has_unapproved_egress_hosts")
    # No DNS lookups, no changed IPs. The date is an explicit input, not a
    # silent wall-clock-dependent change to the candidate plan hash.
    egress = {**existing_egress, "engine_commit": candidate_commit,
              "plan_sha256": after["plan_sha256"]}
    return {"state": "candidate_plan_only", "old_plan_sha256": before["plan_sha256"],
            "candidate_plan_sha256": after["plan_sha256"],
            "sources": len(after["sources"]), "tasks": len(after["tasks"]),
            "hosts": len(hosts), "approved_host_ip_map_unchanged": True,
            "config": config, "plan": after, "egress": egress}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--egress-policy", type=Path, required=True)
    ap.add_argument("--installed-commit", required=True)
    ap.add_argument("--candidate-commit", required=True)
    ap.add_argument("--date", type=date.fromisoformat, required=True)
    ap.add_argument("--manifest", type=Path, default=Path(__file__).resolve().parents[2] / "ingestion/source-specs.deploy.json")
    args = ap.parse_args()
    value = preflight(json.loads(args.snapshot.read_text()), json.loads(args.egress_policy.read_text()),
                      json.loads(args.manifest.read_text()), today=args.date,
                      installed_commit=args.installed_commit, candidate_commit=args.candidate_commit)
    # Caller may save stdout to a private candidate file. No writes here.
    print(json.dumps(value, sort_keys=True, indent=2))

if __name__ == "__main__":
    main()
