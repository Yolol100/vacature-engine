"""Read-only Breezy public career-board listing; no API key or token required.

Public cards provide title, location/workplace hints and a provider type label.
They do not prove an original employer publication date or regular employee
contract; those remain unknown until the exact employer role page is reviewed.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

from .base import Adapter, source_job_id
from ..http import FetchError
from ..models import SourceSpec
from ..normalize import clean_text

_TENANT = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
_ROLE_PATH = re.compile(r"^/p/([a-f0-9]{12})-([a-z0-9][a-z0-9-]{0,180})/?$")
_MAX_BYTES = 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def _public_role_url(value: Any, *, host: str) -> tuple[str, str] | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.hostname != host
                or parsed.username or parsed.password
                or parsed.port not in (None, 443)
                or parsed.query or parsed.fragment):
            return None
        match = _ROLE_PATH.fullmatch(parsed.path)
        if not match:
            return None
        return "https://" + host + parsed.path.rstrip("/"), match.group(1)
    except ValueError:
        return None


class _BoardParser(HTMLParser):
    """Extract exact first-party /p/ role links from public Breezy cards."""

    def __init__(self, base_url: str, host: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.host = host
        self._li_depth = 0
        self._card: dict[str, Any] | None = None
        self._anchor: dict[str, Any] | None = None
        self.jobs: list[dict[str, Any]] = []
        self._seen_ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "li":
            if self._li_depth == 0:
                self._card = {"text": [], "links": []}
            self._li_depth += 1
        if tag == "a" and self._li_depth and values.get("href"):
            self._anchor = {"href": values["href"], "text": [], "heading": [], "heading_depth": 0}
        elif tag == "h2" and self._anchor is not None:
            self._anchor["heading_depth"] += 1

    def handle_data(self, data: str) -> None:
        if self._card is not None:
            self._card["text"].append(data)
        if self._anchor is not None:
            self._anchor["text"].append(data)
            if self._anchor["heading_depth"]:
                self._anchor["heading"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "h2" and self._anchor is not None and self._anchor["heading_depth"]:
            self._anchor["heading_depth"] -= 1
        if tag == "a" and self._anchor is not None:
            if self._card is not None:
                self._card["links"].append(self._anchor)
            self._anchor = None
        if tag == "li" and self._li_depth:
            self._li_depth -= 1
            if self._li_depth == 0 and self._card is not None:
                card_text = clean_text(" ".join(self._card["text"]))
                for link in self._card["links"]:
                    absolute = urljoin(self.base_url, str(link["href"]))
                    accepted = _public_role_url(absolute, host=self.host)
                    title = clean_text(" ".join(link["heading"]) or " ".join(link["text"]))
                    if accepted and title:
                        role_url, job_id = accepted
                        if job_id in self._seen_ids:
                            continue
                        self._seen_ids.add(job_id)
                        employment = re.search(r"\b(Full-Time|Part-Time|Contract|Other|Internship)\b", card_text, re.I)
                        self.jobs.append({
                            "id": job_id,
                            "title": title,
                            "url": role_url,
                            "location": card_text,
                            "employment_type": employment.group(1) if employment else None,
                        })
                self._card = None


def _get_public_board_html(url: str) -> str:
    """Fetch one public listing page; never redirect, authenticate or retry."""
    request = Request(url, method="GET", headers={
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
        "User-Agent": "Webactueel-Vacature-Verification/0.1",
    })
    try:
        with build_opener(_NoRedirect()).open(request, timeout=8) as response:
            content_type = response.headers.get("Content-Type", "").lower()
            if "html" not in content_type:
                raise FetchError("malformed_result", "Breezy public board is not HTML")
            body = response.read(_MAX_BYTES + 1)
            if len(body) > _MAX_BYTES:
                raise FetchError("response_too_large", "Breezy public board exceeds 1 MiB")
            return body.decode("utf-8")
    except HTTPError as exc:
        category = ("blocked_or_auth_required" if exc.code in (401, 403) else
                    "rate_limited" if exc.code == 429 else "http_error")
        raise FetchError(category, f"Breezy public board HTTP {exc.code}", status=exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise FetchError("timeout_or_network", "Breezy public board unavailable") from exc
    except UnicodeError as exc:
        raise FetchError("malformed_result", "Breezy public board is not UTF-8") from exc


class BreezyAdapter(Adapter):
    """Public Breezy tenant board; intentionally not a complete snapshot."""

    name = "breezy"
    complete_snapshot = False

    def _board_url(self, spec: SourceSpec) -> str:
        if (spec.source_id != "breezy" or spec.source_type != "ats"
                or not _TENANT.fullmatch(spec.account)
                or spec.endpoint is not None
                or not isinstance(spec.options, dict) or spec.options):
            raise ValueError("Breezy needs an approved tenant slug and public board route")
        return "https://" + spec.account + ".breezy.hr/"

    def fetch(self, client: Any, spec: SourceSpec) -> list[dict[str, Any]]:
        board_url = self._board_url(spec)
        host = spec.account + ".breezy.hr"
        html = _get_public_board_html(board_url)
        parser = _BoardParser(board_url, host)
        parser.feed(html)
        return parser.jobs[:spec.max_jobs]

    def normalize_record(self, record: dict[str, Any], spec: SourceSpec,
                         now: str) -> dict[str, Any] | None:
        board_url = self._board_url(spec)
        host = spec.account + ".breezy.hr"
        accepted = _public_role_url(record.get("url"), host=host)
        title = clean_text(record.get("title"))
        job_id = clean_text(record.get("id"), max_chars=100)
        if not accepted or not title or not job_id or accepted[1] != job_id:
            return None
        canonical, _ = accepted
        location = clean_text(record.get("location"))
        remote = True if location and "remote" in location.casefold() else None
        employment = clean_text(record.get("employment_type"))
        return {
            "source_id": spec.source_id,
            "source_type": spec.source_type,
            "source_job_id": source_job_id(spec, job_id),
            "source_instance": spec.instance_id,
            "source_url": board_url,
            "canonical_url": canonical,
            "url": canonical,
            "employer": spec.employer or spec.account,
            "title": title,
            "location": location,
            "description": None,
            "published_at": None,
            "updated_at": None,
            "valid_through": None,
            "employment_type": employment,
            "salary": None,
            "listing_language": spec.listing_language,
            "apply_url": canonical,
            "remote": remote,
            "workplace_type": "remote" if remote else None,
            "source_metadata": {
                "provider": "breezy",
                "provider_job_id": job_id,
                "public_board": True,
                "original_publication_date_verified": False,
                "regular_employee_verified": False,
            },
        }
