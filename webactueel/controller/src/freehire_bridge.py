"""Private controller adapter for Freehire's native Job/SearchPage contract.

No network, scheduler, registration, external AI, credentials, or writes.
Native Freehire handles acquisition/search. This adapter only prepares manual
queries, converts returned records into *provisional* observations, and
deduplicates exact historical roles. The retained specialist validator, not a
provider hint, owns verified status.
"""
from __future__ import annotations
import argparse
import hashlib
import hmac
import json
import sys
from urllib.parse import urlencode, urlsplit
from vacature_engine.current_search_policy import current_scope
from vacature_ingestion.safe_url import _safe_candidate_url
from freehire_precision import (LEGACY_TERMS, TARGETED_TERMS, ALLOWED_TERMS, TARGETED_MAX_RECORDS,
                                EXACT_ACF_QUERY, exact_acf_phrase_match,
                                strong_url_keys, role_url_keys, clusters, triage, review_queue)

TERMS = LEGACY_TERMS
PATH = "/api/v1/jobs/search"
MAX_WINDOW = 10000

def _config(config):
    if not isinstance(config, dict) or not current_scope(config):
        raise ValueError("current high-income NL policy required")
    if config.get("target_role_families") != "wordpress_ecosystem":
        raise ValueError("current WordPress scope required")
    days = int(config["max_posting_age_days"])
    if not 1 <= days <= 14:
        raise ValueError("invalid original publication window")
    floor = float(config["min_monthly_salary_eur"])
    if not 0 < floor < float("inf"):
        raise ValueError("invalid salary floor")
    return days

def search_plan(config, *, offset=0, limit=None, profile="legacy"):
    """Search hints only. No prefilter using ambiguous currency/period/salary."""
    days = _config(config)
    if profile not in ("legacy","targeted"):
        raise ValueError("unknown search profile")
    if limit is None:
        limit = 20 if profile=="targeted" else 100
    if profile=="targeted" and (type(limit) is not int or type(offset) is not int
            or not 1<=limit<=20 or not 0<=offset<=TARGETED_MAX_RECORDS-limit):
        raise ValueError("targeted page budget exceeded")
    if type(offset) is not int or type(limit) is not int or not (1 <= limit <= 100 and 0 <= offset and offset + limit <= MAX_WINDOW):
        raise ValueError("invalid pagination window")
    queries=[]
    for term in (TARGETED_TERMS if profile=="targeted" else TERMS):
        params={"q":term,"countries":"NL","regions":"eu,global","work_mode":"remote",
                "posted_within_days":days,"sort":"posted_at","order":"desc","limit":limit,"offset":offset}
        queries.append({"method":"GET","path":PATH,"params":params,
                        "relative_url":PATH+"?"+urlencode(params)})
    return {"mode":"manual_discovery_only","profile":profile,"queries":queries,
            "per_query_record_cap":TARGETED_MAX_RECORDS if profile=="targeted" else MAX_WINDOW,
            "coverage_claim":"partial","verified_count":0}

def _url(value):
    return _safe_candidate_url(value)

def _freehire_navigation_url(url):
    """Hosted provider URLs are not employer/ATS identity or official evidence.

    Freehire's guest API deliberately masks original links. Keep its navigation
    URL for the user's own use; never resolve it to obtain restricted fields.
    """
    host = (urlsplit(url).hostname or "").rstrip(".").casefold()
    return host == "freehire.me" or host.endswith(".freehire.me")

def _provider_salary_hint(job):
    """Retain native detail or search-enrichment evidence, never a verified salary."""
    detail=job.get("salary")
    if isinstance(detail,dict) and detail:
        return detail, "detail_salary"
    enrichment=job.get("enrichment")
    if isinstance(enrichment,dict):
        fields=("salary_min","salary_max","salary_currency","salary_period")
        hint={k:enrichment[k] for k in fields if k in enrichment and enrichment[k] is not None}
        if hint:
            return hint, "search_enrichment"
    return None, None

def _record(job):
    if not isinstance(job,dict):
        raise ValueError("invalid Freehire Job")
    slug=job.get("public_slug")
    title=job.get("title")
    if not isinstance(slug,str) or not slug.strip() or not isinstance(title,str) or not title.strip():
        raise ValueError("missing stable Freehire job identity")
    all_urls=list(dict.fromkeys(x for x in (_url(job.get(k)) for k in ("url","source_url","apply_url")) if x))
    navigation_urls=[u for u in all_urls if _freehire_navigation_url(u)]
    urls=[u for u in all_urls if not _freehire_navigation_url(u)]
    role_urls=[u for u in urls if role_url_keys(u)]
    desc=job.get("description") or job.get("blurb") or ""
    if not isinstance(desc,str):
        raise ValueError("invalid listing text")
    salary_hint,salary_source=_provider_salary_hint(job)
    source=job.get("source")
    external=job.get("external_id")
    # Bare provider IDs may be reused across tenants. Do not merge them
    # unless the provider supplies a stable company namespace.
    tenant=job.get("company_slug")
    identities=["freehire:"+slug]
    if all(isinstance(x,str) and x for x in (source,tenant,external)):
        identities.append("provider:"+json.dumps([source,tenant,external],ensure_ascii=False,separators=(",",":")))
    priority=triage(title,desc,salary_hint=salary_hint,exact_url=bool(strong_url_keys(role_urls)))
    return {"identity":identities[0],"identity_keys":identities,"title":title,"employer":job.get("company"),
            "provider_urls":urls,"provider_navigation_urls":navigation_urls,
            "exact_role_url_hints":role_urls,"canonical_url_hint":next(iter(role_urls),None),
            "official_role_lookup_required":not bool(role_urls),
            "history_check_pending":True,
            "provider_posted_at":job.get("posted_at"),"provider_salary":salary_hint,"provider_salary_source":salary_source,
            "provider_work_mode":job.get("work_mode"),"provider_countries":job.get("countries"),
            "provider_regions":job.get("regions"),"provider_closed_at":job.get("closed_at"),
            "provider_reality":job.get("reality"),"provider_ghost":job.get("ghost"),
            "description":desc,"scope_review":priority["scope_review"],"review_priority":priority,
            "provider_source":source,"provider_external_id":external,
            "original_publication_verified":False,"remote_verified":False,"salary_verified":False,
            "verification_status":"discovery_only","final_score_authorized":False}

def import_pages(pages, config, *, excluded_history_urls=()):
    """Bind page metadata and merge repeated search hits, never claim coverage."""
    _config(config)
    if not isinstance(pages,list) or not pages:
        raise ValueError("at least one returned search page required")
    if not isinstance(excluded_history_urls,(list,tuple,set)):
        raise ValueError("excluded history must be supplied privately by controller")
    history=strong_url_keys(excluded_history_urls)
    observations=[]
    history_matches=0
    duplicate_matches=0
    invalid_records=0
    exact_phrase_rejected=0
    receipts=[]
    for page in pages:
        if not isinstance(page,dict) or page.get("query") not in ALLOWED_TERMS:
            raise ValueError("page not bound to a planned query")
        response=page.get("response")
        if not isinstance(response,dict) or not isinstance(response.get("data"),list) or not isinstance(response.get("meta"),dict):
            raise ValueError("invalid Freehire JobSearchPage")
        meta=response["meta"]
        offset,limit,total=(meta.get(k) for k in ("offset","limit","total"))
        if any(type(x) is not int for x in (offset,limit,total)) or not 0<=offset<MAX_WINDOW or not 1<=limit<=100 or offset+limit>MAX_WINDOW or total<0 or len(response["data"])>limit:
            raise ValueError("invalid returned pagination metadata")
        unknown_end=bool(meta.get("total_is_lower_bound") or meta.get("ignored_params") or meta.get("ignored_values"))
        next_offset=offset+len(response["data"])
        terminal=not unknown_end and next_offset>=total
        receipts.append({"query":page["query"],"offset":offset,"limit":limit,"total":total,
                         "returned":len(response["data"]),"provider_terminal_hint":terminal,
                         "next_offset":None if terminal or not response["data"] or offset+limit>=MAX_WINDOW else offset+limit,
                         "unproven_end":unknown_end or (not terminal and (not response["data"] or offset+limit>=MAX_WINDOW))})
        for raw in response["data"]:
            try:
                item=_record(raw)
            except ValueError:
                invalid_records+=1
                continue
            if page["query"] == EXACT_ACF_QUERY and not exact_acf_phrase_match(item["title"], item["description"]):
                exact_phrase_rejected+=1
                continue
            item["discovery_query"]=page["query"]
            observations.append(item)
    keysets=[set(item["identity_keys"]) | strong_url_keys(item["exact_role_url_hints"]) for item in observations]
    items=[]
    for group in clusters(keysets):
        duplicate_matches+=len(group)-1
        if any(keysets[i] & history for i in group):
            history_matches+=len(group)
            continue
        # Prefer the richest relevant observation; never blend salary/date/
        # geography facts from separate provider copies.
        i=min(group,key=lambda i:(observations[i]["review_priority"]["review_rank"],
                                 not observations[i]["review_priority"]["official_url_hint"],
                                 not observations[i]["review_priority"]["salary_amount_hint"],i))
        item=dict(observations[i])
        item["identity_keys"]=sorted({k for n in group for k in observations[n]["identity_keys"]})
        item["exact_role_url_hints"]=list(dict.fromkeys(u for n in group for u in observations[n]["exact_role_url_hints"]))
        item["observation_count"]=len(group)
        item["related_observations"]=[observations[n] for n in group if n!=i]
        items.append(item)
    return {"status":"discovery_only","coverage_claim":"partial","verified_count":0,
            "candidates":items,"page_receipts":receipts,"duplicate_observations":duplicate_matches,
            "excluded_history_observations":history_matches,"invalid_records":invalid_records,
            "exact_phrase_rejected":exact_phrase_rejected}

def combine_discovery(pages, config, *, registered_report_json, registered_report_sha256,
                      excluded_history_urls=()):
    """Keep the existing authorized direct-source report alongside Freehire.

    The private caller obtains the existing report with its trusted receipt.
    Hash equality establishes exact bytes, not authorization or freshness.
    No source requests, inferred employer aliases, report mutations, new
    registry, or promotion of provider records to final review occur here.
    """
    if not isinstance(registered_report_json,str):
        raise ValueError("registered report JSON required")
    raw=registered_report_json.encode("utf-8")
    if len(raw)>32*1024*1024 or not isinstance(registered_report_sha256,str) or len(registered_report_sha256)!=64 or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),registered_report_sha256):
        raise ValueError("registered report hash mismatch")
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError("duplicate report key")
            result[key]=value
        return result
    registered=json.loads(raw,object_pairs_hook=unique)
    if (not isinstance(registered,dict) or registered.get("schema_version")!="2.1"
            or type(registered.get("verified_count")) is not int or registered["verified_count"]!=0
            or registered.get("shortlist")!=[] or registered.get("coverage_claim")!="partial"
            or registered.get("review_complete") is not False
            or type(registered.get("register_writes")) is not int or registered["register_writes"]!=0
            or type(registered.get("external_submissions")) is not int or registered["external_submissions"]!=0
            or not isinstance(registered.get("sources"),list)
            or not isinstance(registered.get("active_source_ids"),list)
            or not isinstance(registered.get("candidate_discovery"),list)):
        raise ValueError("original unverified discovery report required")
    active=registered["active_source_ids"]
    if any(not isinstance(x,str) or not x for x in active) or len(set(active))!=len(active):
        raise ValueError("invalid registered source identities")
    rows=registered["sources"]
    if (any(not isinstance(x,dict) or not isinstance(x.get("source_id"),str) for x in rows)
            or len(rows)!=len(active) or {x["source_id"] for x in rows}!=set(active)):
        raise ValueError("registered source receipts do not match")
    direct_rows=registered["candidate_discovery"]
    if any(not isinstance(x,dict) or not isinstance(x.get("source_ids"),list)
           or not x["source_ids"] or any(not isinstance(s,str) or s not in active for s in x["source_ids"])
           or not isinstance(x.get("title"),str) or not x["title"].strip()
           or not _url(x.get("url")) for x in direct_rows):
        raise ValueError("invalid registered observations")
    freehire=import_pages(pages,config,excluded_history_urls=excluded_history_urls)
    by_url={}
    for i,row in enumerate(direct_rows):
        for key in strong_url_keys((row.get("url"),row.get("apply_url_hint"))):
            by_url.setdefault(key,set()).add(i)
    overlaps=[]
    for item in freehire["candidates"]:
        matches=sorted({i for key in strong_url_keys(item["exact_role_url_hints"]) for i in by_url.get(key,())})
        if matches:
            overlaps.append({"freehire_identity":item["identity"],"registered_candidate_indices":matches,
                             "status":"same_url_hint_not_verified_identity"})
    return {**freehire,"registered_discovery":registered,
            "registered_report_sha256":registered_report_sha256,
            "registered_source_count":len(active),"registered_candidate_count":len(direct_rows),
            "cross_source_url_hints":overlaps,
            "review_queue":review_queue(freehire["candidates"],direct_rows,excluded_history_urls=excluded_history_urls),
            "combined_review_required":True,"independent_history_review_required":True,
            "coverage_claim":"partial","verified_count":0,"final_score_authorized":False}

def specialist_review(*args,**kwargs):
    """Exact existing private specialist contract; caller supplies approved evidence.
    This is intentionally not exposed as a CLI operation over discovery JSON.
    """
    from vacature_ingestion.final_review import validate_assessment
    return validate_assessment(*args,**kwargs)

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("plan","import","combine"))
    args=parser.parse_args(argv)
    value=json.load(sys.stdin)
    if args.action=="plan":
        result=search_plan(value["config"],offset=value.get("offset",0),limit=value.get("limit"),profile=value.get("profile","legacy"))
    elif args.action=="combine":
        result=combine_discovery(value["pages"],value["config"],
            registered_report_json=value["registered_report_json"],
            registered_report_sha256=value["registered_report_sha256"],
            excluded_history_urls=value.get("excluded_history_urls",[]))
    else:
        result=import_pages(value["pages"],value["config"],excluded_history_urls=value.get("excluded_history_urls",[]))
    json.dump(result,sys.stdout,ensure_ascii=False)
    sys.stdout.write("\n")

if __name__=="__main__":
    main()
