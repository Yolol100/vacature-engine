"""Read-only exact Himalayas job API lookup, never proof of the employer.

Himalayas explicitly documents the public per-job JSON endpoint as the
supported way to check a currently listed job. Its web detail pages are
protected from automation. The API's applicationLink must remain the
provider-supplied application route; first-party ATS URLs are evidence only.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .ats_resolver import resolve_ats_url
from .board_ats_discovery import _authorized_board_role

_API_PREFIX = "https://himalayas.app/jobs/api"
_MAX_JSON_BYTES = 256 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch_job_json(url: str) -> tuple[int, dict[str, Any] | None]:
    """Only called with the exact constructed official Himalayas API endpoint."""
    request = Request(
        url, headers={
            "User-Agent": "Webactueel-Vacature-Verification/0.1",
            "Accept": "application/json",
        }, method="GET",
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=8) as response:
            if "json" not in response.headers.get("Content-Type", "").lower():
                return int(response.status), None
            raw = response.read(_MAX_JSON_BYTES + 1)
            if len(raw) > _MAX_JSON_BYTES:
                return int(response.status), None
            parsed = json.loads(raw.decode("utf-8"))
            return int(response.status), parsed if isinstance(parsed, dict) else None
    except HTTPError as exc:
        return int(exc.code), None
    except (URLError, TimeoutError, OSError, ValueError, UnicodeError):
        return 0, None


def _same(value: object, expected: object) -> bool:
    if not isinstance(value, str) or not isinstance(expected, str):
        return False
    normalize = lambda item: " ".join(item.casefold().replace("-", " ").split())
    return bool(normalize(value)) and normalize(value) == normalize(expected)


def check_himalayas_job_api(
    row: dict[str, Any], *, active_ids: set[str],
    fetch_json=None,
) -> dict[str, Any]:
    """Compare a board-provided exact role against its public current-status API.

    This source status remains discovery evidence. Never infer original
    publication date, employer legal work rights or final application fit.
    """
    result: dict[str, Any] = {
        "board_api_checked": False,
        "board_api_http_status": None,
        "board_api_status": "not_himalayas",
        "provider_application_url": None,
        "provider_location_hint": None,
        "provider_ats_link_hint": None,
        "provider_last_updated_at": None,
    }
    board_url = _authorized_board_role(row, active_ids)
    if not board_url or urlsplit(board_url).hostname != "himalayas.app":
        return result
    if not isinstance(row.get("title"), str) or not row["title"].strip():
        return result
    if not isinstance(row.get("employer"), str) or not row["employer"].strip():
        return result
    split = urlsplit(board_url)
    endpoint = _API_PREFIX + split.path
    result["board_api_checked"] = True
    fetch = fetch_json or _fetch_job_json
    try:
        status, payload = fetch(endpoint)
    except Exception:
        status, payload = 0, None
    result["board_api_http_status"] = status
    if status == 410:
        result["board_api_status"] = "provider_reports_closed"
        return result
    if status != 200 or not isinstance(payload, dict):
        result["board_api_status"] = "provider_status_unknown"
        return result
    job = payload.get("job")
    if not isinstance(job, dict):
        result["board_api_status"] = "provider_schema_missing_job"
        return result
    if (not _same(job.get("title"), row["title"])
            or not _same(job.get("companyName"), row["employer"])
            or job.get("guid") != board_url):
        result["board_api_status"] = "provider_role_identity_mismatch"
        return result
    result["board_api_status"] = "active_provider_listing_not_official"
    restrictions = job.get("locationRestrictions")
    if isinstance(restrictions, list) and all(isinstance(i, dict) for i in restrictions):
        names = [x.get("name") for x in restrictions]
        if all(isinstance(x, str) and x.strip() for x in names):
            result["provider_location_hint"] = names if names else ["Worldwide"]
    result["provider_last_updated_at"] = job.get("pubDate")
    application_url = job.get("applicationLink")
    if isinstance(application_url, str) and len(application_url) <= 2048:
        try:
            parts = urlsplit(application_url)
            if (parts.scheme == "https" and parts.hostname
                    and not parts.username and not parts.password
                    and parts.port in (None, 443)):
                # Keep the original unchanged to respect provider terms.
                result["provider_application_url"] = application_url
                if resolve_ats_url(application_url):
                    result["provider_ats_link_hint"] = application_url
        except ValueError:
            pass
    return result
