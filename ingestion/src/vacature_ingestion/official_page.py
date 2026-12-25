"""Bounded, read-only official ATS page evidence; never a new discovery source.

Only static recognized ATS tenant hosts can be requested. Redirects are rejected
(including cross-host redirects) and the response is capped. No login,
submission, browser execution, tokens or candidate data are sent.
"""
from __future__ import annotations

import json
import hashlib
import re
from datetime import date
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from typing import Any

from vacature_engine.observations import is_role_specific_vacancy_url
from vacature_engine.structured import jobposting_signals
from .ats_resolver import resolve_ats_url
from .normalize import LISTING_TEXT_BYTES
from .board_ats_discovery import resolve_board_role_link
from .himalayas_job_check import check_himalayas_job_api

_STATIC_ATS_HOSTS = {
    "ashby": {"jobs.ashbyhq.com"},
    "greenhouse": {"boards.greenhouse.io", "job-boards.greenhouse.io",
                   "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"},
    "lever": {"jobs.lever.co", "jobs.eu.lever.co"},
    "workable": {"apply.workable.com"},
}
# Modern first-party ATS pages can exceed 512 KiB (Lever observed 730,110 bytes).
# Keep a strict 1 MiB response cap; no redirects or arbitrary hosts allowed.
_LIMIT = 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


class _Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.language: str | None = None
        self._json_active = False
        self._scripts: list[str] = []
        self._buffer: list[str] = []
        self._visible: list[str] = []
        self._hidden_depth = 0
        self._disabled_fieldset_depth = 0
        self._visibility_stack: list[tuple[str, bool, bool]] = []
        self.application_form_detected = False
        self.application_form_with_candidate_fields = False
        self._form_depth = 0
        self._form_email = False
        self._form_submit = False
        self._form_candidate = False

    def handle_starttag(self, tag, attrs):
        info = dict(attrs)
        style = re.sub(r"\s+", "", str(info.get("style") or "").casefold())
        hidden = (tag in {"script", "style", "noscript", "template"}
                  or "hidden" in info or str(info.get("aria-hidden") or "").casefold() == "true"
                  or "display:none" in style or "visibility:hidden" in style)
        disabled_fieldset = tag == "fieldset" and "disabled" in info
        void = tag in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
        if not void:
            self._visibility_stack.append((tag, hidden, disabled_fieldset))
            self._hidden_depth += int(hidden)
            self._disabled_fieldset_depth += int(disabled_fieldset)
        if tag == "html" and self.language is None:
            language = info.get("lang")
            if isinstance(language, str):
                norm = language.strip().casefold().split("-")[0]
                self.language = norm if norm in {"en", "nl", "de", "fr", "es", "pt"} else None
        if tag == "form" and not self._hidden_depth:
            self._form_depth += 1
            self._form_email = False
            self._form_submit = False
            self._form_candidate = False
        elif (self._form_depth and not self._hidden_depth and not hidden
              and not self._disabled_fieldset_depth and "disabled" not in info):
            field_type = str(info.get("type") or "").casefold()
            field_name = str(info.get("name") or "").casefold()
            if tag == "input" and field_type != "hidden" and (field_type == "file" or field_name in {
                "first_name", "firstname", "last_name", "lastname", "full_name", "fullname", "resume", "cv",
            }):
                self._form_candidate = True
            if tag == "input" and field_type != "hidden" and (field_type == "email" or field_name in {"email", "email_address"}):
                self._form_email = True
            if ((tag == "input" and field_type == "submit")
                    or (tag == "button" and field_type in {"submit", ""})):
                self._form_submit = True
        if tag == "script" and info.get("type", "").casefold() == "application/ld+json":
            self._json_active = True
            self._buffer = []

    def handle_data(self, data):
        if self._json_active:
            if sum(len(x) for x in self._buffer) < 100_000:
                self._buffer.append(data)
        elif not self._hidden_depth and sum(len(x) for x in self._visible) < 100_000:
            self._visible.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._json_active:
            self._json_active = False
            snippet = "".join(self._buffer)
            if len(snippet) <= 100_000 and len(self._scripts) < 12:
                self._scripts.append(snippet)
            self._buffer = []
        if tag == "form" and self._form_depth:
            self.application_form_detected |= self._form_email and self._form_submit
            self.application_form_with_candidate_fields |= (
                self._form_email and self._form_submit and self._form_candidate
            )
            self._form_depth -= 1
        for index in range(len(self._visibility_stack) - 1, -1, -1):
            if self._visibility_stack[index][0] == tag:
                self._hidden_depth -= sum(hidden for _, hidden, _ in self._visibility_stack[index:])
                self._disabled_fieldset_depth -= sum(
                    disabled for _, _, disabled in self._visibility_stack[index:]
                )
                del self._visibility_stack[index:]
                break


def _jobposting_nodes(value: Any):
    if isinstance(value, list):
        for item in value:
            yield from _jobposting_nodes(item)
    elif isinstance(value, dict):
        type_value = value.get("@type")
        if (type_value == "JobPosting" or
                isinstance(type_value, list) and "JobPosting" in type_value):
            yield value
        graph = value.get("@graph")
        if isinstance(graph, list):
            yield from _jobposting_nodes(graph)


def _identity_text(value: str) -> str:
    # Equivalent typographic dash separators occur in actual employer H1s
    # versus JSON-LD. Preserve every other character and word boundary.
    return " ".join(re.sub(r"[-\u2010\u2011\u2012\u2013\u2014\u2015]", " ",
                           value.casefold()).split())


def _matches_identity(signals: dict[str, Any], title: str, employer: str) -> bool:
    posted_title = signals.get("title")
    org = signals.get("hiring_organization")
    if not isinstance(posted_title, str) or not isinstance(org, str):
        return False
    a, b = _identity_text(posted_title), _identity_text(title)
    if a != b:
        return False
    company, expected = _identity_text(org), _identity_text(employer)
    return company == expected


def extract_ats_page_signals(html: str, *, title: str, employer: str, today: date,
                             include_visible_text: bool = False) -> dict[str, Any]:
    """Read only matching first-party JSON-LD; schema alone is not a hiring proof."""
    parser = _Markup()
    parser.feed(html[:_LIMIT])
    return _parsed_role_signals(parser, title=title, employer=employer, today=today,
                                include_visible_text=include_visible_text,
                                input_truncated=len(html) > _LIMIT)


def _parsed_role_signals(parser, *, title, employer, today,
                         include_visible_text=False, input_truncated=False):
    text_fields = {}
    if include_visible_text:
        # Reuse the very same parse. This is page text (including possible
        # navigation/boilerplate), not proof of a complete role description.
        chunks = [" ".join(part.split()) for part in parser._visible]
        data = "\n".join(part for part in chunks if part).encode("utf-8", errors="replace")
        clipped = (input_truncated or sum(map(len, parser._visible)) >= 100_000
                   or len(data) > LISTING_TEXT_BYTES)
        text = data[:LISTING_TEXT_BYTES].decode("utf-8", errors="ignore")
        text_fields = {"page_text": text, "page_text_status": "truncated" if clipped else
                       "visible_page_text" if text else "missing",
                       "page_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    matching: list[dict[str, Any]] = []
    for script in parser._scripts:
        try:
            obj = json.loads(script)
        except (ValueError, TypeError):
            continue
        for node in _jobposting_nodes(obj):
            signals = jobposting_signals(node, today=today)
            if signals["is_job_posting"] and _matches_identity(signals, title, employer):
                matching.append(signals)
    if len(matching) != 1:
        # Multiple conflicting JobPosting records cannot be picked arbitrarily.
        return {"page_language": parser.language, "structured": None,
                "status": "no_unique_matching_first_party_jobposting", **text_fields}
    # Search Central requires structured facts to match visible page content.
    # Script/meta/hidden text must never by itself establish a real opening.
    visible = _identity_text(" ".join(parser._visible))
    expected = _identity_text(title)
    if not expected or expected not in visible:
        return {"page_language": parser.language, "structured": None,
                "status": "structured_role_not_visible_on_page", **text_fields}
    return {"page_language": parser.language, "structured": matching[0],
            "status": "matching_first_party_jobposting", **text_fields}


def _same_exact_role_application(role_url: str, application_url: str, *,
                                 provider: str, account: str) -> bool:
    """Reject a form belonging to a different ATS job, including shared hosts."""
    job_path = urlsplit(role_url).path.rstrip("/")
    apply_path = urlsplit(application_url).path.rstrip("/")
    if apply_path in {job_path, job_path + "/apply", job_path + "/application"}:
        return True
    # Recruitee links to a candidate form via '/o/<role>/c/new'.
    if (provider == "recruitee" and job_path.startswith("/o/")
            and apply_path == job_path + "/c/new"):
        return True
    # Jobylon's documented public feed connects these two exact job-ID paths.
    return (
        provider == "jobylon-ats"
        and re.fullmatch(r"/jobs/" + re.escape(account) + r"-[a-z0-9-]+", job_path) is not None
        and apply_path == "/applications/jobs/" + account + "/create"
    )


def _trusted_tenant_url(url: Any, *, provider: str, account: str) -> bool:
    """An arbitrary Google/board URL cannot become official by hostname alone."""
    if not isinstance(url, str):
        return False
    # A role-specific ATS application route may end in /apply. Confirm it is
    # nested below a concrete job ID, not a generic tenant-wide form.
    candidate = url
    if not is_role_specific_vacancy_url(candidate):
        try:
            suffix = urlsplit(url).path.rstrip("/")
            segments = [p.casefold() for p in suffix.split("/") if p]
            if (not suffix.endswith("/apply") or len(segments) < 3
                    or segments[-2] in {"jobs", "job", "careers", "apply", "applications"}):
                return False
            candidate = url[:url.rfind("/apply")]
        except ValueError:
            return False
        if not is_role_specific_vacancy_url(candidate):
            return False
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
            return False
        host = (parsed.hostname or "").casefold()
        parts = [unquote(p).casefold() for p in parsed.path.split("/") if p]
        tenant = account.casefold()
        if provider == "talentlyft-ats":
            # Official TalentLyft public tenant page; not its private REST
            # API. Exact '/jobs/<role>' or '<brand>/jobs/<role>' only.
            # Some employers host a branded subsection below their tenant.
            # The public form is typically embedded on the exact role page.
            return (
                host == tenant + ".talentlyft.com"
                and not parsed.query and not parsed.fragment
                and len(parts) in {2, 3} and parts[-2] == "jobs"
                and all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,160}", part)
                        for part in parts)
            )
        if provider == "recruitee":
            # No generic tenant/listing pages and no cross-tenant application.
            # Recruitee's Careers Site API introduces mandatory token auth
            # in 2027; these are exact public career ROLE pages, not the API.
            return (host == tenant + ".recruitee.com"
                    and not parsed.query and not parsed.fragment
                    and len(parts) in {2, 3, 4}
                    and parts[0] == "o"
                    and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,160}", parts[1]) is not None
                    and (len(parts) == 2
                         or len(parts) == 3 and parts[2] in {"apply", "application"}
                         or len(parts) == 4 and parts[2:] == ["c", "new"]))
        if provider == "jobylon-ats":
            # A numeric job ID is not an employer identity. The employer and
            # role must still match an exact first-party visible JobPosting.
            if host != "emp.jobylon.com" or parsed.query or parsed.fragment:
                return False
            detail = (len(parts) == 2 and parts[0] == "jobs"
                      and re.fullmatch(re.escape(tenant) + r"-[a-z0-9][a-z0-9-]{0,160}", parts[1]) is not None)
            apply = parts == ["applications", "jobs", tenant, "create"]
            return detail or apply
        if provider == "personio":
            return host in {tenant + ".jobs.personio.com", tenant + ".jobs.personio.de"} and len(parts) >= 2
        if provider == "teamtailor":
            return (tenant == "servebolt" and host == "careers.servebolt.com"
                    and len(parts) == 2 and parts[0] == "jobs"
                    and re.fullmatch(r"[1-9]\d*-[a-z0-9-]+", parts[1]) is not None)
        if host not in _STATIC_ATS_HOSTS.get(provider, set()):
            return False
        return bool(parts) and parts[0] == tenant and len(parts) >= 2
    except (ValueError, UnicodeError):
        return False


def verified_source_account(row: dict[str, Any], *, active_ids: set[str]) -> tuple[str, str] | None:
    provider = row.get("source_id")
    instance = row.get("source_instance")
    metadata = row.get("source_metadata")
    if (row.get("source_type") != "ats" or provider not in active_ids
            or not isinstance(instance, str)
            or not isinstance(metadata, dict) or metadata.get("provider") != provider):
        return None
    prefix = provider + ":"
    if not instance.startswith(prefix) or not instance[len(prefix):]:
        return None
    account = instance[len(prefix):]
    if provider == "teamtailor" and (
            account != "servebolt"
            or metadata.get("registry_source_id") != "company-servebolt"
            or "company-servebolt" not in active_ids):
        return None
    if not _trusted_tenant_url(row.get("canonical_url"), provider=provider, account=account):
        return None
    if provider == "jobylon-ats" and not urlsplit(row["canonical_url"]).path.startswith("/jobs/"):
        return None
    return provider, account


def _fetch_html(url: str) -> tuple[int, str | None]:
    """No redirects/cookies/secrets; only call after ATS or board host gating."""
    opener = build_opener(_NoRedirect())
    request = Request(url, headers={
        "User-Agent": "Webactueel-Vacature-Verification/0.1",
        "Accept": "text/html,application/xhtml+xml",
    }, method="GET")
    try:
        with opener.open(request, timeout=8) as response:
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                return int(response.status), None
            data = response.read(_LIMIT + 1)
            if len(data) > _LIMIT:
                return int(response.status), None
            return int(response.status), data.decode("utf-8", errors="replace")
    except HTTPError as exc:
        return int(exc.code), None
    except (URLError, TimeoutError, ValueError, OSError):
        return 0, None


def fetch_official_page_evidence(row: dict[str, Any], *,
                                 active_ids: set[str], today: date,
                                 max_posting_age_days: int | None = None) -> dict[str, Any]:
    """Fetch the exact role; read the separate apply route only if still useful."""
    source = verified_source_account(row, active_ids=active_ids)
    report: dict[str, Any] = {"status": "unverified", "job_http_status": None,
                              "apply_http_status": None, "page_language": None,
                              "application_language": None,
                              "application_page_language": None,
                              "application_form_detected": False,
                              "structured": None}
    if source is None:
        return report
    provider, account = source
    url = row["canonical_url"]
    job_status, body = _fetch_html(url)
    report["job_http_status"] = job_status
    if job_status in (404, 410):
        report["status"] = "closed_at_exact_ats_route"
        return report
    if job_status != 200 or not body:
        return report
    markup = _Markup()
    markup.feed(body)
    # Kept in memory for exact specialist quote checks; never dumped into the
    # public review report or sent to a search provider.
    report["visible_text"] = " ".join(" ".join(markup._visible).split())
    report["job_html_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    parsed = _parsed_role_signals(markup, title=str(row.get("title") or ""),
                                  employer=str(row.get("employer") or ""), today=today)
    report["page_language"] = parsed["page_language"]
    report["structured"] = parsed["structured"]
    report["status"] = parsed["status"]
    if max_posting_age_days is not None:
        exclusion = official_page_exclusion(report, today=today,
                                            max_posting_age_days=max_posting_age_days)
        if exclusion is not None:
            # The role is already definitively outside the unchanged policy.
            # An extra form request cannot make it eligible. Missing/ambiguous
            # metadata does not use this shortcut.
            report["application_check_skipped"] = exclusion
            return report

    apply = row.get("apply_url") or url
    if not _trusted_tenant_url(apply, provider=provider, account=account):
        report["status"] = "application_route_unverified"
        return report
    # Same tenant is insufficient: the form must belong to this exact job.
    if not _same_exact_role_application(url, apply, provider=provider, account=account):
        report["status"] = "application_route_unverified"
        return report
    if apply == url:
        # Several ATS providers embed the form on the role page. Require
        # candidate fields too, so a newsletter signup does not become proof.
        if markup.application_form_with_candidate_fields:
            report["apply_http_status"] = job_status
            report["application_form_detected"] = True
            report["application_page_language"] = markup.language
            report["application_visible_text"] = report["visible_text"]
        return report
    apply_status, apply_body = _fetch_html(apply)
    report["apply_http_status"] = apply_status
    if apply_status == 200 and apply_body:
        parser = _Markup()
        parser.feed(apply_body)
        # HTML <html lang> identifies the *interface locale*, not an
        # employer instruction about which language candidates may apply in.
        # Preserve the observation separately; never treat it as permission.
        report["application_page_language"] = parser.language
        # An exact /apply route can also contain a footer signup. Apply the
        # same candidate-field gate as on an embedded application form.
        report["application_form_detected"] = parser.application_form_with_candidate_fields
        report["application_visible_text"] = " ".join(" ".join(parser._visible).split())
        report["application_html_sha256"] = hashlib.sha256(apply_body.encode("utf-8")).hexdigest()
    return report


class _DirectEmployerPage(dict):
    """In-memory evidence from explicitly supplied same-session public captures."""


class _DirectMarkup(_Markup):
    def __init__(self):
        super().__init__()
        self.links = []
        self.form_actions = []
        self.form_methods = []
        self.route_override = False
        self.headings = []
        self._heading = None
        self.jsonld_count = 0

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        info = dict(attrs)
        if tag == "script" and str(info.get("type") or "").strip().casefold() == "application/ld+json":
            self.jsonld_count += 1
        if tag == "base" or "formaction" in info or "form" in info:
            self.route_override = True
        if not self._hidden_depth:
            if tag == "h1":
                self._heading = []
            if tag == "a" and info.get("href"):
                self.links.append(info["href"])
            if tag == "form":
                self.form_actions.append(info.get("action") or "")
                self.form_methods.append(str(info.get("method") or "").casefold())

    def handle_data(self, data):
        super().handle_data(data)
        if self._heading is not None and not self._hidden_depth:
            self._heading.append(data)

    def handle_endtag(self, tag):
        if tag == "h1" and self._heading is not None:
            self.headings.append(" ".join(" ".join(self._heading).split()))
            self._heading = None
        super().handle_endtag(tag)


def _direct_url(value):
    # Reuse the bounded discovery URL security policy; no network calls.
    from .source_batch import safe_url, StopScan
    from vacature_engine.observations import normalize_canonical_url
    try:
        parts = safe_url(value)
    except (StopScan, ValueError, TypeError):
        return None
    if parts.query or "%" in parts.path or any(
            s in {".", ".."} for s in parts.path.split("/")):
        return None
    return normalize_canonical_url(value)


def _direct_source_binding(row, source):
    if (not isinstance(source, dict) or source.get("status") != "active"
            or source.get("source_type") != "employer_direct"
            or row.get("source_type") != "employer_direct"
            or not source.get("source_id")
            or row.get("source_id") != source["source_id"]):
        return None
    access = str(source.get("access_mode") or "")
    if not (access == "official_careers" or access.startswith("public_")):
        return None
    employer = str(row.get("employer") or "").strip().casefold()
    if not employer or employer != str(source.get("source_name") or "").strip().casefold():
        return None
    base = _direct_url(source.get("base_url"))
    role = _direct_url(row.get("canonical_url"))
    if (not base or not role or base == role or not is_role_specific_vacancy_url(role)
            or urlsplit(base).hostname != urlsplit(role).hostname
            or not row.get("title")
            or _direct_url(row.get("apply_url") or role) != role):
        return None
    return {"source_id": source["source_id"], "employer_url": base,
            "registered_base_url": source["base_url"], "role_url": role,
            "title": row["title"], "employer": row["employer"]}


_VISIBLE_ROLE_STATUS = "matching_first_party_visible_role"


def _visible_direct_role(page):
    return (isinstance(page, _DirectEmployerPage)
            and page.get("status") == _VISIBLE_ROLE_STATUS)


def exact_official_role_page(page):
    return (page.get("status") == "matching_first_party_jobposting"
            or _visible_direct_role(page))


def official_role_facts(page):
    """Same normalized fact interface, with provenance kept separate."""
    key = "direct_visible_facts" if _visible_direct_role(page) else "structured"
    value = page.get(key)
    return value if isinstance(value, dict) else {}


def official_page_exclusion(page, *, today, max_posting_age_days):
    """Shared definitive first-party exclusion; unknown evidence stays pending."""
    if page.get("status") == "closed_at_exact_ats_route":
        return "official_job_route_closed"
    if not exact_official_role_page(page):
        return None
    info = official_role_facts(page)
    if info.get("expired_by_valid_through") is True:
        return "official_job_expired"
    posted = info.get("date_posted")
    if isinstance(posted, str) and info.get("date_posted_valid") is True:
        try:
            age = (today - date.fromisoformat(posted)).days
        except ValueError:
            return None
        if age >= 0 and max_posting_age_days > 0 and age > max_posting_age_days:
            return "official_original_post_too_old"
    return None


def _no_jobposting_markup(html, markup):
    # Never fall back to prose to evade conflicting/invalid JobPosting data.
    from html import unescape
    if re.search(r"\bjobposting\b", unescape(html), re.I):
        return False
    for script in markup._scripts:
        try:
            data = json.loads(script)
        except (ValueError, TypeError):
            return False
        if "jobposting" in json.dumps(data, ensure_ascii=False).casefold():
            return False
    # A capped or incompletely captured JSON-LD block is not proof of absence.
    return markup.jsonld_count == len(markup._scripts) < 12 and not markup._json_active


_ORIGINAL_DATE = re.compile(
    r"(?:originally posted on|original publication date:|"
    r"oorspronkelijk gepubliceerd op|oorspronkelijke publicatiedatum:)"
    r"\s+([0-9]{4}-[0-9]{2}-[0-9]{2})[.]?", re.I)
_CLOSING_DATE = re.compile(
    r"(?:application deadline:|applications close on|sollicitatiedeadline:|"
    r"solliciteren tot en met)\s+([0-9]{4}-[0-9]{2}-[0-9]{2})[.]?", re.I)
_REMOTE_TEXT = re.compile(
    r"(?:fully remote role|this role is fully remote|100% remote|"
    r"volledig remote|deze functie is volledig op afstand)[.]?", re.I)
_NL_TEXT = re.compile(
    r"(?:work from the Netherlands|applicants may work from the Netherlands|"
    r"work entirely from the Netherlands|werken vanuit Nederland|"
    r"je mag volledig vanuit Nederland werken)[.]?", re.I)
_SALARY_TEXT = re.compile(
    r"(?:guaranteed (?:gross )?actual contract base pay|guaranteed (?:gross )?base salary for this contract:|"
    r"gegarandeerd bruto basissalaris voor dit contract:)\s+"
    r"(?P<currency>[A-Z]{3}|€)\s*(?P<low>[0-9]{1,9}(?:[.][0-9]{1,2})?)"
    r"(?:\s*[-–]\s*(?P<high>[0-9]{1,9}(?:[.][0-9]{1,2})?))?"
    r"\s+per\s+(?P<period>year|month|week|hour|jaar|maand|uur)[.]?", re.I)
_HOURS_TEXT = re.compile(
    r"(?:guaranteed hours per week:|gegarandeerde uren per week:)"
    r"\s+([0-9]{1,3}(?:[.][0-9]{1,2})?)[.]?", re.I)
_EMPLOYMENT_TEXT = re.compile(
    r"(?:employment type|employment|contract type)\s*:\s*"
    r"(?P<kind>full[- ]time(?: employee)?|part[- ]time(?: employee)?|"
    r"permanent(?: employee)?|fixed[- ]term employee|regular employee|employee|contractor|"
    r"freelance|internship|intern)", re.I)
_DIRECT_NEGATIVE = re.compile(
    r"\b(?:hybrid|hybride|on[- ]site|office attendance required|"
    r"required (?:office|in-person) attendance|must (?:work|attend) (?:in|at|from) (?:the )?office|"
    r"\d+\s+(?:days|dagen)\s+(?:in (?:the )?office|op kantoor)|"
    r"(?:vacancy|position|job) (?:is )?(?:closed|filled)|applications (?:are )?closed|"
    r"no longer (?:accepting applications|open)|"
    r"vacature gesloten|niet meer solliciteren)\b", re.I)
_SALARY_CUE = re.compile(
    r"\b(?:salary|base pay|compensation|remuneration|salaris|basissalaris|loon|"
    r"fte|ote|bonus|commission|voltijd|full[- ]time equivalent)\b", re.I)


def _visible_role_facts(markup, today):
    """Recognize only explicit, bounded visible clauses; unknown is pending.

    This is not synthesized schema.org metadata. The owning specialist still
    verifies the complete text and all contextual/contractual conditions.
    """
    clauses = []
    for item in markup._visible:
        clauses.extend(" ".join(s.split()) for s in re.split(
            r"(?<=[.!?])\s+|\n+", item) if s.strip())
    def unique(pattern):
        hits = {c for c in clauses if pattern.fullmatch(c)}
        return next(iter(hits)) if len(hits) == 1 else None

    def explicit_date(pattern):
        quote = unique(pattern)
        if quote is None:
            return None, None
        try:
            return date.fromisoformat(pattern.fullmatch(quote)[1]).isoformat(), quote
        except ValueError:
            return None, None

    posted, posted_quote = explicit_date(_ORIGINAL_DATE)
    if any(c != posted_quote and re.search(
            r"\b(?:originally posted|original publication date|oorspronkelijk gepubliceerd|"
            r"oorspronkelijke publicatiedatum)\b", c, re.I) for c in clauses):
        posted, posted_quote = None, None
    deadline, deadline_quote = explicit_date(_CLOSING_DATE)
    # An ambiguous or unsupported explicit closing-date claim cannot certify
    # an open role, even if the embedded form still appears.
    deadline_unknown = any(c != deadline_quote and re.search(
        r"\b(?:application deadline|applications close|sollicitatiedeadline|solliciteren tot|apply by)\b",
        c, re.I) for c in clauses)
    negative = any(_DIRECT_NEGATIVE.search(c) for c in clauses)
    remote, nl = unique(_REMOTE_TEXT), unique(_NL_TEXT)
    salary = unique(_SALARY_TEXT)
    employment_quote = unique(_EMPLOYMENT_TEXT)
    employment_types = None
    if employment_quote:
        kind = _EMPLOYMENT_TEXT.fullmatch(employment_quote)["kind"].casefold().replace("-", " ")
        if kind.startswith("full time"):
            employment_types = ["FULL_TIME", "EMPLOYEE"]
        elif kind.startswith("part time"):
            employment_types = ["PART_TIME", "EMPLOYEE"]
        elif kind == "fixed term employee":
            employment_types = ["FIXED_TERM", "EMPLOYEE"]
        elif kind.startswith("permanent") or kind in {"regular employee", "employee"}:
            employment_types = ["PERMANENT", "EMPLOYEE"]
        elif kind in {"contractor", "freelance"}:
            employment_types = ["CONTRACTOR"]
        elif kind in {"internship", "intern"}:
            employment_types = ["INTERN"]
    # Reject alternate or conditional pay statements instead of selecting a
    # favourable number. An absent/unsupported amount remains unknown.
    if salary and any(c != salary and _SALARY_CUE.search(c) for c in clauses):
        salary = None
    info = {
        "date_posted": posted, "date_posted_valid": posted is not None,
        "date_quote": posted_quote, "remote_signal": bool(remote) and not negative,
        "remote_quote": remote, "applicant_locations": ["Netherlands"] if nl else [],
        "nl_quote": nl, "expired_by_valid_through": (
            deadline is not None and date.fromisoformat(deadline) < today),
        "deadline_quote": deadline_quote, "open_status_conflict": negative or deadline_unknown,
        "base_salary_present": False,
        "employment_types": employment_types,
        "employment_quote": employment_quote,
    }
    if salary:
        match = _SALARY_TEXT.fullmatch(salary)
        low = float(match["low"])
        high = float(match["high"]) if match["high"] else None
        if low > 0 and (high is None or high >= low):
            unit = {"year": "YEAR", "jaar": "YEAR", "month": "MONTH", "maand": "MONTH",
                    "week": "WEEK", "hour": "HOUR", "uur": "HOUR"}[match["period"].casefold()]
            hours_quote = unique(_HOURS_TEXT)
            hours = float(_HOURS_TEXT.fullmatch(hours_quote)[1]) if hours_quote else None
            info.update(base_salary_present=True,
                        base_salary_currency="EUR" if match["currency"] == "€" else match["currency"].upper(),
                        base_salary_unit=unit, base_salary_value=low if high is None else None,
                        base_salary_min_value=low if high is not None else None,
                        base_salary_max_value=high, salary_quote=salary,
                        guaranteed_hours_quote=hours_quote, guaranteed_hours=hours)
    return info


def direct_employer_page(row, source, *, role_html, careers_html, today):
    """Parse trusted private GET-200 captures, never fetch or submit.

    Initial scope: active exact same-host employer source, visible listing link,
    matching JobPosting or explicit visible facts, embedded candidate form
    with exact same-role action.
    Caller must independently verify response URL/status and source ownership.
    Missing proof stays pending; no arbitrary external host or second fetcher.
    """
    from urllib.parse import urljoin
    binding = _direct_source_binding(row, source)
    if binding is None or any(not isinstance(x, str) or not x
            or len(x.encode("utf-8")) > _LIMIT for x in (role_html, careers_html)):
        return None
    role, base = binding["role_url"], binding["employer_url"]
    listing = _DirectMarkup()
    listing.feed(careers_html)
    if listing.route_override or role not in {
            _direct_url(urljoin(source["base_url"], href)) for href in listing.links}:
        return None
    markup = _DirectMarkup()
    markup.feed(role_html)
    parsed = extract_ats_page_signals(role_html, title=row["title"],
                                      employer=row["employer"], today=today)
    visible_facts = None
    if parsed["status"] != "matching_first_party_jobposting":
        # Exact visible H1 and employer name supplement the registered link.
        # Unrelated/malformed/conflicting structured evidence is never ignored.
        visible = " ".join(" ".join(markup._visible).split())
        title = " ".join(row["title"].split()).casefold()
        employer = " ".join(row["employer"].split())
        if (not _no_jobposting_markup(role_html, markup)
                or [h.casefold() for h in markup.headings] != [title]
                or not re.search(r"(?<!\w)" + re.escape(employer) + r"(?!\w)", visible, re.I)):
            return None
        parsed = {"status": _VISIBLE_ROLE_STATUS, "page_language": markup.language,
                  "structured": None}
        visible_facts = _visible_role_facts(markup, today)
    # Only one visible form, and it must belong to this role. Do not confuse
    # newsletters, other openings, or cross-origin submission targets with it.
    action = (_direct_url(urljoin(row["canonical_url"], markup.form_actions[0]))
              if len(markup.form_actions) == 1 and markup.form_actions[0] else role)
    form_ok = (len(markup.form_actions) == 1
               and markup.form_methods == ["post"] and not markup.route_override
               and markup.application_form_with_candidate_fields
               and action in {role, role + "/apply", role + "/application"}
               and _direct_url(row.get("apply_url") or role) == role)
    if sum(map(len, markup._visible)) >= 100_000:
        return None
    visible = " ".join(" ".join(markup._visible).split())
    requirement_text = "\n".join(" ".join(s.split()) for s in markup._visible if s.strip())
    return _DirectEmployerPage(
        **parsed, direct_binding=binding, direct_checked_on=today.isoformat(),
        direct_visible_facts=visible_facts,
        careers_html_sha256=hashlib.sha256(careers_html.encode("utf-8")).hexdigest(),
        job_html_sha256=hashlib.sha256(role_html.encode("utf-8")).hexdigest(),
        job_http_status=200, apply_http_status=200 if form_ok else None,
        application_form_detected=form_ok, application_language=None,
        application_page_language=markup.language if form_ok else None,
        visible_text=visible, direct_requirement_text=requirement_text,
        application_visible_text=visible if form_ok else "",
    )


def verified_direct_page(row, page, *, source_rows, today):
    """Only the explicitly constructed page object may use direct admission."""
    if (not isinstance(page, _DirectEmployerPage)
            or page.get("direct_checked_on") != today.isoformat()
            or not exact_official_role_page(page)
            or page.get("job_http_status") != 200):
        return False
    matches = [s for s in source_rows if isinstance(s, dict)
               and s.get("source_id") == row.get("source_id")]
    return (len(matches) == 1 and _direct_source_binding(row, matches[0]) is not None
            and _direct_source_binding(row, matches[0]) == page.get("direct_binding"))


def probe_discovery_official_ats_link(row: dict[str, Any], *,
                                      active_ids: set[str], today: date,
                                      max_posting_age_days: int | None = None) -> dict[str, Any]:
    """Bounded first-party read for an ATS link found via Google or a board.

    Discovery remains discovery: even a successful first-party HTTP/JSON-LD
    probe DOES NOT grant official employer ownership or candidate-fit status.
    Never fetch arbitrary board URLs, accept ATS tenant roots or follow redirects.
    Only an already-active provider and a role-specific allowlisted ATS host
    may be queried. No candidate data is transmitted.
    """
    report: dict[str, Any] = {
        "status": "no_approved_exact_ats_role_link",
        "official_role_url": None,
        "official_apply_url": None,
        "checked_on": today.isoformat(),
        "attempted": False,
        "job_http_status": None,
        "apply_http_status": None,
        "application_form_detected": False,
        "first_party_role_match": False,
        "original_publication_date": None,
        "remote_from_first_party": None,
        "applicant_locations": None,
        "employer_verified": False,
        "board_page_checked": False,
        "board_http_status": None,
        "board_resolution_status": "not_an_approved_board_role",
        "board_api_checked": False,
        "board_api_http_status": None,
        "board_api_status": "not_himalayas",
        "provider_location_hint": None,
        "provider_application_url": None,
    }
    for field in ("canonical_url", "url", "apply_url"):
        link = row.get(field)
        resolved = resolve_ats_url(link) if isinstance(link, str) else None
        if not resolved or resolved["provider"] not in active_ids:
            continue
        provider, account = resolved["provider"], resolved["account"]
        if not _trusted_tenant_url(link, provider=provider, account=account):
            continue
        # Only a same-role ATS application suffix may be stripped. The
        # official role page is not inferred from a generic careers root.
        split = urlsplit(link)
        role_url = link
        if split.path.rstrip("/").casefold().endswith(("/apply", "/application")):
            suffix = split.path.rstrip("/").rsplit("/", 1)[-1]
            role_url = link[:-(len(suffix) + 1)]
        if not _trusted_tenant_url(role_url, provider=provider, account=account):
            continue
        # A synthetic, allowlisted read context is NOT a trusted source
        # observation. The returned probe is kept distinct from ranking.
        # An explicit apply link is usable only for this exact role.
        apply_url = row.get("apply_url")
        if not (_trusted_tenant_url(apply_url, provider=provider, account=account)
                and _same_exact_role_application(
                    role_url, apply_url, provider=provider, account=account
                )):
            apply_url = role_url
            # Lever has a known, exact per-vacancy /apply endpoint; probe it
            # independently even when the discovered link omits apply_url.
            if provider == "lever":
                parts = urlsplit(role_url)
                apply_url = parts._replace(
                    path=parts.path.rstrip("/") + "/apply",
                    query="", fragment="",
                ).geturl()
        probe_row = {
            "source_type": "ats", "source_id": provider,
            "source_instance": provider + ":" + account,
            "source_metadata": {"provider": provider},
            "canonical_url": role_url, "apply_url": apply_url,
            "title": row.get("title"),
            "employer": row.get("employer"),
        }
        page = fetch_official_page_evidence(
            probe_row, active_ids=active_ids, today=today,
            max_posting_age_days=max_posting_age_days,
        )
        structured = page.get("structured")
        info = structured if isinstance(structured, dict) else {}
        report.update({
            "status": "first_party_page_probed_unverified_identity",
            "official_role_url": role_url,
            "official_apply_url": (
                apply_url if page.get("apply_http_status") == 200
                and page.get("application_form_detected") is True else None
            ),
            "attempted": page.get("job_http_status") is not None,
            "job_http_status": page.get("job_http_status"),
            "apply_http_status": page.get("apply_http_status"),
            "application_form_detected": page.get("application_form_detected") is True,
            "first_party_role_match": page.get("status") == "matching_first_party_jobposting",
            "original_publication_date": info.get("date_posted") if
                info.get("date_posted_valid") is True else None,
            "remote_from_first_party": info.get("remote_signal"),
            "applicant_locations": info.get("applicant_locations"),
            "application_check_skipped": page.get("application_check_skipped"),
        })
        return report
    # Himalayas explicitly documents a public per-job API and protects its
    # HTML vacancy pages from automated requests. Do not request those pages.
    # The API can verify a provider listing, not independent employer authority.
    himalayas = check_himalayas_job_api(row, active_ids=active_ids)
    if himalayas["board_api_checked"]:
        report.update({
            "status": "board_api_only_unverified",
            "attempted": True,
            "board_api_checked": True,
            "board_api_http_status": himalayas["board_api_http_status"],
            "board_api_status": himalayas["board_api_status"],
            "provider_location_hint": himalayas["provider_location_hint"],
            "provider_application_url": himalayas["provider_application_url"],
        })
        ats_hint = himalayas["provider_ats_link_hint"]
        if ats_hint is None:
            return report
        official = probe_discovery_official_ats_link({
            **row, "canonical_url": ats_hint, "url": ats_hint,
            "apply_url": None,
        }, active_ids=active_ids, today=today,
            max_posting_age_days=max_posting_age_days)
        official.update({
            "attempted": True,
            "board_api_checked": True,
            "board_api_http_status": himalayas["board_api_http_status"],
            "board_api_status": himalayas["board_api_status"],
            "provider_location_hint": himalayas["provider_location_hint"],
            "provider_application_url": himalayas["provider_application_url"],
        })
        return official
    # For other supported boards, only read an exact, active job detail page
    # and accept a single direct ATS job link as a verification hint.
    board = resolve_board_role_link(
        row, active_ids=active_ids, fetch_html=_fetch_html,
    )
    if not board["board_page_checked"]:
        return report
    report.update({
        "board_page_checked": True,
        "board_http_status": board["board_http_status"],
        "board_resolution_status": board["board_resolution_status"],
        "attempted": True,
    })
    official_link = board["official_role_url"]
    if official_link is None:
        report["status"] = "board_only_unverified"
        return report
    # This recursion is one hop at most: the new canonical URL is now an ATS
    # URL, no longer a board-host role URL. It cannot initiate another board GET.
    ats_row = {
        **row, "canonical_url": official_link,
        "url": official_link, "apply_url": None,
    }
    official = probe_discovery_official_ats_link(
        ats_row, active_ids=active_ids, today=today,
        max_posting_age_days=max_posting_age_days,
    )
    official.update({
        "board_page_checked": True,
        "board_http_status": board["board_http_status"],
        "board_resolution_status": board["board_resolution_status"],
        "attempted": True,
    })
    return official
