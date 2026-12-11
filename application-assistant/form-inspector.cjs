'use strict';
// Read-only form inspection and isolated local fixture fill. No live upload or submit.
const {digest,hash}=require('./runner.cjs');
const {roleURL}=require('./ats-adapters.cjs');
const fail=m=>{throw Error(m);};
async function inspect(page,binding,fixture=false){
  if(!binding?.form?.url)fail('BINDING_REQUIRED');
  const here=new URL(page.url());
  if(fixture){
    if(here.protocol!=='http:'||here.hostname!=='127.0.0.1'||!here.port||here.username||here.password||here.search||here.hash)fail('NOT_LOCAL_FIXTURE');
  }else if(roleURL(page.url()).url!==binding.form.url)fail('FORM_URL_CHANGED');
  const raw=await page.evaluate(()=>{
    const forms=[...document.forms],f=forms[0];
    const challenge=!!document.querySelector('iframe,[data-sitekey],[data-captcha],[data-human-only],input[name*="captcha" i],input[name*="recaptcha" i]');
    const text=s=>String(s||'').replace(/\s+/g,' ').trim().slice(0,600);
    if(forms.length!==1||!f)return {form_count:forms.length,manual_challenge:challenge,fields:[]};
    const elements=Array.from(f.elements);
    const hidden=elements.filter(e=>e.type==='hidden').map(e=>({name:e.name,type:e.type}));
    const fields=elements.filter(e=>!['hidden','submit','button','reset','image'].includes(e.type)).map(e=>{
      const labels=e.labels?Array.from(e.labels,l=>text(l.textContent)):[],aria=text(e.getAttribute('aria-label'));
      const labelledBy=(e.getAttribute('aria-labelledby')||'').split(/\s+/).filter(Boolean).map(id=>text(document.getElementById(id)?.textContent));
      return {key:e.name||e.id,label:text([...labels,aria,...labelledBy].filter(Boolean).join(' ')),
        type:e.type||'unknown',required:!!e.required||e.getAttribute('aria-required')==='true',disabled:!!e.disabled||e.getAttribute('aria-disabled')==='true',
        readonly:!!e.readOnly,options:e instanceof HTMLSelectElement?Array.from(e.options,o=>({value:o.value,label:text(o.textContent),disabled:o.disabled||!!o.closest('optgroup[disabled]')})):[],
        accept:(e.accept||'').split(',').map(s=>s.trim().toLowerCase()).filter(Boolean),multiple:!!e.multiple,
        max_length:Number.isInteger(e.maxLength)?e.maxLength:-1,min_length:Number.isInteger(e.minLength)?e.minLength:-1,
        pattern:e.getAttribute('pattern'),min:e.getAttribute('min'),max:e.getAttribute('max'),step:e.getAttribute('step'),
        visible:!!e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'};
    });
    return {form_count:forms.length,manual_challenge:challenge,fields,hidden,method:f.method,
      enctype:f.enctype,action:f.action,submit_controls:elements.filter(e=>e.type==='submit').map(e=>({name:e.name||'',label:text(e.textContent||e.value),action:e.getAttribute('formaction'),method:e.getAttribute('formmethod')}))};
  });
  if(raw.form_count!==1||raw.manual_challenge||raw.fields.length>150)fail('UNSUPPORTED_FORM');
  if(!fixture){
    // The action can be a different path on the ATS; it is never used for submission here.
    const action=new URL(raw.action);if(action.protocol!=='https:'||action.hostname!==here.hostname||action.username||action.password||action.port)fail('UNVERIFIED_FORM_ACTION');
  }else if(raw.action!==here.href)fail('FIXTURE_ACTION_CHANGED');
  return {url:binding.form.url,mode:fixture?'synthetic_fixture':'public_inspection',...raw};
}
async function inspectCandidateForm(page,binding){return inspect(page,binding,false);}
async function fillSyntheticFixture(page,binding,plan,files){
  // No external request (including browser-side async upload) may leave this page.
  const here=new URL(page.url());if(here.protocol!=='http:'||here.hostname!=='127.0.0.1'||!here.port)fail('NOT_LOCAL_FIXTURE');
  const before=await inspect(page,binding,true);
  if(plan.submission_enabled!==false||plan.identity!==binding.identity||plan.status!=='ready_for_review'||digest(before)!==plan.form_sha256)fail('PLAN_NOT_READY_OR_CHANGED');
  const context=page.context();
  await context.route('**/*',r=>r.abort());
  if(typeof context.routeWebSocket!=='function')fail('WEBSOCKET_GUARD_REQUIRED');
  await context.routeWebSocket('**/*',ws=>ws.close());
  for(const item of plan.items){
    if(!/^[A-Za-z][A-Za-z0-9_.:\[\]-]{0,119}$/.test(item.key))fail('UNSAFE_FIELD_KEY');
    const loc=page.locator('form').locator('[name='+JSON.stringify(item.key)+'],[id='+JSON.stringify(item.key)+']');
    if(await loc.count()!==1)fail('FIELD_NOT_UNIQUE');
    if(item.type==='file'){
      const bytes=files[item.key];if(!Buffer.isBuffer(bytes)||bytes.length!==item.attachment.size||hash(bytes)!==item.attachment.sha256)fail('ATTACHMENT_BYTES_MISMATCH');
      await loc.setInputFiles({name:item.attachment.name,mimeType:item.attachment.mime,buffer:bytes});
      const actual=await loc.evaluate(async e=>{const f=e.files[0];const sha=f?Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join(''):null;return {name:f?.name,size:f?.size,type:f?.type,count:e.files.length,sha};});
      if(actual.count!==1||actual.name!==item.attachment.name||actual.type!==item.attachment.mime||actual.size!==bytes.length||actual.sha!==item.attachment.sha256)fail('FILE_READBACK_FAILED');
    }else{
      if(item.type==='select-one')await loc.selectOption(item.value);else await loc.fill(item.value);
      if(await loc.inputValue()!==item.value)fail('FIELD_READBACK_FAILED');
    }
  }
  if(digest(await inspect(page,binding,true))!==plan.form_sha256||!(await page.locator('form').evaluate(f=>f.checkValidity())))fail('FINAL_FORM_QA_FAILED');
  return {status:'fixture_filled_verified',submission_enabled:false,form_sha256:plan.form_sha256};
}
module.exports={inspectCandidateForm,inspectFixtureForm:(p,b)=>inspect(p,b,true),fillSyntheticFixture};
