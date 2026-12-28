"""Manual public collection and role-link evidence. No applicant data or writes."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, urljoin

from vacature_ingestion.source_batch import (
    MATCH as KEYWORDS, PublicReader, StopScan, digest, job_key, run_batch, safe_url, task_ready,
    _listing_preference, PUBLIC_ROLE_FAMILY_SCOPE,
)
from vacature_ingestion.ats_resolver import resolve_ats_url
from vacature_engine.observations import is_role_specific_vacancy_url

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "ingestion/github-public-plan.json"
MAX_ROLES = 50
NO_BOARD = {"remotejobs.org", "himalayas.app", "4dayweek.io", "jobicy.com",
            "linkedin.com", "indeed.com", "upwork.com", "fiverr.com",
            "remoteok.com", "remotive.com", "jobs.wordpress.net", "weworkremotely.com",
            "workingnomads.com", "arbeitnow.com"}

def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())

# These literal wording signals are for operator triage only. They are not
# evidence of job suitability, remote eligibility, or a working apply link.
WP_WORK_WORDS = re.compile(r"\b(?:develop(?:er|ment|ing)?|engineer(?:ing)?|build(?:ing)?|maintain(?:ing)?|support|test(?:er|ing)?|design(?:er|ing)?|plugins?|themes?|gutenberg|acf)\b", re.I)
# Require a bounded work/deliverable phrase in the same clause, not merely
# nearby generic terms such as marketing, support or company descriptions.
WP_DELIVERABLE_WORDS = r"\b(?:plugins?|themes?|websites?|sites?|pages?|blocks?|CMS|hosting|platform|development|support|testing)\b"
WP_TASK_VERBS = r"\b(?:build(?:s|ing)?|develop(?:s|ing|ment)?|maintain(?:s|ing)?|customiz(?:e|es|ing)|implement(?:s|ing)?|test(?:s|ing)?|debug(?:s|ging)?|troubleshoot(?:s|ing)?|design(?:s|ing)?|optimi[sz](?:e|es|ing)|migrat(?:e|es|ing)|support(?:s|ing)?|manag(?:e|es|ing))\b"
WP_TASK_PHRASE = re.compile(
    rf"(?:{WP_TASK_VERBS}[^\n.;!?]{{0,35}}{KEYWORDS.pattern}[^\n.;!?]{{0,25}}{WP_DELIVERABLE_WORDS}|"
    rf"{WP_TASK_VERBS}[^\n.;!?]{{0,25}}{WP_DELIVERABLE_WORDS}[^\n.;!?]{{0,25}}{KEYWORDS.pattern}|"
    rf"{KEYWORDS.pattern}[^\n.;!?]{{0,20}}{WP_DELIVERABLE_WORDS}[^\n.;!?]{{0,25}}{WP_TASK_VERBS}|"
    rf"{KEYWORDS.pattern}\s+(?:(?:plugin|theme|site|hosting)\s+)?(?:development|support|testing|maintenance)\b)", re.I)
REMOTE_WORDS = re.compile(r"\b(?:remote(?:ly)?|distributed|work from home|work from anywhere|fully remote)\b", re.I)
UNRESTRICTED_WORDS = re.compile(r"\b(?:worldwide|work from anywhere|remote from anywhere|global remote|location independent|no geographic restrictions)\b", re.I)
COUNTRY_PRESENCE_WORDS = re.compile(r"\b(?:must (?:be based|reside|live|remain|stay|be located|be authorized to work)|(?:citizens|residents) only|local residency required|work permit required|required work authorization|remote\s*[-–—,:]?\s+[a-z][a-z .-]{1,39}\s+only)\b", re.I)
ONSITE_WORDS = re.compile(r"\b(?:hybrid|on[- ]?site|office attendance required|in[- ]person required)\b", re.I)
REVIEW_BANDS = ("first", "next", "other")

def review_metadata(title, listing):
    body = listing.get("text") or ""
    # Nearby work-related terms are merely a lexical flag (not a fit score).
    wp_work = any(WP_WORK_WORDS.search(body[max(0, m.start()-96):m.end()+96])
                  for m in KEYWORDS.finditer(body))
    signals = {
        "wp_in_title": bool(KEYWORDS.search(title)),
        "wp_near_work_words": wp_work,
        "wp_task_phrase_words": bool(WP_TASK_PHRASE.search(body)),
        "remote_words": bool(REMOTE_WORDS.search(title + " " + body)),
        "unrestricted_location_words": bool(UNRESTRICTED_WORDS.search(title + " " + body)),
        "country_presence_words": bool(COUNTRY_PRESENCE_WORDS.search(title + " " + body)),
        "onsite_words": bool(ONSITE_WORDS.search(title + " " + body)),
    }
    text_status = listing.get("text_status")
    if text_status not in {"provided_text", "truncated", "summary_only", "missing"}:
        text_status = "unknown"
    wp_focus = signals["wp_in_title"] or signals["wp_task_phrase_words"]
    restricted = signals["country_presence_words"] or signals["onsite_words"]
    first = not restricted and (signals["wp_in_title"] or (signals["wp_task_phrase_words"] and bool(WP_WORK_WORDS.search(title)) and signals["remote_words"] and signals["unrestricted_location_words"]))
    return {"review_signals": signals, "review_text_status": text_status,
            "review_priority": "first" if first else "next" if wp_focus else "other"}

def public_label(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 240 and not re.search(r"@|https?://|[\x00-\x1f]",value)

def public_role(url):
    if not isinstance(url, str) or not is_role_specific_vacancy_url(url):
        return False
    try:
        host = safe_url(url).hostname
        resolved = resolve_ats_url(url)
        if resolved and urlsplit(url).path.rstrip("/") == urlsplit(resolved["careers_url"]).path.rstrip("/"):
            return False
        if any(host == d or host.endswith("." + d) for d in NO_BOARD):
            return False
        return not any(part in {"staging", "stage", "test", "dev", "preview"} for part in host.split("."))
    except (StopScan, ValueError):
        return False

def load_plan():
    plan = json.loads(PLAN.read_bytes())
    if set(plan) != {"source_strategy", "sources", "tasks"} or plan["source_strategy"] != "api_ats_feed_first":
        raise ValueError("reviewed_public_plan_required")
    if len(plan["sources"]) != 33 or len(plan["tasks"]) != 58:
        raise ValueError("reviewed_inventory_changed")
    role_tasks=[t for t in plan["tasks"] if t.get("scope")==PUBLIC_ROLE_FAMILY_SCOPE]
    if len(role_tasks)!=4:
        raise ValueError("reviewed_role_family_inventory_changed")
    terms=[]
    for t in role_tasks:
        params=t.get("params",{})
        tag=params.get("tag")
        if (t["kind"]!="jobicy" or t["base_url"]!="https://jobicy.com/api/jobs"
                or t["source_ids"]!=["jobicy-api"] or set(params)!={"count","tag"} or params["count"]!=100
                or not isinstance(tag,str) or not 2<=len(tag)<=140
                or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{1,79}",term) for term in tag.split(","))):
            raise ValueError("invalid_role_family_query")
        terms.extend(tag.split(","))
    if len(terms)!=16 or len({norm(term) for term in terms})!=16:
        raise ValueError("reviewed_role_family_inventory_changed")
    ids = {x["source_id"] for x in plan["sources"]}
    if len(ids) != 33 or len({x["task_id"] for x in plan["tasks"]}) != 58:
        raise ValueError("duplicate_source_or_task")
    for t in plan["tasks"]:
        if t["kind"] == "html" or not set(t["source_ids"]) <= ids:
            raise ValueError("unreviewed_collection_task")
        safe_url(t["base_url"])
        t["public_github_collection"] = True
    plan["plan_sha256"] = digest(plan)
    return plan

class RolePage(HTMLParser):
    """Read visible headings and actual applicant controls, never submit."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]; self.headings=[]; self.heading=None; self.text=[]; self.links=[]
        self.anchor=None; self.form=None; self.forms=[]; self.override=False
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        hidden=any(x[1] for x in self.stack) or tag in {"script","style","noscript","template","nav","footer","aside","header"} or "hidden" in a or a.get("aria-hidden")=="true" or "display:none" in re.sub(r"\s","",a.get("style") or "").lower()
        if tag not in {"input","img","br","meta","link","hr","base","wbr","source"}:
            self.stack.append((tag,hidden))
        if tag=="base" or "formaction" in a or "form" in a: self.override=True
        if hidden: return
        if tag in ("h1","h2"): self.heading=[tag,[]]
        if tag=="a":self.anchor=[a.get("href") or "",[]]
        if tag=="form":self.form={"action":a.get("action") or "", "email":False,"candidate":False,"name":False,"resume":False,"submit":False}
        if self.form is not None and "disabled" not in a:
            typ=(a.get("type") or "").lower(); name=(a.get("name") or "").lower()
            if tag=="input" and typ!="hidden":
                self.form["email"] |= typ=="email" or name=="email"
                self.form["name"] |= bool(re.search(r"(?:first.?name|last.?name|full.?name)",name))
                self.form["resume"] |= typ=="file" or bool(re.search(r"(?:resume|cv)",name))
                self.form["candidate"] |= self.form["name"] or self.form["resume"]
            self.form["submit"] |= tag=="button" and typ in ("","submit") or tag=="input" and typ=="submit"
    def handle_data(self,data):
        if any(x[1] for x in self.stack):return
        x=" ".join(data.split())
        if not x:return
        self.text.append(x)
        if self.heading is not None:self.heading[1].append(x)
        if self.anchor is not None:self.anchor[1].append(x)
    def handle_endtag(self,tag):
        if self.heading is not None and tag==self.heading[0]:
            self.headings.append(" ".join(self.heading[1])); self.heading=None
        if tag=="a" and self.anchor is not None:
            self.links.append((self.anchor[0]," ".join(self.anchor[1]))); self.anchor=None
        if tag=="form" and self.form is not None:
            self.forms.append(self.form); self.form=None
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:del self.stack[i:];break

def same_role(base, href):
    u,v=urlsplit(base),urlsplit(urljoin(base,href))
    return (v.scheme=="https" and v.netloc==u.netloc and not v.query and not v.fragment
            and v.path.rstrip("/") in {u.path.rstrip("/"),u.path.rstrip("/")+"/apply",u.path.rstrip("/")+"/application",u.path.rstrip("/")+"/applications/new"})

def candidate_form(page, url):
    return not page.override and any(f["submit"] and ((f["email"] and f["candidate"]) or (f["name"] and f["resume"])) and same_role(url,f["action"]) for f in page.forms)

def verify_role(row, reader):
    title,employer,url=(row.get(k) for k in ("title","employer","url"))
    result={"title":title,"employer":employer,"url":url,"status":"link_pending"}
    if not all(isinstance(x,str) and x.strip() for x in (title,employer,url)) or not public_role(url):
        return dict(result,reason="invalid_public_role")
    try:
        meta,raw=reader.get(url)
        if meta["status"]!=200 or "html" not in meta["content_type"].lower():
            return dict(result,reason="role_page_unavailable")
        page=RolePage();page.feed(raw.decode("utf-8",errors="replace"));page.close()
        visible="\n".join(page.text)
        if (page.override or sum(norm(h)==norm(title) for h in page.headings)!=1
                or norm(employer) not in norm(visible)):
            return dict(result,reason="role_identity_unconfirmed")
        if re.search(r"\b(?:no longer accepting applications|position has been filled|position is no longer active|ad has expired|job closed|vacature gesloten)\b",visible,re.I):
            return dict(result,reason="closed_role")
        apply=candidate_form(page,url)
        for href,label in page.links:
            if apply:break
            if not re.fullmatch(r"(?:apply(?: now| for (?:this|the) (?:job|role|position))?|solliciteer(?: nu)?)",label,re.I):continue
            if not same_role(url,href):continue
            target=urljoin(url,href)
            if target.rstrip("/")==url.rstrip("/"):continue
            am,ar=reader.get(target)
            if am["status"]==200 and "html" in am["content_type"].lower():
                form=RolePage();form.feed(ar.decode("utf-8",errors="replace"));form.close()
                apply=candidate_form(form,target) and norm(title) in norm(" ".join(form.text))
            break
        if apply:
            result.update(status="link_pass",checked_url=url,body_sha256=hashlib.sha256(raw).hexdigest())
        else:
            result["reason"]="application_route_unconfirmed"
        return result
    except StopScan as e:
        result["reason"]=e.reason if re.fullmatch(r"[a-z0-9_]{1,80}",e.reason) else "source_unavailable"
        return result
    except (OSError,ValueError,KeyError,TypeError):
        result["reason"]="source_unavailable";return result

def authorized_collected(row, plan):
    url,emp=row["url"],row["employer"]
    if not public_role(url) or not emp:return False
    host=urlsplit(url).hostname
    for task in plan["tasks"]:
        hint=task.get("registered_employer_hint") or {}
        if hint.get("source_id") not in row.get("source_ids",[]) or norm(hint.get("name"))!=norm(emp):
            continue
        base=urlsplit(task["base_url"])
        resolved=resolve_ats_url(url)
        if task["kind"]=="greenhouse":
            # The pinned feed ends in /jobs, not the board tenant. Do not
            # authorize an API/listing URL or a different provider/account.
            match=re.fullmatch(r"/v1/boards/([A-Za-z0-9][A-Za-z0-9_-]{0,80})/jobs/?",base.path)
            if (base.hostname=="boards-api.greenhouse.io" and match and resolved
                    and resolved["provider"]=="greenhouse"
                    and norm(resolved["account"])==norm(match.group(1))):
                return True
            continue
        if task["kind"]=="workable":
            account="rocket-dot-n-et" if base.path=="/api/v1/widget/accounts/587418" else base.path.rstrip("/").rsplit("/",1)[-1]
            path=urlsplit(url).path
            if (host=="apply.workable.com" and base.hostname==host
                    and (re.fullmatch(r"/j/[A-Za-z0-9_-]+/?",path)
                         or (resolved and resolved["provider"]=="workable" and norm(resolved["account"])==norm(account)
                             and re.fullmatch(r"/[A-Za-z0-9_-]+/j/[A-Za-z0-9_-]+/?",path)))):
                return True
            continue
        if host==base.hostname:return True
        if resolved and resolved["provider"]==task["kind"]:
            account=base.path.rstrip("/").rsplit("/",1)[-1]
            if norm(resolved["account"])==norm(account):return True
    return False

def collect(plan, reader, directory):
    state=None
    checkpoint=Path(directory)/"checkpoint.json"
    for _ in range(20):
        state=run_batch(plan,checkpoint,reader=reader,limit=8,workers=4,page_cap=6,resume_partial=True,retry_transient=False)
        if not any(task_ready(t,resume_partial=True) for t in state["tasks"].values()):break
    by_key={};n=0;checked=0
    for task in state["tasks"].values():
        for c in task["candidates"]:
            n+=1
            title,emp=c.get("title") or "",c.get("employer") or ""
            listing=c.get("listing_evidence") or {}
            text=listing.get("text") or ""
            if not KEYWORDS.search(title+" "+text) or not public_label(title) or (emp and not public_label(emp)):continue
            try:safe_url(c["url"])
            except (StopScan,ValueError,TypeError):continue
            try:key=job_key(c)
            except (StopScan,ValueError,KeyError):continue
            row={"title":title,"employer":emp,"url":c["url"],"source_ids":list(c.get("source_ids",[])),"status":"discovery_only"}
            row.update(review_metadata(title,listing))
            hint=c.get("apply_url_hint")
            if public_role(hint):row["public_role_hint"]=hint
            # Authorize each original observation before adding provenance from
            # duplicates. Never grant a link request based on the merged IDs.
            authorized=authorized_collected(row,plan)
            explicit_workable=authorized and urlsplit(row["url"]).hostname=="apply.workable.com" and bool(resolve_ats_url(row["url"]))
            preference=(not authorized,not explicit_workable,*_listing_preference(c))
            if key in by_key:
                prior,_,prior_preference=by_key[key]
                ids=sorted(set(prior["source_ids"]+row["source_ids"]))
                if preference < prior_preference:
                    by_key[key]=(row,authorized,preference)
                by_key[key][0]["source_ids"]=ids
            else:
                by_key[key]=(row,authorized,preference)
    rows=[]
    for row,authorized,_ in by_key.values():
        if checked < MAX_ROLES and authorized:
            checked+=1
            row.update(verify_role(row,reader))
        else:
            row["reason"]="link_budget_deferred" if authorized else "no_independently_authorized_observation"
        rows.append(row)
    # Comma OR batches; status is shared, not a result count or proof for
    # every individual family. Each supplemental query is capped at one page.
    family_queries=[{"task_id":t["task_id"],"provider":"jobicy","families":t["params"]["tag"].split(","),
                     "status":state["tasks"][t["task_id"]]["status"]}
                    for t in plan["tasks"] if t.get("scope")==PUBLIC_ROLE_FAMILY_SCOPE]
    return {"schema":"public-vacancy-discovery.v1","role_family_queries":family_queries,"source_count":len(plan["sources"]),"task_count":len(plan["tasks"]),"raw_candidates":n,"link_attempts":checked,"review_priority_counts":{band:sum(r["review_priority"]==band for r in rows) for band in REVIEW_BANDS},"candidates":rows,"task_statuses":{t["task_id"]:state["tasks"][t["task_id"]]["status"] for t in plan["tasks"]},"verified_eligibility":0,"register_writes":0,"applications":0}

def owner_page_links_role(row,reader):
    """Direct-employer pages need a genuine same-host public careers link."""
    owner=row.get("employer_url")
    url=row["url"]
    if not isinstance(owner,str) or not public_role(url):return False
    try:
        a,b=safe_url(owner),safe_url(url)
        if a.hostname!=b.hostname or a.query or a.fragment or a.path.rstrip("/")==b.path.rstrip("/"):return False
        meta,raw=reader.get(owner)
        if meta["status"]!=200 or "html" not in meta["content_type"].lower():return False
        page=RolePage();page.feed(raw.decode("utf-8",errors="replace"));page.close()
        if page.override or norm(row["employer"]) not in norm(" ".join(page.text)):return False
        return any(urljoin(owner,href).rstrip("/")==url.rstrip("/") and norm(row["title"]) in norm(label) for href,label in page.links)
    except (StopScan,OSError,ValueError,KeyError,TypeError):return False

def verify_batch(raw, reader):
    rows=json.loads(raw)
    if not isinstance(rows,list) or len(rows)>MAX_ROLES or any(not isinstance(r,dict) or set(r) not in ({"title","employer","url"},{"title","employer","url","employer_url"}) or not public_label(r.get("title")) or not public_label(r.get("employer")) or not isinstance(r.get("url"),str) or len(r["url"])>600 or ("employer_url" in r and (not isinstance(r["employer_url"],str) or len(r["employer_url"])>600)) for r in rows):
        raise ValueError("exact_public_role_batch_required")
    # The operator has already checked employer ownership. This is only a live
    # read of exact public roles, not a grant to new source feeds or credentials.
    results=[]
    for row in rows:
        try:
            safe_url(row["url"])
            if "employer_url" in row:safe_url(row["employer_url"])
        except (StopScan,ValueError,TypeError): raise ValueError("unsafe_public_role_url") from None
        if not public_role(row["url"]) or not (resolve_ats_url(row["url"]) or owner_page_links_role(row,reader)):
            results.append(dict(row,status="link_pending",reason="public_controller_review_required"))
        else:results.append(verify_role(row,reader))
    return {"schema":"public-vacancy-link-check.v1","candidates":results,"verified_eligibility":0,"register_writes":0,"applications":0}

def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=["collect","verify"],required=True);p.add_argument("--roles-file",type=Path);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    reader=PublicReader()
    if a.mode=="collect":
        with tempfile.TemporaryDirectory() as td: result=collect(load_plan(),reader,td)
    else:
        if a.roles_file is None:raise ValueError("public_roles_required")
        result=verify_batch(a.roles_file.read_text(encoding="utf-8"),reader)
    a.out.write_text(json.dumps(result,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"schema":result["schema"],"candidates":len(result["candidates"]),"link_pass":sum(r["status"]=="link_pass" for r in result["candidates"]),"register_writes":0,"applications":0}))
if __name__=="__main__":main()
