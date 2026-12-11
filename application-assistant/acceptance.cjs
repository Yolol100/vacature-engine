'use strict';
const assert=require('node:assert/strict');
const http=require('node:http');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {hash,digest,fixtureForm,runBatch,validate,VERSION}=require('./runner.cjs');
const {randomUUID}=require('node:crypto');
const {reviewSyntheticResult}=require('./bridge.cjs');
const moduleAnchor=process.argv[2] || undefined;
function syntheticPDF(){
  const stream='BT /F1 18 Tf 40 700 Td (Synthetic CV - test only) Tj ET';
  const objs=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>','<< /Length '+Buffer.byteLength(stream)+' >>\nstream\n'+stream+'\nendstream'];
  let pdf='%PDF-1.4\n', offsets=[0];
  objs.forEach((o,i)=>{offsets.push(Buffer.byteLength(pdf));pdf+=(i+1)+' 0 obj\n'+o+'\nendobj\n';});
  const xref=Buffer.byteLength(pdf);
  pdf+='xref\n0 '+offsets.length+'\n0000000000 65535 f \n'+offsets.slice(1).map(o=>String(o).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size '+offsets.length+' /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF\n';
  return Buffer.from(pdf);
}
const cv=syntheticPDF(), cvHash=hash(cv);
const answers={name:'Synthetic Candidate',email:'candidate@example.invalid',motivation:'Synthetic motivation for fixture only.',experience:'2'};
const modes=new Map(), hits=new Map(), receipts=new Map(), getHits=new Map();
const html=(mode)=>'<!doctype html><meta charset="utf-8"><title>Synthetic job application</title><h1>Synthetic Employer</h1>'+
  (mode==='manual'?'<div data-human-only>Manual consent required</div>':'')+
  '<form method="post" enctype="multipart/form-data">'+
  '<label>Name<input name="name" required></label>'+
  '<label>Email<input name="email" type="email" required></label>'+
  '<label>Motivation<textarea name="motivation" required></textarea></label>'+
  '<label>Experience<select name="experience" required><option value="">Choose</option><option value="1">One year</option><option value="2">Two years</option></select></label>'+
  '<label>CV<input type="file" name="cv" accept="application/pdf" required></label>'+
  (mode==='drift'?'<label>Salary<input name="salary" required></label>':'')+
  '<button type="submit">Apply</button></form>';
const send=(res,status,obj)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(obj));};
async function serve(req,res){
  const match=/^\/apply\/(test%3A[a-z0-9-]{1,64})$/.exec(req.url);
  if(!match) {res.writeHead(404);return res.end();}
  const id=decodeURIComponent(match[1]),mode=modes.get(id)||'ok';
  if(req.method==='GET'){
    getHits.set(id,(getHits.get(id)||0)+1);
    if(mode==='unavailable'){res.writeHead(503);return res.end();}
    if(mode==='get-redirect'){res.writeHead(302,{Location:'/apply/test%3Aredirect-target'});return res.end();}
    res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"});
    return res.end(html(mode));
  }
  if(req.method!=='POST'){res.writeHead(405);return res.end();}
  hits.set(id,(hits.get(id)||0)+1);
  const chunks=[];let size=0;
  for await(const b of req){size+=b.length;if(size>1200000){res.writeHead(413);return res.end();}chunks.push(b);}
  const body=Buffer.concat(chunks);
  const fd=await new Request('http://127.0.0.1/',{method:'POST',headers:{'content-type':req.headers['content-type']},body}).formData();
  const actual=Object.fromEntries(Object.keys(answers).map(k=>[k,fd.get(k)]));
  const files=fd.getAll('cv'),file=files[0];
  const valid=digest(actual)===digest(answers) && Array.from(fd.keys()).sort().join(',')==='cv,email,experience,motivation,name' &&
    files.length===1 && file && typeof file.arrayBuffer==='function' && file.name==='Synthetic-CV.pdf' &&
    file.type==='application/pdf' && hash(Buffer.from(await file.arrayBuffer()))===cvHash;
  if(!valid)return send(res,422,{error:'INVALID_UPLOAD_OR_ANSWERS'});
  if(mode==='lost'){req.socket.destroy();return;}
  if(mode==='post-redirect'){res.writeHead(307,{Location:'/apply/test%3Aredirect-target'});return res.end();}
  const receipt={schema:'synthetic.receipt.v1',vacancy_id:id,cv_sha256:cvHash,answers_sha256:digest(actual),receipt_id:hash(randomUUID())};
  receipts.set(id,receipt);
  if(mode==='wrong_receipt')return send(res,201,{...receipt,vacancy_id:'test:other'});
  return send(res,201,receipt);
}
async function main(){
  const journalDir=await fs.mkdtemp(path.join(os.tmpdir(),'aa-v2-fixture-'));
  const server=http.createServer((req,res)=>serve(req,res).catch(()=>{if(!res.headersSent)send(res,500,{error:'FIXTURE_FAILURE'});else res.destroy();}));
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});
  const port=server.address().port;
  const role=(id,mode='ok')=>{
    const vacancy_id='test:'+id;
    modes.set(vacancy_id,mode);
    const r={vacancy_id,employer:'Synthetic Employer',title:'Synthetic WordPress Developer',
      url:'http://127.0.0.1:'+port+'/apply/'+encodeURIComponent(vacancy_id),package_version:'fixture-v1',
      answers:{...answers},attachment:{name:'Synthetic-CV.pdf',sha256:cvHash}};
    r.form_sha256=digest(fixtureForm(r));return r;
  };
  const pack=(roles)=>({schema:'application-assistant.batch.v2',mode:'synthetic_pilot',batch_id:'test:batch',roles});
  const approve=batch=>({schema:'application-assistant.approval.v2',mode:'synthetic_pilot',batch_sha256:digest(batch),approved_role_ids:batch.roles.map(r=>r.vacancy_id)});
  const run=(batch,opts={})=>runBatch({batch,approval:approve(batch),cv,journalDir,playwrightModule:moduleAnchor,...opts});
  const count=id=>hits.get('test:'+id)||0;
  const checks=[];
  async function check(name,fn){try{await fn();checks.push({name,status:'PASS'});console.log('PASS '+name);}
    catch(e){checks.push({name,status:'FAIL',reason:String(e.message).slice(0,400)});console.log('FAIL '+name+' '+e.message);}}
  const ok=pack([role('success')]);let successResult;
  try{
    await check('real HTTP fill, PDF multipart upload, receipt and journal',async()=>{
      const out=await run(ok);successResult=out;assert.equal(out.roles[0].status,'submitted_verified');assert.equal(count('success'),1);
      assert.equal(out.roles[0].receipt_id,receipts.get('test:success').receipt_id);
      const journal=JSON.parse(await fs.readFile(path.join(journalDir,hash('test:success')+'.json'),'utf8'));
      assert.equal(journal.state,'submitted_verified');assert.equal(journal.receipt_id,out.roles[0].receipt_id);
      assert.equal(out.register_write_allowed,false);
    });
    await check('duplicate attempt blocked, no second POST',async()=>{
      const out=await run(ok);assert.equal(out.roles[0].reason,'ALREADY_RESERVED_NO_RETRY');assert.equal(count('success'),1);
    });
    await check('dry run never submits',async()=>{
      const out=await run(pack([role('dry')]),{dryRun:true});assert.equal(out.roles[0].status,'ready');assert.equal(count('dry'),0);
    });
    await check('changed batch invalidates approval',async()=>{
      const b=pack([role('approval')]),a=approve(b);b.roles[0].answers.experience='1';
      await assert.rejects(run(b,{approval:a}),/APPROVAL_MISMATCH/);assert.equal(count('approval'),0);
    });
    await check('external URL forbidden before browser start',async()=>{
      const r=role('external');r.url='https://example.invalid/apply/test%3Aexternal';
      assert.throws(()=>validate(pack([r]),approve(pack([r]))),/TARGET_NOT_LOOPBACK_FIXTURE/);
    });
    await check('real mode rejected',async()=>{
      const b=pack([role('mode')]);b.mode='production';
      assert.throws(()=>validate(b,approve(b)),/INVALID_BATCH/);
    });
    await check('duplicate role IDs rejected',async()=>{
      const r=role('duplicate');const b=pack([r,r]);assert.throws(()=>validate(b,approve(b)),/INVALID_ROLE/);
    });
    await check('non-synthetic candidate rejected',async()=>{
      const r=role('candidate');r.answers.name='Other Candidate';const b=pack([r]);assert.throws(()=>validate(b,approve(b)),/NON_SYNTHETIC/);
    });
    await check('attachment hash mismatch blocked',async()=>{
      const out=await run(pack([role('hash')]),{cv:Buffer.concat([cv,Buffer.from('altered')])});assert.equal(out.roles[0].reason,'ATTACHMENT_MISMATCH');assert.equal(count('hash'),0);
    });
    await check('unexpected form field blocked',async()=>{
      const out=await run(pack([role('drift','drift')]));assert.equal(out.roles[0].reason,'FORM_CHANGED');assert.equal(count('drift'),0);
    });
    await check('manual declaration marker blocked',async()=>{
      const out=await run(pack([role('manual','manual')]));assert.equal(out.roles[0].status,'pending_user');assert.equal(count('manual'),0);
    });
    await check('unavailable form blocked',async()=>{
      const out=await run(pack([role('unavailable','unavailable')]));assert.equal(out.roles[0].reason,'NAVIGATION_FAILED');assert.equal(count('unavailable'),0);
    });
    await check('wrong receipt is unknown and never retried',async()=>{
      const b=pack([role('bad-receipt','wrong_receipt')]);let out=await run(b);
      assert.equal(out.roles[0].status,'submission_unknown');assert.equal(count('bad-receipt'),1);
      out=await run(b);assert.equal(out.roles[0].reason,'ALREADY_RESERVED_NO_RETRY');assert.equal(count('bad-receipt'),1);
    });
    await check('lost receipt is unknown and never retried',async()=>{
      const b=pack([role('lost-receipt','lost')]);let out=await run(b);assert.equal(out.roles[0].status,'submission_unknown');
      assert.equal(count('lost-receipt'),1);out=await run(b);assert.equal(out.roles[0].reason,'ALREADY_RESERVED_NO_RETRY');assert.equal(count('lost-receipt'),1);
    });
    await check('GET redirect blocked without reaching target',async()=>{
      const out=await run(pack([role('get-redirect','get-redirect')]));assert.equal(out.roles[0].status,'blocked');assert.equal(count('get-redirect'),0);assert.equal(getHits.get('test:redirect-target')||0,0);assert.equal(count('redirect-target'),0);
    });
    await check('POST redirect blocked, no forwarded POST',async()=>{
      const out=await run(pack([role('post-redirect','post-redirect')]));assert.equal(out.roles[0].status,'submission_unknown');assert.equal(count('post-redirect'),1);assert.equal(count('redirect-target'),0);
    });
    await check('multi-role batch continues past blocked role',async()=>{
      const out=await run(pack([role('multi-block','drift'),role('multi-ok')]));assert.deepEqual(out.roles.map(r=>r.status),['blocked','submitted_verified']);
      assert.equal(count('multi-block'),0);assert.equal(count('multi-ok'),1);
    });
    await check('concurrent attempts produce at most one POST',async()=>{
      const b=pack([role('concurrent')]);const results=await Promise.all([run(b),run(b)]);
      assert.deepEqual(results.map(x=>x.roles[0].status).sort(),['blocked','submitted_verified']);assert.equal(count('concurrent'),1);
    });
    await check('register bridge validates real fixture receipt result but permits zero writes',async()=>{
      const out=reviewSyntheticResult(ok,approve(ok),successResult);
      assert.equal(out.review_only[0].synthetic_receipt_id,successResult.roles[0].receipt_id);
      assert.equal(out.register_write_allowed,false);
      for(const k of ['applications_writes','application_events_writes','vacatures_writes','feedback_writes'])assert.deepEqual(out[k],[]);
    });
    await check('register bridge rejects changed batch digest',async()=>{
      assert.throws(()=>reviewSyntheticResult(ok,approve(ok),{...successResult,batch_sha256:'0'.repeat(64)}),/RESULT_CONTRACT_MISMATCH/);
    });
    await check('register bridge rejects production mode and write flag',async()=>{
      for(const change of [{mode:'production'},{register_write_allowed:true}])
        assert.throws(()=>reviewSyntheticResult(ok,approve(ok),{...successResult,...change}),/RESULT_CONTRACT_MISMATCH/);
    });
    await check('register bridge rejects wrong role and malformed receipt',async()=>{
      for(const change of [{vacancy_id:'test:other'},{receipt_id:'fake'}])
        assert.throws(()=>reviewSyntheticResult(ok,approve(ok),{...successResult,roles:[{...successResult.roles[0],...change}]}),/RESULT_CONTRACT_MISMATCH/);
    });
  } finally {
    server.closeAllConnections();await new Promise(resolve=>server.close(resolve));
  }
  const summary={schema:'application-assistant.acceptance.v2',runner_version:VERSION,mode:'synthetic_pilot',
    node:process.version,platform:process.platform,arch:process.arch,passed:checks.filter(x=>x.status==='PASS').length,
    failed:checks.filter(x=>x.status==='FAIL').length,checks,register_write_allowed:false,
    production_ready:false,external_submissions:0,fixture_post_count:Array.from(hits.values()).reduce((a,b)=>a+b,0)};
  const report=path.join(__dirname,'acceptance-result.json');await fs.writeFile(report,JSON.stringify(summary,null,2));
  console.log(JSON.stringify(summary));if(summary.failed)process.exitCode=1;
}
main().catch(e=>{console.error(e);process.exitCode=1;});
