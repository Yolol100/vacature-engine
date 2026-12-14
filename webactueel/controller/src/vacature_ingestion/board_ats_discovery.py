"""Find *hints* for first-party ATS role links inside a bounded board job page.

This is not employer verification. Only specifically registered discovery
providers and their exact role-detail URLs can be fetched. A single distinct
role link on an active ATS tenant is needed to continue first-party checking.
Never follow redirects or trust an HTML instruction to change application state.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit, urlunsplit

from vacature_engine.observations import is_role_specific_vacancy_url
from .ats_resolver import resolve_ats_url
from .normalize import normalize_canonical_url

# A successful fetch for a different hostname is never authorized by an
# aggregator's freeform URL. These are exact hosts/paths of existing sources.
_BOARD_ROLE_SOURCES = {
    "himalayas": ("himalayas.app", re.compile(r"/companies/[^/]+/jobs/[^/]+/?$", re.I)),
    "remotejobs-org": ("remotejobs.org", re.compile(r"/remote-jobs/[^/]+/?$", re.I)),
    "wordpress-jobs": ("jobs.wordpress.net", re.compile(r"/job/[^/]+/?$", re.I)),
}


def _authorized_board_role(row: dict[str, Any], active_ids: set[str]) -> str | None:
    sid = row.get("source_id")
    if not isinstance(sid, str) or sid not in active_ids:
        return None
    value = row.get("canonical_url") or row.get("url")
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        split = urlsplit(value)
        setting = _BOARD_ROLE_SOURCES.get(sid)
        if setting is None and sid == "google-jobs":
            # A sanctioned Google hit may point at an active, separately
            # registered board. The Google source cannot activate the board.
            setting = next((
                spec for board_id, spec in _BOARD_ROLE_SOURCES.items()
                if board_id in active_ids and split.hostname == spec[0]
            ), None)
        if (setting is None or split.scheme != "https"
                or split.hostname != setting[0]
                or split.username or split.password or split.port not in (None, 443)
                or not setting[1].fullmatch(split.path)):
            return None
    except ValueError:
        return None
    return urlunsplit(("https", setting[0], split.path, "", ""))


class _BoardLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in {"a", "form"} or len(self.hrefs) >= 400:
            return
        details = dict(attrs)
        url = details.get("href" if tag == "a" else "action")
        if isinstance(url, str) and 0 < len(url) <= 2048:
            self.hrefs.append(url)


def _exact_ats_role_url(value: str, *, board_url: str, active_ids: set[str]) -> str | None:
    if value.startswith(("javascript:", "mailto:", "data:", "#")):
        return None
    candidate = normalize_canonical_url(urljoin(board_url, value))
    if not candidate or len(candidate) > 2048:
        return None
    try:
        parts = urlsplit(candidate)
        if parts.scheme != "https" or parts.username or parts.password or parts.port not in (None, 443):
            return None
        # Some ATS forms use /apply below the exact role ID. Remove only
        # that well-defined suffix before comparing unique job identities.
        path = parts.path.rstrip("/")
        if path.casefold().endswith(("/apply", "/application")):
            path = path.rsplit("/", 1)[0]
            candidate = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    except ValueError:
        return None
    resolved = resolve_ats_url(candidate)
    if not resolved or resolved["provider"] not in active_ids:
        return None
    if not is_role_specific_vacancy_url(candidate):
        return None
    # Do not fetch the hint here: the caller must apply the stronger tenant
    # and source identity checks before requesting the ATS page.
    return candidate


def resolve_board_role_link(row: dict[str, Any], *, active_ids: set[str],
                            fetch_html: Callable[[str], tuple[int, str | None]]) -> dict[str, Any]:
    """Read one approved job detail; return a unique ATS hint or explicit unknown."""
    report: dict[str, Any] = {
        "board_page_checked": False,
        "board_http_status": None,
        "board_resolution_status": "not_an_approved_board_role",
        "official_role_url": None,
    }
    board_url = _authorized_board_role(row, active_ids)
    if board_url is None:
        return report
    # Without an employer and title, a random ATS link is particularly easy
    # to misattribute. Preserve the jobboard record but do not turn it official.
    if not isinstance(row.get("title"), str) or not row["title"].strip():
        return report
    if not isinstance(row.get("employer"), str) or not row["employer"].strip():
        return report
    report["board_page_checked"] = True
    try:
        status, html = fetch_html(board_url)
    except Exception:
        status, html = 0, None
    report["board_http_status"] = status
    if status != 200 or not isinstance(html, str):
        report["board_resolution_status"] = "board_html_unavailable"
        return report
    links = _BoardLinks()
    try:
        links.feed(html)
    except (ValueError, AssertionError):
        report["board_resolution_status"] = "board_html_invalid"
        return report
    distinct = {
        hint for value in links.hrefs
        if (hint := _exact_ats_role_url(
            value, board_url=board_url, active_ids=active_ids
        )) is not None
    }
    if not distinct:
        report["board_resolution_status"] = "no_exact_approved_ats_link"
    elif len(distinct) > 1:
        report["board_resolution_status"] = "ambiguous_official_role_links"
    else:
        report["board_resolution_status"] = "single_exact_ats_link_unverified"
        report["official_role_url"] = next(iter(distinct))
    return report
