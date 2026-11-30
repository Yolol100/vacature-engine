"""Read-only coverage inventory for the live Register.

This module never searches the web, calls a provider, scores candidates or
changes application lifecycle. A source route is not evidence of a visit.
"""
from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlsplit

_INACTIVE = {"retired", "consolidated"}
_NOT_VACANCY = {"application_evidence"}
from vacature_ingestion.source_contract import RETIRED_SOURCE_IDS, RETIRED_ADAPTERS
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z", re.I)
_UNSAFE_SUFFIXES = (".local", ".internal", ".localhost", ".test", ".invalid")


def _public_url(value: str) -> bool:
    if not isinstance(value, str) or len(value) > 8192:
        return False
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").casefold().rstrip(".")
        if (parsed.scheme != "https" or not host or parsed.username or parsed.password
                or parsed.port not in (None, 443) or parsed.fragment
                or host.endswith(_UNSAFE_SUFFIXES) or "." not in host):
            return False
        if not all(_LABEL.fullmatch(part) for part in host.split(".")):
            return False
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            return False
        return True
    except ValueError:
        return False


def build_source_coverage(
    register_rows: list[dict[str, str]],
    deploy_specs: list[dict[str, Any]],
    config: dict[str, str] | None = None,
    *,
    round_index: int = 0,
) -> dict[str, Any]:
    """Classify every Register row without planning or implying network work."""
    if not isinstance(register_rows, list) or not isinstance(deploy_specs, list):
        raise ValueError("Current Register rows and deploy specs are required")
    if type(round_index) is not int or round_index < 0:
        raise ValueError("Invalid coverage round")
    active_ids = {
        str(row.get("source_id") or "").strip()
        for row in register_rows
        if str(row.get("status") or "").strip().casefold() == "active"
    }
    adapter_ids: set[str] = set()
    for spec in deploy_specs:
        if not isinstance(spec, dict):
            raise ValueError("Malformed deploy specification")
        adapter = spec.get("adapter")
        if not adapter or adapter in RETIRED_ADAPTERS:
            continue
        sid = str(spec.get("source_id") or "").strip()
        if not sid:
            continue
        required = {sid}
        options = spec.get("options") or {}
        if not isinstance(options, dict):
            raise ValueError("Malformed deploy source options")
        extra = options.get("registry_source_id")
        if isinstance(extra, str) and extra.strip():
            required.add(extra.strip())
        elif isinstance(extra, list):
            if any(not isinstance(x, str) or not x.strip() for x in extra):
                raise ValueError("Malformed employer source IDs")
            required.update(x.strip() for x in extra)
        if required.issubset(active_ids) and not required & RETIRED_SOURCE_IDS:
            adapter_ids.update(required)

    seen: set[str] = set()
    entries: list[dict[str, Any]] = []
    for row in register_rows:
        if not isinstance(row, dict):
            raise ValueError("Malformed Register source row")
        sid = str(row.get("source_id") or "").strip()
        if not sid or sid in seen:
            raise ValueError("Missing or duplicate Register source id")
        seen.add(sid)
        status = str(row.get("status") or "").strip().casefold()
        kind = str(row.get("source_type") or "").strip()
        item = {
            "source_id": sid, "registry_status": status, "source_type": kind,
            "priority": str(row.get("priority") or "").strip().casefold(),
            "coverage_route": "unavailable", "execution": "not_attempted",
        }
        if status in _INACTIVE:
            item.update(coverage_route="excluded_inactive", execution="excluded")
        elif status != "active":
            item.update(coverage_route="excluded_unrecognized_status", execution="excluded")
        elif kind in _NOT_VACANCY:
            item.update(coverage_route="non_vacancy_evidence", execution="not_applicable")
        elif sid in RETIRED_SOURCE_IDS:
            item.update(coverage_route="retired_provider", execution="not_reached_retired_by_user")
        elif sid in adapter_ids:
            item["coverage_route"] = "public_adapter"
        elif _public_url(str(row.get("base_url") or "")):
            item["coverage_route"] = "public_page_fallback"
        else:
            item["coverage_route"] = "missing_safe_public_site"
        entries.append(item)

    counts: dict[str, int] = {}
    for item in entries:
        route = item["coverage_route"]
        counts[route] = counts.get(route, 0) + 1
    active = [item for item in entries if item["registry_status"] == "active"]
    summary = {
        "registered_total": len(entries),
        "active_total": len(active),
        "inactive_total": sum(item["registry_status"] in _INACTIVE for item in entries),
        "adapter_registered": counts.get("public_adapter", 0),
        "public_page_fallback": counts.get("public_page_fallback", 0),
        "retired_provider": counts.get("retired_provider", 0),
        "non_vacancy": counts.get("non_vacancy_evidence", 0),
        "unavailable_public_site": counts.get("missing_safe_public_site", 0),
    }
    return {
        "schema": "registered-source-coverage.v2",
        "round_index": round_index,
        "sources": entries,
        "summary": summary,
    }


def _public_landing_outcome(attempts: list[dict[str, Any]]) -> str:
    if any(x.get("success") is True
           and type(x.get("candidate_links_unverified")) is int
           and x["candidate_links_unverified"] > 0 for x in attempts):
        return "public_job_links_discovered_unverified"
    if any(x.get("success") is True for x in attempts):
        return "public_landing_reachable_listing_unverified"
    return "public_landing_probe_failed"


def complete_source_coverage(
    plan: dict[str, Any], *, source_attempts: list[dict[str, Any]], mode: str,
) -> dict[str, Any]:
    """Attach only observed attempt evidence; never infer a successful scan."""
    if not isinstance(plan, dict) or plan.get("schema") != "registered-source-coverage.v2":
        raise ValueError("Current source coverage plan required")
    if not isinstance(source_attempts, list) or mode not in {"check", "scan"}:
        raise ValueError("Invalid source coverage completion inputs")
    result = {**plan, "sources": [dict(row) for row in plan["sources"]]}
    attempts: dict[str, list[dict[str, Any]]] = {}
    for attempt in source_attempts:
        if not isinstance(attempt, dict):
            continue
        ids = attempt.get("registry_source_ids") or []
        if not isinstance(ids, list):
            continue
        for sid in ids:
            if isinstance(sid, str):
                attempts.setdefault(sid, []).append(attempt)
    for row in result["sources"]:
        sid = row["source_id"]
        own = attempts.get(sid, [])
        route = row["coverage_route"]
        if route == "public_adapter":
            if own:
                row["execution"] = (
                    "direct_attempt_succeeded"
                    if any(x.get("success") is True for x in own)
                    else "direct_attempt_failed"
                )
            elif mode == "scan":
                row["execution"] = "not_selected_within_round_limit"
        elif route == "public_page_fallback":
            if own:
                row["execution"] = _public_landing_outcome(own)
            elif mode == "scan":
                row["execution"] = "not_selected_within_round_limit"
        elif route == "retired_provider":
            row["execution"] = "not_reached_retired_by_user"
    counts: dict[str, int] = {}
    for row in result["sources"]:
        state = row["execution"]
        counts[state] = counts.get(state, 0) + 1
    result["execution_counts"] = counts
    result["mode"] = mode
    return result
