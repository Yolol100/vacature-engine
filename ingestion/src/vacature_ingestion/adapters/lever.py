from __future__ import annotations

from itertools import islice
from typing import Any, Iterable
from urllib.parse import quote, urlencode

from .base import Adapter, NormalizedBatch, source_job_id
from ..models import SourceSpec
from ..normalize import clean_text, html_to_text, normalize_canonical_url


class LeverAdapter(Adapter):
    name = "lever"

    def fetch(self, client: Any, spec: SourceSpec) -> list[dict[str, Any]]:
        limit = min(100, max(1, int(spec.options.get("page_size", 100))))
        # EU-hosted Lever boards are separate from global boards.  The
        # region is explicit per employer; a 404 is not authorization to
        # sweep the other data-residency region.
        region = str(spec.options.get("api_region", "global")).casefold()
        if region not in {"global", "eu"}:
            raise ValueError("Lever API region must be global or eu")
        host = "api.eu.lever.co" if region == "eu" else "api.lever.co"
        base = spec.endpoint or f"https://{host}/v0/postings/{quote(spec.account)}"
        jobs: list[dict[str, Any]] = []
        skip = 0
        seen_ids: set[str] = set()
        while len(jobs) < spec.max_jobs:
            params = urlencode({"mode": "json", "skip": skip, "limit": limit})
            payload = client.get_json(f"{base}?{params}")
            if not isinstance(payload, list):
                raise ValueError("Lever payload must be a list")
            if len(payload) > limit:
                raise ValueError("Lever response exceeded requested page size")
            page_ids = {identity for row in payload if (identity := self._identity(row))}
            jobs.extend(payload)
            if len(payload) < limit or (page_ids and page_ids <= seen_ids):
                break
            seen_ids.update(page_ids)
            skip += len(payload)
            if skip >= spec.max_jobs:
                break
        return jobs[: spec.max_jobs]

    @staticmethod
    def _identity(record: Any) -> str | None:
        if not isinstance(record, dict):
            return None
        ident = record.get("id")
        return clean_text(ident, max_chars=1000) if type(ident) in (str, int) else None

    def normalize_batch(
        self, records: Iterable[dict[str, Any]], spec: SourceSpec, now: str | None = None,
    ) -> NormalizedBatch:
        valid = []
        seen: set[str] = set()
        quarantined = 0
        for row in islice(records, spec.max_jobs):
            identity = self._identity(row)
            if not identity:
                quarantined += 1
                continue
            title, url = row.get("text"), row.get("hostedUrl")
            if (
                identity in seen or not isinstance(title, str) or not clean_text(title)
                or not isinstance(url, str) or not normalize_canonical_url(clean_text(url))
            ):
                quarantined += 1
                continue
            seen.add(identity)
            valid.append(row)
        batch = super().normalize_batch(valid, spec, now)
        batch.quarantine_count += quarantined
        return batch

    def normalize_record(self, record: dict[str, Any], spec: SourceSpec, now: str) -> dict[str, Any] | None:
        title = clean_text(record.get("text"))
        url = clean_text(record.get("hostedUrl"))
        if not title or not url:
            return None
        categories = record.get("categories") if isinstance(record.get("categories"), dict) else {}
        description = record.get("descriptionPlain") or record.get("description")
        return {
            "source_id": spec.source_id,
            "source_type": spec.source_type,
            "source_job_id": source_job_id(spec, record.get("id")),
            "source_instance": spec.instance_id,
            "source_url": spec.endpoint or f"lever://{spec.account}",
            "canonical_url": url,
            "url": url,
            "employer": spec.employer or spec.account,
            "title": title,
            "location": clean_text(categories.get("location")),
            "description": html_to_text(description),
            "published_at": None,
            "updated_at": None,
            "valid_through": None,
            "employment_type": clean_text(categories.get("commitment")),
            "salary": record.get("salaryRange") if isinstance(record.get("salaryRange"), dict) else None,
            "listing_language": spec.listing_language,
            "apply_url": clean_text(record.get("applyUrl")) or url,
            "remote": True if clean_text(record.get("workplaceType")) == "remote" else None,
            "workplace_type": clean_text(record.get("workplaceType")),
            "source_metadata": {
                "provider": "lever",
                # createdAt is not independently confirmed original-publication
                # evidence; preserve for reviewer provenance only.
                "provider_created_at": record.get("createdAt"),
                "original_publication_unverified": True,
                "api_region": str(spec.options.get("api_region", "global")).casefold(),
                "provider_job_id": record.get("id"),
                "team": categories.get("team"),
                "department": categories.get("department"),
                "all_locations": categories.get("allLocations"),
                "country": record.get("country"),
                "workplace_type": record.get("workplaceType"),
            },
        }
