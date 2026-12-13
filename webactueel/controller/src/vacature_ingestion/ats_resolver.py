"""Recognize public ATS tenants from career URLs; never activate a source automatically."""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

_PATH_HOSTS = {
    "jobs.ashbyhq.com": "ashby",
    "jobs.lever.co": "lever",
    "jobs.eu.lever.co": "lever",
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "boards.eu.greenhouse.io": "greenhouse",
    "job-boards.eu.greenhouse.io": "greenhouse",
    "apply.workable.com": "workable",
    "jobs.smartrecruiters.com": "smartrecruiters",
    "careers.smartrecruiters.com": "smartrecruiters",
    "ats.rippling.com": "rippling",
    "jobs.gem.com": "gem",
    "jobs.polymer.co": "polymer",
}
_SUBDOMAIN_HOSTS = {
    ".recruitee.com": "recruitee",
    ".talentlyft.com": "talentlyft-ats",
    ".breezy.hr": "breezy",
    ".jobs.personio.com": "personio",
    ".jobs.personio.de": "personio",
    ".teamtailor.com": "teamtailor",
    ".bamboohr.com": "bamboohr",
    ".pinpointhq.com": "pinpoint",
}
_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")


def valid_board_account(provider: str, account: str) -> bool:
    """Bound exact path tenant names; dots are supported only for Ashby/Lever."""
    if not isinstance(account, str) or not 1 <= len(account) <= 81:
        return False
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}", account):
        return True
    return provider in {"ashby", "lever"} and bool(re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9][A-Za-z0-9_-]*)+", account))


def resolve_ats_url(url: str) -> dict[str, str] | None:
    """Return a provider hint. A matched hostname is NOT employer verification."""
    if not isinstance(url, str):
        return None
    try:
        parsed = urlsplit(url.strip())
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not host or parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
        # Public Jobylon ads have a durable numeric job ID, not an employer
        # tenant. Match only the exact documented public job-detail shape.
        # Jobylon may redirect to an employer site: never follow that redirect.
        if host == "emp.jobylon.com":
            if parsed.query or parsed.fragment:
                return None
            parts = [unquote(part).lower() for part in parsed.path.split("/") if part]
            if (len(parts) != 2 or parts[0] != "jobs"
                    or re.fullmatch(r"[1-9][0-9]{0,11}-[a-z0-9][a-z0-9-]{0,160}", parts[1]) is None):
                return None
            job_id = parts[1].split("-", 1)[0]
            return {
                "provider": "jobylon-ats", "account": job_id,
                "careers_url": f"https://emp.jobylon.com/jobs/{parts[1]}",
            }
        if host in _PATH_HOSTS:
            parts = [unquote(part) for part in parsed.path.split("/") if part]
            if host == "apply.workable.com" and len(parts) >= 2 and parts[0] == "j":
                return None  # Job ID does not identify an employer tenant.
            if not parts or not _TOKEN.fullmatch(parts[0]) or parts[0] in (".", ".."):
                return None
            return {"provider": _PATH_HOSTS[host], "account": parts[0], "careers_url": f"https://{host}/{parts[0]}"}
        for suffix, provider in _SUBDOMAIN_HOSTS.items():
            if host.endswith(suffix):
                token = host[:-len(suffix)]
                if token and "." not in token and _TOKEN.fullmatch(token):
                    return {"provider": provider, "account": token, "careers_url": f"https://{host}"}
    except (ValueError, UnicodeError):
        return None
    return None
