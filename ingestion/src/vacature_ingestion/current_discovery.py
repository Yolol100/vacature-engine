"""Current data-first vacancy discovery and private external review queue.

This is a project-owned, on-demand helper, not a scheduler or a search provider.
Only the trusted controller may attest source access, prior application history
and verified results. A search hit or structured page is never a final match.
"""
from __future__ import annotations
from vacature_engine.current_search_policy import V5_PROFILE, revised_policy, v4_policy, v5_policy

import argparse
import copy
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from vacature_engine.observations import is_role_specific_vacancy_url, normalize_canonical_url
from .official_page import extract_ats_page_signals
from .ats_resolver import resolve_ats_url, valid_board_account
from .provider_chain import _public_url
from .normalize import LISTING_TEXT_BYTES
from .requirement_match import compare_imported_requirements
from .role_scope import imported_scope_review
from .final_review import _verified_evidence
from .registry_filter import required_registry_ids
from vacature_engine.current_search_policy import current_scope
from .source_batch import (
    PublicReader, StopScan, atomic_json, digest, job_key, now, report as build_report,
    routes_for, run_batch, task_ready, textval, safe_url, RETIRED_SOURCE_IDS, is_marketplace,
)

# Discovery queries, not eligibility conditions. Search fully remote roles
# without geography filters; verify original date, employer, exact applicant
# restriction, employment type and pay only against the exact official role.
QUERY_ROUNDS = (
    ("WordPress developer fully remote official careers full time",
     "WooCommerce developer remote anywhere official employer jobs",
     "WordPress plugin engineer fully remote global careers",
     "WordPress technical support fully remote employee vacancy"),
    ("remote WordPress developer full time Ashby Greenhouse Lever Workable",
     "remote WooCommerce developer full time Teamtailor Recruitee Personio",
     "WordPress Gutenberg PHP engineer remote full time job posting",
     "WordPress theme plugin developer work from anywhere careers"),
    ("WordPress developer remote US full time official ATS",
     "WordPress developer remote UK full time official ATS",
     "WordPress developer remote Canada Australia official careers",
     "WordPress developer remote worldwide full time salary"),
    ("WooCommerce WordPress engineer remote employee not freelance",
     "WordPress plugin QA engineer remote full time employer careers",
     "WordPress CMS support specialist remote full time ATS",
     "WordPress vacature remote fulltime official employer"),
)
MAX_QUERY_ROUNDS = len(QUERY_ROUNDS)
MAX_HITS = 400
MAX_PAGE_READS = 60


def _bounded_count(value, lower, upper, name):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError("Invalid " + name)
    return value


def _role_url(value):
    url = _public_url(value)
    if not url:
        return None
    parts = urlsplit(url)
    key = job_key({"url": url, "title": ""})
    # Only exact recognized ATS aliases may be converted from an application
    # path to its corresponding detail page; never visit a generic form.
    if key[0] in {"greenhouse", "lever", "workable", "ashby"}:
        suffix = "/application" if key[0] == "ashby" else "/apply"
        if parts.path.rstrip("/").endswith(suffix):
            url = parts._replace(path=parts.path.rstrip("/")[:-len(suffix)]).geturl()
    return url if is_role_specific_vacancy_url(url) else None


def _role_key(url):
    # The same ATS vacancy/application URLs are one role. A role-specific
    # canonical URL is sufficient for other employers, regardless of title.
    key = job_key({"url": normalize_canonical_url(url), "title": ""})
    return key


def _unique_role_keys(values):
    if not isinstance(values, list) or len(values) > 10000:
        raise ValueError("Invalid role URL collection")
    keys = set()
    for value in values:
        url = _role_url(value)
        if url is None:
            raise ValueError("Role identity must be an exact public HTTPS URL")
        keys.add(_role_key(url))
    return keys


def _config_integer(config, key):
    """Read integral Config values without bool coercion or truncation."""
    value = config.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("Invalid integer Config key: " + key)
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid integer Config key: " + key) from exc
    if isinstance(value, float) and value != number:
        raise ValueError("Invalid integer Config key: " + key)
    return number


def registered_plan(rows, specs, config, *, _data_only=False):
    """Historical Register-plan compatibility; new runs use data_first_plan.

    This is not an alternate account authorization mechanism. Only public
    source fields and the minimum search config enter the pinned plan.
    """
    if not isinstance(config, dict) or not current_scope(config):
        raise ValueError("Current high-income Config required")
    if v5_policy(config) and not _data_only:
        raise ValueError("V5 requires the existing data-first route")
    target = _config_integer(config, "vacancy_external_browser_fallback_min_verified")
    age = _config_integer(config, "max_posting_age_days")
    max_output = _config_integer(config, "max_output_roles")
    try:
        exact_salary = Decimal(str(config["min_monthly_salary_eur"]))
        salary = float(exact_salary)
    except (KeyError, InvalidOperation, ValueError, OverflowError) as exc:
        raise ValueError("Invalid minimum salary Config") from exc
    if (not 5 <= target <= 50 or max_output < target
            or not math.isfinite(salary)
            or (v5_policy(config) and (age != 30 or exact_salary != 2500 or target != 5 or max_output != 5))
            or (v4_policy(config) and (age != 14 or exact_salary != 2500 or target != 5 or max_output != 5))
            or (not v5_policy(config) and not v4_policy(config) and not revised_policy(config) and (not 1 <= age <= 14 or exact_salary < 3000))
            or (revised_policy(config) and (age != 28 or exact_salary != 0))
            or config.get("vacancy_search_mode") not in ({"exhaustive_all_active_sources", "api_ats_feed_first"} if _data_only else {"exhaustive_all_active_sources"})
            or config.get("vacancy_search_stop_when_target_verified") != "FALSE"
            or config.get("target_role_families") != "wordpress_ecosystem"):
        raise ValueError("Current hard policy cannot be weakened")
    policy = _search_plan_policy(config, target=target, data_only=_data_only)
    plan = routes_for(rows, specs, policy)
    plan["current_search_policy"] = {"target": target, "max_age": age, "salary_floor_eur": salary}
    plan["plan_sha256"] = digest({k: v for k, v in plan.items() if k != "plan_sha256"})
    return plan


def _search_plan_policy(config, *, target, data_only):
    keys = ("policy_version", "vacancy_policy_revision", "vacancy_salary_qualification",
            "max_posting_age_days", "min_monthly_salary_eur",
            "target_role_families", "allowed_listing_languages", "vacancy_search_mode",
            "vacancy_search_stop_when_target_verified", "vacancy_allowed_employer_regions",
            "vacancy_income_classification_id", "allowed_work_locations",
            "vacancy_require_verified_salary_for_final", "vacancy_browser_fallback_if_under_target",
            "vacancy_external_browser_fallback_min_verified", "max_output_roles")
    policy = {k: config[k] for k in keys if k in config}
    policy.update(provider_chain=True, target_count=target, requested_language="en",
                  excluded_providers=["exa", "chatgpt_web_browser", "google", "searxng"])
    if data_only:
        policy["data_only"] = True
    return policy

# The compact, versioned data-source inventory replaces Bronnen as the primary
# runtime input. The existing deploy manifest remains the adapter definition;
# it is not an authorization to start every old tenant or generic website.
_DATA_SOURCE_FIELDS = ("source_id", "source_name", "source_type", "base_url", "access_mode")
_DATA_SOURCE_ROWS = (
    ('authentic-jobs', 'Authentic Jobs', 'job_board', 'https://authenticjobs.com/', 'public_web'),
    ('company-10up', 'Fueled', 'employer_direct', 'https://fueled.com/careers/', 'official_careers'),
    ('company-acquia', 'Acquia', 'employer_direct', 'https://www.acquia.com/careers/open-positions', 'official_careers'),
    ('company-awesome-motive', 'Awesome Motive', 'employer_direct', 'https://www.workable.com/api/accounts/awesomemotive?details=true', 'public_api'),
    ('company-crowd-favorite', 'Crowd Favorite', 'employer_direct', 'https://crowdfavorite.com/about/careers/', 'official_careers'),
    ('company-elementor', 'Elementor', 'employer_direct', 'https://elementor.careers/wp-json/wp/v2/internal-jobs', 'public_api'),
    ('company-human-made', 'Human Made', 'employer_direct', 'https://www.workable.com/api/accounts/humanmade?details=true', 'public_api'),
    ('company-pantheon', 'Pantheon', 'employer_direct', 'https://pantheon.io/about/careers/openings', 'official_careers'),
    ('company-rocket-net', 'Rocket.net', 'employer_direct', 'https://rocket.net/careers/', 'official_careers'),
    ('company-servebolt', 'Servebolt', 'employer_direct', 'https://careers.servebolt.com/jobs', 'official_careers'),
    ('company-syde', 'Syde', 'employer_direct', 'https://syde.com/career/', 'official_careers'),
    ('company-team-blue', 'team.blue', 'employer_direct', 'https://careers.team.blue/', 'public_rss'),
    ('company-vaimo', 'Vaimo (digital commerce agency)', 'employer_direct', 'https://careers.vaimo.com/jobs', 'official_careers'),
    ('company-wordfence', 'Wordfence / Defiant', 'employer_direct', 'https://www.wordfence.com/employment/', 'official_careers'),
    ('company-wpmu-dev', 'WPMU DEV', 'employer_direct', 'https://wpmudev.com/careers/', 'official_careers'),
    ('four-day-week', '4dayweek.io', 'job_board', 'https://4dayweek.io/jobs', 'public_web+account_optional'),
    ('greenhouse', 'Greenhouse public ATS', 'ats', 'https://boards.greenhouse.io/', 'official_ats'),
    ('himalayas', 'Himalayas', 'discovery_api', 'https://himalayas.app/jobs/api/search', 'public_api+attribution'),
    ('jobicy-api', 'Jobicy Remote Jobs API', 'discovery_api', 'https://jobicy.com/api/jobs', 'public_api+attribution'),
    ('remotive', 'Remotive Remote Jobs API', 'discovery_api', 'https://remotive.com/api/remote-jobs', 'public_api+attribution'),
    ('remote-ok', 'RemoteOK public API', 'job_board', 'https://remoteok.com/api', 'public_api+attribution'),
    ('arbeitnow-api', 'Arbeitnow public API', 'discovery_api', 'https://www.arbeitnow.com/api/job-board-api', 'public_api+attribution'),
    ('working-nomads', 'Working Nomads public feed', 'job_board', 'https://www.workingnomads.com/api/exposed_jobs/', 'public_api+attribution'),
    ('remote-landers-api', 'RemoteLanders public API', 'discovery_api', 'https://remotelanders.com/api/jobs', 'public_api+attribution'),
    ('remotejobs-org', 'RemoteJobs.org public API', 'discovery_api', 'https://remotejobs.org/api/v1/jobs', 'public_api+attribution'),
    ('personio', 'Personio public ATS', 'ats', 'https://www.personio.com/', 'official_ats'),
    ('teamtailor', 'Teamtailor public ATS', 'ats', 'https://www.teamtailor.com/', 'official_ats'),
    ('trulyremotework', 'TrulyRemoteWork', 'job_board', 'https://trulyremotework.com/', 'public_web'),
    ('we-work-remotely', 'We Work Remotely', 'job_board', 'https://weworkremotely.com/', 'public_feed+attribution'),
    ('wordpress-jobs', 'WordPress Jobs', 'job_board', 'https://jobs.wordpress.net/', 'public_web'),
    ('workable', 'Workable public ATS', 'ats', 'https://apply.workable.com/', 'public_api'),
)
_DATA_ADAPTERS = frozenset({"greenhouse", "lever", "ashby", "workable",
                            "personio", "wordpressjobs", "weworkremotely", "teamtailor",
                            "himalayas", "jobicy", "remotive", "remoteok", "arbeitnow",
                            "workingnomads", "remotelanders", "publicfeeds"})
_WWR_FEEDS = frozenset({"programming", "design", "customer-support", "front-end"})
_DYNAMIC_PROVIDERS = {
    "greenhouse": "https://boards.greenhouse.io/",
    "lever": "https://jobs.lever.co/",
    "ashby": "https://jobs.ashbyhq.com/",
    "workable": "https://apply.workable.com/",
    "personio": "https://www.personio.com/",
    "teamtailor": "https://www.teamtailor.com/",
    "smartrecruiters": "https://jobs.smartrecruiters.com/",
    "pinpoint": "https://www.pinpointhq.com/",
    "gem": "https://jobs.gem.com/",
    "polymer": "https://jobs.polymer.co/",
    "recruitee": "https://recruitee.com/",
}


def prepare_ats_catalog_hints(board_urls, *, blocked_route_prefixes=()):
    """Classify public directory links offline; never activate or fetch a URL.

    Feed independently sourced public board URLs in batches. An unknown
    platform stays manual research, not an invented adapter or a source grant.
    Output contains no candidate data and no claim of employer ownership.
    """
    if not isinstance(board_urls, list) or len(board_urls) > 5000:
        raise ValueError("Bounded public board URL batch required")
    if (not isinstance(blocked_route_prefixes, (list, tuple))
            or any(_public_url(x) is None for x in blocked_route_prefixes)):
        raise ValueError("Invalid blocked route scope")
    denied = [urlsplit(_public_url(u)) for u in blocked_route_prefixes]

    def blocked(url):
        u = urlsplit(url)
        return any(u.hostname == d.hostname and
                   (not d.path.rstrip("/") or u.path.rstrip("/") == d.path.rstrip("/")
                    or u.path.startswith(d.path.rstrip("/") + "/"))
                   for d in denied)

    hints = {}
    counts = {"raw_urls": len(board_urls), "invalid_or_denied": 0,
              "duplicates": 0, "reviewable": 0, "research_only": 0}
    for raw in board_urls:
        url = _public_url(raw)
        try:
            if not url or is_marketplace(url):
                raise ValueError("Not a permitted public board hint")
            parts = safe_url(url)
            if parts.query or blocked(url) or parts.hostname in {
                    "google.com", "www.google.com", "serpapi.com", "www.serpapi.com"}:
                raise ValueError("Unsafe or denied board hint")
        except (StopScan, ValueError):
            counts["invalid_or_denied"] += 1
            continue
        hint = resolve_ats_url(url)
        if hint and hint["provider"] != "jobylon-ats":
            board = hint["careers_url"]
            # No guessed account, generic navigation or URL with unreviewed
            # path suffix can turn an unsupported provider into an API call.
            supported = (hint["provider"] in _DYNAMIC_PROVIDERS
                         and not (hint["provider"] == "greenhouse" and
                                  ".eu." in urlsplit(board).hostname)
                         and (url.rstrip("/") == board or (hint["provider"] == "teamtailor"
                              and url.rstrip("/") == board + "/jobs"))
                         and valid_board_account(hint["provider"], hint["account"])
                         and hint["account"].casefold() not in {
                             "j", "job", "jobs", "careers", "api", "login", "search", "apply"})
            if hint["provider"] == "recruitee":
                supported = bool(supported and re.fullmatch(
                    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", hint["account"])
                    and hint["account"] not in {"www", "docs", "support"})
            if blocked(board):
                counts["invalid_or_denied"] += 1
                continue
            key = board
            item = {**hint, "catalog_board_url": url, "status": "independent_employer_binding_required" if supported
                    else "research_only_provider_or_noncanonical_board", "automatic_fetch": False}
        else:
            key = url.rstrip("/")
            supported = False
            item = {"provider": hint["provider"] if hint else "unknown",
                    "careers_url": key, "status": "research_only_provider_or_noncanonical_board",
                    "automatic_fetch": False}
        if key in hints:
            counts["duplicates"] += 1
            # A canonical board seen later can improve a research hint, but
            # neither entry authorizes a network request.
            if supported and hints[key]["status"] != "independent_employer_binding_required":
                hints[key] = item
            continue
        hints[key] = item
    counts["reviewable"] = sum(x["status"] == "independent_employer_binding_required"
                              for x in hints.values())
    counts["research_only"] = len(hints) - counts["reviewable"]
    return {"schema": "private-ats-catalog-hints.v1", "counts": counts,
            "ats_board_hints": list(hints.values()), "verified_count": 0, "register_writes": 0}


def prepare_ats_catalog_csv(csv_path, *, blocked_route_prefixes=()):
    """Read a local public board directory, never a network/activation plan."""
    path = Path(csv_path)
    if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Bounded local CSV required")
    totals = {"raw_urls": 0, "invalid_or_denied": 0, "duplicates": 0,
              "reviewable": 0, "research_only": 0}
    hints = {}
    batches = 0

    def consume(urls):
        nonlocal batches
        if not urls:
            return
        result = prepare_ats_catalog_hints(urls, blocked_route_prefixes=blocked_route_prefixes)
        batches += 1
        for key in ("raw_urls", "invalid_or_denied", "duplicates"):
            totals[key] += result["counts"][key]
        for item in result["ats_board_hints"]:
            key = item["careers_url"]
            if key in hints:
                totals["duplicates"] += 1
                if (item["status"] == "independent_employer_binding_required"
                        and hints[key]["status"] != item["status"]):
                    hints[key] = item
            else:
                hints[key] = item

    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        if (not reader.fieldnames or "board_url" not in reader.fieldnames
                or len(reader.fieldnames) != len(set(reader.fieldnames))):
            raise ValueError("Unique CSV header with board_url required")
        pending = []
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("Malformed public directory row")
            pending.append(row["board_url"])
            if totals["raw_urls"] + len(pending) > 100000:
                raise ValueError("Public directory exceeds 100,000 rows")
            if len(pending) == 5000:
                consume(pending)
                pending = []
        consume(pending)
    totals["reviewable"] = sum(x["status"] == "independent_employer_binding_required"
                               for x in hints.values())
    totals["research_only"] = len(hints) - totals["reviewable"]
    return {"schema": "private-ats-catalog-hints.v1", "counts": totals,
            "batches": batches, "ats_board_hints": list(hints.values()),
            "verified_count": 0, "register_writes": 0}


def data_first_plan(config, specs, *, bindings=None, today=None, include_release_candidates=False):
    """Primary current discovery plan, independent of legacy source rows.

    A binding is a same-day, owner/controller-reviewed employer-to-public-ATS
    link, not a raw search hit or a claim of role eligibility. The caller must
    have independently verified ownership, current source terms, and access.
    The fixed runtime's network pin/host policy still governs every GET.
    No arbitrary endpoints, automatic source registration or HTML fallbacks.
    """
    if not isinstance(specs, list):
        raise ValueError("Trusted deploy adapter definitions required")
    if today is None:
        today = datetime.now(ZoneInfo("Europe/Amsterdam")).date()
    if type(today) is not date:
        raise ValueError("Current Amsterdam date required")
    if bindings is None:
        bindings = []
    if not isinstance(bindings, list) or len(bindings) > 50:
        raise ValueError("Bounded reviewed ATS bindings required")
    rows = {x[0]: dict(zip(_DATA_SOURCE_FIELDS, x), status="active") for x in _DATA_SOURCE_ROWS}
    selected = [copy.deepcopy(s) for s in specs
                if isinstance(s, dict) and s.get("adapter") in _DATA_ADAPTERS
                and required_registry_ids(s) <= rows.keys()
                and (s.get("adapter") != "weworkremotely" or s.get("account") in _WWR_FEEDS)]
    # A staged manifest entry is not an owner egress grant. The existing
    # fixed release defaults to the unchanged plan until explicit promotion.
    if type(include_release_candidates) is not bool:
        raise ValueError("Explicit release candidate selection required")
    staged = [s for s in specs if isinstance(s, dict)
              and s.get("options", {}).get("release_candidate") == "free-ats-20261216"]
    selected = [s for s in selected if not s.get("options", {}).get("release_candidate")]
    if include_release_candidates:
        expected = {("personio", "verdure"), ("personio", "mtr-rechtsanwaltsgesellschaft-mbh"),
                    ("workable", "ebeacon"), ("workable", "kanopi")}
        if len(staged) != len(expected) or {(s.get("adapter"), s.get("account")) for s in staged} != expected:
            raise ValueError("Exact reviewed release candidate inventory required")
        for spec in staged:
            spec = copy.deepcopy(spec)
            provider, account = spec["adapter"], spec["account"]
            if provider not in rows:
                rows[provider] = dict(source_id=provider, source_name=provider + " public ATS",
                    source_type="ats", base_url=_DYNAMIC_PROVIDERS[provider], access_mode="official_ats", status="active")
            sid = "data-tenant-" + digest([provider, account.casefold(), "global"])[:24]
            spec["options"]["registry_source_id"] = sid
            rows[sid] = dict(source_id=sid, source_name=spec["employer"],
                source_type="employer_direct", base_url=_DYNAMIC_PROVIDERS[provider],
                access_mode="official_ats", status="active")
            selected.append(spec)
    def identity(spec):
        return (spec.get("adapter"), str(spec.get("account", "")).casefold(),
                spec.get("options", {}).get("api_region", "global"))
    known = {identity(s) for s in selected}
    provenance = []
    for binding in bindings:
        if (not isinstance(binding, dict)
                or set(binding) != {"employer", "employer_url", "board_url", "checked_on", "ownership_evidence"}
                or not all(isinstance(v, str) and v and len(v) <= 2048 for v in binding.values())
                or binding["checked_on"] != today.isoformat()
                or len(binding["ownership_evidence"].strip()) < 20):
            raise ValueError("Same-day independently reviewed ATS ownership binding required")
        board_url = binding["board_url"]
        owner_url = binding["employer_url"]
        try:
            board = safe_url(board_url)
            owner = safe_url(owner_url)
        except StopScan as exc:
            raise ValueError("Unsafe reviewed binding URL") from exc
        resolved = resolve_ats_url(board_url)
        if (not resolved or resolved["provider"] not in _DYNAMIC_PROVIDERS
                or board_url.rstrip("/") != resolved["careers_url"]
                or board.query or board.fragment or owner.hostname == board.hostname
                or resolve_ats_url(owner_url) or not valid_board_account(resolved["provider"], resolved["account"])):
            raise ValueError("Exact employer-owned public board required")
        provider, account = resolved["provider"], resolved["account"]
        if provider in {"workable", "smartrecruiters", "gem", "polymer"} and account.casefold() in {
                "j", "jobs", "job", "careers", "api", "login", "search", "apply"}:
            raise ValueError("Generic provider navigation is not a tenant")
        if provider == "recruitee" and account in {"www", "api", "docs", "support", "jobs", "careers", "login"}:
            raise ValueError("Generic provider navigation is not a tenant")
        if provider in {"personio", "teamtailor", "pinpoint", "recruitee"} and not re.fullmatch(
                r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", account):
            raise ValueError("Exact DNS tenant label required")
        if provider == "greenhouse" and ".eu." in board.hostname:
            # The existing global adapter cannot safely infer an EU API route.
            raise ValueError("EU Greenhouse bulk route not implemented")
        region = "eu" if provider == "lever" and board.hostname == "jobs.eu.lever.co" else "global"
        ident = (provider, account.casefold(), region)
        if ident in known:
            raise ValueError("Duplicate existing or discovered ATS tenant")
        known.add(ident)
        sid = "data-tenant-" + digest(list(ident))[:24]
        rows.setdefault(provider, {"source_id": provider, "source_name": provider + " public ATS",
            "source_type": "ats", "base_url": _DYNAMIC_PROVIDERS[provider],
            "access_mode": "official_ats", "status": "active"})
        rows[sid] = {"source_id": sid, "source_name": binding["employer"][:180],
            "source_type": "employer_direct", "base_url": owner_url,
            "access_mode": "official_careers", "status": "active"}
        options = {"registry_source_id": sid}
        if provider == "lever":
            options["api_region"] = region
        if provider in {"personio", "teamtailor", "pinpoint", "smartrecruiters", "workable", "gem", "polymer", "recruitee"}:
            options["reviewed_board_url"] = board_url.rstrip("/")
        if provider == "personio":
            options["personio_tld"] = board.hostname.rsplit(".", 1)[-1]
        selected.append({"source_id": provider, "adapter": provider, "account": account,
                         "employer": binding["employer"][:180], "options": options})
        provenance.append({"source_id": sid, "provider": provider, "account": account,
                           "board_url": board_url, "employer_url": owner_url,
                           "checked_on": binding["checked_on"],
                           "ownership_evidence_sha256": digest(binding["ownership_evidence"])})
    plan = registered_plan(list(rows.values()), selected, config, _data_only=True)
    if any(t["kind"] == "html" for t in plan["tasks"]):
        raise ValueError("HTML route escaped data-only policy")
    if any(not row["task_ids"] for row in plan["sources"]):
        raise ValueError("Data source has no reviewed machine-readable route")
    plan["source_strategy"] = "api_ats_feed_first"
    plan["legacy_register_used_for_primary"] = False
    plan["source_authority"] = "reviewed_data_catalog_and_current_controller_bindings"
    plan["discovered_bindings"] = provenance
    plan["plan_sha256"] = digest({k: v for k, v in plan.items() if k != "plan_sha256"})
    return plan


# Availability is distinct from eligibility. Field names retain provider
# semantics; no positive final fact or assessment can be supplied by a feed.
_FIELD_GROUPS = {
    "publication": ("first_published", "datePosted", "createdAt", "created_at",
                    "publishedAt", "published_at", "published_on", "published",
                    "pubDate", "date_published", "publication_date", "posted_at"),
    "remote": ("workplaceType", "work_arrangement", "remoteStatus", "isRemote", "remote"),
    "location": ("location", "locations", "locationRestrictions", "secondaryLocations",
                 "candidate_required_location", "jobGeo", "country", "categories"),
    "salary": ("salary", "salaryRange", "compensation", "baseSalary", "salary_text",
               "annualSalaryMin", "annualSalaryMax", "salaryMin", "salaryMax",
               "salary_min", "salary_max", "compensation_minimum", "compensation_maximum"),
    "hours": ("hours_per_week_min", "hours_per_week_max", "employmentType",
              "employment_type", "schedule_type"),
}
_TEXT_CUES = {
    "publication": r"\b(?:originally posted|original publication date|date posted|posted on|oorspronkelijk gepubliceerd|publicatiedatum)\b",
    "remote": r"\b(?:remote|hybrid|hybride|on.site|op afstand|thuiswerken)\b",
    "location": r"\b(?:netherlands|nederland|worldwide|anywhere|europe|europa|residency|based in|work from|woonachtig)\b",
    "salary": r"(?:[€$£]\s*\d|\b(?:salary|base pay|compensation|salaris|basissalaris|loon)\b)",
    "hours": r"\b(?:hours per week|uur per week|part.time|full.time|deeltijd|voltijd)\b",
    "languages": r"\b(?:english|dutch|german|french|engels|nederlands|duits|frans|language|taal)\b",
}
_CUE_PATTERNS = {k: re.compile(v, re.I) for k, v in _TEXT_CUES.items()}


def _imported_listing(candidate, active_ids):
    """Validate the shape of the private engine's saved listing handoff.

    Digests detect changed text; they do not authenticate external facts.
    Do not accept an embedded assessment, employer claim, or verification
    status as authority. A legacy or malformed listing remains review-only.
    """
    ev = candidate.get("listing_evidence")
    if not isinstance(ev, dict):
        return None
    text = ev.get("text")
    observed = ev.get("observed_source_ids")
    if (candidate.get("verification_status") != "discovery_only"
            or ev.get("verification_status") != "untrusted_listing_evidence"
            or ev.get("provider") != candidate.get("provider")
            or not isinstance(observed, list) or not observed
            or not all(isinstance(s, str) and s in active_ids
                       and s in candidate.get("source_ids", []) for s in observed)
            or not _public_url(ev.get("response_url"))
            or not isinstance(ev.get("response_sha256"), str)
            or re.fullmatch(r"[a-f0-9]{64}", ev["response_sha256"]) is None
            or not isinstance(text, str)
            or len(text.encode("utf-8", "replace")) > LISTING_TEXT_BYTES
            or hashlib.sha256(text.encode("utf-8", "replace")).hexdigest() != ev.get("text_sha256")
            or ev.get("text_status") not in {"provided_text", "truncated", "summary_only", "missing"}
            or not isinstance(ev.get("provider_fields"), dict)):
        return None
    if bool(text) != (ev["text_status"] != "missing") and ev["text_status"] != "truncated":
        return None
    return ev


def _listing_review_needs(candidate, active_ids):
    return _review_needs_from_validated_listing(candidate, _imported_listing(candidate, active_ids))


def _review_needs_from_validated_listing(candidate, ev):
    """Internal helper: ev is the locally validated listing, never a caller claim."""
    text = ev["text"] if ev else ""
    fields = ev["provider_fields"] if ev else {}
    # Line numbers refer to the retained text, so avoid returning duplicate
    # descriptions or manufactured quotes. Cues are not interpreted proof.
    lines = text.splitlines()
    groups = {}
    for key, names in (*_FIELD_GROUPS.items(), ("languages", ())):
        supplied = [name for name in names if name in fields
                    and fields[name] is not None and fields[name] != "" and fields[name] != [] and fields[name] != {}]
        refs = [i for i, line in enumerate(lines, 1) if _CUE_PATTERNS[key].search(line)][:6]
        groups[key] = {"availability": ("provider_fields_present" if supplied else
                         "text_mentions" if refs else "not_found_in_import"),
                       "fields": supplied, "text_lines": refs}
    # Only documented Greenhouse first_published carries original-publication
    # semantics. All other source timestamps stay provider hints.
    date_field = None
    if ev and ev.get("scope") == "tenant_listing" and ev.get("provider") == "greenhouse":
        u = urlsplit(ev["response_url"])
        stamp = fields.get("first_published")
        if (u.hostname == "boards-api.greenhouse.io"
                and re.fullmatch(r"/v1/boards/[A-Za-z0-9._-]+/jobs", u.path)
                and isinstance(stamp, str)):
            try:
                date_field = datetime.fromisoformat(stamp.replace("Z", "+00:00")).date().isoformat()
            except ValueError:
                pass
    groups["publication"]["original_date_provider_hint"] = date_field
    groups["publication"]["semantics"] = ("first_published_field" if date_field else
                                         "original_date_unconfirmed")
    # Isolated availability map. Never call a boolean isRemote or a location
    # list proof of full remote NL eligibility; salary presence is not pay proof.
    groups["remote"]["workplace_hint"] = textval(fields.get("workplaceType") or
                                                 fields.get("work_arrangement") or
                                                 fields.get("remoteStatus"), 80)
    text_status = ev["text_status"] if ev else "missing_or_unusable"
    gaps = [key for key, value in groups.items()
            if value["availability"] == "not_found_in_import"]
    if not date_field:
        gaps.append("original_publication_semantics")
    if text_status != "provided_text":
        gaps.append("complete_role_text")
    else:
        gaps.append("role_text_completeness_unverified")
    if not candidate.get("employer"):
        gaps.append("employer_identity")
    if not candidate.get("apply_url_hint"):
        gaps.append("exact_application_link")
    direct_hint = None
    if ev and ev.get("scope") in {"tenant_listing", "tenant_language_listing", "bounded_employer_feed"}:
        direct_hint = _role_url(candidate.get("url"))
    if direct_hint is None:
        # Only an already present exact ATS role/application link is a hint.
        # A generic board URL never becomes an official read authorization.
        for value in (candidate.get("apply_url_hint"), candidate.get("url")):
            url = _role_url(value)
            if url and resolve_ats_url(url):
                direct_hint = url
                break
    scope = imported_scope_review(candidate.get("title"), text, text_status)
    return {
        "status": "imported_evidence_review_only",
        "scope_review": scope,
        "reuse_imported_text": bool(text),
        "text_status": text_status,
        "fields": groups,
        "missing_or_unresolved_in_import": list(dict.fromkeys(gaps)),
        "official_role_url_hint": direct_hint,
        "detail_read": ("no_automatic_detail_scope_review_first" if not scope["automatic_detail_candidate"] else
                        "verify_exact_current_official_role_once" if direct_hint else
                        "resolve_exact_official_employer_role_first"),
        "automatic_fetch": False,
        "still_requires_official_verification": [
            "contracting_employer_and_open_role", "original_publication_date",
            "fully_remote_and_netherlands_contract", "guaranteed_actual_salary_and_hours",
            "high_income_employer_and_hiring_market", "work_and_application_language",
            "complete_requirements_and_candidate_source_evidence", "exact_application_form",
        ],
        "final_score_authorized": False,
    }


def prepare_registered_review(report, *, prior_role_urls, candidate_evidence, config, today):
    """Existing controller's private, offline review of the current discovery report.

    Reuse the latest deduplicated listing copy and the existing requirement
    matcher; no source authority is inferred. The fixed discovery worker
    must never receive candidate claims or history. This phase is called
    only by the trusted private controller after an authorized import.
    """
    if (not isinstance(report, dict) or report.get("schema_version") != "2.1"
            or report.get("verified_count") != 0 or report.get("shortlist") != []
            or (report.get("current_registered_phase") or {}).get("status") != "registered_discovery_only"
            or not isinstance(config, dict) or not current_scope(config)
            or type(today) is not date or not isinstance(candidate_evidence, list)
            or len(candidate_evidence) > 10000):
        raise ValueError("Current private registered discovery and candidate context required")
    try:
        stamp = datetime.fromisoformat(report["finished_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp.astimezone(ZoneInfo("Europe/Amsterdam")).date() != today:
            raise ValueError("Stale discovery report")
    except (KeyError, AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Current same-day discovery report required") from exc
    candidates = report.get("candidate_discovery")
    ids = report.get("active_source_ids")
    if (not isinstance(ids, list) or not all(isinstance(x, str) and x for x in ids)
            or not isinstance(candidates, list) or len(candidates) > 10000):
        raise ValueError("Bounded registered worklist required")
    active_ids = set(ids)
    # Reuse the final gate's live evidence index (unique IDs, current CV
    # pointer, positive claims, provenance). Source existence/meaning remains
    # independently verified by the owning specialist, not this matcher.
    evidence = list(_verified_evidence(candidate_evidence, today, config).values())
    prior = _unique_role_keys(prior_role_urls)
    seen, queue, held_scope = set(), [], []
    counts = {"raw_candidates": len(candidates), "prior_or_duplicate": 0,
              "prior_roles": 0, "duplicates": 0, "invalid_or_unapproved": 0, "with_imported_text": 0,
              "without_imported_text": 0, "accepted": 0,
              "scope_excluded": 0, "scope_deferred": 0}
    public_keys = ("identity", "source_ids", "provider", "title", "employer",
                   "url", "apply_url_hint", "provider_date", "location_hint",
                   "salary_hint", "wordpress_in_title", "shopify_mentioned",
                   "verification_status")
    for item in candidates:
        url = _role_url(item.get("url")) if isinstance(item, dict) else None
        if (not url or item.get("verification_status") != "discovery_only"
                or not textval(item.get("title"), 240)
                or not isinstance(item.get("source_ids"), list) or not item["source_ids"]
                or not all(isinstance(s, str) and s in active_ids for s in item["source_ids"])):
            counts["invalid_or_unapproved"] += 1
            continue
        key = _role_key(url)
        if key in prior or key in seen:
            counts["prior_or_duplicate"] += 1
            counts["prior_roles" if key in prior else "duplicates"] += 1
            continue
        seen.add(key)
        ev = _imported_listing(item, active_ids)
        out = {k: copy.deepcopy(item[k]) for k in public_keys if k in item}
        out["url"] = url
        # Exact provider text retained once. No arbitrary fields or embedded
        # assessments accepted. All candidate claims/IDs remain private.
        if ev:
            out["listing_evidence"] = {k: copy.deepcopy(ev[k]) for k in (
                "provider", "scope", "observed_source_ids", "provider_record_id",
                "text", "text_status", "text_fields", "text_sha256",
                "provider_fields", "omitted_fields", "response_url", "response_sha256",
                "verification_status") if k in ev}
        out["review_needs"] = _review_needs_from_validated_listing(item, ev)
        scope = out["review_needs"]["scope_review"]
        if not scope["automatic_detail_candidate"]:
            counts["scope_excluded" if scope["disposition"] == "excluded_import_scope"
                   else "scope_deferred"] += 1
            held_scope.append({"url": url, "title": out["title"], "scope_review": scope})
            continue
        text = ev["text"] if ev else ""
        out.update(compare_imported_requirements(text, evidence))
        counts["with_imported_text" if text else "without_imported_text"] += 1
        queue.append(out)
    counts["accepted"] = len(queue)
    return {"schema": "private-registered-review-queue.v1",
            "status": "provisional_review_only", "queue": queue, "held_scope": held_scope, "counts": counts,
            "verified_count": 0, "register_writes": 0, "network_requests": 0}


def registered_scan(plan, directory, *, target=5, batches=20, batch_size=8,
                    page_cap=6, retry_transient=False, reader=None, on_batch=None):
    """Trusted caller's bounded registered-only scan using one private checkpoint.

    Optional on_batch receives an isolated provisional candidate snapshot only
    after the checkpoint/report is saved. It cannot change coverage or stop the
    scan by returning a result; it must not perform writes to scan state.
    """
    if on_batch is not None and not callable(on_batch):
        raise ValueError("on_batch must be callable")
    _bounded_count(target, 5, 50, "verified target")
    if (not isinstance(plan, dict) or plan.get("plan_sha256") != digest(
            {k: v for k, v in plan.items() if k != "plan_sha256"})
            or not isinstance(plan.get("current_search_policy"), dict)
            or plan["current_search_policy"].get("target") != target):
        raise ValueError("Current exact registered plan and target required")
    _bounded_count(batches, 1, 20, "batch count")
    _bounded_count(batch_size, 1, 256, "batch size")
    _bounded_count(page_cap, 1, 20, "page cap")
    if type(retry_transient) is not bool:
        raise ValueError("Explicit retry decision required")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    plan_path = directory / "route-plan.json"
    if plan_path.exists() and json.loads(plan_path.read_text(encoding="utf-8")) != plan:
        raise ValueError("Private run plan changed; do not reuse its checkpoint")
    atomic_json(plan_path, plan)
    reader = reader or PublicReader()
    prior_digest = None
    for _ in range(batches):
        state = run_batch(plan, directory / "checkpoint.json", reader=reader,
                          limit=min(batch_size, 8) if plan.get("source_strategy") == "api_ats_feed_first" else batch_size,
                          page_cap=page_cap, resume_partial=True,
                          retry_transient=retry_transient)
        result = build_report(plan, state, target=target)
        if plan.get("source_strategy") == "api_ats_feed_first":
            result.update(source_strategy=plan["source_strategy"],
                          source_authority=plan["source_authority"],
                          legacy_register_used_for_primary=False,
                          discovered_bindings=copy.deepcopy(plan["discovered_bindings"]))
        age = plan["current_search_policy"]["max_age"]
        if age == 30:
            limited = sorted({sid for task in plan["tasks"]
                              if task.get("kind") == "fourdayweek"
                              and task.get("params", {}).get("posted_after", age) < age
                              for sid in task["source_ids"]})
            if limited:
                result["provider_publication_window_limits"] = {
                    sid: {"requested_days": age, "provider_days": 14}
                    for sid in limited}
                result["coverage_claim"] = "partial"
        result["current_registered_phase"] = {
            "status": "registered_discovery_only",
            "external_after_verified_review": True,
            "external_phase_module": "vacature_ingestion.current_discovery",
            "private_runtime_required": True,
            "unverified_results_count_toward_target": False,
        }
        active_ids = set(result["active_source_ids"])
        for candidate in result["candidate_discovery"]:
            candidate["review_needs"] = _listing_review_needs(candidate, active_ids)
        atomic_json(directory / "coverage_report.json", result)
        if on_batch is not None:
            on_batch(copy.deepcopy(result["candidate_discovery"]))
        # Use the same readiness predicate as the batch runner, including
        # terminal parse failures, page-only results and exhausted retries.
        # Reporting labels are evidence, not a second scheduling policy.
        if (plan.get("source_strategy") == "api_ats_feed_first"
                and not any(task_ready(item, resume_partial=True,
                                       retry_transient=retry_transient)
                            for item in state["tasks"].values())):
            break
        checkpoint_digest = digest(state["tasks"])
        if checkpoint_digest == prior_digest:
            break
        prior_digest = checkpoint_digest
    return result


def registered_scan_with_review(plan, directory, *, review_candidate,
                                prior_role_urls, max_review_candidates=400,
                                private_review_context=None, **scan_options):
    """Overlap provisional, read-only specialist review with registered batches.

    The trusted caller supplies an independently authorized review function and
    history; no new provider or network permission is implied. Use a separate
    review runtime/state, respecting the same host limits. The callback result
    is private, provisional evidence, never a verified shortlist or coverage
    assertion. Review failures are explicit and do not cancel discovery.
    The entire registered phase still runs; the external phase and final
    verification contract are unchanged. With private_review_context, wait
    for the final deduplicated import, map its text once with the private
    evidence index, then invoke the same callback on the prepared worklist.
    This avoids early board-only copies triggering redundant review reads.
    Never send private_review_context to the discovery reader or fixed worker.
    """
    if not callable(review_candidate) or "on_batch" in scan_options:
        raise ValueError("A single trusted review callback is required")
    _bounded_count(max_review_candidates, 1, 10000, "review queue cap")
    prior = _unique_role_keys(prior_role_urls)
    if private_review_context is not None and (not isinstance(private_review_context, dict)
            or set(private_review_context) != {"candidate_evidence", "config", "today"}):
        raise ValueError("Private review context must contain only current evidence, Config and date")
    if private_review_context is not None and (
            not isinstance(private_review_context["config"], dict)
            or not current_scope(private_review_context["config"])
            or not isinstance(private_review_context["candidate_evidence"], list)
            or len(private_review_context["candidate_evidence"]) > 10000
            or type(private_review_context["today"]) is not date):
        raise ValueError("Invalid private review context")
    seen, pending, skipped = set(), [], {"history": 0, "deferred": 0, "non_exact": 0}
    non_exact = set()
    scope_held = {}
    with ThreadPoolExecutor(max_workers=1) as worker:
        def enqueue(candidates):
            for candidate in candidates:
                url = _role_url(candidate.get("url"))
                if url is None:
                    identity = job_key(candidate)
                    if identity not in non_exact:
                        non_exact.add(identity)
                        skipped["non_exact"] += 1
                    continue
                key = _role_key(url)
                if key in seen:
                    continue
                if key in prior:
                    seen.add(key)
                    scope_held.pop(key, None)
                    skipped["history"] += 1
                    continue
                scope = candidate["review_needs"]["scope_review"]
                if not scope["automatic_detail_candidate"]:
                    scope_held[key] = scope["disposition"]
                    continue
                scope_held.pop(key, None)
                seen.add(key)
                if len(pending) >= max_review_candidates:
                    skipped["deferred"] += 1
                    continue
                candidate["url"] = url
                pending.append((url, worker.submit(review_candidate, candidate)))

        if private_review_context is None:
            report = registered_scan(plan, directory, on_batch=enqueue, **scan_options)
        else:
            report = registered_scan(plan, directory, **scan_options)
            prepared = prepare_registered_review(report, prior_role_urls=prior_role_urls,
                                                 **private_review_context)
            skipped["history"] = prepared["counts"]["prior_roles"]
            skipped["duplicate"] = prepared["counts"]["duplicates"]
            skipped["non_exact"] = prepared["counts"]["invalid_or_unapproved"]
            skipped["scope_excluded"] = prepared["counts"]["scope_excluded"]
            skipped["scope_deferred"] = prepared["counts"]["scope_deferred"]
            enqueue(prepared["queue"])
        if private_review_context is None:
            skipped["scope_excluded"] = sum(v == "excluded_import_scope" for v in scope_held.values())
            skipped["scope_deferred"] = sum(v == "held_scope_review" for v in scope_held.values())
        outcomes = []
        for url, future in pending:
            try:
                outcomes.append({"url": url, "status": "review_returned",
                                 "evidence": future.result()})
            except Exception as exc:
                outcomes.append({"url": url, "status": "review_error",
                                 "error_type": type(exc).__name__})
    return report, {"status": "provisional_review_only", "outcomes": outcomes,
                    "skipped": skipped, "verified_count": 0}


def _publication_window(max_age, config):
    if config is not None:
        if not isinstance(config, dict) or not v5_policy(config):
            raise ValueError("Explicit selected V5 Config required")
        if type(max_age) is not int or max_age != 30:
            raise ValueError("V5 publication window must be exactly 30 days")
    else:
        _bounded_count(max_age, 1, 14, "publication window")


def external_query_plan(report, *, reviewed_role_urls, registered_phase_closed,
                        documented_gaps, today, target=5, max_age=14, round_index=0,
                        legacy_research_sources=None, config=None):
    """Create only a provider request after registered review, not search proof.

    reviewed_role_urls are the owning specialist's already verified exact roles,
    not raw candidates, scores from an untrusted feed, or guessed totals.
    documented_gaps maps unresolved source IDs to the controller's real blocker.
    The registered-phase closure is an explicit controller decision and cannot
    change the underlying coverage claim.
    """
    _bounded_count(target, 5, 50, "verified target")
    _publication_window(max_age, config)
    if config is not None and target != 5:
        raise ValueError("Selected V5 requires five roles")
    _bounded_count(round_index, 0, MAX_QUERY_ROUNDS - 1, "query round")
    if not isinstance(today, date) or type(registered_phase_closed) is not bool:
        raise ValueError("Current date and phase decision required")
    if not isinstance(report, dict) or not isinstance(report.get("sources"), list):
        raise ValueError("Current registered report required")
    for field in ("registry_snapshot_sha256", "config_snapshot_sha256"):
        if not isinstance(report.get(field), str) or re.fullmatch("[a-f0-9]{64}", report[field]) is None:
            raise ValueError("Pinned current registered report required")
    if config is None and report["config_snapshot_sha256"] == digest(_search_plan_policy(V5_PROFILE, target=5, data_only=True)):
        raise ValueError("V5 report requires explicit matching V5 Config")
    if config is not None and report["config_snapshot_sha256"] != digest(_search_plan_policy(config, target=target, data_only=True)):
        raise ValueError("V5 Config does not match the registered report")
    if not isinstance(report.get("run_id"), str) or not report["run_id"]:
        raise ValueError("Registered run identity required")
    active = report.get("active_source_ids")
    if (not isinstance(active, list) or not active
            or any(not isinstance(x, str) or not x for x in active)
            or len(active) != len(set(active))):
        raise ValueError("Current unique active source inventory required")
    if not isinstance(documented_gaps, dict):
        raise ValueError("Documented registered gaps required")
    sources = {}
    for row in report["sources"]:
        if not isinstance(row, dict) or not isinstance(row.get("source_id"), str):
            raise ValueError("Invalid source evidence")
        sid = row["source_id"]
        if sid not in active or sid in sources:
            raise ValueError("Unknown or duplicate source evidence")
        if row.get("status") not in {"checked_content", "not_reached", "blocked", "unavailable"}:
            raise ValueError("Unknown source evidence state")
        sources[sid] = row
    if set(sources) != set(active):
        raise ValueError("Registered evidence must account for every active source")
    def complete(row):
        if config is not None and row["source_id"] in report.get("provider_publication_window_limits", {}):
            return False
        urls = row.get("listing_urls_checked")
        return (row["status"] == "checked_content"
                and row.get("pagination_complete") is True
                and type(row.get("listing_pages_checked")) is int
                and row["listing_pages_checked"] > 0
                and isinstance(urls, list) and bool(urls)
                and all(_public_url(u) for u in urls)
                and isinstance(row.get("content_evidence"), str)
                and len(row["content_evidence"].strip()) >= 15)

    gaps = {sid for sid, row in sources.items() if not complete(row)}
    if set(documented_gaps) - gaps or any(
            not isinstance(v, str) or len(v.strip()) < 10 for v in documented_gaps.values()):
        raise ValueError("Invalid gap documentation")
    missing = sorted(gaps - documented_gaps.keys())
    count = len(_unique_role_keys(reviewed_role_urls))
    required = count < target
    can_search = required and registered_phase_closed and not missing
    # Legacy source names/URLs are optional research hints ONLY after the
    # primary data run has ended with zero verified roles. They never become
    # a scheduled task, an approved endpoint, or a source of verified facts.
    research = []
    if legacy_research_sources is not None:
        if (not isinstance(legacy_research_sources, list)
                or len(legacy_research_sources) > 2000
                or report.get("source_strategy") != "api_ats_feed_first"):
            raise ValueError("Optional legacy research requires a data-first report")
        if not can_search or count != 0:
            raise ValueError("Legacy research only after a closed zero-result data-first phase")
        excluded = set(active) | RETIRED_SOURCE_IDS | {
            "jobdex-eu", "remote-rocketship", "jobspresso", "remote-com"}
        seen_urls = set()
        for row in legacy_research_sources:
            if not isinstance(row, dict) or row.get("status") != "active":
                continue
            sid = row.get("source_id")
            url = _public_url(row.get("base_url"))
            name = textval(row.get("source_name"), 180)
            if (not isinstance(sid, str) or sid in excluded or not url
                    or not name or url in seen_urls or is_marketplace(url)
                    or row.get("source_type") == "ats"):
                continue
            seen_urls.add(url)
            research.append({"source_id": sid, "name": name, "reference_url": url,
                             "use": "manual_online_research_only", "automatic_fetch": False})
            if len(research) == 20:
                break
    queries = [
        {"query": term,
         "startPublishedDate": (today - timedelta(days=max_age)).isoformat() + "T00:00:00Z",
         "endPublishedDate": today.isoformat() + "T23:59:59Z",
         "numResults": 10}
        for term in QUERY_ROUNDS[round_index]
    ] if can_search else []
    return {
        "schema": "current-external-discovery-plan.v1",
        "registry_snapshot_sha256": report.get("registry_snapshot_sha256"),
        "config_snapshot_sha256": report.get("config_snapshot_sha256"),
        "run_id": report.get("run_id"),
        "registered_source_count": len(active),
        "registered_coverage": "partial" if gaps else "complete",
        "registered_gap_count": len(gaps),
        "unresolved_gap_ids": missing,
        "reviewed_unique_count": count,
        "reviewed_count_authority": "trusted_controller",
        "target_count": target,
        "external_required": required,
        "status": ("external_requested_not_run" if can_search else
                   "registered_review_or_gap_resolution_required" if required
                   else "target_met_finish_registered_coverage"),
        "round_index": round_index,
        "queries": queries,
        **({"policy_revision": V5_PROFILE["vacancy_policy_revision"],
            "provider_preference": ["chatgpt_web_browser"],
            "manual_browser_research_sources": ["google_search_ai", "gemini", "chatgpt_browser"],
            "manual_browser_research_execution": "trusted_controller_only_discovery",
            "manual_browser_results_verified": False,
            "searxng_execution": "disabled"}
           if config is not None else
           {"provider_preference": ["searxng", "chatgpt_web_browser"],
            "searxng_execution": "trusted_controller_only",
            "searxng_local_endpoint": "http://127.0.0.1:18080/search",
            "searxng_result_status": "discovery_only"}),
        "provider_dates_are_discovery_hints": True,
        "paid_api_allowed": False,
        "automatic_provider_account_setup": False,
        "exhaustion_claim": False,
        "legacy_research_hints": research,
    }


def prepare_external_hits(hits, *, registered_role_urls, prior_role_urls,
                          seen_external_urls, blocked_route_prefixes=()):
    """Reduce external results to a private deduplicated worklist.

    blocked_route_prefixes are explicit trusted-controller denial/retirement
    evidence, never generated by a search result. Shared ATS hosts need an
    exact tenant/path prefix, not a blanket host ban unless the host is denied.
    """
    if not isinstance(hits, list) or len(hits) > MAX_HITS:
        raise ValueError("Bounded external hit batch required")
    if (not isinstance(blocked_route_prefixes, (list, tuple))
            or any(_public_url(x) is None for x in blocked_route_prefixes)):
        raise ValueError("Invalid blocked route scope")
    known = (_unique_role_keys(registered_role_urls) | _unique_role_keys(prior_role_urls)
             | _unique_role_keys(seen_external_urls))
    denied = [urlsplit(_public_url(u)) for u in blocked_route_prefixes]

    def blocked(url):
        parts = urlsplit(url)
        return any(parts.hostname == d.hostname and (
            not d.path.rstrip("/") or parts.path.rstrip("/") == d.path.rstrip("/")
            or parts.path.startswith(d.path.rstrip("/") + "/")) for d in denied)

    queue = []
    counts = {"raw_hits": len(hits), "duplicate_or_prior": 0,
              "invalid_or_generic": 0, "denied_route": 0, "accepted": 0}
    for item in hits:
        if not isinstance(item, dict):
            counts["invalid_or_generic"] += 1
            continue
        url = _role_url(item.get("url"))
        title = textval(item.get("title"), 240)
        if not url or not title:
            counts["invalid_or_generic"] += 1
            continue
        if blocked(url):
            counts["denied_route"] += 1
            continue
        key = _role_key(url)
        if key in known:
            counts["duplicate_or_prior"] += 1
            continue
        known.add(key)
        queue.append({
            "url": url, "title": title, "employer": textval(item.get("employer"), 180),
            "source_ids": [], "verification_status": "external_discovery_only",
            "search_provider_date_hint": textval(item.get("publishedDate"), 80),
        })
    # Exact role hits can suggest a new ATS tenant, without guessing accounts
    # or trusting any provider-supplied activation data. The specialist still
    # has to bind the employer's own careers page to the board independently.
    hints = {}
    for item in queue:
        hint = resolve_ats_url(item["url"])
        if (hint and hint["provider"] != "jobylon-ats"
                and not blocked(hint["careers_url"])):
            supported = (hint["provider"] in _DYNAMIC_PROVIDERS and not (
                hint["provider"] == "greenhouse" and ".eu." in urlsplit(hint["careers_url"]).hostname))
            hints.setdefault(hint["careers_url"], {**hint, "from_role_url": item["url"],
                "status": "independent_employer_binding_required" if supported
                          else "research_only_provider_not_implemented",
                "automatic_fetch": False})
    counts["accepted"] = len(queue)
    return {"schema": "private-external-review-queue.v1", "counts": counts,
            "ats_board_hints": list(hints.values()),
            "queue": queue, "register_writes": 0, "verified_count": 0}


def hydrate_external(queue, *, approved_urls, today, max_age=14,
                     max_reads=MAX_PAGE_READS, reader=None, config=None):
    """GET exact newly discovered public role pages after explicit access review.

    approved_urls are exact controller-authorized URLs with automation/terms
    checked. PublicReader enforces robots, pinned public DNS/TLS, request limits,
    host denials and no redirects. Never read links/forms or replay refusals.
    Only return public supplemental signals, never final verification.
    """
    _publication_window(max_age, config)
    _bounded_count(max_reads, 1, MAX_PAGE_READS, "external detail budget")
    if not isinstance(today, date) or not isinstance(queue, list) or len(queue) > MAX_HITS:
        raise ValueError("Invalid current detail queue")
    if not isinstance(approved_urls, list) or len(approved_urls) > MAX_HITS:
        raise ValueError("Explicit exact approved public URLs required")
    approved = {_role_url(u) for u in approved_urls}
    if any(_role_url(u) != u for u in approved_urls):
        raise ValueError("Approval must name the exact canonical worklist URL")
    if None in approved or len(approved) != len(approved_urls):
        raise ValueError("Invalid or duplicate approved URL")
    candidates = {}
    identities = set()
    for item in queue:
        url = _role_url(item.get("url")) if isinstance(item, dict) else None
        if (not url or url != item["url"] or url in candidates
                or _role_key(url) in identities or item.get("source_ids") != []
                or item.get("verification_status") != "external_discovery_only"
                or not textval(item.get("title"), 240)):
            raise ValueError("Invalid or duplicate discovery-only role")
        candidates[url] = item
        identities.add(_role_key(url))
    if approved - candidates.keys():
        raise ValueError("Approval outside exact discovery worklist")
    reader = reader or PublicReader()
    reads = 0
    rows = []
    for url, item in candidates.items():
        out = {"url": url, "title": textval(item.get("title"), 240),
               "employer": textval(item.get("employer"), 180),
               "source_ids": [], "verification_status": "external_discovery_only",
               "review_status": "access_review_required",
               "structured": None, "verified": False}
        if url not in approved:
            rows.append(out)
            continue
        if reads >= max_reads:
            out["review_status"] = "detail_budget_reached"
            rows.append(out)
            continue
        reads += 1
        try:
            meta, raw = reader.get(url)
            if meta.get("status") != 200 or "html" not in str(meta.get("content_type", "")).lower():
                out["review_status"] = "non_html_or_unavailable"
            else:
                evidence = extract_ats_page_signals(
                    raw.decode("utf-8", "replace"), title=out["title"],
                    employer=out["employer"], today=today, include_visible_text=True)
                out.update(review_status=evidence["status"],
                           structured=evidence.get("structured"),
                           page_language=evidence.get("page_language"),
                           page_text=evidence.get("page_text"),
                           page_text_status=evidence.get("page_text_status"),
                           page_text_sha256=evidence.get("page_text_sha256"),
                           page_sha256=hashlib.sha256(raw).hexdigest(),
                           checked_at=now())
                info = out["structured"] or {}
                hints = []
                posted = info.get("date_posted")
                if posted and info.get("date_posted_valid") is True:
                    age = (today - date.fromisoformat(posted)).days
                    if age < 0 or age > max_age:
                        hints.append("original_publication_outside_window_hint")
                if info.get("expired_by_valid_through") is True:
                    hints.append("expiry_hint")
                if not info.get("base_salary_present"):
                    hints.append("salary_not_in_structured_data")
                if not info.get("remote_signal"):
                    hints.append("remote_not_in_structured_data")
                out["review_hints"] = hints
        except StopScan as error:
            out.update(review_status="blocked_or_unavailable", reason=error.reason)
        except (OSError, ValueError, RecursionError, UnicodeError):
            out.update(review_status="unavailable", reason="bounded_read_or_parse_failed")
        rows.append(out)
    return {"schema": "private-external-page-evidence.v1", "detail_requests_attempted": reads,
            "queue": rows, "verified_count": 0, "register_writes": 0,
            "requires_independent_employer_and_final_review": True}


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run_controller_handoff(plan):
    """Run SearXNG only on the trusted controller for an approved fixed plan."""
    from .controller_handoff import dispatch_systemd
    return dispatch_systemd(plan)

def main(argv=None):
    parser = argparse.ArgumentParser(description="Private on-demand external discovery worklist")
    parser.add_argument("phase", choices=["data-plan", "catalog", "plan", "prepare", "hydrate", "review", "searxng-handoff"])
    parser.add_argument("--input", type=Path, required=True,
                        help="Trusted private input JSON, or local public CSV for catalog phase")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.phase == "catalog":
        result = prepare_ats_catalog_csv(args.input)
        atomic_json(args.out, result)
        print(json.dumps({"schema": result["schema"], "batches": result["batches"],
                          "counts": result["counts"], "verified_count": 0, "register_writes": 0}))
        return 0
    if args.phase == "searxng-handoff":
        from .searxng_handoff import load
        result = run_controller_handoff(load(args.input))
        atomic_json(args.out, result)
        print(json.dumps({"status": result["provider_status"], "queue_count": len(result["queue"]),
                          "verified_count": 0, "register_writes": 0}))
        return 0 if result["provider_status"] == "completed" else 2
    data = _load(args.input)
    if not isinstance(data, dict):
        parser.error("Input must be an object")
    if args.phase in {"plan", "hydrate", "review"} or (args.phase == "data-plan" and "today" in data):
        data["today"] = date.fromisoformat(data["today"])
    if args.phase == "data-plan":
        if set(data) - {"config", "bindings", "today", "include_release_candidates"}:
            parser.error("Only policy and reviewed current bindings are accepted")
        data["specs"] = _load(Path(__file__).resolve().parents[2] / "source-specs.deploy.json")
    action = {"data-plan": data_first_plan, "plan": external_query_plan, "prepare": prepare_external_hits,
              "hydrate": hydrate_external, "review": prepare_registered_review}[args.phase]
    # Do not allow untrusted JSON to inject an alternate reader.
    if "reader" in data:
        parser.error("Reader injection is not a CLI input")
    result = action(**data)
    atomic_json(args.out, result)
    # Public console carries counts only, never private inputs/URLs/quotes.
    print(json.dumps({"schema": result.get("schema", "data-first-plan.v1"), "status": result.get("status"),
                      "source_count": len(result.get("sources", [])), "task_count": len(result.get("tasks", [])),
                      "queue_count": len(result.get("queue", [])),
                      "query_count": len(result.get("queries", [])),
                      "verified_count": 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())