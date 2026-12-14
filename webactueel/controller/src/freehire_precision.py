"""Bounded Freehire query vocabulary and private discovery triage.

All decisions are provisional. No provider request, history lookup, official
verification, scoring of candidate fit, or persistent write occurs here.
"""
from __future__ import annotations
from collections import defaultdict
import re
from urllib.parse import urlsplit

from vacature_engine.observations import is_role_specific_vacancy_url
from vacature_ingestion.safe_url import _safe_candidate_url
from vacature_ingestion.normalize import listing_text
from vacature_ingestion.role_scope import imported_scope_review, imported_role_text
from vacature_ingestion.ats_resolver import valid_board_account

LEGACY_TERMS = ("WordPress", "WooCommerce", "Elementor", "Gutenberg", "ACF", "Advanced Custom Fields")
TITLE_QUERY = 'title:WordPress OR title:WooCommerce OR title:Elementor OR title:Gutenberg OR title:"Advanced Custom Fields"'
TITLE_ALIASES = 'title:"WP Developer" OR title:"WP Engineer" OR title:"WP Webmaster" OR title:"Woo Commerce" OR title:"Word Press"'
MATERIAL_QUERY = '"WordPress plugin" OR "WordPress theme" OR "WordPress support" OR "WordPress hosting" OR "WordPress website"'
# Freehire quotes are order-independent AND-of-tokens, not literal phrases.
# import_pages enforces the exact phrase on visible title/description text.
EXACT_ACF_QUERY = '"Advanced Custom Fields"'
TARGETED_TERMS = (TITLE_QUERY, TITLE_ALIASES, EXACT_ACF_QUERY, MATERIAL_QUERY, *LEGACY_TERMS[:-1])
ALLOWED_TERMS = tuple(dict.fromkeys((*LEGACY_TERMS, *TARGETED_TERMS)))
TARGETED_MAX_RECORDS = 100

_ACF_PHRASE = re.compile(r"\badvanced\s+custom\s+fields\b", re.I)


def exact_acf_phrase_match(title, description):
    """Require the contiguous ACF phrase in the title or role-specific text."""
    title_text, _ = listing_text(title)
    visible_body, _ = listing_text(description)
    body_text = imported_role_text(visible_body)
    return bool(_ACF_PHRASE.search(title_text) or _ACF_PHRASE.search(body_text))

_DOMAIN = re.compile(r"\b(?:word\s?press|woo\s?commerce|elementor|gutenberg|advanced custom fields|wp[- ](?:developer|engineer|webmaster))\b", re.I)
_TECH = re.compile(r"\b(?:developers?|engineers?|programmers?|ontwikkelaars?|entwickler|web\s*designers?|webmasters?|technical support|support|qa|testers?|maintenance|architects?|consultants?)\b", re.I)
_PAY = re.compile(r"(?:\b(?:base salary|salary|base pay|compensation|salaris|loon|hourly rate|day rate|tarief|vergoeding|gehalt)\b[^\n]{0,65}\d|(?:€|\$|£|\b(?:EUR|USD|GBP|CAD|AUD)\s*)\s*\d[\d,. ]*|\b\d[\d,. ]*\s*(?:EUR|USD|GBP|CAD|AUD|€|£))", re.I)
_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_TENANT = r"[A-Za-z0-9_.-]{1,81}"

def role_url_keys(value):
    """Use only safe exact URLs and the existing engine's strict ATS role shapes.

    A host, generic careers page, navigation URL, or guessed tenant is never
    identity. EU/global ATS clusters stay separate. These are hints, not
    independently confirmed employer identities.
    """
    url = _safe_candidate_url(value)
    if not url:
        return ()
    u = urlsplit(url)
    host = (u.hostname or "").rstrip(".").casefold()
    if host == "freehire.me" or host.endswith(".freehire.me"):
        return ()
    # The generic URL guard intentionally rejects /apply without an ID
    # query. A recognized ATS exact role ID in its path is also sufficient.
    keys = ["url:" + url] if is_role_specific_vacancy_url(url) else []
    if u.query:
        return tuple(keys)
    path = u.path.rstrip("/")
    region = "eu" if ".eu." in host else "global"
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"}:
        m = re.fullmatch(r"/([A-Za-z0-9_-]{1,81})/jobs/([0-9]+)(?:/apply)?", path)
        if m:
            keys.append("ats:greenhouse:" + region + ":" + m[1] + ":" + m[2])
    elif host in {"jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com"}:
        provider = "ashby" if host == "jobs.ashbyhq.com" else "lever"
        suffix = "application" if provider == "ashby" else "apply"
        m = re.fullmatch(r"/(" + _TENANT + r")/(" + _UUID + r")(?:/" + suffix + r")?", path)
        if m and valid_board_account(provider, m[1]):
            keys.append("ats:" + provider + ":" + region + ":" + m[1] + ":" + m[2].lower())
    elif host == "apply.workable.com":
        m = re.fullmatch(r"/(?:[A-Za-z0-9_-]{1,81}/)?j/([A-Za-z0-9_-]{1,120})(?:/apply)?", path)
        if m:
            keys.append("ats:workable:" + m[1])
    elif host in {"jobs.smartrecruiters.com", "careers.smartrecruiters.com"}:
        m = re.fullmatch(r"/([A-Za-z0-9_-]{1,81})/([1-9][0-9]{0,19})(?:-[A-Za-z0-9_-]+)?", path)
        if m:
            keys.append("ats:smartrecruiters:" + m[1].casefold() + ":" + m[2])
    if keys and "url:" + url not in keys:
        keys.insert(0,"url:" + url)
    return tuple(keys)

def strong_url_keys(urls):
    return {k for u in urls for k in role_url_keys(u)}

def clusters(keysets):
    """Transitive identity components, preserving every input observation."""
    parent = list(range(len(keysets)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    owners = {}
    for i, keys in enumerate(keysets):
        for k in sorted(keys):
            if k in owners:
                a,b = find(i),find(owners[k])
                if a != b:
                    parent[max(a,b)] = min(a,b)
            else:
                owners[k] = i
    groups = defaultdict(list)
    for i in range(len(keysets)):
        groups[find(i)].append(i)
    return list(groups.values())

def _fold(value):
    return " ".join(value.casefold().split()) if isinstance(value,str) else ""

def weak_employer_title(employer,title):
    a,b = _fold(employer),_fold(title)
    return (a,b) if a and b else None

def triage(title, description, *, salary_hint=None, exact_url=False):
    """Prefer material work over boilerplate; do not discard unresolved roles."""
    text, clipped = listing_text(description)
    status = "truncated" if clipped else ("provided_text" if text else "missing_text")
    scope = imported_scope_review(title,text,status)
    title = title if isinstance(title,str) else ""
    title_signal = bool(_DOMAIN.search(title) and _TECH.search(title))
    body = imported_scope_review("",text,status)
    if scope["disposition"] == "excluded_import_scope":
        rank,reason = 3,scope["reason"]
    elif title_signal:
        rank,reason = 0,"explicit_technical_wordpress_title"
    elif body["disposition"] == "detail_candidate":
        rank,reason = 1,"material_wordpress_work_in_listing"
    else:
        rank,reason = 2,"ambiguous_or_missing_material_scope"
    amount_hint = bool(isinstance(salary_hint,dict) and any(
        type(salary_hint.get(k)) in (int,float) and salary_hint[k] > 0
        for k in ("min","max","salary_min","salary_max")))
    pay_hint = amount_hint or bool(_PAY.search(text))
    return {"scope_review":scope,"review_text_status":status,"review_rank":rank,
            "review_reason":reason,"official_url_hint":bool(exact_url),
            "salary_amount_hint":pay_hint,"official_salary_check_required":True,
            "original_publication_verified":False,"remote_verified":False,
            "salary_verified":False,"final_score_authorized":False,
            "disposition":"review_first" if rank < 2 else "retain_for_local_review"}

def review_queue(freehire_rows,direct_rows,*,excluded_history_urls=()):
    """Schedule at most one exact-identity review per component; weak hints stay separate.

    The original reports remain unchanged. No group is a verified role. A
    single official review can resolve multiple copies, but may split them.
    History is compared locally only and is not included in output requests.
    """
    rows=[]
    for i,item in enumerate(freehire_rows):
        keys=strong_url_keys(item["exact_role_url_hints"])
        rows.append({"ref":"freehire:"+str(i),"employer":item.get("employer"),
                     "title":item.get("title"),"keys":keys,
                     "triage":item["review_priority"],"source":"freehire"})
    for i,item in enumerate(direct_rows):
        keys=strong_url_keys((item.get("url"),item.get("apply_url_hint")))
        evidence=item.get("listing_evidence")
        evidence=evidence if isinstance(evidence,dict) else {}
        fields=evidence.get("provider_fields")
        p=triage(item.get("title"),evidence.get("text"),salary_hint=fields,exact_url=bool(keys))
        rows.append({"ref":"registered:"+str(i),"employer":item.get("employer"),
                     "title":item.get("title"),"keys":keys,"triage":p,"source":"registered"})
    history=strong_url_keys(excluded_history_urls)
    def order(row):
        p=row["triage"]
        return (p["review_rank"],0 if p["official_url_hint"] else 1,
                0 if row["source"]=="registered" else 1,
                0 if p["salary_amount_hint"] else 1,row["ref"])
    groups=[]
    weak=defaultdict(list)
    for indexes in clusters([x["keys"] for x in rows]):
        members=[rows[i] for i in indexes]
        selected=min(members,key=order)
        history_hint=any(x["keys"] & history for x in members)
        refs=[x["ref"] for x in members]
        groups.append({"representative":selected["ref"],"members":refs,
                       "priority":selected["triage"],"history_url_match":history_hint,
                       "identity_status":"exact_url_or_ats_hint" if len(refs)>1 else "single_observation",
                       "next_action":"check_history_locally" if history_hint else (
                           "independent_official_role_review" if selected["triage"]["review_rank"]<2 else "local_scope_review"),
                       "verified_count":0,"final_score_authorized":False})
        for k in {weak_employer_title(x["employer"],x["title"]) for x in members} - {None}:
            weak[k].append(selected["ref"])
    groups.sort(key=lambda x:(x["history_url_match"],x["priority"]["review_rank"],
                              not x["priority"]["official_url_hint"],not x["priority"]["salary_amount_hint"],x["representative"]))
    return {"groups":groups,"possible_same_employer_title":[v for v in weak.values() if len(v)>1],
            "observation_count":len(rows),"exact_identity_groups":len(groups),
            "duplicate_review_observations":len(rows)-len(groups),
            "review_first_groups":sum(x["next_action"]=="independent_official_role_review" for x in groups),
            "verified_count":0,"coverage_claim":"partial"}