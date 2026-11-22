"""Bounded read-only Recruitee public tenant offers feed.

A public JSON endpoint is not a warrant to crawl arbitrary company domains.
The provider may require authentication in the future; 401/403 is BLOCKED.
Only exact first-party tenant job paths can become canonical observations.
"""
from __future__ import annotations

import ipaddress
import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

from .base import Adapter, source_job_id
from ..http import FetchError
from ..models import SourceSpec
from ..normalize import clean_text, html_to_text

_TENANT = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_ROLE_PATH = re.compile(r"^/o/[a-z0-9][a-z0-9-]{0,160}/?$")
_MAX_BYTES = 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def _get_public_tenant_offers(endpoint: str) -> Any:
    """Never redirect, send a token or retry an auth/rate-limit rejection."""
    request = Request(
        endpoint, method="GET", headers={
            "Accept": "application/json",
            "User-Agent": "Webactueel-Vacature-Verification/0.1",
        },
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=8) as response:
            if "json" not in response.headers.get("Content-Type", "").lower():
                raise FetchError("malformed_result", "Recruitee feed is not JSON")
            body = response.read(_MAX_BYTES + 1)
            if len(body) > _MAX_BYTES:
                raise FetchError("response_too_large", "Recruitee feed exceeds 1 MiB")
            payload = json.loads(body.decode("utf-8"))
            if not isinstance(payload, dict):
                raise FetchError("malformed_result", "Recruitee JSON root must be object")
            return payload
    except HTTPError as exc:
        category = ("blocked_or_auth_required" if exc.code in (401, 403) else
                    "rate_limited" if exc.code == 429 else "http_error")
        raise FetchError(category, f"Recruitee HTTP {exc.code}", status=exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise FetchError("timeout_or_network", "Recruitee public feed unavailable") from exc
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise FetchError("malformed_result", "Recruitee public feed invalid JSON") from exc


def _allowed_host(spec: SourceSpec) -> str | None:
    if spec.source_id != "recruitee" or not _TENANT.fullmatch(spec.account):
        return None
    host = spec.account + ".recruitee.com"
    custom = spec.options.get("authorized_careers_host")
    if custom is None:
        return host
    # Never trust a provider-returned custom hostname without a separate,
    # explicitly curated employer source and fixed host-to-tenant binding.
    source_id = spec.options.get("registry_source_id")
    if (not isinstance(custom, str)
            or not isinstance(source_id, str) or not source_id.startswith("company-")
            or not spec.employer
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{2,240}", custom)
            or "." not in custom or custom.endswith((".local", ".internal", ".localhost", ".test", ".example"))):
        return None
    try:
        ipaddress.ip_address(custom)
    except ValueError:
        pass
    else:
        return None
    return custom


def _role_link(value: Any, *, host: str) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.hostname != host
                or parsed.username or parsed.password
                or parsed.port not in (None, 443)
                or parsed.query or parsed.fragment
                or not _ROLE_PATH.fullmatch(parsed.path)):
            return None
        return "https://" + host + parsed.path.rstrip("/")
    except ValueError:
        return None


class RecruiteeAdapter(Adapter):
    """Provider-wide fetch is only allowed for an explicitly configured tenant.

    Filtering/normalization is partial; never treat absent jobs as closed.
    """
    name = "recruitee"
    complete_snapshot = False

    def fetch(self, client: Any, spec: SourceSpec) -> list[dict[str, Any]]:
        if (spec.source_id != "recruitee" or spec.source_type != "ats"
                or not _TENANT.fullmatch(spec.account)
                or spec.endpoint is not None or not isinstance(spec.options, dict)
                or set(spec.options) - {"authorized_careers_host", "registry_source_id"}):
            raise ValueError("Recruitee needs approved tenant slug, no endpoint override")
        if _allowed_host(spec) is None:
            raise ValueError("Custom Recruitee host requires pinned active company and employer")
        endpoint = f"https://{spec.account}.recruitee.com/api/offers/"
        payload = _get_public_tenant_offers(endpoint)
        offers = payload.get("offers")
        if not isinstance(offers, list):
            raise ValueError("Recruitee payload missing offers list")
        return [item for item in offers if isinstance(item, dict)][:spec.max_jobs]

    def normalize_record(self, record: dict[str, Any],
                         spec: SourceSpec, now: str) -> dict[str, Any] | None:
        host = _allowed_host(spec)
        if host is None:
            return None
        role_url = _role_link(record.get("careers_url"), host=host)
        if role_url is None:
            # Custom employer domain not explicitly pinned: do not promote it
            # even if the official Recruitee tenant API happens to emit it.
            return None
        role_id = record.get("id")
        if isinstance(role_id, bool) or not isinstance(role_id, (int, str)):
            return None
        role_id = clean_text(str(role_id), max_chars=120)
        title = clean_text(record.get("title"))
        company = clean_text(record.get("company_name"))
        if not role_id or not title or not company:
            return None
        if spec.employer and " ".join(company.casefold().split()) != " ".join(spec.employer.casefold().split()):
            return None

        application_url = record.get("careers_apply_url")
        apply = role_url
        if isinstance(application_url, str):
            try:
                parts = urlsplit(application_url)
                role_path = urlsplit(role_url).path
                if (parts.scheme == "https" and parts.hostname == host
                        and parts.port in (None, 443)
                        and not parts.username and not parts.password
                        and not parts.query and not parts.fragment
                        and parts.path.rstrip("/") == role_path + "/c/new"):
                    apply = application_url
            except ValueError:
                pass

        # Provider 'remote' and 'published_at' are context hints; first-party
        # employer role text and NL hiring policy remain separate hard gates.
        remote = True if record.get("remote") is True and record.get("hybrid") is not True else None
        location = record.get("location")
        if isinstance(location, dict):
            location = location.get("name") or location.get("city")
        return {
            "source_id": spec.source_id,
            "source_type": spec.source_type,
            "source_job_id": source_job_id(spec, role_id),
            "source_instance": spec.instance_id,
            "source_url": f"https://{spec.account}.recruitee.com/api/offers/",
            "canonical_url": role_url,
            "url": role_url,
            "employer": spec.employer or company,
            "title": title,
            "location": clean_text(location),
            "description": html_to_text(record.get("description")) or clean_text(record.get("description")),
            "published_at": clean_text(record.get("published_at")),
            "updated_at": clean_text(record.get("updated_at")),
            "valid_through": clean_text(record.get("close_at")),
            "employment_type": clean_text(record.get("employment_type_code")),
            "salary": None,
            "listing_language": spec.listing_language,
            "apply_url": apply,
            "remote": remote,
            "workplace_type": "remote" if remote else None,
            "source_metadata": {
                "provider": "recruitee", "provider_job_id": role_id,
                "tenant": spec.account, "custom_host_pinned": host != spec.account+".recruitee.com",
                "provider_remote_claim": record.get("remote") is True,
                "provider_hybrid_claim": record.get("hybrid") is True,
            },
        }
