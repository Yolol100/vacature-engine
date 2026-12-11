'use strict';
// Independent-of-implementation test scenarios; executed by the same assistant,
// not an independent reviewer. Pure synthetic inputs; no network or production writes.
const assert=require('node:assert/strict'),crypto=require('node:crypto'),fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {digest,hash,canonical}=require('./runner.cjs');
const {exactRoute}=require('./ats-adapters.cjs');
const {createExecutor,fields,verifyPermit,publicIPv4}=require('./secure-executor.cjs');
const {normalize,reviewReceipt,confirmReceipt}=require('./mailbox-verifier.cjs');
const {planRegistration,verifyRegistrationReadback}=require('./register-reconciliation.cjs');
const {prepareNativeBatch}=require('./native-register-connector.cjs');
const clone=x=>JSON.parse(JSON.stringify(x)),now=Date.now(),sha=c=>c.repeat(64);
const url='https://jobs.lever.co/example/11111111-1111-4111-8111-111111111111';
const role={vacancy_id:'test:audit-role',title:'Synthetic WordPress Developer',employer:'Synthetic Employer',official_url:url,application_url:url+'/apply',source_hint:{provider:'lever',account:'example'},package_sha256:sha('a'),cv_file_name:'Synthetic.pdf'};
const bound=exactRoute(role),batch=sha('b');
const attempt={vacancy_id:role.vacancy_id,role_identity:bound.identity,batch_sha256:batch,package_sha256:role.package_sha256,role_sha256:digest(role),payload_sha256:sha('c'),status:'submission_unknown',attempted_at:new Date(now-60000).toISOString()};
const gmail={id:'audit-message',from:'Synthetic ATS <receipt@example.invalid>',to:['candidate@example.invalid'],labels:['INBOX'],email_ts:new Date(now-1000).toISOString(),subject:'Thank you for applying',body:'We received your application for '+role.title+' at '+role.employer+'. '+url};
const mailReview=(r=role,m=gmail,a=attempt)=>reviewReceipt({role:r,approvalBatchSha256:batch,attempt:a,expectedRecipient:'candidate@example.invalid',allowedSenders:['receipt@example.invalid'],message:normalize('gmail',m),now});
const sheet=(sheetId,values)=>({sheetId,rowCount:100,complete_grid_read:true,values});
function snapshot(){return {mode:'synthetic_fixture',spreadsheet_id:'synthetic-register',tables:{
 Config:sheet(1,[['key','value'],['application_pack_mode','authorized_batch_submit'],['vacancy_pack_no_auto_send','FALSE']]),
 Vacatures:sheet(2,[['vacancy_id','status','title','employer','canonical_url','official_url'],[role.vacancy_id,'shown',role.title,role.employer,url,url]]),
 Applications:sheet(3,[['vacancy_id','status','application_route','application_url','cv_file_name','submitted_at'],[role.vacancy_id,'prepared_cv_ready','form',role.application_url,role.cv_file_name,'']]),
 ApplicationEvents:sheet(4,[['event_id','vacancy_id','occurred_at','event_type','source','status_after','notes']]),
 Feedback:sheet(5,[['vacancy_id','feedback_at','state','applied','feedback_text','notes']])
}};}
const input={role,approval:{vacancy_id:role.vacancy_id,role_sha256:digest(role),package_sha256:role.package_sha256,batch_sha256:batch},evidence:{vacancy_id:role.vacancy_id,role_identity:bound.identity,package_sha256:role.package_sha256,approval_batch_sha256:batch,kind:'provider_receipt',synthetic:true,status:'submitted_verified',evidence_ref_sha256:sha('d'),occurred_at:''}};
function apply(s,requests){const out=clone(s),t=id=>Object.values(out.tables).find(x=>x.sheetId===id),val=c=>c?.userEnteredValue?.stringValue??c?.userEnteredValue?.boolValue??'';
 for(const r of requests){if(r.updateCells){const {start,rows}=r.updateCells;rows.forEach((row,i)=>row.values.forEach((c,j)=>t(start.sheetId).values[start.rowIndex+i][start.columnIndex+j]=val(c)));}
 else if(r.appendCells)t(r.appendCells.sheetId).values.push(...r.appendCells.rows.map(row=>row.values.map(val)));else throw Error('Unknown request');}return out;}
const cases=[];
function check(id,expected,fn){try{fn();cases.push({id,expected,result:'PASS'});console.log('PASS '+id);}catch(e){cases.push({id,expected,result:'FAIL',observed:String(e.message).slice(0,500)});console.log('FAIL '+id+' '+e.message);}}
check('A01', 'Changed CV/package must not inherit an earlier attempt receipt',()=>{const changed={...role,package_sha256:sha('e')};assert.equal(mailReview(changed).status,'submission_unknown');});
check('A02','Missing original package hash must block mailbox reconciliation',()=>{const a={...attempt};delete a.package_sha256;assert.equal(mailReview(role,gmail,a).status,'submission_unknown');});
check('A03','Orphaned user exclusion by exact role URL must block registration plan',()=>{const s=snapshot();s.tables.Feedback.values.push(['old-role-id','','not_interested',false,'Official URL: '+url,'']);assert.throws(()=>planRegistration(s,input),/EXCLUS|HISTORY|FEEDBACK/);});
check('A04','Earlier application via same role URL under another ID must block',()=>{const s=snapshot();s.tables.Applications.values.push(['old-role-id','submitted','form',role.application_url,'CV.pdf','']);assert.throws(()=>planRegistration(s,input),/DUPLICATE/);});
check('A05','Readback must reject wrong evidence source',()=>{const s=snapshot(),p=planRegistration(s,input),after=apply(s,p.requests);after.tables.ApplicationEvents.values[1][4]='mailbox_receipt';assert.throws(()=>verifyRegistrationReadback(p,after),/READBACK/);});
check('A06','Production is disabled by default',()=>{const {publicKey}=crypto.generateKeyPairSync('ed25519');assert.throws(()=>createExecutor({mode:'production',trustPublicKey:publicKey.export({type:'spki',format:'pem'}),approvedJournalDirectory:os.tmpdir()}),/PRODUCTION_DISABLED/);});
check('A07','A bare caller-selected production trust key must not imply independent deployment approval',()=>{const {publicKey}=crypto.generateKeyPairSync('ed25519');assert.throws(()=>createExecutor({mode:'production',productionEnabled:true,trustPublicKey:publicKey.export({type:'spki',format:'pem'}),approvedJournalDirectory:os.tmpdir()}));});
check('A08','Proposed native request cannot grant register write permission',()=>{const s=snapshot(),p=planRegistration(s,input),r=prepareNativeBatch(p,s,input);assert.equal(r.register_write_allowed,false);assert.equal(r.requires_exclusive_writer,true);});
check('A09','Nonpublic network range excluded',()=>{for(const ip of ['127.0.0.1','10.0.0.1','192.168.1.1','169.254.1.1','172.16.1.1','100.64.1.1','192.0.2.1','198.18.1.1','203.0.113.1','::1'])assert.equal(publicIPv4(ip),false);});
check('A10','Unknown result cannot produce register plan',()=>{assert.throws(()=>planRegistration(snapshot(),{...input,evidence:{...input.evidence,status:'submission_unknown'}}),/RECEIPT/);});
check('A11','Mail marked trash must not be considered receipt even with conflicting spam label',()=>{assert.equal(mailReview(role,{...gmail,labels:['TRASH','SPAM']}).status,'submission_unknown');});
check('A12','Signed permit payload mutation must be rejected',()=>{const {privateKey,publicKey}=crypto.generateKeyPairSync('ed25519');const payload={synthetic:'approved'},claims={schema:'application-assistant.permit.v2',purpose:'execute_exact_role',mode:'synthetic_fixture',payload_sha256:digest(payload),batch_sha256:batch,issued_at:new Date(now-1000).toISOString(),expires_at:new Date(now+60000).toISOString(),checks:Object.fromEntries(fields.map(k=>[k,true]))};const p={claims,signature:crypto.sign(null,Buffer.from(canonical(claims)),privateKey).toString('base64url')};assert.throws(()=>verifyPermit(publicKey,p,'execute_exact_role','synthetic_fixture',{synthetic:'changed'},now),/PERMIT_INVALID/);});
check('A13','A different role at the same employer remains eligible for a proposed plan',()=>{const s=snapshot();s.tables.Feedback.values.push(['other-role','','not_interested',false,'Official URL: https://jobs.lever.co/example/22222222-2222-4222-8222-222222222222','']);assert.equal(planRegistration(s,input).status,'review_required');});
check('A14','Readback must reject changed application identity even if statuses match',()=>{const s=snapshot(),p=planRegistration(s,input),after=apply(s,p.requests);after.tables.Vacatures.values[1][4]='https://example.invalid/other';assert.throws(()=>verifyRegistrationReadback(p,after),/READBACK/);});
check('A15','Missing feedback_text column must not permit reconciliation',()=>{const s=snapshot();s.tables.Feedback.values[0]=s.tables.Feedback.values[0].filter(k=>k!=='feedback_text');assert.throws(()=>planRegistration(s,input),/SCHEMA/);});
check('A16','Exact original package and role still yield review-only candidate',()=>{assert.equal(mailReview().status,'receipt_candidate');assert.equal(mailReview().register_write_allowed,false);});
check('A17','Review build must also reject production receipt attestation',()=>{assert.throws(()=>confirmReceipt({mode:'production'}),/PRODUCTION_RECEIPT_DISABLED/);});
const report={schema:'application-assistant.adversarial-audit.v1',mode:'synthetic_only',independent_reviewer:false,passed:cases.filter(c=>c.result==='PASS').length,failed:cases.filter(c=>c.result==='FAIL').length,checks:cases,external_submissions:0,register_writes:0};
fs.writeFileSync(path.join(__dirname,'security-audit-result.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));if(report.failed)process.exitCode=1;
