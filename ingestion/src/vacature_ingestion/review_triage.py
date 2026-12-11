"""Pure discovery triage: no generated facts, no final matches, no public history."""
import re
from collections import Counter
from datetime import datetime, timezone, date
from urllib.parse import urlsplit
from vacature_engine.observations import normalize_canonical_url, is_role_specific_vacancy_url
from vacature_ingestion.source_batch import job_key, safe_url, StopScan

WP = re.compile(r"\b(?:word\s?press|woocommerce|elementor|gutenberg|acf|wp[- ](?:developer|engineer))\b",re.I)
TRACK = ("url","apply_url_hint","canonical_url","official_url")
def identities(row):
    result=set()
    for field in TRACK:
        raw=row.get(field)
        if not isinstance(raw,str):continue
        try:safe_url(raw)
        except StopScan:continue
        url=normalize_canonical_url(raw)
        if not url:continue
        # Do not treat a generic ATS tenant page as a specific role.
        key=job_key({"url":url,"title":str(row.get("title") or "")})
        if key[0]!="url_title":
            result.add(key)
        elif is_role_specific_vacancy_url(url):
            host=urlsplit(url).hostname
            if host in {"jobs.lever.co","jobs.eu.lever.co","boards.greenhouse.io",
                        "job-boards.greenhouse.io","jobs.ashbyhq.com","apply.workable.com"}:
                continue
            result.add(("exact_url",url))
    return result

def fold(x):
    return re.sub(r"[\W_]+"," ",str(x or "").casefold()).strip()

def hint_date(v):
    try:
        s=str(v)
        if re.fullmatch(r"\d{10}",s):
            return datetime.fromtimestamp(int(s),timezone.utc).date()
        return date.fromisoformat(s[:10])
    except (ValueError,OverflowError,OSError):
        return None

def triage(rows,history,today):
    known=set()
    weak=set()
    for h in history:
        known |= identities(h)
        if fold(h.get("employer")) and fold(h.get("title")):
            weak.add((fold(h["employer"]),fold(h["title"])))
    seen=set()
    queues=[]
    for row in rows:
        ids=identities(row)
        matched=bool(ids&known)
        duplicate=bool(ids&seen)
        seen |= ids
        label=("excluded_exact_history" if matched else "duplicate_exact_role" if duplicate
               else "pending_official_review")
        title=str(row.get("title") or "")
        loc=str(row.get("location_hint") or "")
        sal=str(row.get("salary_hint") or "")
        posted=hint_date(row.get("provider_date"))
        hints=[]
        if (fold(row.get("employer")),fold(title)) in weak and not matched:
            hints.append("possible_prior_role_requires_review")
        if posted is not None and not 0<=(today-posted).days<=14:
            hints.append("provider_date_outside_window_not_official")
        if row.get("shopify_mentioned") is True:
            hints.append("possible_shopify_scope")
        if re.search(r"\b(?:on[- ]?site|hybrid|us.only|usa.only|philippines|thailand|vietnam)\b",loc,re.I):
            hints.append("location_restriction_hint")
        # Scores order review; they can never approve or reject on hint evidence.
        priority=(4*bool(WP.search(title))+2*bool(sal.strip())
                   +2*bool(re.search(r"\b(?:remote|worldwide|netherlands|europe)\b",loc,re.I))
                   +2*bool(posted is not None and 0<=(today-posted).days<=14)
                   -2*len(hints))
        queues.append({"identity":row.get("identity"),"title":title,
                       "employer":row.get("employer"),"url":row.get("url"),
                       "apply_url_hint":row.get("apply_url_hint"),"salary_hint":sal,
                       "location_hint":loc,"provider_date":row.get("provider_date"),
                       "priority":priority,"status":label,"hints":hints,
                       "verified":False})
    queues.sort(key=lambda r:(r["status"]!="pending_official_review",-r["priority"],r["title"]))
    return {"counts":dict(Counter(r["status"] for r in queues)),
            "history_identity_count":len(known),"verified_count":0,"queue":queues}
