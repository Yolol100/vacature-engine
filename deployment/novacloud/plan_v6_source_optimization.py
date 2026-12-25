"""Offline exact V6 source optimization delta; never starts network or service."""
from __future__ import annotations
import re
from urllib.parse import urlsplit
from vacature_ingestion.source_batch import (digest,FOURDAY_API,FOURDAY_SOURCE,TERMS,
    V6_WWR_EXTRA_FEEDS,V6_WWR_SCOPE,V6_FOURDAY_SCOPE)
from vacature_engine.current_search_policy import V6_POLICY_REVISION

BASE_COMMIT='67ab9cbd7746a52bdf526cdb892bf0f7c111ee5e'
BASE_PLAN='7a72fc807e84bcd41a0d8eb38c61d769800e4d79b7d0629beebbb2d60927055c'
CANDIDATE_PLAN='df55ec5d0120759e6ef88b211ea0adfe80e3d043482e3f560465fc98be48a0b5'
def need(ok,reason):
    if not ok:raise ValueError(reason)
def validate_delta(before,after,approved_hosts):
    for p,expected in ((before,BASE_PLAN),(after,CANDIDATE_PLAN)):
        need(p['plan_sha256']==expected and digest({k:v for k,v in p.items() if k!='plan_sha256'})==expected,'exact_plan_hash_required')
        need(p.get('policy_revision')==V6_POLICY_REVISION,'v6_policy_required')
        need(p.get('current_search_policy')=={'target':5,'max_age':0,'salary_floor_eur':0},'policy_changed')
    need(len(before['sources'])==len(after['sources'])==31 and len(before['tasks'])==51 and len(after['tasks'])==53,'unexpected_route_count')
    need({k:v for k,v in before.items() if k not in {'sources','tasks','plan_sha256'}}==
         {k:v for k,v in after.items() if k not in {'sources','tasks','plan_sha256'}},'unexpected_plan_field_change')
    hosts=lambda p:{urlsplit(t['base_url']).hostname for t in p['tasks']}
    need(len(hosts(after))==21 and hosts(before)==hosts(after)==set(approved_hosts),'egress_hosts_changed')
    bm={t['task_id']:t for t in before['tasks']};am={t['task_id']:t for t in after['tasks']}
    need(len(bm)==51 and len(am)==53 and len(bm.keys()&am.keys())==46 and
         all(bm[k]==am[k] for k in bm.keys()&am.keys()),'unexpected_unchanged_task_drift')
    removed=[bm[k] for k in bm.keys()-am.keys()];added=[am[k] for k in am.keys()-bm.keys()]
    need(len(removed)==len(TERMS)==5 and {t['params']['q'] for t in removed}==set(TERMS) and
         all(t['kind']=='fourdayweek' and t['base_url']==FOURDAY_API and t['source_ids']==[FOURDAY_SOURCE]
             and t['scope']=='keyword_query' and t['params']=={'q':t['params']['q'],'posted_after':14,'limit':25} for t in removed),'unexpected_removed_route')
    four=[t for t in added if t['kind']=='fourdayweek'];feeds=[t for t in added if t['kind']=='rss']
    need(len(added)==7 and len(four)==5 and {t['params']['q'] for t in four}==set(TERMS) and
        all(t['base_url']==FOURDAY_API and t['source_ids']==[FOURDAY_SOURCE] and t['scope']==V6_FOURDAY_SCOPE and
            t['params']=={'q':t['params']['q'],'limit':25} for t in four),'unexpected_fourday_route')
    need(len(feeds)==2 and {t['base_url'] for t in feeds}==set(V6_WWR_EXTRA_FEEDS) and
         all(t['source_ids']==['we-work-remotely'] and t['scope']==V6_WWR_SCOPE and t['params']=={} for t in feeds),'unexpected_wwr_route')
    bsrc={r['source_id']:r for r in before['sources']};asrc={r['source_id']:r for r in after['sources']}
    need(bsrc.keys()==asrc.keys(),'source_set_changed')
    for sid,b in bsrc.items():
        a=asrc[sid]
        need({k:v for k,v in a.items() if k!='task_ids'}=={k:v for k,v in b.items() if k!='task_ids'},'source_identity_changed')
        if sid not in {FOURDAY_SOURCE,'we-work-remotely'}:need(a==b,'unrelated_source_changed')
    return {'state':'candidate_plan_only','old_plan_sha256':BASE_PLAN,'candidate_plan_sha256':CANDIDATE_PLAN,
            'sources':31,'tasks':53,'hosts':21,'unchanged_routes':46,'replaced_fourday_routes':5,'added_wwr_routes':2,
            'owner_approval_required_for_new_commit_and_egress_pin':True,'network_pages':0,'register_writes':0}


def bind_egress(before,after,current_egress,*,candidate_commit):
    """Return candidate-only pins after a separately verified source commit.
    This function cannot certify an arbitrary supplied commit ID; caller must
    verify the exact commit/tree against this source patch before using it.
    """
    need(isinstance(candidate_commit,str) and re.fullmatch(r"[a-f0-9]{40}",candidate_commit)
         and candidate_commit!=BASE_COMMIT,"distinct_verified_candidate_commit_required")
    need(isinstance(current_egress,dict) and set(current_egress)=={
          "schema","engine_commit","plan_sha256","created_at","hosts"} and
          current_egress["schema"]=="novacloud-vacancy-egress-v1" and
          current_egress["engine_commit"]==BASE_COMMIT and current_egress["plan_sha256"]==BASE_PLAN
          and isinstance(current_egress["hosts"],dict),"old_egress_pin_required")
    proof=validate_delta(before,after,current_egress["hosts"])
    new={**current_egress,"engine_commit":candidate_commit,"plan_sha256":CANDIDATE_PLAN}
    need(new["hosts"]==current_egress["hosts"] and
         {k for k in new if new[k]!=current_egress[k]}=={"engine_commit","plan_sha256"},"egress_scope_changed")
    return proof,new
