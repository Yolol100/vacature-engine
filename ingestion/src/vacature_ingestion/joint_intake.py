"""Read-only combined search intake. Discovery is not final verification."""
from collections import Counter
from .vacancy_review_policy import review_listing
from .source_batch import is_marketplace

def evaluate_routes(routes, *, prior_ids=()):
    seen=set()
    results={}
    for name,items in routes.items():
        counts=Counter()
        accepted=[]
        for item in items:
            url=item.get("url") or item.get("official_role_url") or ""
            if not url or url in seen:
                counts["duplicate_or_missing_url"]+=1
                continue
            seen.add(url)
            # Never promote a search hit into first-party evidence.
            data={**item,"official_role_url":url}
            if not data.get("source_official"):
                data["publication_date"]=None
                data["publication_evidence"]=None
            outcome=review_listing(data,prior_ids=prior_ids)
            if outcome["status"]=="verified":
                accepted.append({"url":url,"salary_status":outcome["salary_status"]})
            else:
                counts[outcome["reason"]]+=1
        results[name]={"input":len(items),"reasons":dict(counts),"verified":accepted,
                       "SALARY_UNKNOWN":sum(x["salary_status"]=="SALARY_UNKNOWN" for x in accepted),
                       "marketplace_output":sum(is_marketplace(x["url"]) for x in accepted)}
    return results

def dry_run_lifecycle(assessment):
    if assessment.get("status")!="verified":
        return {"register_before":"not_registered","register_after":"not_registered",
                "packet":None,"send_allowed":False,"followup":None}
    return {"register_before":"verified","register_after":"draft_prepared_local_only",
            "packet":{"status":"DRAFT_ONLY","facts":"verified_only"},
            "send_allowed":False,
            "followup":{"status":"SIMULATED_NOT_SCHEDULED"}}

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]