from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

from .base import Adapter, source_job_id
from ..models import SourceSpec
from ..normalize import clean_text, html_to_text


def _restriction_name(value: Any) -> str | None:
    if isinstance(value, dict):
        return clean_text(value.get("name") or value.get("label") or value.get("value"))
    return clean_text(value)


def _provider_date(value: Any) -> str | None:
    # The public API may return Unix seconds rather than ISO strings.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
        except (ValueError, OverflowError, OSError):
            return None
    return clean_text(value) if isinstance(value, str) else None


class HimalayasAdapter(Adapter):
    name = "himalayas"
    complete_snapshot = False  # Himalayas is filtered/paginated and may stop at max_jobs.

    def fetch(self, client: Any, spec: SourceSpec) -> list[dict[str, Any]]:
        query = clean_text(spec.options.get("query")) if isinstance(spec.options, dict) else None
        sort = clean_text(spec.options.get("sort")) if isinstance(spec.options, dict) else None
        jobs: list[dict[str, Any]] = []
        options = spec.options if isinstance(spec.options, dict) else {}
        country = clean_text(options.get("country"))
        max_pages = options.get("max_pages", max(1, spec.max_jobs))
        if type(max_pages) is not int or not 1 <= max_pages <= 20000:
            raise ValueError("Invalid Himalayas max_pages")
        if country and (len(country) != 2 or not country.isascii() or not country.isalpha()):
            raise ValueError("Invalid Himalayas country code")

        if query:
            base = spec.endpoint or "https://himalayas.app/jobs/api/search"
            page = 1
            seen_ids: set[str] = set()
            while len(jobs) < spec.max_jobs and page <= max_pages:
                params = {"q": query, "sort": sort or "recent", "page": page}
                if country:
                    params["country"] = country.upper()
                sep = "&" if "?" in base else "?"
                payload = client.get_json(f"{base}{sep}{urlencode(params)}")
                batch = payload.get("jobs") if isinstance(payload, dict) else None
                if not isinstance(batch, list):
                    raise ValueError("Himalayas search payload jobs must be a list")
                fresh: list[dict[str, Any]] = []
                for item in batch:
                    if not isinstance(item, dict):
                        continue
                    identity = clean_text(item.get("guid")) or clean_text(item.get("applicationLink"))
                    if identity and identity in seen_ids:
                        continue
                    if identity:
                        seen_ids.add(identity)
                    fresh.append(item)
                jobs.extend(fresh)
                if not batch or not fresh:
                    break
                page += 1
                if len(jobs) < spec.max_jobs and page <= max_pages:
                    time.sleep(0.5)
            return jobs[: spec.max_jobs]

        base = spec.endpoint or "https://himalayas.app/jobs/api"
        cursor: str | None = None
        seen_ids: set[str] = set()
        seen_cursors: set[str] = set()
        # Current provider documentation prefers cursor pagination. Offset is
        # deprecated; never use it as a substitute after access/rate denial.
        for page in range(max_pages):
            remaining = spec.max_jobs - len(jobs)
            if remaining <= 0:
                break
            params: dict[str, object] = {"limit": min(20, remaining)}
            if cursor is not None:
                params["cursor"] = cursor
            sep = "&" if "?" in base else "?"
            payload = client.get_json(f"{base}{sep}{urlencode(params)}")
            batch = payload.get("jobs") if isinstance(payload, dict) else None
            if not isinstance(batch, list):
                raise ValueError("Himalayas payload jobs must be a list")
            fresh = []
            for item in batch:
                if not isinstance(item, dict):
                    raise ValueError("Himalayas malformed browse record")
                identity = clean_text(item.get("guid"))
                if not identity or identity in seen_ids:
                    raise ValueError("Himalayas missing or repeated job identity")
                seen_ids.add(identity)
                fresh.append(item)
            jobs.extend(fresh)
            next_cursor = payload.get("nextCursor")
            if next_cursor is None:
                break
            if (not isinstance(next_cursor, str) or not next_cursor.strip()
                    or len(next_cursor) > 8192 or next_cursor in seen_cursors or not batch):
                raise ValueError("Himalayas invalid or repeated cursor")
            seen_cursors.add(next_cursor)
            cursor = next_cursor
            if len(jobs) < spec.max_jobs and page + 1 < max_pages:
                time.sleep(0.5)
        return jobs[: spec.max_jobs]

    def normalize_record(self, record: dict[str, Any], spec: SourceSpec, now: str) -> dict[str, Any] | None:
        title = clean_text(record.get("title"))
        url = clean_text(record.get("applicationLink"))
        if not title or not url:
            return None
        raw_restrictions = record.get("locationRestrictions")
        restrictions = raw_restrictions if isinstance(raw_restrictions, list) else []
        restriction_names = [name for name in (_restriction_name(item) for item in restrictions) if name]
        location = ", ".join(restriction_names) or (
            "Worldwide" if raw_restrictions == [] else "Remote"
        )
        salary = None
        if record.get("minSalary") is not None or record.get("maxSalary") is not None:
            salary = {
                "min": record.get("minSalary"),
                "max": record.get("maxSalary"),
                "currency": clean_text(record.get("currency")),
                "period": clean_text(record.get("salaryPeriod")),
            }
        query = clean_text(spec.options.get("query")) if isinstance(spec.options, dict) else None
        return {
            "source_id": spec.source_id,
            "source_type": spec.source_type,
            "source_job_id": source_job_id(spec, record.get("guid")),
            "source_instance": spec.instance_id,
            "source_url": spec.endpoint or ("https://himalayas.app/jobs/api/search" if query else "https://himalayas.app/jobs/api"),
            "canonical_url": url,
            "url": url,
            "employer": clean_text(record.get("companyName")),
            "title": title,
            "location": location,
            "description": html_to_text(record.get("description")),
            "published_at": _provider_date(record.get("pubDate")),
            "updated_at": None,
            "valid_through": _provider_date(record.get("expiryDate")),
            "employment_type": clean_text(record.get("employmentType")),
            "salary": salary,
            "listing_language": spec.listing_language,
            "apply_url": url,
            "remote": True,
            "workplace_type": "remote",
            "source_metadata": {
                "provider": "himalayas",
                "provider_job_id": record.get("guid"),
                "company_slug": record.get("companySlug"),
                "location_restrictions": restrictions,
                "location_restriction_names": restriction_names,
                "timezone_restrictions": record.get("timezoneRestriction", record.get("timezoneRestrictions")),
                "categories": record.get("category", record.get("categories")),
                "discovery_query": query,
                "discovery_country": clean_text(spec.options.get("country")),
                "attribution_required": True,
                "canonical_verification_required": True,
            },
        }
