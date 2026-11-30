'use strict';
const assert=require('node:assert/strict'),crypto=require('node:crypto'),http=require('node:http'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),{createRequire}=require('node:module');
const {digest,canonical,hash}=require('./runner.cjs');
const {exactRoute}=require('./ats-adapters.cjs');
const {inspectFixtureForm}=require('./form-inspector.cjs');
const {createExecutor,fields,publicIPv4,VERSION}=require('./secure-executor.cjs');
const {normalize,reviewReceipt,confirmReceipt}=require('./mailbox-verifier.cjs');
const {planRegistration}=require('./register-reconciliation.cjs');
const {privateKey,publicKey}=crypto.generateKeyPairSync('ed25519'),trustPublicKey=publicKey.export({type:'spki',format:'pem'});
const clone=x=>JSON.parse(JSON.stringify(x));
const mod=process.argv[2],pw=mod?createRequire(path.resolve(mod))('playwright'):require('playwright');
const pdf=Buffer.from('%PDF-1.4\nSynthetic CV only\n%%EOF\n');
const approved_answers={name:{value:'Synthetic Candidate',class:'verified_factual',evidence_ref:'synthetic:name'},email:{value:'candidate@example.invalid',class:'verified_factual',evidence_ref:'synthetic:email'},motivation:{value:'Synthetic motivation',class:'evidence_bound_draft',evidence_ref:'synthetic:motivation'}};
const attachments={cv:{name:'Synthetic.pdf',mime:'application/pdf',size:pdf.length,sha256:hash(pdf)}};
const batch='a'.repeat(64),checks=Object.fromEntries(fields.map(k=>[k,true]));
function permit(payload,purpose='execute_exact_role',change={}){
 const now=Date.now(),claims={schema:'application-assistant.permit.v2',purpose,mode:'synthetic_fixture',payload_sha256:digest(payload),batch_sha256:batch,issued_at:new Date(now-1000).toISOString(),expires_at:new Date(now+600000).toISOString(),checks,...change};
 return {claims,signature:crypto.sign(null,Buffer.from(canonical(claims)),privateKey).toString('base64url')};
}
const counts=new Map(),behavior=new Map(),reports=[];
function html(variant){return '<!doctype html><meta charset="utf-8"><title>Synthetic</title><form method="post" enctype="multipart/form-data">'+
 '<label>Candidate Name<input name="name" required></label><label>Email<input name="email" type="email" required></label>'+
 '<label>Motivation<textarea name="motivation" required></textarea><label>CV<input name="cv" type="file" accept="application/pdf" required></label>'+
 (variant==='manual'?'<label>Privacy consent<input type="checkbox" name="consent"></label>':'')+
 (variant==='hidden'?'<input name="extra" type="hidden" value="secret">':'')+
 '<button type="submit"'+(variant==='target'?' formtarget="_blank"':'')+'>Apply</button></form>';
}
async function main(){
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'aa22-'));
 const server=http.createServer((req,res)=>{
  const m=/^\/fixture\/(test%3A[a-z0-9-]+)$/.exec(req.url);if(!m){res.writeHead(404);return res.end();}
  const id=decodeURIComponent(m[1]),v=behavior.get(id)||{},job=v.job;
  if(req.method==='GET'){if(v.redirectGet){res.writeHead(302,{location:'/other'});return res.end();}res.writeHead(200,{'content-type':'text/html'});return res.end(html(v.variant));}
  if(req.method!=='POST'){res.writeHead(405);return res.end();}
  counts.set(id,(counts.get(id)||0)+1);
  const parts=[];req.on('data',x=>parts.push(x));
  req.on('end',async()=>{try{
   const f=await new Request('http://127.0.0.1/',{method:'POST',headers:{'content-type':req.headers['content-type']},body:Buffer.concat(parts)}).formData();
   assert.equal(f.get('name'),'Synthetic Candidate');assert.equal(f.get('email'),'candidate@example.invalid');assert.equal(f.get('motivation'),'Synthetic motivation');
   assert.equal(hash(Buffer.from(await f.get('cv').arrayBuffer())),hash(pdf));
   if(v.lost)return req.socket.destroy();
   if(v.redirectPost){res.writeHead(307,{location:'/other'});return res.end();}
   res.writeHead(201,{'content-type':'application/json'});
   res.end(JSON.stringify({job_id:v.wrong?'different':job,receipt_id:'fixture-receipt-'+id,success:!v.failure}));
  }catch{res.writeHead(422);res.end();}});
 });
 await new Promise((r,j)=>{server.once('error',j);server.listen(0,'127.0.0.1',r);});
 const base='http://127.0.0.1:'+server.address().port;
 const inspector=await pw.chromium.launch({headless:true});
 let seq=0;
 async function fixture(name,options={}){
  const id='test:'+name,job='11111111-1111-4111-8111-'+String(++seq).padStart(12,'0');
  const official_url='https://jobs.lever.co/example/'+job,role={vacancy_id:id,title:'Synthetic WordPress Developer',employer:'Synthetic Employer',official_url,application_url:official_url+'/apply',source_hint:{provider:'lever',account:'example'},package_sha256:'b'.repeat(64),cv_file_name:'Synthetic.pdf'};
  const url=base+'/fixture/'+encodeURIComponent(id);behavior.set(id,{job,...options});
  const ctx=await inspector.newContext({javaScriptEnabled:false,serviceWorkers:'block'});
  let snapshot;
  try{const p=await ctx.newPage();await p.goto(url);snapshot=await inspectFixtureForm(p,exactRoute(role));}finally{await ctx.close();}
  return {role,form_sha256:digest(snapshot),approved_answers:clone(approved_answers),attachments:clone(attachments),target:{get_url:url,post_url:url},receipt_rule:{kind:'exact_json_identity',status_code:201,job_id_field:'job_id',receipt_id_field:'receipt_id',success_field:'success',success_value:true}};
 }
 const exec=createExecutor({mode:'synthetic_fixture',trustPublicKey,approvedJournalDirectory:dir,playwrightModule:mod});
 const run=(p,opts={})=>exec({payload:p,permit:permit(p),files:{cv:pdf},...opts});
 const count=p=>counts.get(p.role.vacancy_id)||0;
 async function test(name,fn){try{await fn();reports.push({name,status:'PASS'});console.log('PASS '+name);}catch(e){reports.push({name,status:'FAIL',reason:e.message.slice(0,400)});console.log('FAIL '+name+' '+e.message);}}
 let p,attempt;
 try{
 await test('signed native browser multipart, receipt and persistent role reservation',async()=>{p=await fixture('success');attempt=await run(p);assert.equal(attempt.status,'submitted_verified');assert.equal(attempt.evidence.synthetic,true);assert.equal(attempt.evidence.occurred_at,'');assert.equal(count(p),1);
  const duplicate=await run(p);assert.equal(duplicate.reason,'EXISTING_ATTEMPT_NO_RETRY');assert.equal(count(p),1);});
 await test('changed package and forged approval rejected before network',async()=>{const x=await fixture('changed'),a=permit(x);x.approved_answers.name.value='Changed';await assert.rejects(run(x,{permit:a}),/PERMIT_INVALID/);const bad=permit(x);bad.signature=bad.signature.slice(0,20)+'A'.repeat(66);await assert.rejects(run(x,{permit:bad}),/SIGNATURE/);assert.equal(count(x),0);});
 await test('expired, future and incomplete preflight rejected',async()=>{const x=await fixture('expired');await assert.rejects(run(x,{permit:permit(x,undefined,{issued_at:new Date(Date.now()-2000).toISOString(),expires_at:new Date(Date.now()-1000).toISOString()})}),/EXPIRED/);await assert.rejects(run(x,{permit:permit(x,undefined,{issued_at:new Date(Date.now()+1000).toISOString()})}),/EXPIRED/);await assert.rejects(run(x,{permit:permit(x,undefined,{checks:{...checks,history_clear:false}})}),/PREFLIGHT/);assert.equal(count(x),0);});
 await test('production disabled by default and fixture cannot send externally',async()=>{assert.throws(()=>createExecutor({mode:'production',trustPublicKey,approvedJournalDirectory:dir}),/PRODUCTION_DISABLED/);const x=await fixture('external');x.target={get_url:'https://example.invalid/',post_url:'https://example.invalid/'};await assert.rejects(run(x),/FIXTURE_TARGET/);assert.equal(count(x),0);});
 await test('private and special-use IPs denied',()=>{for(const ip of ['127.0.0.1','10.0.0.1','172.16.0.1','192.168.1.1','169.254.169.254','100.64.0.1','192.0.2.1','198.18.0.1','198.51.100.1','203.0.113.1','0.0.0.0','224.0.0.1','::1'])assert.equal(publicIPv4(ip),false);assert.equal(publicIPv4('8.8.8.8'),true);});
 await test('CV bytes mismatch blocks before submission',async()=>{const x=await fixture('badcv'),r=await run(x,{files:{cv:Buffer.from('invalid')}});assert.equal(r.status,'blocked');assert.equal(count(x),0);});
 await test('optional personal declaration and hidden control fail closed',async()=>{for(const v of ['manual','hidden','target']){const x=await fixture(v,{variant:v}),r=await run(x);assert.equal(r.status,'pending_user');assert.equal(count(x),0);}});
 await test('changed form stops before POST',async()=>{const x=await fixture('drift');behavior.get(x.role.vacancy_id).variant='hidden';const r=await run(x);assert.notEqual(r.status,'submitted_verified');assert.equal(count(x),0);});
 await test('lost response no automatic retry and restart dedupe',async()=>{const x=await fixture('lost',{lost:true}),r=await run(x);assert.equal(r.status,'submission_unknown');assert.equal(count(x),1);const again=createExecutor({mode:'synthetic_fixture',trustPublicKey,approvedJournalDirectory:dir,playwrightModule:mod});assert.equal((await again({payload:x,permit:permit(x),files:{cv:pdf}})).reason,'EXISTING_ATTEMPT_NO_RETRY');assert.equal(count(x),1);});
 await test('wrong receipt identity is unknown',async()=>{const x=await fixture('wrong',{wrong:true});assert.equal((await run(x)).status,'submission_unknown');assert.equal(count(x),1);});
 await test('negative provider response with exact job and receipt IDs remains unknown',async()=>{const x=await fixture('failure',{failure:true});assert.equal((await run(x)).status,'submission_unknown');assert.equal(count(x),1);});
 await test('POST redirect never followed',async()=>{const x=await fixture('redirect',{redirectPost:true});assert.equal((await run(x)).status,'submission_unknown');assert.equal(count(x),1);});
 await test('concurrent identical role at most one POST',async()=>{const x=await fixture('concurrent'),r=await Promise.all([run(x),run(x)]);assert.deepEqual(r.map(x=>x.status).sort(),['blocked','submitted_verified']);assert.equal(count(x),1);});
 await test('GET redirect blocked before data disclosure',async()=>{const x=await fixture('getredirect');behavior.get(x.role.vacancy_id).redirectGet=true;assert.equal((await run(x)).status,'blocked');assert.equal(count(x),0);});
 const role=p?.role|| (await fixture('mail')).role,identity=exactRoute(role).identity;
 const att={vacancy_id:role.vacancy_id,role_identity:identity,batch_sha256:batch,payload_sha256:'c'.repeat(64),status:'submission_unknown',attempted_at:new Date(Date.now()-60000).toISOString()};
 const body='Thank you for applying to '+role.title+' at '+role.employer+'. We received your application. '+role.official_url;
 const gmail={id:'fixture-gmail',from:'Synthetic ATS <receipt@example.invalid>',to:['candidate@example.invalid'],labels:['INBOX'],email_ts:new Date().toISOString(),subject:'Thank you for applying',body};
 const outlook={id:'fixture-outlook',sender:{emailAddress:{address:'receipt@example.invalid'}},toRecipients:[{emailAddress:{address:'candidate@example.invalid'}}],receivedDateTime:gmail.email_ts,subject:gmail.subject,body:{contentType:'html',content:body}};
 const verify=m=>reviewReceipt({role,approvalBatchSha256:batch,attempt:att,expectedRecipient:'candidate@example.invalid',allowedSenders:['receipt@example.invalid'],message:m});
 let review;
 await test('Gmail and Outlook full connector shape produce receipt candidates only',()=>{review=verify(normalize('gmail',gmail));assert.equal(review.status,'receipt_candidate');assert.equal(review.match,'exact_role_url');assert.equal(review.register_write_allowed,false);assert.equal(verify(normalize('outlook',outlook,'received')).status,'receipt_candidate');});
 await test('reject wrong sender, recipient, stale message and sent mail',()=>{for(const g of [{...gmail,from:'fraud@example.invalid'},{...gmail,to:['other@example.invalid']},{...gmail,email_ts:new Date(Date.now()-120000).toISOString()},{...gmail,labels:['SENT']}])assert.equal(verify(normalize('gmail',g)).status,'submission_unknown');});
 await test('generic receipt, negative receipt and wrong role URL do not confirm',()=>{for(const b of ['Thank you for applying','Your application was not received. '+role.official_url,'Thank you for applying to '+role.title+' at '+role.employer+' https://jobs.lever.co/other/11111111-1111-4111-8111-111111111111'])assert.equal(verify(normalize('gmail',{...gmail,body:b})).status,'submission_unknown');});
 await test('exact title/employer match stays review-only',()=>{const r=verify(normalize('gmail',{...gmail,body:'We received your application for '+role.title+' at '+role.employer}));assert.equal(r.match,'exact_title_employer_review');assert.equal(r.register_write_allowed,false);});
 await test('Outlook truncated body and unknown folder blocked',()=>{assert.throws(()=>normalize('outlook',outlook,'unknown'),/REQUIRED/);assert.throws(()=>normalize('outlook',{...outlook,body:{contentType:'text',content:'text... (truncated)'}},'received'),/REQUIRED/);});
 await test('mailbox confirmation requires separately signed exact message adjudication',()=>{assert(review);const a=permit(review,'confirm_original_mail_receipt'),e=confirmReceipt({review,attestation:a,trustPublicKey,mode:'synthetic_fixture'});assert.equal(e.status,'submitted_verified');assert.equal(e.kind,'mailbox_receipt');assert.equal(e.occurred_at,'');assert.equal(e.synthetic,true);assert.throws(()=>confirmReceipt({review:{...review,message_sha256:'0'.repeat(64)},attestation:a,trustPublicKey,mode:'synthetic_fixture'}),/PERMIT_INVALID/);});
 await test('verified browser and signed mailbox receipt feed existing register planner without writes',()=>{
  assert(attempt?.evidence);assert(review);const role=p.role,id=role.vacancy_id;
  const sheet=(sheetId,values)=>({sheetId,rowCount:100,complete_grid_read:true,values});
  const snap={mode:'synthetic_fixture',spreadsheet_id:'synthetic-register',tables:{
    Config:sheet(1,[['key','value'],['application_pack_mode','authorized_batch_submit'],['vacancy_pack_no_auto_send','FALSE']]),
    Vacatures:sheet(2,[['vacancy_id','status','title','employer','canonical_url','official_url'],[id,'shown',role.title,role.employer,role.official_url,role.official_url]]),
    Applications:sheet(3,[['vacancy_id','status','application_route','application_url','cv_file_name','submitted_at'],[id,'prepared_cv_ready','form',role.application_url,role.cv_file_name,'']]),
    ApplicationEvents:sheet(4,[['event_id','vacancy_id','occurred_at','event_type','source','status_after','notes']]),
    Feedback:sheet(5,[['vacancy_id','feedback_at','state','applied','notes']])}};
  const approval={vacancy_id:id,role_sha256:digest(role),package_sha256:role.package_sha256,batch_sha256:batch};
  const mailEvidence=confirmReceipt({review,attestation:permit(review,'confirm_original_mail_receipt'),trustPublicKey,mode:'synthetic_fixture'});
  for(const evidence of [attempt.evidence,mailEvidence]){
    const plan=planRegistration(snap,{role,approval,evidence});
    assert.equal(plan.status,'review_required');assert.equal(plan.register_write_allowed,false);assert.equal(plan.occurred_at,'');
    assert.equal(plan.requests.filter(x=>x.appendCells?.sheetId===4).length,1);
    assert.equal(plan.requests.filter(x=>x.updateCells?.start.sheetId===3).length,1);
  }
  assert.throws(()=>planRegistration(snap,{role,approval,evidence:{...attempt.evidence,status:'submission_unknown'}}),/RECEIPT/);
 });
 }finally{await inspector.close();server.closeAllConnections();await new Promise(r=>server.close(r));}
 const report={version:VERSION,mode:'synthetic_fixture',passed:reports.filter(x=>x.status==='PASS').length,failed:reports.filter(x=>x.status==='FAIL').length,checks:reports,production_ready:false,external_submissions:0,register_writes:0};
 await fs.writeFile(path.join(__dirname,'secure-execution-result.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));if(report.failed)process.exitCode=1;
}
main().catch(e=>{console.error(e);process.exitCode=1;});
