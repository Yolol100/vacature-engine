'use strict';
// Narrow native-form transport candidate. No secrets, scheduler, or live activation CLI.
const {createRequire}=require('node:module');
const crypto=require('node:crypto'),fs=require('node:fs/promises'),path=require('node:path');
const http=require('node:http'),https=require('node:https'),dns=require('node:dns/promises'),net=require('node:net');
const {hash,digest,canonical}=require('./runner.cjs');
const {exactRoute,planFields}=require('./ats-adapters.cjs');
const {inspectCandidateForm,inspectFixtureForm}=require('./form-inspector.cjs');
const VERSION='2.2.1-review.1',fail=m=>{throw Error(m);};
// Review builds cannot be promoted by a caller-controlled key or flag.
// A separately reviewed, owner-provisioned release host is required.
const PRODUCTION_RELEASE_ACCEPTED=false;
const sha=x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x);
const isDate=x=>typeof x==='string'&&Number.isFinite(Date.parse(x));
const fields=['role_verified','employer_permits_automation','eligible_nl_remote','salary_verified','candidate_evidence_verified','package_render_verified','privacy_ai_rules_verified','history_clear','mailbox_history_checked','live_config_checked','exact_form_verified','independent_review_passed','register_writer_ready','runtime_verified'];
const exact=(o,keys)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).sort().join('|')===[...keys].sort().join('|');
function verifyPermit(trustKey,permit,purpose,mode,payload,now=Date.now()){
 if(!exact(permit,['claims','signature'])||!exact(permit.claims,['schema','purpose','mode','payload_sha256','batch_sha256','issued_at','expires_at','checks'])||
   permit.claims.schema!=='application-assistant.permit.v2'||permit.claims.purpose!==purpose||permit.claims.mode!==mode||
   permit.claims.payload_sha256!==digest(payload)||!sha(permit.claims.batch_sha256)||!isDate(permit.claims.issued_at)||!isDate(permit.claims.expires_at)||
   !/^[A-Za-z0-9_-]{86}$/.test(permit.signature||''))fail('PERMIT_INVALID');
 const c=permit.claims,issued=Date.parse(c.issued_at),until=Date.parse(c.expires_at);
 if(issued>now||until<=now||until-issued>15*60*1000||until<=issued)fail('PERMIT_EXPIRED_OR_FUTURE');
 if(!exact(c.checks,fields)||fields.some(k=>c.checks[k]!==true))fail('PREFLIGHT_NOT_COMPLETE');
 if(trustKey.asymmetricKeyType!=='ed25519'||!crypto.verify(null,Buffer.from(canonical(c)),trustKey,Buffer.from(permit.signature,'base64url')))fail('PERMIT_SIGNATURE_INVALID');
 return c;
}
function publicIPv4(ip){
 if(net.isIP(ip)!==4)return false;
 const [a,b,c]=ip.split('.').map(Number);
 // Deny special-use, private, link-local, multicast, documentation and benchmarking.
 return !(a===0||a===10||a===127||a>=224||(a===100&&b>=64&&b<=127)||(a===169&&b===254)||(a===172&&b>=16&&b<=31)||
  (a===192&&(b===168||b===0||(b===88&&c===99)))||(a===198&&(b===18||b===19||(b===51&&c===100)))||(a===203&&b===0&&c===113));
}
async function pinnedAddress(u,mode){
 if(mode==='synthetic_fixture'){if(u.protocol!=='http:'||u.hostname!=='127.0.0.1'||!u.port)fail('FIXTURE_ONLY');return '127.0.0.1';}
 if(u.protocol!=='https:'||u.port||u.username||u.password||net.isIP(u.hostname))fail('HTTPS_EXACT_HOST_REQUIRED');
 const ips=await dns.resolve4(u.hostname);
 if(!ips.length||ips.some(ip=>!publicIPv4(ip)))fail('NONPUBLIC_DNS');
 return ips[0];
}
async function wire(u,address,method,headers,body){
 const driver=u.protocol==='https:'?https:http;
 return new Promise((resolve,reject)=>{
   // Direct pinned IPv4 connection, normal TLS SNI and certificate validation.
   // No agent, redirect, automatic retry, proxy, cookies or alternate destination.
   let done=false;let req;const end=(e,v)=>{if(done)return;done=true;clearTimeout(timer);e?reject(e):resolve(v);};
   const timer=setTimeout(()=>{req?.destroy();end(Error('NETWORK_TIMEOUT'));},8000);
   try{
    req=driver.request({protocol:u.protocol,hostname:address,port:u.port||(u.protocol==='https:'?443:80),
      servername:u.hostname,rejectUnauthorized:true,path:u.pathname+u.search,method,agent:false,
      headers:{host:u.host,accept:'text/html,application/json',...headers}},res=>{
      const chunks=[];let n=0;
      res.on('data',b=>{n+=b.length;if(n>2097152){res.destroy();end(Error('RESPONSE_TOO_LARGE'));}else chunks.push(b);});
      res.on('error',e=>end(e));res.on('aborted',()=>end(Error('RESPONSE_ABORTED')));
      res.on('end',()=>end(null,{status:res.statusCode,headers:res.headers,bytes:Buffer.concat(chunks)}));
    });
    req.on('error',e=>end(e));if(body)req.end(body);else req.end();
   }catch(e){end(e);}
 });
}
async function validateMultipart(body,contentType,plan){
 if(!Buffer.isBuffer(body)||!body.length||body.length>25*1024*1024||typeof contentType!=='string'||!/^multipart\/form-data;\s*boundary=[A-Za-z0-9'()+_,.\/:=?-]{1,200}$/i.test(contentType))fail('UNEXPECTED_POST_ENCODING');
 const data=await new Request('http://127.0.0.1/',{method:'POST',headers:{'content-type':contentType},body}).formData();
 const keys=Array.from(data.keys()).sort(),expected=plan.items.map(x=>x.key).sort();
 if(canonical(keys)!==canonical(expected))fail('UNAPPROVED_POST_FIELDS');
 for(const item of plan.items){
   const v=data.get(item.key);
   if(item.type==='file'){
    if(typeof v?.arrayBuffer!=='function'||v.name!==item.attachment.name||v.type!==item.attachment.mime||
      v.size!==item.attachment.size||hash(Buffer.from(await v.arrayBuffer()))!==item.attachment.sha256)fail('POST_ATTACHMENT_MISMATCH');
   }else if(v!==item.value)fail('POST_VALUE_MISMATCH');
 }
}
async function reserve(dir,identity,payload,claims,attemptedAt){
 const fn=path.join(dir,hash(identity)+'.json');let h;
 try{h=await fs.open(fn,'wx',0o600);}catch(e){if(e.code==='EEXIST')return null;throw e;}
 try{await h.writeFile(JSON.stringify({schema:'application-assistant.attempt.v2',identity_sha256:hash(identity),
    role_identity:identity,vacancy_id:payload.role.vacancy_id,role_sha256:digest(payload.role),package_sha256:payload.role.package_sha256,
    payload_sha256:digest(payload),batch_sha256:claims.batch_sha256,attempted_at:attemptedAt,status:'submission_unknown'}));await h.sync();}
 finally{await h.close();}
 return fn;
}
function roleAndRoute(payload,mode){
 if(!exact(payload,['role','form_sha256','approved_answers','attachments','target','receipt_rule'])||!sha(payload.form_sha256))fail('INVALID_PAYLOAD');
 const r=payload.role;
 if(!r||typeof r.vacancy_id!=='string'||!r.vacancy_id||!sha(r.package_sha256)||!r.cv_file_name||!r.title||!r.employer)fail('INVALID_ROLE');
 const binding=exactRoute(r);
 if(!exact(payload.target,['get_url','post_url'])||payload.target.get_url!==payload.target.post_url)fail('ONLY_SAME_URL_NATIVE_FORM_SUPPORTED');
 const u=new URL(payload.target.get_url);
 if(mode==='synthetic_fixture'){
  if(!r.vacancy_id.startsWith('test:')||r.employer!=='Synthetic Employer'||u.protocol!=='http:'||u.hostname!=='127.0.0.1'||!u.port||
    u.pathname!=='/fixture/'+encodeURIComponent(r.vacancy_id)||u.search||u.hash||u.username||u.password)fail('INVALID_FIXTURE_TARGET');
 }else{
  if(r.vacancy_id.startsWith('test:')||r.employer==='Synthetic Employer'||payload.target.get_url!==binding.form.url)fail('INVALID_PRODUCTION_TARGET');
 }
 const rule=payload.receipt_rule;
 if(!exact(rule,['kind','status_code','job_id_field','receipt_id_field','success_field','success_value'])||rule.kind!=='exact_json_identity'||
  ![200,201].includes(rule.status_code)||!/^[a-zA-Z][a-zA-Z0-9_]{0,63}$/.test(rule.job_id_field)||
  !/^[a-zA-Z][a-zA-Z0-9_]{0,63}$/.test(rule.receipt_id_field)||!/^[a-zA-Z][a-zA-Z0-9_]{0,63}$/.test(rule.success_field)||new Set([rule.job_id_field,rule.receipt_id_field,rule.success_field]).size!==3||!(rule.success_value===true||['submitted','received','success'].includes(rule.success_value)))fail('RECEIPT_RULE_INVALID');
 return {binding,u};
}
function receipt(response,payload,binding,claims,mode){
 if(!response||response.status!==payload.receipt_rule.status_code||!String(response.headers['content-type']).toLowerCase().includes('application/json'))return null;
 let o;try{o=JSON.parse(response.bytes.toString('utf8'));}catch{return null;}
 const rule=payload.receipt_rule;
 if(!o||typeof o!=='object'||Array.isArray(o)||o.error||o.errors||o.success===false||!Object.hasOwn(o,rule.success_field)||o[rule.success_field]!==rule.success_value||!Object.hasOwn(o,rule.job_id_field)||String(o[rule.job_id_field])!==binding.job.job_id||!Object.hasOwn(o,rule.receipt_id_field)||
   typeof o[rule.receipt_id_field]!=='string'||!/^[A-Za-z0-9_.:-]{8,200}$/.test(o[rule.receipt_id_field]))return null;
 return {vacancy_id:payload.role.vacancy_id,role_identity:binding.identity,package_sha256:payload.role.package_sha256,
   approval_batch_sha256:claims.batch_sha256,kind:'provider_receipt',synthetic:mode==='synthetic_fixture',status:'submitted_verified',
   evidence_ref_sha256:hash(response.bytes),occurred_at:''}; // Receipt does not establish submission time.
}
function createExecutor({mode,trustPublicKey,approvedJournalDirectory,playwrightModule,productionEnabled=false}){
 if(!['synthetic_fixture','production'].includes(mode)||typeof trustPublicKey!=='string'||!path.isAbsolute(approvedJournalDirectory))fail('INVALID_EXECUTOR_CONFIG');
 if(mode==='production'&&(!PRODUCTION_RELEASE_ACCEPTED||productionEnabled!==true))fail('PRODUCTION_DISABLED');
 // Trust key, enablement, module path and fixed journal are provided by the owner-controlled host, never by a batch.
 const key=crypto.createPublicKey(trustPublicKey);
 if(key.asymmetricKeyType!=='ed25519')fail('INVALID_TRUST_KEY');
 return async function execute({payload,permit,files}){
  const claims=verifyPermit(key,permit,'execute_exact_role',mode,payload);
  const {binding,u}=roleAndRoute(payload,mode),r=payload.role;
  const base={schema:'application-assistant.execution.v2',mode,version:VERSION,vacancy_id:r.vacancy_id,role_identity:binding.identity,
    role_sha256:digest(r),package_sha256:r.package_sha256,payload_sha256:digest(payload),batch_sha256:claims.batch_sha256,register_write_allowed:false};
  const out=(status,reason,extra={})=>({...base,status,reason,...extra});
  let browser,context,journal=null,response=null,attemptedAt='',armed=false,sent=false,denied=false;
  try{
   // The caller must provision a fixed, private directory before use; no per-batch journal path.
   const real=await fs.realpath(approvedJournalDirectory);
   if(path.resolve(real)!==path.resolve(approvedJournalDirectory)||!(await fs.stat(real)).isDirectory())return out('blocked','JOURNAL_PATH_NOT_CANONICAL');
   const journalName=path.join(real,hash(binding.identity)+'.json');
   try{await fs.stat(journalName);return out('blocked','EXISTING_ATTEMPT_NO_RETRY');}catch(e){if(e.code!=='ENOENT')throw e;}
   const address=await pinnedAddress(u,mode);
   const pw=playwrightModule?createRequire(path.resolve(playwrightModule))('playwright'):require('playwright');
   browser=await pw.chromium.launch({headless:true});
   context=await browser.newContext({javaScriptEnabled:false,serviceWorkers:'block',acceptDownloads:false});
   if(typeof context.routeWebSocket!=='function')return out('blocked','WEBSOCKET_GUARD_UNAVAILABLE');
   await context.routeWebSocket('**/*',ws=>{denied=true;ws.close();});
   let initialGets=0,plan;
   await context.route('**/*',async route=>{
    const req=route.request(),method=req.method();
    if(req.url()!==u.href||!req.isNavigationRequest()||
      (method!=='GET'&&!(method==='POST'&&armed&&!sent))){denied=true;return route.abort();}
    try{
     if(method==='GET'){
      if(initialGets++!==0){denied=true;return route.abort();}
      const page=await wire(u,address,'GET',{},null);
      if(page.status!==200||!String(page.headers['content-type']).toLowerCase().includes('text/html')||page.headers['set-cookie']||page.headers.location){
        denied=true;return route.fulfill({status:502,body:'Unsupported response'});
      }
      // A stricter additional CSP; never remove the original policy.
      const csp="default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'";
      const original=page.headers['content-security-policy'];
      return route.fulfill({status:200,headers:{'content-type':page.headers['content-type'],'content-security-policy':original?original+', '+csp:csp},body:page.bytes});
     }
     sent=true; // Consumed even if validation, TLS or network fails; no retry.
     const body=req.postDataBuffer(),ct=req.headers()['content-type'];
     await validateMultipart(body,ct,plan);
     if(denied)fail('UNEXPECTED_NETWORK');
     response=await wire(u,address,'POST',{'content-type':ct,'content-length':String(body.length),origin:u.origin,referer:u.href},body);
     // Never follow a redirect or run arbitrary response HTML.
     return route.fulfill({status:200,contentType:'text/plain',body:'Request completed; evidence checked separately.'});
    }catch{denied=true;return route.fulfill({status:502,body:'Request blocked or outcome unknown'}).catch(()=>{});}
   });
   const page=await context.newPage();page.setDefaultTimeout(5000);
   const nav=await page.goto(u.href,{waitUntil:'domcontentloaded',timeout:12000});
   if(!nav?.ok()||page.url()!==u.href||denied)return out('blocked','FORM_NAVIGATION_BLOCKED');
   const inspect=()=>mode==='synthetic_fixture'?inspectFixtureForm(page,binding):inspectCandidateForm(page,binding);
   const snapshot=await inspect();
   const extra=await page.locator('form').evaluate(f=>({target:f.target,novalidate:f.noValidate,base:!!document.querySelector('base'),submit:Array.from(f.elements).filter(e=>e.type==='submit').map(e=>({target:e.formTarget,novalidate:e.formNoValidate})),external:Array.from(f.elements).some(e=>!f.contains(e))}));
   if(extra.target&&extra.target!=='_self'||extra.novalidate||extra.base||extra.external||extra.submit.some(e=>e.target||e.novalidate))return out('pending_user','UNAPPROVED_FORM_DESTINATION_OR_VALIDATION');
   if(snapshot.method!=='post'||snapshot.enctype!=='multipart/form-data'||snapshot.action!==u.href||snapshot.hidden.length||
     snapshot.submit_controls.length!==1||snapshot.submit_controls[0].name||snapshot.submit_controls[0].action||snapshot.submit_controls[0].method)
      return out('pending_user','NATIVE_FORM_CONSTRAINT');
   plan=planFields({binding,snapshot,approvedAnswers:payload.approved_answers,attachments:payload.attachments,expectedFormHash:payload.form_sha256});
   // No unchecked manual fields, even if optional; no unchecked browser defaults.
   if(plan.status!=='ready_for_review'||plan.items.length!==snapshot.fields.length)return out('pending_user','UNSUPPORTED_OR_UNAPPROVED_FIELDS');
   if(!files||canonical(Object.keys(files).sort())!==canonical(plan.items.filter(i=>i.type==='file').map(i=>i.key).sort()))return out('blocked','FILE_SET_MISMATCH');
   for(const item of plan.items){
    const loc=page.locator('form').locator('[name='+JSON.stringify(item.key)+']');
    if(await loc.count()!==1)return out('blocked','FIELD_AMBIGUOUS');
    if(item.type==='file'){
     const b=files[item.key];
     if(!Buffer.isBuffer(b)||b.length!==item.attachment.size||hash(b)!==item.attachment.sha256)return out('blocked','CV_HASH_MISMATCH');
     if((item.attachment.mime==='application/pdf'&&b.subarray(0,5).toString()!=='%PDF-')||
       (item.attachment.mime!=='application/pdf'&&b.subarray(0,4).toString('hex')!=='504b0304'))return out('blocked','ATTACHMENT_FORMAT_MISMATCH');
     await loc.setInputFiles({name:item.attachment.name,mimeType:item.attachment.mime,buffer:b});
    }else if(item.type==='select-one')await loc.selectOption(item.value);else await loc.fill(item.value);
   }
   const form=page.locator('form'),button=form.locator('button[type="submit"],input[type="submit"]');
   if(await button.count()!==1||!await button.isEnabled()||digest(await inspect())!==payload.form_sha256||
     !(await form.evaluate(f=>f.checkValidity()))||denied||page.url()!==u.href)return out('blocked','FINAL_QA_FAILED');
   // Read every browser value and attachment byte immediately before arming.
   for(const item of plan.items){
    const loc=form.locator('[name='+JSON.stringify(item.key)+']');
    if(item.type==='file'){
     const f=await loc.evaluate(async e=>{const x=e.files[0];return {count:e.files.length,name:x?.name,type:x?.type,size:x?.size,bytes:x?Array.from(new Uint8Array(await x.arrayBuffer())):[]};});
     if(f.count!==1||f.name!==item.attachment.name||f.type!==item.attachment.mime||f.size!==item.attachment.size||hash(Buffer.from(f.bytes))!==item.attachment.sha256)return out('blocked','BROWSER_FILE_MISMATCH');
    }else if(await loc.inputValue()!==item.value)return out('blocked','BROWSER_VALUE_MISMATCH');
   }
   verifyPermit(key,permit,'execute_exact_role',mode,payload);
   attemptedAt=new Date().toISOString();
   journal=await reserve(real,binding.identity,payload,claims,attemptedAt);
   if(!journal)return out('blocked','EXISTING_ATTEMPT_NO_RETRY');
   armed=true;
   await button.click({timeout:12000});
   armed=false;
   const evidence=(!denied&&sent)?receipt(response,payload,binding,claims,mode):null;
   if(!evidence)return out('submission_unknown','RECEIPT_NOT_VERIFIED',{attempted_at:attemptedAt});
   // Never delete the reservation. Receipt stored separately with exclusive creation.
   const h=await fs.open(journal+'.receipt','wx',0o600);
   try{await h.writeFile(JSON.stringify(evidence));await h.sync();}finally{await h.close();}
   return out('submitted_verified','EXACT_PROVIDER_RECEIPT',{attempted_at:attemptedAt,evidence});
  }catch{return out(journal?'submission_unknown':'blocked',journal?'POST_OUTCOME_UNCERTAIN':'EXECUTION_BLOCKED',attemptedAt?{attempted_at:attemptedAt}:{});}
  finally{if(context)await context.close().catch(()=>{});if(browser)await browser.close().catch(()=>{});}
 };
}
module.exports={VERSION,fields,verifyPermit,publicIPv4,validateMultipart,createExecutor};
