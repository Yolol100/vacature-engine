"""One on-demand discovery chain; no scheduler, credentials, or verified shortlist.

The trusted ChatGPT controller pins the current Register plan and supplies
actual connector results when requested. Local stages reuse existing readers.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .source_batch import (TERMS, MATCH, PublicReader, atomic_json, digest, initial_state,
                           job_key, linkval, now, report, run_batch, textval, is_marketplace)

ORDER = ("exa", "chatgpt_web_browser", "google", "searxng", "direct_sources", "local_index")
EXTERNAL = ORDER[:3]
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
        fields = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)
    except ValueError:
        return None
    if any(re.fullmatch(r"token|key|api[_-]?key|secret|password|auth|access_token", k, re.I) for k,_ in fields):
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
    # Search hits cannot claim registered-source listing coverage.
    if provider in EXTERNAL or provider == "searxng":
        ids = []
    return {"title": title, "url": url, "employer": textval(raw.get("employer"), 180),
            "source_ids": ids, "providers": [provider],
            "apply_url_hint": _public_url(raw.get("apply_url_hint")),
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


def _result(status, reason, *, queries=(), visited_urls=(), hits=()):
    return {"status": status, "reason": reason, "queries": list(queries),
            "visited_urls": list(visited_urls), "hits": list(hits)}


def _checked_result(value, planned):
    if not isinstance(value, dict) or value.get("status") not in STATUSES:
        raise ValueError("Invalid provider result")
    status = value["status"]
    reason = value.get("reason", "")
    if not isinstance(reason, str) or (status != "completed" and not reason.strip()):
        raise ValueError("Missing provider outcome reason")
    queries = value.get("queries", [])
    urls = value.get("visited_urls", [])
    hits = value.get("hits", [])
    if (not isinstance(queries, list) or any(q not in planned for q in queries)
            or not isinstance(urls, list) or len(urls) > MAX_HITS
            or not isinstance(hits, list) or len(hits) > MAX_HITS):
        raise ValueError("Provider evidence exceeds the pinned request")
    urls = list(dict.fromkeys(u for u in urls if _public_url(u)))
    if status == "not_reached" and (queries or urls or hits):
        raise ValueError("Skipped provider cannot claim observations")
    if status == "completed" and set(queries) != set(planned):
        status, reason = "unavailable", "incomplete_provider_query_batch"
    if status == "completed" and not urls:
        # A query without visited HTTPS evidence cannot prove source coverage.
        status, reason = "unavailable", "query_without_visited_public_evidence"
    return _result(status, reason[:180], queries=list(dict.fromkeys(queries)),
                   visited_urls=urls, hits=hits)


def searxng_search(queries, port, engines, *, excluded=(), timeout=8):
    """Only an operator-approved local instance; no public instance rotation."""
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Invalid local SearXNG port")
    if (not isinstance(engines, (list, tuple)) or not 1 <= len(engines) <= 8
            or any(not isinstance(e, str) or not re.fullmatch(r"[a-z0-9][a-z0-9 _-]{0,39}", e) for e in engines)
            or len(set(engines)) != len(engines)):
        raise ValueError("Explicit approved upstream engines required")
    if "google" in excluded and any("google" in e or e in {"startpage","whoogle"} for e in engines):
        raise ValueError("Excluded Google cannot be re-enabled via SearXNG")
    hits, attempted, urls = [], [], []
    for query in queries:
        attempted.append(query)
        seen = set()
        for page in range(1, 4):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
            try:
                conn.request("GET", "/search?" + urlencode({"q": query, "format": "json",
                             "engines": ",".join(engines), "language": "en-US", "pageno": page}),
                             headers={"Accept": "application/json", "Connection": "close"})
                res = conn.getresponse()
                if res.status != 200:
                    return _result("blocked" if res.status in (401, 403, 429) else "unavailable",
                                   f"searxng_http_{res.status}", queries=attempted, hits=hits)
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
                                   queries=attempted, hits=hits)
                if len(hits) >= MAX_HITS:
                    return _result("unavailable", "candidate_limit_reached",
                                   queries=attempted, hits=hits[:MAX_HITS])
                if not new:
                    break
                seen.update(new)
            except (OSError, http.client.HTTPException, ValueError, RecursionError):
                return _result("unavailable", "local_searxng_unavailable_or_invalid",
                               queries=attempted, hits=hits)
            finally:
                conn.close()
    return {**_result("completed", "bounded_search_only", queries=attempted, hits=hits), "result_urls":urls}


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
    try:
        hits = SerpApiGoogleAdapter().fetch(None, spec)
        return _result("completed", "bounded_free_google_search", queries=queries,
                       visited_urls=["https://serpapi.com/search.json"], hits=hits)
    except FetchError as exc:
        blocked = exc.category in {"free_quota_blocked", "provider_error"} or exc.status in {401, 403, 429}
        return _result("blocked" if blocked else "unavailable", exc.category)


def _local_index(paths, active):
    """Derived, local, rebuildable index of public observations; never fresh proof."""
    rows = []
    for path in paths:
        p = Path(path)
        if p.stat().st_size > 20_000_000:
            raise ValueError("Historical report too large")
        data = json.loads(p.read_text(encoding="utf-8"))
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
    excluded = sorted(set(excluded) | set(plan.get("provider_exclusions", [])))
    if any(p not in ORDER for p in excluded):
        raise ValueError("Unknown excluded provider")
    rows = plan["sources"]
    active = {s["source_id"] for s in rows}
    if len(rows) != len(active) or any(s.get("status") != "active" for s in rows):
        raise ValueError("Invalid active source snapshot")
    if not active:
        raise ValueError("Current active Register required")
    if any(s["source_id"]=="google-jobs" and s.get("reason")=="user_excluded_google" for s in rows):
        excluded=sorted(set(excluded)|{"google"})
    if any(is_marketplace(t["base_url"]) or any(
            is_marketplace(row["base_url"]) for row in rows if row["source_id"] in t["source_ids"])
            for t in plan["tasks"]):
        raise ValueError("Rebuild provider-chain plan with marketplace exclusions")
    # Snapshot only public paths. No arbitrary provider endpoints or secrets.
    if searxng is not None and (not isinstance(searxng,dict) or set(searxng)!={"port","engines"}):
        raise ValueError("Invalid local SearXNG configuration")
    historical_reports=tuple(historical_reports)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "provider-chain.json"
    lock = directory / "provider-chain.lock"
    signature = digest([plan["plan_sha256"], queries, excluded, allow_free_google, searxng,
                        [str(Path(p).resolve()) for p in historical_reports], direct_batches, batch_size, page_cap, target])
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(str(os.getpid()))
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
            if provider in excluded:
                value = _result("not_reached", "excluded_by_caller")
            elif provider == "google" and "google-jobs" not in active:
                value = _result("not_reached", "google_source_not_active")
            elif provider in EXTERNAL and not (provider == "google" and allow_free_google):
                if response is not None:
                    try:
                        value = _checked_result(response, queries)
                    except ValueError:
                        # Malformed results are quarantined, not promoted.
                        value = _result("unavailable","invalid_controller_provider_result")
                    response = None
                elif wait_external:
                    state["pending"] = {"provider": provider, "started_at": start, "queries": queries}
                    atomic_json(path, state)
                    return state
                else:
                    value = _result("not_reached", "controller_tool_not_available")
            elif pending:
                # An interrupted local stage is not blindly replayed.
                value = _result("unavailable", "interrupted_stage_no_automatic_replay")
            else:
                state["pending"] = {"provider":provider,"started_at":start}
                atomic_json(path,state)
                try:
                    if provider == "google":
                        value = _google(queries, active)
                    elif provider == "searxng":
                        value = (searxng_search(queries, searxng["port"], searxng["engines"], excluded=excluded)
                                 if searxng else _result("not_reached", "approved_local_instance_not_configured"))
                    elif provider == "direct_sources":
                        checkpoint = directory / "source-checkpoint.json"
                        current = initial_state(plan)
                        direct_reader = reader or PublicReader()
                        for _ in range(direct_batches):
                            before = digest(current["tasks"])
                            current = run_batch(plan, checkpoint, reader=direct_reader, limit=batch_size,
                                                page_cap=page_cap, resume_partial=True, retry_transient=True)
                            if digest(current["tasks"]) == before:
                                break
                            if all(s["status"] == "complete_query" for s in current["tasks"].values()):
                                break
                        direct_report = report(plan, current, target=target)
                        atomic_json(directory / "direct-report.json", direct_report)
                        unfinished = [s for s in direct_report["sources"]
                                      if not s.get("pagination_complete")]
                        value = _result("partial" if unfinished else "completed", "bounded_direct_discovery",
                                        visited_urls=[u for s in direct_report["sources"] for u in s.get("listing_urls_checked", [])],
                                        hits=direct_report["candidate_discovery"])
                    elif provider == "local_index":
                        # Current direct observations are already merged. Index
                        # only older public reports to recover overlooked links.
                        value = (_result("completed", "historical_discovery_only",
                                        hits=_local_index(historical_reports, active))
                                 if historical_reports else _result("not_reached", "no_local_discovery_reports"))
                    else:
                        raise ValueError("Unknown local stage")
                except (OSError, ValueError, RuntimeError, sqlite3.Error, ImportError, RecursionError, TypeError, KeyError) as exc:
                    # No credentials, raw response, or exception text in reports.
                    value = _result("unavailable", "stage_failed_" + type(exc).__name__)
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
        direct_path = directory / "direct-report.json"
        final = json.loads(direct_path.read_text(encoding="utf-8")) if direct_path.exists() else report(plan,initial_state(plan),target=target)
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
