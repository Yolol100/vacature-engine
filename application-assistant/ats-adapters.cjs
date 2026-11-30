'use strict';
// Provider-specific public role binding. No employer API keys, POST or live form actions.
const {digest,hash}=require('./runner.cjs');
const {parseJoinRole}=require('./join-adapter.cjs');
const stop=code=>{throw Error(code);};
const slug=s=>typeof s==='string'&&/^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$/.test(s)&&!['.','..'].includes(s);
const uuid=s=>typeof s==='string'&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(s);
const numeric=s=>typeof s==='string'&&/^[1-9][0-9]{0,19}$/.test(s);
const ghHosts=new Set(['boards.greenhouse.io','job-boards.greenhouse.io','boards.eu.greenhouse.io','job-boards.eu.greenhouse.io']);
const leverHosts=new Set(['jobs.lever.co','jobs.eu.lever.co']);
function roleURL(raw){
  if(typeof raw!=='string'||raw.length>2048||raw!==raw.trim()||!/^https:\/\/[A-Za-z0-9.-]+\//.test(raw)||raw.includes('%')||raw.includes('\\')||raw.includes('?')||raw.includes('#')||/\/\.{1,2}(?:\/|$)/.test(raw))stop('UNSAFE_ATS_URL');
  let u;try{u=new URL(raw);}catch{stop('UNSAFE_ATS_URL');}
  if(u.protocol!=='https:'||u.username||u.password||u.port||u.search||u.hash||u.pathname.includes('//'))stop('UNSAFE_ATS_URL');
  const host=u.hostname,parts=u.pathname.replace(/\/$/,'').split('/').slice(1);
  if(host==='join.com')return parseJoinRole(raw);
  let provider,account,jobId,kind,apiUrl=null;
  if(ghHosts.has(host)&&parts.length===3&&slug(parts[0])&&parts[1]==='jobs'&&numeric(parts[2])){
    provider='greenhouse';account=parts[0];jobId=parts[2];kind='job_or_form';
    // EU endpoint must be independently confirmed; do not guess a cross-region API.
    if(!host.includes('.eu.'))apiUrl='https://boards-api.greenhouse.io/v1/boards/'+account+'/jobs/'+jobId+'?questions=true';
  }else if(leverHosts.has(host)&&[2,3].includes(parts.length)&&slug(parts[0])&&uuid(parts[1])&&(parts.length===2||parts[2]==='apply')){
    provider='lever';account=parts[0];jobId=parts[1].toLowerCase();kind=parts.length===3?'form':'job';
    apiUrl='https://'+(host==='jobs.eu.lever.co'?'api.eu.lever.co':'api.lever.co')+'/v0/postings/'+account+'/'+jobId+'?mode=json';
  }else if(host==='jobs.ashbyhq.com'&&[2,3].includes(parts.length)&&slug(parts[0])&&uuid(parts[1])&&(parts.length===2||parts[2]==='application')){
    provider='ashby';account=parts[0];jobId=parts[1].toLowerCase();kind=parts.length===3?'form':'job';
    apiUrl='https://api.ashbyhq.com/posting-api/job-board/'+account;
  }else if(host.endsWith('.recruitee.com')&&slug(host.slice(0,-'.recruitee.com'.length))&&!host.slice(0,-'.recruitee.com'.length).includes('.')&&[2,4].includes(parts.length)&&parts[0]==='o'&&slug(parts[1])&&(parts.length===2||(parts[2]==='c'&&parts[3]==='new'))){
    provider='recruitee';account=host.slice(0,-'.recruitee.com'.length);jobId=parts[1];kind=parts.length===4?'form':'job';
  }else stop('UNSUPPORTED_EXACT_ATS_ROUTE');
  return {provider,account,job_id:jobId,host,kind,url:'https://'+host+'/'+parts.join('/'),api_url:apiUrl};
}
function identity(a){return [a.provider,a.host.includes('.eu.')?'eu':'global',a.account,a.job_id].join('|');}
function sameRole(a,b){return identity(a)===identity(b);}
function exactRoute({official_url,application_url,source_hint}){
  const job=roleURL(official_url),form=roleURL(application_url);
  if(!source_hint||source_hint.provider!==job.provider||source_hint.account!==job.account||!sameRole(job,form))stop('ATS_IDENTITY_MISMATCH');
  if(job.provider==='join')stop('JOIN_MANUAL_HANDOFF_REQUIRED');
  if(job.provider!=='greenhouse'&&(job.kind!=='job'||form.kind!=='form'))stop('EXACT_FORM_REQUIRED');
  if(job.provider==='greenhouse'&&job.url!==form.url)stop('EXACT_FORM_REQUIRED');
  return {provider:job.provider,identity:identity(job),job,form,public_api_url:job.api_url,requires_independent_employer_verification:true};
}
function verifyPublicPosting(binding,body){
  const {job,form}=binding;let record;
  if(!body||typeof body!=='object')stop('PUBLIC_POSTING_MISSING');
  if(job.provider==='greenhouse'){
    if(!job.api_url||String(body.id)!==job.job_id||!Array.isArray(body.questions))stop('POSTING_MISMATCH');
    record={title:body.title,job_url:body.absolute_url,form_url:form.url,questions:body.questions};
  }else if(job.provider==='lever'){
    if(String(body.id).toLowerCase()!==job.job_id)stop('POSTING_MISMATCH');
    record={title:body.text,job_url:body.hostedUrl,form_url:body.applyUrl};
  }else if(job.provider==='ashby'){
    if(!Array.isArray(body.jobs))stop('POSTING_MISMATCH');
    const matches=body.jobs.filter(r=>{try{return sameRole(job,roleURL(r.jobUrl))&&roleURL(r.jobUrl).kind==='job';}catch{return false;}});
    if(matches.length!==1||matches[0].isListed!==true)stop('POSTING_MISSING_OR_UNLISTED');
    const r=matches[0];record={title:r.title,job_url:r.jobUrl,form_url:r.applyUrl};
  }else stop('PUBLIC_API_REQUIRES_SEPARATE_PERMISSION');
  if(typeof record.title!=='string'||!record.title.trim()||record.title.length>300)stop('MISSING_TITLE');
  const returnedJob=roleURL(record.job_url),returnedForm=roleURL(record.form_url);
  if(!sameRole(job,returnedJob)||returnedJob.url!==job.url||returnedForm.url!==form.url)stop('POSTING_URL_MISMATCH');
  return {identity:binding.identity,title:record.title,official_url:job.url,application_url:form.url,
    public_posting_verified:true,provider_questions:record.questions||null,
    employer_verified:false,active_form_verified:false,submission_enabled:false};
}
async function fetchPublicPosting(binding,{timeoutMs=8000,maxBytes=2097152}={}){
  // A new binding is recomputed from the caller's exact URLs; never fetch arbitrary input.
  const checked=exactRoute({official_url:binding.job.url,application_url:binding.form.url,
    source_hint:{provider:binding.provider,account:binding.job.account}});
  const url=checked.public_api_url;
  if(!url||url!==binding.public_api_url||checked.identity!==binding.identity)stop('PUBLIC_API_NOT_ALLOWED');
  if(!Number.isInteger(timeoutMs)||timeoutMs<1||timeoutMs>15000||!Number.isInteger(maxBytes)||maxBytes<1||maxBytes>2097152)stop('INVALID_LIMITS');
  const response=await fetch(url,{method:'GET',redirect:'error',credentials:'omit',headers:{Accept:'application/json'},signal:AbortSignal.timeout(timeoutMs)});
  if(!response.ok||response.url!==url||!response.headers.get('content-type')?.includes('json')||!response.body)stop('PUBLIC_API_UNVERIFIED');
  const reader=response.body.getReader(),parts=[];let size=0;
  try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>maxBytes)stop('PUBLIC_API_TOO_LARGE');parts.push(Buffer.from(value));}}
  finally{await reader.cancel().catch(()=>{});}
  let data;try{data=JSON.parse(Buffer.concat(parts).toString('utf8'));}catch{stop('PUBLIC_API_INVALID_JSON');}
  return verifyPublicPosting(checked,data);
}
const textTypes=new Set(['text','email','tel','url','number','textarea','select-one']);
const safeKey=s=>typeof s==='string'&&/^[A-Za-z][A-Za-z0-9_.:\[\]-]{0,119}$/.test(s);
const manual=/consent|privacy|gdpr|signature|attest|certif|declar|authoriz|work.?right|work.?permit|visa|sponsor|citizen|nationalit|gender|race|ethnic|disab|religio|veteran|\bage\b|date.?of.?birth|salary|compensation|start.?date|availability|captcha|assessment|quiz|assessment|legal|criminal|handtekening|toestemming|werkvergunning|salaris|beschikbaarheid/i;
function planFields({binding,snapshot,approvedAnswers,attachments,expectedFormHash}){
  if(!binding||!snapshot||!Array.isArray(snapshot.fields)||snapshot.fields.length>150||!snapshot.fields.length||snapshot.url!==binding.form.url||snapshot.form_count!==1||snapshot.manual_challenge!==false)stop('FORM_UNVERIFIED');
  if(digest(snapshot)!==expectedFormHash)stop('FORM_CHANGED');
  if(!approvedAnswers||typeof approvedAnswers!=='object'||Array.isArray(approvedAnswers)||!attachments||typeof attachments!=='object'||Array.isArray(attachments))stop('INVALID_ANSWERS');
  const items=[],blocked=[],seen=new Set();
  for(const field of snapshot.fields){
    const {key,label,type,required,disabled,readonly,options,accept,multiple,max_length,min_length,pattern,min,max,step,visible}=field;
    if(!safeKey(key)||seen.has(key)||typeof label!=='string'||!label.trim()||label.length>600||typeof required!=='boolean'||typeof disabled!=='boolean'||typeof readonly!=='boolean')stop('AMBIGUOUS_FORM_FIELD');
    seen.add(key);
    const answer=Object.hasOwn(approvedAnswers,key)?approvedAnswers[key]:null;
    const attachment=Object.hasOwn(attachments,key)?attachments[key]:null;
    if(disabled||readonly||visible===false){if(answer||attachment||required)blocked.push({key,reason:'DISABLED_OR_READONLY'});continue;}
    if(manual.test(key+' '+label)||(!textTypes.has(type)&&type!=='file')){
      if(required||answer||attachment)blocked.push({key,reason:'MANUAL_FIELD'});continue;
    }
    if(type==='file'){
      if(!attachment){if(required)blocked.push({key,reason:'MISSING_ATTACHMENT'});continue;}
      if(answer||multiple||typeof attachment.name!=='string'||!/^[A-Za-z0-9][A-Za-z0-9_. -]{0,119}\.(pdf|docx)$/i.test(attachment.name)||
        (attachment.name.toLowerCase().endsWith('.pdf')?attachment.mime!=='application/pdf':attachment.mime!=='application/vnd.openxmlformats-officedocument.wordprocessingml.document')||!/^[a-f0-9]{64}$/.test(attachment.sha256)||!Number.isInteger(attachment.size)||attachment.size<1||attachment.size>10485760||
        !Array.isArray(accept)||!accept.length||!accept.some(a=>a===attachment.mime||a==='.'+attachment.name.split('.').pop().toLowerCase())){blocked.push({key,reason:'ATTACHMENT_CONSTRAINT'});continue;}
      items.push({key,type:'file',attachment});continue;
    }
    if(attachment){blocked.push({key,reason:'UNEXPECTED_ATTACHMENT'});continue;}
    if(!answer){if(required)blocked.push({key,reason:'MISSING_VERIFIED_ANSWER'});continue;}
    if(answer.class!=='verified_factual'&&answer.class!=='approved_reuse'&&answer.class!=='evidence_bound_draft'){blocked.push({key,reason:'UNVERIFIED_ANSWER'});continue;}
    const v=answer.value;
    if(typeof v!=='string'||!v.trim()||v.length>10000||typeof answer.evidence_ref!=='string'||!answer.evidence_ref.trim()||(Number.isInteger(max_length)&&max_length>=0&&v.length>max_length)||(Number.isInteger(min_length)&&min_length>=0&&v.length<min_length)||pattern!==null&&pattern!==undefined||min!==null&&min!==undefined||max!==null&&max!==undefined||step!==null&&step!==undefined||
      (type==='select-one'&&(!Array.isArray(options)||!options.some(o=>o.value===v&&!o.disabled)))||
      (type==='email'&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v))||
      (type==='url'&&!/^https:\/\/[^\s]+$/.test(v))||
      (type==='number'&&!/^-?\d+(?:\.\d+)?$/.test(v))){blocked.push({key,reason:'FIELD_CONSTRAINT'});continue;}
    items.push({key,type,value:v,evidence_ref:answer.evidence_ref});
  }
  for(const k of [...Object.keys(approvedAnswers),...Object.keys(attachments)])if(!seen.has(k))stop('UNKNOWN_APPROVED_FIELD');
  return {schema:'application-assistant.field-plan.v2',identity:binding.identity,form_sha256:expectedFormHash,
    status:blocked.length?'pending_user':'ready_for_review',blocked,items,submission_enabled:false};
}
module.exports={roleURL,identity,exactRoute,verifyPublicPosting,fetchPublicPosting,planFields};
