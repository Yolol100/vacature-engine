"""Bounded, discovery-only transfer from the trusted controller to offline review.

The controller owns network access. The worker only imports JSON bound to
the exact external query plan, through the existing private file boundary.
A digest is an integrity binding, not an authorization or signature.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .provider_chain import searxng_search, _public_url
from .source_batch import atomic_json, digest, textval

MAX_FILE_BYTES = 1_048_576
MAX_HITS = 400
ENGINE = "bing"
PORT = 18080


def _plan_queries(plan):
    from vacature_engine.current_search_policy import V5_PROFILE
    from .current_discovery import _search_plan_policy
    active_digest = digest(_search_plan_policy(V5_PROFILE, target=5, data_only=True))
    if (not isinstance(plan, dict)
            or plan.get("policy_revision") == V5_PROFILE["vacancy_policy_revision"]
            or plan.get("config_snapshot_sha256") == active_digest
            or plan.get("schema") != "current-external-discovery-plan.v1"
            or plan.get("status") != "external_requested_not_run"
            or plan.get("external_required") is not True
            or plan.get("searxng_execution") != "trusted_controller_only"
            or plan.get("searxng_local_endpoint") != "http://127.0.0.1:18080/search"
            or plan.get("paid_api_allowed") is not False):
        raise ValueError("Current controller-owned external plan required")
    entries = plan.get("queries")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 8:
        raise ValueError("Bounded query batch required")
    queries = [x.get("query") if isinstance(x, dict) else None for x in entries]
    if (any(not isinstance(q, str) or not 3 <= len(q) <= 300 or "!" in q
            or any(ord(c) < 32 for c in q) for q in queries)
            or len(set(queries)) != len(queries)):
        raise ValueError("Invalid public search queries")
    # No private input, arbitrary endpoints, account data, or injected reader.
    from .current_discovery import QUERY_ROUNDS
    index = plan.get("round_index")
    if type(index) is not int or not 0 <= index < len(QUERY_ROUNDS) or tuple(queries) != QUERY_ROUNDS[index]:
        raise ValueError("Only exact fixed public query round permitted")
    return queries


def collect(plan):
    """Run only in the trusted controller. No worker-side network call."""
    queries = _plan_queries(plan)
    result = searxng_search(queries, PORT, [ENGINE], timeout=8, min_interval=1.0)
    hits = []
    seen = set()
    for hit in result["hits"]:
        url = _public_url(hit.get("url"))
        title = textval(hit.get("title"), 240)
        if not url or not title or url in seen:
            continue
        seen.add(url)
        hits.append({"url": url, "title": title, "snippet": textval(hit.get("snippet"), 1000)})
        if len(hits) == MAX_HITS:
            break
    return {"schema": "controller-searxng-handoff.v1", "plan_sha256": digest(plan),
            "engine": ENGINE, "status": result["status"], "reason": result["reason"],
            "attempted_queries": list(dict.fromkeys(result["queries"])), "hits": hits}


def import_handoff(plan, handoff, *, registered_role_urls, prior_role_urls,
                   seen_external_urls, blocked_route_prefixes=()):
    """Pure offline importer; never treats snippets as verified evidence."""
    from .current_discovery import prepare_external_hits
    from .role_scope import imported_scope_review
    planned = _plan_queries(plan)
    if (not isinstance(handoff, dict) or set(handoff) != {"schema", "plan_sha256", "engine",
            "status", "reason", "attempted_queries", "hits"}
            or handoff["schema"] != "controller-searxng-handoff.v1"
            or handoff["plan_sha256"] != digest(plan) or handoff["engine"] != ENGINE
            or handoff["status"] not in {"completed", "partial", "blocked", "unavailable"}
            or not isinstance(handoff["reason"], str) or len(handoff["reason"]) > 180):
        raise ValueError("Invalid controller handoff binding")
    attempted = handoff["attempted_queries"]
    hits = handoff["hits"]
    if (not isinstance(attempted, list) or len(attempted) > len(planned)
            or attempted != planned[:len(attempted)]
            or (handoff["status"] == "completed" and attempted != planned)
            or not isinstance(hits, list) or len(hits) > MAX_HITS
            or (hits and not attempted)):
        raise ValueError("Invalid bounded controller outcome")
    for hit in hits:
        if (not isinstance(hit, dict) or set(hit) != {"url", "title", "snippet"}
                or _public_url(hit["url"]) != hit["url"]
                or not isinstance(hit["title"], str) or not 1 <= len(hit["title"]) <= 240
                or not isinstance(hit["snippet"], str) or len(hit["snippet"]) > 1000):
            raise ValueError("Invalid discovery-only hit")
    candidates, held = [], []
    for hit in hits:
        page = {"visible_text": hit["title"] + "\n" + hit["snippet"]}
        scope = imported_scope_review(hit["title"], hit["snippet"], "summary_only")
        if not scope["automatic_detail_candidate"]:
            held.append({**hit, "reason": scope["reason"]})
        else:
            candidates.append(hit)
    result = prepare_external_hits(candidates, registered_role_urls=registered_role_urls,
        prior_role_urls=prior_role_urls, seen_external_urls=seen_external_urls,
        blocked_route_prefixes=blocked_route_prefixes)
    result["held_discovery_only"] = held
    result["provider_status"] = handoff["status"]
    result["provider_reason"] = handoff["reason"]
    result["controller_plan_sha256"] = handoff["plan_sha256"]
    return result


def load(path):
    with Path(path).open("rb") as handle:
        raw = handle.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("Handoff file exceeds response limit")
    return json.loads(raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["collect", "import"])
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    data = load(args.input)
    result = collect(data) if args.phase == "collect" else import_handoff(**data)
    if len(json.dumps(result, ensure_ascii=False).encode()) > MAX_FILE_BYTES:
        raise ValueError("Handoff output exceeds response limit")
    atomic_json(args.out, result)
    print(json.dumps({"schema": result.get("schema"), "status": result.get("status"),
                      "hits": len(result.get("hits", [])), "queue": len(result.get("queue", [])),
                      "verified_count": 0, "register_writes": 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
