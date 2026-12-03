'use strict';
// Application Assistant V2: deliberately loopback-only synthetic pilot.
const fs = require('node:fs/promises');
const path = require('node:path');
const crypto = require('node:crypto');
const {createRequire} = require('node:module');
const VERSION = '2.0.0-pilot.2';
const hash = x => crypto.createHash('sha256').update(x).digest('hex');
const canonical = x => Array.isArray(x) ? '['+x.map(canonical).join(',')+']' :
  x && typeof x === 'object' ? '{'+Object.keys(x).sort().map(k=>JSON.stringify(k)+':'+canonical(x[k])).join(',')+'}' : JSON.stringify(x);
const digest = x => hash(canonical(x));
const exact = (obj, keys) => obj && typeof obj === 'object' && !Array.isArray(obj) &&
  Object.keys(obj).sort().join('|') === [...keys].sort().join('|');
const fail = m => { throw new Error(m); };
const idOK = s => typeof s === 'string' && /^test:[a-z0-9-]{1,64}$/.test(s);
const shaOK = s => typeof s === 'string' && /^[a-f0-9]{64}$/.test(s);
const expectedControls = [
  {name:'name',type:'text',required:true,disabled:false},
  {name:'email',type:'email',required:true,disabled:false},
  {name:'motivation',type:'textarea',required:true,disabled:false},
  {name:'experience',type:'select-one',required:true,disabled:false},
  {name:'cv',type:'file',required:true,disabled:false},
  {name:'',type:'submit',required:false,disabled:false}
];
function target(role) {
  let u; try {u=new URL(role.url);} catch {fail('INVALID_TARGET');}
  if(u.protocol!=='http:' || u.hostname!=='127.0.0.1' || !u.port || u.username || u.password ||
    u.search || u.hash || u.pathname!=='/apply/'+encodeURIComponent(role.vacancy_id) || u.href!==role.url) fail('TARGET_NOT_LOOPBACK_FIXTURE');
  return u;
}
function validate(batch, approval) {
  if(!exact(batch,['schema','mode','batch_id','roles']) || batch.schema!=='application-assistant.batch.v2' ||
     batch.mode!=='synthetic_pilot' || !idOK(batch.batch_id) || !Array.isArray(batch.roles) ||
     batch.roles.length<1 || batch.roles.length>5) fail('INVALID_BATCH');
  const ids=new Set();
  for(const r of batch.roles) {
    if(!exact(r,['vacancy_id','employer','title','url','package_version','answers','attachment','form_sha256']) ||
      !idOK(r.vacancy_id) || ids.has(r.vacancy_id) || r.employer!=='Synthetic Employer' ||
      r.title!=='Synthetic WordPress Developer' || r.package_version!=='fixture-v1' || !shaOK(r.form_sha256)) fail('INVALID_ROLE');
    ids.add(r.vacancy_id); target(r);
    if(!exact(r.answers,['name','email','motivation','experience']) ||
      r.answers.name!=='Synthetic Candidate' || r.answers.email!=='candidate@example.invalid' ||
      r.answers.motivation!=='Synthetic motivation for fixture only.' || !['1','2'].includes(r.answers.experience)) fail('UNVERIFIED_OR_NON_SYNTHETIC_ANSWERS');
    if(!exact(r.attachment,['name','sha256']) || r.attachment.name!=='Synthetic-CV.pdf' || !shaOK(r.attachment.sha256)) fail('INVALID_ATTACHMENT');
  }
  if(!exact(approval,['schema','mode','batch_sha256','approved_role_ids']) ||
     approval.schema!=='application-assistant.approval.v2' || approval.mode!=='synthetic_pilot' ||
     approval.batch_sha256!==digest(batch) || canonical(approval.approved_role_ids)!==canonical(batch.roles.map(r=>r.vacancy_id))) fail('APPROVAL_MISMATCH');
}
function fixtureForm(role) {
  return {action:role.url,method:'post',enctype:'multipart/form-data',controls:expectedControls,
    experienceOptions:[['','Choose'],['1','One year'],['2','Two years']],accept:'application/pdf',multiple:false};
}
async function inspect(page) {
  return page.evaluate(() => {
    if(document.forms.length!==1 || document.querySelector('iframe, [data-human-only], [data-captcha]')) throw Error('MANUAL_OR_AMBIGUOUS_FORM');
    const f=document.forms[0], s=f.elements.namedItem('experience'), file=f.elements.namedItem('cv');
    if(!(s instanceof HTMLSelectElement)||!(file instanceof HTMLInputElement)) throw Error('MISSING_FIELDS');
    return {action:f.action,method:f.method,enctype:f.enctype,
      controls:Array.from(f.elements,e=>({name:e.name,type:e.type,required:!!e.required,disabled:!!e.disabled})),
      experienceOptions:Array.from(s.options,o=>[o.value,o.text]),accept:file.accept,multiple:file.multiple};
  });
}
const formMatches = (snapshot,r) => digest(snapshot)===r.form_sha256 && digest(snapshot)===digest(fixtureForm(r));
async function reserve(dir,id,batchHash) {
  await fs.mkdir(dir,{recursive:true});
  const file=path.join(dir,hash(id)+'.json');
  let h;
  try {h=await fs.open(file,'wx',0o600);} catch(e) {if(e.code==='EEXIST') return null; throw e;}
  try {await h.writeFile(JSON.stringify({vacancy_id:id,batch_sha256:batchHash,state:'submission_unknown'}));await h.sync();}
  finally {await h.close();}
  return file;
}
async function runRole(browser, r, batchHash, cv, journalDir, dryRun) {
  let context, reserved=null, clicked=false;
  const result=(status,reason,extra={})=>({vacancy_id:r.vacancy_id,status,reason,...extra});
  try {
    if(!Buffer.isBuffer(cv) || cv.length>1048576 || cv.length<8 || cv.subarray(0,5).toString()!=='%PDF-' || hash(cv)!==r.attachment.sha256)
      return result('blocked','ATTACHMENT_MISMATCH');
    const u=target(r);
    context=await browser.newContext({serviceWorkers:'block',acceptDownloads:false});
    let armed=false, postCount=0, denied=false;
    await context.route('**/*', async route=>{
      const req=route.request(), method=req.method(), url=req.url();
      if(url!==u.href || (method!=='GET' && !(method==='POST' && armed && postCount===0))) {denied=true;return route.abort();}
      if(method==='POST') postCount++;
      // Explicit one-attempt transport: native Chromium may retry a dropped POST.
      // Never follow redirects, including redirects of the initial GET.
      try {
        const network=await route.fetch({maxRetries:0,maxRedirects:0,timeout:4500});
        if(network.status()>=300 && network.status()<400) {
          denied=true;return route.fulfill({status:502,json:{error:'REDIRECT_BLOCKED'}});
        }
        return route.fulfill({response:network});
      } catch {
        denied=true;return route.fulfill({status:502,json:{error:'NETWORK_OUTCOME_UNKNOWN'}});
      }
    });
    if(typeof context.routeWebSocket==='function') await context.routeWebSocket('**/*',ws=>{denied=true;ws.close();});
    else return result('blocked','WEBSOCKET_GUARD_UNAVAILABLE');
    const p=await context.newPage();
    p.setDefaultTimeout(4000);
    const response=await p.goto(u.href,{waitUntil:'domcontentloaded',timeout:6000});
    if(!response || !response.ok() || p.url()!==u.href || denied) return result('blocked','NAVIGATION_FAILED');
    let snapshot;
    try {snapshot=await inspect(p);} catch {return result('pending_user','UNSUPPORTED_OR_MANUAL_FORM');}
    if(!formMatches(snapshot,r)) return result('blocked','FORM_CHANGED');
    const form=p.locator('form');
    for(const name of ['name','email','motivation']) await form.locator('[name='+name+']').fill(r.answers[name]);
    await form.locator('[name=experience]').selectOption(r.answers.experience);
    await form.locator('[name=cv]').setInputFiles({name:r.attachment.name,mimeType:'application/pdf',buffer:cv});
    const readback=await form.evaluate(f=>{
      const e=f.elements;
      const file=e.cv.files[0];
      return {answers:{name:e.name.value,email:e.email.value,motivation:e.motivation.value,experience:e.experience.value},
        attachment:{name:file?.name,size:file?.size,type:file?.type},valid:f.checkValidity(),fileCount:e.cv.files.length};
    });
    if(!readback.valid || readback.fileCount!==1 || canonical(readback.answers)!==canonical(r.answers) ||
      readback.attachment.name!==r.attachment.name || readback.attachment.size!==cv.length ||
      readback.attachment.type!=='application/pdf' || denied || p.url()!==u.href || !formMatches(await inspect(p),r))
      return result('blocked','PRE_SUBMIT_QA_FAILED');
    if(dryRun) return result('ready','DRY_RUN_NO_POST');
    reserved=await reserve(journalDir,r.vacancy_id,batchHash);
    if(!reserved) return result('blocked','ALREADY_RESERVED_NO_RETRY');
    armed=true; clicked=true;
    const [receiptResponse]=await Promise.all([
      p.waitForResponse(res=>res.url()===u.href && res.request().method()==='POST',{timeout:6000}),
      form.locator('button[type=submit]').click({timeout:4000})
    ]);
    armed=false;
    let receipt;try {receipt=await receiptResponse.json();} catch {return result('submission_unknown','INVALID_RECEIPT');}
    if(denied || postCount!==1 || receiptResponse.status()!==201 || receipt.schema!=='synthetic.receipt.v1' ||
      receipt.vacancy_id!==r.vacancy_id || receipt.cv_sha256!==r.attachment.sha256 ||
      receipt.answers_sha256!==digest(r.answers) || !shaOK(receipt.receipt_id))
      return result('submission_unknown','UNVERIFIED_RECEIPT');
    const h=await fs.open(reserved,'r+');
    try {await h.truncate(0); await h.writeFile(JSON.stringify({vacancy_id:r.vacancy_id,batch_sha256:batchHash,state:'submitted_verified',receipt_id:receipt.receipt_id}));await h.sync();}
    finally {await h.close();}
    return result('submitted_verified','SYNTHETIC_RECEIPT_VERIFIED',{receipt_id:receipt.receipt_id});
  } catch {
    return result(reserved||clicked?'submission_unknown':'blocked',reserved||clicked?'POST_OUTCOME_UNCERTAIN':'BROWSER_OR_JOURNAL_ERROR');
  } finally {if(context) await context.close().catch(()=>{});}
}
async function runBatch({batch,approval,cv,journalDir,playwrightModule,dryRun=false}) {
  validate(batch,approval);
  if(!path.isAbsolute(journalDir)) fail('ABSOLUTE_JOURNAL_REQUIRED');
  const batchHash=digest(batch);
  const playwright=playwrightModule ? createRequire(path.resolve(playwrightModule))('playwright') : require('playwright');
  const browser=await playwright.chromium.launch({headless:true});
  try {
    const roles=[];
    for(const r of batch.roles) roles.push(await runRole(browser,r,batchHash,cv,journalDir,dryRun));
    return {schema:'application-assistant.result.v2',mode:'synthetic_pilot',runner_version:VERSION,
      batch_id:batch.batch_id,batch_sha256:batchHash,register_write_allowed:false,roles};
  } finally {await browser.close();}
}
module.exports={VERSION,hash,digest,canonical,fixtureForm,validate,runBatch};
