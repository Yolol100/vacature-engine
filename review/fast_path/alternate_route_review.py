"""Policy-only triage for mapped employer IDs, without network or state writes."""
from collections import defaultdict

_RETRYABLE_FAILURES = {"timeout_or_network", "upstream_transient", "parsing_or_adapter_failure"}


def plan_review(attempts, approved_employer_alternates):
    """Produce batches of at most six explicit alternates, never generic ATS roots.

    Approved IDs are supplied by the owning policy after confirming the exact
    URL and its access terms. Rate limits, denial and unknown errors do not
    result in a recovery request from this planner.
    """
    approved = set(approved_employer_alternates)
    grouped = defaultdict(list)
    for row in attempts:
        for source_id in row.get("registry_source_ids", ()):
            if source_id in approved:
                grouped[source_id].append(row)
    planned = []
    for source_id, rows in sorted(grouped.items()):
        if all(
            (r.get("success") is True and r.get("complete_snapshot") is not True)
            or (r.get("success") is False and r.get("failure_category") in _RETRYABLE_FAILURES)
            for r in rows
        ):
            planned.append(source_id)
    return [planned[i:i + 6] for i in range(0, len(planned), 6)]


def join_evidence(batch, alternates):
    """Attach observed results by exact ID. Planned without evidence stays not_run."""
    if len(batch) > 6 or len(batch) != len(set(batch)):
        raise ValueError("Invalid recovery batch")
    seen = {}
    for row in alternates:
        source_id = row["source_id"]
        if source_id not in batch or source_id in seen:
            raise ValueError("Unexpected or duplicate alternate-route result")
        state = row["status"]
        if state not in {"checked_content", "blocked", "unavailable"}:
            raise ValueError("Invalid route status")
        # Listing scope cannot be inferred from HTTP status or a positive result count.
        scope = row.get("scope")
        if state == "checked_content" and scope not in {"entry_page", "partial", "verified_listing"}:
            raise ValueError("Read evidence requires an explicit listing scope")
        if state != "checked_content" and scope is not None:
            raise ValueError("Failed access cannot have a successful scope")
        seen[source_id] = {"source_id": source_id, "status": state, "scope": scope}
    return [seen.get(source_id, {"source_id": source_id, "status": "not_run", "scope": None})
            for source_id in batch]
