"""Keep indexed observations separate from an exact scanner attempt."""
from collections import Counter

INDEXED_OUTCOMES = {
    "complete_snapshot": "indexed_scope_reconciled",
    "explicit_empty": "indexed_explicit_empty",
    "partial_listing": "indexed_partial",
    "directory_only": "directory_or_docs",
    "restricted": "unavailable_in_reader",
    "unresolved": "unavailable_in_reader",
}
DIRECT_COVERAGE = {"complete_snapshot", "explicit_empty"}


def unique_by_id(records):
    rows = {}
    for row in records:
        source_id = row["id"]
        if source_id in rows:
            raise ValueError(f"repeated source ID: {source_id}")
        rows[source_id] = row
    return rows


def reconcile(roster, probe, indexed, *, batch_count, batch_size=6):
    expected = unique_by_id(roster)
    live = unique_by_id(probe)
    public = unique_by_id(indexed)
    batches = Counter(row["batch"] for row in roster)
    if len(batches) != batch_count or set(batches.values()) != {batch_size}:
        raise ValueError("batch inventory is not exact")
    if expected.keys() != live.keys() or expected.keys() != public.keys():
        raise ValueError("all three ledgers must refer to the same source IDs")
    out = []
    for source_id, entry in expected.items():
        row, index = live[source_id], public[source_id]
        if row["batch"] != entry["batch"] or index["checked_mode"] != "indexed_public":
            raise ValueError("mismatched batch or evidence type")
        # A readable HTTP response is also not completeness without a separate
        # explicit validation result from the exact direct response.
        validated = row.get("validated_coverage")
        if validated in DIRECT_COVERAGE and row["status"] != "readable":
            raise ValueError("unreadable probe cannot attest to catalogue scope")
        out.append({
            **entry,
            "transport": row["status"],
            "direct_complete": validated in DIRECT_COVERAGE,
            "indexed_outcome": INDEXED_OUTCOMES[index["classification"]],
            "evidence_url": index["evidence_url"],
            "evidence": index["evidence"],
            "next": index["next"],
        })
    return out
