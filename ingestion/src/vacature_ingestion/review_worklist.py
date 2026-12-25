"""Proof-first review queue; no final match inferred from unverified hints."""
from __future__ import annotations
import math
import re
from collections import Counter
from datetime import date
from urllib.parse import urlsplit
from vacature_engine.observations import is_role_specific_vacancy_url
from .source_batch import safe_url, StopScan, job_key
from .board_ats_discovery import _authorized_board_role

SUPPORTED_ATS={"greenhouse","lever","workable","ashby"}
def _safe(url):
    try:return safe_url(url)
    except (StopScan,ValueError,TypeError):return None

def exact_route(row,plan,checkpoint,approved_detail_ids,approved_board_ids):
    """Authority comes from live-approved sources and actual listing provenance."""
    u=_safe(row.get("url"))
    if u is None:return None
    sources={s["source_id"]:s for s in plan["sources"] if s["status"]=="active"}
    ids=set(row.get("source_ids",[])) & sources.keys()
    active=set(sources)
    for task in plan["tasks"]:
        ts=checkpoint["tasks"].get(task["task_id"],{})
        if not any(p.get("listing_content") is True for p in ts.get("pages",[])):continue
        if not any(c.get("identity")==row.get("identity") and c.get("url")==row["url"] for c in ts.get("candidates",[])):continue
        for sid in sorted(ids & set(task["source_ids"]) & set(approved_detail_ids)):
            source=sources[sid]
            if source.get("source_type")!="employer_direct":continue
            kind=task["kind"]
            if kind in SUPPORTED_ATS and row.get("provider")==kind:
                key=job_key({"url":row["url"],"title":str(row.get("title",""))})
                if key[0]!=kind:continue
                if kind!="workable":
                    base=task["base_url"].rstrip("/").split("/")
                    account=base[-2] if kind=="greenhouse" else base[-1]
                    if len(key)!=4 or key[2].casefold()!=account.casefold():continue
                # Workable shortcodes are not tenants; their membership in
                # the checked employer widget is the stronger authority.
                return {"kind":"official_detail","url":row["url"],"source_id":sid}
            if kind=="html":
                base=_safe(source.get("base_url"))
                if base is None or u.hostname!=base.hostname:continue
                bp=base.path.rstrip("/")
                if not bp or not u.path.rstrip("/").startswith(bp+"/"):continue
                if not is_role_specific_vacancy_url(row["url"]):continue
                if u.query or u.path.rstrip("/").endswith(("/apply","/application")):continue
                return {"kind":"official_detail","url":row["url"],"source_id":sid}
        for sid in sorted(ids & set(task["source_ids"]) & set(approved_board_ids)):
            board=_authorized_board_role({"source_id":sid,"url":row["url"]},active)
            if board and all(isinstance(row.get(k),str) and row[k].strip() for k in ("title","employer")):
                return {"kind":"board_hint","url":board,"source_id":sid}
    return None

def _visible_lines(text):
    return [" ".join(s.split()) for s in text.splitlines() if s.strip()]

def explicit_role_region_exclusion(observation):
    """Recognize narrowly specified mandatory applicant geography in the
    exact role's visible location block. Never infer from time zones, a
    company address, a board hint, or an employer-wide description.
    """
    if observation.get("authorized_exact_role") is not True or observation.get("visible_text_cap_reached") is not False:
        return None
    title=observation.get("title")
    employer=observation.get("employer")
    text=observation.get("visible_text")
    if not all(isinstance(x,str) and x.strip() for x in (title,employer,text)):
        return None
    lines=_visible_lines(text)
    title=" ".join(title.split()).casefold()
    indexes=[i for i,l in enumerate(lines[:20]) if l.casefold()==title]
    if not indexes or not any(employer.casefold() in l.casefold() for l in lines[:5]):
        return None
    locations=[i for i,l in enumerate(lines[:24]) if l.casefold()=="location:" and 0<i-indexes[0]<=8]
    if len(locations)!=1:return None
    i=locations[0]
    block=" ".join(lines[i+1:i+4])
    # A conservative exact phrase with a required geography, not "US hours".
    m=re.match(r"^remote\s*[-—–]\s*United States\s+Pacific, Mountain, and Central Time zones \(Open to all applicants within Pacific, Mountain, or Central time zones located within the United States\)(?:\s|$)",block,re.I)
    if not m:return None
    # Any explicit counterevidence stays with the specialist.
    if re.search(r"\b(?:Netherlands|Nederland|worldwide|work from anywhere|global applicants|international applicants)\b",text,re.I):
        return None
    return m.group(0).strip()

def requirements(observation,today,maximum_age,floor_eur,*,policy_revision=None):
    """Exact matching JSON-LD + visible corroboration can exclude;
    anything else is a missing proof or a specialist task, never a pass.
    """
    from vacature_engine.current_search_policy import V6_POLICY_REVISION
    unbounded = policy_revision == V6_POLICY_REVISION and type(maximum_age) is int and maximum_age == 0 and type(floor_eur) in (int,float) and floor_eur == 0
    if not isinstance(today,date) or type(maximum_age) is not int or type(floor_eur) not in (int,float) or not math.isfinite(floor_eur) or (not unbounded and not (1<=maximum_age<=14 and floor_eur>=3000)):
        raise ValueError("hard_policy")
    if observation.get("status")!="official_content_retrieved":
        return {"state":"needs_official_content","missing":["official_content"],"verified":False}
    text=observation.get("visible_text")
    if not isinstance(text,str) or not text.strip():
        return {"state":"needs_official_content","missing":["official_content"],"verified":False}
    location_quote=explicit_role_region_exclusion(observation)
    if location_quote:
        return {"state":"excluded_official_location","quote":location_quote,"verified":False}
    lines=_visible_lines(text)
    s=observation.get("structured")
    matched=(isinstance(s,dict) and s.get("is_job_posting") is True
             and observation.get("identity_matched") is True
             and observation.get("visible_text_cap_reached") is False)
    hints=[]
    missing=["independent_employer_and_nl_contract","open_application_route","material_wordpress_fit_and_candidate_requirements"]
    if matched:
        posted=s.get("date_posted")
        if s.get("date_posted_valid") is True and isinstance(posted,str):
            dated=[l for l in lines if re.match(r"(?:date posted|posted on|publication date):",l,re.I)]
            quote=next((l for l in dated if re.fullmatch(r"(?:date posted|posted on|publication date):\s*"+re.escape(posted),l,re.I)),None)
            if quote and all(re.fullmatch(r"(?:date posted|posted on|publication date):\s*"+re.escape(posted),l,re.I) for l in dated):
                try:age=(today-date.fromisoformat(posted)).days
                except ValueError:age=None
                if age is not None:
                    if not unbounded and age>maximum_age:
                        return {"state":"excluded_original_date","quote":quote,"verified":False}
                    if age>=0:hints.append("original_date_corroborated")
            if "original_date_corroborated" not in hints:missing.append("original_publication_date")
        else:missing.append("original_publication_date")
        # This deliberately narrow rule cannot mistake OTE, hourly, or FTE
        # equivalent pay for guaranteed actual monthly base pay.
        if s.get("base_salary_currency")=="EUR" and str(s.get("base_salary_unit")).casefold()=="month":
            upper=s.get("base_salary_max_value")
            amount=s.get("base_salary_value")
            value=upper if upper is not None else amount
            if type(value) in (int,float) and 0<value<floor_eur:
                quote=next((l for l in lines if re.fullmatch(
                    r"guaranteed actual contract base salary:\s*EUR\s+([0-9]+(?:\.[0-9]{1,2})?)\s+per month",l,re.I)
                    and float(re.fullmatch(r"guaranteed actual contract base salary:\s*EUR\s+([0-9]+(?:\.[0-9]{1,2})?)\s+per month",l,re.I).group(1))==value),None)
                # A range is not a single exact guaranteed amount.
                other_pay=[l for l in lines if re.search(r"(?:salary|compensation|base pay|per month|monthly|OTE|FTE)",l,re.I) and re.search(r"\d",l)]
                if quote and all(l==quote for l in other_pay) and upper is None and s.get("base_salary_min_value") is None:
                    return {"state":"excluded_guaranteed_salary","quote":quote,"verified":False}
    else:missing.append("original_publication_date")
    if unbounded:
        missing = [key for key in missing if key != "original_publication_date"]
    else:
        missing.append("guaranteed_actual_salary_and_hours")
    if not any(re.search(r"(?:\b(?:EUR|USD|CAD|GBP|AUD)\b\s*\d|[€$£]\s*\d|\d[\d,. ]+\s*(?:EUR|USD|CAD|GBP|AUD)\b)",l,re.I) for l in lines):
        hints.append("no_explicit_amount_in_extracted_visible_text")
    if not matched:hints.append("no_unique_corroborated_jobposting")
    return {"state":"evidence_incomplete","missing":missing,"hints":hints,"verified":False}

def build_queue(rows,triage,plan,checkpoint,*,approved_detail_ids,approved_board_ids,
                observations,prior_decisions,prior_attempts,denied_hosts,today,maximum_age,floor_eur):
    index={r["identity"]:r for r in rows}
    if len(index)!=len(rows):raise ValueError("duplicate_discovery_id")
    if len({r["identity"] for r in triage})!=len(triage) or set(index)!={r["identity"] for r in triage}:
        raise ValueError("triage_identity_mismatch")
    result=[]
    for item in triage:
        row=index[item["identity"]]
        url=row["url"]
        status=item["status"]
        entry={"identity":row["identity"],"url":url,"title":row["title"],"employer":row.get("employer"),
               "priority":item.get("priority",0),"verified":False}
        if status in {"excluded_exact_history","duplicate_exact_role"}:
            entry["state"]=status
        elif status!="pending_official_review":
            raise ValueError("unexpected_triage_state")
        elif prior_decisions.get(url,{}).get("state")=="excluded_official_location":
            entry.update(state="excluded_official_location",proof=prior_decisions[url])
        elif url in observations:
            obs=observations[url]
            entry.update(requirements(obs,today,maximum_age,floor_eur,policy_revision=plan.get("policy_revision")))
            entry["evidence_sha256"]=obs.get("page_sha256")
        elif url in prior_attempts:
            entry.update(state="prior_evidence_review_needed",missing=["prior_official_evidence_reconciliation"])
        else:
            route=exact_route(row,plan,checkpoint,approved_detail_ids,approved_board_ids)
            if route and urlsplit(route["url"]).hostname in denied_hosts:
                entry.update(state="access_blocked",reason="prior_host_refusal")
            elif route and route["url"] in prior_attempts:
                entry.update(state="prior_evidence_review_needed",missing=["prior_official_evidence_reconciliation"])
            elif route:
                entry.update(state="automatic_read_queued",route=route)
            else:
                entry.update(state="needs_official_link_or_access_review",missing=["authorized_exact_official_role"])
        result.append(entry)
    return result

def followup_plan(queue):
    """Only public discovery fields, never history or private candidate data.
    Generates work, not search or access authorization. Missing employer
    identity is an explicit gap, not a guessed organization.
    """
    jobs=[]
    for row in queue:
        state=row["state"]
        if state in {"excluded_exact_history","duplicate_exact_role","excluded_official_location",
                     "excluded_original_date","excluded_guaranteed_salary"}:
            continue
        title=row.get("title")
        employer=row.get("employer")
        if state=="needs_official_link_or_access_review" and isinstance(title,str) and title.strip() and isinstance(employer,str) and employer.strip():
            jobs.append({"identity":row["identity"],"kind":"official_link_discovery",
                         "query":f"{employer[:120]} {title[:180]} official careers",
                         "execution_status":"not_run"})
        else:
            jobs.append({"identity":row["identity"],"kind":"proof_or_access_gap",
                         "reason":state,"missing":row.get("missing",[]),
                         "execution_status":"not_run"})
    return jobs

def summarize(queue):
    return {"total":len(queue),"states":dict(Counter(r["state"] for r in queue)),
            "verified_count":0}
