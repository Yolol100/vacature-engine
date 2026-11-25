from __future__ import annotations

from itertools import islice
from typing import Any, Iterable
from urllib.parse import quote

from .base import Adapter, NormalizedBatch, source_job_id
from ..models import SourceSpec
from ..normalize import clean_text, html_to_text, normalize_canonical_url


class AshbyAdapter(Adapter):
    name = "ashby"

    def fetch(self, client: Any, spec: SourceSpec) -> list[dict[str, Any]]:
        endpoint = spec.endpoint or f"https://api.ashbyhq.com/posting-api/job-board/{quote(spec.account)}?includeCompensation=true"
        payload = client.get_json(endpoint)
        if not isinstance(payload, dict) or "jobs" not in payload:
            raise ValueError("Ashby response is missing the jobs collection")
        jobs = payload["jobs"]
        if not isinstance(jobs, list):
            raise ValueError("Ashby payload jobs must be a list")
        return jobs[: spec.max_jobs]

    def normalize_batch(
        self, records: Iterable[dict[str, Any]], spec: SourceSpec, now: str | None = None,
    ) -> NormalizedBatch:
        # Missing content in a listed row is not evidence that the role has closed.
        eligible = []
        quarantined = 0
        for record in islice(records, spec.max_jobs):
            if isinstance(record, dict) and record.get("isListed") is False:
                continue
            if not isinstance(record, dict) or not self._has_listing_identity(record):
                quarantined += 1
                continue
            eligible.append(record)
        batch = super().normalize_batch(eligible, spec, now)
        batch.quarantine_count += quarantined
        return batch

    @staticmethod
    def _has_listing_identity(record: dict[str, Any]) -> bool:
        title, url = record.get("title"), record.get("jobUrl")
        return (
            isinstance(title, str)
            and bool(clean_text(title))
            and isinstance(url, str)
            and bool(normalize_canonical_url(clean_text(url)))
        )

    def normalize_record(self, record: dict[str, Any], spec: SourceSpec, now: str) -> dict[str, Any] | None:
        if record.get("isListed") is False or not self._has_listing_identity(record):
            return None
        title = clean_text(record.get("title"))
        url = clean_text(record.get("jobUrl"))
        compensation = record.get("compensation") if isinstance(record.get("compensation"), dict) else None
        salary = None
        if compensation:
            salary = {
                "summary": compensation.get("scrapeableCompensationSalarySummary") or compensation.get("compensationTierSummary"),
                "components": compensation.get("summaryComponents"),
            }
        # Ashby's isRemote=True also covers HYBRID vacancies.  Only a
        # workplaceType of Remote proves the fully-remote part of eligibility.
        workplace_type = clean_text(record.get("workplaceType"))
        workplace_norm = (workplace_type or "").casefold()
        fully_remote = (True if workplace_norm == "remote" else
                        False if workplace_norm in {"hybrid", "onsite"} else None)
        reported_remote = record.get("isRemote") if isinstance(record.get("isRemote"), bool) else None
        return {
            "source_id": spec.source_id,
            "source_type": spec.source_type,
            "source_job_id": source_job_id(spec, record.get("id")),
            "source_instance": spec.instance_id,
            "source_url": spec.endpoint or f"ashby://{spec.account}",
            "canonical_url": url,
            "url": url,
            "employer": spec.employer or spec.account,
            "title": title,
            "location": clean_text(record.get("location")),
            "description": clean_text(record.get("descriptionPlain")) or html_to_text(record.get("descriptionHtml")),
            "published_at": clean_text(record.get("publishedAt")),
            "updated_at": None,
            "valid_through": None,
            "employment_type": clean_text(record.get("employmentType")),
            "salary": salary,
            "listing_language": spec.listing_language,
            "apply_url": clean_text(record.get("applyUrl")) or url,
            "remote": fully_remote,
            "workplace_type": workplace_type,
            "source_metadata": {
                "provider": "ashby",
                "reported_is_remote": reported_remote,
                "date_semantics": "last_published_not_original",
                "provider_last_published_at": clean_text(record.get("publishedAt")),
                "department": record.get("department"),
                "team": record.get("team"),
                "is_listed": record.get("isListed"),
                "secondary_locations": record.get("secondaryLocations"),
                "address": record.get("address"),
            },
        }
