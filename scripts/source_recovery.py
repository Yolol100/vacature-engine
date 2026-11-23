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
    unresolved = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        source_id = str(entry.get("source_id") or "").strip()
        row = by_id.get(source_id)
        if not row or source_id in seen:
            continue
        seen.add(source_id)
        if str(row.get("status") or "").casefold() != "active":
            continue
        state = str(entry.get("execution") or "not_attempted")
        failure = attempt_errors.get(source_id, "")
        # Never count an adapter response as a completed paginated scan unless
        # there is real per-source listing content evidence elsewhere.
        if state == "excluded":
            continue
        if state == "direct_attempt_succeeded":
            # Existing adapter evidence is reviewed in the separate specialist
            # workflow; do not use this triage queue to infer its completion.
            continue
        domain = _public_domain(str(row.get("base_url") or ""))
        restricted = failure in _ACCESS_LIMITS
        if restricted:
            route = "public_search_only_no_access_bypass"
        elif state == "public_job_links_discovered_unverified":
            route = "verify_exact_official_roles_first"
        else:
            route = "targeted_listing_or_official_ats_then_public_search"
        queries = ([
            f"site:{domain} (WordPress OR WooCommerce OR Elementor) remote",
            f"site:{domain} (Shopify OR ecommerce OR webdesign OR frontend) remote",
        ] if domain else [])
        priority = (0 if state == "public_job_links_discovered_unverified" else
                    1 if state in {"public_landing_probe_failed", "public_landing_reachable_listing_unverified"}
                    else 2)
        unresolved.append((priority, source_id, {
            "source_id": source_id,
            "source_status": state,
            "failure_category": failure or None,
            "recommended_route": route,
            "suggested_public_queries_not_executed": queries,
            "status": "followup_not_executed",
        }))
    unresolved.sort(key=lambda item: (item[0], item[1]))
    return {
        "schema": "vacancy-source-recovery.v1",
        "read_only": True,
        "queries_executed": 0,
        "unresolved_active_sources": len(unresolved),
        "queued_source_ids": [source_id for _, source_id, _ in unresolved],
        "first_batch": [entry for _, _, entry in unresolved[:limit]],
        "remaining_after_batch": max(0, len(unresolved) - limit),
        "next_source_id": unresolved[limit][1] if len(unresolved) > limit else None,
        "status": "followup_required" if unresolved else "no_followup_required",
    }
