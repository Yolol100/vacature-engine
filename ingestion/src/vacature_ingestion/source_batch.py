"""Explicit, read-only discovery batches; no application or Register writes.

The caller must obtain the current active rows from the authorized Register
reader. This module does not grant authorization or accept an untrusted
snapshot as a substitute for that read. Public observations are discovery,
not vacancy verification or lifecycle authority.
"""
from __future__ import annotations

import copy
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET

from .registry_filter import required_registry_ids
from .ats_resolver import valid_board_account
from .normalize import listing_text, LISTING_TEXT_BYTES, LISTING_INPUT_CHARS
from .career_state import StaticHeadingReader, fold, official_no_hiring_statement
from .career_listing import official_role_cards, exact_role_url, official_inline_card_records
from .source_recovery import (
    annotate_recovery, is_unproven_pagination_route, UNPROVEN_PAGINATION_REASON,
)
from .source_nodesk import nodesk_card_dates, nodesk_role_key
from .source_contract import PUBLIC_FEED_PROVIDER_IDS, PUBLIC_JOB_HOSTS
from .recruitee_public import (
    CAREERS as AYBI_CAREERS, FEED as AYBI_FEED, KIND as AYBI_KIND,
    SOURCE as AYBI_SOURCE, DESIGN as AYBI_DESIGN, date_hint, parse_public_feed,
    SHOPWARE_SOURCE, SHOPWARE_CAREERS, SHOPWARE_FEED,
)

RETIRED_SOURCE_IDS = frozenset({"google-jobs", "serpapi", "searxng"})
TERMS = ("wordpress", "woocommerce", "elementor", "gutenberg", "acf")
MATCH = re.compile(r"\b(?:word\s?press|woocommerce|elementor|gutenberg|advanced custom fields|acf|wp[- ]developer|wp[- ]engineer)\b", re.I)
ROLE = re.compile(r"(developer|engineer|designer|specialist|support|architect|programmer|technician|consultant|entwickler|beheerder|\bqa\b|quality assurance|(?:front[- ]?end|frontend|web|technical) (?:team )?lead)", re.I)
SOURCE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,99}\Z")
ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,80}\Z")
UA = "WebactueelVacatureReview/1.0"
MAX_BYTES = 6_000_000
RETRYABLE = {"transport_failure","timeout_or_reset","dns_temporary_failure"}
FIXED = {
    "himalayas": ("https://himalayas.app/jobs/api/search", "himalayas"),
    "jobicy-api": ("https://jobicy.com/api/jobs", "jobicy"),
    "remoshift-open-api": ("https://remoshift.com/api/v1/jobs.open", "remoshift"),
    "devremotely-public-feed": ("https://devremotely.com/feed/jobs.json", "jsonfeed"),
    "remowork-europe-rss": ("https://remowork.life/feeds/jobs?country=europe", "rss"),
    "remote-ok": ("https://remoteok.com/api", "remoteok"),
    "remotive": ("https://remotive.com/api/remote-jobs", "remotive"),
    "arbeitnow-api": ("https://www.arbeitnow.com/api/job-board-api", "arbeitnow"),
    "remotejobs-org": ("https://remotejobs.org/api/v1/jobs", "remotejobs"),
    "working-nomads": ("https://www.workingnomads.com/api/exposed_jobs/", "workingnomads"),
    "remote-landers-api": ("https://remotelanders.com/api/jobs", "remotelanders"),
}
FOURDAY_API = "https://4dayweek.io/api/v2/jobs"
FOURDAY_SOURCE = "four-day-week"
PAGED = {"himalayas", "jobicy", "remoshift", "remotejobs", "arbeitnow", "lever", "wpjson", "fourdayweek"}
TERMINAL = {"complete_query", "partial", "blocked", "unavailable", "page_only"}
FEEDS = {"rss", "jsonfeed", "remoteok", "remotive", "workingnomads", "remotelanders"}


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


class StopScan(Exception):
    def __init__(self, reason, status="blocked", http_status=None):
        super().__init__(reason)
        self.reason, self.status, self.http_status = reason, status, http_status


_CREDENTIAL_COMPONENTS = {
    "token", "secret", "password", "passwd", "authorization", "auth",
    "bearer", "signature", "sig", "credential", "credentials", "session",
    "sessionid", "csrf", "nonce", "jwt", "assertion", "cookie",
}
_KEY_PREFIXES = {"api", "access", "private", "client", "consumer", "signing", "subscription", "aws", "functions", "webhook", "encryption", "master"}
_NAVIGATION_QUERY_ROOTS = {
    "category", "categories", "tag", "tags", "search", "filter", "filters",
    "q", "query", "keyword", "keywords", "page", "pageno", "offset",
    "cursor", "sort", "order", "orderby", "limit", "per", "perpage",
    "start", "from", "after", "before", "count", "size",
}


def query_keys(query):
    # Decode URL-form fields and inspect each bracket component as well as
    # the complete normalized key. Never inspect or rewrite parameter values.
    fields = parse_qsl(query.replace(";", "&"), keep_blank_values=True,
                       max_num_fields=100, errors="strict")
    if any(any(ord(c)<32 or ord(c)==127 for c in k) for k,_ in fields):
        raise ValueError("Invalid query key")
    keys=set()
    for raw,_ in fields:
        # Individual bracket components catch nested credentials, while the
        # complete key also catches split aliases such as api[key].
        for component in [raw, *re.split(r"[\[\]]+",raw)]:
            component=re.sub(r"([a-z0-9])([A-Z])",r"\1_\2",component.strip())
            normalized=re.sub(r"[^A-Za-z0-9]+","_",component).strip("_").casefold()
            if normalized:
                keys.add(normalized)
    return keys


def credential_query_key(key):
    if key in {"oauth_code", "auth_code", "code_verifier", "oauth_verifier"}:
        return True
    parts=set(key.split("_"))
    if parts & _CREDENTIAL_COMPONENTS:
        return True
    compact=key.replace("_","")
    if key=="key" or key.startswith("key_") or ("key" in parts and parts & _KEY_PREFIXES):
        return True
    return any(token in compact for token in (
        "apikey", "accesskey", "privatekey", "clientkey", "consumerkey",
        "signingkey", "secretkey", "keypairid",
    ))


def navigation_query_key(key):
    return (key.split("_",1)[0] in _NAVIGATION_QUERY_ROOTS
            or key == "job_category" or key.startswith("job_category_"))


def safe_url(value):
    if not isinstance(value, str) or len(value) > 8192 or any(ord(c) < 33 for c in value):
        raise StopScan("unsafe_url")
    try:
        u = urlsplit(value)
        h = u.hostname or ""
        if (u.scheme != "https" or u.username is not None or u.password is not None or u.port not in (None, 443)
                or u.fragment or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", h)
                or "." not in h or h.endswith((".local", ".internal", ".localhost", ".test", ".invalid"))
                or any(credential_query_key(k) for k in query_keys(u.query))):
            raise StopScan("unsafe_url")
        try:
            ipaddress.ip_address(h)
        except ValueError:
            pass
        else:
            raise StopScan("literal_ip")
        return u
    except ValueError as e:
        raise StopScan("unsafe_url") from e


def safe_public_ipv4(host):
    # Validate all returned addresses and pin the actual TLS connection.
    infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = {str(item[4][0]) for item in infos}
    parsed = [ipaddress.ip_address(x) for x in addresses]
    if not parsed or any(not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback for ip in parsed):
        raise StopScan("nonpublic_dns")
    ipv4 = sorted(str(ip) for ip in parsed if ip.version == 4)
    if not ipv4:
        raise StopScan("no_public_ipv4", "unavailable")
    return ipv4[0]


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".coverage-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def query_url(base, params):
    u = safe_url(base)
    q = urlencode(params)
    return urlunsplit((u.scheme, u.netloc, u.path or "/", "&".join(x for x in (u.query, q) if x), ""))


MARKETPLACES = {
    "upwork.com", "freelance.nl", "freelancer.nl", "freelancer.com",
    "freelancer.in", "freelancer.co.uk", "freelancer.com.au",
    "freelancer.ca", "freelancer.de", "freelancer.fr",
    "vworker.com", "rentacoder.com", "fiverr.com", "peopleperhour.com",
    "malt.com", "malt.nl", "malt.fr", "guru.com",
}


def is_marketplace(url):
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except (ValueError, TypeError):
        return False
    return any(host == d or host.endswith("." + d) for d in MARKETPLACES)


# Only the existing reviewed Teamtailor routes opt in to offset paging.
# https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide
TEAMTAILOR_PAGE_SIZE = 20
TEAMTAILOR_FEEDS = {
    "https://careers.vaimo.com/jobs.rss": ("company-vaimo", "Vaimo"),
    "https://careers.team.blue/jobs.rss": ("company-team-blue", "team.blue Global"),
    "https://careers.servebolt.com/jobs.rss": ("company-servebolt", "Servebolt"),
}


# Published pagination links only, scoped to exact already-approved feeds.
# RFC 5005 and JSON Feed 1.1 define the link fields. Neither guarantees
# exhaustive current vacancy coverage, so a missing next link stays partial.
EXPLICIT_FEED_SOURCES = {
    "https://wpmudev.com/careers/feed/": ("rss", "company-wpmu-dev"),
    "https://authenticjobs.com/job-feed.xml": ("rss", "authentic-jobs"),
    "https://trulyremotework.com/feed.json": ("jsonfeed", "trulyremotework"),
    **{f"https://jobs.wordpress.net/job_category/{cat}/feed/": ("rss", "wordpress-jobs")
       for cat in ("development", "design", "general", "performance", "plugin-development", "support")},
    **{f"https://weworkremotely.com/categories/remote-{cat}-jobs.rss": ("rss", "we-work-remotely")
       for cat in ("front-end-programming", "customer-support", "design", "programming")},
}
FEED_PAGE_KEYS = frozenset({"page", "paged", "offset", "per_page", "limit", "cursor", "start", "page_size"})


class FeedContractError(ValueError):
    """Only fixed internal reason codes, never arbitrary provider text."""


def explicit_feed_task(task):
    spec = EXPLICIT_FEED_SOURCES.get(task.get("base_url"))
    return bool(spec and task.get("kind") == spec[0]
                and task.get("source_ids") == [spec[1]]
                and task.get("params") == {})


def validated_feed_cursor(task, value):
    # No redirects across scope, guessed paths, extra filters or credentials.
    if not isinstance(value, str) or len(value) > 2048:
        raise FeedContractError("feed_invalid_next_url")
    base, target = safe_url(task["base_url"]), safe_url(value)
    if (target.netloc != base.netloc or target.path != base.path
            or not target.query or ";" in target.query):
        raise FeedContractError("feed_next_url_outside_scope")
    fields = parse_qsl(target.query, keep_blank_values=True, max_num_fields=8,
                       errors="strict")
    if (not fields or len({k for k, _ in fields}) != len(fields)
            or any(k not in FEED_PAGE_KEYS or not v or len(v) > 1024
                   for k, v in fields)):
        raise FeedContractError("feed_invalid_next_query")
    return value


def feed_next(task, url, state, values, records):
    if url != task_url(task, state):
        raise FeedContractError("feed_current_url_mismatch")
    if not values:
        return None
    if len(values) != 1 or not records:
        raise FeedContractError("feed_ambiguous_or_empty_next_page")
    value = validated_feed_cursor(task, values[0])
    # Persisted page URLs and the existing cursor ledger jointly stop loops.
    if value == url or value in [page.get("url") for page in state.get("pages", [])]:
        raise StopScan("repeated_feed_cursor", "partial")
    return value


def rss_next_links(root):
    atom = "{http://www.w3.org/2005/Atom}"
    if root.tag == "rss" and len(root.findall("channel")) == 1:
        head = root.find("channel")
    elif root.tag == atom + "feed":
        head = root
    else:
        return []
    return [node.get("href") for node in head.findall(atom + "link")
            if node.get("rel") == "next"]


# The WordPress Jobs category template publishes its term count, the
# category/feed links, and one bookmark per job row. Use that exact public
# page as an end-of-list witness, never the capped homepage or candidate list.
# https://github.com/WordPress/wordpress.org/tree/trunk/jobs.wordpress.net
WP_CATEGORY_FEEDS = {
    url: url.removesuffix("feed/") for url, spec in EXPLICIT_FEED_SOURCES.items()
    if spec == ("rss", "wordpress-jobs")
}


def wp_category_archive(task):
    return WP_CATEGORY_FEEDS.get(task.get("base_url")) if explicit_feed_task(task) else None


def wp_category_role(value):
    u = safe_url(value)
    if (u.netloc != "jobs.wordpress.net" or u.query
            or not re.fullmatch(r"/job/[a-z0-9-]+/?", u.path)):
        raise FeedContractError("wordpress_category_role_identity")
    return u.path.rstrip("/")


def wp_category_expected(task, url, root, records, state):
    archive = wp_category_archive(task)
    if (not archive or url != task["base_url"] or state.get("pages")
            or state.get("cursor") is not None or root.tag != "rss"
            or len(root.findall("channel")) != 1):
        return None
    channel = root.find("channel")
    # WordPress core RSS2 uses bloginfo_rss("url") for the channel
    # link, and self_link() for atom:self. Bind the latter to this
    # exact category feed before accepting the known homepage form.
    # Never follow the homepage or an arbitrary publisher link.
    links = [n.text for n in channel.findall("link")]
    atom = "{http://www.w3.org/2005/Atom}"
    self_links = [n for n in channel.findall(atom + "link")
                  if n.get("rel") == "self"]
    self_matches = (len(self_links) == 1
                    and self_links[0].get("href") == url
                    and self_links[0].get("type") == "application/rss+xml")
    if (len(links) != 1
            or (self_links and not self_matches)
            or (links[0] != archive
                and not (links[0] in {"https://jobs.wordpress.net/",
                                     "https://jobs.wordpress.net"} and self_matches))
            or len(channel.findall("item")) != len(records)):
        return None
    try:
        roles = [wp_category_role(r.get("link")) for r in records]
    except (StopScan, FeedContractError):
        return None
    if len(roles) != len(set(roles)):
        return None
    return {"archive_url": archive, "roles": sorted(roles)}


def wp_category_witness_cursor(task, state):
    archive = wp_category_archive(task)
    if not archive or state.get("cursor") != archive:
        return False
    pages = state.get("pages", [])
    expected = pages[0].get("wordpress_category_expected") if len(pages) == 1 else None
    if (not isinstance(expected, dict) or expected.get("archive_url") != archive
            or pages[0].get("url") != task["base_url"]
            or not re.fullmatch(r"[0-9a-f]{64}", str(pages[0].get("body_sha256")))
            or not isinstance(expected.get("roles"), list)
            or len(expected["roles"]) != pages[0].get("record_count")
            or any(not isinstance(v, str) or not re.fullmatch(r"/job/[a-z0-9-]+", v)
                   for v in expected["roles"])
            or len(expected["roles"]) != len(set(expected["roles"]))):
        raise FeedContractError("wordpress_category_witness_checkpoint")
    return True


class WordPressCategoryHTML(HTMLParser):
    """Only the jobs-group/category header and exact bookmark job rows."""
    VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self, slug):
        super().__init__(convert_charrefs=True)
        self.slug = slug
        self.stack = []
        self.groups = 0
        self.headers = 0
        self.counts = []
        self.category_links = []
        self.feed_links = []
        self.roles = []
        self.navigation = False
        self.malformed = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        hidden = (tag in {"head", "script", "style", "template", "noscript"}
                  or "hidden" in a or str(a.get("aria-hidden")).lower() == "true"
                  or bool(re.search(r"(display\s*:\s*none|visibility\s*:\s*hidden)",
                                    a.get("style") or "", re.I))
                  or any(x[2] for x in self.stack))
        if not hidden and tag == "div" and "jobs-group" in classes:
            self.groups += 1
        in_group = not hidden and any("jobs-group" in x[1] for x in self.stack)
        header = in_group and tag == "h2" and {"job-cat-item", "job-cat-item-" + self.slug} <= classes
        if header:
            self.headers += 1
        in_header = in_group and any(x[3] for x in self.stack)
        capture = in_header and tag == "span" and "posts-count" in classes
        if in_group and tag == "a":
            href = a.get("href")
            if in_header:
                self.category_links.append(href)
            if any("jobs-count" in x[1] for x in self.stack):
                self.feed_links.append(href)
            if any("job-title" in x[1] for x in self.stack) and "bookmark" in (a.get("rel") or "").split():
                self.roles.append(href)
        if in_group and ("paging-navigation" in classes or "next" in (a.get("rel") or "").split()):
            self.navigation = True
        if tag not in self.VOID:
            self.stack.append((tag, classes, hidden, header, [] if capture else None))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        for item in self.stack:
            if item[4] is not None:
                item[4].append(data)

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        # HTML optional closing tags elsewhere in the page are not relevant.
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                tail = self.stack[i:]
                for j, item in enumerate(tail):
                    if item[4] is not None:
                        self.counts.append("".join(item[4]).strip())
                        if j:
                            self.malformed = True
                if any(x[3] for x in tail[1:]):
                    self.malformed = True
                del self.stack[i:]
                return


def wp_category_witness(task, url, raw, meta, state):
    if not wp_category_witness_cursor(task, state) or url != wp_category_archive(task):
        raise FeedContractError("wordpress_category_witness_url")
    expected = state["pages"][0]["wordpress_category_expected"]["roles"]
    archive = wp_category_archive(task)
    slug = archive.rstrip("/").rsplit("/", 1)[-1]
    count = None
    matched = False
    if (meta.get("status") == 200
            and str(meta.get("content_type", "")).partition(";")[0].strip().lower() == "text/html"):
        p = WordPressCategoryHTML(slug)
        p.feed(raw.decode("utf-8", "strict"))
        p.close()
        if (p.groups == p.headers == 1 and not p.malformed
                and not any("jobs-group" in x[1] for x in p.stack)
                and len(p.counts) == 1 and re.fullmatch(r"\([0-9]{1,5}\)", p.counts[0])
                and set(p.category_links) == {archive, task["base_url"]}
                and p.feed_links == [task["base_url"]]):
            count = int(p.counts[0][1:-1])
            try:
                roles = [wp_category_role(v) for v in p.roles]
                matched = (not p.navigation and count == len(roles) == len(expected)
                           and len(set(roles)) == count and sorted(roles) == expected)
            except (StopScan, FeedContractError):
                pass
    return {"records": 0, "listing": matched, "complete": matched, "next": None,
            "page_key": digest(["wordpress_category_witness", url, hashlib.sha256(raw).hexdigest()]),
            "candidates": [], "remotejobs_ids": [], "remotejobs_total": None,
            "wordpress_category_witness": {"declared_total": count,
                 "feed_role_count": len(expected), "exact_roles_matched": matched,
                 "scope": "public_category_list_only"}}


# The existing WPMU DEV card profile and registered employer page can
# corroborate the bounded RSS response. No published total or terminal
# marker is assumed: a matching public list is not complete pagination.
WPMU_FEED = "https://wpmudev.com/careers/feed/"
WPMU_LISTING = "https://wpmudev.com/careers/"


def wpmu_feed_task(task):
    return (task.get("base_url") == WPMU_FEED and explicit_feed_task(task)
            and task.get("scope") == "bounded_employer_feed")


def wpmu_listing_expected(task, url, root, records, state):
    if (not wpmu_feed_task(task) or url != WPMU_FEED or state.get("pages")
            or state.get("cursor") is not None or not records or root.tag != "rss"
            or len(root.findall("channel")) != 1
            or root.findtext("channel/title") !=
                "Jobs – WPMU DEV – Your All-in-One WordPress Platform"
            or len(root.findall("channel/item")) != len(records)):
        return None
    roles = [exact_role_url(r.get("link"), WPMU_LISTING) for r in records]
    if not all(roles) or len(set(roles)) != len(roles):
        return None
    return {"listing_url": WPMU_LISTING, "roles": sorted(roles)}


def wpmu_listing_cursor(task, state):
    if not wpmu_feed_task(task) or state.get("cursor") != WPMU_LISTING:
        return False
    pages = state.get("pages", [])
    expected = pages[0].get("wpmu_listing_expected") if len(pages) == 1 else None
    if (not isinstance(expected, dict) or expected.get("listing_url") != WPMU_LISTING
            or pages[0].get("url") != WPMU_FEED
            or not re.fullmatch(r"[0-9a-f]{64}", str(pages[0].get("body_sha256")))
            or not isinstance(expected.get("roles"), list) or not expected["roles"]
            or len(expected["roles"]) != pages[0].get("record_count")
            or any(not isinstance(v, str) or exact_role_url(v, WPMU_LISTING) != v
                   for v in expected["roles"])
            or len(set(expected["roles"])) != len(expected["roles"])):
        raise FeedContractError("wpmu_listing_checkpoint_unverifiable")
    return True


def wpmu_listing_observation(task, url, raw, meta, state):
    if not wpmu_listing_cursor(task, state) or url != WPMU_LISTING:
        raise FeedContractError("wpmu_listing_url_mismatch")
    feed_roles = set(state["pages"][0]["wpmu_listing_expected"]["roles"])
    html_task = dict(task, kind="html", base_url=WPMU_LISTING, params={})
    visible = ListingHTML()
    visible.feed(raw.decode("utf-8", "strict"))
    visible.close()
    if re.search(r"verify (?:that )?you are human|checking your browser|attention required|access denied|just a moment",
                 " ".join(visible.visible), re.I):
        raise StopScan("challenge_or_access_denied")
    # Reuse the reviewed exact WPMU card profile, not arbitrary page anchors.
    cards = official_role_cards(html_task, url, raw, meta, {"page": 1, "cursor": None})
    card_roles = {r["url"] for r in cards}
    linked_roles = {u for h, _ in visible.links
                    if (u := exact_role_url(h, WPMU_LISTING)) is not None}
    usable = bool(cards) and card_roles == linked_roles
    extra = [r for r in cards if usable and r["url"] not in feed_roles]
    body_sha = hashlib.sha256(raw).hexdigest()
    found = [c for r in extra if (c := candidate(r, html_task)) is not None]
    for c in found:
        c["listing_evidence"].update(response_url=url, response_sha256=body_sha)
    return {"records": len(extra), "listing": usable, "complete": False, "next": None,
            "page_key": digest(["wpmu_listing_witness", url, body_sha]),
            "candidates": found, "remotejobs_ids": [], "remotejobs_total": None,
            "wpmu_listing_witness": {
                "scope": "visible_official_cards_only", "usable": usable,
                "feed_role_count": len(feed_roles), "visible_card_count": len(card_roles),
                "exact_roles_matched": usable and card_roles == feed_roles,
                "additional_visible_roles": len(card_roles - feed_roles) if usable else None,
                "feed_roles_not_visible": len(feed_roles - card_roles) if usable else None,
                "catalogue_complete": False}}


def teamtailor_paged(task):
    spec = TEAMTAILOR_FEEDS.get(task.get("base_url"))
    return bool(spec and task.get("kind") == "rss"
                and set(task.get("source_ids", ())) == {spec[0], "teamtailor"}
                and task.get("params") == {"per_page": TEAMTAILOR_PAGE_SIZE})


def teamtailor_offset(task, state):
    counts = [p.get("record_count") for p in state.get("pages", [])]
    if any(type(n) is not int or not 1 <= n <= TEAMTAILOR_PAGE_SIZE for n in counts):
        raise ValueError("teamtailor_invalid_checkpoint_counts")
    offset = sum(counts)
    cursor = state.get("cursor")
    if ((offset == 0 and cursor is not None)
            or (offset > 0 and (type(cursor) is not int or cursor != offset))):
        raise ValueError("teamtailor_checkpoint_cursor_mismatch")
    for key in ("teamtailor_ids", "teamtailor_roles"):
        values = state.get(key, [])
        if (not isinstance(values, list) or len(values) != offset
                or any(not isinstance(v, str) or not v for v in values)
                or len(set(values)) != offset):
            raise ValueError("teamtailor_checkpoint_identity_mismatch")
    return offset


def teamtailor_page(task, url, root, records, state):
    spec = TEAMTAILOR_FEEDS[task["base_url"]]
    offset = teamtailor_offset(task, state)
    if (url != task_url(task, state) or root.tag != "rss"
            or len(root.findall("channel")) != 1
            or len(root.findall("channel/item")) != len(records)
            or len(records) > TEAMTAILOR_PAGE_SIZE):
        raise FeedContractError("teamtailor_feed_shape")
    # The official employer careers site uses the exact label Servebolt.com.
    # Keep the pinned feed and same-host role-ID validation; no fuzzy matching.
    allowed_titles = {spec[1]}
    if spec[0] == "company-servebolt":
        allowed_titles.add("Servebolt.com")
    if root.findtext("channel/title") not in allowed_titles:
        raise FeedContractError("teamtailor_channel_identity")
    ids, roles = [], []
    for row in records:
        identity = row.get("guid")
        link = linkval(row.get("link"))
        if (not isinstance(identity, str) or not identity.strip()
                or len(identity) > 200 or not textval(row.get("title")) or not link):
            raise FeedContractError("teamtailor_missing_role_identity")
        u = safe_url(link)
        if (not re.fullmatch(r"/jobs/[1-9][0-9]*(?:-[^/]+)?/?", u.path)
                or (spec[0] != "company-team-blue"
                    and u.hostname != safe_url(task["base_url"]).hostname)):
            raise FeedContractError("teamtailor_invalid_role_link")
        ids.append(identity.strip())
        roles.append(u.hostname + u.path.rstrip("/"))
        if spec[0] == "company-servebolt":
            row["company"] = "Servebolt"
    for seen, current in ((state.get("teamtailor_ids", []), ids),
                          (state.get("teamtailor_roles", []), roles)):
        if len(set(current)) != len(current) or set(seen).intersection(current):
            raise StopScan("teamtailor_overlapping_page", "partial")
    # A short page is not an end marker. Require an empty continuation page;
    # an empty initial response remains an unconfirmed scoped observation.
    return ids, roles, (offset + len(records) if records else None), bool(offset and not records)


def routes_for(rows, specs, policy):
    """Plan every active source exactly once, and de-duplicate shared routes."""
    if not isinstance(policy, dict) or int(policy.get("max_posting_age_days", 0)) < 1:
        raise ValueError("Current Register policy is required")
    if policy.get("target_role_families") != "wordpress_ecosystem":
        raise ValueError("Source batch requires the current WordPress policy")
    active = {}
    for row in rows:
        sid = row.get("source_id")
        if row.get("status") != "active":
            continue
        if not isinstance(sid, str) or not SOURCE_ID.fullmatch(sid) or sid in active:
            raise ValueError("Duplicate or invalid live source")
        active[sid] = {k: str(row.get(k) or "") for k in ("source_id","source_name","source_type","base_url","access_mode","status")}
    if not active:
        raise ValueError("No active sources")
    marketplace_ids = {sid for sid, row in active.items()
                       if policy.get("provider_chain") is True and is_marketplace(row["base_url"])}
    # Voluntarily keep restricted or discontinued sites visible for auditing,
    # but do not schedule HTTP collection against them.
    source_holds = {
        "jobdex-eu": "provider_terms_no_automated_collection",
        "remote-rocketship": "provider_terms_no_automated_collection",
        "jobspresso": "provider_terms_no_automated_collection",
        "remote-com": "provider_catalog_closed",
    }
    tasks = {}
    source_tasks = defaultdict(list)
    def add(ids, base, kind, params=None, scope="bounded_discovery"):
        if policy.get("data_only") is True and kind == "html":
            return
        try:
            safe_url(base)
        except StopScan:
            return
        if kind != "fourdayweek" and safe_url(base).hostname.removeprefix("www.") == "4dayweek.io":
            return
        ids = set(ids)
        # A shared ATS route is authorized only when every required Register
        # source is eligible. Never strip an excluded employer and keep the ATS.
        if (policy.get("provider_chain") is True
                and (ids & marketplace_ids or is_marketplace(base))):
            return
        if ids & RETIRED_SOURCE_IDS or ids.intersection(source_holds):
            return
        if not ids:
            return
        spec = TEAMTAILOR_FEEDS.get(base)
        if (policy.get("data_only") is True and kind == "rss" and spec
                and ids == {spec[0], "teamtailor"} and not params):
            params = {"per_page": TEAMTAILOR_PAGE_SIZE}
        entry = {"base_url":base,"kind":kind,"params":params or {},"scope":scope}
        key = digest(entry)[:24]
        if key not in tasks:
            tasks[key] = {**entry,"task_id":key,"source_ids":[]}
        for sid in sorted(set(ids)):
            if sid in active and sid not in RETIRED_SOURCE_IDS and key not in source_tasks[sid]:
                tasks[key]["source_ids"].append(sid)
                source_tasks[sid].append(key)
    for sid, row in active.items():
        if sid in RETIRED_SOURCE_IDS:
            continue
        if sid in FIXED:
            base, kind = FIXED[sid]
            try:
                registered_host=safe_url(row["base_url"]).hostname.removeprefix("www.")
                pinned_host=safe_url(base).hostname.removeprefix("www.")
            except StopScan:
                continue
            if registered_host!=pinned_host:
                continue
            # These public, documented sources are specific to exact registered IDs.
            if kind in {"himalayas","jobicy","remoshift","remotejobs","jsonfeed"}:
                for term in TERMS:
                    if kind == "himalayas":
                        params = {"q":term,"country":"NL","sort":"recent"}
                    elif kind == "jobicy":
                        params = {"tag":term,"count":100}
                    elif kind == "remoshift":
                        params = {"q":term,"country":"NL","per":25}
                    elif kind == "remotejobs":
                        params = {"q":term,"sort":"recent","limit":50}
                    else:
                        params = {"q":term,"limit":100}
                    add([sid],base,kind,params,"keyword_query")
            else:
                add([sid],base,kind)
    # Use the already reviewed deploy manifest, never guess an employer tenant.
    for spec in specs:
        ids = required_registry_ids(spec)
        if not ids or not ids.issubset(active) or ids & RETIRED_SOURCE_IDS:
            continue
        adapter, account = spec.get("adapter"), spec.get("account")
        if not isinstance(account, str):
            continue
        if not ACCOUNT.fullmatch(account):
            opts = spec.get("options", {})
            if (policy.get("data_only") is not True
                    or not valid_board_account(adapter, account)
                    or not re.fullmatch(r"data-tenant-[a-f0-9]{24}", str(opts.get("registry_source_id", "")))):
                continue
        if adapter == "greenhouse":
            add(ids, f"https://boards-api.greenhouse.io/v1/boards/{account}/jobs","greenhouse",{"content":"true"},"tenant_listing")
        elif adapter == "ashby":
            add(ids,f"https://api.ashbyhq.com/posting-api/job-board/{account}","ashby",{"includeCompensation":"true"},"tenant_listing")
        elif adapter == "lever":
            region = spec.get("options",{}).get("api_region")
            host = "api.eu.lever.co" if region == "eu" else "api.lever.co"
            add(ids,f"https://{host}/v0/postings/{account}","lever",{"mode":"json","limit":100},"tenant_listing")
        elif adapter == "recruitee" and spec.get("options", {}).get("reviewed_board_url"):
            opts = spec["options"]
            if (policy.get("data_only") is not True or spec.get("endpoint")
                    or not re.fullmatch(r"data-tenant-[a-f0-9]{24}", str(opts.get("registry_source_id", "")))
                    or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", account)
                    or account in {"www", "api", "docs", "support", "jobs", "careers", "login"}
                    or opts["reviewed_board_url"] != f"https://{account}.recruitee.com"):
                continue
            add(ids, f"https://{account}.recruitee.com/api/feeds/offers.xml",
                AYBI_KIND, scope="tenant_listing")
        elif adapter in {"gem", "polymer"} and spec.get("options", {}).get("reviewed_board_url"):
            opts = spec["options"]
            if (policy.get("data_only") is not True or spec.get("endpoint")
                    or not str(opts.get("registry_source_id", "")).startswith("data-tenant-")):
                continue
            if opts["reviewed_board_url"] != f"https://jobs.{adapter}.com/{account}" and adapter == "gem":
                continue
            if adapter == "gem":
                add(ids, f"https://api.gem.com/job_board/v0/{account}/job_posts/",
                    "gem", scope="tenant_listing")
            elif opts["reviewed_board_url"] == f"https://jobs.polymer.co/{account}":
                add(ids, f"https://api.polymer.co/v1/hire/organizations/{account}/jobs",
                    "polymer", scope="tenant_listing")
        elif adapter in {"smartrecruiters", "pinpoint", "teamtailor"} and spec.get("options", {}).get("reviewed_board_url"):
            # Dynamic bindings are generated only by data_first_plan after the
            # controller's independent employer/tenant check. No arbitrary endpoints.
            opts = spec["options"]
            if policy.get("data_only") is not True or spec.get("endpoint") or not str(opts.get("registry_source_id", "")).startswith("data-tenant-"):
                continue
            board = opts["reviewed_board_url"]
            if adapter == "smartrecruiters":
                if board not in {f"https://jobs.smartrecruiters.com/{account}", f"https://careers.smartrecruiters.com/{account}"}:
                    continue
                add(ids, f"https://api.smartrecruiters.com/v1/companies/{account}/postings",
                    "smartrecruiters", {"limit": 100, "destination": "PUBLIC"}, "tenant_listing")
            else:
                if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", account):
                    continue
                host = f"{account}.teamtailor.com" if adapter == "teamtailor" else f"{account}.pinpointhq.com"
                if board != f"https://{host}":
                    continue
                if adapter == "teamtailor":
                    add(ids, f"https://{host}/jobs.rss", "rss", scope="bounded_employer_feed")
                else:
                    add(ids, f"https://{host}/postings.json", "pinpoint", scope="tenant_language_listing")
        elif adapter == "workable":
            # Use only already reviewed, active Register-bound public tenants.
            endpoint = spec.get("endpoint")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,80}", account):
                continue
            if endpoint:
                if (endpoint != "https://apply.workable.com/api/v1/widget/accounts/587418"
                        or account != "rocket-dot-n-et" or spec.get("employer") != "Rocket.net"):
                    continue
                add(ids, endpoint, "workable", scope="tenant_listing")
            elif account == "humanmade" and spec.get("employer") == "Human Made":
                # Verified official public widget; legacy documented URL returns 302.
                add(ids, "https://apply.workable.com/api/v1/widget/accounts/humanmade",
                    "workable", {"details":"true"}, "tenant_listing")
            elif (account, spec.get("employer"), frozenset(ids)) in {
                ("crowd-favorite", "Crowd Favorite", frozenset({"workable", "company-crowd-favorite"})),
                ("awesomemotive", "Awesome Motive", frozenset({"workable", "company-awesome-motive"})),
                ("defiant", "Defiant / Wordfence", frozenset({"workable", "company-wordfence"})),
            }:
                # Exact reviewed tenants; retain description-based discovery.
                add(ids, f"https://apply.workable.com/api/v1/widget/accounts/{account}",
                    "workable", {"details":"true"}, "tenant_listing")
            else:
                add(ids, f"https://www.workable.com/api/accounts/{account}", "workable",
                    {"details":"true"}, "tenant_listing")
        elif adapter == "personio":
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}", account):
                continue
            language = spec.get("options",{}).get("language",spec.get("listing_language","en"))
            if language not in {"en","nl"} or spec.get("endpoint"):
                continue
            # One enabled language does not prove all possible language variants.
            tld = "com"
            if spec.get("options", {}).get("reviewed_board_url"):
                opts = spec["options"]
                tld = opts.get("personio_tld")
                if (policy.get("data_only") is not True or tld not in {"com", "de"}
                        or opts["reviewed_board_url"] != f"https://{account}.jobs.personio.{tld}"
                        or not str(opts.get("registry_source_id", "")).startswith("data-tenant-")):
                    continue
                # Both allowed listing languages; never claim all translations.
                for lang in ("en", "nl"):
                    add(ids, f"https://{account}.jobs.personio.{tld}/xml", "personio",
                        {"language":lang}, "tenant_language_listing")
            else:
                add(ids, f"https://{account}.jobs.personio.{tld}/xml", "personio",
                    {"language":language}, "tenant_language_listing")
        elif adapter in {"wordpressjobs","weworkremotely","teamtailor"}:
            # Exact static documented RSS endpoints already in the repository.
            endpoint = spec.get("endpoint")
            if endpoint and urlsplit(endpoint).hostname in {"jobs.wordpress.net","weworkremotely.com","careers.servebolt.com"}:
                add(ids,endpoint,"rss")
    # Reviewed exact public tenant/listing routes. No inferred tenants or
    # redirect fallback after a provider denies access.
    bound_routes = (
        ("company-netguru", "workable", "https://apply.workable.com/netguru/",
         "https://apply.workable.com/api/v1/widget/accounts/netguru", "workable", {"details":"true"}, "tenant_listing"),
        ("company-superside", "lever", "https://api.lever.co/v0/postings/superside?mode=json",
         "https://api.lever.co/v0/postings/superside", "lever", {"mode":"json","limit":100}, "tenant_listing"),
        ("company-team-blue", "teamtailor", "https://careers.team.blue/",
         "https://careers.team.blue/jobs.rss", "rss", {}, "bounded_group_feed"),
        ("company-vaimo", "teamtailor", "https://careers.vaimo.com/jobs",
         "https://careers.vaimo.com/jobs.rss", "rss", {}, "bounded_employer_feed"),
        ("company-wpmu-dev", None, "https://wpmudev.com/careers/",
         "https://wpmudev.com/careers/feed/", "rss", {}, "bounded_employer_feed"),
        (SHOPWARE_SOURCE, None, SHOPWARE_CAREERS, SHOPWARE_FEED,
         AYBI_KIND, {}, "bounded_employer_feed"),
        ("company-godaddy", None, "https://careers.godaddy/",
         "https://careers.godaddy/jobs/search", "html", {}, "bounded_discovery"),
    )
    for sid, provider, registered, endpoint, kind, params, scope in bound_routes:
        row = active.get(sid)
        if (not row or source_tasks[sid] or row["base_url"] != registered
                or row["source_type"] != "employer_direct"
                or not (row["access_mode"].startswith("public_") or row["access_mode"] == "official_careers")
                or (provider is not None and (provider not in active
                    or active[provider]["source_type"] != "ats"
                    or active[provider]["base_url"].rstrip("/") !=
                       {"workable":"https://apply.workable.com","lever":"https://jobs.lever.co",
                        "teamtailor":"https://www.teamtailor.com"}[provider]
                    or not (active[provider]["access_mode"].startswith("public_")
                            or (provider=="teamtailor" and active[provider]["access_mode"]=="official_ats"))))):
            continue
        add([sid, provider] if provider=="teamtailor" else [sid],endpoint,kind,params,scope)
    # Exact publisher-advertised job feeds. These are bounded discovery,
    # never complete catalogs. No blog/feed guessing or broad URL following.
    for sid, base, mode, endpoint, kind in (
        ("authentic-jobs", "https://authenticjobs.com/", "public_web",
         "https://authenticjobs.com/job-feed.xml", "rss"),
        ("trulyremotework", "https://trulyremotework.com/", "public_web",
         "https://trulyremotework.com/feed.json", "jsonfeed"),
    ):
        row = active.get(sid)
        if (row and not source_tasks[sid] and row["base_url"] == base
                and row["source_type"] == "job_board" and row["access_mode"] == mode):
            add([sid], endpoint, kind)
    row = active.get(FOURDAY_SOURCE)
    if (row and not source_tasks[FOURDAY_SOURCE]
            and row["source_type"] == "job_board"
            and row["base_url"] == "https://4dayweek.io/jobs"
            and row["access_mode"] == "public_web+account_optional"):
        for term in TERMS:
            add([FOURDAY_SOURCE], FOURDAY_API, "fourdayweek",
                {"q": term, "posted_after": min(14, int(policy["max_posting_age_days"])),
                 "limit": 25}, "keyword_query")
    aybi = active.get(AYBI_SOURCE)
    if (aybi and aybi["base_url"] == AYBI_CAREERS and aybi["source_type"] == "employer_direct"
            and aybi["access_mode"] == "official_careers"):
        add([AYBI_SOURCE], AYBI_FEED, AYBI_KIND, scope="tenant_listing")
    for sid,row in active.items():
        if sid in RETIRED_SOURCE_IDS or sid in {AYBI_SOURCE, FOURDAY_SOURCE} or source_tasks[sid] or sid in FIXED:
            continue
        if (sid == "company-hostinger" and row["source_type"] == "employer_direct"
                and row["base_url"] == "https://www.hostinger.com/career"
                and row["access_mode"] == "official_careers"):
            # Independently verified canonical employer listing, not redirect
            # replay. The regular reader still applies the same access policy.
            add([sid], "https://www.hostinger.com/careers", "html")
            continue
        if row["source_type"] == "ats":
            # Generic ATS marketing site is not an all-employer vacancy catalog.
            continue
        base = row["base_url"]
        if not base or not (row["access_mode"].startswith("public_") or row["access_mode"] == "official_careers"):
            continue
        kind = "wpjson" if "/wp-json/wp/v2/" in base else "html"
        add([sid],base,kind)
    source_rows = []
    for sid,row in active.items():
        route_ids = source_tasks[sid]
        source_rows.append({**row,"task_ids":route_ids,
            "reason":"retired_by_user" if sid in RETIRED_SOURCE_IDS else "excluded_marketplace" if sid in marketplace_ids else source_holds.get(sid) or (None if route_ids else "documented_api_binding_required_no_html" if sid==FOURDAY_SOURCE else "exact_listing_or_tenant_search_required")})
    # Prioritize precise WordPress routes, not a specific employer.
    order = sorted(tasks, key=lambda k: (0 if tasks[k]["kind"] in {"himalayas","jobicy","remoshift","jsonfeed","remotejobs","rss","wpjson"} else 1 if tasks[k]["kind"] in {"ashby","greenhouse","lever","workable","personio",AYBI_KIND} else 2,k))
    if policy.get("provider_chain") is True:
        for item in tasks.values():
            # Provider records often omit the employer name. Use only a
            # single already-active registered tenant binding, never a
            # guessed slug, generic provider or group name as legal proof.
            if item["scope"] not in {"tenant_listing", "tenant_language_listing",
                                      "bounded_employer_feed"}:
                continue
            employers = [active[sid] for sid in item["source_ids"]
                         if active[sid]["source_type"] == "employer_direct"]
            if len(employers) == 1 and employers[0]["source_name"]:
                item["registered_employer_hint"] = {
                    "source_id": employers[0]["source_id"],
                    "name": employers[0]["source_name"][:180],
                }
        # First-party bulk records with descriptions before broad feeds,
        # then generic HTML. Do not reduce source coverage or pagination.
        order = sorted(order, key=lambda k: (
            0 if tasks[k]["scope"] in {"tenant_listing", "tenant_language_listing",
                                      "bounded_employer_feed", "bounded_group_feed"} else
            2 if tasks[k]["kind"] == "html" else 1))
    plan = {"sources":source_rows,"tasks":[tasks[k] for k in order],
            "registry_snapshot_sha256":digest(list(active.values())),"config_snapshot_sha256":digest(policy)}
    # Only the new controller mode adds this binding; legacy direct plans and
    # checkpoints keep their existing fingerprints.
    if policy.get("provider_chain") is True:
        plan["provider_exclusions"]=sorted(set(policy.get("excluded_providers",[])))
    plan["plan_sha256"] = digest(plan)
    return plan


class PublicReader:
    """No cookies, credentials, proxies, redirects, JavaScript or writes."""
    def __init__(self, timeout=7):
        self.timeout = timeout
        self.robots = {}
        self.denied_hosts = {}
        self.locks = defaultdict(threading.Lock)
        self.meta_lock = threading.Lock()
        self.last = {}
        self.ips = {}
        self.context = ssl.create_default_context()
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2

    def _raw(self,url,limit=MAX_BYTES):
        u = safe_url(url)
        h = u.hostname
        ip = self.ips.get(h)
        if not ip:
            ip = safe_public_ipv4(h)
            self.ips[h] = ip
        con = http.client.HTTPSConnection(h,443,timeout=self.timeout,context=self.context)
        sock = socket.create_connection((ip,443),timeout=self.timeout)
        try:
            con.sock = self.context.wrap_socket(sock,server_hostname=h)
            path = (u.path or "/") + ("?" + u.query if u.query else "")
            con.request("GET",path,headers={"User-Agent":UA,"Accept":"application/json, application/rss+xml, application/xml, text/html;q=0.9, */*;q=0.2","Accept-Encoding":"identity","Connection":"close"})
            r = con.getresponse()
            meta = {"status":r.status,"content_type":r.getheader("Content-Type",""),"date":r.getheader("Date"),"age":r.getheader("Age"),"retry_after":r.getheader("Retry-After"),"x_wp_total_pages":r.getheader("X-WP-TotalPages"),"location":r.getheader("Location")}
            if r.status != 200:
                return meta,b""
            if r.getheader("Content-Encoding","identity").lower() not in ("","identity"):
                raise StopScan("unsupported_encoding","unavailable")
            length = r.getheader("Content-Length")
            if length and length.isdecimal() and int(length)>limit:
                raise StopScan("response_cap","unavailable")
            raw = r.read(limit+1)
            if len(raw)>limit:
                raise StopScan("response_cap","unavailable")
            return meta,raw
        finally:
            con.close()
            sock.close()

    def get(self,url):
        u = safe_url(url)
        host = u.hostname
        # 4dayweek terms authorize the documented API, not automated site
        # scraping. No arbitrary alternate route or recovery HTML read.
        if host.removeprefix("www.") == "4dayweek.io" and not (
                host == "4dayweek.io" and u.path == "/api/v2/jobs"):
            raise StopScan("terms_disallow")
        with self.meta_lock:
            lock = self.locks[host]
        with lock:
            if host in self.denied_hosts:
                raise StopScan(self.denied_hosts[host])
            if host not in self.robots:
                ru = f"https://{host}/robots.txt"
                meta,raw = self._raw(ru,512_000)
                if meta["status"] in (404,410):
                    self.robots[host] = None
                elif meta["status"] == 200 and "html" not in meta["content_type"].lower() and not raw.lstrip().startswith(b"<"):
                    rp = RobotFileParser(ru)
                    rp.parse(raw.decode("utf-8",errors="replace").splitlines())
                    self.robots[host] = rp
                else:
                    reason = "robots_unavailable_or_denied"
                    self.denied_hosts[host] = reason
                    raise StopScan(reason,http_status=meta["status"])
            rp = self.robots[host]
            if rp is not None and not rp.can_fetch(UA,url):
                raise StopScan("robots_disallow")
            delay = max(1.1 if host == "4dayweek.io" else 0.35,
                        float((rp.crawl_delay(UA) if rp else None) or 0))
            rate = rp.request_rate(UA) if rp else None
            if rate and rate.requests:
                delay = max(delay,rate.seconds/rate.requests)
            if delay > 8:
                raise StopScan("provider_crawl_delay_exceeds_round","unavailable")
            pause = delay-(time.monotonic()-self.last.get(host,0))
            if pause>0:
                time.sleep(pause)
            try:
                meta,raw = self._raw(url)
            finally:
                self.last[host] = time.monotonic()
            status = meta["status"]
            if status in (401,403,429):
                self.denied_hosts[host] = f"http_{status}"
                raise StopScan(f"http_{status}",http_status=status)
            if status != 200:
                raise StopScan(f"http_{status}_no_redirect_or_retry","unavailable",status)
            return meta,raw


class ListingHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[]
        self.jsonld=[]
        self.next=[]
        self.anchor=None
        self.script=None
        self.visible=[]
        self.skip=0
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="a":
            self.anchor=[a.get("href") or "",a.get("aria-label") or ""]
        if tag in ("link","a") and "next" in (a.get("rel") or "").lower().split() and a.get("href"):
            self.next.append(a["href"])
        if tag=="script" and (a.get("type") or "").lower()=="application/ld+json":
            self.script=[]
        if tag in ("script","style","noscript"):
            self.skip+=1
    def handle_data(self,s):
        if self.script is not None:
            self.script.append(s)
        if not self.skip:
            if self.anchor is not None:
                self.anchor[1]+=" "+s
            if len(self.visible)<3000:
                self.visible.append(s.strip()[:160])
    def handle_endtag(self,tag):
        if tag=="a" and self.anchor is not None:
            self.links.append(self.anchor)
            self.anchor=None
        if tag=="script" and self.script is not None:
            self.jsonld.append("".join(self.script))
            self.script=None
        if tag in ("script","style","noscript"):
            self.skip=max(0,self.skip-1)


def textval(v,cap=400):
    if isinstance(v,dict):
        v=v.get("name") or v.get("rendered") or v.get("value")
    if isinstance(v,list):
        return ", ".join(textval(x,cap) for x in v)[:cap]
    if not isinstance(v,(str,int,float)) or isinstance(v,bool):
        return ""
    return re.sub(r"\s+"," ",re.sub(r"<[^>]{1,500}>"," ",unescape(str(v)))).strip()[:cap]


def linkval(value,base=None):
    if not isinstance(value,str) or not value.strip():
        return None
    try:
        url=urljoin(base,value) if base else value
        u=urlsplit(url)
        url=urlunsplit((u.scheme,u.netloc,u.path,u.query,""))
        safe_url(url)
        return url
    except (StopScan,ValueError):
        return None


_ROLE_URL_FIELDS = ("detail_url", "absolute_url", "hostedUrl", "jobUrl", "url", "link", "redirect_url", "guid")
_APPLY_URL_FIELDS = ("applicationLink", "apply_url", "applyUrl", "absolute_url", "jobUrl")
_PINPOINT_COMPENSATION_FIELDS = ("compensation_minimum", "compensation_maximum",
                                 "compensation_currency", "compensation_frequency")


def _bound_role_record(record, role, apply=None):
    """After exact role validation, do not emit any unchecked URL alias."""
    clean = {k: v for k, v in record.items()
             if k not in _ROLE_URL_FIELDS and k not in _APPLY_URL_FIELDS}
    clean["url"] = role
    if apply is not None:
        clean["apply_url"] = apply
    return clean


_LISTING_FIELDS = (
    "first_published", "updated_at", "publishedAt", "createdAt", "datePosted",
    "published_at", "published_on", "created_at", "pubDate", "published",
    "updated", "date_published", "publication_date", "validThrough",
    "application_deadline", "workplaceType", "remoteStatus", "isRemote",
    "remote", "location", "locations", "locationRestrictions", "secondaryLocations",
    "candidate_required_location", "jobGeo", "country", "categories",
    "employmentType", "employment_type", "salaryRange", "compensation",
    "baseSalary", "salary", "salary_text", "annualSalaryMin", "annualSalaryMax",
    "salaryMin", "salaryMax", "currency", "posted_at", "expires_at",
    "work_arrangement", "contract_type", "schedule_type", "hours_per_week_min",
    "hours_per_week_max", "salary_min", "salary_max", "salary_currency", "salary_period",
    *_PINPOINT_COMPENSATION_FIELDS,
)


def _listing_evidence(record, task, rid):
    """Keep the already imported public text/fields, never trust them as fit.

    No new requests, no candidate profile and no arbitrary raw record export.
    Bounded values and provenance travel with the specific observation.
    """
    blocks, fields = [], []
    clipped = record.get("_description_truncated") is True
    def append(value, field):
        nonlocal clipped
        text, cut = listing_text(value)
        clipped |= cut
        if text and text not in blocks:
            blocks.append(text)
            fields.append(field)
        return bool(text)

    primary = ("descriptionPlain", "content_plain", "full_description", "descriptionHtml", "jobDescription",
               "description", "content_text", "content_html", "encoded", "content", "summary")
    if task.get("base_url") == "https://wpmudev.com/careers/feed/":
        # Publisher content:encoded can be richer than the description excerpt.
        primary = ("encoded", "description")
    for field in primary:
        if append(record.get(field), field):
            break
    if task["kind"] == "pinpoint":
        append(record.get("key_responsibilities"), "key_responsibilities")
        append(record.get("skills_knowledge_expertise"), "skills_knowledge_expertise")
    if task["kind"] == "lever":
        extra = record.get("lists")
        if isinstance(extra, list):
            clipped |= len(extra) > 64
            for section in extra[:64]:
                if isinstance(section, dict):
                    append(section.get("text"), "lists.heading")
                    append(section.get("content"), "lists.content")
        append(record.get("additionalPlain") or record.get("additional"), "additional")
        append(record.get("salaryDescriptionPlain") or record.get("salaryDescription"), "salaryDescription")
    text = "\n\n".join(blocks).encode("utf-8")
    clipped |= len(text) > LISTING_TEXT_BYTES
    text = text[:LISTING_TEXT_BYTES].decode("utf-8", errors="ignore")
    facts, omitted, fact_bytes = {}, [], 0
    for key in _LISTING_FIELDS:
        value = record.get(key)
        if value is None or value == "":
            continue
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                                 separators=(",", ":")).encode("utf-8")
        except (ValueError, TypeError, RecursionError, UnicodeError):
            omitted.append(key)
            continue
        if len(encoded) > 4096 or fact_bytes + len(encoded) > 12000:
            omitted.append(key)
            continue
        fact_bytes += len(encoded)
        facts[key] = copy.deepcopy(value)
    return {"provider": task["kind"], "scope": task.get("scope", "bounded_discovery"),
            "observed_source_ids": list(task["source_ids"]), "provider_record_id": rid,
            "text": text, "text_fields": list(dict.fromkeys(fields)),
            "text_status": "truncated" if clipped else "summary_only" if fields == ["summary"] else
                           "provided_text" if text else "missing",
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "provider_fields": facts, "omitted_fields": omitted,
            "verification_status": "untrusted_listing_evidence",
            **({"registered_employer_hint": copy.deepcopy(task["registered_employer_hint"])}
               if "registered_employer_hint" in task else {})}


def _listing_preference(candidate):
    evidence = candidate.get("listing_evidence") or {}
    scope = evidence.get("scope")
    return (0 if scope in {"tenant_listing", "tenant_language_listing", "bounded_employer_feed"}
            else 1 if scope == "bounded_group_feed" else 2,
            {"provided_text": 0, "truncated": 1, "summary_only": 2, "missing": 3}.get(
                evidence.get("text_status"), 4))


def candidate(record,task):
    kind=task["kind"]
    if kind=="ashby" and record.get("isListed") is False:
        return None
    if kind=="workingnomads":
        # Match the existing publicfeeds contract before any URL normalization.
        try:
            u=safe_url(record.get("url"))
            if (u.hostname not in PUBLIC_JOB_HOSTS["working-nomads"] or u.port is not None
                    or u.query or u.fragment or not re.fullmatch(r"/job/go/[0-9]+/?",u.path)):
                return None
        except StopScan:
            return None
    ext=record.get("_job") if isinstance(record.get("_job"),dict) else {}
    title=textval(record.get("jobTitle") or record.get("job_title") or record.get("position") or record.get("title") or record.get("text") or record.get("name"),240)
    if not title or not (ROLE.search(title) or MATCH.search(title)):
        return None
    # Read the full bounded imported description (including Lever lists),
    # rather than discarding it after the preliminary title/body filter.
    listing = _listing_evidence(record, task, "")
    body = listing["text"]
    exact_aybi_design = (kind == AYBI_KIND and task.get("source_ids") == [AYBI_SOURCE]
                         and task.get("base_url") == AYBI_FEED and AYBI_DESIGN.search(title))
    # SmartRecruiters public list rows may omit descriptions. Keep plausible
    # technical titles for scope review, never infer a WordPress match.
    incomplete_list = kind in {"smartrecruiters", "polymer"} and not body and ROLE.search(title)
    if not title or not (exact_aybi_design or incomplete_list or MATCH.search(title+" "+body+" "+textval(record.get("tags"),1000))):
        return None
    # A provider hint is never first-party publication or compensation proof.
    company=textval(record.get("companyName") or record.get("company_name") or record.get("company") or record.get("employer") or record.get("hiringOrganization") or ext.get("company"),180)
    if not company and isinstance(task.get("registered_employer_hint"),dict):
        company=textval(task["registered_employer_hint"].get("name"),180)
    url=next((v for key in _ROLE_URL_FIELDS if (v:=linkval(record.get(key),task["base_url"] if key=="link" else None))),None)
    apply=linkval(record.get("applicationLink") or record.get("apply_url") or record.get("applyUrl") or record.get("absolute_url") or record.get("jobUrl"))
    if kind=="workingnomads":
        url,apply=record["url"],None
    if kind in PUBLIC_FEED_PROVIDER_IDS:
        # Match the existing PublicFeedsAdapter contract: only its pinned
        # official provider host can attribute a job URL to this source.
        source_id=PUBLIC_FEED_PROVIDER_IDS[kind]
        if source_id not in task["source_ids"]:
            return None
        url=linkval(record.get("url"))
        if not url:
            return None
        try:
            u=safe_url(url)
        except StopScan:
            return None
        if u.hostname not in PUBLIC_JOB_HOSTS[source_id]:
            return None
        # Other public feeds use the canonical role URL as their apply hint.
        # Working Nomads explicitly has no verified apply URL.
        apply=None if kind=="workingnomads" else url
    if not url and not apply:
        return None
    rid=textval(record.get("guid") or record.get("id") or record.get("slug") or url or apply,1000)
    if not rid:
        return None
    listing["provider_record_id"] = rid
    return {"listing_evidence":listing,"identity":digest([kind,company,rid,title if kind=="html" else None]),"source_ids":task["source_ids"],"provider":kind,
        "title":title,"employer":company,"url":url or apply,"apply_url_hint":apply,
        "provider_date":textval((date_hint(record.get("first_published")) if kind == "greenhouse" else "") or record.get("datePosted") or record.get("date_published") or record.get("pubDate") or record.get("pub_date") or record.get("publication_date") or record.get("posted_at") or record.get("published_at") or record.get("publishedAt") or record.get("created_at") or record.get("date"),80),
        "location_hint":textval(record.get("jobGeo") or record.get("location") or record.get("locations") or record.get("locationRestrictions") or record.get("candidate_required_location") or record.get("region") or ext.get("location"),260),
        "salary_hint":textval(record.get("salary") or record.get("salary_text") or record.get("salaryRange") or record.get("annualSalaryMin") or record.get("baseSalary") or record.get("compensation") or ext.get("salary"),200),
        "wordpress_in_title":bool(MATCH.search(title)),"shopify_mentioned":bool(re.search(r"\bshopify\b",title+" "+body,re.I)),
        "verification_status":"discovery_only"}


def empty_employer_feed(task, url, meta, state, records, *, clean_empty_xml=False):
    """Only a known scoped public feed, never the whole provider or employer."""
    if records or meta.get("status") != 200 or state.get("page") != 1 or state.get("cursor") is not None:
        return None
    content_type = str(meta.get("content_type", "")).partition(";")[0].strip().lower()
    ids = task.get("source_ids") or []
    if (task["kind"] == "wpjson" and ids == ["company-elementor"] and content_type == "application/json"
            and task["base_url"] == "https://elementor.careers/wp-json/wp/v2/internal-jobs"
            and url == task["base_url"] + "?per_page=100&page=1" and meta.get("x_wp_total_pages") == "0"):
        return {"source_id": "company-elementor", "scope": "public_internal_jobs_feed",
                "evidence_kind": "empty_json_with_zero_total_pages"}
    if (task["kind"] == "personio" and clean_empty_xml
            and "company-syde" in ids and set(ids) <= {"company-syde", "personio"}
            and content_type in {"text/xml", "application/xml"}
            and task["base_url"] == "https://syde.jobs.personio.com/xml"
            and task.get("scope") == "tenant_language_listing"
            and task.get("params") == {"language": "en"} and url == task["base_url"] + "?language=en"):
        return {"source_id": "company-syde", "scope": "public_english_employer_feed",
                "evidence_kind": "empty_validated_personio_xml"}
    return None


# Personio exposes its employer career page and language-specific public XML
# feed. A fresh exact-tenant page can corroborate an otherwise bounded empty
# English feed. The same reader still enforces robots, egress and HTTP policy.
# This is not a permanent employer exclusion or a claim about other languages.
SYDE_FEED_BASE = "https://syde.jobs.personio.com/xml"
SYDE_FEED = SYDE_FEED_BASE + "?language=en"
SYDE_LISTING = "https://syde.jobs.personio.com/"
SYDE_EMPTY = {"source_id": "company-syde", "scope": "public_english_employer_feed",
              "evidence_kind": "empty_validated_personio_xml"}


def syde_feed_task(task):
    ids = task.get("source_ids") or []
    return (task.get("kind") == "personio" and "company-syde" in ids
            and set(ids) <= {"company-syde", "personio"}
            and task.get("base_url") == SYDE_FEED_BASE
            and task.get("scope") == "tenant_language_listing"
            and task.get("params") == {"language": "en"})


def syde_fresh_response(meta):
    # Refuse stale/undated captures and malformed cache headers. No replay of
    # historical no-hiring observations into a new run.
    try:
        date = parsedate_to_datetime(meta.get("date") or "")
        if date.tzinfo is None:
            return False
        elapsed = (datetime.now(timezone.utc) - date).total_seconds()
        age = meta.get("age")
        if age is not None and not re.fullmatch(r"[0-9]{1,6}", str(age)):
            return False
        return -60 <= elapsed <= 600 and (age is None or int(age) <= 600)
    except (TypeError, ValueError, OverflowError):
        return False


def syde_listing_cursor(task, state):
    if not syde_feed_task(task) or state.get("cursor") != SYDE_LISTING:
        return False
    pages = state.get("pages", [])
    if len(pages) != 1 or state.get("page") != 2:
        raise FeedContractError("syde_listing_checkpoint_unverifiable")
    page = pages[0]
    if (page.get("url") != SYDE_FEED or page.get("status") != 200
            or page.get("record_count") != 0 or page.get("empty_employer_feed") != SYDE_EMPTY
            or not re.fullmatch(r"[0-9a-f]{64}", str(page.get("body_sha256")))):
        raise FeedContractError("syde_listing_checkpoint_unverifiable")
    return True


class SydeBoardReader(StaticHeadingReader):
    def __init__(self):
        super().__init__()
        self.langs = []
        self.titles = []
        self.title_parts = None
        self.main_count = 0
        self.main_depths = []
        self.main_text = []
        self.role_or_next = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.langs.append((a.get("lang") or "").lower())
        if tag == "title":
            self.title_parts = []
        if tag in {"a", "link", "form"}:
            href = a.get("href") or a.get("action") or ""
            try:
                path = urlsplit(urljoin(SYDE_LISTING, href)).path
            except ValueError:
                self.role_or_next = True
                path = ""
            if (re.search(r"/(?:job|jobs)/[^/]+", path, re.I)
                    or "next" in (a.get("rel") or "").lower().split()):
                self.role_or_next = True
        # Treat common CSS-hidden content as hidden, in addition to the base
        # reader's hidden, aria-hidden, inline-style and script checks.
        if set((a.get("class") or "").split()) & {"hidden", "d-none", "sr-only", "visually-hidden"}:
            attrs = [*attrs, ("hidden", "")]
        before = len(self.stack)
        super().handle_starttag(tag, attrs)
        if (len(self.stack) > before
                and (tag == "main" or (a.get("role") or "").lower() == "main")):
            self.main_count += 1
            self.main_depths.append(len(self.stack))

    def handle_data(self, text):
        if self.title_parts is not None:
            self.title_parts.append(text)
        if self.main_depths and self.stack and not self.stack[-1][1]:
            self.main_text.append(fold(text))
        super().handle_data(text)

    def handle_endtag(self, tag):
        if tag == "title" and self.title_parts is not None:
            self.titles.append(fold("".join(self.title_parts)))
            self.title_parts = None
        super().handle_endtag(tag)
        self.main_depths = [n for n in self.main_depths if n <= len(self.stack)]


def syde_listing_observation(task, url, raw, meta, state):
    if not syde_listing_cursor(task, state) or url != SYDE_LISTING:
        raise FeedContractError("syde_listing_url_mismatch")
    page = state["pages"][0]
    html = raw.decode("utf-8", "strict")
    reader = SydeBoardReader()
    reader.feed(html)
    reader.close()
    visible = " ".join(reader.text)
    if re.search(r"verify (?:that )?you are human|checking your browser|attention required|access denied|just a moment",
                 visible, re.I):
        raise StopScan("challenge_or_access_denied")
    fresh = (syde_fresh_response(meta)
             and syde_fresh_response({"date": page.get("response_date"), "age": page.get("cache_age")}))
    usable = (meta.get("status") == 200 and
              str(meta.get("content_type", "")).partition(";")[0].strip().lower() == "text/html"
              and fresh and len(reader.langs) == 1 and reader.langs[0] in {"en", "en-us", "en-gb"}
              and reader.titles == ["jobs at syde gmbh"]
              and reader.main_count == 1 and "open positions" in reader.headings
              and "open positions" in reader.main_text
              and reader.main_text.count("no open positions at the moment") == 1
              and not reader.role_or_next
              and not re.search(r"\bJobPosting\b", html, re.I)
              and not re.search(
                  r"\b(?:[1-9]\d*\s+(?:(?:open|active|available|current)\s+)?"
                  r"(?:positions?|jobs?|roles?|vacanc(?:y|ies))\b|"
                  r"(?:positions?|jobs?|roles?|vacanc(?:y|ies))\s*[:(]\s*[1-9]\d*\b)",
                  " ".join(reader.main_text), re.I))
    body_sha = hashlib.sha256(raw).hexdigest()
    return {"records": 0, "listing": usable, "complete": usable, "next": None,
            "page_key": digest(["syde_listing_witness", url, body_sha]),
            "candidates": [], "remotejobs_ids": [], "remotejobs_total": None,
            "syde_listing_witness": {
                "scope": "public_english_employer_feed", "language": "en",
                "feed_body_sha256": page["body_sha256"], "fresh_responses": fresh,
                "confirmed": usable, "employer_exclusion": False}}


def parse_page(task,url,raw,meta,state):
    if wp_category_witness_cursor(task, state):
        return wp_category_witness(task, url, raw, meta, state)
    if wpmu_listing_cursor(task, state):
        return wpmu_listing_observation(task, url, raw, meta, state)
    if syde_listing_cursor(task, state):
        return syde_listing_observation(task, url, raw, meta, state)
    wp_expected=None
    wpmu_expected=None
    kind=task["kind"]
    records=[]
    remotejobs_ids=[]
    smartrecruiters_ids=[]
    smartrecruiters_total=None
    teamtailor_ids, teamtailor_roles = [], []
    next_cursor=None
    complete=False
    listing=True
    no_hiring=None
    if kind=="html":
        p=ListingHTML()
        p.feed(raw.decode("utf-8","replace"))
        visible=" ".join(p.visible)
        if re.search(r"verify (?:that )?you are human|checking your browser|attention required|access denied|just a moment",visible,re.I):
            raise StopScan("challenge_or_access_denied")
        for chunk in p.jsonld:
            try:
                data=json.loads(chunk)
            except (ValueError,RecursionError):
                continue
            items=data if isinstance(data,list) else [data]
            for index,obj in enumerate(items):
                if index>=1000:
                    break
                if isinstance(obj,dict) and isinstance(obj.get("@graph"),list):
                    items.extend(obj["@graph"][:200])
                if isinstance(obj,dict) and "JobPosting" in (obj.get("@type") if isinstance(obj.get("@type"),list) else [obj.get("@type")]):
                    records.append(obj)
        # Exact source card dates remain unverified provider hints; preserve every candidate.
        card_dates=nodesk_card_dates(task,url,raw)
        for href,label in p.links[:4000]:
            label=textval(label,240)
            if ROLE.search(label) and MATCH.search(label):
                link=linkval(href,url)
                # Category/filter navigation is not an exact job observation.
                if link:
                    u=safe_url(link)
                    nav={"category","categories","job_category","job-category","tag","tags","search","filter","filters"}
                    if not (nav.intersection(part.casefold() for part in unquote(u.path).split("/"))
                            or any(navigation_query_key(k) for k in query_keys(u.query))):
                        rec={"title":label,"url":link}
                        if date_hint:=card_dates.get(nodesk_role_key(link)):
                            rec["datePosted"]=date_hint
                        records.append(rec)
        # Recognize real official role cards even when their titles are not
        # WordPress-related. Candidate filtering stays in candidate().
        cards=official_role_cards(task,url,raw,meta,state)
        if (task.get("source_ids") == ["company-hostinger"]
                and task.get("base_url") == url == "https://www.hostinger.com/careers"):
            records = cards
        elif cards:
            existing_role_urls={exact_role_url(linkval(r.get(k),url),url)
                                for r in records for k in ("url","absolute_url","detail_url","link","jobUrl")}
            for rec in cards:
                if rec["url"] not in existing_role_urls:
                    records.append(rec)
        # Exact first-party inline cards supply counts, not synthetic URLs.
        if not records:
            records = official_inline_card_records(task,url,raw,meta,state)
        # Only explicitly marked pagination within the same listing path.
        nexts={linkval(n,url) for n in p.next}
        nexts.discard(None)
        b=safe_url(task["base_url"])
        valid=[n for n in nexts if safe_url(n).hostname==b.hostname and safe_url(n).path.rstrip("/")==b.path.rstrip("/") and n!=url]
        next_cursor=valid[0] if len(valid)==1 else None
        listing=bool(records)
        complete=False  # generic markup is not an exhaustive listing contract.
        no_hiring=official_no_hiring_statement(task,url,raw,meta,state,records,p.next)
    elif kind == AYBI_KIND:
        records = parse_public_feed(task, url, raw, meta, state)
        listing = bool(records)
        complete = task.get("source_ids") == [AYBI_SOURCE] or "recruitee" in task.get("source_ids", [])
        if not listing and task.get("source_ids") == [AYBI_SOURCE]:
            no_hiring = {"source_id":AYBI_SOURCE,"scope":"public_employer_feed_only",
                         "proves_complete_listing":True,"evidence_kind":"validated_empty_xml_offers"}
    elif kind=="personio":
        if re.search(br"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
            raise StopScan("unsafe_xml")
        root=ET.fromstring(raw)
        if root.tag != "workzag-jobs" or any(node.tag != "position" for node in root):
            raise ValueError("personio_xml_shape")
        seen=set()
        host=safe_url(task["base_url"]).hostname
        for position in root:
            rid=(position.findtext("id") or "").strip()
            title=(position.findtext("name") or "").strip()
            if not re.fullmatch(r"[0-9]+",rid) or not title or rid in seen:
                raise ValueError("personio_invalid_position")
            seen.add(rid)
            descriptions=" ".join("".join(node.itertext()) for node in position.findall("./jobDescriptions/jobDescription/value"))
            records.append({"id":rid,"title":title,"description":descriptions,
                "url":f"https://{host}/job/{rid}","company":position.findtext("subcompany") or host.split(".")[0],
                "location":position.findtext("office"),"datePosted":position.findtext("createdAt")})
        # An empty language-specific feed may conflict with the employer board.
        complete=bool(records)
    elif kind=="rss":
        if re.search(br"<!\s*(?:DOCTYPE|ENTITY)",raw,re.I):
            raise StopScan("unsafe_xml")
        root=ET.fromstring(raw)
        if root.tag.rsplit("}",1)[-1].lower() not in {"rss","feed","rdf"}:
            raise ValueError("rss_shape")
        for node in root.iter():
            if node.tag.rsplit("}",1)[-1] not in ("item","entry"):
                continue
            row={}
            for ch in node:
                name=ch.tag.rsplit("}",1)[-1]
                value=ch.attrib.get("href") or "".join(ch.itertext())
                body_field=name in {"description","summary","encoded","content","content_text","content_html"}
                cap=LISTING_INPUT_CHARS if body_field else 12000
                if body_field and len(value)>cap:
                    row["_description_truncated"]=True
                row[name]=value[:cap]
            if (task.get("scope") == "bounded_employer_feed"
                    and safe_url(task["base_url"]).hostname.endswith(".teamtailor.com")):
                link = linkval(row.get("link"))
                if (not link or safe_url(link).hostname != safe_url(task["base_url"]).hostname
                        or not re.fullmatch(r"/jobs/[1-9][0-9]*(?:-[A-Za-z0-9_-]+)?/?", safe_url(link).path)):
                    raise ValueError("teamtailor_tenant_role_identity")
            if task["base_url"] in {"https://wpmudev.com/careers/feed/",
                                    "https://authenticjobs.com/job-feed.xml"}:
                employer_feed = task["base_url"] == "https://wpmudev.com/careers/feed/"
                expected_source, channel, host, pattern = (
                    ("company-wpmu-dev", "Jobs – WPMU DEV – Your All-in-One WordPress Platform",
                     "wpmudev.com", r"/career/[a-z0-9-]+/?") if employer_feed else
                    ("authentic-jobs", "Authentic Jobs", "authenticjobs.com",
                     r"/job/[1-9][0-9]*/[a-z0-9-]+/?"))
                link = linkval(row.get("link"))
                if (task.get("source_ids") != [expected_source]
                        or url != task_url(task, state) or root.findtext("channel/title") != channel
                        or not link or safe_url(link).hostname != host
                        or safe_url(link).query or not re.fullmatch(pattern, safe_url(link).path)):
                    raise ValueError("exact_published_rss_identity")
                if employer_feed:
                    row["company"] = "WPMU DEV"
            if task["base_url"] in {"https://careers.team.blue/jobs.rss","https://careers.vaimo.com/jobs.rss"}:
                # Group feed identifies the actual subsidiary, not the group.
                # Vaimo's feed contains same-host role links and no company_name.
                if task["base_url"]=="https://careers.vaimo.com/jobs.rss":
                    if root.findtext("channel/title")!="Vaimo":
                        raise ValueError("vaimo_feed_identity")
                    link=linkval(row.get("link"))
                    if not link or safe_url(link).hostname!="careers.vaimo.com" or not re.fullmatch(
                            r"/jobs/[1-9][0-9]*-[^/]+/?",safe_url(link).path):
                        raise ValueError("vaimo_role_identity")
                    row["company"]="Vaimo"
                elif root.findtext("channel/title")!="team.blue Global":
                    raise ValueError("teamblue_feed_identity")
            records.append(row)
        if teamtailor_paged(task):
            teamtailor_ids, teamtailor_roles, next_cursor, complete = teamtailor_page(task, url, root, records, state)
        elif explicit_feed_task(task):
            next_cursor = feed_next(task, url, state, rss_next_links(root), records)
            if next_cursor is None:
                wp_expected = wp_category_expected(task, url, root, records, state)
                if wp_expected is not None:
                    next_cursor = wp_expected["archive_url"]
                else:
                    wpmu_expected = wpmu_listing_expected(task, url, root, records, state)
                    if wpmu_expected is not None:
                        next_cursor = WPMU_LISTING
    elif kind=="fourdayweek":
        data=json.loads(raw)
        params=task.get("params",{})
        page=state.get("page")
        if (task.get("source_ids") != [FOURDAY_SOURCE] or task.get("base_url") != FOURDAY_API
                or task.get("scope") != "keyword_query" or set(params)!={"q","posted_after","limit"}
                or params["q"] not in TERMS or type(params["posted_after"]) is not int
                or not 1<=params["posted_after"]<=14 or params["limit"]!=25
                or url != task_url(task,state) or not isinstance(data,dict)
                or type(page) is not int or page<1
                or type(data.get("page")) is not int or data["page"]!=page
                or type(data.get("limit")) is not int or data["limit"]!=25
                or type(data.get("total")) is not int or data["total"]<0
                or type(data.get("has_more")) is not bool or not isinstance(data.get("data"),list)):
            raise ValueError("fourdayweek_response_scope")
        records=data["data"]
        if state.get("cursor") != (None if page == 1 else page):
            raise ValueError("fourdayweek_cursor")
        offset=(page-1)*25
        if (len(records)>25 or (offset+len(records)>data["total"] and records)
                or data["has_more"]!=(offset+len(records)<data["total"])
                or (data["has_more"] and len(records)!=25)):
            raise ValueError("fourdayweek_pagination")
        seen=set()
        seen_slugs=set()
        for row in records:
            if not isinstance(row,dict):
                raise ValueError("fourdayweek_record")
            rid, slug, company = row.get("id"), row.get("slug"), row.get("company")
            if (not isinstance(rid,str) or not rid or len(rid)>120 or rid in seen
                    or not isinstance(slug,str) or not re.fullmatch(r"[a-z0-9-]{1,240}",slug)
                    or slug in seen_slugs or row.get("url")!="https://4dayweek.io/job/"+slug
                    or not textval(row.get("title"))
                    or (company is not None and (not isinstance(company,dict)
                                                or not textval(company.get("name"))))):
                raise ValueError("fourdayweek_role_identity")
            seen.add(rid)
            seen_slugs.add(slug)
        complete=not data["has_more"]
        next_cursor=None if complete else page+1
    else:
        data=json.loads(raw)
        if isinstance(data,dict) and (data.get("success") is False or data.get("error")):
            raise StopScan("provider_error")
        if kind == "gem":
            if not isinstance(data, list):
                raise ValueError("gem_expected_array")
            account = safe_url(task["base_url"]).path.rstrip("/").split("/")[-2]
            seen = set()
            for r in data:
                if not isinstance(r, dict):
                    raise ValueError("gem_record_shape")
                rid = r.get("id")
                role = r.get("absolute_url")
                if (not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,180}", rid)
                        or rid in seen or not textval(r.get("title")) or not isinstance(role, str)):
                    raise ValueError("gem_role_identity")
                u = safe_url(role)
                # Gem's published schema example has different ID lengths
                # in the absolute URL and id fields; require exact consistency
                # in real payloads, not guessed or truncated URLs.
                if (u.hostname != "jobs.gem.com" or u.query
                        or u.path.rstrip("/") != f"/{account}/{rid}"):
                    raise ValueError("gem_tenant_or_role_identity")
                seen.add(rid)
                records.append({**_bound_role_record(r, role),
                                "published_at": r.get("first_published_at"),
                                "work_arrangement": r.get("location_type")})
            complete = True
        elif kind in ("lever","remoteok","workingnomads","wpjson"):
            if not isinstance(data,list):
                raise ValueError("expected_array")
            records=data
            if kind=="remoteok" and records and isinstance(records[0],dict) and "legal" in records[0]:
                records=records[1:]
            if kind=="lever":
                if task["base_url"]=="https://api.lever.co/v0/postings/superside":
                    ids=set()
                    for row in records:
                        if not isinstance(row,dict):
                            raise ValueError("superside_invalid_record")
                        rid=row.get("id")
                        if (not isinstance(rid,str) or not re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}",rid)
                                or rid in ids or not textval(row.get("text"))
                                or linkval(row.get("hostedUrl"))!=f"https://jobs.lever.co/superside/{rid}"):
                            raise ValueError("superside_invalid_record_identity")
                        ids.add(rid)
                complete=len(records)<100
                next_cursor=None if complete else state["page"]*100
            elif kind=="wpjson":
                total=meta.get("x_wp_total_pages")
                if isinstance(total,str) and total.isdecimal():
                    complete=state["page"]>=int(total)
                    next_cursor=None if complete else state["page"]+1
        else:
            if not isinstance(data,dict):
                raise ValueError("expected_object")
            key={"polymer":"items","smartrecruiters":"content","pinpoint":"data","workable":"jobs","greenhouse":"jobs","ashby":"jobs","himalayas":"jobs","jobicy":"jobs","remotive":"jobs","remoshift":"jobs","jsonfeed":"items","arbeitnow":"data","remotejobs":"data","remotelanders":"jobs"}.get(kind)
            if kind=="remoshift" and not isinstance(data.get("jobs"),list) and isinstance(data.get("data"),list):
                key="data"
            records=data.get(key)
            if not isinstance(records,list):
                raise ValueError("missing_expected_records")
            if kind=="jsonfeed" and not str(data.get("version","")).startswith("https://jsonfeed.org/version/"):
                raise ValueError("jsonfeed_version")
            if kind=="jsonfeed" and task["base_url"]=="https://trulyremotework.com/feed.json":
                if task.get("source_ids")!=["trulyremotework"] or url!=task_url(task,state):
                    raise ValueError("trulyremotework_feed_binding")
                for row in records:
                    link=linkval(row.get("url")) if isinstance(row,dict) else None
                    if (not link or safe_url(link).hostname!="trulyremotework.com"
                            or safe_url(link).query or not re.fullmatch(
                                r"/jobs/[a-z0-9-]+/?",safe_url(link).path)):
                        raise ValueError("trulyremotework_role_identity")
                if explicit_feed_task(task):
                    next_cursor = feed_next(task, url, state, [data["next_url"]] if "next_url" in data else [], records)
            if kind=="himalayas":
                complete=not records
                next_cursor=None if complete else state["page"]+1
            elif kind=="jobicy":
                cursor=data.get("nextCursor")
                if data.get("hasMore") is False and cursor is not None:
                    raise ValueError("inconsistent_cursor")
                if "nextCursor" not in data or (data.get("hasMore") is True and not cursor):
                    raise ValueError("cursor_contract_missing")
                if cursor is not None and (not isinstance(cursor,str) or not cursor.strip() or len(cursor)>8192 or not records):
                    raise ValueError("invalid_cursor")
                complete=cursor is None
                next_cursor=cursor
            elif kind=="remotejobs":
                requested_limit=task.get("params",{}).get("limit")
                if (type(requested_limit) is not int or not 1<=requested_limit<=50
                        or len(records)>requested_limit):
                    raise ValueError("remotejobs_page_limit")
                prior_ids=state.get("remotejobs_ids",[])
                if (not isinstance(prior_ids,list)
                        or any(not isinstance(value,str) or not value for value in prior_ids)
                        or len(prior_ids)!=len(set(prior_ids))):
                    raise ValueError("remotejobs_checkpoint_ids")
                for row in records:
                    if not isinstance(row,dict):
                        raise ValueError("invalid_record_shape")
                    record_id=row.get("id")
                    if (isinstance(record_id,bool) or not isinstance(record_id,(str,int))
                            or not str(record_id).strip()):
                        raise ValueError("remotejobs_record_id")
                    record_id=str(record_id)
                    if record_id in prior_ids or record_id in remotejobs_ids:
                        raise ValueError("repeated_remotejobs_job_id")
                    remotejobs_ids.append(record_id)
                pg=data.get("pagination")
                if not isinstance(pg,dict) or type(pg.get("has_more")) is not bool or type(pg.get("offset")) is not int or pg["offset"]!=(state.get("cursor") or 0):
                    raise ValueError("pagination_contract")
                total=pg.get("total")
                pinned_total=state.get("remotejobs_total")
                if (type(total) is not int or total<0
                        or (pinned_total is not None and total != pinned_total)
                        or pg["offset"]+len(records)>total
                        or pg["has_more"]!=(pg["offset"]+len(records)<total)):
                    raise ValueError("pagination_total_mismatch")
                complete=not pg["has_more"]
                if not complete and not records:
                    raise ValueError("empty_continuation")
                next_cursor=None if complete else pg["offset"]+len(records)
            elif kind=="remoshift":
                pg=data.get("meta")
                if not isinstance(pg,dict) or type(pg.get("total")) is not int or pg["total"]<0:
                    raise ValueError("pagination_contract")
                if not records and (state["page"]-1)*25<pg["total"]:
                    raise ValueError("empty_continuation")
                complete=state["page"]*25>=pg["total"]
                next_cursor=None if complete else state["page"]+1
            elif kind=="arbeitnow":
                links=data.get("links")
                if links is None:
                    links={}
                elif not isinstance(links,dict):
                    raise ValueError("arbeitnow_links_contract")
                nxt=links.get("next")
                if nxt is None:
                    complete="next" in links
                else:
                    expected=query_url(task["base_url"],{"page":state["page"]+1})
                    if nxt!=expected:
                        raise ValueError("unexpected_arbeitnow_next")
                    next_cursor=state["page"]+1
            elif kind=="polymer":
                account = safe_url(task["base_url"]).path.rstrip("/").split("/")[-2]
                pg = data.get("meta")
                if (not isinstance(pg, dict) or type(pg.get("is_first")) is not bool
                        or pg["is_first"] is not True or type(pg.get("is_last")) is not bool
                        or type(pg.get("page")) is not int or pg["page"] != 1
                        or type(pg.get("total")) is not int or pg["total"] < len(records)
                        or (pg["is_last"] and pg["total"] != len(records))):
                    raise ValueError("polymer_listing_contract")
                normalized, seen = [], set()
                for r in records:
                    if not isinstance(r, dict) or not textval(r.get("title")):
                        raise ValueError("polymer_record_shape")
                    rid = r.get("id")
                    role = r.get("job_post_url")
                    if (type(rid) is not int or rid <= 0 or rid in seen
                            or r.get("job_id", rid) != rid or not isinstance(role, str)):
                        raise ValueError("polymer_role_identity")
                    u = safe_url(role)
                    if (u.hostname != "jobs.polymer.co" or u.query
                            or u.path.rstrip("/") != f"/{account}/{rid}"):
                        raise ValueError("polymer_tenant_or_role_identity")
                    seen.add(rid)
                    normalized.append({**_bound_role_record(r, role), "id": str(rid),
                        "company": r.get("organization_name"),
                        "location": r.get("display_location"),
                        "employment_type": r.get("kind_pretty"),
                        "work_arrangement": r.get("remoteness_pretty"),
                        "locationRestrictions": r.get("remote_restriction_country_list")})
                records = normalized
                complete = pg["is_last"]
            elif kind=="smartrecruiters":
                requested = task.get("params", {}).get("limit")
                offset = state.get("cursor") or 0
                total = data.get("totalFound")
                prior = state.get("smartrecruiters_ids", [])
                if (type(requested) is not int or not 1 <= requested <= 100
                        or type(offset) is not int or offset < 0
                        or type(data.get("offset")) is not int or data["offset"] != offset
                        or type(data.get("limit")) is not int or data["limit"] != requested
                        or type(total) is not int or total < 0
                        or len(records) > requested or offset + len(records) > total
                        or (offset + len(records) < total and not records)
                        or state.get("smartrecruiters_total", total) != total
                        or not isinstance(prior, list) or len(prior) != offset
                        or any(not isinstance(x, str) for x in prior) or len(set(prior)) != len(prior)):
                    raise ValueError("smartrecruiters_pagination_contract")
                account = safe_url(task["base_url"]).path.split("/")[-2]
                seen = set(prior)
                normalized = []
                for r in records:
                    if not isinstance(r, dict):
                        raise ValueError("smartrecruiters_record_shape")
                    rid, company, ref = r.get("id"), r.get("company"), r.get("ref")
                    if (not isinstance(rid, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", rid)
                            or rid in seen or not textval(r.get("name"))
                            or not isinstance(company, dict)
                            or str(company.get("identifier", "")).casefold() != account.casefold()
                            or not isinstance(ref, str)):
                        raise ValueError("smartrecruiters_tenant_or_role_identity")
                    u = safe_url(ref)
                    if (u.hostname != "api.smartrecruiters.com" or u.query
                            or u.path.casefold() not in {
                                f"/v1/companies/{account}/postings/{rid}".casefold(),
                                f"/api-v1/companies/{account}/postings/{rid}".casefold()}):
                        raise ValueError("smartrecruiters_detail_ref")
                    seen.add(rid)
                    smartrecruiters_ids.append(rid)
                    # Exact public API detail reference only, not an invented apply URL.
                    normalized.append({"id": rid, "title": r["name"], "url": ref,
                        "company": company.get("name"), "location": r.get("location"),
                        "published_at": r.get("releasedDate"), "employment_type": r.get("typeOfEmployment")})
                records = normalized
                smartrecruiters_total = total
                complete = offset + len(records) == total
                next_cursor = None if complete else offset + len(records)
            elif kind=="pinpoint":
                host = safe_url(task["base_url"]).hostname
                seen = set()
                normalized = []
                for r in records:
                    if not isinstance(r, dict) or not textval(r.get("title")):
                        raise ValueError("pinpoint_record_shape")
                    role = r.get("url")
                    if not isinstance(role, str):
                        raise ValueError("pinpoint_role_identity")
                    u = safe_url(role)
                    match = re.fullmatch(r"/(?:[a-z]{2}(?:-[A-Z]{2})?/)?postings/([a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})/?", u.path)
                    if u.hostname != host or u.query or not match or match.group(1).casefold() in seen:
                        raise ValueError("pinpoint_tenant_or_role_identity")
                    posting_id = match.group(1).casefold()
                    seen.add(posting_id)
                    item = {**_bound_role_record(r, role), "id": posting_id}
                    if r.get("compensation_visible") is not True:
                        # Remove all recognized structured pay aliases, including
                        # the nested generic fallback; keep public description text.
                        for field in (*_PINPOINT_COMPENSATION_FIELDS, "compensation",
                                      "salary", "salaryRange", "salary_text", "baseSalary",
                                      "annualSalaryMin", "annualSalaryMax", "salaryMin", "salaryMax",
                                      "currency", "salary_min", "salary_max", "salary_currency", "salary_period"):
                            item.pop(field, None)
                        if isinstance(item.get("_job"), dict):
                            item["_job"] = {k: v for k, v in item["_job"].items() if k != "salary"}
                    else:
                        # Only retain bounded scalar provider values. No currency,
                        # period, gross/net, guaranteed pay or monthly conversion.
                        for field in _PINPOINT_COMPENSATION_FIELDS:
                            value = item.get(field)
                            if (type(value) not in (str, int, float)
                                    or not textval(value, 80)
                                    or (isinstance(value, float) and not (-float("inf") < value < float("inf")))):
                                item.pop(field, None)
                        if any(field in item for field in _PINPOINT_COMPENSATION_FIELDS[:2]):
                            item["salary_text"] = "; ".join(
                                field.removeprefix("compensation_") + ": " + textval(item[field], 60)
                                for field in _PINPOINT_COMPENSATION_FIELDS if field in item)
                    normalized.append(item)
                records = normalized
                complete = not any(data.get(k) for k in ("next", "next_page", "cursor", "pagination", "has_more"))
            elif kind=="workable":
                rocket=task["base_url"]=="https://apply.workable.com/api/v1/widget/accounts/587418"
                human=task["base_url"]=="https://apply.workable.com/api/v1/widget/accounts/humanmade"
                account="rocket-dot-n-et" if rocket else safe_url(task["base_url"]).path.rsplit("/",1)[-1]
                netguru=task["base_url"]=="https://apply.workable.com/api/v1/widget/accounts/netguru"
                expected="Rocket.net" if rocket else "Human Made, makers of Altis DXP" if human else "Netguru" if netguru else None
                if task["base_url"] == "https://apply.workable.com/api/v1/widget/accounts/crowd-favorite":
                    expected = "Crowd Favorite"
                elif task["base_url"] == "https://apply.workable.com/api/v1/widget/accounts/awesomemotive":
                    expected = "Awesome Motive"
                elif task["base_url"] == "https://apply.workable.com/api/v1/widget/accounts/defiant":
                    expected = "Defiant, Inc. dba Wordfence"
                if expected is not None and data.get("name")!=expected:
                    raise ValueError("workable_tenant_mismatch")
                if task["base_url"] in {
                    "https://apply.workable.com/api/v1/widget/accounts/crowd-favorite",
                    "https://apply.workable.com/api/v1/widget/accounts/awesomemotive",
                    "https://apply.workable.com/api/v1/widget/accounts/defiant",
                } and any(not isinstance(row, dict) or not textval(row.get("full_description") or row.get("description")) for row in records):
                    raise ValueError("workable_full_description_missing")
                normalized=[]
                seen=set()
                for r in records:
                    if not isinstance(r,dict):
                        raise ValueError("workable_invalid_job")
                    code=r.get("shortcode")
                    if (not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}",code)
                            or not textval(r.get("title"))
                            # Public widget state is a region, not a lifecycle state.
                            or str(r.get("state","")).casefold() in {"draft","closed","archived","internal","confidential"}
                            or str(r.get("status","")).casefold() in {"draft","closed","archived","internal","confidential"}):
                        raise ValueError("workable_invalid_job")
                    allowed={f"https://apply.workable.com/j/{code}",f"https://apply.workable.com/{account}/j/{code}"}
                    link=next((v for v in (r.get("shortlink"),r.get("url")) if isinstance(v,str) and v in allowed),None)
                    if not link or (rocket and code in seen):
                        raise ValueError("workable_invalid_job_link")
                    seen.add(code)
                    normalized.append({**r,"id":code,"url":f"https://apply.workable.com/j/{code}",
                        "company":data.get("name") or r.get("company") or account,
                        "description":r.get("full_description") or r.get("description"),
                        "datePosted":r.get("published_on") or r.get("created_at")})
                records=normalized
                complete=not any(data.get(k) for k in ("next","next_page","nextPage","cursor","pagination","has_more","hasMore"))
            elif kind in ("greenhouse","ashby"):
                complete=True
                if kind == "greenhouse" and task["base_url"] == "https://boards-api.greenhouse.io/v1/boards/gitlab/jobs":
                    ids = [str(row.get("id")) for row in records if isinstance(row, dict)]
                    total = data.get("meta", {}).get("total") if isinstance(data.get("meta"), dict) else None
                    if (type(total) is not int or total != len(records) or len(ids) != len(records)
                            or len(set(ids)) != len(ids) or any(row.get("id") is None or not textval(row.get("title")) or not textval(row.get("content")) for row in records)):
                        raise ValueError("gitlab_full_listing_identity_total_or_content")
                if kind=="greenhouse" and isinstance(data.get("meta"),dict) and data["meta"].get("total") not in (None,len(records)):
                    complete=False
    if len(records)>20000 or any(not isinstance(x,dict) for x in records):
        raise ValueError("invalid_record_shape")
    if kind in {"ashby", "lever"}:
        account = safe_url(task["base_url"]).path.rstrip("/").rsplit("/", 1)[-1]
        if "." in account:
            if not valid_board_account(kind, account):
                raise ValueError("invalid_dotted_board_account")
            board_host = "jobs.ashbyhq.com" if kind == "ashby" else (
                "jobs.eu.lever.co" if safe_url(task["base_url"]).hostname == "api.eu.lever.co" else "jobs.lever.co")
            role_field = "jobUrl" if kind == "ashby" else "hostedUrl"
            apply_field = "applyUrl"
            role_pattern = re.compile(r"/" + re.escape(account) +
                r"/[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}/?")
            for index, record in enumerate(records):
                if kind == "ashby" and record.get("isListed") is False:
                    continue
                role = safe_url(record.get(role_field))
                if role.hostname != board_host or role.query or not role_pattern.fullmatch(role.path):
                    raise ValueError("dotted_board_role_identity")
                apply_url = record.get(apply_field)
                if apply_url:
                    apply = safe_url(apply_url)
                    if (apply.hostname != board_host or apply.query
                            or apply.path.rstrip("/") != role.path.rstrip("/") +
                            ("/application" if kind == "ashby" else "/apply")):
                        raise ValueError("dotted_board_apply_identity")
                records[index] = _bound_role_record(record, record[role_field], apply_url or None)
    page_ids=[digest([textval(r.get("guid") or r.get("id") or r.get("slug") or r.get("url") or r.get("absolute_url") or r.get("title"),1000),textval(r.get("title") or r.get("jobTitle") or r.get("text"),300)]) for r in records]
    page_key=digest(page_ids)
    if next_cursor is not None and next_cursor==state.get("cursor"):
        raise StopScan("repeated_cursor","partial")
    if records and page_key in state["page_keys"]:
        raise StopScan("repeated_page","partial")
    found=[c for r in records if (c:=candidate(r,task)) is not None]
    page_sha=hashlib.sha256(raw).hexdigest()
    for item in found:
        item["listing_evidence"].update(response_url=url,response_sha256=page_sha)
    empty_feed = empty_employer_feed(task,url,meta,state,records,clean_empty_xml=(
        kind=="personio" and not root.attrib and not (root.text or "").strip()))
    if empty_feed == SYDE_EMPTY and syde_feed_task(task) and syde_fresh_response(meta):
        next_cursor = SYDE_LISTING
    return {**({"official_no_hiring_statement":no_hiring} if no_hiring else {}),
            **({"empty_employer_feed":empty_feed} if empty_feed else {}),
            "records":len(records),"listing":listing,"complete":complete,"next":next_cursor,
            "page_key":page_key,"candidates":found,
            "remotejobs_total": (data["pagination"]["total"] if kind=="remotejobs" else None),
            "remotejobs_ids": remotejobs_ids,
            **({"wordpress_category_expected": wp_expected} if wp_expected is not None else {}),
            **({"wpmu_listing_expected": wpmu_expected} if wpmu_expected is not None else {}),
            **({"teamtailor_ids": teamtailor_ids, "teamtailor_roles": teamtailor_roles} if teamtailor_paged(task) else {}),
            **({"smartrecruiters_total": smartrecruiters_total,
                "smartrecruiters_ids": smartrecruiters_ids} if kind == "smartrecruiters" else {})}


def task_url(task,state):
    kind=task["kind"]
    params=dict(task["params"])
    cursor=state.get("cursor")
    if teamtailor_paged(task):
        params["offset"]=teamtailor_offset(task,state)
    elif wp_category_witness_cursor(task, state) or wpmu_listing_cursor(task, state):
        return cursor
    elif syde_listing_cursor(task, state):
        page = state["pages"][0]
        if not syde_fresh_response({"date": page.get("response_date"), "age": page.get("cache_age")}):
            raise StopScan("syde_feed_witness_expired", "partial")
        return cursor
    elif syde_feed_task(task) and cursor is not None:
        raise FeedContractError("syde_listing_checkpoint_unverifiable")
    elif explicit_feed_task(task) and cursor is not None:
        return validated_feed_cursor(task, cursor)
    elif kind in {"himalayas","remoshift","arbeitnow","fourdayweek"}:
        params["page"]=state["page"]
    elif kind=="jobicy" and cursor:
        params["cursor"]=cursor
    elif kind in {"remotejobs", "smartrecruiters"}:
        params["offset"]=cursor or 0
    elif kind=="lever":
        params["skip"]=cursor or 0
    elif kind=="wpjson":
        params.update({"per_page":100,"page":state["page"]})
    elif kind=="html" and cursor:
        b,c=safe_url(task["base_url"]),safe_url(cursor)
        if b.hostname!=c.hostname or b.path.rstrip("/")!=c.path.rstrip("/"):
            raise StopScan("unexpected_listing_scope")
        return cursor
    return query_url(task["base_url"],params)


def initial_state(plan):
    return {"schema":"source-batch-checkpoint.v1","run_id":"vacature-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "started_at":now(),"plan_sha256":plan["plan_sha256"],
        "tasks":{t["task_id"]:{"status":"not_reached","page":1,"cursor":None,"page_keys":[],"pages":[],"candidates":[]} for t in plan["tasks"]}}


def _run_batch(plan,path,*,reader=None,limit=32,workers=4,page_cap=6,resume_partial=False,retry_transient=False,recover_interrupted=True):
    """Explicit synchronous caller, atomic per-page checkpoint, no automatic retries.

    Plan is bound to the exact live connector observation by the caller.
    Resume only an identical plan; read-only discoveries remain provisional.
    A legacy RemoteJobs page is re-read only for exact-hash checkpoint migration;
    ambiguous in-flight requests are never replayed.
    """
    if type(limit) is not int or not 1<=limit<=256 or type(workers) is not int or not 1<=workers<=4 or type(page_cap) is not int or not 1<=page_cap<=20:
        raise ValueError("Invalid bounded batch parameters")
    body={k:v for k,v in plan.items() if k!="plan_sha256"}
    if digest(body)!=plan.get("plan_sha256"):
        raise ValueError("Changed plan")
    p=Path(path)
    state=json.loads(p.read_text(encoding="utf-8")) if p.exists() else initial_state(plan)
    if state.get("schema")!="source-batch-checkpoint.v1" or state.get("plan_sha256")!=plan["plan_sha256"] or set(state.get("tasks",{}))!={x["task_id"] for x in plan["tasks"]}:
        raise ValueError("Checkpoint plan changed")
    reader=reader or PublicReader()
    if isinstance(reader,PublicReader):
        # Preserve host-wide refusal across controller batches and restarts.
        # A path-specific robots rule does not block unrelated allowed paths.
        for task in plan["tasks"]:
            previous=state["tasks"][task["task_id"]]
            if previous.get("status")=="blocked" and previous.get("reason") in {"http_401","http_403","http_429","robots_unavailable_or_denied"}:
                reader.denied_hosts[safe_url(task["base_url"]).hostname]=previous["reason"]
    # Migrate metadata only before queue selection; no network here. Old pages
    # without IDs must be revalidated inside the selected worker's budget.
    for task in plan["tasks"]:
        if task["kind"]!="remotejobs":
            continue
        item=state["tasks"][task["task_id"]]
        pages=item.get("pages",[])
        if not pages or item.get("cursor") is None:
            continue
        status=item.get("status")
        reason=item.get("reason")
        resumable=(status=="partial" and reason in {
            "page_budget_reached_cursor_preserved","provider_page_cap_reached_cursor_preserved"})
        retryable=(status=="unavailable" and reason in RETRYABLE)
        if not (resumable or retryable):
            continue
        total=item.get("remotejobs_total")
        cursor=item["cursor"]
        counts=[page.get("record_count") for page in pages if isinstance(page,dict)]
        failure=None
        if type(total) is not int or total<0:
            failure="legacy_remotejobs_checkpoint_missing_total"
        elif (type(cursor) is not int or not 0<cursor<total
                or len(counts)!=len(pages)
                or any(type(n) is not int or not 1<=n<=50 for n in counts)
                or sum(counts)!=cursor):
            failure="legacy_remotejobs_checkpoint_unverifiable"
        elif len(pages)>=2:
            item.update(status="partial",reason="provider_page_cap_reached_cursor_preserved")
            continue
        else:
            ids=item.get("remotejobs_ids")
            if ids is None:
                # Only explicit resume of a known completed first page permits
                # one hash-bound revalidation; never replay a failed request.
                page=pages[0]
                if (not resumable or item.get("remotejobs_migration_attempted")
                        or page.get("url")!=task_url(task,{"cursor":None})
                        or not isinstance(page.get("body_sha256"),str)
                        or re.fullmatch(r"[0-9a-f]{64}",page["body_sha256"]) is None
                        or len(item.get("page_keys",[]))!=1):
                    failure="legacy_remotejobs_checkpoint_unverifiable"
            elif (not isinstance(ids,list) or any(not isinstance(v,str) or not v for v in ids)
                    or len(ids)!=len(set(ids)) or len(ids)!=cursor):
                failure="legacy_remotejobs_checkpoint_invalid_record_ids"
        if failure:
            item.update(status="unavailable",reason=failure,finished_at=now())
        elif resumable:
            item["reason"]="page_budget_reached_cursor_preserved"
    if recover_interrupted:
        for item in state["tasks"].values():
            if item["status"]=="in_progress":
                item.update(status="unavailable",reason="interrupted_request_not_replayed",finished_at=now())
    atomic_json(p,state)
    def ready(task):
        item=state["tasks"][task["task_id"]]
        return (item["status"] not in TERMINAL
                or (resume_partial and item["status"]=="partial"
                    and item.get("reason")=="page_budget_reached_cursor_preserved"
                    and item.get("cursor") is not None)
                or (retry_transient and item["status"]=="unavailable"
                    and item.get("reason") in RETRYABLE and item.get("retry_count",0)<1))
    queue=[t for t in plan["tasks"] if ready(t)]
    if "provider_exclusions" in plan:
        # Give each registered route its first turn before spending additional
        # budget on earlier paginated or retryable routes.
        queue.sort(key=lambda t: (
            state["tasks"][t["task_id"]]["status"] != "not_reached",
            len(state["tasks"][t["task_id"]]["pages"]) +
            len(state["tasks"][t["task_id"]].get("attempt_history", []))))
    queue=queue[:limit]
    lock=threading.Lock()
    def update(key,new):
        with lock:
            state["tasks"][key]=copy.deepcopy(new)
            atomic_json(p,state)
    def worker(task):
        key=task["task_id"]
        s=copy.deepcopy(state["tasks"][key])
        migrating=(task["kind"]=="remotejobs" and bool(s["pages"])
                   and "remotejobs_ids" not in s)
        if task["kind"]=="remotejobs" and not migrating:
            s.setdefault("remotejobs_ids",[])
        if s["status"] in TERMINAL:
            s.setdefault("attempt_history",[]).append({k:s.get(k) for k in ("status","reason","http_status","attempted_at","finished_at","cursor")})
            if s["status"]=="unavailable":
                s["retry_count"]=s.get("retry_count",0)+1
        s["status"]="in_progress"
        s.setdefault("started_at",now())
        update(key,s)
        try:
            remaining=page_cap
            if migrating:
                # The read consumes one of the selected task's requests. The
                # durable in-progress marker prevents ambiguous replay.
                page=s["pages"][0]
                s["remotejobs_migration_attempted"]=True
                s["attempted_at"]=now()
                update(key,s)
                try:
                    meta,raw=reader.get(page["url"])
                    if hashlib.sha256(raw).hexdigest()!=page["body_sha256"]:
                        raise ValueError("legacy_remotejobs_checkpoint_changed")
                    previous=copy.deepcopy(s)
                    previous.update(cursor=None,page_keys=[],remotejobs_ids=[])
                    parsed=parse_page(task,page["url"],raw,meta,previous)
                    if (parsed["records"]!=page["record_count"]
                            or parsed["next"]!=s["cursor"]
                            or parsed["remotejobs_total"]!=s["remotejobs_total"]
                            or parsed["page_key"]!=s["page_keys"][0]):
                        raise ValueError("legacy_remotejobs_checkpoint_mismatch")
                    s["remotejobs_ids"]=parsed["remotejobs_ids"]
                    s["remotejobs_migration"]={"checked_at":now(),"url":page["url"],
                        "body_sha256":page["body_sha256"],"status":"validated"}
                    remaining-=1
                    update(key,s)
                except StopScan:
                    raise
                except (OSError,http.client.HTTPException,ValueError,RecursionError):
                    raise StopScan("legacy_remotejobs_checkpoint_unverifiable","unavailable")
            page_limit=(min(2, len(s["pages"])+remaining)
                        if task["kind"]=="remotejobs" else len(s["pages"])+remaining)
            while len(s["pages"])<page_limit:
                url=task_url(task,s)
                s["attempted_at"]=now()
                meta,raw=reader.get(url)
                obs=parse_page(task,url,raw,meta,s)
                s["page_keys"].append(obs["page_key"])
                if teamtailor_paged(task):
                    s.setdefault("teamtailor_ids", []).extend(obs["teamtailor_ids"])
                    s.setdefault("teamtailor_roles", []).extend(obs["teamtailor_roles"])
                if task["kind"]=="remotejobs":
                    pinned=s.get("remotejobs_total")
                    current=obs.get("remotejobs_total")
                    if pinned is not None and current != pinned:
                        raise ValueError("pagination_total_mismatch")
                    s["remotejobs_total"]=current
                    s["remotejobs_ids"].extend(obs["remotejobs_ids"])
                if task["kind"]=="smartrecruiters":
                    s["smartrecruiters_total"]=obs["smartrecruiters_total"]
                    s.setdefault("smartrecruiters_ids", []).extend(obs["smartrecruiters_ids"])
                if obs["next"] is not None:
                    ck=digest(obs["next"])
                    if ck in s.setdefault("cursor_keys",[]):
                        raise StopScan("repeated_cursor","partial")
                    s["cursor_keys"].append(ck)
                s["pages"].append({"url":url,"checked_at":now(),"status":meta["status"],"body_sha256":hashlib.sha256(raw).hexdigest(),"response_date":meta.get("date"),"cache_age":meta.get("age"),"record_count":obs["records"],"listing_content":obs["listing"]})
                if obs.get("official_no_hiring_statement"):
                    s["pages"][-1]["official_no_hiring_statement"]=obs["official_no_hiring_statement"]
                if obs.get("empty_employer_feed"):
                    s["pages"][-1]["empty_employer_feed"]=obs["empty_employer_feed"]
                for evidence_key in ("wordpress_category_expected", "wordpress_category_witness",
                                     "wpmu_listing_expected", "wpmu_listing_witness", "syde_listing_witness"):
                    if evidence_key in obs:
                        s["pages"][-1][evidence_key]=obs[evidence_key]
                s["candidates"].extend(obs["candidates"])
                s["cursor"]=obs["next"]
                if obs["complete"]:
                    s["status"]="complete_query"
                    s["reason"]=("syde_empty_english_feed_confirmed" if obs.get("syde_listing_witness") else
                                 "wordpress_category_total_and_roles_match" if obs.get("wordpress_category_witness") else
                                 "official_no_active_hiring_statement_observed" if obs.get("official_no_hiring_statement") else
                                 "documented_end_of_query_or_tenant_listing")
                elif not obs["listing"] and is_unproven_pagination_route(task):
                    # A source-specific unproven HTML page with rel=next is
                    # an open evidence gap, not a complete or empty listing.
                    # Preserve the exact cursor and do not resume it blindly.
                    s["page"]+=1
                    s["status"]="partial"
                    s["reason"]=UNPROVEN_PAGINATION_REASON
                elif "syde_listing_witness" in obs:
                    s["status"]="partial"
                    s["reason"]="syde_english_listing_unconfirmed"
                elif "wpmu_listing_witness" in obs:
                    s["status"]="partial"
                    witness=obs["wpmu_listing_witness"]
                    s["reason"]=("wpmu_visible_listing_unconfirmed" if not witness["usable"] else
                                 "wpmu_visible_listing_matches_feed" if witness["exact_roles_matched"] else
                                 "wpmu_visible_listing_differs_from_feed")
                elif "wordpress_category_witness" in obs:
                    s["status"]="partial"
                    s["reason"]="wordpress_category_catalogue_unconfirmed"
                elif obs["next"] is None:
                    s["status"]="partial" if obs["listing"] else "page_only"
                    s["reason"]=("official_no_active_hiring_statement_observed" if obs.get("official_no_hiring_statement") else
                                 "bounded_feed_or_unproven_listing_end" if obs["listing"] else "page_has_no_proven_job_listing")
                else:
                    s["page"]+=1
                    if len(s["pages"])>=page_limit:
                        s["status"]="partial"
                        s["reason"]=("provider_page_cap_reached_cursor_preserved"
                                     if task["kind"]=="remotejobs" and len(s["pages"])>=2
                                     else "page_budget_reached_cursor_preserved")
                # A terminal page and its completion timestamp are one atomic
                # checkpoint. Intermediate pages are still saved before the
                # next request, and failures use the common final write below.
                if s["status"] in TERMINAL:
                    break
                update(key,s)
            if s["status"]=="in_progress":
                s["status"]="partial"
                s["reason"]=("provider_page_cap_reached_cursor_preserved"
                             if task["kind"]=="remotejobs" and len(s["pages"])>=2
                             else "page_budget_reached_cursor_preserved")
        except StopScan as e:
            s["status"],s["reason"],s["http_status"]=e.status,e.reason,e.http_status
            if (wp_category_witness_cursor(task, s) or wpmu_listing_cursor(task, s)
                    or syde_listing_cursor(task, s)):
                # A denied/unavailable witness never erases the valid feed.
                s["status"]="partial"
                s["cursor"]=None
        except ssl.SSLError:
            s["status"],s["reason"]="unavailable","tls_failure"
        except socket.gaierror as e:
            s["status"],s["reason"]="unavailable",("dns_temporary_failure" if e.errno in {getattr(socket,"EAI_AGAIN",-3),11002} else "dns_unavailable")
        except (TimeoutError,ConnectionResetError):
            s["status"],s["reason"]="unavailable","timeout_or_reset"
        except (OSError,http.client.HTTPException):
            s["status"],s["reason"]="unavailable","transport_failure"
        except FeedContractError as e:
            s["status"],s["reason"]="unavailable",str(e)
        except (ValueError,ET.ParseError,RecursionError):
            s["status"],s["reason"]="unavailable","invalid_provider_payload_or_pagination"
        if (s["status"]=="unavailable" and s.get("pages") and
                ((wpmu_feed_task(task) and s.get("cursor")==WPMU_LISTING) or
                 (syde_feed_task(task) and s.get("cursor")==SYDE_LISTING))):
            # Never erase the already retained feed or replay a failed witness.
            s["status"]="partial"
            s["cursor"]=None
        s["finished_at"]=now()
        update(key,s)
        return key,s["status"]
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for key,status in executor.map(worker,queue):
            print(json.dumps({"task_id":key,"status":status}),flush=True)
    atomic_json(p,state)
    return state


def run_batch(plan,path,*,reader=None,limit=32,workers=4,page_cap=6,resume_partial=False,retry_transient=False,recover_interrupted=True):
    # The private checkpoint has exactly one writer. An interrupted lock is
    # deliberately not removed automatically; inspect ownership before recovery.
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    lock_path=path.with_name(path.name+".lock")
    fd=os.open(lock_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            f.write(str(os.getpid()))
        return _run_batch(plan,path,reader=reader,limit=limit,workers=workers,page_cap=page_cap,resume_partial=resume_partial,retry_transient=retry_transient,recover_interrupted=recover_interrupted)
    finally:
        lock_path.unlink(missing_ok=True)


def job_key(c):
    # Exact known ATS role keys may unify aliases, but shared careers URLs
    # must never collapse two different job titles at the same company.
    url=c["url"]
    patterns=[
        ({"boards.greenhouse.io","job-boards.greenhouse.io","boards.eu.greenhouse.io","job-boards.eu.greenhouse.io"},r"^/([A-Za-z0-9_-]+)/jobs/([0-9]+)(?:/apply)?$","greenhouse"),
        ({"jobs.lever.co","jobs.eu.lever.co"},r"^/([A-Za-z0-9_.-]+)/([a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12})(?:/apply)?$","lever"),
        ({"apply.workable.com"},r"^/(?:[A-Za-z0-9_-]+/)?j/([A-Za-z0-9_-]+)(?:/apply)?$","workable"),
        ({"jobs.ashbyhq.com"},r"^/([A-Za-z0-9_.-]+)/([a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12})(?:/application)?$","ashby"),
        ({"join.com"},r"^/companies/([A-Za-z0-9_-]+)/([0-9]+)-[A-Za-z0-9-]+$","join"),
    ]
    for candidate_url in (url,c.get("apply_url_hint")):
        if not candidate_url:
            continue
        u=safe_url(candidate_url)
        path,host=u.path.rstrip("/"),u.hostname
        if host == "api.smartrecruiters.com":
            match = re.fullmatch(r"/(?:v1|api-v1)/companies/([A-Za-z0-9_-]+)/postings/([1-9][0-9]{0,19})", path)
            if match:
                return ("smartrecruiters", match.group(1).casefold(), match.group(2))
        if host in {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"}:
            match = re.fullmatch(r"/([A-Za-z0-9_-]+)/([1-9][0-9]{0,19})(?:-[A-Za-z0-9_-]+)?", path)
            if match:
                return ("smartrecruiters", match.group(1).casefold(), match.group(2))
        if host.endswith(".pinpointhq.com"):
            match = re.fullmatch(r"/(?:[a-z]{2}(?:-[A-Z]{2})?/)?postings/([a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12})", path)
            if match:
                return ("pinpoint", host, match.group(1).casefold())
        for hosts,pattern,name in patterns:
            match=re.fullmatch(pattern,path) if host in hosts else None
            if match:
                if name in {"ashby", "lever"} and "." in match.group(1) and not valid_board_account(name, match.group(1)):
                    continue
                region="eu" if ".eu." in host else "global"
                return (name,region,*match.groups())
    return ("url_title",url,re.sub(r"\s+"," ",c["title"]).strip().casefold())


def task_continuation(plan, state):
    """Expose checkpoint recovery facts, not new network permissions.

    Only the existing guarded runner can consume a saved cursor. A bounded
    feed without a cursor is an evidence gap, not a resumable page.
    """
    items = []
    for task in plan["tasks"]:
        task_id = task["task_id"]
        item = state["tasks"][task_id]
        status = item["status"]
        reason = item.get("reason")
        cursor = item.get("cursor")
        if status == "complete_query":
            action = "complete"
        elif status == "blocked":
            action = ("network_policy_review_required" if reason in {
                "connector_egress_dns_changed", "connector_egress_host_not_approved"
            } else "access_denied_no_replay")
        elif status == "not_reached":
            action = "existing_plan_task_not_reached"
        elif status == "in_progress":
            action = "interrupted_or_active_no_replay"
        elif (status == "partial" and
              reason == "page_budget_reached_cursor_preserved" and cursor is not None):
            action = "resume_saved_cursor"
        elif status == "partial" and reason == "provider_page_cap_reached_cursor_preserved":
            action = "provider_cap_no_replay"
        elif (status == "unavailable" and reason in RETRYABLE
              and item.get("retry_count", 0) < 1):
            action = "bounded_transient_retry_requires_decision"
        elif status == "partial" and cursor is None:
            action = "unproven_listing_end_no_cursor"
        else:
            action = "manual_evidence_review_no_replay"
        item_out={"task_id": task_id, "status": status, "reason": reason,
                  "has_saved_cursor": cursor is not None, "action": action}
        if action == "unproven_listing_end_no_cursor":
            base = task.get("base_url")
            spec = EXPLICIT_FEED_SOURCES.get(base)
            if explicit_feed_task(task) and spec == ("rss", "we-work-remotely"):
                item_out["required_evidence"] = "publisher_rss_continuation_or_explicit_provider_permission"
            elif wpmu_feed_task(task):
                item_out["required_evidence"] = "published_employer_total_or_terminal_marker"
            elif (base == "https://syde.jobs.personio.com/xml"
                  and task.get("params") == {"language": "en"}
                  and any(p.get("empty_employer_feed", {}).get("evidence_kind")
                          == "empty_validated_personio_xml" for p in item.get("pages", []))):
                item_out["required_evidence"] = "current_official_employer_confirmation_empty_language_feed"
            elif explicit_feed_task(task) and spec == ("jsonfeed", "trulyremotework"):
                item_out["required_evidence"] = "published_json_feed_next_url_or_total"
            elif explicit_feed_task(task) and spec == ("rss", "authentic-jobs"):
                item_out["required_evidence"] = "published_rss_continuation_or_authorized_api"
        items.append(item_out)
    return {"items": items, "counts": dict(Counter(x["action"] for x in items)),
            "plan_sha256": plan["plan_sha256"], "automatic_fetch": False}


def report(plan,state,*,target=7,web_queries=()):
    if state["plan_sha256"]!=plan["plan_sha256"]:
        raise ValueError("Report plan changed")
    task_by_id={x["task_id"]:x for x in plan["tasks"]}
    sources=[]
    for row in plan["sources"]:
        tasks=[state["tasks"][x] for x in row["task_ids"]]
        pages=[p for s in tasks for p in s["pages"] if p["listing_content"]]
        observations=[{"url":page["url"],"checked_at":page["checked_at"],
                       "body_sha256":page["body_sha256"],**page["official_no_hiring_statement"]}
                      for task_state in tasks for page in task_state["pages"]
                      if page.get("official_no_hiring_statement",{}).get("source_id")==row["source_id"]]
        # A generic ATS tenant subset and bounded/filtered board cannot prove
        # coverage across the provider. Keep operational status compatible;
        # add a separate evidence signal for actual records versus empty responses.
        complete=(bool(tasks) and row["source_type"]!="ats"
                  and all(task_by_id[k]["scope"]=="tenant_listing" for k in row["task_ids"])
                  and all(s["status"]=="complete_query" for s in tasks))
        if pages:
            sources.append({"source_id":row["source_id"],"status":"checked_content","checked_at":max(p["checked_at"] for p in pages),"listing_urls_checked":list(dict.fromkeys(p["url"] for p in pages)),"listing_pages_checked":len(pages),"content_evidence":f"Parsed {len(pages)} listing response(s); {sum(p['record_count'] for p in pages)} provider records, discovery only.","pagination_complete":complete,"next_cursors":[{"task_id":k,"cursor":state["tasks"][k].get("cursor"),"reason":state["tasks"][k].get("reason")} for k in row["task_ids"] if state["tasks"][k]["status"]!="complete_query"]})
        else:
            attempted=[s for s in tasks if s.get("attempted_at") or s.get("started_at")]
            status="blocked" if attempted and all(s["status"]=="blocked" for s in attempted) else "unavailable" if attempted else "not_reached"
            reasons=sorted(set(s.get("reason","unfinished") for s in attempted))
            item={"source_id":row["source_id"],"status":status,"reason":"; ".join(reasons) or row.get("reason") or "batch_not_reached"}
            if attempted:
                item["checked_at"]=max(s.get("finished_at",s.get("started_at")) for s in attempted)
            if observations:item["official_no_hiring_observations"]=observations
            cursors=[{"task_id":k,"cursor":state["tasks"][k].get("cursor"),
                      "reason":UNPROVEN_PAGINATION_REASON}
                     for k in row["task_ids"]
                     if state["tasks"][k].get("reason")==UNPROVEN_PAGINATION_REASON
                     and state["tasks"][k].get("cursor") is not None]
            if cursors:item["next_cursors"]=cursors
            sources.append(item)
        if any(p["record_count"]>0 for p in pages):
            outcome="records_observed"
        elif (len(tasks)==1 and (len(pages)==1 or (len(pages)==2 and
                  row["source_id"]=="company-syde" and "syde_listing_witness" in pages[1]))
              and pages[0].get("empty_employer_feed",{}).get("source_id")==row["source_id"]
              and tasks[0]["status"] in {"complete_query","partial"}):
            outcome="empty_scoped_feed"
            p=pages[0]
            sources[-1]["empty_feed_observation"]={
                "url":p["url"],"checked_at":p["checked_at"],"body_sha256":p["body_sha256"],
                **p["empty_employer_feed"]}
        elif complete and pages and all(s["pages"] and all(
                p["listing_content"] and p["record_count"]==0 for p in s["pages"]) for s in tasks):
            outcome="empty_tenant_listing"
        elif len(tasks)==1 and observations and all(p["record_count"]==0 for p in tasks[0]["pages"]):
            outcome="official_no_hiring_observed"
        elif sources[-1]["status"] in {"blocked","not_reached"}:
            outcome=sources[-1]["status"]
        else:
            outcome="listing_unconfirmed"
        witnesses=[{"url":page["url"],"body_sha256":page["body_sha256"],
                    "checked_at":page["checked_at"],**page["wordpress_category_witness"]}
                   for task_state in tasks for page in task_state["pages"]
                   if "wordpress_category_witness" in page]
        if witnesses:
            sources[-1]["wordpress_category_witnesses"]=witnesses
        wpmu_witnesses=[{"url":page["url"],"body_sha256":page["body_sha256"],
                         "checked_at":page["checked_at"],**page["wpmu_listing_witness"]}
                        for task_state in tasks for page in task_state["pages"]
                        if "wpmu_listing_witness" in page]
        if wpmu_witnesses:
            sources[-1]["wpmu_listing_witnesses"]=wpmu_witnesses
        if row["source_id"]=="company-syde":
            witnesses=[{"url":page["url"],"body_sha256":page["body_sha256"],
                        "checked_at":page["checked_at"],**page["syde_listing_witness"]}
                       for task_state in tasks for page in task_state["pages"]
                       if "syde_listing_witness" in page]
            if witnesses:
                sources[-1]["syde_listing_witnesses"]=witnesses
        sources[-1]["listing_outcome"]=outcome
    candidates={}
    for s in state["tasks"].values():
        for c in s["candidates"]:
            # Only exact URLs or provider IDs; never merge distinct employer roles.
            key=job_key(c)
            if key in candidates:
                prior=candidates[key]
                ids=sorted(set(prior["source_ids"]+c["source_ids"]))
                # The earlier board copy must not hide a subsequently imported
                # employer/ATS record. Do not blend facts from different copies.
                if _listing_preference(c)<_listing_preference(prior):
                    candidates[key]=copy.deepcopy(c)
                candidates[key]["source_ids"]=ids
            else:
                candidates[key]=copy.deepcopy(c)
    # Direct HTTP coverage is represented in sources/tasks, not browser visits.
    # Retain the legacy parameter for callers; it cannot authenticate evidence.
    excluded=set(plan.get("provider_exclusions",[]))
    recovery = ({"controller_recovery_counts": annotate_recovery(plan, state, sources)}
                if "provider_exclusions" in plan and plan.get("source_strategy") != "api_ats_feed_first" else {})
    if plan.get("source_strategy") == "api_ats_feed_first":
        recovery["task_continuation"] = task_continuation(plan, state)
    return {**recovery, "schema_version":"2.1","run_id":state["run_id"],"started_at":state["started_at"],"finished_at":now(),
        "registry_snapshot_sha256":plan["registry_snapshot_sha256"],"config_snapshot_sha256":plan["config_snapshot_sha256"],
        "active_source_ids":[x["source_id"] for x in sources],"sources":sources,"coverage_claim":"partial",
        "target_count":target,"verified_count":0,"shortlist":[],"review_complete":False,"candidate_discovery":list(candidates.values()),
        "discovery_stages":[{"provider":provider,"status":"not_reached",
            "reason":"retired_by_user" if provider == "google" else "excluded_by_caller" if provider in excluded else "direct_only_no_connector"}
            for provider in ("exa","chatgpt_web_browser","google")],
        "source_counts":dict(Counter(s["status"] for s in sources)),
        "listing_outcome_counts":dict(Counter(s["listing_outcome"] for s in sources)),"task_counts":dict(Counter(s["status"] for s in state["tasks"].values())),
        "network_pages":sum(len(s["pages"]) for s in state["tasks"].values()),"register_writes":0,"external_submissions":0}


def main(argv=None):
    """Service-account CLI for an explicitly started private run.

    The ChatGPT connector controller may instead call routes_for/run_batch
    in a trusted invocation immediately after its own live authorized read.
    There is intentionally no --snapshot live authorization option.
    """
    import argparse
    from urllib.parse import quote
    from .registry_filter import (
        _service_account_token, _request_json,
        RegistrySourceError,
    )
    parser=argparse.ArgumentParser(description="On-demand read-only API/ATS/feed discovery")
    parser.add_argument("--spreadsheet-id",required=True)
    parser.add_argument("--out-dir",type=Path,required=True)
    parser.add_argument("--batch-size",type=int,default=32)
    parser.add_argument("--batches",type=int,default=None)
    parser.add_argument("--page-cap",type=int,default=6)
    parser.add_argument("--target",type=int,default=None)
    parser.add_argument("--retry-transient",action="store_true")
    args=parser.parse_args(argv)
    if args.batches is not None and not 1<=args.batches<=20:
        parser.error("Invalid explicit batch budget")
    if args.target is not None and not 1<=args.target<=50:
        parser.error("Invalid explicit target")
    credentials=os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON","")
    if not credentials:
        raise RegistrySourceError("Current read-only Register access is required; no public sources queried")
    token=_service_account_token(json.loads(credentials))
    base="https://sheets.googleapis.com/v4/spreadsheets/"+quote(args.spreadsheet_id,safe="")
    def values(name):
        obj=_request_json(base+"/values/"+quote(name,safe="!"),token)
        return obj.get("values",[])
    config_rows=values("Config!A1:D2000")
    if not config_rows or config_rows[0][:2]!=["key","value"]:
        raise RegistrySourceError("Invalid current Config schema")
    required={"max_posting_age_days","min_monthly_salary_eur","target_role_families","allowed_listing_languages","vacancy_search_mode","vacancy_search_stop_when_target_verified"}
    current_keys={"policy_version","vacancy_allowed_employer_regions","vacancy_income_classification_id",
                  "allowed_work_locations","vacancy_require_verified_salary_for_final",
                  "vacancy_browser_fallback_if_under_target","vacancy_external_browser_fallback_min_verified",
                  "max_output_roles"}
    relevant=required|current_keys
    policy={}
    for row in config_rows[1:]:
        if row and row[0] in relevant:
            if len(row)<2 or row[0] in policy:
                raise RegistrySourceError("Invalid current Config entry")
            policy[row[0]]=row[1]
    if not required.issubset(policy) or policy["vacancy_search_stop_when_target_verified"]!="FALSE" or policy["vacancy_search_mode"] not in {"exhaustive_all_active_sources","api_ats_feed_first"}:
        raise RegistrySourceError("Current data-first search Config required")
    from vacature_engine.current_search_policy import current_scope
    try:
        current = current_scope(policy)
    except (KeyError, TypeError, ValueError) as exc:
        raise RegistrySourceError("Current high-income Config is incomplete or inconsistent") from exc
    if not current:
        parser.error("Legacy live discovery retired; use the current data-first policy")
    from .current_discovery import data_first_plan, registered_scan
    manifest=Path(__file__).resolve().parents[2]/"source-specs.deploy.json"
    specs=json.loads(manifest.read_text(encoding="utf-8"))
    try:
        plan=data_first_plan(policy,specs)
        target=plan["current_search_policy"]["target"]
        if args.target not in (None,target):
            raise ValueError("Current hard policy cannot be weakened")
    except (KeyError,TypeError,ValueError) as exc:
        raise RegistrySourceError("Current data-first policy or catalog invalid") from exc
    rep=registered_scan(plan,args.out_dir,target=target,batches=args.batches or 20,
                        batch_size=args.batch_size,page_cap=args.page_cap,
                        retry_transient=args.retry_transient)
    print(json.dumps({"source_strategy":rep["source_strategy"],
                      "source_counts":rep["source_counts"],"task_counts":rep["task_counts"],
                      "candidate_count":len(rep["candidate_discovery"])}))
    return 2  # Discovery does not prove a shortlist.


if __name__=="__main__":
    raise SystemExit(main())
