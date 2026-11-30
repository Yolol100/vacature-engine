'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),http=require('node:http');
const {createRequire}=require('node:module');
const {digest,hash}=require('./runner.cjs');
const {roleURL,exactRoute,verifyPublicPosting,planFields}=require('./ats-adapters.cjs');
const {inspectFixtureForm,fillSyntheticFixture}=require('./form-inspector.cjs');
const {planRegistration,verifyFreshPlan,verifyRegistrationReadback}=require('./register-reconciliation.cjs');
const {readSpec,snapshotFromReadback,prepareNativeBatch}=require('./native-register-connector.cjs');
const uid='11111111-1111-4111-8111-111111111111';
const routes={
 greenhouse:['https://job-boards.greenhouse.io/example/jobs/123','https://job-boards.greenhouse.io/example/jobs/123','example'],
 lever:['https://jobs.lever.co/example/'+uid,'https://jobs.lever.co/example/'+uid+'/apply','example'],
 ashby:['https://jobs.ashbyhq.com/example/'+uid,'https://jobs.ashbyhq.com/example/'+uid+'/application','example'],
 recruitee:['https://example.recruitee.com/o/wordpress-developer','https://example.recruitee.com/o/wordpress-developer/c/new','example']
};
const bind=(p,urls=routes[p])=>exactRoute({official_url:urls[0],application_url:urls[1],source_hint:{provider:p,account:urls[2]}});
const clone=x=>JSON.parse(JSON.stringify(x));
const pdf=Buffer.from('%PDF-1.4\nSynthetic fixture only\n%%EOF\n'),docx=Buffer.from('PK\x03\x04Synthetic attachment fixture only');
const fixtures={
 greenhouse:['first_name','email','resume','application_question'],
 lever:['name','email','resume','comments'],
 ashby:['candidate_name','email','resume','motivation'],
 recruitee:['name','email','cv','cover_letter']
};
const reports=[];
async function test(name,fn){try{await fn();reports.push({name,status:'PASS'});console.log('PASS '+name);}
catch(e){reports.push({name,status:'FAIL',reason:e.message.slice(0,500)});console.log('FAIL '+name+' '+e.message);}}
function formHTML(p,extra=''){
 const [n,e,f,m]=fixtures[p];
 return '<!doctype html><title>Fixture</title><form method="post" enctype="multipart/form-data"><label>Candidate Name<input name="'+n+'" required></label><label>Email<input type="email" name="'+e+'" required></label><label>CV<input type="file" name="'+f+'" accept=".pdf,.docx" required></label><label>Motivation<textarea name="'+m+'" maxlength="100" required></textarea></label><label>Experience<select name="experience" required><option value="">Choose</option><option value="2">Two years</option></select></label>'+extra+'<button type="submit">Apply</button></form>';
}
function pack(p,useDocx=false){
 const [n,e,f,m]=fixtures[p],bytes=useDocx?docx:pdf;
 const answer=value=>({value,class:'verified_factual',evidence_ref:'synthetic:evidence'});
 return {answers:{[n]:answer('Synthetic Candidate'),[e]:answer('candidate@example.invalid'),[m]:answer('Synthetic motivation'),experience:answer('2')},
   attachments:{[f]:{name:useDocx?'Synthetic.docx':'Synthetic.pdf',sha256:hash(bytes),size:bytes.length,mime:useDocx?'application/vnd.openxmlformats-officedocument.wordprocessingml.document':'application/pdf'}},files:{[f]:bytes}};
}
function plan(binding,snapshot,pack){return planFields({binding,snapshot,approvedAnswers:pack.answers,attachments:pack.attachments,expectedFormHash:digest(snapshot)});}
function reg(){
 const [official,application]=routes.lever,id='test:register-role',role={vacancy_id:id,title:'Synthetic WordPress Developer',employer:'Synthetic Employer',
  official_url:official,application_url:application,source_hint:{provider:'lever',account:'example'},package_sha256:'a'.repeat(64),cv_file_name:'Synthetic.pdf'};
 const approval={vacancy_id:id,role_sha256:digest(role),package_sha256:role.package_sha256,batch_sha256:'b'.repeat(64)};
 const evidence={vacancy_id:id,role_identity:bind('lever').identity,package_sha256:role.package_sha256,approval_batch_sha256:approval.batch_sha256,
  kind:'provider_receipt',synthetic:true,status:'submitted_verified',evidence_ref_sha256:'c'.repeat(64),occurred_at:'2026-01-01T12:00:00Z'};
 const sheet=(sheetId,values)=>({sheetId,rowCount:100,complete_grid_read:true,values});
 const snapshot={mode:'synthetic_fixture',spreadsheet_id:'synthetic-register',tables:{
  Config:sheet(1,[['key','value'],['application_pack_mode','authorized_batch_submit'],['vacancy_pack_no_auto_send','FALSE']]),
  Vacatures:sheet(2,[['vacancy_id','status','title','employer','canonical_url','official_url','notes'],[id,'shown',role.title,role.employer,official,official,'keep me']]),
  Applications:sheet(3,[['vacancy_id','status','application_route','application_url','cv_file_name','submitted_at','notes'],[id,'prepared_cv_ready','form',application,role.cv_file_name,'','keep application']]),
  ApplicationEvents:sheet(4,[['event_id','vacancy_id','occurred_at','event_type','source','status_after','notes']]),
  Feedback:sheet(5,[['vacancy_id','feedback_at','state','applied','notes','feedback_text']])
 }};
 return {snapshot,input:{role,approval,evidence}};
}
function simulate(snapshot,requests){
 const next=clone(snapshot),lookup=id=>Object.values(next.tables).find(t=>t.sheetId===id);
 const val=c=>c?.userEnteredValue?.stringValue??c?.userEnteredValue?.boolValue??'';
 for(const q of requests){
  if(q.updateCells){const {start,rows,fields}=q.updateCells;assert.equal(fields,'userEnteredValue');
   const t=lookup(start.sheetId);assert(t);rows.forEach((r,i)=>{const row=t.values[start.rowIndex+i];assert(row);r.values.forEach((c,j)=>row[start.columnIndex+j]=val(c));});}
  else if(q.appendCells){const t=lookup(q.appendCells.sheetId);assert(t);t.values.push(...q.appendCells.rows.map(r=>r.values.map(val)));}
  else throw Error('Unexpected operation');
 }
 return next;
}
async function main(){
 const pw=process.argv[2]?createRequire(path.resolve(process.argv[2]))('playwright'):require('playwright');
 const server=http.createServer((req,res)=>{const p=req.url.slice(1);if(req.method!=='GET'||!fixtures[p]){res.writeHead(404);return res.end();}
  res.writeHead(200,{'Content-Type':'text/html','Content-Security-Policy':"default-src 'none'; form-action 'none'; base-uri 'none'"});res.end(formHTML(p));});
 await new Promise((r,j)=>{server.once('error',j);server.listen(0,'127.0.0.1',r);});
 const browser=await pw.chromium.launch({headless:true});const base='http://127.0.0.1:'+server.address().port;
 try{
  for(const p of Object.keys(routes)){
   await test(p+' exact ATS route and identity',()=>{const b=bind(p);assert.equal(b.provider,p);assert.equal(b.form.url,routes[p][1]);});
   await test(p+' real local browser field plan and attachment readback',async()=>{
    const b=bind(p),ctx=await browser.newContext({serviceWorkers:'block'});
    try{const page=await ctx.newPage();await page.goto(base+'/'+p);const s=await inspectFixtureForm(page,b),f=pack(p,p==='ashby');
      const q=plan(b,s,f);assert.equal(q.status,'ready_for_review');assert.equal(q.items.length,5);assert.equal(q.submission_enabled,false);
      const out=await fillSyntheticFixture(page,b,q,f.files);assert.equal(out.status,'fixture_filled_verified');}
    finally{await ctx.close();}
   });
  }
  await test('Greenhouse API identity and job questions',()=>{const b=bind('greenhouse');const x=verifyPublicPosting(b,{id:123,title:'Synthetic',absolute_url:b.job.url,questions:[]});assert.equal(x.public_posting_verified,true);assert.equal(x.employer_verified,false);});
  await test('Lever API exact applyUrl and wrong-role rejection',()=>{const b=bind('lever'),p={id:uid,text:'Synthetic',hostedUrl:b.job.url,applyUrl:b.form.url};assert.equal(verifyPublicPosting(b,p).submission_enabled,false);assert.throws(()=>verifyPublicPosting(b,{...p,applyUrl:b.form.url.replace('/example/','/different/')}),/MISMATCH/);});
  await test('Ashby only exact listed posting',()=>{const b=bind('ashby'),p={jobUrl:b.job.url,applyUrl:b.form.url,title:'Synthetic',isListed:true};assert(verifyPublicPosting(b,{jobs:[p]}));assert.throws(()=>verifyPublicPosting(b,{jobs:[{...p,isListed:false}]}),/UNLISTED/);assert.throws(()=>verifyPublicPosting(b,{jobs:[p,p]}),/UNLISTED/);});
  await test('Recruitee API and unsupported ATS fail closed',()=>{assert.throws(()=>verifyPublicPosting(bind('recruitee'),{}),/PERMISSION/);assert.throws(()=>roleURL('https://apply.workable.com/example/j/123'),/UNSUPPORTED/);});
  await test('cross-tenant, malicious origin, credentials, tracking and path traversal blocked',()=>{
   for(const u of ['https://jobs.lever.co.example.invalid/example/'+uid,'https://jobs.lever.co@example.invalid/example/'+uid,'https://jobs.lever.co/example/'+uid+'?foo=bar','https://jobs.lever.co/example/../example/'+uid,'https://jobs.lever.co/%65xample/'+uid])assert.throws(()=>roleURL(u));
   const r=routes.lever;assert.throws(()=>bind('lever',[r[0],r[1].replace('/example/','/other/'),'example']),/MISMATCH/);
  });
  await test('form drift, missing evidence, manual fields, invalid select and CV mismatches blocked',async()=>{
   const b=bind('lever'),ctx=await browser.newContext({serviceWorkers:'block'});
   try{const page=await ctx.newPage();await page.goto(base+'/lever');const s=await inspectFixtureForm(page,b),f=pack('lever');
    const drift=clone(s);drift.fields[0].label='Other name';assert.throws(()=>planFields({binding:b,snapshot:drift,approvedAnswers:f.answers,attachments:f.attachments,expectedFormHash:digest(s)}),/FORM_CHANGED/);
    const missing=clone(f);delete missing.answers.name;assert.equal(plan(b,s,missing).status,'pending_user');
    const invalid=clone(f);invalid.answers.experience.value='3';assert.equal(plan(b,s,invalid).status,'pending_user');
    const manual=clone(s);manual.fields.push({...manual.fields[0],key:'consent',label:'Privacy consent'});assert.equal(plan(b,manual,f).status,'pending_user');
    const mime=clone(f);mime.attachments.resume.mime='text/plain';assert.equal(plan(b,s,mime).status,'pending_user');
    await assert.rejects(fillSyntheticFixture(page,b,plan(b,s,f),{resume:Buffer.from('wrong')}),/ATTACHMENT_BYTES_MISMATCH/);
   }finally{await ctx.close();}
  });
  await test('register atomic plan and successful exact readback',()=>{const {snapshot,input}=reg(),p=planRegistration(snapshot,input);assert.equal(p.register_write_allowed,false);assert.equal(p.requests.length,5);assert.equal(verifyFreshPlan(p,snapshot,input).status,'fresh_plan_verified');
   const next=simulate(snapshot,p.requests);assert.equal(verifyRegistrationReadback(p,next).status,'registered_readback_verified');assert.equal(next.tables.Vacatures.values[1][6],'keep me');assert.equal(next.tables.Applications.values[1][6],'keep application');assert.equal(planRegistration(next,input).status,'already_registered');});
  await test('existing form route aliases accepted, email routes rejected',()=>{const {snapshot,input}=reg();for(const route of ['manual_external_form','official web form','official_employer_form','official_on_page_form']){snapshot.tables.Applications.values[1][2]=route;assert.equal(planRegistration(snapshot,input).status,'review_required');}snapshot.tables.Applications.values[1][2]='email';assert.throws(()=>planRegistration(snapshot,input),/CHANGED/);});
  await test('existing feedback update preserves other fields',()=>{const {snapshot,input}=reg();snapshot.tables.Feedback.values.push([input.role.vacancy_id,'','saved',false,'keep']);const p=planRegistration(snapshot,input),next=simulate(snapshot,p.requests);assert.equal(verifyRegistrationReadback(p,next).status,'registered_readback_verified');assert.equal(next.tables.Feedback.values[1][4],'keep');});
  await test('unknown timestamp stays empty',()=>{const {snapshot,input}=reg();input.evidence.occurred_at='';const p=planRegistration(snapshot,input),next=simulate(snapshot,p.requests);assert.equal(next.tables.Applications.values[1][5],'');assert.equal(next.tables.ApplicationEvents.values[1][2],'');assert.equal(verifyRegistrationReadback(p,next).status,'registered_readback_verified');});
  await test('changed snapshot before write blocks',()=>{const {snapshot,input}=reg(),p=planRegistration(snapshot,input);snapshot.tables.Vacatures.values[1][6]='concurrent edit';assert.throws(()=>verifyFreshPlan(p,snapshot,input),/STALE/);});
  await test('unknown receipt and wrong package rejected',()=>{const {snapshot,input}=reg();input.evidence.status='submission_unknown';assert.throws(()=>planRegistration(snapshot,input),/RECEIPT/);input.evidence.status='submitted_verified';input.evidence.package_sha256='d'.repeat(64);assert.throws(()=>planRegistration(snapshot,input),/RECEIPT/);});
  await test('production rejects synthetic evidence and IDs',()=>{const {snapshot,input}=reg();snapshot.mode='connector_snapshot';assert.throws(()=>planRegistration(snapshot,input),/WRONG_REGISTER_TARGET/);snapshot.spreadsheet_id='1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0';assert.throws(()=>planRegistration(snapshot,input),/TEST_RECORD/);});
  await test('duplicate ATS role and prior application state block',()=>{const {snapshot,input}=reg();snapshot.tables.Vacatures.values.push(['other','shown',input.role.title,input.role.employer,input.role.official_url,input.role.official_url]);assert.throws(()=>planRegistration(snapshot,input),/ATS_ROLE_DUPLICATE/);snapshot.tables.Vacatures.values.pop();snapshot.tables.Applications.values[1][1]='interview';assert.throws(()=>planRegistration(snapshot,input),/TERMINAL/);});
  await test('user exclusion and partial prior submission not overwritten',()=>{const {snapshot,input}=reg();snapshot.tables.Feedback.values.push([input.role.vacancy_id,'','not_interested',false]);assert.throws(()=>planRegistration(snapshot,input),/HISTORY/);snapshot.tables.Feedback.values.pop();snapshot.tables.Applications.values[1][1]='submitted';assert.throws(()=>planRegistration(snapshot,input),/HISTORY/);});
  await test('schema drift, incomplete snapshot, disabled Config block',()=>{const {snapshot,input}=reg();snapshot.tables.Feedback.values[0][2]='wrong';assert.throws(()=>planRegistration(snapshot,input),/SCHEMA/);snapshot.tables.Feedback.values[0][2]='state';snapshot.tables.Feedback.complete_grid_read=false;assert.throws(()=>planRegistration(snapshot,input),/INCOMPLETE/);snapshot.tables.Feedback.complete_grid_read=true;snapshot.tables.Config.values[2][1]='TRUE';assert.throws(()=>planRegistration(snapshot,input),/CONFIG/);});
  await test('native connector range adapter and atomic request shape',()=>{
   const {snapshot,input}=reg();
   const meta={spreadsheetId:snapshot.spreadsheet_id,sheets:Object.entries(snapshot.tables).map(([title,t])=>({properties:{title,sheetId:t.sheetId,gridProperties:{rowCount:t.rowCount,columnCount:t.values[0].length}}}))};
   const spec=readSpec(meta,'synthetic_fixture');
   const responses=spec.reads.map(r=>({result:{range:r.sheet_name+'!'+r.range,majorDimension:'ROWS',values:snapshot.tables[r.sheet_name].values}}));
   const snap=snapshotFromReadback(spec,responses);assert.equal(digest(snap),digest(snapshot));const p=planRegistration(snap,input),review=prepareNativeBatch(p,snap,input);
   assert.equal(review.register_write_allowed,false);assert.equal(review.proposed_connector_args.spreadsheet_id,snapshot.spreadsheet_id);assert.deepEqual(review.proposed_connector_args.requests,p.requests);
   responses[1].result.range='Wrong!A1:B10';assert.throws(()=>snapshotFromReadback(spec,responses),/RANGE_MISMATCH/);
   assert.throws(()=>readSpec(meta),/WRONG_REGISTER_TARGET/);
  });
  await test('readback detects missing event and mismatching receipt',()=>{const {snapshot,input}=reg(),p=planRegistration(snapshot,input),next=simulate(snapshot,p.requests);next.tables.ApplicationEvents.values[1][6]='wrong';assert.throws(()=>verifyRegistrationReadback(p,next),/READBACK/);next.tables.ApplicationEvents.values.pop();assert.throws(()=>verifyRegistrationReadback(p,next),/READBACK/);});
 }finally{await browser.close();server.closeAllConnections();await new Promise(r=>server.close(r));}
 const result={mode:'synthetic_fixture',version:'2.1.0-review.3',passed:reports.filter(r=>r.status==='PASS').length,failed:reports.filter(r=>r.status==='FAIL').length,checks:reports,production_ready:false,external_submissions:0,register_writes:0};
 await fs.writeFile(path.join(__dirname,'production-review-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));if(result.failed)process.exitCode=1;
}
main().catch(e=>{console.error(e);process.exitCode=1;});
