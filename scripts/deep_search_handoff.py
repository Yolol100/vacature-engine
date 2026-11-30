"""Build a truthful on-demand deep-search handoff from current Register evidence.

Pure stdlib. This module does NOT browse, run Google, visit employers, verify
salary or location, access private CandidateEvidence, or schedule jobs.
The ChatGPT Vacancy Search specialist owns live browser/provider operations.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from vacature_ingestion.source_contract import RETIRED_SOURCE_IDS

_STATES = {"checked_content", "unavailable", "blocked", "not_reached"}
_RANK = {"high": 0, "medium": 1, "low": 2}


def _valid_public_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        item = urlsplit(value)
        hostname = (item.hostname or "").casefold().rstrip(".")
        return (item.scheme == "https" and "." in hostname
                and not (item.username or item.password) and item.port in (None, 443)
                and not hostname.endswith((".local", ".internal", ".localhost", ".test"))
                and hostname not in {"localhost"})
    except ValueError:
        return False


def audit_deep_coverage(
    active_sources: list[dict],
    evidence: list[dict],
    *,
    verified_count: int,
    target_count: int = 5,
    exa_attempted: bool = False,
    exa_unavailable: bool = False,
    chatgpt_web_attempted: bool = False,
    browser_attempted: bool = False,
) -> dict:
    """Audit actual listing/pagination evidence; never infer it from homepages.

    An adapted source, successful HTTP call or search-index hit
    is NOT proof that the source's relevant vacancy listings were exhausted.
    """
    if not isinstance(active_sources, list) or not active_sources:
        raise ValueError("live active source snapshot required")
    if not isinstance(evidence, list):
        raise ValueError("evidence must be a list")
    if type(verified_count) is not int or type(target_count) is not int:
        raise ValueError("counts must be integers")
    if verified_count < 0 or target_count < 1:
        raise ValueError("invalid verified/target count")
    if any(type(x) is not bool for x in
           (exa_attempted, exa_unavailable, chatgpt_web_attempted, browser_attempted)):
        raise ValueError("fallback flags must be boolean")

    sources = {}
    for item in active_sources:
        if not isinstance(item, dict):
            raise ValueError("malformed registry source")
        sid = item.get("source_id")
        if not isinstance(sid, str) or not sid.strip() or sid in sources:
            raise ValueError("missing or duplicate active source_id")
        if item.get("status") != "active":
            raise ValueError("input includes a retired or non-active source")
        sources[sid] = item

    proof = {}
    for item in evidence:
        if not isinstance(item, dict):
            raise ValueError("malformed source evidence")
        sid = item.get("source_id")
        if sid not in sources or sid in proof:
            raise ValueError("duplicate or unknown source evidence")
        status = item.get("status")
        if status not in _STATES:
            raise ValueError("invalid source status")
        proof[sid] = item

    queue = []
    counts = {"fully_scanned": 0, "incomplete_listing": 0,
              "unavailable": 0, "blocked": 0, "not_reached": 0}
    attempted = 0
    retired = sorted(RETIRED_SOURCE_IDS.intersection(sources))
    searchable = len(sources) - len(retired)
    for sid, source in sources.items():
        if sid in RETIRED_SOURCE_IDS:
            continue
        item = proof.get(sid, {})
        status = item.get("status", "not_reached")
        if status != "not_reached":
            attempted += 1
        urls = item.get("listing_urls_checked") or []
        fully_scanned = (
            status == "checked_content"
            and item.get("pagination_complete") is True
            and type(item.get("listing_pages_checked")) is int
            and item["listing_pages_checked"] > 0
            and isinstance(item.get("content_evidence"), str)
            and len(item["content_evidence"].strip()) >= 15
            and isinstance(urls, list)
            and any(_valid_public_url(url) for url in urls)
        )
        if fully_scanned:
            counts["fully_scanned"] += 1
            continue

        status_class = ("incomplete_listing" if status == "checked_content"
                        else status)
        counts[status_class] += 1
        url = source.get("base_url")
        queue.append({
            "source_id": sid,
            "source_type": source.get("source_type", ""),
            "priority": source.get("priority", ""),
            "base_url": url if _valid_public_url(url) else None,
            "status": status_class,
            "reason": item.get("reason") or
                      ("relevant listing pagination or content evidence missing"
                       if status == "checked_content" else "no completed source visit"),
            "next_action": ("find exact employer/tenant job board" if
                            source.get("source_type") == "ats"
                            else "open job categories, filters and all relevant pages"),
        })
    queue.sort(key=lambda x: (_RANK.get(x["priority"], 3),
                              x["status"] != "not_reached", x["source_id"]))
    under_target = verified_count < target_count
    exa_done = exa_attempted or exa_unavailable
    return {
        "schema_version": "1.0",
        "registered_active": len(sources),
        "searchable_active": searchable,
        "retired_provider_source_ids": retired,
        "all_searchable_attempted": bool(searchable) and attempted == searchable,
        "attempted_sources": attempted,
        "all_registered_attempted": attempted == len(sources),
        "listing_scanned_completely": counts["fully_scanned"],
        "source_status_counts": counts,
        "coverage_claim": "complete" if searchable and not queue else "partial",
        "verified_count": verified_count,
        "target_count": target_count,
        "exa_fallback_status": ("attempted" if exa_attempted else
                                "unavailable" if exa_unavailable else "not_run"),
        "chatgpt_web_fallback_required": under_target and exa_done,
        "chatgpt_web_fallback_status": ("attempted" if chatgpt_web_attempted else "not_run"),
        "browser_fallback_required": under_target and chatgpt_web_attempted,
        "browser_fallback_status": ("attempted" if browser_attempted else "not_run"),
        "browser_route_note": (
            "Chat-mode Browser connector reads tabs only; use supported public "
            "web search/open/click, or Cloud Browser in Work when available."
        ),
        "next_source_queue": queue,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline audited source continuation plan")
    parser.add_argument("--active", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--verified", type=int, default=0)
    parser.add_argument("--target", type=int, default=5)
    parser.add_argument("--exa-attempted", action="store_true")
    parser.add_argument("--exa-unavailable", action="store_true")
    parser.add_argument("--chatgpt-web-attempted", action="store_true")
    parser.add_argument("--browser-attempted", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    opts = parser.parse_args()
    result = audit_deep_coverage(
        json.loads(opts.active.read_text(encoding="utf-8")),
        json.loads(opts.ledger.read_text(encoding="utf-8")),
        verified_count=opts.verified, target_count=opts.target,
        exa_attempted=opts.exa_attempted,
        exa_unavailable=opts.exa_unavailable,
        chatgpt_web_attempted=opts.chatgpt_web_attempted,
        browser_attempted=opts.browser_attempted,
    )
    opts.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items()
                      if k != "next_source_queue"}, sort_keys=True))


if __name__ == "__main__":
    main()
