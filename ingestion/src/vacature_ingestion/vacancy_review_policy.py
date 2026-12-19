from datetime import date
from urllib.parse import urlsplit
from vacature_ingestion.source_batch import is_marketplace

WINDOW_START = date(2026, 11, 21)
WINDOW_END = date(2026, 12, 19)
MAX_RESULTS = 5
REQUIRED_EVIDENCE = ("official_role_url", "publication_date", "publication_evidence", "remote_evidence", "netherlands_allowed", "wordpress_central", "apply_open")

def review_listing(row, prior_ids=()):
    """Review-only 2026-12-19 policy. No external I/O, no sending, no register writes."""
    url = row.get("official_role_url", "")
    if not isinstance(url, str) or not url.startswith("https://"):
        return {"status": "excluded", "reason": "official_role_missing"}
    if is_marketplace(url):
        return {"status": "excluded", "reason": "freelance_marketplace"}
    if row.get("target_low_wage_country") is True:
        return {"status": "excluded", "reason": "low_wage_country_targeted"}
    if row.get("clearly_too_low_wage") is True:
        return {"status": "excluded", "reason": "clearly_too_low_wage"}
    if row.get("role_id") in prior_ids:
        return {"status": "excluded", "reason": "already_applied"}
    try:
        posted = date.fromisoformat(row["publication_date"])
    except (KeyError, TypeError, ValueError):
        return {"status": "pending", "reason": "publication_date_unverified"}
    if not WINDOW_START <= posted <= WINDOW_END:
        return {"status": "excluded", "reason": "outside_window"}
    for key in REQUIRED_EVIDENCE:
        if not row.get(key):
            return {"status": "pending", "reason": key + "_unverified"}
    if row.get("netherlands_excluded") is True:
        return {"status": "excluded", "reason": "netherlands_excluded"}
    if row.get("source_official") is not True:
        return {"status": "pending", "reason": "official_source_unverified"}
    salary = row.get("salary")
    return {"status": "verified", "salary_status": "SALARY_UNKNOWN" if salary is None else "KNOWN", "salary": salary, "role_id": row.get("role_id")}

def dry_run_handoff(row, prior_ids=()):
    decision = review_listing(row, prior_ids)
    if decision["status"] != "verified":
        return {"decision": decision, "draft_packet": None, "send_allowed": False, "followup": None}
    return {"decision": decision,
            "draft_packet": {"status": "DRAFT_ONLY", "cv": "canonical_profile_only", "cover_letter": "requires_verified_facts"},
            "send_allowed": False,
            "followup": {"status": "SIMULATED", "role_id": row.get("role_id")}}

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]