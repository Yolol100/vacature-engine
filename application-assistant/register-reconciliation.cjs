'use strict';
// Deterministic reconciliation planner for the existing Sheets schema.
// No Google credentials, network call, or write authority lives in this module.
const {digest,hash}=require('./runner.cjs');
const {exactRoute,roleURL,identity}=require('./ats-adapters.cjs');
const fail=s=>{throw Error(s);};
const REGISTER_ID='1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0';
const formRoutes=new Set(['form','manual_external_form','official web form','official_employer_form','official_on_page_form']);
const keys={
  Config:['key','value'],
  Vacatures:['vacancy_id','status','title','employer','canonical_url','official_url'],
  Applications:['vacancy_id','status','application_route','application_url','cv_file_name','submitted_at'],
  ApplicationEvents:['event_id','vacancy_id','occurred_at','event_type','source','status_after','notes'],
  Feedback:['vacancy_id','feedback_at','state','applied','feedback_text','notes']
};
const scalar=x=>x===undefined||x===null?'':String(x).trim();
const bool=x=>scalar(x).toLowerCase()==='true';
const sha=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const validId=x=>typeof x==='string'&&/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,249}$/.test(x)&&!/^history:/i.test(x);
const table=(snapshot,name)=>{
  const s=snapshot?.tables?.[name];
  if(!s||!Number.isInteger(s.sheetId)||s.sheetId<0||!Number.isInteger(s.rowCount)||s.rowCount<2||
     s.complete_grid_read!==true||!Array.isArray(s.values)||!Array.isArray(s.values[0])||s.values.length>s.rowCount)fail('INCOMPLETE_REGISTER_'+name);
  const h=s.values[0].map(scalar);
  if(new Set(h).size!==h.length||!keys[name].every(k=>h.includes(k)))fail('REGISTER_SCHEMA_CHANGED_'+name);
  const rows=s.values.slice(1).map((v,i)=>({index:i+1,row:Object.fromEntries(h.map((k,j)=>[k,scalar(v?.[j])]))})).filter(x=>Object.values(x.row).some(Boolean));
  return {id:s.sheetId,headers:h,rows};
};
const allTables=snapshot=>{
  if(!snapshot||typeof snapshot.spreadsheet_id!=='string'||!snapshot.spreadsheet_id||
    !['synthetic_fixture','connector_snapshot'].includes(snapshot.mode))fail('INVALID_REGISTER_SNAPSHOT');
  if(snapshot.mode==='connector_snapshot'&&snapshot.spreadsheet_id!==REGISTER_ID)fail('WRONG_REGISTER_TARGET');
  const out=Object.fromEntries(Object.keys(keys).map(k=>[k,table(snapshot,k)]));
  if(new Set(Object.values(out).map(t=>t.id)).size!==Object.keys(keys).length)fail('DUPLICATE_SHEET_IDS');
  return out;
};
const find=(t,id)=>t.rows.filter(x=>x.row.vacancy_id===id);
const single=(t,id)=>{const r=find(t,id);if(r.length!==1)fail('MISSING_OR_DUPLICATE_ROLE');return r[0];};
const configValue=(t,key)=>{const rows=t.rows.filter(x=>x.row.key===key);if(rows.length!==1)fail('CONFIG_KEY_MISSING_OR_DUPLICATE');return rows[0].row.value;};
const safeDate=v=>v===''||(typeof v==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{3})?Z$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().replace('.000Z','Z')===v.replace('.000Z','Z'));
const cell=v=>({userEnteredValue:typeof v==='boolean'?{boolValue:v}:{stringValue:String(v)}});
function setCell(t,row,k,v){
  const i=t.headers.indexOf(k);if(i<0)fail('REGISTER_SCHEMA_CHANGED');
  return {updateCells:{start:{sheetId:t.id,rowIndex:row.index,columnIndex:i},rows:[{values:[cell(v)]}],fields:'userEnteredValue'}};
}
function append(t,values){
  return {appendCells:{sheetId:t.id,rows:[{values:t.headers.map(k=>Object.hasOwn(values,k)?cell(values[k]):{})}],fields:'userEnteredValue'}};
}
function validateEvidence(input){
  const {role,approval,evidence}=input||{};
  if(!role||!validId(role.vacancy_id)||typeof role.title!=='string'||!role.title.trim()||typeof role.employer!=='string'||!role.employer.trim()||
    !sha(role.package_sha256)||typeof role.cv_file_name!=='string'||!role.cv_file_name||!role.application_url)fail('INVALID_ROLE');
  const bound=exactRoute(role);
  if(!approval||approval.role_sha256!==digest(role)||approval.vacancy_id!==role.vacancy_id||
    !sha(approval.batch_sha256)||approval.package_sha256!==role.package_sha256)fail('ROLE_APPROVAL_MISMATCH');
  if(!evidence||evidence.vacancy_id!==role.vacancy_id||evidence.role_identity!==bound.identity||
    evidence.package_sha256!==role.package_sha256||evidence.approval_batch_sha256!==approval.batch_sha256||
    !['provider_receipt','mailbox_receipt','user_confirmation'].includes(evidence.kind)||
    !sha(evidence.evidence_ref_sha256)||!safeDate(evidence.occurred_at)||evidence.status!=='submitted_verified')fail('RECEIPT_NOT_BOUND');
  // The caller must authenticate original evidence and approval. This validates only structure/binding.
  return bound;
}
function planRegistration(snapshot,input){
  const t=allTables(snapshot),binding=validateEvidence(input),{role,evidence}=input,id=role.vacancy_id;
  if(snapshot.mode==='connector_snapshot'&&(/^test:/i.test(id)||evidence.synthetic!==false))fail('TEST_RECORD_IN_PRODUCTION');
  if(snapshot.mode==='synthetic_fixture'&&(!/^test:/i.test(id)||evidence.synthetic!==true))fail('FIXTURE_ID_REQUIRED');
  if(configValue(t.Config,'application_pack_mode')!=='authorized_batch_submit'||configValue(t.Config,'vacancy_pack_no_auto_send').toLowerCase()!=='false')fail('CONFIG_NOT_AUTHORIZED');
  const vacancy=single(t.Vacatures,id),app=single(t.Applications,id),feedback=find(t.Feedback,id),events=find(t.ApplicationEvents,id);
  if(feedback.length>1)fail('DUPLICATE_FEEDBACK');
  if(vacancy.row.title!==role.title||vacancy.row.employer!==role.employer||
    ![vacancy.row.canonical_url,vacancy.row.official_url].includes(role.official_url)||
    app.row.application_url!==role.application_url||app.row.cv_file_name!==role.cv_file_name||
    !formRoutes.has(app.row.application_route))fail('REGISTER_ROLE_OR_PACKAGE_CHANGED');
  // Detect identity collisions with other vacancy IDs before any write plan.
  for(const x of [...t.Vacatures.rows,...t.Applications.rows]){
    if(x.row.vacancy_id===id)continue;
    for(const raw of [x.row.canonical_url,x.row.official_url,x.row.application_url].filter(Boolean)){
      let r;try{const u=new URL(raw);u.search='';u.hash='';r=roleURL(u.href);}catch{continue;}
      if(identity(r)===binding.identity)fail('ATS_ROLE_DUPLICATE');
    }
  }
  // Honour exact URL exclusions even if their original vacancy_id has no matching row.
  for(const x of t.Feedback.rows){
    if(x.row.state!=='not_interested'&&x.row.state!=='applied'&&!bool(x.row.applied))continue;
    for(const match of (x.row.feedback_text+'\n'+x.row.notes).matchAll(/(?:^|[\s;])(?:Official URL|Source):\s*(https:\/\/[^\s<>"']+)/gi)){
      let other;try{const u=new URL(match[1].replace(/[.,;]+$/,''));u.search='';u.hash='';other=roleURL(u.href);}catch{continue;}
      if(identity(other)===binding.identity&&x.row.vacancy_id!==id)fail('FEEDBACK_EXACT_ROLE_HISTORY');
    }
  }
  const submitted=s=>['submitted','applied'].includes(s);
  const f=feedback[0],known=events.filter(e=>e.row.event_type==='submitted');
  const base={schema:'application-assistant.register-plan.v2',mode:snapshot.mode,spreadsheet_id:snapshot.spreadsheet_id,
    snapshot_sha256:digest(snapshot),vacancy_id:id,identity:binding.identity,register_write_allowed:false,
    requires_original_evidence_verification:true,requires_serialized_fresh_connector_write:true};
  if(submitted(vacancy.row.status)&&submitted(app.row.status)&&known.length===1&&f?.row.state==='applied'&&bool(f.row.applied))
    return {...base,status:'already_registered',requests:[]};
  if(known.length||events.length||submitted(vacancy.row.status)||submitted(app.row.status)||app.row.submitted_at||
    (f&&(!['','interesting','saved'].includes(f.row.state)||bool(f.row.applied))))fail('EXISTING_HISTORY_RECONCILIATION_REQUIRED');
  if(!['shown','verified'].includes(vacancy.row.status)||!['prepared','prepared_cv_ready','drafted','ready'].includes(app.row.status))fail('ROLE_NOT_READY_OR_TERMINAL');
  const eventId='submitted:'+hash(id).slice(0,40);
  if(t.ApplicationEvents.rows.some(x=>x.row.event_id===eventId))fail('EVENT_ID_COLLISION');
  const requests=[setCell(t.Vacatures,vacancy,'status','submitted'),setCell(t.Applications,app,'status','submitted')];
  if(evidence.occurred_at)requests.push(setCell(t.Applications,app,'submitted_at',evidence.occurred_at));
  if(f){
    requests.push(setCell(t.Feedback,f,'state','applied'),setCell(t.Feedback,f,'applied',true));
    if(!f.row.feedback_at&&evidence.occurred_at)requests.push(setCell(t.Feedback,f,'feedback_at',evidence.occurred_at));
  }else requests.push(append(t.Feedback,{vacancy_id:id,feedback_at:evidence.occurred_at,state:'applied',applied:true}));
  requests.push(append(t.ApplicationEvents,{event_id:eventId,vacancy_id:id,occurred_at:evidence.occurred_at,event_type:'submitted',
    source:evidence.kind,status_after:'submitted',notes:'evidence_sha256:'+evidence.evidence_ref_sha256}));
  return {...base,status:'review_required',event_id:eventId,occurred_at:evidence.occurred_at,evidence_kind:evidence.kind,evidence_ref_sha256:evidence.evidence_ref_sha256,
    role_readback_sha256:roleProjection(vacancy.row,app.row),requests};
}
function verifyFreshPlan(plan,currentSnapshot,input){
  const current=planRegistration(currentSnapshot,input);
  if(digest(current)!==digest(plan))fail('STALE_OR_CHANGED_REGISTER_PLAN');
  return {status:'fresh_plan_verified',register_write_allowed:false};
}
function roleProjection(v,a){return digest([v.vacancy_id,v.title,v.employer,v.canonical_url,v.official_url,a.vacancy_id,a.application_route,a.application_url,a.cv_file_name]);}
function verifyRegistrationReadback(plan,snapshot){
  if(plan.spreadsheet_id!==snapshot.spreadsheet_id||plan.mode!==snapshot.mode)fail('READBACK_TARGET_CHANGED');
  const t=allTables(snapshot),id=plan.vacancy_id,v=single(t.Vacatures,id).row,a=single(t.Applications,id).row,f=single(t.Feedback,id).row;
  const events=find(t.ApplicationEvents,id).filter(x=>x.row.event_type==='submitted');
  if(v.status!=='submitted'||a.status!=='submitted'||a.submitted_at!==plan.occurred_at||f.state!=='applied'||!bool(f.applied)||
    events.length!==1||events[0].row.event_id!==plan.event_id||events[0].row.occurred_at!==plan.occurred_at||
    events[0].row.status_after!=='submitted'||events[0].row.source!==plan.evidence_kind||roleProjection(v,a)!==plan.role_readback_sha256||events[0].row.notes!=='evidence_sha256:'+plan.evidence_ref_sha256)fail('REGISTER_READBACK_MISMATCH');
  return {status:'registered_readback_verified',mode:snapshot.mode,register_write_allowed:false};
}
module.exports={planRegistration,verifyFreshPlan,verifyRegistrationReadback};
