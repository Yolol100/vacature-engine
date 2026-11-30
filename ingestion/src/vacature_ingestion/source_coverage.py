from __future__ import annotations

from collections import Counter
from typing import Any

from .registry_filter import filter_source_specs, required_registry_ids
from .source_contract import RETIRED_SOURCE_IDS

_WEB_DISCOVERY_TYPES = {
    "ats",
    "discovery",
    "discovery_api",
    "employer_direct",
    "job_board",
    "wordpress_directory",
    "wordpress_discovery",
}
_MAILBOX_TYPES = {"application_evidence"}

# These providers can check an already-discovered exact role URL via
# a first-party public job page, but they do NOT have a configured
# all-jobs adapter/feed. Never count them as automated source coverage.
_EXACT_ROLE_PROBE_IDS = {"recruitee", "talentlyft-ats", "jobylon-ats"}


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _adapter_registry_ids(specs: list[dict[str, Any]], active_ids: set[str]) -> set[str]:
    accepted, _ = filter_source_specs(specs, active_ids)
    return {sid for spec in accepted for sid in required_registry_ids(spec)}


def build_source_coverage(
    specs: list[dict[str, Any]],
    active_rows: list[dict[str, str]],
) -> dict[str, Any]:
    active_ids = {_clean(row.get("source_id")) for row in active_rows if _clean(row.get("source_id"))}
    adapter_ids = _adapter_registry_ids(specs, active_ids)
    sources: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()

    for row in sorted(active_rows, key=lambda item: _clean(item.get("source_id")).casefold()):
        source_id = _clean(row.get("source_id"))
        source_type = _clean(row.get("source_type"))
        base_url = _clean(row.get("base_url"))
        if source_id in RETIRED_SOURCE_IDS:
            mode = "retired_provider"
            reason = "retired from the search chain; history retained"
        elif source_id in adapter_ids:
            mode = "on_demand_adapter"
            reason = "active source has an optional public adapter for an explicit on-demand run"
        elif source_type in _MAILBOX_TYPES:
            mode = "mailbox_read_only"
            reason = "application-evidence sources are reconciled by the mailbox workflow, not vacancy ingestion"
        elif source_type in _WEB_DISCOVERY_TYPES and base_url:
            mode = "live_web_required"
            reason = (
                "no dedicated repository adapter; exact-role public ATS page "
                "verification only after separate discovery and active source gate"
                if source_type == "ats" and source_id in _EXACT_ROLE_PROBE_IDS
                else "no dedicated repository adapter; route to the caller's live public web/X-ray discovery"
            )
        elif source_type in _WEB_DISCOVERY_TYPES:
            mode = "blocked_missing_base_url"
            reason = "active discovery source has no base_url and cannot be routed safely"
        else:
            mode = "blocked_unknown_source_type"
            reason = "active source type has no declared execution route"

        counts[mode] += 1
        sources.append({
            "source_id": source_id,
            "source_name": _clean(row.get("source_name")),
            "source_type": source_type,
            "base_url": base_url or None,
            "priority": _clean(row.get("priority")) or None,
            "access_mode": _clean(row.get("access_mode")) or None,
            "allowed_listing_languages": _clean(row.get("allowed_listing_languages")) or None,
            "execution_mode": mode,
            "supports_exact_role_probe": (
                source_type == "ats" and source_id in _EXACT_ROLE_PROBE_IDS
                and mode == "live_web_required"
            ),
            "reason": reason,
        })

    blocked_modes = {"blocked_missing_base_url", "blocked_unknown_source_type"}
    blocked = [row for row in sources if row["execution_mode"] in blocked_modes]
    live_web_queue = [row for row in sources if row["execution_mode"] == "live_web_required"]
    return {
        "schema_version": 1,
        "active_source_count": len(sources),
        # Legacy field is ROUTING coverage only: every source has a proposed
        # adapter/web/browser route. It is NEVER evidence of a live job scan.
        "coverage_complete": not blocked and len(sources) == len(active_ids),
        "coverage_scope": "routing_plan_only",
        "deep_listing_coverage_complete": False,
        "live_listing_evidence_count": 0,
        "execution_counts": dict(sorted(counts.items())),
        "adapter_registry_source_ids": sorted(adapter_ids),
        "live_web_queue_count": len(live_web_queue),
        "live_web_queue": live_web_queue,
        "blocked": blocked,
        "sources": sources,
    }
