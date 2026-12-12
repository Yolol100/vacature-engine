"""Current registered-first vacancy discovery and private external review queue.

This is a project-owned, on-demand helper, not a scheduler or a search provider.
Only the trusted controller may attest source access, prior application history
and verified results. A search hit or structured page is never a final match.
"""
from __future__ import annotations

import argparse
import copy
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from vacature_engine.observations import is_role_specific_vacancy_url, normalize_canonical_url
from .official_page import extract_ats_page_signals
from .provider_chain import _public_url
from vacature_engine.current_search_policy import current_scope
from .source_batch import (
    PublicReader, StopScan, atomic_json, digest, job_key, now, report as build_report,
    routes_for, run_batch, textval,
)

QUERY_ROUNDS = (
    ("WordPress developer PHP custom themes plugins",
     "WooCommerce developer integrations ecommerce",
     "WordPress web designer Elementor Figma",
     "Gutenberg ACF WordPress engineer"),
    ("WordPress developer Canada United States worldwide",
     "WordPress developer Europe Netherlands EU remote",
     "WooCommerce WordPress Australia New Zealand international remote",
     "WordPress engineer Japan Singapore South Korea international remote"),
    ("WordPress developer remote agency careers",
     "WordPress developer PHP JavaScript CMS remote careers",
     "WooCommerce developer remote contract freelance jobs",
     "Elementor Gutenberg ACF WordPress remote careers"),
    ("WordPress developer international employer careers new role",
     "WordPress engineer remote high-income employer careers",
     "WordPress web developer worldwide remote full time or part time",
     "WordPress WooCommerce developer remote from Netherlands"),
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


def registered_plan(rows, specs, config):
    """Trusted controller: call only after a fresh authorized Register read.

    This is not an alternate account authorization mechanism. Only public
    source fields and the minimum search config enter the pinned plan.
    """
    if not isinstance(config, dict) or not current_scope(config):
        raise ValueError("Current high-income Config required")
    target = _config_integer(config, "vacancy_external_browser_fallback_min_verified")
    age = _config_integer(config, "max_posting_age_days")
    max_output = _config_integer(config, "max_output_roles")
    try:
        exact_salary = Decimal(str(config["min_monthly_salary_eur"]))
        salary = float(exact_salary)
    except (KeyError, InvalidOperation, ValueError, OverflowError) as exc:
        raise ValueError("Invalid minimum salary Config") from exc
    if (not 5 <= target <= 50 or max_output < target
            or not 1 <= age <= 14 or not math.isfinite(salary) or exact_salary < 3000
            or config.get("vacancy_search_mode") != "exhaustive_all_active_sources"
            or config.get("vacancy_search_stop_when_target_verified") != "FALSE"
            or config.get("target_role_families") != "wordpress_ecosystem"):
        raise ValueError("Current hard policy cannot be weakened")
    keys = ("policy_version", "max_posting_age_days", "min_monthly_salary_eur",
            "target_role_families", "allowed_listing_languages", "vacancy_search_mode",
            "vacancy_search_stop_when_target_verified", "vacancy_allowed_employer_regions",
            "vacancy_income_classification_id", "allowed_work_locations",
            "vacancy_require_verified_salary_for_final", "vacancy_browser_fallback_if_under_target",
            "vacancy_external_browser_fallback_min_verified", "max_output_roles")
    policy = {k: config[k] for k in keys if k in config}
    policy.update(provider_chain=True, target_count=target, requested_language="en",
                  excluded_providers=["exa", "chatgpt_web_browser", "google", "searxng"])
    plan = routes_for(rows, specs, policy)
    plan["current_search_policy"] = {"target": target, "max_age": age, "salary_floor_eur": salary}
    plan["plan_sha256"] = digest({k: v for k, v in plan.items() if k != "plan_sha256"})
    return plan


def registered_scan(plan, directory, *, target=5, batches=20, batch_size=32,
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
                          limit=batch_size, page_cap=page_cap, resume_partial=True,
                          retry_transient=retry_transient)
        result = build_report(plan, state, target=target)
        result["current_registered_phase"] = {
            "status": "registered_discovery_only",
            "external_after_verified_review": True,
            "external_phase_module": "vacature_ingestion.current_discovery",
            "private_runtime_required": True,
            "unverified_results_count_toward_target": False,
        }
        atomic_json(directory / "coverage_report.json", result)
        if on_batch is not None:
            on_batch(copy.deepcopy(result["candidate_discovery"]))
        checkpoint_digest = digest(state["tasks"])
        if checkpoint_digest == prior_digest:
            break
        prior_digest = checkpoint_digest
    return result


def registered_scan_with_review(plan, directory, *, review_candidate,
                                prior_role_urls, max_review_candidates=400, **scan_options):
    """Overlap provisional, read-only specialist review with registered batches.

    The trusted caller supplies an independently authorized review function and
    history; no new provider or network permission is implied. Use a separate
    review runtime/state, respecting the same host limits. The callback result
    is private, provisional evidence, never a verified shortlist or coverage
    assertion. Review failures are explicit and do not cancel discovery.
    The entire registered phase still runs; the external phase and final
    verification contract are unchanged.
    """
    if not callable(review_candidate) or "on_batch" in scan_options:
        raise ValueError("A single trusted review callback is required")
    _bounded_count(max_review_candidates, 1, 10000, "review queue cap")
    prior = _unique_role_keys(prior_role_urls)
    seen, pending, skipped = set(), [], {"history": 0, "deferred": 0, "non_exact": 0}
    non_exact = set()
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
                seen.add(key)
                if key in prior:
                    skipped["history"] += 1
                    continue
                if len(pending) >= max_review_candidates:
                    skipped["deferred"] += 1
                    continue
                candidate["url"] = url
                pending.append((url, worker.submit(review_candidate, candidate)))

        report = registered_scan(plan, directory, on_batch=enqueue, **scan_options)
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


def external_query_plan(report, *, reviewed_role_urls, registered_phase_closed,
                        documented_gaps, today, target=5, max_age=14, round_index=0):
    """Create only a provider request after registered review, not search proof.

    reviewed_role_urls are the owning specialist's already verified exact roles,
    not raw candidates, scores from an untrusted feed, or guessed totals.
    documented_gaps maps unresolved source IDs to the controller's real blocker.
    The registered-phase closure is an explicit controller decision and cannot
    change the underlying coverage claim.
    """
    _bounded_count(target, 5, 50, "verified target")
    _bounded_count(max_age, 1, 14, "publication window")
    _bounded_count(round_index, 0, MAX_QUERY_ROUNDS - 1, "query round")
    if not isinstance(today, date) or type(registered_phase_closed) is not bool:
        raise ValueError("Current date and phase decision required")
    if not isinstance(report, dict) or not isinstance(report.get("sources"), list):
        raise ValueError("Current registered report required")
    for field in ("registry_snapshot_sha256", "config_snapshot_sha256"):
        if not isinstance(report.get(field), str) or re.fullmatch("[a-f0-9]{64}", report[field]) is None:
            raise ValueError("Pinned current registered report required")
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
    queries = [
        {"query": term + " job opening fully remote from Netherlands",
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
        "provider_preference": ["exa_free_verified", "chatgpt_web_browser"],
        "provider_dates_are_discovery_hints": True,
        "paid_api_allowed": False,
        "automatic_provider_account_setup": False,
        "exhaustion_claim": False,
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
    counts["accepted"] = len(queue)
    return {"schema": "private-external-review-queue.v1", "counts": counts,
            "queue": queue, "register_writes": 0, "verified_count": 0}


def hydrate_external(queue, *, approved_urls, today, max_age=14,
                     max_reads=MAX_PAGE_READS, reader=None):
    """GET exact newly discovered public role pages after explicit access review.

    approved_urls are exact controller-authorized URLs with automation/terms
    checked. PublicReader enforces robots, pinned public DNS/TLS, request limits,
    host denials and no redirects. Never read links/forms or replay refusals.
    Only return public supplemental signals, never final verification.
    """
    _bounded_count(max_age, 1, 14, "publication window")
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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Private on-demand external discovery worklist")
    parser.add_argument("phase", choices=["plan", "prepare", "hydrate"])
    parser.add_argument("--input", type=Path, required=True,
                        help="Trusted controller input JSON in private runtime")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    data = _load(args.input)
    if not isinstance(data, dict):
        parser.error("Input must be an object")
    if args.phase in {"plan", "hydrate"}:
        data["today"] = date.fromisoformat(data["today"])
    action = {"plan": external_query_plan, "prepare": prepare_external_hits,
              "hydrate": hydrate_external}[args.phase]
    # Do not allow untrusted JSON to inject an alternate reader.
    if "reader" in data:
        parser.error("Reader injection is not a CLI input")
    result = action(**data)
    atomic_json(args.out, result)
    # Public console carries counts only, never private inputs/URLs/quotes.
    print(json.dumps({"schema": result["schema"], "status": result.get("status"),
                      "queue_count": len(result.get("queue", [])),
                      "query_count": len(result.get("queries", [])),
                      "verified_count": 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
