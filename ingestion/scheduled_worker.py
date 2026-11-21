#!/usr/bin/env python3
"""Public-only scheduled vacancy discovery. No Google credentials, applications or private data."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html.parser import HTMLParser
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urljoin, urlparse, urlunparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BODY = 350_000
MAX_STRUCTURED_FEED_BODY = 1_800_000
MAX_OUTPUT_LEADS = 150
HEADERS = {"User-Agent": "VacatureRadar/1.0 (+public vacancies; no credentials)", "Accept": "text/html,application/ld+json"}
ROLE = re.compile(r"\b(wordpress|woocommerce|elementor|gutenberg|acf|web[\s-]?design|web[\s-]?develop|front[\s-]?end|frontend|website|webshop)\b", re.I)
REMOTE = re.compile(r"\b(fully remote|100%\s*remote|remote\b|work from anywhere|telecommut)", re.I)
NONREMOTE = re.compile(r"\b(hybrid|on[\s-]?site|in office|office[\s-]?based|not remote|no remote|remote[\s-]?friendly)\b", re.I)
REGION_BLOCK = re.compile(r"\b(us only|usa only|united states only|uk only|u\.s\.\s*only|w2 only|u\.?s\.?[\s-]+based|usa[\s-]+based)\b", re.I)
BAD_ROLE = re.compile(r"\b(ai automation|automation engineer|sales engineer|systems engineer|product manager|mobile developer|data engineer|marketer|marketing|sales support|sales specialist|lending manager|applied[\s-]+ai[\s-]+developer|ai[\s-]+developer|business[\s-]+intelligence|machine[\s-]+learning[\s-]+engineer|data scientist)\b", re.I)
LISTING_TITLE = re.compile(r"\b(?:browse|more|search|find)\b.{0,45}\bjobs?\b|(?:remote[ -]?)?(?:wordpress|front[ -]?end|frontend|web[ -]?developer)\b.{0,35}\bjobs\b|^\s*\d+\+?\s*(?:vacatures?|jobs?|roles?|positions?)\b|^\s*(?:nuevos?\s+trabajos|vacatures?\s+voor)\b", re.I)
PRIVATE_NAMES = re.compile(r"(^localhost$|(^|\.)local$|(^|\.)internal$)", re.I)
CAREERS_ROOT = re.compile(r"^/(?:careers?|jobs?|openings?|vacancies|about/careers?)/?$", re.I)
# Explicitly published no-auth RSS feeds; do not invent paths on blocked sites.
OFFICIAL_REMOTE_RSS = {
    "we-work-remotely": "https://weworkremotely.com/remote-jobs.rss",
    "remote-ok": "https://remoteok.com/api?tag=dev",
}

// Keep this set in lockstep with the literal adapter cases in the bound
// Apps Script Code.gs radarSpecUrl_ function. Only an actually supported
// fast-lane adapter may be delegated; approved publicfeeds descriptors are
// not evidence that Apps Script fetches those four registered sources.
APPS_SCRIPT_SUPPORTED_ADAPTERS = frozenset({
    "greenhouse", "ashby", "lever", "workable", "personio", "teamtailor",
    "wordpressjobs", "weworkremotely", "remoteok", "himalayas", "jobicy",
    "remotive", "smartrecruiters",
})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def safe_url(url: str) -> str:
    if not isinstance(url, str) or len(url) > 1600 or re.search(r"[\s\x00-\x1f<>\\]", url):
        return ""
    try:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            return ""
        if parsed.port not in (None, 443):
            return ""
        host = parsed.hostname.lower()
        if PRIVATE_NAMES.search(host) or host.endswith(".invalid"):
            return ""
        try:
            ip_address(host)
            return ""
        except ValueError:
            pass
        if "." not in host:
            return ""
        return urlunparse(("https", parsed.netloc.lower(), parsed.path or "/", "", parsed.query, ""))
    except (ValueError, UnicodeError):
        return ""


def job_url(href: str, base: str) -> str:
    if not isinstance(href, str):
        return ""
    if href.startswith("/url?"):
        href = parse_qs(urlparse(href).query).get("q", [""])[0]
    if href.startswith("//"):
        href = "https:" + href
    elif href.startswith("/"):
        href = urljoin(base, href)
    parsed = safe_url(href)
    if not parsed:
        return ""
    components = urlparse(parsed)
    filtered = "&".join(
        x for x in components.query.split("&")
        if x and not re.match(r"(utm_|gclid=|fbclid=|msclkid=)", x, re.I)
    )
    return urlunparse(components._replace(query=filtered, fragment="")).rstrip("/")


def relevant(title: str, desc: str = "") -> bool:
    title = (title or "").strip()[:200]
    return bool(ROLE.search(title) and not BAD_ROLE.search(title) and not LISTING_TITLE.search(title))


def remote_signal(title: str, description: str, location: str, explicit: bool = False) -> bool:
    evidence = " ".join((title or "", description or "", location or ""))[:5500]
    return bool((explicit or REMOTE.search(evidence)) and
                not NONREMOTE.search(evidence) and not REGION_BLOCK.search(evidence))


class PublicHtmlParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._script = False
        self._link: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs = dict(attrs)
        if tag == "script" and str(attrs.get("type") or "").lower().startswith("application/ld+json"):
            self._script = True
            self._buf = []
        elif tag == "a" and attrs.get("href") and not self._script:
            self._link = attrs["href"]
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._script or self._link:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._script:
            self.scripts.append("".join(self._buf))
            self._script = False
            self._buf = []
        elif tag == "a" and self._link:
            self.links.append((self._link, " ".join(self._buf)))
            self._link = None
            self._buf = []


def discover(html: str, source: dict, from_url: str) -> list[dict]:
    parser = PublicHtmlParser()
    try:
        parser.feed(html[:MAX_BODY])
    except Exception:
        pass
    out: list[dict] = []
    seen: set[str] = set()

    def add(url: str, title: str, description: str, location: str, date: str,
            employer: str, evidence: str, explicit_remote: bool = False) -> None:
        link = job_url(url, from_url)
        if not link or not relevant(title, description) or not remote_signal(
                title, description, location, explicit_remote):
            return
        if CAREERS_ROOT.match(urlparse(link).path):
            return
        if link in seen or len(out) >= 12:
            return
        seen.add(link)
        out.append({
            "source_id": source["source_id"], "source_type": source["source_type"],
            "job_id": link, "employer": (employer or source.get("source_name") or "")[:120],
            "title": str(title).strip()[:180], "url": link,
            "published_hint": str(date or "")[:40],
            "location": (str(location or "Remote") if explicit_remote else str(location or "Remote"))[:200],
            "description": str(description or "")[:800],
            "evidence": evidence, "review_status": "unverified"
        })

    def visit(node: object, depth: int = 0) -> None:
        if depth > 6 or len(out) >= 12:
            return
        if isinstance(node, list):
            for child in node[:50]:
                visit(child, depth + 1)
        elif isinstance(node, dict):
            kinds = node.get("@type", [])
            kinds = [kinds] if isinstance(kinds, str) else kinds if isinstance(kinds, list) else []
            if "JobPosting" in kinds:
                org = node.get("hiringOrganization") or {}
                org = org if isinstance(org, dict) else {}
                location = node.get("applicantLocationRequirements") or {}
                location = location[0] if isinstance(location, list) and location else location
                if isinstance(location, dict):
                    place = str(location.get("name") or location.get("addressCountry") or "")
                else:
                    place = str(location or "")
                remote = "TELECOMMUTE" in str(node.get("jobLocationType") or "").upper()
                add(str(node.get("url") or ""), str(node.get("title") or ""),
                    re.sub("<[^>]+>", " ", str(node.get("description") or "")),
                    ("Remote - " + place) if remote and place else "Remote" if remote else place,
                    str(node.get("datePosted") or ""), str(org.get("name") or ""),
                    "JobPosting JSON-LD; original date/NL eligibility unverified", remote)
            for key in ("@graph", "mainEntity", "itemListElement"):
                if key in node:
                    visit(node[key], depth + 1)

    # Public APIs and RSS feeds are not HTML, and many registry sources expose
    # useful role listings only via these structured formats.
    stripped = str(html or "").lstrip()
    if stripped.startswith(("{", "[")):
        try:
            payload = json.loads(stripped)
            if isinstance(payload, dict):
                items = (payload.get("jobs") or payload.get("data") or
                         payload.get("results") or payload.get("content") or
                         payload.get("postings") or [])
            else:
                items = payload
            if isinstance(items, dict):
                items = items.get("jobs") or items.get("items") or []
            for item in (items[:150] if isinstance(items, list) else []):
                if not isinstance(item, dict):
                    continue
                loc = (item.get("candidate_required_location") or item.get("jobGeo") or
                       item.get("location") or item.get("locations") or "")
                if isinstance(loc, dict):
                    loc = loc.get("name") or loc.get("location_str") or loc.get("country") or ""
                if isinstance(loc, list):
                    loc = ", ".join(str(v.get("name", "")) if isinstance(v, dict) else str(v)
                                    for v in loc[:5])
                desc = str(item.get("description") or item.get("jobDescription") or
                           item.get("content") or "")
                remote = item.get("remote") is True or item.get("isRemote") is True or (
                    item.get("telecommuting") is True) or (
                    source.get("source_id") == "remote-ok")
                place = ("Remote - " + str(loc)) if remote and loc else "Remote" if remote else str(loc)
                employer = item.get("company") or item.get("company_name") or item.get("companyName") or ""
                if isinstance(employer, dict):
                    employer = employer.get("name") or ""
                add(str(item.get("url") or item.get("job_url") or item.get("jobUrl") or
                        item.get("apply_url") or item.get("applicationLink") or ""),
                    str(item.get("title") or item.get("jobTitle") or item.get("name") or
                        item.get("position") or ""),
                    re.sub("<[^>]+>", " ", desc), place,
                    str(item.get("publication_date") or item.get("pubDate") or
                        item.get("posted_at") or ""), str(employer),
                    "Public API job listing; employer/original date/NL eligibility unverified", remote)
        except (json.JSONDecodeError, ValueError, TypeError):
            pass
    if "<rss" in stripped[:250] or "<feed" in stripped[:250]:
        try:
            root = ET.fromstring(stripped)
            count = 0
            for node in root.iter():
                tag = node.tag.split("}")[-1].lower()
                if tag not in ("item", "entry"):
                    continue
                count += 1
                if count > 150:
                    break
                fields = {}
                for child in node:
                    key = child.tag.split("}")[-1].lower()
                    fields[key] = child.text or child.attrib.get("href", "")
                official_remote = source.get("source_id") in OFFICIAL_REMOTE_RSS
                add(fields.get("link", ""), fields.get("title", ""),
                    re.sub("<[^>]+>", " ", fields.get("description") or fields.get("summary") or ""),
                    "Remote" if official_remote else "",
                    fields.get("pubdate", "") or fields.get("published", ""),
                    source.get("source_name", ""),
                    "Official remote-only RSS discovery; employer/original date/NL eligibility unverified"
                      if official_remote else
                    "Public RSS listing; employer/original date/NL eligibility unverified",
                    explicit_remote=official_remote)
        except ET.ParseError:
            pass
    for chunk in parser.scripts[:60]:
        try:
            visit(json.loads(chunk))
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
    for href, label in parser.links[:3000]:
        title = " ".join(label.split())[:180]
        if not remote_signal(title, "", "") or not relevant(title):
            continue
        add(href, title, "", "Remote", "", source.get("source_name", ""),
            "Explicit remote role in public link text; employer/date/NL unverified")
    return out


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(NoRedirect)


def fetch_public(url: str, timeout: int = 8, max_chars: int = MAX_BODY) -> tuple[str, str, str]:
    checked = safe_url(url)
    if not checked:
        return "invalid", "", url
    current = checked
    for _ in range(3):
        try:
            request = Request(current, headers=HEADERS, method="GET")
            with OPENER.open(request, timeout=timeout) as response:
                content_type = (response.headers.get("Content-Type") or "").lower()
                if not any(x in content_type for x in ("html", "json", "xml", "text")):
                    return "unsupported_content", "", current
                data = response.read(max_chars + 1)
                if len(data) > max_chars:
                    data = data[:max_chars]
                return "http_200", data.decode("utf-8", errors="replace"), current
        except HTTPError as error:
            if error.code in (301, 302, 303, 307, 308):
                target = safe_url(urljoin(current, error.headers.get("Location", "")))
                if not target:
                    return "unsafe_redirect", "", current
                current = target
                continue
            return "http_" + str(error.code), "", current
        except (URLError, TimeoutError, OSError, ValueError):
            return "request_failed", "", current
    return "redirect_limit", "", current


def render_with_chrome(url: str, chrome: str, timeout: int = 12) -> tuple[str, str]:
    if not chrome or not safe_url(url):
        return "browser_unavailable", ""
    with tempfile.TemporaryDirectory(prefix="radar-chrome-") as profile:
        argv = [chrome, "--headless=new", "--disable-gpu", "--disable-dev-shm-usage",
                "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                "--disable-background-networking", "--disable-sync",
                "--no-sandbox", "--virtual-time-budget=2500",
                "--user-data-dir=" + profile, "--dump-dom", url]
        environment = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
                       if k in os.environ}
        try:
            proc = subprocess.run(argv, capture_output=True, text=True,
                                  timeout=timeout, env=environment, check=False,
                                  encoding="utf-8", errors="replace")
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return "browser_timeout_or_unavailable", ""
        html = proc.stdout[:MAX_BODY]
        if "<html" not in html.lower():
            return "browser_no_html", ""
        if "captcha" in html[:5000].lower() or "unusual traffic" in html[:5000].lower():
            return "browser_blocked", ""
        return "rendered", html


def source_check(src: dict) -> tuple[dict, list[dict]]:
    now = utc_now()
    official_feed = OFFICIAL_REMOTE_RSS.get(src["source_id"])
    if official_feed:
        status, body, resolved = fetch_public(official_feed, timeout=12,
                max_chars=MAX_STRUCTURED_FEED_BODY)
        if status == "http_200":
            observations = discover(body, src, resolved)
            return {
                "source_id":src["source_id"],"status":status,
                "checked_at":now,"browser":"not_needed_official_feed",
                "candidate_count":len(observations),
                "coverage":"official_public_rss_not_full_historical_catalog",
                "url":src["base_url"]
            },observations
        if status in ("http_401","http_403","http_429"):
            return {
                "source_id":src["source_id"],"status":status,
                "checked_at":now,"browser":"not_attempted",
                "candidate_count":0,"coverage":"official_feed_access_limited",
                "url":src["base_url"]
            },[]
        # A missing official feed is not proof that the public homepage is empty.
    status, html, final_url = fetch_public(src["base_url"])
    # A single bounded retry may recover an intermittent DNS/transport error
    # or 5xx. Never retry an access-controlled 401/403/429 or missing 404.
    # Original source identity and the unverified evidence gate are retained.
    if status == "request_failed" or re.fullmatch(r"http_5\d\d", status):
        status, html, final_url = fetch_public(src["base_url"], timeout=6)
    observations = discover(html, src, final_url) if status == "http_200" else []
    return {
        "source_id": src["source_id"], "status": status,
        "checked_at": now, "browser": "not_attempted",
        "candidate_count": len(observations),
        "coverage": "public_response_only" if status == "http_200" else "blocked_or_failed",
        "url": src["base_url"]
    }, observations



def free_serpapi_account_status(account: dict) -> str:
    """Reject unknown plans, paid plans or low quota before any billable query."""
    if not isinstance(account, dict):
        return "provider_unavailable"
    if str(account.get("account_status", "")).lower() != "active":
        return "account_inactive"
    if str(account.get("plan_id", "")).lower() != "free" or \
       str(account.get("plan_name", "")).strip().lower() not in ("free", "free plan"):
        return "not_verified_free_plan"
    if type(account.get("plan_monthly_price")) not in (int, float) or \
       account["plan_monthly_price"] != 0:
        return "not_verified_free_plan"
    quota = account.get("searches_per_month")
    left = account.get("plan_searches_left")
    total = account.get("total_searches_left")
    extra = account.get("extra_credits")
    if type(quota) is not int or not 1 <= quota <= 250 or type(extra) is not int or extra != 0:
        return "not_verified_free_plan"
    if type(left) is not int or type(total) is not int or min(left, total) < 20:
        return "free_quota_low"
    hourly = account.get("account_rate_limit_per_hour")
    used = account.get("this_hour_searches")
    if type(hourly) is not int or type(used) is not int or hourly - used < 1:
        return "hourly_limit"
    return "free_verified"


def _serpapi_json(params: dict[str, str], endpoint: str = "account.json") -> dict | None:
    """Never include private API keys or request URLs in logs/exceptions."""
    from urllib.parse import urlencode
    url = "https://serpapi.com/" + endpoint + "?" + urlencode(params)
    try:
        with OPENER.open(Request(url, headers={"Accept": "application/json",
                "User-Agent": "VacatureRadarPublicDiscovery/1.0"}), timeout=15) as result:
            raw = result.read(350001)
            if len(raw) > 350000:
                return None
            value = json.loads(raw.decode("utf-8"))
            return value if isinstance(value, dict) else None
    except (HTTPError, URLError, OSError, TimeoutError, ValueError, UnicodeError):
        return None


def _google_jobs_candidates(payload: dict, query: str) -> list[dict]:
    """Unverified discovery only: require a real apply/source role URL."""
    source = {"source_id": "google-jobs", "source_name": "Google Jobs via SerpApi",
              "source_type": "discovery"}
    rows = payload.get("jobs_results") or []
    if not isinstance(rows, list):
        return []
    out, seen = [], set()
    for job in rows[:45]:
        if not isinstance(job, dict):
            continue
        title = str(job.get("title") or "")[:180]
        desc = str(job.get("description") or "")[:800]
        location = str(job.get("location") or "")[:160]
        ext = job.get("detected_extensions") or {}
        if not isinstance(ext, dict):
            ext = {}
        if not relevant(title, desc):
            continue
        explicit = ext.get("work_from_home") is True
        evidence = " ".join((title, desc, location))
        if not remote_signal(title, desc, location, explicit):
            continue
        links = [x.get("link") for x in (job.get("apply_options") or [])
                 if isinstance(x, dict)]
        links.append(job.get("source_link"))
        for link in links:
            url = job_url(link, "https://serpapi.com/") if link else ""
            if not url or url in seen or CAREERS_ROOT.match(urlparse(url).path):
                continue
            if urlparse(url).hostname in ("www.google.com","google.com","serpapi.com"):
                continue
            seen.add(url)
            out.append({
                "source_id":source["source_id"],"source_type":source["source_type"],
                "job_id":str(job.get("job_id") or url)[:500],
                "employer":str(job.get("company_name") or "")[:120],
                "title":title,"url":url,"published_hint":"",
                "location":"Remote - " + location if explicit else location or "Remote",
                "description":desc,
                "evidence":"SerpApi Google Jobs discovery; original date/NL eligibility and employer URL unverified",
                "review_status":"unverified"
            })
            break
    return out


def discover_google_allowed(query: str, index: int, key: str) -> tuple[dict, list[dict]]:
    """One Google Jobs query, only if the SerpApi account proves free+quota."""
    label = {"query":query,"search_index":index,"browser":"not_attempted",
             "candidate_count":0}
    if not key:
        return {**label, "status":"api_key_missing"}, []
    account = _serpapi_json({"api_key":key})
    status = free_serpapi_account_status(account)
    if status != "free_verified":
        return {**label,"status":status}, []
    payload = _serpapi_json({
        "api_key":key,"engine":"google_jobs","q":query,
        "gl":"nl","hl":"en"
    },endpoint="search.json")
    if not payload or payload.get("error") or str(
            (payload.get("search_metadata") or {}).get("status") or "").lower() != "success":
        return {**label,"status":"google_jobs_provider_error"}, []
    rows = _google_jobs_candidates(payload,query)
    return {**label,"status":"serpapi_google_jobs_success",
            "candidate_count":len(rows),"browser":"authorized_api"},rows



# SearXNG is ephemeral, bound to localhost by the GitHub job and never exposed
# over the Internet. This fixed endpoint prevents arbitrary network fetching.
SEARXNG_SEARCH_ENDPOINT = "http://127.0.0.1:8080/search"
SEARXNG_ENGINE_SET = "duckduckgo,brave,bing,google"
SEARXNG_PUBLIC_QUERIES = (
    "remote WordPress WooCommerce developer jobs",
    "fully remote Elementor website designer jobs",
    "WordPress frontend developer remote Europe",
    "remote website UI frontend developer Netherlands",
)


def _searxng_json(query: str) -> dict | None:
    """Return the official SearXNG JSON shape; never retry blocked engines."""
    from urllib.parse import urlencode
    if not query or len(query) > 150:
        return None
    params = urlencode({"q":query,"format":"json","categories":"general",
                        "engines":SEARXNG_ENGINE_SET,"safesearch":"0"})
    request = Request(SEARXNG_SEARCH_ENDPOINT + "?" + params,
                      headers={"Accept":"application/json",
                               "User-Agent":"VacatureRadar/1.0 (local metasearch)"})
    try:
        with OPENER.open(request, timeout=18) as reply:
            content_type = (reply.headers.get("Content-Type") or "").lower()
            if "json" not in content_type:
                return None
            body = reply.read(650001)
            if len(body) > 650000:
                return None
            data = json.loads(body.decode("utf-8"))
            return data if isinstance(data,dict) else None
    except (HTTPError,URLError,OSError,TimeoutError,UnicodeError,ValueError):
        return None


def _searxng_candidate_rows(data: dict) -> list[dict]:
    """Search snippets are discovery hints, never employer/NL verification."""
    matches = data.get("results") or []
    if not isinstance(matches,list):
        return []
    jobs, unique = [], set()
    for match in matches[:60]:
        if not isinstance(match,dict):
            continue
        title = str(match.get("title") or "").strip()[:180]
        snippet = re.sub(r"<[^>]+>"," ",str(match.get("content") or ""))[:800]
        if not relevant(title,snippet) or not remote_signal(title,snippet,""):
            continue
        # Search engines rank directory/category pages above actual job ads.
        # Never store those as distinct vacancies just because their snippet
        # repeats a relevant query. Keep candidate records role-specific.
        if (re.search(r"\b(jobs|job openings|job listings|vacancies|opportunities|opdrachten)\b",
                      title,re.I)
                or re.match(r"^\s*hire\b",title,re.I)
                or re.search(r"\b(?:for hire|developers? for hire|\d{2,}\+?\s+remote\s+.*?roles?)\b",
                             title,re.I)):
            continue
        url = job_url(str(match.get("url") or ""), "https://example.com/")
        if not url or url in unique:
            continue
        parsed = urlparse(url)
        if CAREERS_ROOT.match(parsed.path) or parsed.hostname in (
                "google.com","www.google.com","bing.com","www.bing.com",
                "searxng.org","search.brave.com","duckduckgo.com"):
            continue
        # Reject search/index URLs even if their snippet contains the query
        # terms. Do not infer a role from a job-board landing page.
        if re.search(r"/(?:search|job-search|remote-jobs|jobs-search)/?$",
                     parsed.path, re.I):
            continue
        if re.search(r"^/(?:in|groups)/",parsed.path,re.I) or re.search(
                r"^/(?:company|companies|freelance-jobs)/[^/]+/?$",
                parsed.path,re.I):
            continue
        if re.search(r"^/(?:opdrachten|category|job-category|tags?)/",
                     parsed.path, re.I):
            continue
        if re.search(r"^/q-[^/]+-jobs\.html$",parsed.path,re.I):
            continue
        # Prevent service-marketing and category pages entering the job table.
        if parsed.hostname in ("reddit.com","www.reddit.com") or re.search(
                r"^/(?:hire-developers|hire-remote|hire-wordpress)/",parsed.path,re.I):
            continue
        if parsed.hostname in ("jobgether.com","www.jobgether.com") and re.match(
                r"^/remote-jobs/[^/]+/?$",parsed.path,re.I):
            continue
        unique.add(url)
        jobs.append({
            "source_id":"google-jobs","source_type":"discovery",
            "job_id":url,"employer":"","title":title,"url":url,
            "published_hint":"","location":"Remote - unverified",
            "description":snippet,
            "evidence":"SearXNG public multi-engine search snippet; exact employer, "
                       "original posting date, remote-from-NL and role are unverified",
            "review_status":"unverified"
        })
        if len(jobs) >= 15:
            break
    return jobs


def discover_searxng(query: str, index: int) -> tuple[dict,list[dict]]:
    """No API key; if all providers block, report unavailable, not 'zero jobs'."""
    label = {"query":query,"search_index":index,"browser":"local_searxng",
             "candidate_count":0}
    data = _searxng_json(query)
    if data is None or not isinstance(data.get("results"),list):
        return {**label,"status":"searxng_unavailable_or_invalid_json"},[]
    found = _searxng_candidate_rows(data)
    failed = data.get("unresponsive_engines") or []
    if not isinstance(failed,list):
        failed = []
    used = set()
    for row in data["results"][:60]:
        if isinstance(row,dict):
            for provider in row.get("engines") or [row.get("engine")]:
                if isinstance(provider,str) and len(provider)<36:
                    used.add(provider)
    status = "searxng_results" if data["results"] else (
        "searxng_no_results_or_engines_blocked" if failed else "searxng_empty")
    return {**label,"status":status,"candidate_count":len(found),
            "engines_used":sorted(used)[:8],
            "blocked_engine_count":len(failed)},found


# Public search-index fallback, never a direct-access bypass. Restricted
# websites stay explicitly restricted. Four targeted site queries per 30-minute
# run rotate through the active sources that could not be fetched.
SITE_INDEX_FALLBACK_BATCH = 4
SITE_INDEX_FALLBACK_STATUS = frozenset({
    "http_401", "http_403", "http_404", "http_429", "http_502",
    "request_failed", "redirect_limit", "unsupported_content",
})


# Only approved public ATS tenant-host patterns may count as an extension of
# a provider index. Generic job boards and employer sites remain exact-host.
# The provider root must match the registered source exactly; neither site
# indexes nor tenant domains prove that an individual vacancy is open or
# can be performed from the Netherlands.
ATS_TENANT_HOSTS = {
    "workday": ("www.myworkdayjobs.com",
                re.compile(r"^(?:[a-z0-9-]+\.)+myworkdayjobs\.com$")),
    "freshteam-ats": ("freshteam.com",
                      re.compile(r"^(?:[a-z0-9-]+\.)+freshteam\.com$")),
    "softgarden-ats": ("career.softgarden.de",
                       re.compile(r"^(?:[a-z0-9-]+\.)+career\.softgarden\.de$")),
    "successfactors-ats": ("career2.successfactors.eu",
                           re.compile(r"^career[0-9]+\.successfactors\.eu$")),
}


def _same_public_host(candidate: str, expected: str, source_id: str = "") -> bool:
    checked = safe_url(candidate)
    approved = safe_url(expected)
    if not checked or not approved:
        return False
    actual = (urlparse(checked).hostname or "").lower()
    host = (urlparse(approved).hostname or "").lower()
    if actual.removeprefix("www.") == host.removeprefix("www."):
        return True
    tenant = ATS_TENANT_HOSTS.get(source_id)
    return bool(tenant and host == tenant[0] and tenant[1].fullmatch(actual))


def _source_site_index_query(source: dict) -> str:
    domain = (urlparse(source["base_url"]).hostname or "").lower()
    tenant = ATS_TENANT_HOSTS.get(source["source_id"])
    if tenant and domain == tenant[0]:
        # Search across publicly indexed customer job portals instead of
        # repeatedly querying the often empty/404 generic ATS root.
        domain = tenant[0].removeprefix("www.")
        if source["source_id"] == "successfactors-ats":
            domain = "successfactors.eu"
    return "site:" + domain + " remote WordPress WooCommerce Elementor frontend"


def site_index_fallback(
        checked: list[dict], status_by_id: dict[str, dict], slot: int,
        batch_size: int = SITE_INDEX_FALLBACK_BATCH
    ) -> tuple[list[dict], list[dict]]:
    """Try public search indexes for a bounded slice of inaccessible sources.

    Search discovery is not direct site access or complete catalogue coverage.
    Search engines may ignore a site filter, so reattribute only exact-host
    individual job links, never generic aggregators or off-domain snippets.
    """
    if batch_size <= 0:
        return [], []
    priority = {
        "employer_direct":0,"wordpress_discovery":1,
        "wordpress_directory":2,"job_board":3,
        "discovery":4,"ats":5,"discovery_api":6,
    }
    missing = [s for s in checked
               if status_by_id[s["source_id"]]["status"] in SITE_INDEX_FALLBACK_STATUS]
    missing.sort(key=lambda x:(priority.get(x["source_type"],7),x["source_id"]))
    if not missing:
        return [], []
    # Reserve one of the existing four index slots for a blocked official
    # employer or ATS portal. Generic boards otherwise dominate rotation
    # (many Indeed country roots yield only 403 and zero individual jobs).
    # The remaining slots still rotate through ALL failed sources, so no
    # source is removed or marked as successful.
    official = [source for source in missing
                if source["source_type"] in ("employer_direct", "ats")]
    if official and len(official) < len(missing) and batch_size >= 2:
        chosen = official[slot % len(official)]
        start = (slot * (batch_size - 1)) % len(missing)
        rotated = missing[start:] + missing[:start]
        selected = [chosen] + [
            source for source in rotated
            if source["source_id"] != chosen["source_id"]
        ][:batch_size - 1]
    else:
        start = (slot * batch_size) % len(missing)
        selected = (missing[start:] + missing[:start])[:batch_size]
    checks, leads = [], []
    for i,source in enumerate(selected):
        query = _source_site_index_query(source)
        label, discovered = discover_searxng(query,i)
        accepted = []
        for lead in discovered:
            if not _same_public_host(lead["url"],source["base_url"],source["source_id"]):
                continue
            item = dict(lead)
            item["source_id"] = source["source_id"]
            item["source_type"] = source["source_type"]
            item["evidence"] = (
                "Public SearXNG site-index discovery on inaccessible source " +
                source["source_id"] +
                "; original site HTTP access denied/unavailable; date, employer "
                "and Netherlands eligibility unverified"
            )
            accepted.append(item)
        current = status_by_id[source["source_id"]]
        current["site_index_status"] = label["status"]
        current["site_index_candidates"] = len(accepted)
        # Keep original http_403/404/429/etc; never count a search hit as
        # successful direct access or remove source restrictions.
        current["coverage"] = (str(current["coverage"]).split(" ; site_index=")[0] +
                               " ; site_index=" + label["status"][:38] + ":" +
                               str(len(accepted)))
        checks.append({
            "source_id":source["source_id"],"status":label["status"],
            "accepted":len(accepted),"engines_used":label.get("engines_used",[]),
        })
        leads.extend(accepted)
    return checks,leads


def run(registry_path: Path, output_path: Path, *, limit: int = 0,
        chrome: str | None = None, max_render: int = 90, google: bool = True,
        delegate_fastlane: bool = False, specs_path: Path | None = None) -> dict:
    start = time.monotonic()
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    entries = registry["entries"]
    assert len(entries) == registry["count"] and len({s["source_id"] for s in entries}) == len(entries)
    for src in entries:
        assert safe_url(src["base_url"]), src["source_id"]
    checked = entries[:limit] if limit else entries
    delegated: set[str] = set()
    if delegate_fastlane:
        if specs_path is None:
            raise ValueError("Delegated mode requires the approved deploy specifications")
        specs = json.loads(specs_path.read_text(encoding="utf-8"))
        if not isinstance(specs, list):
            raise ValueError("Invalid fast-lane specification format")
        active_ids = {src["source_id"] for src in entries}
        delegated = {
            spec["source_id"] for spec in specs
            if isinstance(spec, dict) and isinstance(spec.get("source_id"), str)
            and spec["source_id"] in active_ids
            and spec.get("adapter") in APPS_SCRIPT_SUPPORTED_ADAPTERS
            and (not (spec.get("options") or {}).get("registry_source_id") or
                 (spec.get("options") or {}).get("registry_source_id") in active_ids)
            and str(spec.get("listing_language") or "").lower() in ("", "nl", "en")
        }
        if not delegated:
            raise ValueError("No authorized fast-lane IDs match active source snapshot")
    scan_targets = [src for src in checked if src["source_id"] not in delegated]
    statuses: dict[str, dict] = {
        src["source_id"]: {
            "source_id": src["source_id"], "status": "delegated_fastlane",
            "checked_at": "", "browser": "not_attempted", "candidate_count": 0,
            "coverage": "apps_script_ats_rss_delegated_not_checked",
            "url": src["base_url"]
        } for src in checked if src["source_id"] in delegated
    }
    jobs: list[dict] = []
    with ThreadPoolExecutor(max_workers=14) as pool:
        tasks = {pool.submit(source_check, src): src for src in scan_targets}
        for f in as_completed(tasks):
            src = tasks[f]
            try:
                status, found = f.result()
            except Exception:
                status, found = {"source_id": src["source_id"], "status": "unexpected_error",
                                 "checked_at": utc_now(), "browser": "not_attempted",
                                 "candidate_count": 0, "coverage": "error", "url": src["base_url"]}, []
            statuses[src["source_id"]] = status
            jobs.extend(found)
    chrome = None if max_render == 0 else (chrome or shutil.which("google-chrome") or shutil.which("google-chrome-stable"))
    if os.name == "nt" and not chrome:
        path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        chrome = path if os.path.isfile(path) else None
    # Round robin browser sampling across all remaining JS-dependent sources.
    choices = [s for s in scan_targets if statuses[s["source_id"]]["status"] == "http_200" and
               not statuses[s["source_id"]]["candidate_count"] and
               statuses[s["source_id"]]["coverage"] != "official_public_rss_not_full_historical_catalog"]
    epoch = int(time.time() // 1800)
    if choices:
        offset = (epoch * max_render) % len(choices)
        choices = (choices[offset:] + choices[:offset])[:max_render]
    if chrome and choices:
        with ThreadPoolExecutor(max_workers=3) as pool:
            renders = {pool.submit(render_with_chrome, s["base_url"], chrome): s for s in choices}
            for f in as_completed(renders):
                src = renders[f]
                try:
                    state, html = f.result()
                except Exception:
                    state, html = "browser_failed", ""
                found = discover(html, src, src["base_url"]) if state == "rendered" else []
                statuses[src["source_id"]]["browser"] = state
                statuses[src["source_id"]]["candidate_count"] += len(found)
                if state == "rendered":
                    statuses[src["source_id"]]["coverage"] = "rendered_public_page_only"
                jobs.extend(found)
    for src in entries:
        if src["source_id"] not in statuses:
            statuses[src["source_id"]] = {
                "source_id": src["source_id"], "status": "not_attempted_test_limit",
                "checked_at": "", "browser": "not_attempted", "candidate_count": 0,
                "coverage": "not_checked", "url": src["base_url"]
            }
    google_log: list[dict] = []
    if google and not any(s["source_id"] == "google-jobs" for s in entries):
        google_log.append({"status":"google_source_inactive",
                           "browser":"not_attempted","candidate_count":0})
    elif google:
        # Prefer self-hosted, optional public multi-engine discovery on EACH
        # 30-minute run. One blocked backend does not suppress other engines.
        # Only a known-local, healthy container is allowed to be queried.
        if os.environ.get("SEARXNG_ENABLED","").lower() == "true":
            for i,query in enumerate(SEARXNG_PUBLIC_QUERIES):
                label, found = discover_searxng(query,i)
                google_log.append(label)
                jobs.extend(found)
            # Every registered source gets its own direct attempt; when a
            # public site blocks it, try a small rotating SearXNG site query.
            # This does NOT mark the restricted source as reachable.
            indexed, recovered = site_index_fallback(scan_targets,statuses,epoch)
            for item in indexed:
                google_log.append({
                    "status":"source_site_index_"+item["status"],
                    "search_index":len(google_log),
                    "browser":"local_searxng",
                    "candidate_count":item["accepted"],
                    "source_id":item["source_id"],
                })
            jobs.extend(recovered)
        else:
            google_log.append({"status":"searxng_not_running",
                               "browser":"not_attempted","candidate_count":0})
        # Keep the existing strictly verified FREE SerpApi 4-hour fallback.
        # Neither Google HTML scraping nor paid API calls are enabled.
        queries = [
            "remote WordPress WooCommerce developer jobs Europe",
            "remote Elementor web designer jobs Netherlands",
            "fully remote frontend website developer jobs Europe",
            "remote WordPress support specialist jobs Europe",
            "remote website designer developer jobs worldwide",
            "remote WooCommerce Gutenberg developer jobs"
        ]
        if os.environ.get("RADAR_GOOGLE_FREE_SLOT") != "true":
            google_log.append({"status":"free_api_not_scheduled_this_round",
                               "browser":"not_attempted","candidate_count":0})
        else:
            index = int(time.time() // 14400) % len(queries)
            label, found = discover_google_allowed(queries[index], index,
                          os.environ.get("SERPAPI_API_KEY","").strip())
            google_log.append(label)
            jobs.extend(found)
    unique: dict[str, dict] = {}
    for job in jobs:
        key = job_url(job.get("url", ""), "https://example.com/")
        if key and (key not in unique or (job.get("evidence") or "").startswith("JobPosting")):
            unique[key] = job
    report = {
        "schema_version": 1, "generated_at": utc_now(),
        "registry_snapshot_date": registry["snapshotted_at"],
        "source_count": len(entries),
        "sources": [statuses[src["source_id"]] for src in entries],
        "google": sorted(google_log, key=lambda a: a.get("search_index", 0)),
        "observations": list(unique.values())[:MAX_OUTPUT_LEADS],
        "summary": {
            "registered": len(entries),
            "delegated_fastlane": len([x for x in statuses.values() if x["status"] == "delegated_fastlane"]),
            "attempted": sum(bool(x["checked_at"]) for x in statuses.values()),
            "http_ok": sum(x["status"] == "http_200" for x in statuses.values()),
            "browser_rendered": sum(x["browser"] == "rendered" for x in statuses.values()),
            "discovered": len(unique),
            "saved_in_report": min(len(unique), MAX_OUTPUT_LEADS),
            "elapsed_sec": round(time.monotonic() - start, 2)
        }
    }
    # Publish a source-error breakdown without hiding upstream HTTP restrictions.
    error_counts: dict[str, int] = {}
    for source in report["sources"]:
        state = source["status"]
        if state not in ("http_200", "delegated_fastlane", "not_attempted_test_limit"):
            error_counts[state] = error_counts.get(state, 0) + 1
    report["summary"]["source_error_counts"] = dict(sorted(error_counts.items()))
    report["summary"]["source_error_total"] = sum(error_counts.values())
    # Fail closed BEFORE writing a potentially public artifact.
    try:
        from ingestion.public_report_guard import validate_public_report
    except ModuleNotFoundError:
        from public_report_guard import validate_public_report
    validate_public_report(report, expected_sources=len(entries))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n",
                           encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--registry", default="ingestion/sources.public-snapshot.json")
    p.add_argument("--output", default="worker/latest.json")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--max-render", type=int, default=90)
    p.add_argument("--delegate-fastlane", action="store_true",
                   help="Leave approved ATS/RSS source IDs to Apps Script; default checks all sources")
    p.add_argument("--fastlane-specs", default="ingestion/source-specs.deploy.json")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--no-google", action="store_true")
    p.add_argument("--google-check-only", action="store_true",
                   help="Check existing free SerpApi plan without spending a search credit")
    p.add_argument("--google-probe-only", action="store_true",
                   help="Manually test ONE Google Jobs query; still blocks if plan is not verified free")
    a = p.parse_args()
    if a.google_check_only:
        key = os.environ.get("SERPAPI_API_KEY", "").strip()
        if not key:
            status = "api_key_missing"
        else:
            status = free_serpapi_account_status(_serpapi_json({"api_key":key}))
        print(json.dumps({"google_free_plan_status":status,
                          "safe_to_search":status=="free_verified"}))
        return
    if a.google_probe_only:
        result, matches = discover_google_allowed(
            "remote WordPress WooCommerce developer jobs Europe",
            0, os.environ.get("SERPAPI_API_KEY", "").strip())
        status = result["status"]
        print(json.dumps({"google_provider_status":status,
                          "unverified_candidate_count":len(matches),
                          "application_ready_count":0}))
        if status != "serpapi_google_jobs_success":
            raise SystemExit(2)
        return
    result = run(Path(a.registry), Path(a.output), limit=a.limit,
                 chrome="" if a.no_browser else None, max_render=0 if a.no_browser else a.max_render,
                 google=not a.no_google,
                 delegate_fastlane=a.delegate_fastlane,
                 specs_path=Path(a.fastlane_specs) if a.delegate_fastlane else None)
    print(json.dumps({"status": "completed", **result["summary"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
