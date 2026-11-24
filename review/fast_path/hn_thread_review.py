"""Reconcile an official top-level HN ID list with visible search-index rows.

The caller supplies data from the pinned monthly thread. Missing index rows
are never implicitly deleted. This counts comments, not individual vacancies.
"""
from datetime import datetime, timedelta


def reconcile(official_ids, indexed_rows, *, now, absent_confirmed=()):
    ids = set(official_ids)
    absent = set(absent_confirmed)
    if len(ids) != len(official_ids) or any(type(i) is not int or i <= 0 for i in ids):
        raise ValueError("Malformed or repeated official IDs")
    if not absent <= ids or now.tzinfo is None:
        raise ValueError("Official absence proof or clock is invalid")
    indexed = {}
    for row in indexed_rows:
        key = row.get("id")
        if type(key) is not int or key <= 0 or key in indexed:
            raise ValueError("Malformed or repeated index IDs")
        indexed[key] = row
    fresh = set()
    checked = set()
    for i in ids & indexed.keys():
        row = indexed[i]
        if not isinstance(row.get("text"), str) or not row["text"].strip():
            continue
        try:
            posted = datetime.fromisoformat(row.get("created_at"))
            if posted.tzinfo is None or posted > now:
                continue
        except (TypeError, ValueError):
            continue
        checked.add(i)
        if posted >= now - timedelta(days=7):
            fresh.add(i)
    if checked & absent:
        raise ValueError("Conflicting absence and indexed content")
    missing = ids - checked - absent
    return {"official_count":len(ids), "visible_checked_count":len(checked),
            "unresolved_count":len(missing), "fresh_visible_count":len(fresh),
            "index_only_count":len(indexed.keys() - ids),
            "complete_visible_scope":not missing}
