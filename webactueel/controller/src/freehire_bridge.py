"""Private controller adapter for Freehire's native Job/SearchPage contract.

No network, scheduler, registration, external AI, credentials, or writes.
Native Freehire handles acquisition/search. This adapter only prepares manual
queries, converts returned records into *provisional* observations, and
deduplicates exact historical roles. The retained specialist validator, not a
provider hint, owns verified status.
"""
from __future__ import annotations
import argparse
import json
import sys
from urllib.parse import urlencode, urlsplit
from vacature_engine.current_search_policy import current_scope
from vacature_engine.observations import is_role_specific_vacancy_url
from vacature_ingestion.safe_url import _safe_candidate_url
from vacature_ingestion.role_scope import imported_scope_review

TERMS = ("WordPress", "WooCommerce", "Elementor", "Gutenberg", "ACF", "Advanced Custom Fields")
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

def search_plan(config, *, offset=0, limit=100):
    """Search hints only. No prefilter using ambiguous currency/period/salary."""
    days = _config(config)
    if type(offset) is not int or type(limit) is not int or not (1 <= limit <= 100 and 0 <= offset and offset + limit <= MAX_WINDOW):
        raise ValueError("invalid pagination window")
    queries=[]
    for term in TERMS:
        params={"q":term,"countries":"NL","regions":"eu,global","work_mode":"remote",
                "posted_within_days":days,"sort":"posted_at","order":"desc","limit":limit,"offset":offset}
        queries.append({"method":"GET","path":PATH,"params":params,
                        "relative_url":PATH+"?"+urlencode(params)})
    return {"mode":"manual_discovery_only","queries":queries,"verified_count":0}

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
    role_urls=[u for u in urls if is_role_specific_vacancy_url(u)]
    desc=job.get("description") or job.get("blurb") or ""
    if not isinstance(desc,str):
        raise ValueError("invalid listing text")
    salary_hint,salary_source=_provider_salary_hint(job)
    source=job.get("source")
    external=job.get("external_id")
    identities=["freehire:"+slug]+(["provider:"+source+":"+external] if isinstance(source,str) and source and isinstance(external,str) and external else [])
    return {"identity":identities[0],"identity_keys":identities,"title":title,"employer":job.get("company"),
            "provider_urls":urls,"provider_navigation_urls":navigation_urls,
            "exact_role_url_hints":role_urls,"canonical_url_hint":next(iter(role_urls),None),
            "official_role_lookup_required":not bool(role_urls),
            "history_check_pending":True,
            "provider_posted_at":job.get("posted_at"),"provider_salary":salary_hint,"provider_salary_source":salary_source,
            "provider_work_mode":job.get("work_mode"),"provider_countries":job.get("countries"),
            "provider_regions":job.get("regions"),"provider_closed_at":job.get("closed_at"),
            "provider_reality":job.get("reality"),"provider_ghost":job.get("ghost"),
            "description":desc,"scope_review":imported_scope_review(title,desc,"provided_text" if desc else "missing_text"),
            "original_publication_verified":False,"remote_verified":False,"salary_verified":False,
            "verification_status":"discovery_only","final_score_authorized":False}

def import_pages(pages, config, *, excluded_history_urls=()):
    """Bind page metadata and merge repeated search hits, never claim coverage."""
    _config(config)
    if not isinstance(pages,list) or not pages:
        raise ValueError("at least one returned search page required")
    if not isinstance(excluded_history_urls,(list,tuple,set)):
        raise ValueError("excluded history must be supplied privately by controller")
    history={u for x in excluded_history_urls if (u:=_url(x))}
    items=[]
    identity_index={}
    history_matches=0
    duplicate_matches=0
    invalid_records=0
    receipts=[]
    for page in pages:
        if not isinstance(page,dict) or page.get("query") not in TERMS:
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
            if any(x in history for x in item["exact_role_url_hints"]):
                history_matches+=1
                continue
            keys=item["identity_keys"]+["url:"+x for x in item["exact_role_url_hints"]]
            # Do not merge separate role IDs only by employer/title.
            found=next((identity_index[k] for k in keys if k in identity_index),None)
            if found is not None:
                duplicate_matches+=1
                for k in keys:
                    identity_index.setdefault(k,found)
                continue
            idx=len(items)
            for k in keys: identity_index[k]=idx
            items.append(item)
    return {"status":"discovery_only","coverage_claim":"partial","verified_count":0,
            "candidates":items,"page_receipts":receipts,"duplicate_observations":duplicate_matches,
            "excluded_history_observations":history_matches,"invalid_records":invalid_records}

def specialist_review(*args,**kwargs):
    """Exact existing private specialist contract; caller supplies approved evidence.
    This is intentionally not exposed as a CLI operation over discovery JSON.
    """
    from vacature_ingestion.final_review import validate_assessment
    return validate_assessment(*args,**kwargs)

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("plan","import"))
    args=parser.parse_args(argv)
    value=json.load(sys.stdin)
    result=search_plan(value["config"],offset=value.get("offset",0),limit=value.get("limit",100)) if args.action=="plan" else import_pages(value["pages"],value["config"],excluded_history_urls=value.get("excluded_history_urls",[]))
    json.dump(result,sys.stdout,ensure_ascii=False)
    sys.stdout.write("\n")

if __name__=="__main__":
    main()
