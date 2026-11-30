"""Pure, read-only follow-up plan for unresolved registered vacancy sources.

A follow-up action is only a suggestion for the next explicitly requested
search. It never performs network requests, bypasses access controls, or
upgrades a landing-page probe to a completed job-listing scan.
"""
from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlsplit

from vacature_ingestion.source_contract import RETIRED_SOURCE_IDS

_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z", re.I)
_ACCESS_LIMITS = {"blocked_or_login_required", "rate_limited", "unsafe_or_unresolvable_url"}


def _public_domain(value: str) -> str | None:
    """Read a source-owned public hostname for a *search query*, not a GET."""
    try:
        parts = urlsplit(value.strip())
        host = (parts.hostname or "").lower().rstrip(".")
        if (parts.scheme not in {"https", "http"} or parts.username
                or parts.password or parts.port not in (None, 80, 443)
                or len(host) > 253 or "." not in host
                or host.endswith((".local", ".internal", ".localhost", ".test", ".invalid"))
                or not all(_HOST_LABEL.fullmatch(label) for label in host.split("."))):
            return None
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return host
    except (TypeError, ValueError, AttributeError):
        pass
    return None


def build_source_recovery_handoff(
    sources: list[dict[str, str]], coverage: dict[str, Any],
    attempts: list[dict[str, Any]], *, limit: int = 24,
) -> dict[str, Any]:
    """Prioritize unresolved sources; never claim a follow-up was executed.

    `coverage` comes from complete_source_coverage; `sources` from live Bronnen.
    A successful provider call without proven listing/pagination completeness
    still requires specialist review before claiming checked_content.
    """
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Invalid bounded follow-up batch size")
    entries = coverage.get("sources")
    if not isinstance(entries, list) or not isinstance(attempts, list):
        raise ValueError("Missing source-coverage evidence")
    by_id: dict[str, dict[str, str]] = {}
    for row in sources:
        source_id = str(row.get("source_id") or "").strip()
        if not source_id or source_id in by_id:
            raise ValueError("Missing or duplicate source ID")
        by_id[source_id] = row
    attempt_errors: dict[str, str] = {}
    for attempt in attempts:
        if not isinstance(attempt, dict):
            continue
        error = str(attempt.get("failure_category") or "")
        for source_id in attempt.get("registry_source_ids") or []:
            if isinstance(source_id, str) and error:
                attempt_errors[source_id] = error
    coverage_by_id: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        source_id = str(entry.get("source_id") or "").strip()
        if not source_id or source_id in coverage_by_id:
            raise ValueError("Missing or duplicate coverage source ID")
        coverage_by_id[source_id] = entry
    # Use live Bronnen as the full inventory. A missing coverage entry is
    # evidence of an unattempted source, never permission to silently omit it.
    missing_coverage_ids: list[str] = []
    unresolved = []
    excluded_non_vacancy = 0
    for source_id, row in by_id.items():
        if (str(row.get("status") or "").casefold() != "active"
                or source_id in RETIRED_SOURCE_IDS):
            continue
        if str(row.get("source_type") or "").casefold() == "application_evidence":
            excluded_non_vacancy += 1
            continue
        entry = coverage_by_id.get(source_id)
        if entry is None:
            missing_coverage_ids.append(source_id)
            entry = {"source_id": source_id, "execution": "not_attempted"}
        state = str(entry.get("execution") or entry.get("status") or "not_attempted")
        # An independently reviewed content check is complete only if the
        # exact listing, timestamp, substantive observation and pagination
        # completeness are all explicitly recorded. A successful HTTP/ATS
        # request is not sufficient.
        if (state == "checked_content"
                and entry.get("pagination_complete") is True
                and bool(entry.get("listing_url_checked"))
                and bool(entry.get("checked_at"))
                and bool(entry.get("reason_or_content_evidence"))):
            continue
        failure = attempt_errors.get(source_id, "")
        domain = _public_domain(str(row.get("base_url") or ""))
        restricted = failure in _ACCESS_LIMITS
        if restricted:
            route = "public_search_only_no_access_bypass"
        elif state in {"public_job_links_discovered_unverified", "direct_attempt_succeeded"}:
            route = "verify_listing_pagination_and_exact_official_roles"
        else:
            route = "targeted_listing_or_official_ats_then_public_search"
        queries = ([
            f"site:{domain} (WordPress OR WooCommerce OR Elementor) remote",
            f"site:{domain} (ACF OR Gutenberg OR WordPress plugin OR WordPress theme) remote",
        ] if domain else [])
        priority = (0 if state == "public_job_links_discovered_unverified" else
                    1 if state in {"public_landing_probe_failed", "public_landing_reachable_listing_unverified"}
                    else 2)
        known_listing_routes = {
            "the-hub": "https://thehub.io/jobs",
            "undutchables": "https://undutchables.nl/vacancies",
        }
        known_listing_recheck = (
            not restricted and source_id in known_listing_routes
            and row.get("base_url") == known_listing_routes[source_id]
        )
        unresolved.append((priority, source_id, {
            "source_id": source_id,
            "source_status": state,
            "failure_category": failure or None,
            "recommended_route": route,
            "public_listing_recheck_available": known_listing_recheck,
            "suggested_public_queries_not_executed": queries,
            "status": "followup_not_executed",
        }))
    unresolved.sort(key=lambda item: (item[0], item[1]))
    return {
        "schema": "vacancy-source-recovery.v1",
        "read_only": True,
        "queries_executed": 0,
        "unresolved_active_sources": len(unresolved),
        "missing_coverage_source_ids": missing_coverage_ids,
        "non_vacancy_sources_excluded": excluded_non_vacancy,
        "queued_source_ids": [source_id for _, source_id, _ in unresolved],
        "first_batch": [entry for _, _, entry in unresolved[:limit]],
        "remaining_after_batch": max(0, len(unresolved) - limit),
        "next_source_id": unresolved[limit][1] if len(unresolved) > limit else None,
        "status": "followup_required" if unresolved else "no_followup_required",
    }
