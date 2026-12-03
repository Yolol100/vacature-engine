'use strict';
const assert=require('node:assert/strict'),http=require('node:http'),path=require('node:path'),fs=require('node:fs/promises'),{createRequire}=require('node:module');
const {hash,digest}=require('./runner.cjs');
const {parseJoinRole,bindingFor,reviewJoinPage,planJoinFixture}=require('./join-adapter.cjs');
const {parseHTML}=require('./join-public-probe.cjs');
const {roleURL,identity,exactRoute}=require('./ats-adapters.cjs');
const {inspectFixtureForm,fillSyntheticFixture}=require('./form-inspector.cjs');
const url='https://join.com/companies/example-tenant/123456-synthetic-developer',hint={provider:'join',account:'example-tenant'};
const input={official_url:url,source_hint:hint,expected_title:'Synthetic Developer',expected_employer:'Synthetic Employer'};
const binding=bindingFor(input),pdf=Buffer.from('%PDF-1.4\nSynthetic CV fixture\n%%EOF\n');
const answer=value=>({value,class:'verified_factual',evidence_ref:'synthetic:fixture'});
const answers={first_name:answer('Synthetic'),last_name:answer('Candidate'),email:answer('candidate@example.invalid'),motivation:answer('Synthetic motivation')};
const attachments={cv:{name:'Synthetic.pdf',size:pdf.length,mime:'application/pdf',sha256:hash(pdf)}};
const fields='<label>Vorname<input name="first_name" required></label><label>Nachname<input name="last_name" required></label><label>E-Mail<input name="email" type="email" required></label><label>Motivation<textarea name="motivation" required></textarea></label><label>Lebenslauf<input name="cv" type="file" accept=".pdf" required></label>';
const html=(extra='')=>'<!doctype html><meta charset=utf-8><h1>Synthetic Developer</h1><p>Synthetic Employer</p><form method="post" enctype="multipart/form-data">'+fields+extra+'<button type="submit">Jetzt bewerben</button></form>';
const report=[],clone=x=>JSON.parse(JSON.stringify(x));
async function test(name,fn){try{await fn();report.push({name,status:'PASS'});console.log('PASS '+name);}catch(e){report.push({name,status:'FAIL',reason:String(e.message).slice(0,300)});console.log('FAIL '+name+' '+e.message);}}
async function main(){
 const mod=process.argv[2];const pw=mod?createRequire(path.resolve(mod))('playwright'):require('playwright');
 let posts=0,unexpectedGets=0;
 const server=http.createServer((req,res)=>{
  if(req.method==='POST'){posts++;res.writeHead(405);return res.end();}
  if(req.method!=='GET'||!['/fixture/normal','/fixture/manual','/fixture/hidden'].includes(req.url)){unexpectedGets++;res.writeHead(404);return res.end();}
  const extra=req.url.endsWith('manual')?'<label>Gehaltsvorstellung<input name="salary_de"></label>':req.url.endsWith('hidden')?'<input type="hidden" name="token" value="test">':'';
  res.writeHead(200,{'content-type':'text/html','Content-Security-Policy':"default-src 'none'; form-action 'none'; base-uri 'none'"});res.end(html(extra));
 });
 await new Promise((r,j)=>{server.once('error',j);server.listen(0,'127.0.0.1',r);});
 const browser=await pw.chromium.launch({headless:true}),base='http://127.0.0.1:'+server.address().port;
 const plan=(s,extra={})=>planJoinFixture({binding,snapshot:s,approvedAnswers:answers,attachments,expectedFormHash:digest(s),...extra});
 const withPage=async(name,fn)=>{const c=await browser.newContext({serviceWorkers:'block'});try{await c.route('**/*',r=>r.request().method()==='GET'&&r.request().url()===base+'/fixture/'+name?r.continue():r.abort());const p=await c.newPage();await p.goto(base+'/fixture/'+name);return await fn(p,await inspectFixtureForm(p,binding));}finally{await c.close();}};
 let obs;
 try{
 await test('exact JOIN role and tenant identity',()=>{const r=parseJoinRole(url);assert.equal(r.job_id,'123456');assert.equal(r.account,'example-tenant');assert.equal(identity(roleURL(url)),binding.identity);});
 await test('changed title slug retains same role ID for dedupe',()=>{assert.equal(identity(roleURL(url.replace('synthetic-developer','updated-title'))),binding.identity);});
 await test('cross-tenant hint rejected',()=>assert.throws(()=>bindingFor({...input,source_hint:{provider:'join',account:'different'}}),/TENANT/));
 await test('unsafe hosts, query, fragment, encoded paths and non-role URLs rejected',()=>{for(const u of [url.replace('join.com','join.com.evil.invalid'),url.replace('https','http'),url+'?pid=tracking',url+'#apply',url+'/apply',url.replace('example-tenant','%65xample-tenant'),url.replace('join.com','join.com:443'),url.replace('/123456-','/../123456-'),url.replace('123456-','spontaneous-'),'https://join.com/companies/example-tenant'])assert.throws(()=>parseJoinRole(u));});
 await test('native auto-execution route explicitly rejects JOIN',()=>assert.throws(()=>exactRoute({official_url:url,application_url:url,source_hint:hint}),/JOIN_MANUAL_HANDOFF_REQUIRED/));
 await test('inert HTML inspection finds actual synthetic field labels',async()=>{obs=await parseHTML(pw,html(),url,input.expected_employer);assert.equal(obs.form_count,1);assert.equal(obs.fields.length,5);assert.equal(obs.fields.find(f=>f.key==='cv').label,'Lebenslauf');assert.equal(obs.apply_controls[0].label,'Jetzt bewerben');});
 await test('public snapshot stays manual even with exact static form',()=>{const r=reviewJoinPage(input,obs);assert.equal(r.status,'pending_user');assert.equal(r.public_role_matched,true);assert.equal(r.form_validation,'not_complete');assert.equal(r.submission_enabled,false);assert.equal(r.register_write_allowed,false);});
 await test('no form when apply is a dynamic button',async()=>{const o=await parseHTML(pw,'<h1>Synthetic Developer</h1><p>Synthetic Employer</p><button>Jetzt bewerben</button>',url,input.expected_employer);const r=reviewJoinPage(input,o);assert.equal(r.apply_control_observed,true);assert(r.reasons.includes('EXACT_APPLICATION_FIELDS_NOT_OBSERVED'));});
 await test('wrong role, employer or HTTP status blocks',()=>{for(const o of [{...obs,url:url+'x'},{...obs,headings:['Different job']},{...obs,employer_labels:['Different employer']},{...obs,http_status:403}])assert.equal(reviewJoinPage(input,o).status,'blocked');});
 await test('challenge, login and personal fields remain user action',()=>{const r=reviewJoinPage(input,{...obs,challenge:true,login:true,fields:[...obs.fields,{key:'legal',label:'Datenschutz',type:'checkbox'}]});for(const reason of ['HUMAN_CHALLENGE','ACCOUNT_OR_LOGIN','PERSONAL_OR_UNSUPPORTED_FIELD'])assert(r.reasons.includes(reason));});
 await test('inert HTML cannot load injected remote resource or execute script',async()=>{const before=unexpectedGets;await parseHTML(pw,html()+'<img src="'+base+'/unexpected"><script>fetch("'+base+'/unexpected")</script>',url,input.expected_employer);assert.equal(unexpectedGets,before);});
 await test('local Chromium fill and PDF byte readback; zero POST',async()=>withPage('normal',async(p,s)=>{const q=plan(s);assert.equal(q.status,'ready_for_review');assert.equal(q.items.length,5);assert.equal(q.register_write_allowed,false);const r=await fillSyntheticFixture(p,binding,q,{cv:pdf});assert.equal(r.status,'fixture_filled_verified');assert.equal(posts,0);}));
 await test('public or tampered snapshot cannot be filled',async()=>withPage('normal',async(p,s)=>{assert.throws(()=>plan({...s,mode:'public_inspection'}),/FIXTURE_ONLY/);assert.throws(()=>plan(s,{expectedFormHash:'0'.repeat(64)}),/FIXTURE_ONLY/);assert.throws(()=>plan({...s,action:'https://join.com/'}),/FIXTURE_ONLY/);}));
 await test('German salary and legal fields are manual even if optional',async()=>withPage('manual',async(p,s)=>{assert.equal(plan(s).status,'pending_user');assert.equal(plan(s).reason,'JOIN_MANUAL_FIELD');}));
 await test('hidden control blocks fixture plan',async()=>withPage('hidden',async(p,s)=>assert.throws(()=>plan(s),/UNSUPPORTED_FIXTURE/)));
 await test('missing verified answer and wrong CV hash stop',async()=>withPage('normal',async(p,s)=>{const a={...answers};delete a.first_name;assert.equal(plan(s,{approvedAnswers:a}).status,'pending_user');await assert.rejects(fillSyntheticFixture(p,binding,plan(s),{cv:Buffer.from('wrong')}),/ATTACHMENT_BYTES_MISMATCH/);}));
 await test('unapproved new fields and wrong role binding stop',async()=>withPage('normal',async(p,s)=>{assert.throws(()=>plan(s,{approvedAnswers:{...answers,new_field:answer('unknown')}}),/UNKNOWN_APPROVED_FIELD/);assert.throws(()=>plan(s,{binding:{...binding,identity:'wrong'}}),/FIXTURE_ONLY/);}));
 await test('all fixture tests sent zero applications',()=>assert.equal(posts,0));
 }finally{await browser.close();server.closeAllConnections();await new Promise(r=>server.close(r));}
 const result={version:'2.3.0-join-review.1',mode:'synthetic_fixture',passed:report.filter(x=>x.status==='PASS').length,failed:report.filter(x=>x.status==='FAIL').length,checks:report,fixture_posts:posts,external_submissions:0,register_writes:0,production_ready:false};
 await fs.writeFile(path.join(__dirname,'join-review-result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));if(result.failed)process.exitCode=1;
}
main().catch(e=>{console.error(e);process.exitCode=1;});
