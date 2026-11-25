"""Read-only parser for the documented That Works Agency v1 jobs list.

Returns discovery records, not verified matches or closure authority.
"""
from __future__ import annotations

import re
from typing import Any

HOST = "https://careers.thatworks.agency"
ENDPOINT = f"{HOST}/api/v1/jobs"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FIELDS = ("title", "slug", "summary", "location", "type", "department", "applyUrl")


def parse_listing(payload: Any) -> list[dict[str, str | None]]:
    if not isinstance(payload, dict) or {"next", "nextPage", "cursor", "pagination", "hasMore"} & payload.keys():
        raise ValueError("unexpected v1 envelope; do not assume pagination is complete")
    jobs, total = payload.get("jobs"), payload.get("total")
    if (
        not isinstance(jobs, list) or type(total) is not int or total != len(jobs)
        or not isinstance(payload.get("lastUpdated"), str) or not payload["lastUpdated"].strip()
    ):
        raise ValueError("inconsistent v1 jobs inventory")
    seen = set()
    observations = []
    for row in jobs:
        if not isinstance(row, dict) or any(
            not isinstance(row.get(k), str) or not row[k].strip() for k in FIELDS
        ):
            raise ValueError("missing v1 job fields")
        slug = row["slug"]
        if SLUG.fullmatch(slug) is None or slug in seen:
            raise ValueError("invalid or repeated v1 slug")
        seen.add(slug)
        detail_url = f"{HOST}/jobs/{slug}"
        if row["applyUrl"] != f"{detail_url}/apply":
            raise ValueError("application path does not match the job identity")
        observations.append({
            "source_job_id": slug,
            "title": row["title"].strip(),
            "canonical_url": detail_url,
            "apply_url": row["applyUrl"],
            "reported_location": row["location"],
            "published_at": None,
            "salary": None,
        })
    return observations
