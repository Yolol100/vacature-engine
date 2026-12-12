"""One on-demand, read-only vacancy discovery and history preflight.

The live Register governs retired providers; skip their planning and requests.
Existing active public ATS/feeds remain available. Prefer the current provider chain.
This is a REVIEW QUEUE, not a verified recommendation or an application.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, unquote, urlencode, urlsplit

from vacature_engine.observations import canonicalize_observations, is_role_specific_vacancy_url
from vacature_engine.simple import VacancyPolicy, policy_from_config
from vacature_ingestion.adapters.serpapi_google import (
    _ACCOUNT_URL, _get_json, _is_safe_free_account, _safe_candidate_url,
)
from vacature_ingestion.models import SourceSpec
from vacature_ingestion.ats_resolver import resolve_ats_url
from vacature_ingestion.registry_filter import (
    _request_json, _service_account_token, active_source_rows_from_values,
    filter_source_specs,
)
from vacature_ingestion.runner import IngestionRunner, SourceRunResult
from vacature_ingestion.official_review import (
    assess_official_observation, discovery_region_conflict, europe_work_scope,
    geography_signal, rank_fully_verified,
)
from vacature_ingestion.official_page import (
    fetch_official_page_evidence, probe_discovery_official_ats_link,
    verified_source_account, verified_direct_page, exact_official_role_page, official_role_facts,
)
from vacature_ingestion.requirement_match import compare_requirements, compare_requirement_dimensions
from vacature_ingestion.final_review import (
    assessment_context, automated_ranking_blockers, validate_assessment,
)
# Called both as a package by tests and directly as an Actions CLI script.
if __package__:
    from .source_recovery import build_source_recovery_handoff
    from .source_coverage import build_source_coverage, complete_source_coverage
    from .source_health_handoff import source_health_handoff
    from .specialist_handoff import public_specialist_handoff
    from .exhaustive_source_scan import probe_unadapted_active_sources, scan_unadapted_public_job_links
else:
    from source_recovery import build_source_recovery_handoff
    from source_coverage import build_source_coverage, complete_source_coverage
    from source_health_handoff import source_health_handoff
    from specialist_handoff import public_specialist_handoff
    from exhaustive_source_scan import probe_unadapted_active_sources, scan_unadapted_public_job_links


REGISTER_ID = "1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0"
GOOGLE_MODES = {"check": 0, "page-1": 1, "page-3": 3, "page-10": 10}
SHEETS = {
    "Config": {"key", "value"},
    "Bronnen": {"source_id", "status", "source_type", "priority"},
    "Vacatures": {"vacancy_id", "status", "canonical_url", "official_url", "title", "employer"},
    "Applications": {"vacancy_id", "status", "application_url"},
    "Feedback": {"vacancy_id", "state", "applied"},
    "ApplicationEvents": {"vacancy_id", "event_type"},
    "CandidateEvidence": {"evidence_id", "claim", "active"},
    "JobSnapshots": {"vacancy_id", "canonical_url"},
}
# Source-specific rank is taken from the live Register, not duplicated here.
_ATS = {"ats"}
_FREE_DISCOVERY = {"discovery_api", "job_board", "discovery", "wordpress_discovery"}
_ROLE_TERMS = {
    "wordpress_ecosystem": ("wordpress", "woocommerce", "gutenberg", "elementor", "block editor"),
    "web_design_development": ("web designer", "web developer", "front-end", "frontend",
                               "ux/ui", "ui/ux", "web accessibility", "web design"),
    "ai_workflow_automation": ("workflow automation", "ai automation", "n8n",
                               "make.com", "zapier", "ai agent", "agentic workflow"),
}


class RegisterPreflightError(RuntimeError):
    """A missing or corrupt authoritative Register blocks the entire scan."""


class DiscoveryUnavailableError(RuntimeError):
    """Preserve safe source-attempt metadata while retaining a blocked run."""

    def __init__(self, report: dict[str, Any]):
        super().__init__("No permitted free discovery source succeeded")
        self.report = report


def parse_table(values: Any, required: set[str], name: str) -> list[dict[str, str]]:
    if not isinstance(values, list) or not values or not isinstance(values[0], list):
        raise RegisterPreflightError("Required Register tab is unavailable: " + name)
    header = [str(col).strip() for col in values[0]]
    if len(set(header)) != len(header) or not required.issubset(header):
        raise RegisterPreflightError("Required Register columns are missing: " + name)
    rows = []
    for value in values[1:]:
        if isinstance(value, list) and any(str(x).strip() for x in value):
            rows.append({key: str(value[i]).strip() if i < len(value) and value[i] is not None else ""
                         for i, key in enumerate(header)})
    return rows


def load_register(spreadsheet_id: str = REGISTER_ID, *,
                  include_candidate_evidence: bool = True) -> dict[str, list[dict[str, str]]]:
    """Use the ingestion package's existing read-only Google Sheets OAuth code."""
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        raise RegisterPreflightError("Missing read-only Register credentials")
    try:
        credentials = json.loads(raw)
        token = _service_account_token(credentials)
    except Exception:
        raise RegisterPreflightError("Cannot authenticate to the Vacature Register") from None
    # One read-only batchGet shares a single OAuth token, network roundtrip
    # and consistent response contract across all required Register tabs.
    # Public searches must exclude the private CandidateEvidence range at the
    # REQUEST level, not just omit it from the returned tables.
    requested = [
        name for name in SHEETS
        if include_candidate_evidence or name != "CandidateEvidence"
    ]
    query = urlencode([("ranges", name + "!A1:AH2000") for name in requested])
    url = ("https://sheets.googleapis.com/v4/spreadsheets/"
           + quote(spreadsheet_id, safe="") + "/values:batchGet?" + query)
    try:
        response = _request_json(url, token)
        ranges = response.get("valueRanges") if isinstance(response, dict) else None
        if not isinstance(ranges, list) or len(ranges) != len(requested):
            raise RegisterPreflightError("Required Register batch read is incomplete")
        tables: dict[str, list[dict[str, str]]] = {}
        for name, data in zip(requested, ranges):
            if not isinstance(data, dict):
                raise RegisterPreflightError("Required Register range is malformed: " + name)
            returned_name = str(data.get("range") or "").split("!", 1)[0].strip("'")
            if returned_name != name:
                raise RegisterPreflightError("Register batch ranges mismatch: " + name)
            tables[name] = parse_table(data.get("values"), SHEETS[name], name)
        if not include_candidate_evidence:
            tables["CandidateEvidence"] = []
    except RegisterPreflightError:
        raise
    except Exception:
        raise RegisterPreflightError("Cannot read required Register batch") from None
    if not tables["Bronnen"] or not tables["Config"]:
        raise RegisterPreflightError("Live Register has no source policy")
    return tables


def live_policy(tables: dict[str, list[dict[str, str]]]) -> tuple[dict[str, str], VacancyPolicy]:
    config = {row["key"]: row["value"] for row in tables["Config"] if row.get("key")}
    if config.get("cross_run_deduplication", "").casefold() != "true":
        raise RegisterPreflightError("Live cross-run deduplication is not enabled")
    try:
        policy = policy_from_config(config)
    except (TypeError, ValueError):
        raise RegisterPreflightError("Live vacancy policy is incomplete or invalid") from None
    return config, policy


def select_free_specs(raw: list[dict[str, Any]], tables: dict[str, list[dict[str, str]]],
                      config: dict[str, str], limit: int = 8, *,
                      excluded_instance_ids: set[str] | None = None,
                      exhaustive_wwr: bool = False) -> list[SourceSpec]:
    """Select the next active Register-approved public ATS/feed instances.

    An instance already attempted in this run must not consume another slot,
    including when its previous request failed. The caller owns the total cap.
    """
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("Free source limit must be between 1 and 20")
    excluded = excluded_instance_ids or set()
    active = active_source_rows_from_values([
        ["source_id", "status"],
        *[[row["source_id"], row["status"]] for row in tables["Bronnen"]],
    ])
    active_ids = {row["source_id"] for row in active}
    approved, _ = filter_source_specs(raw, active_ids)
    sources = {row["source_id"]: row for row in tables["Bronnen"] if row.get("status", "").lower() == "active"}
    order = [part.strip() for part in config.get("direct_discovery_order", "").split(",")]
    configured_sources = [part.strip() for part in config.get("high_source_order", "").split(",") if part.strip()]
    priorities = {"high": 0, "medium": 1, "low": 2}
    # The existing deploy source order is curated. Sorting by account name
    # discards that ordering and lets irrelevant employers displace priority
    # WordPress sources in a bounded free-only run.
    instance_order: dict[str, int] = {}
    for i, item in enumerate(raw):
        if isinstance(item, dict) and item.get("source_id") and item.get("account"):
            # Identity alone is sufficient: a malformed retired spec must not
            # be parsed after Register gating already excluded it. Duplicate
            # config entries also cannot move the first curated occurrence.
            instance_order.setdefault(f"{item['source_id']}:{item['account']}", i)
    unique: dict[str, dict[str, Any]] = {}
    for item in approved:
        if item.get("adapter") == "serpapi_google":
            continue
        if item.get("source_type") not in _ATS | _FREE_DISCOVERY:
            continue
        spec = SourceSpec.from_dict(item)
        if spec.instance_id in excluded:
            continue
        unique.setdefault(spec.instance_id, item)

    def rank(item: dict[str, Any]) -> tuple[int, int, int, int, str]:
        row = sources.get(item["source_id"], {})
        return (
            order.index(item["source_type"]) if item["source_type"] in order else 999,
            priorities.get(row.get("priority", ""), 3),
            configured_sources.index(item["source_id"])
            if item["source_id"] in configured_sources else len(configured_sources),
            instance_order.get(SourceSpec.from_dict(item).instance_id, len(raw)),
            item["source_id"] + ":" + item["account"],
        )

    ordered = sorted(unique.values(), key=rank)
    ats = [x for x in ordered if x["source_type"] in _ATS]
    feeds = [x for x in ordered if x["source_type"] in _FREE_DISCOVERY]
    if ats and feeds and limit >= 2:
        ats_limit = max(1, limit // 2)
        chosen = ats[:ats_limit] + feeds[:limit - ats_limit]
        if len(chosen) < limit:
            remainder = [x for x in ordered if x not in chosen]
            chosen.extend(remainder[:limit - len(chosen)])
    else:
        chosen = ordered[:limit]
    return [
        replace(SourceSpec.from_dict(x), max_jobs=min(int(x.get("max_jobs", 80)),
                400 if exhaustive_wwr and x.get("source_id") == "we-work-remotely"
                and x.get("adapter") == "weworkremotely" else 80),
                timeout_seconds=12.0, retries=1)
        for x in sorted(chosen, key=rank)
    ]


def plan_free_source_batches(raw: list[dict[str, Any]],
                             tables: dict[str, list[dict[str, str]]],
                             config: dict[str, str], *, max_sources: int,
                             batch_size: int = 8,
                             round_index: int = 0,
                             exhaustive: bool = False) -> list[list[SourceSpec]]:
    """Bound the whole run while making later approved employers reachable.

    Reuse the existing live source order and ATS/feed diversity in each batch;
    never synthesize new source tenants, queries, adapters or source policy.
    """
    if type(max_sources) is not int or not 1 <= max_sources <= 20:
        raise ValueError("Free source limit must be between 1 and 20")
    if type(batch_size) is not int or not 1 <= batch_size <= 8:
        raise ValueError("Free source batch size must be between 1 and 8")
    if type(round_index) is not int or round_index < 0:
        raise ValueError("Invalid source rotation round")
    if type(exhaustive) is not bool:
        raise ValueError("Invalid exhaustive mode")
    # Enumerate approved deploy specs only. Rotating the bounded window across
    # successive explicit rounds prevents tenants past slot 20 from starving.
    # It does NOT make inactive or unconfigured Register sources executable.
    pool: list[SourceSpec] = []
    selected: set[str] = set()
    while len(selected) < len(raw):
        batch = select_free_specs(
            raw, tables, config, limit=batch_size,
            excluded_instance_ids=selected,
            exhaustive_wwr=exhaustive,
        )
        if not batch:
            break
        pool.extend(batch)
        selected.update(spec.instance_id for spec in batch)
    if not pool:
        return []
    if exhaustive:
        # An explicit exhaustive search covers *all* active configured adapters,
        # preserving the proven bounded per-source timeout and pagination.
        window = pool
    else:
        offset = (round_index * max_sources) % len(pool)
        window = [pool[(offset + i) % len(pool)]
                  for i in range(min(max_sources, len(pool)))]
    return [window[i:i + batch_size]
            for i in range(0, len(window), batch_size)]


def _source_attempt_audit(result: SourceRunResult) -> dict[str, Any]:
    """Allowlisted health handoff; never copy provider errors or vacancy data."""
    return {
        "source_instance": result.source_instance,
        "registry_source_ids": list(result.registry_source_ids or []),
        "started_at": result.started_at,
        "success": result.success,
        "fetched": result.fetched,
        "normalized": result.normalized,
        "quarantine_count": result.quarantine_count,
        "complete_snapshot": result.complete_snapshot,
        "failure_category": result.failure_category,
    }


def run_free_discovery_batches(runner: IngestionRunner,
                               batches: list[list[SourceSpec]], *,
                               initial_observations: list[dict[str, Any]],
                               evaluate: Callable[[list[dict[str, Any]]], dict[str, Any]],
                               target_verified: int,
                               exhaustive: bool = False) -> dict[str, Any]:
    """Run only the planned free batches until verified output is sufficient.

    Evaluation uses the existing caller-owned verification and ranking engine.
    Review candidates never satisfy the stop condition. Source failures consume
    a slot and do not trigger a second request or any lifecycle mutation here.
    """
    if type(target_verified) is not int or target_verified < 1:
        raise ValueError("Verified output target must be a positive integer")
    planned = {spec.instance_id for batch in batches for spec in batch}
    if (len(planned) > (300 if exhaustive else 20)
            or any(len(batch) > 8 for batch in batches)):
        raise ValueError("Free source plan exceeds the bounded run budget")
    if any(spec.adapter == "serpapi_google" or spec.source_type not in _ATS | _FREE_DISCOVERY
           for batch in batches for spec in batch):
        raise ValueError("Free source plan contains a non-public discovery route")

    observations = list(initial_observations)
    attempted: set[str] = set()
    attempted_order: list[str] = []
    source_attempts: list[dict[str, Any]] = []
    successes = rounds = 0
    evaluation: dict[str, Any] | None = None
    stop_reason = "planned_sources_exhausted"
    for batch in batches:
        remaining = [spec for spec in batch if spec.instance_id not in attempted]
        if not remaining:
            continue
        rounds += 1
        unique_remaining = []
        for spec in remaining:
            # Also dedupe repeated instances within a malformed batch.
            if spec.instance_id in attempted:
                continue
            attempted.add(spec.instance_id)
            attempted_order.append(spec.instance_id)
            unique_remaining.append(spec)
        if (exhaustive and len(unique_remaining) > 1
                and callable(getattr(type(runner), "run_many_parallel", None))):
            # Only network fetches overlap. IngestionRunner persists every
            # result in original order on its owner SQLite thread.
            results = runner.run_many_parallel(unique_remaining, max_workers=3)
        else:
            results = [runner.run_source(spec) for spec in unique_remaining]
        for result in results:
            source_attempts.append(_source_attempt_audit(result))
            if result.success:
                successes += 1
                observations.extend(result.observations or [])
        # Exhaustive mode cannot stop early: defer expensive screening,
        # canonicalization and official-page checks until all batches finish.
        # The regular bounded mode keeps its existing early-stop semantics.
        if not exhaustive:
            evaluation = evaluate(list(observations))
            if len(evaluation.get("final_recommendations", [])) >= target_verified:
                stop_reason = "verified_target_reached"
                break
    if evaluation is None:
        evaluation = evaluate(list(observations))
    return {
        "observations": observations,
        "evaluation": evaluation,
        "fallback_sources_attempted": len(attempted),
        "fallback_sources_successful": successes,
        "fallback_batches_completed": rounds,
        "fallback_stop_reason": stop_reason,
        "attempted_source_instances": attempted_order,
        "source_attempts": source_attempts,
    }


def google_free_gate(spec: SourceSpec, pages: int) -> str:
    """Only the official free account endpoint is queried; it costs zero searches."""
    key = os.environ.get("SERPAPI_API_KEY", "").strip()
    if not key:
        return "not_configured"
    options = spec.options if isinstance(spec.options, dict) else {}
    raw_queries = options.get("queries", [])
    if not isinstance(raw_queries, list) or not raw_queries:
        return "invalid_query_config"
    budget = pages * len({q.strip() for q in raw_queries if isinstance(q, str)})
    if pages and (budget < 1 or budget > 50):
        return "invalid_request_budget"
    try:
        account = _get_json(_ACCOUNT_URL + "?" + urlencode({"api_key": key}), timeout=15)
    except Exception:
        return "account_unavailable"
    if not _is_safe_free_account(account, budget, 10 if pages else 0):
        return "not_verified_free_or_insufficient_quota"
    return "ready"


def _nonproduction_prefixes(config: dict[str, str]) -> tuple[str, ...]:
    if config.get("nonproduction_records_excluded_from_search_and_metrics", "").casefold() != "true":
        return ()
    return tuple(part.strip().casefold() for part in
                 config.get("nonproduction_vacancy_id_prefixes", "").split(",")
                 if part.strip())


def _is_nonproduction(row: dict[str, Any], prefixes: tuple[str, ...]) -> bool:
    return str(row.get("vacancy_id") or "").strip().casefold().startswith(prefixes)


def _history_url_keys(value: Any) -> set[str]:
    """Recognize exact ATS role aliases without treating a tenant as a job.

    Provider + tenant + job ID survives host migrations and application-route
    suffixes. This is identity evidence only, never current-role verification.
    """
    url = _safe_candidate_url(value)
    if not url:
        return set()
    keys: set[str] = set()
    resolved = resolve_ats_url(url)
    if resolved is not None and resolved["provider"] in {
        "ashby", "lever", "greenhouse", "workable", "personio", "smartrecruiters",
    }:
        provider, account = resolved["provider"], resolved["account"]
        parts = [unquote(part) for part in urlsplit(url).path.split("/") if part]
        if parts and parts[-1].casefold() in {"apply", "application"}:
            parts = parts[:-1]
        job_id = None
        if provider in {"ashby", "lever"} and len(parts) == 2:
            job_id = parts[1]
        elif provider == "greenhouse" and len(parts) == 3 and parts[1] == "jobs":
            job_id = parts[2]
        elif provider == "workable" and len(parts) == 3 and parts[1] == "j":
            job_id = parts[2]
        elif provider == "personio" and len(parts) == 2 and parts[0] == "job":
            job_id = parts[1]
        elif provider == "smartrecruiters" and len(parts) == 2:
            possible = parts[1].split("-", 1)[0]
            job_id = possible if possible.isdigit() else None
        if (not isinstance(job_id, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", job_id)
                or job_id.casefold() in {"jobs", "careers", "apply", "application", "search"}):
            # Unknown ATS route shapes may still be exact previously recorded
            # URLs (e.g. Greenhouse embed/job_app). Retain that exact identity
            # without inventing a provider job ID or accepting a tenant root.
            depth = len([part for part in urlsplit(url).path.split("/") if part])
            if is_role_specific_vacancy_url(url) and (depth >= 2 or provider == "personio"):
                return {"url:" + url}
            return set()
        keys.add(f"source:{provider}:{account.casefold()}:{job_id.casefold()}")
        keys.add("url:" + url)
    elif is_role_specific_vacancy_url(url):
        keys.add("url:" + url)
    return keys


def _scoped_source_key(row: dict[str, Any]) -> str | None:
    """Never equate job 123 at one ATS tenant with job 123 at another."""
    provider = str(row.get("source_id") or "").strip().casefold()
    job_id = str(row.get("source_job_id") or "").strip().casefold()
    if not provider or not job_id:
        return None
    instance = str(row.get("source_instance") or "").strip().casefold()
    account = ""
    if instance:
        owner, separator, account = instance.partition(":")
        if not separator or owner != provider or not account:
            return None
    if ":" in job_id:
        declared_account, _, job_id = job_id.partition(":")
        if account and declared_account != account:
            return None
        account = declared_account
    resolved = resolve_ats_url(str(row.get("canonical_url") or row.get("url") or ""))
    if resolved is not None and resolved["provider"] == provider:
        url_account = resolved["account"].casefold()
        if account and account != url_account:
            return None
        account = url_account
    if not account or not job_id:
        return None
    return f"source:{provider}:{account}:{job_id}"


def _scoped_observation_identity(row: dict[str, Any]) -> dict[str, Any]:
    """Prepare only the clustering identity; never mutate the source row."""
    item = dict(row)
    source_key = _scoped_source_key(item)
    if source_key is None:
        item.pop("source_job_id", None)
    else:
        prefix = "source:" + str(item["source_id"]).strip().casefold() + ":"
        item["source_job_id"] = source_key[len(prefix):]
    return item


def _history_identity_keys(row: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    for column in ("canonical_url", "official_url", "application_url", "apply_url", "url"):
        keys.update(_history_url_keys(row.get(column)))
    # Canonicalization preserves all URLs from the source cluster.
    if isinstance(row.get("source_urls"), list):
        for url in row["source_urls"]:
            keys.update(_history_url_keys(url))
    source_key = _scoped_source_key(row)
    if source_key:
        keys.add(source_key)
    vacancy_id = str(row.get("vacancy_id") or "").strip()
    if vacancy_id:
        keys.add("vacancy:" + vacancy_id)
    return keys


_FEEDBACK_SKIP_URL = re.compile(
    r"\b(?:Official\s+URL|Source)\s*:\s*(https?://\S+)",
    re.IGNORECASE,
)


def _explicitly_skipped_feedback_url_keys(row: dict[str, Any]) -> set[str]:
    """Exact user-rejected role links from Feedback, never whole employers.

    Orphan Feedback rows can have no Vacatures anchor. Only an explicitly
    marked skip and a role-specific URL preceded by a known label qualifies.
    Arbitrary prose or a careers landing page must not suppress other roles.
    """
    if str(row.get("state") or "").strip().casefold() != "not_interested":
        return set()
    keys: set[str] = set()
    for column in ("feedback_text", "notes"):
        value = row.get(column)
        if not isinstance(value, str):
            continue
        for match in _FEEDBACK_SKIP_URL.finditer(value):
            url = match.group(1).rstrip(".,;:!?)")
            slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].casefold()
            if slug in {"jobs", "careers", "job-openings", "positions",
                        "openings", "open-positions", "apply", "join-us"}:
                continue
            keys.update(_history_url_keys(url))
    return keys


def _previous_index(tables: dict[str, list[dict[str, str]]]) -> tuple[set[str], set[tuple[str, str]]]:
    """Join recorded history before indexing strong role identities.

    Feedback/events remain authoritative even when the Vacatures status lags.
    Unreviewed snapshots alone do not turn a discovered vacancy into history.
    """
    config = {row.get("key"): row.get("value", "") for row in tables["Config"]}
    statuses = {value.strip().casefold() for value in
                config.get("dedupe_previous_statuses", "").split(",") if value.strip()}
    if not statuses:
        raise RegisterPreflightError("Live dedupe status policy is missing")
    prefixes = _nonproduction_prefixes(config)
    event_types = {value.strip().casefold() for value in
                   config.get("application_event_types", "").split(",") if value.strip()}
    aliases = dict(value.strip().casefold().split("=", 1) for value in
                   config.get("application_legacy_status_aliases", "").split(",")
                   if "=" in value)

    def recorded_status(value: str) -> bool:
        normalized = value.strip().casefold()
        return normalized in statuses or aliases.get(normalized) in statuses

    def production(name: str) -> list[dict[str, str]]:
        return [row for row in tables.get(name, []) if not _is_nonproduction(row, prefixes)]

    prior_ids: set[str] = set()
    keys: set[str] = set()
    weak: set[tuple[str, str]] = set()
    history_rows = [row for row in production("Vacatures")
                    if recorded_status(row.get("status", ""))]
    # A prepared/drafted application was already reviewed; preserve the
    # existing suppression even if its Vacatures anchor is missing or stale.
    history_rows.extend(production("Applications"))
    for row in production("Feedback"):
        if (recorded_status(row.get("state", ""))
                or any(row.get(flag, "").strip().casefold() == "true"
                       and recorded_status(flag) for flag in ("applied", "interview", "offer"))):
            history_rows.append(row)
    for row in production("ApplicationEvents"):
        if (recorded_status(row.get("status_after", ""))
                or recorded_status(row.get("event_type", ""))
                or row.get("event_type", "").strip().casefold() in event_types):
            history_rows.append(row)
    prior_ids.update(row["vacancy_id"].strip() for row in history_rows
                     if row.get("vacancy_id", "").strip())
    history_rows.extend(row for row in production("Vacatures")
                        if row.get("vacancy_id", "").strip() in prior_ids)
    history_rows.extend(row for row in production("JobSnapshots")
                        if row.get("vacancy_id", "").strip() in prior_ids)
    for row in history_rows:
        keys.update(_history_identity_keys(row))
        keys.update(_explicitly_skipped_feedback_url_keys(row))
        title = row.get("title", "").strip().casefold()
        employer = row.get("employer", "").strip().casefold()
        if title and employer:
            weak.add((employer, title))
    return keys, weak


# A product name (e.g. "WordPress VIP") is not proof of a technical job.
# Exclude clear sales, recruiting and nontechnical management titles only.
_NON_TECH_BUSINESS_TITLE = re.compile(
    r"\b(?:account executive|sales development|business development|"
    r"director of professional services|customer success manager|"
    r"marketing manager|talent acquisition|recruiter|"
    r"finance manager)\b", re.I,
)


# Generic technical titles may need an ATS description to reveal the domain.
# "Account Manager", "Security Engineer" or "Talent Community" must not match
# simply because their employer's boilerplate mentions WordPress/n8n.
_GENERIC_TECH_TITLE_TERMS = (
    "software engineer", "software developer", "full stack", "full-stack",
    "fullstack", "frontend", "front end", "front-end",
    "web developer", "web designer", "cms developer", "plugin developer",
    "integration engineer", "integration developer",
    "automation engineer", "automation developer", "product engineer",
)
_ATS_DESCRIPTION_TERMS = {
    "wordpress_ecosystem": ("wordpress", "woocommerce", "gutenberg", "elementor", "block editor"),
    "web_design_development": ("web development", "web design", "frontend", "front-end",
                               "front end", "web accessibility", "ux/ui", "ui/ux"),
    "ai_workflow_automation": ("workflow automation", "ai automation", "ai agent",
                               "agentic workflow", "workflow orchestration",
                               "automation integration"),
}


# Current WordPress scope uses the same provisional evidence threshold for
# exact ATS and direct employer observations. A title can be generic; a brand
# mention or optional skill alone is not a material role signal.
_WP_DOMAIN = re.compile(
    r"\b(?:word\s?press|woocommerce|elementor|gutenberg|acf|advanced custom fields|block editor)\b", re.I)
_WP_TECH_TITLE = re.compile(
    r"\b(?:developers?|engineers?|programmers?|entwickler|ontwikkelaars?|"
    r"web\s*designers?|technical support|support (?:wizard|specialist)|"
    r"qa|quality assurance|(?:front[- ]?end|frontend|web|technical) (?:team )?lead)\b", re.I)
_WP_OPTIONAL = re.compile(
    r"\b(?:optional|nice[- ]to[- ]have|bonus(?:es)?|desirable|preferred|"
    r"(?:a|an|great|huge|additional) (?:plus|advantage|benefit)|"
    r"not required|not mandatory|will be a plus|would be a plus|"
    r"preference|pr[eé]|niet vereist)\b", re.I)
_WP_BOILERPLATE = re.compile(
    r"\b(?:customers? include|partners? include|clients? include|"
    r"people behind|makes and maintains|products are used by|ran wordpress|"
    r"acquisition by|installed on|our products include)\b", re.I)
_WP_MATERIAL = re.compile(
    r"\b(?:develop(?:ment|ing|ers?)?|build(?:ing)?|maintain(?:ing|ance)?|"
    r"customi[sz](?:e|ing|ation)|implement(?:ation|ing)?|design(?:ing)?|"
    r"troubleshoot(?:ing)?|test(?:ing|s)?|support(?:ing)?|"
    r"themes?|plugins?|blocks?|websites?|storefront|infrastructure|"
    r"platform|products?|core|api|integrations?|"
    r"experience|expertise|knowledge|proficien(?:t|cy)|skills?|stack)\b", re.I)


def _current_wordpress_review_hint(row: dict[str, Any]) -> bool:
    title = str(row.get("title") or "")
    if re.search(r"\bshopify\b", title, re.I):
        return False
    if _WP_DOMAIN.search(title):
        return True
    if row.get("source_type") not in {"ats", "employer_direct"} or not _WP_TECH_TITLE.search(title):
        return False
    description = str(row.get("description") or "")[:40000]
    # Preserve headings/bullets but reconnect common soft-wrapped prose.
    description = re.sub(r"(?<=[\w)])\r?\n(?=[a-z])", " ", description)
    optional_section = False
    # Work on bounded clauses and keep optional sections distinct. This is
    # only a candidate hint; the specialist still checks exact official facts.
    for clause in re.split(r"[\n;•●▪]+|(?<=[.!?])\s+|(?:^|\s)[-–]\s+", description):
        clause = " ".join(clause.split()).strip(" *#:")
        if re.match(r"^(?:requirements?|qualifications?|responsibilities|duties|"
                    r"required skills|what (?:we|you) (?:need|bring|do)|"
                    r"vereisten|functie-eisen|taken|verantwoordelijkheden)\b", clause, re.I):
            optional_section = False
        if re.match(r"^(?:nice[- ]to[- ]have|bonus(?:es)?(?: experience)?|"
                    r"preferred(?: skills| qualifications)?|desirable(?: skills| qualifications)?|optional|"
                    r"will be a plus|would be a plus)\b", clause, re.I):
            optional_section = True
        if (optional_section or _WP_OPTIONAL.search(clause)
                or _WP_BOILERPLATE.search(clause)):
            continue
        if _WP_DOMAIN.search(clause) and _WP_MATERIAL.search(clause):
            return True
    return False


def _role_hints(row: dict[str, Any], policy: VacancyPolicy) -> list[str]:
    """Strict review hints only: not eligibility or candidate fit evidence."""
    title = str(row.get("title") or "").casefold()
    if _NON_TECH_BUSINESS_TITLE.search(title):
        return []
    if policy.high_income_required:
        return ["wordpress_ecosystem"] if _current_wordpress_review_hint(row) else []
    matched = {name for name, tokens in _ROLE_TERMS.items()
               if name in policy.target_role_families
               and any(term in title for term in tokens)}
    if ("wordpress_ecosystem" in policy.target_role_families and
            re.search(r"\b(?:acf|advanced custom fields)\b", title)):
        matched.add("wordpress_ecosystem")
    # Incidental employer boilerplate must never qualify unrelated job titles.
    if row.get("source_type") == "ats" and any(
        term in title for term in _GENERIC_TECH_TITLE_TERMS
    ):
        body = str(row.get("description") or "").casefold()
        matched.update(name for name, tokens in _ATS_DESCRIPTION_TERMS.items()
                       if name in policy.target_role_families
                       and any(term in body for term in tokens))
    return sorted(matched)


def _review_sort_index(tables: dict[str, list[dict[str, str]]]
                       ) -> tuple[dict[str, int], dict[str | None, int]]:
    """Index source order and first active priority once per screening batch."""
    config = {r.get("key"): r.get("value", "") for r in tables["Config"]}
    order: dict[str, int] = {}
    for i, value in enumerate(config.get("direct_discovery_order", "").split(",")):
        order.setdefault(value.strip(), i)
    priorities: dict[str | None, int] = {}
    ranks = {"high": 0, "medium": 1, "low": 2}
    for source in tables["Bronnen"]:
        if source.get("status", "").casefold() == "active":
            priorities.setdefault(source.get("source_id"),
                                  ranks.get(source.get("priority", "").casefold(), 3))
    return order, priorities


def _review_sort_key(row: dict[str, Any], tables: dict[str, list[dict[str, str]]], *,
                     sort_index: tuple[dict[str, int], dict[str | None, int]] | None = None
                     ) -> tuple[int, int, str]:
    order, priorities = sort_index if sort_index is not None else _review_sort_index(tables)
    source_kind = ("google" if row.get("source_id") == "google-jobs"
                   else row.get("source_type"))
    return (order.get(source_kind, 999) if isinstance(source_kind, str) else 999,
            priorities.get(row.get("source_id"), 3),
            str(row.get("canonical_url") or row.get("url") or ""))


def _observed_age(row: dict[str, Any], today: date) -> int | None:
    """Only explicit employer/ATS publication fields are age evidence."""
    if row.get("source_type") != "ats":
        return None
    posted = row.get("published_at")
    if not isinstance(posted, str) or len(posted) < 10:
        return None
    try:
        return (today - date.fromisoformat(posted[:10])).days
    except ValueError:
        return None


def screen_review_candidates(observations: list[dict[str, Any]],
                             tables: dict[str, list[dict[str, str]]],
                             policy: VacancyPolicy, *, today: date,
                             limit: int = 60,
                             count_overflow: bool = False,
                             page_cache: dict[str, dict[str, Any]] | None = None,
                             ) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Suppress prior roles; hard-exclude only explicit mismatches; keep all unknowns unverified."""
    historical_keys, weak = _previous_index(tables)
    counted = {"unapproved_source": 0, "previously_registered": 0, "possible_prior_match": 0,
               "explicit_mismatch": 0, "unsafe_link": 0, "off_target": 0,
               "official_region_rejected": 0, "source_location_restricted": 0,
               "non_job_page": 0, "source_expired": 0, "awaiting_verification": 0,
               "nonproduction": 0, "review_limit_exceeded": 0}
    active_ids = {r.get("source_id", "") for r in tables["Bronnen"]
                  if r.get("status", "").casefold() == "active"}
    config = {row.get("key"): row.get("value", "") for row in tables["Config"]}
    prefixes = _nonproduction_prefixes(config)
    excluded_title_terms = [term.strip().casefold() for term in
                            config.get("vacancy_excluded_role_title_terms", "").split(",")
                            if term.strip()]
    excluded_title_pattern = (re.compile(r"(?<!\w)(?:" + "|".join(
        re.escape(term) for term in excluded_title_terms) + r")(?!\w)", re.I)
        if excluded_title_terms else None)
    approved: list[dict[str, Any]] = []
    identities_by_url: dict[str, set[str]] = {}
    for row in observations:
        if not isinstance(row, dict):
            continue
        # Gate before clustering: retired or test rows cannot contaminate an
        # active observation that happens to share its URL or provider ID.
        if _is_nonproduction(row, prefixes):
            counted["nonproduction"] += 1
            continue
        if row.get("source_id") not in active_ids:
            counted["unapproved_source"] += 1
            continue
        item = _scoped_observation_identity(row)
        keys = _history_identity_keys(item)
        for key in keys:
            if key.startswith("url:"):
                identities_by_url.setdefault(key, set()).update(keys)
        approved.append(item)
    output: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Respect live source-class priorities. A Google/board title never gets to
    # crowd out official ATS evidence merely because its request finished first.
    sort_index = _review_sort_index(tables)
    ordered = sorted(canonicalize_observations(approved),
                     key=lambda row: _review_sort_key(row, tables, sort_index=sort_index))
    for row in ordered:
        url = _safe_candidate_url(row.get("canonical_url") or row.get("url"))
        if not url or not is_role_specific_vacancy_url(url):
            counted["unsafe_link"] += 1
            continue
        keys = _history_identity_keys(row)
        for key in tuple(keys):
            if key.startswith("url:"):
                keys.update(identities_by_url.get(key, set()))
        if keys & seen:
            continue
        seen.update(keys)
        if keys & historical_keys:
            counted["previously_registered"] += 1
            continue
        # A dated, explicitly expired listing is unsuitable regardless of
        # discovery provider. Missing or malformed validThrough stays unknown.
        valid_through = row.get("valid_through")
        if isinstance(valid_through, str) and len(valid_through) >= 10:
            try:
                expired = date.fromisoformat(valid_through[:10]) < today
            except ValueError:
                expired = False
            if expired:
                counted["source_expired"] += 1
                continue
        employer = str(row.get("employer") or "").strip()
        title = str(row.get("title") or "").strip()
        if excluded_title_pattern and excluded_title_pattern.search(title):
            counted["off_target"] += 1
            continue
        listing_language = str(row.get("listing_language") or "").strip().lower()
        remote = row.get("remote")
        age = _observed_age(row, today)
        # Only explicit authoritative negative signals may exclude automatically.
        if ((row.get("source_type") == "ats" and remote is False)
                or (listing_language and listing_language not in policy.allowed_listing_languages)
                or (age is not None and (age < 0 or
                    (policy.max_posting_age_days > 0 and age > policy.max_posting_age_days)))):
            counted["explicit_mismatch"] += 1
            continue
        # Freelancers advertising their own availability are not employer roles.
        # Keep the rule anchored to that narrow, demonstrable scenario.
        if (urlsplit(url).hostname or "").casefold() == "community.n8n.io" and (
            "/t/available-" in urlsplit(url).path.casefold()
        ):
            counted["non_job_page"] += 1
            continue
        # All board/feed/Google providers are discovery only. A clear negative
        # location or exclusive foreign residency condition may withhold them
        # from the shortlist, but can NEVER verify NL eligibility or close a
        # vacancy. The exact same rule applies to each existing free source.
        # A provider may return a custom employer URL (e.g. Greenhouse
        # Pantheon). Unknown official ownership does not erase an explicit
        # US-only location, and a positive location hint still proves nothing.
        if discovery_region_conflict(
            row, include_ats=verified_source_account(row, active_ids=active_ids) is None,
        ) is not None:
            counted["source_location_restricted"] += 1
            continue
        if (employer.casefold(), title.casefold()) in weak and employer and title:
            counted["possible_prior_match"] += 1
            # A different URL may be the user's previously applied role.
            continue
        # Search-result landing URLs (such as an Indeed q-...-jobs page)
        # are not exact vacancy details. They cannot be ATS/apply candidates.
        page_host = (urlsplit(url).hostname or "").casefold()
        page_path = urlsplit(url).path.casefold()
        if ((page_host == "indeed.com" or page_host.endswith(".indeed.com"))
                and re.fullmatch(r"/q-[^/]+-jobs\.html", page_path)):
            counted["non_job_page"] += 1
            continue
        # Google can return topical articles that mention WordPress and jobs.
        # A clearly editorial top/best/list article is not a role, even when
        # keywords match. Preserve actual careers/job detail URLs.
        article_path = urlsplit(url).path.casefold()
        if (row.get("source_type") in {"discovery", "search"}
                and re.match(r"^(?:top|best|de beste|beste)\b", title.casefold())
                and re.search(r"/(?:blog|articles|guides|resources|e-commerce)/", article_path)
                and not re.search(r"/(?:jobs?|careers?|vacatur(?:e|es))/", article_path)):
            counted["non_job_page"] += 1
            continue
        direct_page = (page_cache or {}).get(url)
        if not (policy.high_income_required and verified_direct_page(
                row, direct_page, source_rows=tables["Bronnen"], today=today)):
            direct_page = None
        hints = _role_hints(
            {**row, "description": direct_page["direct_requirement_text"]} if direct_page else row,
            policy,
        )
        if not hints:
            counted["off_target"] += 1
            continue
        # Source-backed verification checks use live official ATS observations,
        # never an aggregator's snippet or a guessed application language.
        preliminary = {
            "title": title[:400], "employer": employer[:250] or None,
            "role_family_hints": hints,
        }
        verified_signals, _rankable = assess_official_observation(
            row, candidate=preliminary, active_ids=active_ids,
            evidence=tables["CandidateEvidence"], policy=policy, today=today,
        )
        if direct_page:
            info = official_role_facts(direct_page)
            verified_signals.update(
                official_role="confirmed_current_public_direct",
                role_open="present_on_linked_employer_page",
                remote="confirmed" if info.get("remote_signal") is True else "unknown",
                netherlands=geography_signal(", ".join(info.get("applicant_locations") or [])),
            )
        if (verified_signals["official_role"] in {"confirmed_current_public_ats",
                                                "confirmed_current_public_direct"}
                and (verified_signals["netherlands"] == "restricted"
                     or verified_signals["remote"] == "not_remote"
                     or verified_signals["original_publication"] == "too_old")):
            counted["official_region_rejected"] += 1
            continue
        if len(output) >= limit:
            counted["review_limit_exceeded"] += 1
            if not count_overflow:
                break
            continue
        # Only verified ATS-provider records can be compared with private,
        # active CandidateEvidence. The report contains counts, not claims.
        requirement_review = (
            compare_requirements(row, tables["CandidateEvidence"], direct_page=direct_page)
            if verified_signals["official_role"] in {"confirmed_current_public_ats", "confirmed_current_public_direct"}
            else {
                "status": "requirements_unverified",
                "explicit_technical_requirements": 0,
                "requirements_with_candidate_evidence": 0,
                "requirements_without_candidate_evidence": 0,
                "ambiguous_or_unparsed_requirements": 0,
                "final_score_authorized": False,
            }
        )
        requirement_dimensions = (
            compare_requirement_dimensions(row, tables["CandidateEvidence"], direct_page=direct_page)
            if verified_signals["official_role"] in {"confirmed_current_public_ats", "confirmed_current_public_direct"}
            else {"status": "requirements_unverified", "final_score_authorized": False}
        )
        # Third-party timestamps are discovery hints, NOT employer original
        # publication proof. Old source dates warn without auto-closing a role.
        review_alerts: list[str] = []
        if row.get("source_type") != "ats":
            observed_date = row.get("published_at")
            if isinstance(observed_date, str) and len(observed_date) >= 10:
                try:
                    days = (today - date.fromisoformat(observed_date[:10])).days
                except ValueError:
                    days = None
                if (days is not None and days >= 0
                        and policy.max_posting_age_days > 0
                        and days > policy.max_posting_age_days):
                    review_alerts.append("discovery_date_older_than_policy")
        # Private CandidateEvidence claims never leave this process.
        output.append({
            "title": title[:400], "employer": employer[:250] or None,
            "official_role_candidate_url": url,
            "source_types": row.get("source_types") or [row.get("source_type")],
            "role_family_hints": hints,
            "europe_discovery_scope": europe_work_scope(row.get("location")),
            "official_checks": verified_signals,
            "technical_requirement_review": requirement_review,
            "requirement_dimensions": requirement_dimensions,
            "review_alerts": review_alerts,
            "status": "unverified_review_only",
            "still_to_verify": [
                "official_employer_and_exact_open_role", "original_publication_date",
                "fully_remote_and_allowed_from_netherlands", "work_and_application_language",
                "candidate_evidence_fit_and_score", "application_route",
            ],
        })
        counted["awaiting_verification"] += 1
    # Higher-confidence official ATS roles first within the review queue.
    # This is review order, NOT final candidate-fit or salary ranking.
    output.sort(key=lambda x: (
        0 if x["official_checks"]["official_role"] == "confirmed_current_public_ats" else 1,
        0 if x["official_checks"]["netherlands"] == "allowed" else 1,
        0 if x["official_checks"]["remote"] == "confirmed" else 1,
        x["official_role_candidate_url"],
    ))
    return output, counted


def _official_page_exclusion(page: dict[str, Any], policy: VacancyPolicy,
                             today: date) -> str | None:
    """Only definitive first-party closure/expiry/old-original proof can drop a role."""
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
        if age >= 0 and policy.max_posting_age_days > 0 and age > policy.max_posting_age_days:
            return "official_original_post_too_old"
    return None


def _missing_ranking_evidence(candidate: dict[str, Any],
                              page: dict[str, Any], policy: VacancyPolicy,
                              today: date) -> list[str]:
    """Compatibility wrapper for the single mandatory ranking gate contract."""
    return automated_ranking_blockers(candidate, page, policy, today)


def _bounded_exhaustive_config(config: dict[str, str], key: str,
                               default: int, maximum: int) -> int:
    """Read live bounded review limits; malformed values fail closed."""
    raw = config.get(key)
    if raw is None or raw == "":
        return default
    if not isinstance(raw, str) or not re.fullmatch(r"[1-9][0-9]{0,3}", raw):
        raise RegisterPreflightError("Invalid exhaustive review limit: " + key)
    parsed = int(raw)
    if parsed > maximum:
        raise RegisterPreflightError("Exhaustive review limit exceeds safe cap: " + key)
    return parsed


def evaluate_observations(observations: list[dict[str, Any]],
                          tables: dict[str, list[dict[str, str]]],
                          config: dict[str, str], policy: VacancyPolicy, *, today: date,
                          assessments: dict[str, dict[str, Any]],
                          page_cache: dict[str, dict[str, Any]],
                          probe_cache: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Verify every eligible candidate up to live bounded on-demand budgets."""
    if probe_cache is None:
        probe_cache = {}
    exhaustive = config.get("vacancy_search_mode") == "exhaustive_all_active_sources"
    default_review = max(20, min(100, policy.max_output_roles * 12))
    review_budget = (_bounded_exhaustive_config(
        config, "vacancy_exhaustive_review_candidate_budget", default_review, 500,
    ) if exhaustive else default_review)
    page_budget = (_bounded_exhaustive_config(
        config, "vacancy_exhaustive_official_page_budget", 10, 100,
    ) if exhaustive else 10)
    all_results = exhaustive and config.get(
        "vacancy_exhaustive_return_all_verified", "FALSE").strip().upper() == "TRUE"
    candidates, counts = screen_review_candidates(
        observations, tables, policy, today=today,
        limit=review_budget, count_overflow=exhaustive, page_cache=page_cache,
    )
    active_ids = {r["source_id"] for r in tables["Bronnen"]
                  if r.get("status", "").casefold() == "active"}
    # Use the same canonical identity as screening. Tracking parameters or
    # trailing slashes must not disconnect a genuine role from its evidence.
    prefixes = _nonproduction_prefixes(config)
    scoped_originals = [
        {**_scoped_observation_identity(row), "_source_job_id_before_clustering": row.get("source_job_id")}
        for row in observations if isinstance(row, dict)
        and not _is_nonproduction(row, prefixes)
        and (verified_source_account(row, active_ids=active_ids) is not None
             or (policy.high_income_required and verified_direct_page(
                 row, page_cache.get(_safe_candidate_url(row.get("canonical_url") or row.get("url"))),
                 source_rows=tables["Bronnen"], today=today)))
    ]
    # Only active, nonproduction observations may supply an ATS URL to the
    # independent discovery probe. Never give third-party rows ATS authority.
    discovery_originals: dict[str, dict[str, Any]] = {}
    for row in observations:
        if (not isinstance(row, dict)
                or row.get("source_id") not in active_ids
                or _is_nonproduction(row, prefixes)):
            continue
        candidate_url = _safe_candidate_url(row.get("canonical_url") or row.get("url"))
        if candidate_url and (
            candidate_url not in discovery_originals
            or (resolve_ats_url(row.get("apply_url")) is not None
                and resolve_ats_url(discovery_originals[candidate_url].get("apply_url")) is None)
        ):
            discovery_originals[candidate_url] = row

    originals: dict[str, dict[str, Any]] = {}
    for original in canonicalize_observations(scoped_originals):
        # Scope IDs for clustering, then retain the selected source's actual
        # field value in its evidence digest. This preserves private handoff
        # compatibility with a legacy observation using an unprefixed job ID.
        original["source_job_id"] = original.pop("_source_job_id_before_clustering")
        originals[original["canonical_url"]] = original
    exclusions = {"official_job_route_closed": 0, "official_job_expired": 0,
                  "official_original_post_too_old": 0,
                  "verified_mandatory_requirement_mismatch": 0,
                  "verified_salary_below_minimum": 0,
                  "verified_below_live_thresholds": 0}
    # Exhaustive review may inspect up to 100 independent official ATS pages.
    # Fetch a bounded set concurrently, but preserve candidate order, unique
    # URL caching and all subsequent employer/date/NL/assessment gates.
    # In the default (non-exhaustive) mode the original sequential flow stays.
    if exhaustive and page_budget > 1:
        queued: list[tuple[str, dict[str, Any]]] = []
        planned = set(page_cache)
        for candidate in candidates:
            url = candidate["official_role_candidate_url"]
            original = originals.get(url)
            if (url in planned or original is None or
                    candidate["official_checks"]["official_role"] != "confirmed_current_public_ats"):
                continue
            if len(planned) >= page_budget:
                break
            planned.add(url)
            queued.append((url, original))
        if len(queued) > 1:
            def fetch_one(item: tuple[str, dict[str, Any]]) -> dict[str, Any]:
                return fetch_official_page_evidence(
                    item[1], active_ids=active_ids, today=today,
                )
            with ThreadPoolExecutor(max_workers=min(3, len(queued))) as pool:
                for (url, _), page in zip(queued, pool.map(fetch_one, queued)):
                    page_cache[url] = page
    pending: list[dict[str, Any]] = []
    verified: list[dict[str, Any]] = []
    for candidate in candidates:
        url = candidate["official_role_candidate_url"]
        original = originals.get(url)
        if (original is None or candidate["official_checks"]["official_role"]
                not in {"confirmed_current_public_ats", "confirmed_current_public_direct"}):
            # A Google/board hit is NOT official evidence. Nevertheless, if it
            # provides an exact approved ATS role/apply link, check that link
            # automatically with bounded first-party GET requests. Report
            # evidence separately; only verified source observations enter
            # the guarded ranking/assessment pipeline.
            if url not in probe_cache:
                if len(page_cache) + sum(
                    bool(probe.get("attempted")) for probe in probe_cache.values()
                ) >= page_budget:
                    probe_cache[url] = {
                        "status": "official_page_budget_reached",
                        "attempted": False, "official_role_url": None,
                    }
                else:
                    probe_cache[url] = probe_discovery_official_ats_link(
                        discovery_originals.get(url, {}),
                        active_ids=active_ids, today=today,
                    )
            probe = probe_cache[url]
            candidate["automatic_official_probe"] = probe
            locations = probe.get("applicant_locations")
            first_party_location = (
                ", ".join(locations) if probe.get("first_party_role_match")
                and isinstance(locations, list)
                and all(isinstance(x, str) for x in locations) else ""
            )
            candidate["europe_official_scope"] = europe_work_scope(first_party_location)
            candidate["netherlands_official_scope"] = geography_signal(first_party_location)
            if probe.get("first_party_role_match"):
                candidate["still_to_verify"].append(
                    "independent_employer_identity_and_specialist_assessment"
                )
            pending.append(candidate)
            continue
        if url not in page_cache:
            if len(page_cache) >= page_budget:
                candidate["still_to_verify"].append("official_page_check_budget_reached")
                pending.append(candidate)
                continue
            page_cache[url] = fetch_official_page_evidence(
                original, active_ids=active_ids, today=today,
            )
        page = page_cache[url]
        candidate["official_page_status"] = page["status"]
        candidate["official_job_http_status"] = page.get("job_http_status")
        candidate["official_apply_http_status"] = page.get("apply_http_status")
        candidate["official_role_url"] = url
        candidate["official_apply_url"] = (
            (original.get("apply_url") or url)
            if page.get("apply_http_status") == 200
            and page.get("application_form_detected") is True else None
        )
        locations = official_role_facts(page).get("applicant_locations")
        first_party_location = (
            ", ".join(locations) if isinstance(locations, list)
            and all(isinstance(x, str) for x in locations) else ""
        )
        candidate["europe_official_scope"] = europe_work_scope(first_party_location)
        candidate["netherlands_official_scope"] = geography_signal(first_party_location)
        candidate["official_page_language"] = page["page_language"]
        candidate["application_language"] = page["application_language"]
        candidate["application_page_language"] = page.get("application_page_language")
        candidate["application_form_detected"] = page.get("application_form_detected") is True
        structured = page.get("structured")
        if structured is not None:
            candidate["official_structured_date"] = structured.get("date_posted")
            candidate["official_structured_remote"] = structured.get("remote_signal")
            candidate["official_applicant_locations"] = structured.get("applicant_locations")
        elif exact_official_role_page(page):
            visible = official_role_facts(page)
            candidate["official_visible_original_date"] = visible.get("date_posted")
            candidate["official_visible_remote"] = visible.get("remote_signal")
            candidate["official_applicant_locations"] = visible.get("applicant_locations")
        reason = _official_page_exclusion(page, policy, today)
        if reason is not None:
            exclusions[reason] += 1
            continue
        missing = _missing_ranking_evidence(candidate, page, policy, today)
        candidate["assessment_context"] = assessment_context(
            original, page, config, tables["CandidateEvidence"],
        )
        decision = validate_assessment(
            original, candidate, page, assessments.get(url), config=config,
            evidence=tables["CandidateEvidence"], policy=policy, today=today,
            missing=missing, active_ids=active_ids, source_rows=tables["Bronnen"],
        )
        if decision["status"] == "verified":
            verified.append(decision["engine_input"])
        elif decision["status"] == "ineligible":
            if "verified_salary_below_minimum" in decision.get("reasons", []):
                exclusions["verified_salary_below_minimum"] += 1
            else:
                exclusions["verified_mandatory_requirement_mismatch"] += 1
        else:
            candidate["still_to_verify"] = decision["missing"]
            pending.append(candidate)
    # Existing anchors, weights, threshold boundaries and sorting stay intact.
    rank_policy = (replace(policy, max_output_roles=max(1, len(verified)))
                   if all_results else policy)
    final = rank_fully_verified(verified, policy=rank_policy, today=today)
    exclusions["verified_below_live_thresholds"] = sum(
        not rank_fully_verified([item], policy=policy, today=today) for item in verified
    )
    for item in final:
        item["score_breakdown"] = {
            key: item[key] for key in ("core_fit", "evidence_fit", "workstyle_fit")
        }
        item["score_breakdown"]["recency"] = item["score"] - sum(item["score_breakdown"].values())
    return {
        "raw_observations": len(observations), "review_count": len(pending),
        # A board-only GET is useful discovery evidence, not an official
        # ATS page read. Count the two separately. The shared budget caps
        # distinct reviewed candidates, each with at most one board and one
        # official ATS detail page (plus a same-role apply route).
        "official_pages_checked": len(page_cache) + sum(
            probe.get("job_http_status") is not None
            for probe in probe_cache.values()
        ),
        "discovery_ats_probes": sum(
            probe.get("job_http_status") is not None
            for probe in probe_cache.values()
        ),
        "board_pages_checked": sum(
            probe.get("board_page_checked") is True
            for probe in probe_cache.values()
        ),
        "board_api_checks": sum(
            probe.get("board_api_checked") is True
            for probe in probe_cache.values()
        ),
        "official_page_budget": page_budget,
        "review_candidate_budget": review_budget,
        "review_candidates_over_budget": counts["review_limit_exceeded"],
        "all_verified_results_requested": all_results,
        "verified_results_ranked": len(final),
        "preflight_counts": counts,
        "official_exclusion_counts": exclusions, "review_candidates": pending,
        "final_recommendations": final,
        "reason_no_final_recommendations": (
            None if final else "No new vacancy has complete current employer and candidate evidence above the live thresholds."
        ),
    }


def run_once(tables: dict[str, list[dict[str, str]]], root: Path, mode: str,
             *, today: date | None = None, max_free_sources: int = 20,
             verified_assessments: list[dict[str, Any]] | None = None,
             discovery_round: int | None = None,
             google_queries_per_run: int = 8,
             private_candidate_evidence_available: bool = True) -> dict[str, Any]:
    if mode not in GOOGLE_MODES:
        raise ValueError("Unsupported safe search mode")
    today = today or datetime.now(ZoneInfo("Europe/Amsterdam")).date()
    if not private_candidate_evidence_available and (
            verified_assessments or tables.get("CandidateEvidence")):
        raise ValueError("Public discovery cannot accept private candidate evidence")
    config, policy = live_policy(tables)
    exhaustive = config.get("vacancy_search_mode") == "exhaustive_all_active_sources"
    if (exhaustive and config.get("vacancy_search_stop_when_target_verified", "").casefold()
            != "false"):
        raise RegisterPreflightError("Exhaustive mode requires stop_when_target_verified=false")
    if exhaustive:
        _bounded_exhaustive_config(
            config, "vacancy_exhaustive_review_candidate_budget",
            max(20, min(100, policy.max_output_roles * 12)), 500,
        )
        _bounded_exhaustive_config(
            config, "vacancy_exhaustive_official_page_budget", 10, 100,
        )
        if config.get("vacancy_exhaustive_return_all_verified", "FALSE").upper() not in {
            "TRUE", "FALSE",
        }:
            raise RegisterPreflightError("Invalid exhaustive result mode")
    active_ids = {row["source_id"] for row in active_source_rows_from_values([
        ["source_id", "status"],
        *[[row["source_id"], row["status"]] for row in tables["Bronnen"]],
    ])}
    # This argument comes only from the owning specialist's explicit private
    # file; never copy an assessment from a feed, web page or observation.
    review_inputs = verified_assessments if verified_assessments is not None else []
    if not isinstance(review_inputs, list) or len(review_inputs) > 100:
        raise ValueError("Invalid specialist assessment collection")
    assessments: dict[str, dict[str, Any]] = {}
    for review in review_inputs:
        if (not isinstance(review, dict) or not isinstance(review.get("canonical_url"), str)
                or review["canonical_url"] in assessments):
            raise ValueError("Invalid or duplicate specialist assessment")
        assessments[review["canonical_url"]] = review
    if {sid.casefold() for sid in active_ids} & {"google-jobs", "google", "serpapi", "serpapi_google", "searxng"}:
        raise RegisterPreflightError("Retired search source is still active; reconcile Register or use current controller route")
    deploy_list = json.loads((root / "ingestion/source-specs.deploy.json").read_text(encoding="utf-8"))
    round_index = today.toordinal() if discovery_round is None else discovery_round
    batches = plan_free_source_batches(
        deploy_list, tables, config, max_sources=max_free_sources,
        round_index=round_index,
        exhaustive=exhaustive,
    )
    # Retain legacy mode/argument names only for callers and report compatibility.
    # No account lookup, optional manifest read, or Google query planning is needed.
    coverage_plan = build_source_coverage(
        tables["Bronnen"], deploy_list, config, [],
        round_index=round_index, max_google_queries=1, pages=0,
    )
    google_status = "retired_by_user"
    if mode == "check":
        return {
            "mode": mode, "google": google_status,
            "fallback_sources_available": sum(len(b) for b in batches),
            "exhaustive_requested": exhaustive,
            "search_requests": 0, "read_only": True, "source_attempts": [],
            "coverage": complete_source_coverage(
                coverage_plan, google_status=google_status,
                source_attempts=[], mode=mode,
            ),
            # A check has no source attempts. Unknown health remains neutral.
            "source_health": source_health_handoff(
                tables["Bronnen"], coverage_plan, []),
            "specialist_handoff": public_specialist_handoff(
                [], private_evidence_available=private_candidate_evidence_available,
            ),
        }
    page_cache: dict[str, dict[str, Any]] = {}
    probe_cache: dict[str, dict[str, Any]] = {}
    landing_attempts: list[dict[str, Any]] = []
    landing_observations: list[dict[str, Any]] = []
    def evaluate(items):
        return evaluate_observations(
            items, tables, config, policy, today=today,
            assessments=assessments, page_cache=page_cache,
            probe_cache=probe_cache,
        )
    with tempfile.TemporaryDirectory() as temp:
        runner = IngestionRunner(Path(temp) / "observations.sqlite3")
        try:
            if exhaustive:
                # Run the bounded public-link pass BEFORE evaluating candidates,
                # avoiding a second expensive specialist screening invocation.
                covered_ids: set[str] = set()
                for batch in batches:
                    for spec in batch:
                        covered_ids.add(spec.source_id)
                        extra = spec.options.get("registry_source_id")
                        if isinstance(extra, str):
                            covered_ids.add(extra)
                        elif isinstance(extra, list):
                            covered_ids.update(str(value) for value in extra)
                landing_attempts, landing_observations = scan_unadapted_public_job_links(
                    tables["Bronnen"], covered_ids,
                )
            loop = run_free_discovery_batches(
                runner, batches,
                initial_observations=landing_observations,
                evaluate=evaluate, target_verified=policy.max_output_roles,
                exhaustive=exhaustive,
            )
        finally:
            runner.close()
    adapter_attempts = loop["source_attempts"]
    all_attempts = adapter_attempts + landing_attempts
    attempted_ids = {
        source_id
        for attempt in all_attempts
        for source_id in attempt.get("registry_source_ids", [])
    }
    source_visit_summary = {
        "registered_active": len(active_ids),
        "attempted_source_ids": len(active_ids & attempted_ids),
        "not_attempted_source_ids": sorted(active_ids - attempted_ids),
        "landing_only_attempts": len(landing_attempts),
        "landing_only_successes": sum(bool(row["success"]) for row in landing_attempts),
        "public_job_links_discovered_unverified": len(landing_observations),
        "all_active_sources_attempted": active_ids.issubset(attempted_ids),
        "listing_verified_by_landing_probes": False,
    }
    if not private_candidate_evidence_available:
        # An explicitly requested public-mode run may show links, but must never
        # export private-evidence digests or claim a final candidate fit.
        if loop["evaluation"].get("final_recommendations"):
            raise ValueError("Public discovery cannot publish candidate scores")
        for item in loop["evaluation"].get("review_candidates", []):
            if isinstance(item, dict):
                item.pop("assessment_context", None)
    audit_report = {
        "mode": mode, "read_only": True, "google": google_status,
        "google_observations": 0,
        **{k: loop[k] for k in ("fallback_sources_attempted", "fallback_sources_successful",
                               "fallback_batches_completed", "fallback_stop_reason")},
        "exhaustive_requested": exhaustive,
        "source_visit_summary": source_visit_summary,
        "source_attempts": all_attempts,
        "coverage": complete_source_coverage(
            coverage_plan, google_status=google_status,
            source_attempts=all_attempts,
            mode=mode,
        ),
    }
    if policy.high_income_required:
        from vacature_engine.current_search_policy import external_browser_handoff
        audit_report["external_browser_handoff"] = external_browser_handoff(
            loop["evaluation"].get("final_recommendations", []), policy.max_output_roles,
            all_active_attempted=source_visit_summary["all_active_sources_attempted"],
        )
    # This queue is a proposed next step, not evidence of source completion.
    audit_report["source_recovery"] = build_source_recovery_handoff(
        tables["Bronnen"], audit_report["coverage"], all_attempts,
    )
    # Audit-only proposals are generated from actual, timestamped attempts.
    # The technical caller holds read-only Register credentials and never writes these
    # back into Google Sheets or fills missing historical health timestamps.
    audit_report["source_health"] = source_health_handoff(
        tables["Bronnen"], audit_report["coverage"], adapter_attempts,
    )
    # Public digest-bound review candidates, NOT private specialist assessments.
    # The existing validate_assessment gate remains the sole score authority.
    audit_report["specialist_handoff"] = public_specialist_handoff(
        loop["evaluation"].get("review_candidates", []),
        private_evidence_available=private_candidate_evidence_available,
    )
    if not loop["fallback_sources_successful"] and not landing_observations:
        raise DiscoveryUnavailableError({
            **audit_report, "status": "blocked",
            "blocked_reason": "discovery_sources_unavailable",
        })
    return {
        **loop["evaluation"],
        **audit_report,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="On-demand read-only free ATS/feeds review; retired search routes disabled")
    parser.add_argument("--mode", choices=sorted(GOOGLE_MODES), default="check")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--max-free-sources", type=int, default=20)
    parser.add_argument("--google-queries-per-run", type=int, default=8,
                        help=argparse.SUPPRESS)
    parser.add_argument("--discovery-round", default="auto",
                        help="Nonnegative rotating window number; auto rotates by Amsterdam date")
    parser.add_argument("--verified-assessments", type=Path,
                        help="Private vacature-search evidence handoff; never feed-provided JSON")
    parser.add_argument("--public-discovery-only", action="store_true",
                        help="Public mode: do not fetch or score private CandidateEvidence")
    args = parser.parse_args()
    if args.max_free_sources not in range(1, 21):
        parser.error("--max-free-sources must be between 1 and 20")
    if args.google_queries_per_run not in range(1, 21):
        parser.error("--google-queries-per-run must be between 1 and 20")
    try:
        discovery_round = (None if args.discovery_round == "auto"
                           else int(args.discovery_round))
    except ValueError:
        parser.error("--discovery-round must be auto or a nonnegative integer")
    if discovery_round is not None and discovery_round < 0:
        parser.error("--discovery-round must be nonnegative")
    if args.public_discovery_only and args.verified_assessments is not None:
        parser.error("Public discovery mode cannot accept a private specialist assessment")
    try:
        tables = load_register(
            include_candidate_evidence=not args.public_discovery_only,
        )
        assessments = None
        if args.verified_assessments is not None:
            if args.verified_assessments.stat().st_size > 2_000_000:
                raise ValueError("Specialist assessment file exceeds size limit")
            assessments = json.loads(args.verified_assessments.read_text(encoding="utf-8"))
        report = run_once(
            tables, args.root, args.mode, max_free_sources=args.max_free_sources,
            verified_assessments=assessments, discovery_round=discovery_round,
            google_queries_per_run=args.google_queries_per_run,
            private_candidate_evidence_available=not args.public_discovery_only,
        )
    except DiscoveryUnavailableError as exc:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(exc.report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("BLOCKED: discovery sources unavailable or unsafe")
        return 2
    except (RegisterPreflightError, ValueError) as exc:
        # No private data, credentials or Register row contents go into logs.
        print("BLOCKED:", type(exc).__name__)
        return 2
    except Exception:
        print("BLOCKED: discovery sources unavailable or unsafe")
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    # Keep the full public source ledger in the artifact, not the runner logs.
    safe_log = {key: value for key, value in report.items()
                if key not in {"review_candidates", "preflight_counts",
                               "coverage", "source_attempts"}}
    coverage = report.get("coverage") or {}
    safe_log["coverage_summary"] = coverage.get("summary", {})
    safe_log["coverage_execution_counts"] = coverage.get("execution_counts", {})
    safe_log["google_planned_query_count"] = coverage.get("google_query_count", 0)
    safe_log["discovery_round"] = coverage.get("round_index")
    print(json.dumps(safe_log, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
