'use strict';
// JOIN supports a review-only candidate handoff. Never infer an application API.
const {digest,hash}=require('./runner.cjs');
const fail=s=>{throw Error(s);};
function parseJoinRole(raw){
 if(typeof raw!=='string'||raw.length>1024||!/^https:\/\/join\.com\/companies\/[a-z0-9][a-z0-9-]{0,119}\/[1-9][0-9]{0,19}-[a-z0-9][a-z0-9-]{0,299}$/.test(raw))fail('JOIN_EXACT_ROLE_REQUIRED');
 const u=new URL(raw),[,kind,account,job]=u.pathname.split('/');
 const m=/^([1-9][0-9]{0,19})-([a-z0-9][a-z0-9-]{0,299})$/.exec(job);
 if(kind!=='companies'||!m||u.href!==raw)fail('JOIN_EXACT_ROLE_REQUIRED');
 return {provider:'join',account,job_id:m[1],host:'join.com',kind:'job',url:u.href,api_url:null};
}
function bindingFor({official_url,source_hint}){
 const job=parseJoinRole(official_url);
 if(source_hint?.provider!=='join'||source_hint.account!==job.account)fail('JOIN_TENANT_MISMATCH');
 return {provider:'join',identity:['join','global',job.account,job.job_id].join('|'),job,
  form:{url:job.url,kind:'manual_handoff'},public_api_url:null,submission_enabled:false};
}
const eq=(a,b)=>typeof a==='string'&&typeof b==='string'&&a.normalize('NFKC').replace(/\s+/g,' ').trim().toLowerCase()===b.normalize('NFKC').replace(/\s+/g,' ').trim().toLowerCase();
const applyWords=/^(?:jetzt bewerben|bewerben|apply now|apply|solliciteer(?: nu)?|solliciteren)$/i;
const manual=/datenschutz|einwillig|zustimm|erkl.ar|arbeitserlaub|aufenthalt|visum|gehalt|verg.tung|lohn|sprachkennt|deutschkennt|verf.gbar|k.ndigungsfrist|starttermin|geburt|staatsangeh|unterschrift|captcha|privacy|consent|salary|compensation|language|work.?permit|visa|availability|start.?date|signature|declaration|legal|assessment|password|passwort|login|anmelden|toestemming|salaris|werkvergunning/i;
function reviewJoinPage(input,observation){
 const b=bindingFor(input),out=(status,reason,extra={})=>({schema:'application-assistant.join-review.v1',
  provider:'join',identity:b.identity,official_url:b.job.url,handoff_url:b.job.url,status,reason,
  submission_enabled:false,register_write_allowed:false,...extra});
 if(!observation||observation.url!==b.job.url||observation.http_status!==200||observation.kind!=='static_public_html')return out('blocked','JOIN_PAGE_NOT_VERIFIED');
 if(typeof input.expected_title!=='string'||typeof input.expected_employer!=='string'||!Array.isArray(observation.headings)||!Array.isArray(observation.employer_labels)||
  !observation.headings.some(x=>eq(x,input.expected_title))||!observation.employer_labels.some(x=>eq(x,input.expected_employer)))return out('blocked','JOIN_ROLE_OR_EMPLOYER_UNCONFIRMED');
 const controls=Array.isArray(observation.apply_controls)?observation.apply_controls:[];
 const active=controls.some(x=>x&&x.disabled===false&&typeof x.label==='string'&&applyWords.test(x.label.trim()));
 const reasons=[];
 if(observation.challenge===true)reasons.push('HUMAN_CHALLENGE');
 if(observation.login===true)reasons.push('ACCOUNT_OR_LOGIN');
 if(!active)reasons.push('NO_EXPLICIT_APPLY_CONTROL');
 if(observation.form_count!==1||!Array.isArray(observation.fields)||!observation.fields.length)reasons.push('EXACT_APPLICATION_FIELDS_NOT_OBSERVED');
 if(observation.form_count===1&&Array.isArray(observation.fields)&&observation.fields.some(f=>manual.test(String(f.key)+' '+String(f.label))||['checkbox','radio','password'].includes(f.type)))reasons.push('PERSONAL_OR_UNSUPPORTED_FIELD');
 // Static markup never establishes that the runtime form works or that automation is permitted.
 return out('pending_user','JOIN_MANUAL_HANDOFF_REQUIRED',{public_role_matched:true,apply_control_observed:active,
  observed_form_count:observation.form_count,form_validation:'not_complete',reasons,observation_sha256:digest(observation)});
}
function planJoinFixture({binding,snapshot,approvedAnswers,attachments,expectedFormHash}){
 // Reuse the generic evidence-bound planner only for synthetic loopback snapshots.
 const b=bindingFor({official_url:binding?.job?.url,source_hint:{provider:'join',account:binding?.job?.account}});
 if(binding.identity!==b.identity||snapshot?.mode!=='synthetic_fixture'||snapshot.url!==b.form.url||digest(snapshot)!==expectedFormHash||
   typeof snapshot.action!=='string'||!/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}\/fixture\/[a-z0-9-]+$/.test(snapshot.action))fail('JOIN_FIXTURE_ONLY');
 if(snapshot.hidden?.length||snapshot.method!=='post'||snapshot.enctype!=='multipart/form-data'||snapshot.submit_controls?.length!==1||
   snapshot.submit_controls.some(x=>x.action||x.method||x.name))fail('JOIN_UNSUPPORTED_FIXTURE_FORM');
 if(!Array.isArray(snapshot.fields)||snapshot.fields.some(x=>manual.test(String(x.key)+' '+String(x.label))||['checkbox','radio','password','date'].includes(x.type)))
   return {status:'pending_user',reason:'JOIN_MANUAL_FIELD',submission_enabled:false,register_write_allowed:false,items:[]};
 const {planFields}=require('./ats-adapters.cjs');
 const p=planFields({binding:b,snapshot,approvedAnswers,attachments,expectedFormHash});
 return {...p,register_write_allowed:false};
}
module.exports={parseJoinRole,bindingFor,reviewJoinPage,planJoinFixture};
