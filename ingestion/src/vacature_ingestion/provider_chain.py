"""One on-demand discovery chain; no scheduler, credentials, or verified shortlist.

The trusted ChatGPT controller pins the current Register plan and supplies
actual connector results when requested. Local stages reuse existing readers.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .source_contract import PUBLIC_FEED_PROVIDER_IDS, PUBLIC_JOB_HOSTS
from .source_batch import (TERMS, MATCH, PublicReader, atomic_json, credential_query_key,
                           digest, initial_state, job_key, linkval,
                           now, query_keys, report, run_batch, textval, is_marketplace)

ORDER = ("exa", "chatgpt_web_browser", "google", "searxng", "direct_sources", "local_index")
EXTERNAL = ORDER[:3]  # Historical evidence attribution; no retired provider execution.
RETIRED_PROVIDERS = frozenset({"google"})
STATUSES = {"completed", "blocked", "unavailable", "not_reached"}
MAX_HITS = 2000


def _public_url(value):
    url = linkval(value)
    if not url:
        return None
    host = urlsplit(url).hostname
    if is_marketplace(url):
        return None
    if re.match(r"^(?:[a-z0-9-]+\.)*google\.[a-z.]+$", host):
        return None
    if not re.fullmatch(r"(?:[a-z]{2,63}|xn--[a-z0-9-]+)", host.rsplit(".", 1)[-1]):
        return None
    parts = urlsplit(url)
    # Drop only known tracking parameters, never a role-identifying query.
    try:
        fields = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100, errors="strict")
    except ValueError:
        return None
    if any(credential_query_key(k) for k in query_keys(parts.query)):
        return None
    query = urlencode([(k,v) for k,v in fields
                       if not k.casefold().startswith("utm_") and k.casefold() not in {"fbclid","gclid","msclkid"}])
    return urlunsplit((parts.scheme,parts.netloc,parts.path,query,""))


def _queries(values):
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 20:
        raise ValueError("Supply 1-20 current public vacancy queries")
    if any(not isinstance(q, str) or not 3 <= len(q.strip()) <= 300
           or any(ord(c) < 32 for c in q) for q in values):
        raise ValueError("Invalid public query")
    return list(dict.fromkeys(q.strip() for q in values))


def _candidate(raw, provider, active, *, historical=False):
    if not isinstance(raw, dict):
        return None
    title = textval(raw.get("title"), 240)
    url = _public_url(raw.get("url"))
    body = textval(raw.get("snippet") or raw.get("description"), 2000)
    if not title or not url or not MATCH.search(title + " " + body):
        # The direct parser may already have found WordPress in the role body.
        if not (provider in {"direct_sources", "local_index"} and title and url
                and raw.get("verification_status") == "discovery_only"):
            return None
    ids = raw.get("source_ids", [])
    ids = sorted(set(ids) & active) if isinstance(ids, list) and all(isinstance(i, str) for i in ids) else []
    if historical and not ids:
        return None
    # Recheck historical public-feed evidence against the same pinned source
    # host contract as current direct parsing; old reports are not trusted.
    raw_provider = raw.get("provider")
    if raw_provider is not None and not isinstance(raw_provider, str):
        return None
    apply_hint = _public_url(raw.get("apply_url_hint"))
    # External search hints never carry registered source attribution.
    if provider in EXTERNAL or provider == "searxng":
        ids = []
    else:
        feed_source = PUBLIC_FEED_PROVIDER_IDS.get(raw_provider)
        if feed_source and feed_source not in ids:
            return None
        # Serialized chain reports carry source_ids and providers, not the
        # original parser's singular provider field. Revalidate every pinned
        # source ID before admitting historical or current direct evidence.
        for sid in set(ids) & PUBLIC_JOB_HOSTS.keys():
            if urlsplit(url).hostname not in PUBLIC_JOB_HOSTS[sid]:
                return None
            if sid == "working-nomads":
                try:
                    original = urlsplit(raw.get("url", ""))
                    if (original.port is not None or original.query or original.fragment
                            or not re.fullmatch(r"/job/go/[0-9]+/?", original.path)):
                        return None
                except ValueError:
                    return None
                apply_hint = None
            else:
                apply_hint = url
    return {"title": title, "url": url, "employer": textval(raw.get("employer"), 180),
            "source_ids": ids, "providers": [provider],
            "apply_url_hint": apply_hint,
            "provider_date": textval(raw.get("provider_date"), 80) if provider == "direct_sources" else "",
            "location_hint": textval(raw.get("location_hint"), 260) if provider == "direct_sources" else "",
            "salary_hint": textval(raw.get("salary_hint"), 200) if provider == "direct_sources" else "",
            "verification_status": "discovery_only", "historical_only": historical}


def _merge(existing, rows):
    merged = {job_key(c): c for c in existing}
    for c in rows:
        key = job_key(c)
        old = merged.get(key)
        if old is None:
            if len(merged) < MAX_HITS:
                merged[key] = c
            continue
        # Prefer actual direct evidence over search snippets and historical copies.
        prefer = ("direct_sources" in c["providers"] and "direct_sources" not in old["providers"]
                  or old["historical_only"] and not c["historical_only"])
        keep = dict(c if prefer else old)
        keep["providers"] = sorted(set(old["providers"] + c["providers"]))
        keep["source_ids"] = sorted(set(old["source_ids"] + c["source_ids"]))
        keep["historical_only"] = old["historical_only"] and c["historical_only"]
        merged[key] = keep
    return list(merged.values())


def _result(status, reason, *, queries=(), visited_urls=(), hits=(), result_urls=None):
    out = {"status": status, "reason": reason, "queries": list(queries),
           "visited_urls": list(visited_urls), "hits": list(hits)}
    if result_urls is not None:
        out["result_urls"] = list(dict.fromkeys(result_urls))[:MAX_HITS]
    return out


def _checked_result(value, planned):
    if not isinstance(value, dict) or not isinstance(value.get("status"),str) or value["status"] not in STATUSES:
        raise ValueError("Invalid provider result")
    status = value["status"]
    reason = value.get("reason", "")
    if not isinstance(reason, str) or (status != "completed" and not reason.strip()):
        raise ValueError("Missing provider outcome reason")
    queries = value.get("queries", [])
    urls = value.get("visited_urls", [])
    hits = value.get("hits", [])
    if (not isinstance(queries, list) or any(not isinstance(q,str) or q not in planned for q in queries)
            or not isinstance(urls, list) or len(urls) > MAX_HITS
            or not isinstance(hits, list) or len(hits) > MAX_HITS):
        raise ValueError("Provider evidence exceeds the pinned request")
    urls = list(dict.fromkeys(clean for u in urls if (clean := _public_url(u))))
    if status == "not_reached" and (queries or urls or hits):
        raise ValueError("Skipped provider cannot claim observations")
    if status == "completed" and set(queries) != set(planned):
        status, reason = "unavailable", "incomplete_provider_query_batch"
    if status == "completed" and not urls:
        # A query without visited HTTPS evidence cannot prove source coverage.
        status, reason = "unavailable", "query_without_visited_public_evidence"
    return _result(status, reason[:180], queries=list(dict.fromkeys(queries)),
                   visited_urls=urls, hits=hits)


def searxng_search(queries, port, engines, *, excluded=(), timeout=8, min_interval=0):
    """Only an operator-approved local instance; no public instance rotation."""
    if (type(timeout) not in (int, float) or not 0 < timeout <= 12
            or type(min_interval) not in (int, float) or not 0 <= min_interval <= 8):
        raise ValueError("Invalid search time or rate limit")
    queries = _queries(queries)
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Invalid local SearXNG port")
    if (not isinstance(engines, (list, tuple)) or not 1 <= len(engines) <= 8
            or any(not isinstance(e, str) or not re.fullmatch(r"[a-z0-9][a-z0-9 _-]{0,39}", e) for e in engines)
            or len(set(engines)) != len(engines)):
        raise ValueError("Explicit approved upstream engines required")
    # Never route a blocked Google provider through a metasearch wrapper.
    # Known independent web-index choices only; operator still confirms terms.
    if any(e not in {"mojeek", "brave", "bing"} for e in engines):
        raise ValueError("Only explicitly authorized independent search engines are supported")
    if any("!" in q for q in queries):
        raise ValueError("SearXNG engine-selection query syntax is not allowed")
    hits, attempted, urls = [], [], []
    if len(engines)>1:
        outcomes = []
        for engine in engines:
            part = searxng_search(queries, port, [engine], excluded=excluded, timeout=timeout, min_interval=min_interval)
            hits.extend(part["hits"])
            attempted.extend(part["queries"])
            urls.extend(part.get("result_urls", []))
            outcomes.append({"engine":engine,"status":part["status"],"reason":part["reason"]})
            if len(hits)>=MAX_HITS or part["reason"].startswith("searxng_http_") or part["reason"]=="local_searxng_unavailable_or_invalid":
                break  # Local server refusal/unavailability is not an upstream failure.
        completed = len(outcomes)==len(engines) and all(x["status"]=="completed" for x in outcomes)
        status = "completed" if completed else "partial" if hits or any(x["status"]=="completed" for x in outcomes) else outcomes[-1]["status"]
        return {**_result(status, "bounded_upstream_search" if completed else "upstream_chain_incomplete",
                          queries=list(dict.fromkeys(attempted)), hits=hits[:MAX_HITS],
                          result_urls=urls),
                "engine_outcomes":outcomes}
    last_request = None
    for query in queries:
        attempted.append(query)
        seen = set()
        for page in range(1, 4):
            if last_request is not None:
                remaining = min_interval - (time.monotonic() - last_request)
                if remaining > 0:
                    time.sleep(remaining)
            last_request = time.monotonic()
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
            try:
                conn.request("GET", "/search?" + urlencode({"q": query, "format": "json",
                             "engines": ",".join(engines), "language": "en-US", "pageno": page}),
                             headers={"Accept": "application/json", "Connection": "close"})
                res = conn.getresponse()
                if res.status != 200:
                    return _result("blocked" if res.status in (401, 403, 429) else "unavailable",
                                   f"searxng_http_{res.status}", queries=attempted, hits=hits, result_urls=urls)
                raw = res.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError("response cap")
                payload = json.loads(raw)
                if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                    raise ValueError("invalid response")
                new = set()
                for item in payload["results"][:100]:
                    if not isinstance(item, dict):
                        continue
                    origins = item.get("engines") or [item.get("engine")]
                    if not isinstance(origins, list) or not origins or any(e not in engines for e in origins):
                        raise ValueError("unapproved upstream result")
                    url = _public_url(item.get("url"))
                    if url and url not in seen and url not in new:
                        new.add(url)
                        urls.append(url)
                        hits.append({"url": url, "title": item.get("title"), "snippet": item.get("content")})
                if payload.get("unresponsive_engines"):
                    return _result("blocked", "upstream_unresponsive_or_denied_no_retry",
                                   queries=attempted, hits=hits, result_urls=urls)
                if len(hits) >= MAX_HITS:
                    return _result("unavailable", "candidate_limit_reached",
                                   queries=attempted, hits=hits[:MAX_HITS], result_urls=urls)
                if not new:
                    break
                seen.update(new)
            except (OSError, http.client.HTTPException, ValueError, RecursionError):
                return _result("unavailable", "local_searxng_unavailable_or_invalid",
                               queries=attempted, hits=hits, result_urls=urls)
            finally:
                conn.close()
    return _result("completed", "bounded_search_only", queries=attempted, hits=hits, result_urls=urls)


def _google(queries, active):
    if "google-jobs" not in active:
        return _result("not_reached", "google_source_not_active")
    # Reuse the existing fail-closed free-plan preflight, never an alternative
    # Google scraper or a new paid API.
    from .adapters.serpapi_google import SerpApiGoogleAdapter
    from .models import SourceSpec
    from .http import FetchError
    spec = SourceSpec("google-jobs", "discovery", "serpapi_google", "worldwide",
                      max_jobs=200, timeout_seconds=10, retries=0,
                      options={"queries": queries, "max_pages": 1,
                               "max_requests_per_run": len(queries), "free_quota_reserve": 10})
    hits, completed = [], []
    def on_page(query, rows):
        hits[:] = rows
        if query not in completed:
            completed.append(query)
    try:
        hits = SerpApiGoogleAdapter().fetch(None, spec, on_page=on_page)
        complete = set(completed)==set(queries)
        return _result("completed" if complete else "unavailable",
                       "bounded_free_google_search" if complete else "incomplete_provider_query_batch",
                       queries=completed, visited_urls=["https://serpapi.com/search.json"] if completed else [],
                       hits=hits)
    except FetchError as exc:
        blocked = exc.category in {"free_quota_blocked", "provider_error"} or exc.status in {401, 403, 429}
        return _result("blocked" if blocked else "unavailable", exc.category,
                       queries=completed, visited_urls=["https://serpapi.com/search.json"] if completed else [],
                       hits=hits)


def _historical_bytes(path):
    with Path(path).open("rb") as f:
        raw = f.read(20_000_001)
    if len(raw) > 20_000_000:
        raise ValueError("Historical report too large")
    return raw


def _local_index(paths, active, *, expected_digests=None):
    """Derived, local, rebuildable index of public observations; never fresh proof."""
    rows = []
    for index, path in enumerate(paths):
        raw = _historical_bytes(path)
        if expected_digests is not None and hashlib.sha256(raw).hexdigest() != expected_digests[index]:
            raise ValueError("Historical report changed before indexing")
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("candidate_discovery"), list):
            raise ValueError("Invalid public discovery report")
        for raw in data["candidate_discovery"][:MAX_HITS]:
            if c := _candidate(raw, "local_index", active, historical=True):
                rows.append(c)
    rows = _merge([], rows)
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE VIRTUAL TABLE idx USING fts5(title, employer)")
        db.executemany("INSERT INTO idx(rowid,title,employer) VALUES (?,?,?)",
                       ((i+1, c["title"], c["employer"]) for i,c in enumerate(rows)))
        expression = " OR ".join('"' + term + '"' for term in TERMS)
        found = [rows[i-1] for (i,) in db.execute("SELECT rowid FROM idx WHERE idx MATCH ? ORDER BY rank LIMIT ?", (expression, MAX_HITS))]
    return found


def _direct_checkpoint(plan, directory):
    path = directory/"source-checkpoint.json"
    if not path.exists():
        return initial_state(plan)
    saved = json.loads(path.read_text(encoding="utf-8"))
    if (saved.get("schema")!="source-batch-checkpoint.v1"
            or saved.get("plan_sha256")!=plan["plan_sha256"]
            or set(saved.get("tasks",{}))!={t["task_id"] for t in plan["tasks"]}):
        raise ValueError("Source checkpoint does not match pinned plan")
    return saved


def _shared_dns_unavailable(plan, current):
    """Conservative circuit breaker: independent transient DNS failures only.

    Any successful page or different attempted outcome prevents a global
    conclusion. Untouched sources stay not_reached and may use online routes.
    """
    attempted = [(task, current["tasks"][task["task_id"]]) for task in plan["tasks"]
                 if current["tasks"][task["task_id"]].get("attempted_at")
                 or current["tasks"][task["task_id"]].get("started_at")]
    hosts = {urlsplit(task["base_url"]).hostname for task, _ in attempted}
    return len(hosts) >= 3 and all(
        item["status"] == "unavailable" and item.get("reason") == "dns_temporary_failure"
        and not item.get("pages") for _, item in attempted)


def _direct_result(plan, directory, current, target, reason):
    direct_report = report(plan,current,target=target)
    atomic_json(directory/"direct-report.json",direct_report)
    unfinished = any(not s.get("pagination_complete") for s in direct_report["sources"])
    urls = list(dict.fromkeys(u for s in direct_report["sources"] for u in s.get("listing_urls_checked",[])))
    return _result("partial" if unfinished or reason!="bounded_direct_discovery" else "completed",
                   reason,visited_urls=urls,hits=direct_report["candidate_discovery"])


def advance(plan, directory, queries, *, excluded=(), response=None,
            wait_external=True, allow_free_google=False, searxng=None,
            historical_reports=(), direct_batches=20, batch_size=32, page_cap=6,
            target=7, reader=None):
    """Run all available stages; pause only for an actual controller tool call.

    On resume supply exactly the requested provider's outcome, not a fabricated
    connector status. A terminal stage is never called twice in this run.
    This library requires a trusted caller's current authorized Register read.
    """
    queries = _queries(queries)
    if (not isinstance(plan, dict) or digest({k:v for k,v in plan.items() if k!="plan_sha256"}) != plan.get("plan_sha256")):
        raise ValueError("Plan changed")
    if (type(direct_batches) is not int or not 1 <= direct_batches <= 20
            or type(batch_size) is not int or not 1 <= batch_size <= 256
            or type(page_cap) is not int or not 1 <= page_cap <= 20
            or type(target) is not int or not 1 <= target <= 50):
        raise ValueError("Invalid direct batch budget")
    excluded = sorted(set(excluded) | set(plan.get("provider_exclusions", [])) | RETIRED_PROVIDERS)
    if any(p not in ORDER for p in excluded):
        raise ValueError("Unknown excluded provider")
    rows = plan["sources"]
    active = {s["source_id"] for s in rows}
    if len(rows) != len(active) or any(s.get("status") != "active" for s in rows):
        raise ValueError("Invalid active source snapshot")
    if not active:
        raise ValueError("Current active Register required")
    if any(is_marketplace(t["base_url"]) or any(
            is_marketplace(row["base_url"]) for row in rows if row["source_id"] in t["source_ids"])
            for t in plan["tasks"]):
        raise ValueError("Rebuild provider-chain plan with marketplace exclusions")
    # Legacy provider options are inert. New runs never contact either retired route.
    historical_reports=tuple(Path(p).resolve() for p in historical_reports)
    historical_digests=[hashlib.sha256(_historical_bytes(p)).hexdigest() for p in historical_reports]
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "provider-chain.json"
    lock = directory / "provider-chain.lock"
    signature = digest([plan["plan_sha256"], queries, excluded, "retired-provider-policy-v1",
                        [[str(p), h] for p,h in zip(historical_reports,historical_digests)], direct_batches, batch_size, page_cap, target])
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(str(os.getpid()))
        if not path.exists() and (directory/"source-checkpoint.json").exists():
            raise ValueError("New provider chain cannot reuse an unrelated source checkpoint")
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
            "schema": "provider-chain.v1", "signature": signature, "started_at": now(),
            "run_id": initial_state(plan)["run_id"], "stages": [], "candidate_discovery": [], "pending": None}
        if state.get("signature") != signature or state.get("schema") != "provider-chain.v1":
            raise ValueError("Provider chain inputs changed; use a new run directory")
        if [s["provider"] for s in state["stages"]] != list(ORDER[:len(state["stages"])]):
            raise ValueError("Invalid checkpoint stage order")
        if response is not None and (not isinstance(response, dict) or
                not state["pending"] or response.get("provider") != state["pending"]["provider"]):
            raise ValueError("Unexpected controller response")
        for provider in ORDER[len(state["stages"]):]:
            pending = state["pending"]
            if pending and pending["provider"] != provider:
                raise ValueError("Invalid pending stage")
            start = pending["started_at"] if pending else now()
            if provider in RETIRED_PROVIDERS:
                value = _result("not_reached", "retired_by_user")
            elif searxng is not None and provider in {"exa", "chatgpt_web_browser"}:
                # The free local search provider supersedes paid/browser discovery.
                # This does not bypass caller exclusions or alter direct ATS reads.
                value = _result("not_reached", "local_searxng_selected")
            elif provider == "searxng" and searxng is None:
                value = _result("not_reached", "local_searxng_not_configured")
            elif provider == "searxng" and provider not in excluded:
                if not isinstance(searxng, dict) or set(searxng) != {"port", "engines"}:
                    raise ValueError("Explicit local SearXNG port and approved engines required")
                try:
                    value = searxng_search(queries, searxng["port"], searxng["engines"])
                except (ValueError, OSError, TypeError) as exc:
                    value = _result("unavailable", "local_searxng_" + type(exc).__name__)
                # Search hits are discovery hints, never verified employer evidence.
            elif provider in excluded:
                value = _result("not_reached", "excluded_by_caller")
            elif provider in EXTERNAL:
                if response is not None:
                    try:
                        value = _checked_result(response, queries)
                    except ValueError:
                        # Malformed results are quarantined, not promoted.
                        value = _result("unavailable","invalid_controller_provider_result")
                    response = None
                elif pending:
                    value = _result("unavailable", "interrupted_stage_no_automatic_replay")
                elif wait_external:
                    state["pending"] = {"provider": provider, "started_at": start, "queries": queries}
                    atomic_json(path, state)
                    return state
                else:
                    value = _result("not_reached", "controller_tool_not_available")
            elif pending and (provider!="direct_sources" or not (directory/"source-checkpoint.json").exists()):
                # An ambiguous non-idempotent/unsaved request is never replayed.
                value = _result("unavailable", "interrupted_stage_no_automatic_replay")
            else:
                if not pending:
                    state["pending"] = {"provider":provider,"started_at":start,"batches_started":0}
                    atomic_json(path,state)
                try:
                    if provider == "direct_sources":
                        checkpoint = directory/"source-checkpoint.json"
                        current = _direct_checkpoint(plan,directory)
                        direct_reader = reader or PublicReader()
                        # A reserved batch counts even if interrupted. An old
                        # checkpoint lacking this counter is recovered read-only.
                        started = state["pending"].get("batches_started",direct_batches if pending else 0)
                        if type(started) is not int or not 0<=started<=direct_batches:
                            raise ValueError("Invalid reserved batch counter")
                        reason = "interrupted_direct_pages_preserved" if pending else "bounded_direct_discovery"
                        for index in range(started,direct_batches):
                            if _shared_dns_unavailable(plan, current):
                                reason = "shared_dns_route_unavailable"
                                break
                            before = digest(current["tasks"])
                            state["pending"]["batches_started"] = index+1
                            atomic_json(path,state)
                            current = run_batch(plan,checkpoint,reader=direct_reader,limit=batch_size,
                                                page_cap=page_cap,resume_partial=True,retry_transient=True,
                                                recover_interrupted=bool(pending and index==started))
                            if digest(current["tasks"])==before:
                                break
                            if all(item["status"]=="complete_query" for item in current["tasks"].values()):
                                break
                        if started >= direct_batches:
                            # No request budget remains: close ambiguous in-flight
                            # checkpoint entries without replaying a provider call.
                            for item in current["tasks"].values():
                                if item.get("status") == "in_progress":
                                    item.update(status="unavailable",
                                                reason="interrupted_request_not_replayed",
                                                finished_at=now())
                            atomic_json(checkpoint,current)
                        if _shared_dns_unavailable(plan, current):
                            reason = "shared_dns_route_unavailable"
                        value = _direct_result(plan,directory,current,target,reason)
                    elif provider == "local_index":
                        # Current direct observations are already merged. Index
                        # only older public reports to recover overlooked links.
                        value = (_result("completed", "historical_discovery_only",
                                        hits=_local_index(historical_reports, active, expected_digests=historical_digests))
                                 if historical_reports else _result("not_reached", "no_local_discovery_reports"))
                    else:
                        raise ValueError("Unknown local stage")
                except (OSError, ValueError, RuntimeError, sqlite3.Error, ImportError, RecursionError, TypeError, KeyError) as exc:
                    # No credentials, raw response, or exception text in reports.
                    value = _result("unavailable", "stage_failed_" + type(exc).__name__)
                    if provider=="direct_sources" and (directory/"source-checkpoint.json").exists():
                        try:
                            value=_direct_result(plan,directory,_direct_checkpoint(plan,directory),target,
                                                 "direct_stage_failed_pages_preserved")
                        except (OSError,ValueError,TypeError,KeyError):
                            pass
            hits = []
            for raw in value.get("hits", [])[:MAX_HITS]:
                c = _candidate(raw, provider, active, historical=provider=="local_index")
                if c:
                    hits.append(c)
            state["candidate_discovery"] = _merge(state["candidate_discovery"], hits)
            stage = {k:v for k,v in value.items() if k!="hits"}
            stage.update(provider=provider, candidate_count=len(hits))
            if len(value.get("hits", [])) > MAX_HITS or len(state["candidate_discovery"]) >= MAX_HITS:
                stage["candidate_limit_reached"] = True
            if stage["status"] != "not_reached":
                stage.update(started_at=start, finished_at=now())
            state["stages"].append(stage)
            state["pending"] = None
            atomic_json(path, state)
        direct_attempted = any(stage["provider"]=="direct_sources" and stage["status"]!="not_reached"
                               for stage in state["stages"])
        # Derive final coverage from the exact task checkpoint, never an old
        # report with merely matching registry/config snapshots.
        final = report(plan,_direct_checkpoint(plan,directory) if direct_attempted else initial_state(plan),target=target)
        if (final.get("registry_snapshot_sha256") != plan["registry_snapshot_sha256"]
                or final.get("config_snapshot_sha256") != plan["config_snapshot_sha256"]
                or set(final.get("active_source_ids", [])) != active):
            raise ValueError("Direct report does not match pinned Register")
        final.update(run_id=state["run_id"], started_at=state["started_at"], finished_at=now(),
                     candidate_discovery=state["candidate_discovery"], provider_chain=state["stages"],
                     discovery_stages=[{k:v for k,v in s.items() if k!="candidate_count"}
                                       for s in state["stages"][:3]],
                     coverage_claim="partial", provider_chain_finished=True)
        atomic_json(directory / "coverage_report.json", final)
        return state
    finally:
        lock.unlink(missing_ok=True)
