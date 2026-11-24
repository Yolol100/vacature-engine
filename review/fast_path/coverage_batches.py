"""Audit adapter coverage in fixed batches without making network requests.

Callers supply a private, read-only Register snapshot. An adapter mapping is
not a fetch result; no source is classified as read, empty or unavailable.
"""
from collections import defaultdict
from typing import Iterable

from vacature_ingestion.registry_filter import filter_source_specs, required_registry_ids


def plan_batches(source_rows: Iterable[dict], specs: list[dict]) -> list[list[dict]]:
    """Assign every active source to exactly one six-source review batch."""
    active = {}
    for row in source_rows:
        if str(row.get("status", "")).strip().casefold() != "active":
            continue
        source_id = row.get("source_id")
        if not isinstance(source_id, str) or not source_id or source_id != source_id.strip():
            raise ValueError("Active Register row must have a nonempty canonical ID")
        if source_id in active:
            raise ValueError("Duplicate active Register ID")
        active[source_id] = row
    accepted, _ = filter_source_specs(specs, set(active))
    mappings = defaultdict(set)
    for spec in accepted:
        if spec.get("adapter") == "serpapi_google":
            continue
        for source_id in required_registry_ids(spec):
            mappings[source_id].add(f"{spec['source_id']}:{spec['account']}")
    plan = [
        {
            "source_id": source_id,
            "adapter_instances": sorted(mappings[source_id]),
            "mapping": "direct_adapter" if mappings[source_id] else "needs_route",
            "live_result": "not_run",
        }
        for source_id in sorted(active)
    ]
    return [plan[offset:offset + 6] for offset in range(0, len(plan), 6)]
