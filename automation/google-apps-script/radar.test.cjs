'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const code = fs.readFileSync(path.join(__dirname, 'Code.gs'), 'utf8');
function load(extras = {}) {
  const sandbox = vm.createContext({console: {warn() {}, info() {}}, ...extras});
  vm.runInContext(code, sandbox, {filename: 'Code.gs', timeout: 2000});
  return sandbox;
}


test('30-minute trigger migration is idempotent and preserves the old trigger until replacement', () => {
  const events = [], data = new Map(), existing = {getHandlerFunction() {return 'runVacatureRadar';}};
  let triggers = [existing];
  const s = load({ScriptApp:{
    getProjectTriggers() {return triggers;},
    newTrigger(name) {
      assert.equal(name, 'runVacatureRadar');
      return {timeBased() {return this;},everyMinutes(n) {
        events.push('create:' + n); assert.equal(n, 30); return this;
      },create() {
        const trigger = {getHandlerFunction() {return 'runVacatureRadar';}};
        triggers.push(trigger); return trigger;
      }};
    },
    deleteTrigger(trigger) {events.push('delete'); triggers = triggers.filter(x => x !== trigger);}
  }});
  const props={getProperty(k) {return data.get(k)||null;},setProperty(k,v){data.set(k,v);}};
  assert.equal(s.radarEnsure30MinuteTrigger_(props),'30m_trigger_migrated');
  assert.equal(triggers.length,1);
  assert.equal(events[0],'create:30');
  assert.equal(events[1],'delete');
  assert.equal(s.radarEnsure30MinuteTrigger_(props),'30m_already_configured');
  assert.equal(events.length,2);
});

test('manual scans report configured 30m trigger without changing any trigger', () => {
  const changes=[];
  let scripts=[{getHandlerFunction(){return 'runVacatureRadar';}}];
  const s=load({ScriptApp:{
    getProjectTriggers(){return scripts;},
    newTrigger(){changes.push('created');throw Error('Manual run must never create');},
    deleteTrigger(){changes.push('deleted');throw Error('Manual run must never delete');}
  }});
  const props={
    getProperty(key){assert.equal(key,'VACATURE_RADAR_TRIGGER_30M_V1');return 'done';},
    setProperty(){changes.push('property_written');throw Error('Never write in manual read');}
  };
  assert.equal(s.radarManualTriggerState_(props),'30m_already_configured');
  assert.deepEqual(changes,[]);
  scripts=[scripts[0],scripts[0]];
  assert.equal(s.radarManualTriggerState_(props),'multiple_triggers_no_change');
  scripts=[];
  assert.equal(s.radarManualTriggerState_(props),'no_trigger');
  scripts=[{getHandlerFunction(){return 'runVacatureRadar';}}];
  assert.equal(s.radarManualTriggerState_({getProperty(){return null;}}),
    'manual_interval_unverified');
});

test('ambiguous triggers block migration without deleting or creating any trigger', () => {
  let creates = 0;
  const s=load({ScriptApp:{
    getProjectTriggers() {return [{getHandlerFunction(){return 'runVacatureRadar';}},
      {getHandlerFunction(){return 'runVacatureRadar';}}];},
    newTrigger() {creates++; throw Error('unexpected create');}
  }});
  const props={getProperty(){return null;}};
  assert.throws(()=>s.radarEnsure30MinuteTrigger_(props),/Multiple Radar triggers/);
  assert.equal(creates,0);
});

test('full candidate audit triages all 115 without verification claims or modifying evidence', () => {
  const s=load(), now='2026-11-22T14:00:00.000Z';
  const active=[{id:'greenhouse',type:'ats',url:'https://job-boards.greenhouse.io/'},
    {id:'google-jobs',type:'discovery',url:'https://www.google.com/search'}];
  const rows=Array.from({length:115},(_,i)=>{
    const row=new Array(17).fill('');
    row[0]='candidate-'+i;
    row[3]=i===114?'retired-source':i===113?'google-jobs':'greenhouse';
    row[6]='WordPress Developer '+i;
    row[7]=i===113?'https://www.jobleads.com/nl/job/role':
      'https://job-boards.greenhouse.io/acme/jobs/'+i;
    row[10]=i<12?'excluded_listing_page':i===12?'closed_official':
      i===13?'historical_review':i===14?'geography_restricted_review':
      i===15?'existing_register_role_review':'date_unknown_review';
    if (i===16) {
      row[14]='AUTO_EVIDENCE_READY_REVIEW';
      row[15]='Handmatige bewijsnotitie, niet wijzigen';
    }
    if (i===17) row[14]='Buiten NL';
    if (i===18) row[14]='Onvoldoende functiematch';
    if (i===19) row[14]='Buiten 7 dagen op bronhint';
    return row;
  });
  const baseline=JSON.stringify(rows),out=s.radarCandidateAssessmentRows_(rows,active,now);
  assert.equal(out.length,115);
  assert.equal(JSON.stringify(rows),baseline,'candidate statuses and notes are unchanged');
  assert.equal(out[0][5],'BUITEN_VACATURE_SELECTIE');
  assert.equal(out[12][5],'ALS_GESLOTEN_GEMARKEERD');
  assert.equal(out[13][5],'HISTORISCHE_BRONHINT');
  assert.equal(out[14][5],'NL_NIET_TOEGESTAAN_VOLGENS_BRON');
  assert.equal(out[15][5],'BESTAANDE_REGISTER_MATCH_CONTROLEREN');
  assert.equal(out[16][5],'VOORBEWIJS_NOG_HANDMATIG_CONTROLEREN');
  assert.equal(out[16][7],'AUTO_EVIDENCE_READY_REVIEW');
  assert.equal(out[17][5],'NL_NIET_TOEGESTAAN_VOLGENS_BRON');
  assert.equal(out[18][5],'FUNCTIEMATCH_NIET_BEWEZEN');
  assert.equal(out[19][5],'HISTORISCHE_BRONHINT');
  assert.equal(out[17][7],'Buiten NL','the previous human signal stays visible');
  assert.equal(out[113][5],'OFFICIELE_VACATURELINK_NIET_BEWEZEN');
  assert.equal(out[114][5],'BRON_NIET_ACTIEF');
  assert.ok(out.every(row=>row.length===10));
  assert.ok(out.every(row=>!/(?:^|_)VERIFIED(?:_|$)|GECONTROLEERD_EN_GEVERIFIEERD/.test(row[5])));
});

test('audit snapshots trim old derived records without changing the canonical lead sheet', () => {
  const s=load(),header=['id','triage'],events=[];
  const tab={
    getLastRow(){return 116;},getMaxRows(){return 150;},
    getRange(row,column,height=1,width=1) {
      return {
        getValue(){assert.equal(row,1);return header[column-1];},
        setValues(values){events.push(['write',row,column,height,width,values.length]);},
        clearContent(){events.push(['clear',row,column,height,width]);}
      };
    }
  };
  const target={getSheetByName(name){assert.equal(name,'Kandidaatbeoordeling');return tab;}};
  s.radarWriteAuditSnapshot_(target,'Kandidaatbeoordeling',header,[['active','control needed']]);
  assert.deepEqual(events,[['write',2,1,1,2,1],['clear',3,1,114,2]]);
  events.length=0;
  const bad={
    getLastRow(){return 4;},getMaxRows(){return 15;},
    getRange(row,column){return {getValue(){return column===2?'wrong':header[column-1];},
      setValues(){events.push(['wrong_write']);}};}
  };
  assert.throws(()=>s.radarWriteAuditSnapshot_(
    {getSheetByName(){return bad;}},'Kandidaatbeoordeling',header,[]),
    /header conflict/);
  assert.deepEqual(events,[],'corrupted schema must fail closed');
});

test('fastlane audit reports actual account-specific Apps Script properties and cooldowns', () => {
  const s=load(),now=Date.parse('2026-11-22T14:00:00Z');
  const state=new Map([
    ['RADAR_SOURCE_FAILURE_AT_workable_awesomemotive',String(now-60*60000)],
    ['RADAR_SOURCE_FAILURE_COUNT_workable_awesomemotive','3'],
    ['RADAR_SOURCE_RETRY_AT_workable_awesomemotive',String(now+60*60000)],
    ['RADAR_SOURCE_SUCCESS_remote-ok_global',String(now-20*60000)],
    ['RADAR_SOURCE_SUCCESS_greenhouse_gitlab',String(now-4*86400000)]
  ]);
  const props={getProperty(k){return state.get(k)||null;},
    setProperty(){throw Error('read-only audit must not update source state');}};
  const specs=[
    {adapter:'workable',source_id:'workable',account:'awesomemotive'},
    {adapter:'remoteok',source_id:'remote-ok',account:'global'},
    {adapter:'greenhouse',source_id:'greenhouse',account:'gitlab'},
    {adapter:'lever',source_id:'lever',account:'example'}
  ];
  const rows=s.radarFastlaneAuditRows_(specs,props,now);
  assert.equal(rows.length,4);
  assert.deepEqual(rows.map(x=>x[3]),[
    'WACHTTIJD','RECENT_SUCCES','OUD_SUCCES','GEEN_BEWEZEN_SUCCES']);
  assert.equal(rows[0][6],new Date(now+60*60000).toISOString());
  assert.equal(rows[1][4],new Date(now-20*60000).toISOString());
  assert.equal(rows[2][4],new Date(now-4*86400000).toISOString());
  assert.equal(rows[3][4],'');
});

test('normal 30-minute runner refreshes candidate and source audits without a new trigger', () => {
  const codeStart=code.indexOf('function runVacatureRadar(event) {');
  const codeEnd=code.indexOf('function verifyVacatureRadarOnDemand()',codeStart);
  const runner=code.slice(codeStart,codeEnd);
  assert.match(runner,/radarCandidateAssessment_\(register,radar,Date\.now\(\)\)/);
  assert.match(runner,/radarFastlaneAudit_\(radar,sourceSpecs,props,Date\.now\(\)\)/);
  assert.ok(runner.indexOf('radarVerifyExistingCandidates_(') <
    runner.indexOf('radarCandidateAssessment_('));
  assert.ok(runner.indexOf('radarCandidateAssessment_(') <
    runner.indexOf('radarUpdateDashboard_('));
  assert.match(runner,/candidateAudit = \{status:'error_preserved_data'\}/);
  assert.match(runner,/fastlaneAudit = \{status:'error_preserved_data'\}/);
});

test('registered source URLs reject private and non-HTTPS targets', () => {
  const s=load();
  assert.equal(s.radarPublicRequestUrl_({id:'source',url:'http://example.com/jobs'},0),'');
  assert.equal(s.radarPublicRequestUrl_({id:'source',url:'https://127.0.0.1/admin'},0),'');
  assert.equal(s.radarPublicRequestUrl_({id:'source',url:'https://example.com/jobs'},0),'https://example.com/jobs');
  assert.match(s.radarPublicRequestUrl_({id:'google-jobs',url:'https://www.google.com/search'},1),
    /^https:\/\/www\.google\.com\/search\?q=.*Elementor/);
});

test('HTML JobPosting is saved only as an unverified remote role', () => {
  const s=load();
  const src={id:'company-demo',name:'Demo Employer',type:'employer_direct',url:'https://demo.example/jobs/'};
  const html='<script type="application/ld+json">'+JSON.stringify({
    '@context':'https://schema.org','@type':'JobPosting',title:'WordPress Developer',
    datePosted:'2026-11-21',jobLocationType:'TELECOMMUTE',
    applicantLocationRequirements:{name:'Europe'},
    hiringOrganization:{name:'Demo Employer'},
    description:'Build WooCommerce websites',url:'https://demo.example/jobs/123'
  })+'</script>';
  const jobs=s.radarPublicJobPostings_(html,src,src.url);
  assert.equal(jobs.length,1);
  assert.equal(jobs[0].location,'Remote - Europe');
  assert.equal(jobs[0].url,'https://demo.example/jobs/123');
  const pending=s.radarReview_(jobs[0],{max_posting_age_days:7},Date.parse('2026-11-21T12:00:00Z'));
  assert.equal(pending.status,'needs_official_review');
  const hybrid=s.radarPublicJobPostings_(html.replace('TELECOMMUTE','HYBRID'),src,src.url);
  assert.equal(hybrid.length,0);
});

test('plain careers overview cannot manufacture remote vacancy candidates', () => {
  const s=load();
  const src={id:'company-demo',name:'Demo Employer',type:'employer_direct',url:'https://demo.example/careers/'};
  const html='<a href="/careers">Visit careers</a><a href="/jobs/role1">WordPress Developer</a>'+
    '<a href="/jobs/role2">Remote WordPress Developer</a>';
  const jobs=s.radarPublicRemoteLinks_(html,src,src.url);
  assert.equal(jobs.length,1);
  assert.equal(jobs[0].url,'https://demo.example/jobs/role2');
  assert.equal(jobs[0].publishedHint,'');
});

test('source health snapshot removes retired/stale rows after source-count shrink', () => {
  const s=load();
  const header=['source_id','source_type','source_url','attempted_utc',
    'http_result','remote_candidate_links','coverage_note'];
  const events=[];
  const sourceCount=192;
  const oldLastRow=243; // previously 242 registered sources plus header
  const tab={
    getLastRow(){return oldLastRow;},
    getMaxRows(){return oldLastRow;},
    getRange(row,column,rows=1,columns=1) {
      return {
        getValue(){assert.equal(row,1);return header[column-1];},
        setValues(values){events.push({op:'write',row,column,rows,columns,length:values.length});},
        clearContent(){events.push({op:'clear',row,column,rows,columns});}
      };
    }
  };
  const radar={getSheetByName(name){assert.equal(name,'Broncontrole 30m');return tab;}};
  const data=Array.from({length:sourceCount},(_,i)=>[
    'source-'+i,'employer_direct','https://example.test/jobs/'+i,
    '2026-11-22T00:00:00Z','http_200',0,'Last run'
  ]);
  s.radarPublicHealthSheet_(radar,data);
  assert.deepEqual(events,[
    {op:'write',row:2,column:1,rows:192,columns:7,length:192},
    {op:'clear',row:194,column:1,rows:50,columns:7}
  ]);
  // No deletions, no header edits and no touching other columns or Register.
});

test('source health snapshot retains unchanged rows and rejects header drift', () => {
  const s=load();
  const header=['source_id','source_type','source_url','attempted_utc',
    'http_result','remote_candidate_links','coverage_note'];
  let changed=0;
  const data=[['source-1','ats','https://example.test/jobs/',
    '2026-11-22T00:00:00Z','delegated_fastlane',0,'Delegated']];
  const make=(wrong)=>({
    getLastRow(){return 2;},getMaxRows(){return 2;},
    getRange(row,column){
      return {getValue(){return wrong && column===1 ? 'unexpected' : header[column-1];},
        setValues(){changed++;},clearContent(){throw Error('No stale rows to clear');}};
    }
  });
  s.radarPublicHealthSheet_({getSheetByName(){return make(false);}},data);
  assert.equal(changed,1);
  assert.throws(()=>s.radarPublicHealthSheet_(
    {getSheetByName(){return make(true);}},data),/header conflict/);
  assert.equal(changed,1,'Header mismatch cannot overwrite a previous report');
});

test('all 233 synthetic sources get a distinct outcome on a mocked fast public sweep', () => {
  const s=load({UrlFetchApp:{fetchAll(items) {
    return items.map(()=>({getResponseCode(){return 200;},
      getContentText(){return '<html><title>Careers</title><p>No jobs identified</p></html>';}}));
  }}});
  const header=['source_id','source_name','source_type','base_url','status'];
  const data=[header], log=[];
  for(let i=0;i<233;i++){
    data.push(['source-'+i,'Employer '+i,'employer_direct','https://demo.example/jobs/'+i,'active']);
  }
  const registry={
    getSheetByName(n) {assert.equal(n,'Bronnen');
      return {getName(){return 'Bronnen';},getDataRange(){return {getValues(){return data;}}}};}
  };
  let rows=0;
  const radar={
    getSheetByName(n){return null;},
    insertSheet(n){assert.equal(n,'Broncontrole 30m');return {
      getLastRow(){return rows;},getMaxRows(){return 1000;},
      setFrozenRows(){},
      getRange(r,c,ncol,width){return {setValues(v){log.push({r,c,v});rows=Math.max(rows,r+v.length-1);}};}
    };}
  };
  const m=new Map();
  const props={getProperty(k){return m.get(k)||null;},setProperty(k,v){m.set(k,v);}};
  const result=s.radarSweepPublicRegistry_(registry,radar,props,Date.now(),{},{},
    ['wordpress_ecosystem'],{max_posting_age_days:7});
  assert.equal(result.total,233);
  assert.equal(result.attempted,233);
  assert.equal(result.pending,0);
  assert.equal(result.added.length,0);
  assert.equal(log.filter(x=>x.r===2)[0].v.length,233);
  assert.match(log[0].v[0][0],/source_id/);
});

test('30-minute Apps Script imports external worker without repeating all source scans as slow network requests', () => {
  const s = load();
  assert.equal(s.VACATURE_RADAR.allowedSchedule,'apps_script_30m_safe_feed_and_on_demand_deep');
  const runSource = code.slice(code.indexOf('function runVacatureRadar(event) {'),
    code.indexOf('function enableVacatureRadar() {'));
  assert.doesNotMatch(runSource,/radarSweepPublicRegistry_\(/);
  assert.match(runSource,/radarWorkerImport_\(/);
  assert.match(runSource,/worker_unavailable_or_stale/);
});


test('worker feed source inventory is checked against live Register and freshness', () => {
  const s=load();
  const now=Date.parse('2026-11-21T12:00:00Z');
  const sources=[
    {id:'company-demo',name:'Demo Corp',type:'employer_direct',url:'https://demo.example/jobs/'},
    {id:'google-jobs',name:'Google',type:'discovery',url:'https://www.google.com/search'}
  ];
  const payload={schema_version:1,generated_at:'2026-11-21T11:58:00Z',source_count:2,
    sources:sources.map(x=>({source_id:x.id,url:x.url,status:'http_200',
      checked_at:'2026-11-21T11:58:00Z',browser:'rendered',candidate_count:1,
      coverage:'rendered_public_page_only'})),observations:[],google:[{status:'http_200',browser:'rendered'}]};
  const ok=s.radarWorkerParse_(JSON.stringify(payload),sources,now);
  assert.equal(ok.registered,2);
  assert.equal(ok.attempted,2);
  assert.equal(ok.browserCount,2);
  assert.match(ok.googleStatus,/http_200/);
  assert.throws(()=>s.radarWorkerParse_(JSON.stringify({...payload,
    generated_at:'2026-11-21T01:00:00Z'}),sources,now),/stale/);
  assert.throws(()=>s.radarWorkerParse_(JSON.stringify({...payload,
    sources:[{...payload.sources[0],url:'https://evil.example/'},payload.sources[1]]}),sources,now),
    /Untrusted/);
  assert.throws(()=>s.radarWorkerParse_(JSON.stringify({...payload,source_count:233}),sources,now),
    /mismatch/);
});

test('public worker candidate intake never promotes, repeats or accepts hybrid/non-remote', () => {
  const s=load();
  const sources=[{id:'company-demo',name:'Demo Corp',
    type:'employer_direct',url:'https://demo.example/jobs/'}];
  const core={source_id:'company-demo',job_id:'job-1',employer:'Demo Corp',
    title:'WordPress Developer',url:'https://demo.example/jobs/1',
    description:'Building WooCommerce stores',location:'Remote - Netherlands',
    review_status:'unverified',published_hint:'',
    evidence:'Official JobPosting candidate'};
  const rejected=[
    {...core,url:'https://demo.example/jobs/2',location:'Hybrid - Amsterdam'},
    {...core,url:'https://demo.example/jobs/3',location:'Remote - US only'},
    {...core,url:'https://demo.example/jobs/4',title:'AI Automation Engineer'},
    {...core,url:'http://demo.example/jobs/5'},
    {...core,source_id:'not-active',url:'https://demo.example/jobs/6'},
    {...core,url:'https://demo.example/jobs/7',review_status:'verified'}
  ];
  const seen={},old={};
  const config={max_posting_age_days:7};
  const when=Date.parse('2026-11-21T12:00:00Z');
  const rows=s.radarWorkerRows_([core,...rejected],sources,seen,old,
    ['wordpress_ecosystem','web_design_development'],config,when);
  assert.equal(rows.length,1);
  assert.equal(rows[0][6],'WordPress Developer');
  assert.equal(rows[0][10],'date_unknown_review');
  assert.match(rows[0][12],/unverified|unknown/i);
  assert.equal(s.radarWorkerRows_([core],sources,seen,old,
    ['wordpress_ecosystem'],config,when).length,0);
});

test('public worker retains distinct ATS role IDs sharing one careers URL and dedupes exact replays', () => {
  const s=load();
  const listing='https://jobs.lever.co/demo?page=2';
  const sources=[{id:'company-demo',name:'Demo Corp',
    type:'employer_direct',url:'https://demo.example/careers'}];
  const base={source_id:'company-demo',employer:'Demo Corp',
    url:listing,location:'Remote - Netherlands',review_status:'unverified',
    published_hint:'2026-11-20',description:'Building WordPress websites',
    evidence:'Distinct role-specific ATS IDs'};
  const first={...base,job_id:'ats-role-123',title:'Remote WordPress Developer'};
  const second={...base,job_id:'ats-role-456',title:'Remote WooCommerce Developer'};
  const known={},old={};
  const when=Date.parse('2026-11-21T12:00:00Z');
  const selected=s.radarWorkerRows_([first,second,{...first}],sources,known,old,
    ['wordpress_ecosystem'],{max_posting_age_days:7},when);
  assert.equal(selected.length,2);
  assert.notEqual(selected[0][0],selected[1][0]);
  assert.equal(selected[0][10],'needs_official_review');
  assert.equal(selected[1][10],'needs_official_review');
  assert.equal(Boolean(known[listing]),false);
  assert.equal(s.radarWorkerRows_([first,second],sources,known,old,
    ['wordpress_ecosystem'],{max_posting_age_days:7},when).length,0);
});

test('worker importer rejects generic listings, sales roles, US-based and remote-friendly', () => {
  const s=load();
  const src=[{id:'wordpress-jobs',type:'job_board',name:'WordPress Jobs',url:'https://jobs.wordpress.net/'}];
  const common={source_id:'wordpress-jobs',review_status:'unverified',
    employer:'WordPress Jobs',location:'Remote',description:''};
  const titles=[
    'Remote WordPress Jobs',
    'Browse more remote WordPress jobs',
    'Frontend Developer Remote Jobs',
    'Remote Frontend Jobs in USA',
    'WordPress Plugin Growth Marketer - Remote',
    'WordPress Sales Support Specialist Remote',
    'Web Developer: WordPress & HubSpot (U.S. Based, Remote Contractor)',
    'Frontend Developer (Remote Friendly)'
  ];
  const bad=titles.map((title,i)=>({...common,title,
    job_id:'blocked'+i,url:'https://jobs.wordpress.net/job/blocked-'+i}));
  const ok={...common,title:'Remote WordPress Support Specialist',
    job_id:'good',url:'https://jobs.wordpress.net/job/123'};
  const rows=s.radarWorkerRows_([...bad,ok],src,{},{},
      ['wordpress_ecosystem','web_design_development'],{max_posting_age_days:7},
      Date.parse('2026-11-21T13:00:00Z'));
  assert.equal(rows.length,1);
  assert.equal(rows[0][6],ok.title);
});

test('public worker intake rejects service and generic listings after SearXNG', () => {
  const s=load();
  const source=[{id:'google-jobs',name:'Public search discovery',
    type:'discovery',url:'https://www.google.com/search'}];
  const base={source_id:'google-jobs',review_status:'unverified',
    employer:'Unknown',location:'Remote - unverified',
    description:'WordPress Elementor fully remote websites',
    published_hint:'',evidence:'Public SearXNG search snippet'};
  const cases=[
    ['Hire Remote WordPress Developer in Europe | Ajay Maanju',
      'https://ajaymaanju.com/hire-wordpress-developer-europe'],
    ['600+ Remote Frontend Developer Roles - WFH & Flexible Schedules',
      'https://jobgether.com/remote-jobs/frontend-developer'],
    ['The Best Freelance Front-End Developers for Hire in Nov 2026',
      'https://arc.dev/hire-developers/front-end'],
    ['Looking for freelance Elementor website designer - Reddit',
      'https://www.reddit.com/r/elementor/comments/test/role']
  ];
  const invalid=cases.map(([title,url],i)=>({...base,title,url,job_id:'bad'+i}));
  const valid={...base,title:'Remote WordPress Front-End Developer',
    job_id:'valid',url:'https://weworkremotely.com/remote-jobs/example-company-front-end-wordpress-developer'};
  const rows=s.radarWorkerRows_([...invalid,valid],source,{},{},
    ['wordpress_ecosystem','web_design_development'],
    {max_posting_age_days:7},Date.parse('2026-11-21T12:55:00Z'));
  assert.equal(rows.length,1);
  assert.equal(rows[0][7],valid.url);
  assert.equal(rows[0][10],'date_unknown_review');
});

test('Apps Script code parses in V8 without executing a schedule', () => {
  const ctx = load();
  assert.equal(typeof ctx.runVacatureRadar, 'function');
  assert.equal(typeof ctx.enableVacatureRadar, 'function');
  assert.equal(typeof ctx.disableVacatureRadar, 'function');
});

test('idle trigger preserves the last real scan counts and records trigger separately', () => {
  const s = load();
  const writes = {};
  const radar = {getSheetByName() {return {getRange(cell) {
    return {
      setValue(value) {writes[cell] = value;},
      getValue() {return cell === 'B29' ? 11 : '';},
      setValues(value) {writes[cell] = value;}
    };
  }};}};
  s.radarUpdateDashboard_(radar, true, {
    at: '2026-11-19T11:00:00.000Z', attemptedSources: 0,
    failedSources: 0, newLeads: 0, inspected: 0, alertCandidates: 0,
    failedAccounts: [], coolingDownSources: [], status: 'idle_no_sources_due',
    configuredSources: 20, dueSources: 0, lastSourceFetchAt: '2026-11-19T10:50:00.000Z'
  }, {});
  assert.equal(writes.B10, '2026-11-19T11:00:00.000Z');
  assert.equal(writes.B19, 'Geen bronnen aan de beurt bij deze uitvoering');
  for (const cell of ['B11','B12','B13','B14','B16','B17','B20','B22']) {
    assert.equal(Object.hasOwn(writes, cell), false, cell);
  }
  assert.equal(writes.A10, 'Laatste uitvoering (UTC)');
  assert.equal(writes.B23, 0);
  assert.equal(writes['A28:B34'][1][1], 11);
  assert.equal(writes['A28:B34'][6][1], 'Handmatig');
});


test('Workable diagnostics never assert success without an Apps Script success property', () => {
  const s = load();
  const data = new Map();
  const p = {getProperty(key) {return data.get(key) || null;}};
  const now = Date.parse('2026-11-21T10:00:00Z');
  const rows = s.radarWorkableHealth_(p, now);
  assert.equal(rows.length, 2);
  assert.match(rows[0][1], /Nog geen succesvolle/);
  assert.match(rows[1][1], /Nog geen succesvolle/);
  data.set('RADAR_SOURCE_SUCCESS_workable_awesomemotive', String(now - 5 * 60000));
  data.set('RADAR_SOURCE_OBSERVATIONS_workable_awesomemotive', '3');
  const success = s.radarWorkableHealth_(p, now);
  assert.match(success[0][1], /SUCCES/);
  assert.match(success[0][1], /ingelezen: 3/);
  assert.doesNotMatch(success[1][1], /SUCCES/);
});

test('Workable diagnostic respects retry-after and exponential cooldown', () => {
  const s = load();
  const now = Date.parse('2026-11-21T10:00:00Z');
  const data = new Map([
    ['RADAR_SOURCE_FAILURE_AT_workable_humanmade', String(now - 30 * 60000)],
    ['RADAR_SOURCE_FAILURE_COUNT_workable_humanmade', '4'],
    ['RADAR_SOURCE_RETRY_AT_workable_humanmade', String(now + 2 * 3600000)],
    ['RADAR_SOURCE_ERROR_workable_humanmade', 'Source HTTP 429']
  ]);
  const p = {getProperty(key) {return data.get(key) || null;}};
  const rows = s.radarWorkableHealth_(p, now);
  assert.match(rows[1][1], /FOUT/);
  assert.match(rows[1][1], /429/);
  assert.match(rows[1][1], /2026-11-21T12:00:00.000Z/);
  assert.equal(s.radarSourceDue_({adapter:'workable',source_id:'workable',account:'humanmade'},now,p).ready, false);
});

test('application dashboard metrics exclude test records', () => {
  const s = load();
  function sheet(rows) {return {getName() {return 'mock';}, getDataRange() {
    return {getValues() {return rows;}};
  }};}
  const register = {
    getSheetByName(name) {
      if (name === 'Applications') return sheet([
        ['vacancy_id','status'],
        ['real-ready','prepared_cv_ready'], ['real-submitted','submitted'],
        ['real-rejected','rejected'], ['test:ready','prepared_cv_ready'],
        ['real-applied','applied'], ['history:applied','applied']
      ]);
      if (name === 'ApplicationEvents') return sheet([
        ['event_id','vacancy_id','event_type'],
        ['reply-1','real-reply','employer_reply'], ['reply-1','real-reply','employer_reply'],
        ['reply-2','test:reply','employer_reply'],
        ['submitted-1','real-applied','submitted'],
        ['submitted-2','real-rejected','submitted']
      ]);
      if (name === 'Vacatures') return sheet([
        ['vacancy_id','status'], ['real-closed','closed'], ['history:closed','closed']
      ]);
      throw new Error('Unexpected sheet: ' + name);
    }
  };
  assert.deepEqual(JSON.parse(JSON.stringify(s.radarApplicationMetrics_(register))), {
    readyPackages: 1, submitted: 3, replies: 1, interviews: 0, closedOrRejected: 1, closedVacancies: 1
  });
});

test('canonical URL removes tracking parameters, never private or HTTP hosts', () => {
  const s = load();
  assert.equal(s.radarNormalizeUrl_('https://jobs.example.com/role/1/?utm_source=a&gclid=1&ref=person#apply'),
               'https://jobs.example.com/role/1?ref=person');
  assert.equal(s.radarNormalizeUrl_('http://jobs.example.com/role/1'), '');
  assert.equal(s.radarNormalizeUrl_('https://localhost/admin'), '');
  assert.equal(s.radarNormalizeUrl_('https://192.168.1.5/admin'), '');
  assert.equal(s.radarNormalizeUrl_('https://jobs.example.com/role/1/'),
               'https://jobs.example.com/role/1');
});

test('WordPress-only policy does not accept generic frontend and AI automation jobs', () => {
  const s = load();
  assert.equal(s.radarRelevant_('WordPress Developer', '', ['wordpress_ecosystem']), true);
  assert.equal(s.radarRelevant_('PHP Engineer', 'Build WooCommerce plugins', ['wordpress_ecosystem']), true);
  assert.equal(s.radarRelevant_('React frontend developer', 'Build a mobile app', ['wordpress_ecosystem']), false);
  assert.equal(s.radarRelevant_('AI Automation Engineer', 'Implement n8n flows', ['wordpress_ecosystem']), false);
  assert.equal(s.radarRelevant_('Web Designer', '', ['web_design_development']), true);
});

test('Ashby hybrid, hidden listings and unknown status are never marked verified', () => {
  const s = load();
  const spec = {adapter: 'ashby', account: 'acme', source_id: 'ashby', source_type: 'ats'};
  const rows = [
    {id: 'hybrid', title: 'WordPress Engineer', jobUrl: 'https://jobs.ashbyhq.com/acme/hybrid',
     isListed: true, isRemote: true, workplaceType: 'Hybrid'},
    {id: 'hidden', title: 'WordPress Engineer', jobUrl: 'https://jobs.ashbyhq.com/acme/hidden',
     isListed: false, workplaceType: 'Remote'},
    {id: 'remote', title: 'WordPress Engineer', jobUrl: 'https://jobs.ashbyhq.com/acme/remote',
     isListed: true, workplaceType: 'Remote', publishedAt: '2026-11-15'},
  ];
  const result = s.radarCandidates_(spec, JSON.stringify({jobs: rows}));
  assert.equal(result.length, 1);
  assert.equal(result[0].jobId, 'acme:remote');
  assert.match(result[0].note, /original date unverified/i);
});

test('Greenhouse does not treat updated_at as the original publication', () => {
  const s = load();
  const spec = {adapter: 'greenhouse', account: 'acme', source_id: 'greenhouse', source_type: 'ats'};
  const result = s.radarCandidates_(spec, JSON.stringify({jobs: [
    {id: 1, title: 'WordPress Developer',
     absolute_url: 'https://boards.greenhouse.io/acme/jobs/1',
     updated_at: '2026-11-16'},
  ]}));
  assert.equal(result.length, 1);
  assert.equal(result[0].publishedHint, '');
});

test('Lever EU region is explicit and invalid ATS tokens are rejected', () => {
  const s = load();
  assert.match(s.radarSpecUrl_({adapter: 'lever', account: 'acme', options: {api_region: 'eu'}}),
               /^https:\/\/api\.eu\.lever\.co\/v0\/postings\/acme/);
  assert.match(s.radarSpecUrl_({adapter: 'lever', account: 'acme'}),
               /^https:\/\/api\.lever\.co\/v0\/postings\/acme/);
  assert.equal(s.radarSpecUrl_({adapter: 'lever', account: '../evil'}), '');
});

test('five official WordPress RSS categories are pinned and non-web roles are rejected', () => {
  const s=load();
  for(const account of ['development','design','general','support','plugin-development']) {
    assert.equal(s.radarSpecUrl_({adapter:'wordpressjobs',account}),
      'https://jobs.wordpress.net/job_category/'+account+'/feed/');
  }
  for(const account of ['writing','translation','../secret','']) {
    assert.equal(s.radarSpecUrl_({adapter:'wordpressjobs',account}), '');
  }
  const family=['wordpress_ecosystem','web_design_development'];
  assert.equal(s.radarRelevant_('Web Developer/Partner',
    'We build and maintain WordPress websites with Elementor',family),true);
  assert.equal(s.radarRelevant_('WordPress Technical Support Specialist','',family),true);
  assert.equal(s.radarRelevant_('WordPress Plugin Developer','',family),true);
  assert.equal(s.radarRelevant_('WordPress Plugin Growth Marketer - Remote','',family),false);
  assert.equal(s.radarRelevant_('WordPress Sales Support Specialist Remote','',family),false);
  assert.equal(s.radarRelevant_('WordPress Designer Elementor AI QA','',family),true);
});

test('WordPress general RSS cannot substitute category name for employer or NL eligibility', () => {
  const fields={
    guid:'https://jobs.wordpress.net/job/web-developer-partner/',
    title:'Web Developer/Partner',
    link:'https://jobs.wordpress.net/job/web-developer-partner/',
    pubDate:'Tue, 17 Nov 2026 12:00:00 +0000',
    description:'Build and maintain WordPress websites with Elementor for remote clients.'
  };
  const item={getChild(name){
    return Object.prototype.hasOwnProperty.call(fields,name) ?
      {getText(){return fields[name];}} : null;
  }};
  const document={getRootElement(){return {getChild(name){
    return name==='channel' ? {getChildren(n){return n==='item'?[item]:[];}} : null;
  }};}};
  const s=load({XmlService:{parse(){return document;}}});
  const spec={adapter:'wordpressjobs',account:'general',
    source_id:'wordpress-jobs',source_type:'wordpress_discovery'};
  const jobs=s.radarCandidates_(spec,'<rss/>');
  assert.equal(jobs.length,1);
  assert.equal(jobs[0].sourceId,'wordpress-jobs');
  assert.equal(jobs[0].employer,'');
  assert.equal(s.radarRelevant_(jobs[0].title,jobs[0].description,
    ['wordpress_ecosystem','web_design_development']),true);
  assert.equal(s.radarReview_(jobs[0],{max_posting_age_days:7},
    Date.parse('2026-11-21T12:00:00Z')).status,'remote_nl_unknown_review');
});

test('SmartRecruiters cannot manufacture a job URL from just a job ID', () => {
  const s = load();
  const spec = {adapter: 'smartrecruiters', account: 'acme', source_id: 'smartrecruiters', source_type: 'ats'};
  const result = s.radarCandidates_(spec, JSON.stringify({content: [
    {id: '1', name: 'WordPress Developer'},
    {id: '2', name: 'WordPress Developer', applyUrl: 'https://jobs.smartrecruiters.com/acme/2'},
  ]}));
  assert.equal(result.length, 1);
  assert.equal(result[0].url, 'https://jobs.smartrecruiters.com/acme/2');
});

test('supported non-ATS discovery feeds produce only observations', () => {
  const s = load();
  const examples = [
    ['remoteok', [{id: 7, position: 'WordPress Developer', apply_url: 'https://remoteok.com/remote-jobs/7'}]],
    ['himalayas', {jobs: [{guid: 'x', title: 'WordPress Developer',
      applicationLink: 'https://himalayas.app/jobs/wp-dev'}]}],
    ['jobicy', {jobs: [{id: 8, jobTitle: 'WordPress Developer', url: 'https://jobicy.com/jobs/8'}]}],
    ['remotive', {jobs: [{id: 9, title: 'WordPress Developer', url: 'https://remotive.com/remote-jobs/9'}]}],
  ];
  for (const [adapter, data] of examples) {
    const rows = s.radarCandidates_({adapter, source_id: adapter, source_type: 'job_board', account: 'global'},
                                   JSON.stringify(data));
    assert.equal(rows.length, 1, adapter);
    assert.ok(rows[0].url.startsWith('https://'), adapter);
  }
});


test('Workable uses the official public careers API endpoint', () => {
  const s = load();
  assert.equal(
    s.radarSpecUrl_({adapter:'workable',account:'humanmade'}),
    'https://apply.workable.com/api/v1/widget/accounts/humanmade?details=true'
  );
  assert.equal(
    s.radarSpecUrl_({adapter:'workable',account:'awesomemotive'}),
    'https://apply.workable.com/api/v1/widget/accounts/awesomemotive?details=true'
  );
});

test('all official ATS endpoints disallow redirects', () => {
  const options = [];
  const s = load({UrlFetchApp:{fetch(url, opts) {
    options.push({url, opts});
    return {
      getResponseCode() {return 200;},
      getContentText() {return JSON.stringify({jobs:[]});}
    };
  }}});
  s.radarFetchSource_({adapter:'workable',account:'humanmade'});
  s.radarFetchSource_({adapter:'greenhouse',account:'acme'});
  assert.equal(options[0].url,
    'https://apply.workable.com/api/v1/widget/accounts/humanmade?details=true');
  assert.equal(options[0].opts.followRedirects, false);
  assert.equal(options[1].opts.followRedirects, false);
});

test('Greenhouse accepts a bounded large board and falls back to official summary only above cap', () => {
  const reqs = [];
  const ctx = load({
    UrlFetchApp: {
      fetch(url) {
        reqs.push(url);
        return {
          getResponseCode() {return 200;},
          getContentText() {
            return url.includes('content=false') ? JSON.stringify({jobs: []}) : 'x'.repeat(4250001);
          }
        };
      }
    }
  });
  assert.equal(ctx.radarFetchSource_({adapter:'greenhouse',account:'gitlab'}), '{"jobs":[]}');
  assert.equal(reqs.length, 2);
  assert.match(reqs[0], /content=true$/);
  assert.match(reqs[1], /content=false$/);
  assert.throws(() => ctx.radarHttp_('https://boards-api.greenhouse.io/test'), /safety budget/);
  const normal = load({UrlFetchApp:{fetch() {return {
    getResponseCode() {return 200;},
    getContentText() {return 'x'.repeat(3900000);}
  };}}});
  assert.equal(normal.radarHttp_('https://boards-api.greenhouse.io/test').length, 3900000);
});


test('Unix-second and Unix-millisecond publication dates are classified correctly', () => {
  const s=load();
  const now=Date.parse('2026-11-17T00:00:00Z');
  const d=Date.parse('2026-11-15T00:00:00Z');
  assert.equal(s.radarPublicationMs_(String(Math.trunc(d / 1000))), d);
  assert.equal(s.radarPublicationMs_(String(d)), d);
  assert.equal(s.radarPublicationMs_('2026-11-15T00:00:00Z'), d);
  assert.ok(Number.isNaN(s.radarPublicationMs_('')));
  assert.ok(Number.isNaN(s.radarPublicationMs_('abc')));
  const base={publishedHint:String(Math.trunc(d / 1000)),
    title:'WordPress Developer', location:'Remote - Netherlands',
    description:'Build WordPress plugins'};
  const result=s.radarReview_(base, {max_posting_age_days:'7'}, now);
  assert.equal(result.status,'needs_official_review');
  assert.equal(s.radarReview_({...base,publishedHint:'1792675549'},
       {max_posting_age_days:'7'},now).status,'historical_review');
});

test('Only material WordPress and website roles pass the current role-family policy', () => {
  const s = load();
  assert.equal(s.radarRelevant_('Senior Systems Engineer', 'We host WordPress websites', ['wordpress_ecosystem']), false);
  assert.equal(s.radarRelevant_('Sales Engineer', 'Help customers with WordPress hosting', ['wordpress_ecosystem']), false);
  assert.equal(s.radarRelevant_('Senior Product Designer', 'WordPress can be used by clients', ['wordpress_ecosystem']), false);
  assert.equal(s.radarRelevant_('Web Developer', 'Build custom WordPress themes', ['wordpress_ecosystem']), true);
  assert.equal(s.radarRelevant_('PHP Engineer', 'Build WooCommerce plugins', ['wordpress_ecosystem']), true);
  assert.equal(s.radarRelevant_('AI Automation Engineer', 'Build n8n automation and market WordPress products', ['wordpress_ecosystem']), false);
});

test('Past date, unknown date, US-only, hybrid and remote-Europe are distinct review outcomes', () => {
  const s=load();
  const now=Date.parse('2026-11-17T00:00:00Z');
  const config={max_posting_age_days: '7'};
  const base={title:'WordPress Developer', publishedHint:'2026-11-15T10:00:00Z',
    description:'Build WordPress plugins for remote teams',location:'Remote - Europe'};
  const check=(x)=>s.radarReview_({...base,...x},config,now);
  assert.equal(check({}).status,'needs_official_review');
  assert.equal(check({publishedHint:'2026-08-17T00:00:00Z'}).status,'historical_review');
  assert.equal(check({publishedHint:''}).status,'date_unknown_review');
  assert.equal(check({location:'Hybrid - Amsterdam'}).status,'not_fully_remote_review');
  assert.equal(check({location:'Remote - US only',description:'US only applicants'}).status,'geography_restricted_review');
  assert.equal(check({location:'Remote',description:'Build WordPress plugins'}).status,'remote_nl_unknown_review');
  assert.equal(check({location:'Remote - Worldwide'}).alert,true);
  assert.equal(check({publishedHint:'2026-11-19T00:00:00Z'}).status,'date_conflict_review');
  assert.equal(check({location:'Remote - Spain', description:'We serve customers across Europe and build WordPress plugins'}).status, 'remote_nl_unknown_review');
  assert.equal(check({location:'Remote - Netherlands', description:'Build WordPress plugins'}).alert, true);
  assert.equal(check({location:'Remote',description:'You can be based anywhere in Europe'}).alert, true);
  assert.equal(check({location:'Remote',description:'Work from anywhere in Europe'}).alert, true);
  assert.equal(check({location:'Remote',description:'We work with customers in Europe'}).status,'remote_nl_unknown_review');
});

function dataSheet(name, rows) {
  return {
    getName() {return name;},
    getDataRange() {return {getValues() {return rows.map(row => row.slice());}};},
    getLastRow() {return rows.length;},
    getMaxRows() {return 1500;},
    insertRowsAfter() {throw new Error('Unexpected sheet enlargement');},
    getRange(a, b, c, d) {
      if (typeof a === 'string') {
        const cell = a.match(/^([AB])(\d+)/);
        b = cell[1] === 'A' ? 1 : 2;
        a = Number(cell[2]);
      }
      return {
        getValue() {return rows[a - 1]?.[b - 1] || '';},
        setValue(v) {
          if (typeof a === 'string') return;
          while (rows.length < a) rows.push([]);
          rows[a - 1][b - 1] = v;
        },
        setValues(values) {
          for (let i = 0; i < values.length; i++) {
            while (rows.length < a + i) rows.push([]);
            for (let j = 0; j < values[i].length; j++) rows[a + i - 1][b + j - 1] = values[i][j];
          }
        }
      };
    }
  };
}
function mockRun(schedule, jobOverrides = {}) {
  const cols = ['candidate_key','first_seen_utc','last_seen_utc','source_id',
    'source_job_id','employer','title','official_or_board_url','published_hint',
    'location','review_status','source_type','review_note'];
  const register = {
    Config: dataSheet('Config', [['key','value'], ['ingestion_schedule', schedule],
      ['target_role_families', 'wordpress_ecosystem'], ['allowed_work_locations', 'NL'], ['remote_scope','worldwide'], ['allowed_listing_languages','nl,en']]),
    Bronnen: dataSheet('Bronnen', [['source_id','status'], ['greenhouse','active']]),
    Vacatures: dataSheet('Vacatures', [['canonical_url','official_url']]),
    Applications: dataSheet('Applications', [['vacancy_id','application_url','status']]),
    ApplicationEvents: dataSheet('ApplicationEvents', [['event_id','vacancy_id','event_type']]),
    JobSnapshots: dataSheet('JobSnapshots', [['canonical_url']]),
  };
  const radar = {
    'Bronvondsten': dataSheet('Bronvondsten', [cols]),
    'Nieuwe vacatures': dataSheet('Nieuwe vacatures', [['officiele_url']]),
    Dashboard: dataSheet('Dashboard', [['name','value']])
  };
  const props = new Map(); const fetches = []; const mails = [];
  const stub = {
    SpreadsheetApp: {
      openById(id) {return {
        getSheetByName(name) {return (id === '1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0' ?
          register : radar)[name] || null;}
      };},
      flush() {},
    },
    LockService: {getScriptLock() {return {tryLock() {return true;}, releaseLock() {}};}},
    PropertiesService: {getScriptProperties() {return {
      getProperty(k) {return props.get(k) || null;},
      setProperty(k, v) {props.set(k, String(v));},
      deleteProperty(k) {props.delete(k);}
    };}},
    UrlFetchApp: {fetch(url) {
      fetches.push(url);
      let raw;
      if (url.includes('source-specs.deploy.json')) {
        raw = JSON.stringify([{source_id:'greenhouse',source_type:'ats',adapter:'greenhouse',account:'acme',employer:'Acme',listing_language:'en'}]);
      } else if (url.startsWith('https://boards-api.greenhouse.io/')) {
        const base = {id:1,title:'WordPress Developer',
          absolute_url:'https://boards.greenhouse.io/acme/jobs/1?utm_source=radar',
          first_published:'2026-11-15T00:00:00Z'};
        const overrides = Array.isArray(jobOverrides) ? jobOverrides : [jobOverrides];
        raw = JSON.stringify({jobs:overrides.map(extra => ({...base, ...extra}))});
      } else {
        throw new Error('Unexpected request: ' + url);
      }
      return {getResponseCode() {return 200;}, getContentText() {return raw;}};
    }},
    MailApp: {sendEmail(email) {mails.push(email);}},
    Session: {getEffectiveUser() {return {getEmail() {return '';}};}},
  };
  return {s: load(stub), register, radar, fetches, props, mails};
}

test('disabled policy makes no public requests, writes or emails', () => {
  const m = mockRun('on_demand_chatgpt_only');
  const result = m.s.runVacatureRadar();
  assert.equal(result.status, 'disabled_by_live_config');
  assert.equal(m.fetches.length, 0);
  assert.equal(m.radar['Bronvondsten'].getLastRow(), 1);
  assert.equal(m.mails.length, 0);
});


test('source failures have bounded exponential retry delay and success does not use the cooldown', () => {
  const s=load();
  const source={adapter:'greenhouse',source_id:'greenhouse',account:'acme'};
  const now=Date.parse('2026-11-17T00:00:00Z');
  const state=new Map();
  const props={getProperty(k) {return state.get(k) || null;}};
  assert.equal(s.radarSourceDue_(source,now,props).ready,true);
  const info=s.radarSourceDue_(source,now,props);
  state.set(info.failAtKey,String(now));
  state.set(info.failCountKey,'3'); // 60-minute cooldown
  assert.equal(s.radarSourceDue_(source,now+15*60000,props).ready,false);
  assert.equal(s.radarSourceDue_(source,now+15*60000,props).coolingDown,true);
  assert.equal(s.radarSourceDue_(source,now+59*60000,props).ready,false);
  assert.equal(s.radarSourceDue_(source,now+60*60000,props).ready,true);
  state.set(info.failAtKey,'0');
  state.set(info.failCountKey,'0');
  assert.equal(s.radarSourceDue_(source,now+60*60000,props).ready,true);
  state.set(info.key,String(now+60*60000));
  assert.equal(s.radarSourceDue_(source,now+65*60000,props).ready,false);
  assert.equal(s.radarSourceDue_(source,now+75*60000,props).ready,true);
});

test('a cooling-down source remains degraded while another source is due', () => {
  const s=load();
  assert.equal(s.radarRunStatus_(1,0,1),'degraded_source_cooldown');
  assert.equal(s.radarRunStatus_(0,0,0),'idle_no_sources_due');
  assert.equal(s.radarRunStatus_(1,0,0),'ok');
  assert.equal(s.radarRunStatus_(0,1,0),'degraded_source_failures');
});


test('missing original date and secondary salary data keep remote WordPress lead pending', () => {
  const m = mockRun('apps_script_15m_fastlane_and_on_demand_deep', {
    first_published: '',
    location: {name: 'Remote - Netherlands'},
    content: '<p>Build WordPress and WooCommerce websites.</p>'
    // The employer ATS does not provide salary information.
  });
  const result = m.s.runVacatureRadar();
  assert.equal(result.attemptedSources, 1);
  assert.equal(result.failedSources, 0);
  assert.equal(result.newLeads, 1);
  const row = m.radar['Bronvondsten'].getDataRange().getValues()[1];
  assert.equal(row[6], 'WordPress Developer');
  assert.equal(row[8], '');
  assert.equal(row[9], 'Remote - Netherlands');
  assert.equal(row[10], 'date_unknown_review');
  assert.match(row[12], /Original posting date unverified/);
  assert.equal(m.register.Vacatures.getLastRow(), 1);
  assert.equal(m.register.Applications.getLastRow(), 1);
  assert.equal(m.mails.length, 0);
});

test('a source cooling down after repeated errors remains visibly degraded', () => {
  const m=mockRun('apps_script_15m_fastlane_and_on_demand_deep');
  const now=Date.now();
  m.props.set('RADAR_SOURCE_FAILURE_AT_greenhouse_acme',String(now));
  m.props.set('RADAR_SOURCE_FAILURE_COUNT_greenhouse_acme','3');
  const result=m.s.runVacatureRadar();
  assert.equal(result.status,'degraded_source_cooldown');
  assert.equal(result.coolingDownSources[0],'greenhouse/acme');
  assert.equal(result.attemptedSources,0);
  assert.equal(result.failedSources,0);
  assert.equal(m.fetches.filter(x=>x.includes('greenhouse.io')).length,0);
});

test('an idle scheduled run is reported as no sources due, not a fresh successful poll', () => {
  const m=mockRun('apps_script_15m_fastlane_and_on_demand_deep');
  m.props.set('RADAR_SOURCE_SUCCESS_greenhouse_acme',String(Date.now()));
  const result=m.s.runVacatureRadar();
  assert.equal(result.status,'idle_no_sources_due');
  assert.equal(result.configuredSources,1);
  assert.equal(result.dueSources,0);
  assert.equal(result.attemptedSources,0);
  assert.equal(result.failedSources,0);
  assert.equal(result.lastSourceFetchAt,'');
  assert.equal(m.radar['Bronvondsten'].getLastRow(),1);
  assert.equal(m.mails.length,0);
  // GitHub spec manifest is retrieved once, but the source API is not polled.
  assert.equal(m.fetches.filter(x=>x.includes('greenhouse.io')).length,0);
});
test('enabled discovery appends only a new, unverified lead and dedupes on re-run', () => {
  const m = mockRun('apps_script_15m_fastlane_and_on_demand_deep');
  const one = m.s.runVacatureRadar();
  assert.equal(one.newLeads, 1);
  assert.equal(one.attemptedSources, 1);
  assert.equal(m.radar['Bronvondsten'].getLastRow(), 2);
  assert.equal(m.radar['Bronvondsten'].getDataRange().getValues()[1][10], 'remote_nl_unknown_review');
  assert.equal(m.register.Vacatures.getLastRow(), 1);
  assert.equal(m.register.Applications.getLastRow(), 1);
  // Force the same provider to be fetched again, proving cross-run URL dedupe.
  m.props.set('RADAR_SOURCE_SUCCESS_greenhouse_acme', '0');
  const two = m.s.runVacatureRadar({triggerUid: 'schedule'});
  assert.equal(two.triggered, true);
  assert.equal(two.lastTriggerAt, two.at);
  assert.equal(two.lastSourceSuccessAt, two.at);
  assert.equal(two.attemptedSources, 1);
  assert.equal(two.newLeads, 0);
  assert.equal(m.radar['Bronvondsten'].getLastRow(), 2);
  assert.equal(m.mails.length, 0);
  assert.equal(m.props.get('VACATURE_RADAR_LAST_RUN') !== undefined, true);
});

test('rate-limit responses keep the provider Retry-After delay', () => {
  const s = load({UrlFetchApp: {fetch() {
    return {getResponseCode() {return 429;}, getAllHeaders() {return {'Retry-After': '1800'};}};
  }}});
  const now = Date.now();
  assert.throws(() => s.radarFetchSource_({adapter:'workable', account:'humanmade'}), error =>
    /429/.test(error.message) && error.retryAt >= now + 1800000);
  assert.equal(s.radarRetryAfterMs_({'retry-after': 'Thu, 19 Nov 2026 11:00:00 GMT'},
    Date.parse('2026-11-19T10:00:00Z')), Date.parse('2026-11-19T11:00:00Z'));
  const state = new Map();
  const props = {getProperty(k) {return state.get(k) || null;}};
  const spec = {adapter:'workable', source_id:'workable', account:'humanmade'};
  const keys = s.radarSourceDue_(spec, now, props);
  state.set(keys.retryAtKey, String(now + 1800000));
  assert.equal(s.radarSourceDue_(spec, now + 900000, props).ready, false);
  assert.equal(s.radarSourceDue_(spec, now + 1800000, props).ready, true);
});

test('Himalayas missing geography does not imply worldwide eligibility', () => {
  const s = load();
  const rows = s.radarCandidates_({adapter:'himalayas', source_id:'himalayas', account:'global'},
    JSON.stringify({jobs:[{guid:'x', title:'WordPress Developer', pubDate:1795000000,
      description:'Remote work with CET hours on a contractor contract.',
      applicationLink:'https://himalayas.app/jobs/wp-dev'}]}));
  assert.equal(rows[0].location, '');
  assert.equal(s.radarPublicationMs_(rows[0].publishedHint), 1795000000000);
  assert.equal(s.radarReview_(rows[0], {max_posting_age_days:7}, 1795000000000).alert, false);
});

test('Workable public job locations never turn Remote Spain into remote Netherlands', () => {
  const s = load();
  const rows = s.radarCandidates_({adapter:'workable', source_id:'workable', account:'acme'},
    JSON.stringify({jobs:[{shortcode:'x', title:'WordPress Developer', published_on:'2026-11-18',
      telecommuting:true, locations:[{country:'Spain'}],
      url:'https://apply.workable.com/j/x'}]}));
  assert.equal(rows[0].location, 'Remote - Spain');
  assert.equal(s.radarReview_(rows[0], {max_posting_age_days:7}, Date.parse('2026-11-19')).alert, false);
});

test('a new recent remote NL lead uses the radar alert and is not emailed again', () => {
  const m = mockRun('apps_script_15m_fastlane_and_on_demand_deep', {
    first_published: new Date().toISOString(), location: {name:'Remote - Netherlands'}
  });
  m.props.set('VACATURE_RADAR_ALERT_EMAIL', 'radar@example.com');
  const first = m.s.runVacatureRadar();
  assert.equal(first.alertCandidates, 1);
  assert.equal(m.mails.length, 1);
  assert.equal(m.mails[0].to, 'radar@example.com');
  assert.match(m.mails[0].body, /NIET geverifieerd/);
  m.props.set('RADAR_SOURCE_SUCCESS_greenhouse_acme', '0');
  assert.equal(m.s.runVacatureRadar().alertCandidates, 0);
  assert.equal(m.mails.length, 1);
});

test('Servebolt RSS is pinned to its official employer source', () => {
  const s = load();
  const spec = {source_id:'teamtailor', source_type:'ats', adapter:'teamtailor', account:'servebolt',
    employer:'Servebolt', endpoint:'https://careers.servebolt.com/jobs.rss',
    options:{registry_source_id:'company-servebolt'}};
  assert.equal(s.radarSpecUrl_(spec), spec.endpoint);
  assert.equal(s.radarSpecUrl_({...spec, endpoint:'https://elsewhere.example/jobs.rss'}), '');
  assert.equal(s.radarSpecUrl_({...spec, options:{registry_source_id:'company-other'}}), '');
  assert.equal(s.radarSpecUrl_({...spec, employer:'Other'}), '');
  assert.equal(s.radarSpecUrl_({...spec, employer:''}), '');
  assert.throws(() => s.radarCandidates_(spec, '<!DOCTYPE rss><rss/>'), /declaration/);
});

test('Servebolt RSS keeps the official job ID and never guesses a remote country', () => {
  const item = fields => ({getChild(name) {
    return Object.hasOwn(fields, name) ? {getText() {return fields[name];}} : null;
  }});
  const rows = [
    item({title:'WordPress Developer', link:'https://careers.servebolt.com/jobs/123-wordpress-developer',
          remoteStatus:'fully', pubDate:'Wed, 18 Nov 2026 16:02:43 +0100'}),
    item({title:'WordPress Developer', link:'https://careers.servebolt.com/jobs/124-wordpress-developer',
          remoteStatus:'hybrid'}),
    item({title:'WordPress Developer', link:'https://careers.servebolt.com/jobs/125-wordpress-developer',
          remoteStatus:'onsite'}),
    item({title:'WordPress Developer', link:'https://careers.servebolt.com/jobs/126-wordpress-developer',
          remoteStatus:'on-site'}),
    item({title:'WordPress Developer', link:'https://careers.servebolt.com/jobs/127-wordpress-developer',
          remoteStatus:'on site'}),
    item({title:'WordPress Developer', link:'https://elsewhere.example/jobs/128-wordpress-developer'}),
  ];
  const s = load({XmlService:{parse() {return {getRootElement() {
    return {getChild(name) {return name === 'channel' ? {getChildren() {return rows;}} : null;}};
  }};}}});
  const spec = {source_id:'teamtailor', source_type:'ats', adapter:'teamtailor', account:'servebolt',
    employer:'Servebolt'};
  const result = s.radarCandidates_(spec, '<rss/>');
  assert.equal(result.length, 1);
  assert.equal(result[0].jobId, 'servebolt:123');
  assert.equal(result[0].location, 'Remote');
  assert.equal(s.radarReview_(result[0], {max_posting_age_days:7}, Date.parse('2026-11-19')).alert, false);
});

test('shared generic careers listings keep separate employer roles while blocking duplicates', () => {
  const s = load();
  const cases = [
    ['https://example.org/careers', true],
    ['https://example.org/jobs/', true],
    ['https://example.org/about/careers', true],
    ['https://example.org/jobs/wordpress-developer', false],
    ['https://example.org/careers/support-engineer', false]
  ];
  for (const [url, expected] of cases) assert.equal(s.radarSharedCareersUrl_(url), expected);
  assert.notEqual(s.radarIdentity_('Themeco', 'Frontend Developer'),
                  s.radarIdentity_('Themeco', 'Technical Support Advisor'));
  assert.equal(s.radarIdentity_(' THEMeco ', ' Frontend DEVELOPER '),
               s.radarIdentity_('Themeco', 'Frontend Developer'));
  function sheet(rows) {return {getName(){return 'mock';},getDataRange(){return {getValues(){return rows;}};}};}
  const register = {getSheetByName(name) {
    if (name === 'Vacatures') return sheet([
      ['employer','title','canonical_url','official_url'],
      ['Themeco','Frontend Developer','https://themeco.com/careers','https://themeco.com/careers'],
      ['MemberPress','Customer Success Agent','https://memberpress.com/careers/support-engineer','https://memberpress.com/careers/support-engineer']
    ]);
    if (name === 'Applications') return sheet([['application_url'],['https://themeco.com/careers']]);
    if (name === 'JobSnapshots') return sheet([['canonical_url']]);
    throw new Error(name);
  }};
  const radar = {getSheetByName(name) {
    if (name === 'Nieuwe vacatures') return sheet([['officiele_url']]);
    if (name === 'Bronvondsten') return sheet([['employer','title'],['Themeco','Frontend Developer']]);
    throw new Error(name);
  }};
  const urls = s.radarKnownUrls_(register, radar);
  assert.equal(Boolean(urls['https://themeco.com/careers']), false);
  assert.equal(Boolean(urls['https://memberpress.com/careers/support-engineer']), true);
  const spec = {adapter:'generic',source_id:'themeco'};
  const career = 'https://themeco.com/careers?page=2';
  const a = s.radarObservationKey_(spec,{sourceId:'themeco',jobId:career,url:career,employer:'Themeco',title:'Frontend Developer'});
  const b = s.radarObservationKey_(spec,{sourceId:'themeco',jobId:career,url:career,employer:'Themeco',title:'Technical Support Advisor'});
  assert.notEqual(a,b);
  assert.equal(a,s.radarObservationKey_(spec,{sourceId:'themeco',jobId:career,url:career,employer:' THEMeco ',title:'frontend developer'}));
  assert.notEqual(
    s.radarObservationKey_({adapter:'lever'}, {sourceId:'lever',jobId:'1234',url:'https://jobs.lever.co/themeco',employer:'Themeco',title:'Web Developer'}),
    s.radarObservationKey_({adapter:'lever'}, {sourceId:'lever',jobId:'9876',url:'https://jobs.lever.co/themeco',employer:'Themeco',title:'Web Developer'})
  );
  assert.equal(s.radarSharedCareersUrl_('https://jobs.lever.co/themeco'),true);
  assert.equal(s.radarSharedCareersUrl_('https://boards.greenhouse.io/themeco'),true);
  assert.equal(s.radarSharedCareersUrl_('https://jobs.lever.co/themeco/1234'),false);
  assert.equal(s.radarSharedCareersUrl_('https://example.org/vacatures/page/10'),true);
  assert.equal(s.radarSharedCareersUrl_('https://jobs.example.org/jobs/123'),false);
  assert.equal(s.radarSharedCareersUrl_('https://jobs.example.org/jobs/page/3'),true);
});


test('global discovery retains NL-only execution and rejects management/W2-only leads', () => {
  const s = load();
  assert.equal(s.radarRelevant_('Senior WordPress Developer','',['wordpress_ecosystem','web_design_development']), true);
  assert.equal(s.radarRelevant_('Engineering Manager - APAC','Build websites',['wordpress_ecosystem','web_design_development']), false);
  assert.equal(s.radarRelevant_('WordPress Technical Lead','Build themes',['wordpress_ecosystem']), false);
  const now=Date.parse('2026-11-20T12:00:00Z'), base={publishedHint:'2026-11-19T12:00:00Z',description:'100% remote role',location:'Remote'};
  const us = s.radarReview_({...base,description:'W2 only. Must be based in the United States.'},{max_posting_age_days:'7'},now);
  assert.equal(us.status,'geography_restricted_review');
  assert.equal(us.alert,false);
  const europe = s.radarReview_({...base,location:'Remote Europe'}, {max_posting_age_days:'7'},now);
  assert.equal(europe.status,'needs_official_review');
  const asia = s.radarReview_({...base,location:'Remote Japan'}, {max_posting_age_days:'7'},now);
  assert.equal(asia.alert,false);
});


test('two role IDs on one generic careers URL are stored separately and deduped on replay', () => {
  const listing='https://jobs.lever.co/acme?page=2';
  const m=mockRun('apps_script_15m_fastlane_and_on_demand_deep',[
    {id:711,title:'WordPress Developer',absolute_url:listing},
    {id:712,title:'WooCommerce Developer',absolute_url:listing}
  ]);
  const first=m.s.runVacatureRadar({triggerUid:'test'});
  assert.equal(first.newLeads,2);
  const items=m.radar.Bronvondsten.getDataRange().getValues().slice(1);
  assert.equal(items.length,2);
  assert.notEqual(items[0][0],items[1][0]);
  for(const k of [...m.props.keys()]) {
    if(k.startsWith('RADAR_SOURCE_SUCCESS_')) m.props.delete(k);
  }
  const second=m.s.runVacatureRadar({triggerUid:'test'});
  assert.equal(second.newLeads,0);
  assert.equal(m.radar.Bronvondsten.getLastRow(),3);
});


test('one-time Workable migration clears only stale old-URL cooldown and preserves future backoff', () => {
  const s = load();
  const values = new Map([
    ['RADAR_SOURCE_FAILURE_AT_workable_awesomemotive','1000'],
    ['RADAR_SOURCE_FAILURE_COUNT_workable_awesomemotive','4'],
    ['RADAR_SOURCE_RETRY_AT_workable_awesomemotive','9999999999999'],
    ['RADAR_SOURCE_FAILURE_AT_workable_humanmade','1000'],
    ['RADAR_SOURCE_FAILURE_COUNT_workable_humanmade','4'],
    ['RADAR_SOURCE_RETRY_AT_workable_humanmade','9999999999999'],
    ['RADAR_SOURCE_FAILURE_COUNT_greenhouse_acme','5']
  ]);
  const props={getProperty(k){return values.get(k)||null;},setProperty(k,v){values.set(k,String(v));},deleteProperty(k){values.delete(k);}};
  const specs=[{adapter:'workable',source_id:'workable',account:'awesomemotive'},
               {adapter:'workable',source_id:'workable',account:'humanmade'},
               {adapter:'greenhouse',source_id:'greenhouse',account:'acme'}];
  assert.equal(s.radarMigrateWorkableDirectEndpoint_(specs,props),true);
  assert.equal(values.has('RADAR_SOURCE_RETRY_AT_workable_awesomemotive'),false);
  assert.equal(values.has('RADAR_SOURCE_RETRY_AT_workable_humanmade'),false);
  assert.equal(values.get('RADAR_SOURCE_FAILURE_COUNT_greenhouse_acme'),'5');
  values.set('RADAR_SOURCE_FAILURE_COUNT_workable_humanmade','1');
  assert.equal(s.radarMigrateWorkableDirectEndpoint_(specs,props),false);
  assert.equal(values.get('RADAR_SOURCE_FAILURE_COUNT_workable_humanmade'),'1');
});


test('delegated ATS sources are neither failed nor claimed as GitHub-checked', () => {
  const s=load();
  const now=Date.parse('2026-11-21T14:00:00Z');
  const active=[
    {id:'wordpress-jobs',type:'job_board',url:'https://jobs.wordpress.net/'},
    {id:'company-demo',type:'employer_direct',url:'https://demo.example/jobs/'}
  ];
  const report={
    schema_version:1, generated_at:new Date(now).toISOString(), source_count:2,
    sources:[
      {source_id:'wordpress-jobs',url:active[0].url,status:'delegated_fastlane',
       checked_at:'',browser:'not_attempted',candidate_count:0,coverage:'apps_script_ats_rss_delegated_not_checked'},
      {source_id:'company-demo',url:active[1].url,status:'http_200',
       checked_at:new Date(now).toISOString(),browser:'rendered',candidate_count:0,coverage:'rendered_public_page_only'}
    ], observations:[],google:[]
  };
  const parsed=s.radarWorkerParse_(JSON.stringify(report),active,now);
  assert.equal(parsed.registered,2);
  assert.equal(parsed.attempted,1);
  assert.equal(parsed.delegated,1);
  assert.equal(parsed.pending,0);
  assert.equal(parsed.errors,0);
  assert.equal(parsed.browserCount,1);
  report.sources[0].checked_at=new Date(now).toISOString();
  assert.throws(()=>s.radarWorkerParse_(JSON.stringify(report),active,now),/Delegated source/);
});


test('automated verification permits only exact official HTTPS roles, never aggregators or private URLs', () => {
  const s=load();
  const active=[
    {id:'company-test',type:'employer_direct',url:'https://jobs.example.org/careers'},
    {id:'greenhouse',type:'ats',url:'https://boards.greenhouse.io/'},
    {id:'google-jobs',type:'discovery',url:'https://www.google.com/search'}
  ];
  assert.equal(s.radarVerificationAllowed_('https://job-boards.greenhouse.io/acme/jobs/123','greenhouse',active),true);
  assert.equal(s.radarVerificationAllowed_('https://job-boards.greenhouse.io/acme/jobs/123','google-jobs',active),false);
  assert.equal(s.radarVerificationAllowed_('https://job-boards.greenhouse.io/acme/jobs/123','greenhouse',[]),false);
  assert.equal(s.radarVerificationAllowed_('https://jobs.example.org/jobs/123','company-test',active),true);
  assert.equal(s.radarVerificationAllowed_('https://jobs.example.org/jobs/123','google-jobs',active),false);
  assert.equal(s.radarVerificationAllowed_('https://jobs.example.org/careers','company-test',active),false);
  assert.equal(s.radarVerificationAllowed_('https://www.linkedin.com/jobs/view/123','google-jobs',active),false);
  assert.equal(s.radarVerificationAllowed_('https://127.0.0.1/jobs/123','greenhouse',active),false);
  assert.equal(s.radarVerificationAllowed_('http://job-boards.greenhouse.io/acme/jobs/123','greenhouse',active),false);
});

test('only registered official ATS tenants are allowed for evidence-only page checks', () => {
  const s=load();
  assert.equal(s.radarVerificationHost_('https://freshteam.com/'),'freshteam.com');
  assert.equal(s.radarVerificationHost_('https://career2.successfactors.eu/'),'career2.successfactors.eu');
  assert.equal(s.radarVerificationHost_('https://127.0.0.1/'),'');
  const active=[
    {id:'freshteam-ats',type:'ats',url:'https://freshteam.com/'},
    {id:'workday',type:'ats',url:'https://www.myworkdayjobs.com/'},
    {id:'softgarden-ats',type:'ats',url:'https://career.softgarden.de/'},
    {id:'successfactors-ats',type:'ats',url:'https://career2.successfactors.eu/'}
  ];
  const examples=[
    ['freshteam-ats','https://jensdev.freshteam.com/jobs/wp-123'],
    ['workday','https://acme.wd5.myworkdayjobs.com/en-US/careers/job/123'],
    ['softgarden-ats','https://acme.career.softgarden.de/jobs/123'],
    ['successfactors-ats','https://career5.successfactors.eu/jobs/123']
  ];
  for(const [sourceId,url] of examples) {
    assert.equal(s.radarVerificationAllowed_(url,sourceId,active),true);
    assert.equal(s.radarVerificationAllowed_(url,'google-jobs',active),false);
    assert.equal(s.radarVerificationAllowed_(url,sourceId,[]),false);
    assert.equal(s.radarVerificationAllowed_(url,sourceId,
      active.map(x=>({...x,type:'job_board'}))),false);
    assert.equal(s.radarVerificationAllowed_(url,sourceId,
      active.map(x=>({...x,url:'https://untrusted.example.com/careers'}))),false);
    assert.equal(s.radarVerificationAllowed_(url.replace('https://','http://'),
      sourceId,active),false);
    assert.equal(s.radarVerificationAllowed_(
      url.replace(/^https:\/\/([^/]+)/,'https://$1.evil.example'),sourceId,active),false);
  }
  assert.equal(s.radarVerificationAllowed_(
    'https://jensdev.freshteam.com.evil.example/jobs/123','freshteam-ats',active),false);
  assert.equal(s.radarVerificationAllowed_(
    'https://freshteam.com/jobs/123','freshteam-ats',active),false);
  assert.equal(s.radarVerificationAllowed_(
    'https://127.0.0.1/jobs/123','freshteam-ats',active),false);
});

test('four hard-proof categories remain conservative for all 115 candidates', () => {
  const s=load(),now=Date.parse('2026-11-22T00:00:00Z');
  const sources=[
    {id:'greenhouse',type:'ats',url:'https://boards.greenhouse.io/'},
    {id:'google-jobs',type:'discovery',url:'https://www.google.com/search'}
  ];
  const evidence=[
    {id:'ev-wp',claim:'Build WordPress and WooCommerce websites'},
    {id:'ev-front',claim:'Front-end HTML CSS JavaScript development'},
    {id:'ev-marketing',claim:'Marketing experience'}
  ];
  const rows=Array.from({length:115},(_,i)=>{
    const r=Array(17).fill('');
    r[0]='candidate-'+i;
    r[3]=i===114?'retired-source':i===113?'google-jobs':'greenhouse';
    r[6]='WordPress Developer';
    r[7]=i===113?'https://www.jobleads.com/remote/wordpress-developer':
      'https://job-boards.greenhouse.io/acme/jobs/'+i;
    r[10]=i===10?'geography_restricted_review':
      i===11?'historical_review':i===12?'excluded_unrelated_role':'date_unknown_review';
    if(i===0) r[13]=new Date(now-3600000).toISOString();
    r[14]=i===0?'AUTO_EVIDENCE_READY_REVIEW':
      i===1?'AUTO_NL_PERMISSION_REVIEW':
      i===13?'Buiten NL':i===14?'Onvoldoende functiematch':'';
    return r;
  });
  const old=JSON.stringify(rows),out=s.radarFourGateRows_(
    rows,sources,evidence,'wordpress_ecosystem,web_design_development',now);
  assert.equal(out.length,115);
  assert.equal(JSON.stringify(rows),old,'read-only triage may not touch original rows');
  assert.ok(out.every(r=>r.length===12));
  assert.ok(out.every(r=>!/VERIFIED|GOEDGEKEURD/i.test(r[8])));
  assert.deepEqual(out[0].slice(4,9),[
    'OFFICIELE_PAGINA_VOORBEWIJS',
    'DATEPOSTED_VOORBEWIJS_NIET_ORIGINEEL',
    'NL_WERKLOCATIE_VOORBEWIJS',
    'PROFIEL_VOORBEWIJS_TAKEN_NOG_CHECKEN',
    'TWIJFELGEVAL_NOG_GEEN_VOLLEDIG_BEWIJS']);
  assert.equal(out[0][9],'ev-wp');
  assert.equal(out[1][6],'REMOTE_NL_NIET_BEWEZEN');
  assert.equal(out[10][6],'NL_GEBLOKKEERD');
  assert.equal(out[11][5],'OUD_OF_HISTORISCH_SIGNAAL');
  assert.equal(out[12][7],'FUNCTIE_NIET_PASSEND');
  assert.equal(out[13][6],'NL_GEBLOKKEERD');
  assert.equal(out[14][7],'FUNCTIE_NIET_PASSEND');
  assert.equal(out[113][4],'OFFICIELE_LINK_ONBEWEZEN');
  assert.equal(out[114][8],'UITGESLOTEN_OF_HISTORISCH');
  assert.ok(out.every(r=>/^(?:TWIJFELGEVAL_|UITGESLOTEN_)/.test(r[8])));
});

test('candidate evidence is read only from active real source claims', () => {
  const s=load();
  const header=['evidence_id','category','claim','source_type','source_ref',
    'source_locator','language','confidence','verified_at','active','notes'];
  const rows=[
    ['ev-active','','WordPress Elementor WooCommerce','','','','','high','','TRUE'],
    ['ev-old','','Unproven React experience','','','','','high','','FALSE'],
    ['ev-low','','Unknown Vue experience','','','','','low','','TRUE']
  ];
  const sheet={getName(){return 'CandidateEvidence';},
    getDataRange(){return {getValues(){return [header,...rows];}}}};
  const register={getSheetByName(name){
    assert.equal(name,'CandidateEvidence');return sheet;}};
  const result=s.radarActiveProfileEvidence_(register);
  assert.deepEqual(JSON.parse(JSON.stringify(result)),[{id:'ev-active',claim:'WordPress Elementor WooCommerce'}]);
});

test('official vacancy redirects consume a strict budget and never cross hosts', () => {
  const calls=[],url='https://jobs.wordpress.net/job/wp-developer';
  const s=load({UrlFetchApp:{fetch(target,opts){
    calls.push({target,opts});
    if(target===url) return {getResponseCode(){return 301;},
      getAllHeaders(){return {Location:'/job/wp-developer-new'};}};
    return {getResponseCode(){return 200;},getAllHeaders(){
      return {'Content-Type':'text/html'};},getContentText(){
      return '<html>verified response body, not verified job</html>';}};
  }}});
  const result=s.radarVerificationFetch_(url,2);
  assert.equal(result.fetches,2);
  assert.equal(result.finalUrl,'https://jobs.wordpress.net/job/wp-developer-new');
  assert.equal(calls.length,2);
  assert.ok(calls.every(c=>c.opts.followRedirects===false));
  const notEnough=s.radarVerificationFetch_(url,1);
  assert.equal(notEnough.status,'AUTO_REDIRECT_REVIEW');
  assert.equal(notEnough.fetches,1);
  const cross=[],bad=load({UrlFetchApp:{fetch(target,opts){
    cross.push(target);return {getResponseCode(){return 302;},
      getAllHeaders(){return {Location:'https://evil.example/jobs/123'};}};
  }}});
  const rejected=bad.radarVerificationFetch_(url,2);
  assert.equal(rejected.status,'AUTO_REDIRECT_REVIEW');
  assert.deepEqual(cross,[url]);
  assert.equal(bad.radarVerificationFetch_('http://jobs.wordpress.net/job/abc',2).fetches,0);
});

test('existing 30-minute cloud runner includes private four-gate audit and preserves errors', () => {
  const start=code.indexOf('function runVacatureRadar(event) {'),
    end=code.indexOf('function verifyVacatureRadarOnDemand()',start);
  const runner=code.slice(start,end);
  assert.match(runner,/fourGateAudit = radarFourGateAudit_\(register,radar,config,Date\.now\(\)\)/);
  assert.match(runner,/fourGateAudit\s*=\s*\{status:'error_preserved_data'\}/);
  assert.ok(runner.indexOf('radarVerifyExistingCandidates_(') <
    runner.indexOf('radarFourGateAudit_('));
  assert.ok(runner.indexOf('radarFourGateAudit_(') <
    runner.indexOf('radarUpdateDashboard_('));
});

test('official ATS evidence always requires an active matching approved source', () => {
  const s=load();
  const roots=[
    ['greenhouse','https://boards.greenhouse.io/','https://job-boards.greenhouse.io/acme/jobs/123'],
    ['lever','https://jobs.lever.co/','https://jobs.lever.co/acme/123'],
    ['ashby','https://jobs.ashbyhq.com/','https://jobs.ashbyhq.com/acme/123'],
    ['workable','https://apply.workable.com/','https://apply.workable.com/acme/j/123'],
    ['personio','https://www.personio.com/','https://careers.personio.de/acme/job/123'],
    ['wordpress-jobs','https://jobs.wordpress.net/','https://jobs.wordpress.net/job/wp-developer']
  ];
  for(const [id,root,url] of roots) {
    const active=[{id,type:id==='wordpress-jobs'?'job_board':'ats',url:root}];
    assert.equal(s.radarVerificationAllowed_(url,id,active),true,id);
    assert.equal(s.radarVerificationAllowed_(url,id,[]),false,'unregistered '+id);
    assert.equal(s.radarVerificationAllowed_(url,'google-jobs',active),false,'aggregator '+id);
    assert.equal(s.radarVerificationAllowed_(url,id,active.map(x=>({...x,url:'https://evil.example/jobs'}))),false,'wrong origin '+id);
    assert.equal(s.radarVerificationAllowed_(url,id,active.map(x=>({...x,type:'discovery'}))),false,'wrong source type '+id);
  }
});

test('official source redirect stays same-host HTTPS, counted and never follows untrusted targets', () => {
  const old='https://jobs.wordpress.net/job/wpmu-support';
  const final='https://jobs.wordpress.net/job/wpmu-support-specialist';
  const visited=[];
  const s=load({UrlFetchApp:{fetch(url,options){
    visited.push({url,options});
    return url===old ?
      {getResponseCode(){return 301;},getAllHeaders(){return {Location:'/job/wpmu-support-specialist'};}} :
      {getResponseCode(){return 200;},getAllHeaders(){return {'Content-Type':'text/html'};},
        getContentText(){return '<html>official</html>';}}
  }}});
  const ok=s.radarVerificationFetch_(old,2);
  assert.equal(ok.fetches,2);
  assert.equal(ok.finalUrl,final);
  assert.match(ok.html,/official/);
  assert.deepEqual(visited.map(x=>x.url),[old,final]);
  assert.ok(visited.every(x=>x.options.followRedirects===false));
  visited.length=0;
  const budget=s.radarVerificationFetch_(old,1);
  assert.equal(budget.status,'AUTO_REDIRECT_REVIEW');
  assert.equal(budget.fetches,1);
  assert.equal(visited.length,1);
  for(const location of [
    'https://another.example/job/123','http://jobs.wordpress.net/job/a',
    'https://127.0.0.1/job/a','https://jobs.wordpress.net/careers',
    old]) {
    const guarded=load({UrlFetchApp:{fetch(){return {
      getResponseCode(){return 302;},getAllHeaders(){return {Location:location};}
    };}}});
    const result=guarded.radarVerificationFetch_(old,2);
    assert.equal(result.status,'AUTO_REDIRECT_REVIEW',location);
    assert.equal(result.fetches,1);
  }
});

test('every candidate receives four non-promoting evidence gates and private profile check', () => {
  const s=load(), at='2026-11-22T01:00:00Z';
  const sources=[{id:'greenhouse',type:'ats',url:'https://boards.greenhouse.io/'},
    {id:'google-jobs',type:'discovery',url:'https://www.google.com/search'}];
  const rows=Array.from({length:115},(_,i)=>{
    const row=new Array(17).fill('');
    row[0]='key-'+i;row[3]=i===114?'retired':i===113?'google-jobs':'greenhouse';
    row[6]='WordPress Developer '+i;
    row[7]=i===113?'https://www.jobleads.com/nl/job/role':
      'https://job-boards.greenhouse.io/acme/jobs/'+i;
    row[10]=i===0?'geography_restricted_review':
      i===1?'historical_review':i===2?'excluded_unrelated_role':'date_unknown_review';
    if(i===3)row[14]='AUTO_EVIDENCE_READY_REVIEW';
    if(i===4)row[14]='AUTO_SOURCE_BLOCKED_REVIEW';
    return row;
  });
  const original=JSON.stringify(rows);
  const result=s.radarFourGateRows_(rows,sources,
    ['Hands-on WordPress WooCommerce Elementor web development',
      'Front-end JavaScript HTML CSS responsive UX design'],
    {target_role_families:'wordpress_ecosystem,web_design_development'},at);
  assert.equal(result.length,115);
  assert.equal(JSON.stringify(rows),original,'no overwrite of manual sources or evidence');
  assert.ok(result.every(row=>row.length===13));
  assert.ok(result.every(row=>!row[8].includes('GOEDGEKEURD')&&!row[8].includes('VERIFIED')));
  assert.equal(result[0][6],'NL_UITGESLOTEN');
  assert.equal(result[0][8],'UITGESLOTEN_OF_HISTORISCH');
  assert.equal(result[1][5],'HISTORISCH_OF_TE_OUD');
  assert.equal(result[2][7],'NIET_PASSENDE_FUNCTIE');
  assert.equal(result[3][4],'OFFICIELE_PAGINA_VOORBEWIJS');
  assert.equal(result[3][5],'DATE_POSTED_VOORLOPIG');
  assert.equal(result[3][6],'NL_OP_PAGINA_VOORLOPIG');
  assert.equal(result[3][7],'WEBTAKEN_EN_CV_VOORBEWIJS');
  assert.equal(result[3][8],'ONZEKER_BEWIJS_NODIG');
  assert.equal(result[4][4],'BRON_OPVRAAG_ONZEKER');
  assert.equal(result[113][4],'OFFICIELE_LINK_ONTBREEKT');
  assert.equal(result[114][8],'HISTORISCH_BRON_NIET_ACTIEF');
  assert.equal(s.radarFourGateRows_(rows,sources,[],
    {target_role_families:'wordpress_ecosystem'},at)[3][7],
    'GEEN_VOLLEDIG_BEWEZEN_FUNCTIEMATCH');
});

test('four-gate runner consumes live CandidateEvidence but never approves or sends', () => {
  const s=load(),events=[];
  const headers=[...s.RADAR_LEAD_COLUMNS,
    'Hercontrole (UTC)','Uitkomst hercontrole','Bewijs en resterende onzekerheid','Gecontroleerde URL'];
  const row=['k','','','greenhouse','1','Acme','WordPress Developer',
    'https://job-boards.greenhouse.io/acme/jobs/123','','Remote',
    'date_unknown_review','ats','','','AUTO_EVIDENCE_READY_REVIEW','',''];
  const sourceSheet=dataSheet('Bronvondsten',[headers,row]);
  const cv=dataSheet('CandidateEvidence',[
    ['evidence_id','category','claim','source_type','source_ref','source_locator',
     'language','confidence','verified_at','active','notes'],
    ['evidence1','development','WordPress website development','','','','',
     'high','2026-11-18T00:00:00Z',true,''],
    ['evidence2','development','Unverified React only','','','','',
     'low','2026-11-18T00:00:00Z',true,'']
  ]);
  const register={getSheetByName(name){
    if(name==='CandidateEvidence')return cv;
    throw Error('wrong register tab '+name);
  }};
  const radar={getSheetByName(name){
    if(name==='Bronvondsten')return sourceSheet;
    throw Error('wrong radar tab '+name);
  }};
  s.radarPublicSources_=()=>[{id:'greenhouse',type:'ats',url:'https://boards.greenhouse.io/'}];
  s.radarWriteAuditSnapshot_=(dest,name,header,rows)=>events.push({name,header,rows});
  const result=s.radarFourGateAudit_(register,radar,
    {target_role_families:'wordpress_ecosystem'},Date.parse('2026-11-22T01:00:00Z'));
  assert.equal(result.candidates,1);
  assert.equal(result.approved,0);
  assert.equal(result.activeCvEvidenceCount,1);
  assert.equal(events.length,1);
  assert.equal(events[0].name,'Verificatie 4 eisen');
  assert.equal(events[0].rows[0][8],'ONZEKER_BEWIJS_NODIG');
  const runner=code.slice(code.indexOf('function runVacatureRadar(event) {'),
    code.indexOf('function verifyVacatureRadarOnDemand()'));
  assert.match(runner,/radarFourGateAudit_\(register,radar,config,Date\.now\(\)\)/);
  assert.match(runner,/fourGateAudit = \{status:'error_preserved_data',approved:0\}/);
});

test('automated verification distinguishes strong official evidence from missing original date or NL permission', () => {
  const s=load(), at=Date.parse('2026-11-21T12:00:00Z');
  const url='https://job-boards.greenhouse.io/acme/jobs/123';
  const row=['id','','','greenhouse','123','Acme','WordPress Developer',url,
    '','Remote - Netherlands','date_unknown_review','ats','','','','',''];
  const config={max_posting_age_days:'7',target_role_families:'wordpress_ecosystem,web_design_development'};
  function check(delta={}) {
    const item={'@context':'https://schema.org','@type':'JobPosting',
      title:'WordPress Developer',url,datePosted:'2026-11-20T00:00:00Z',
      jobLocationType:'TELECOMMUTE',applicantLocationRequirements:{name:'Netherlands'},
      hiringOrganization:{name:'Acme'},description:'Build and maintain WordPress and WooCommerce websites',
      ...delta};
    return s.radarVerificationEvidence_(row,
      '<script type="application/ld+json">'+JSON.stringify(item)+'</script>',at,config);
  }
  assert.equal(check().status,'AUTO_EVIDENCE_READY_REVIEW');
  assert.equal(check({datePosted:''}).status,'AUTO_DATE_UNKNOWN_REVIEW');
  assert.equal(check({datePosted:'2026-10-01T00:00:00Z'}).status,'AUTO_OLDER_DATE_REVIEW');
  assert.equal(check({datePosted:'2026-11-28T00:00:00Z'}).status,'AUTO_DATE_CONFLICT_REVIEW');
  assert.equal(check({applicantLocationRequirements:{name:'Europe'}}).status,'AUTO_NL_PERMISSION_REVIEW');
  assert.equal(check({title:'Unrelated Backend Engineer'}).status,'AUTO_ROLE_CONFLICT_REVIEW');
  assert.equal(check({description:'Develop Python billing APIs'}).status,'AUTO_DUTIES_REVIEW');
  assert.equal(check({url:'https://job-boards.greenhouse.io/acme/jobs/other'}).status,'AUTO_OFFICIAL_PAGE_REVIEW');
  assert.equal(s.radarVerificationEvidence_(row,'<html>Plain listing only</html>',at,config).status,
    'AUTO_OFFICIAL_PAGE_REVIEW');
});

test('rotating automatic review keeps manual N:Q notes and K status, skips aggregators, dedupes recent checks', () => {
  const headers=[...load().RADAR_LEAD_COLUMNS,
    'Hercontrole (UTC)','Uitkomst hercontrole','Bewijs en resterende onzekerheid','Gecontroleerde URL'];
  const url='https://job-boards.greenhouse.io/acme/jobs/123';
  const html='<script type="application/ld+json">'+JSON.stringify({
    '@context':'https://schema.org','@type':'JobPosting',title:'WordPress Developer',
    url,datePosted:new Date(Date.now()-3600000).toISOString(),
    jobLocationType:'TELECOMMUTE',applicantLocationRequirements:{name:'Netherlands'},
    hiringOrganization:{name:'Acme'},description:'Build WordPress websites with Elementor'
  })+'</script>';
  const rows=[
    headers,
    ['m1','','','greenhouse','1','Acme','WordPress Developer',url,
      '','Remote - Netherlands','date_unknown_review','ats','',
      '2026-11-21T12:00:00Z','','Handmatige notitie - niet wijzigen',url],
    ['a1','','','google-jobs','2','Board','Remote WordPress Developer',
      'https://www.linkedin.com/jobs/view/99','','Remote',
      'date_unknown_review','discovery','','','','',''],
    ['o1','','','greenhouse','3','Acme','WordPress Developer',url,
      '','Remote - Netherlands','date_unknown_review','ats','','','','','']
  ];
  const leads=dataSheet('Bronvondsten',rows);
  const bronnen=dataSheet('Bronnen',[
    ['source_id','source_name','source_type','base_url','status'],
    ['greenhouse','Greenhouse','ats','https://boards.greenhouse.io/','active'],
    ['google-jobs','Google','discovery','https://www.google.com/search','active']]);
  const register={getSheetByName(name) {assert.equal(name,'Bronnen');return bronnen;}};
  const radar={getSheetByName(name){assert.equal(name,'Bronvondsten');return leads;}};
  const requests=[],propsData=new Map();
  const props={getProperty(k){return propsData.get(k)||null;},setProperty(k,v){propsData.set(k,String(v));}};
  const s=load({UrlFetchApp:{fetch(target,options) {
    requests.push({target,options});
    return {getResponseCode(){return 200;},getContentText(){return html;},
      getAllHeaders(){return {'Content-Type':'text/html'};}};
  }}});
  const cfg={max_posting_age_days:'7',target_role_families:'wordpress_ecosystem'};
  const first=s.radarVerifyExistingCandidates_(register,radar,cfg,Date.now(),props);
  assert.equal(first.status,'checked_pending_manual_evidence');
  assert.equal(first.manualPreserved,1);
  assert.equal(first.updated,2);
  assert.equal(first.requests,1);
  assert.equal(first.evidenceReady,1);
  assert.equal(requests.length,1);
  assert.equal(requests[0].target,url);
  assert.equal(requests[0].options.followRedirects,false);
  assert.equal(rows[1][15],'Handmatige notitie - niet wijzigen');
  assert.equal(rows[2][14],'AUTO_AGGREGATOR_OR_LISTING_REVIEW');
  assert.equal(rows[3][14],'AUTO_EVIDENCE_READY_REVIEW');
  assert.equal(rows[3][10],'date_unknown_review');
  const replay=s.radarVerifyExistingCandidates_(register,radar,cfg,Date.now(),props);
  assert.equal(replay.requests,0);
  assert.equal(replay.updated,0);
  assert.equal(requests.length,1);
});

test('automatic review scans past manual and excluded rows before applying the 15-candidate quota', () => {
  const s=load();
  const headers=[...s.RADAR_LEAD_COLUMNS,
    'Hercontrole (UTC)','Uitkomst hercontrole','Bewijs en resterende onzekerheid','Gecontroleerde URL'];
  const rows=[headers];
  for(let n=0;n<21;n++) {
    rows.push(['manual'+n,'','','greenhouse','m'+n,'Acme','WordPress Developer',
      'https://job-boards.greenhouse.io/acme/jobs/'+(100+n),
      '','Remote - Netherlands','date_unknown_review','ats','',
      '2026-11-20T12:00:00Z','Handmatig beoordeeld',
      'Handmatige notitie bewaren','https://job-boards.greenhouse.io/acme/jobs/'+(100+n)]);
  }
  for(let n=0;n<11;n++) {
    rows.push(['historical'+n,'','','greenhouse','h'+n,'Acme','WordPress Developer',
      'https://job-boards.greenhouse.io/acme/jobs/'+(300+n),
      '2026-10-01','Remote - Netherlands','historical_review','ats','','','','','']);
  }
  const vacancyUrl='https://job-boards.greenhouse.io/acme/jobs/999';
  rows.push(['candidate','','','greenhouse','999','Acme','WordPress Developer',vacancyUrl,
    '','Remote - Netherlands','date_unknown_review','ats','','','','','']);
  const sheet=dataSheet('Bronvondsten',rows);
  const sources=dataSheet('Bronnen',[
    ['source_id','source_name','source_type','base_url','status'],
    ['greenhouse','Greenhouse','ats','https://boards.greenhouse.io/','active']]);
  const register={getSheetByName(name){assert.equal(name,'Bronnen');return sources;}};
  const radar={getSheetByName(name){assert.equal(name,'Bronvondsten');return sheet;}};
  const propsData=new Map();
  const props={getProperty(k){return propsData.get(k)||'';},
    setProperty(k,v){propsData.set(k,String(v));}};
  const requests=[];
  const context=load({UrlFetchApp:{fetch(url,options) {
    requests.push(url);
    const html='<script type="application/ld+json">'+JSON.stringify({
      '@context':'https://schema.org','@type':'JobPosting',title:'WordPress Developer',
      url:vacancyUrl,datePosted:new Date(Date.now()-3600000).toISOString(),
      jobLocationType:'TELECOMMUTE',
      applicantLocationRequirements:{name:'Netherlands'},
      hiringOrganization:{name:'Acme'},
      description:'Build and maintain WordPress websites with Elementor'
    })+'</script>';
    return {getResponseCode(){return 200;},getContentText(){return html;},
      getAllHeaders(){return {'Content-Type':'text/html'};}};
  }}});
  const result=context.radarVerifyExistingCandidates_(register,radar,
    {max_posting_age_days:7,target_role_families:'wordpress_ecosystem'},Date.now(),props);
  assert.equal(result.status,'checked_pending_manual_evidence');
  assert.equal(result.updated,1);
  assert.equal(result.considered,1);
  assert.equal(result.requests,1);
  assert.equal(result.manualPreserved,21);
  assert.deepEqual(requests,[vacancyUrl]);
  assert.equal(rows[1][14],'Handmatig beoordeeld');
  assert.equal(rows.at(-1)[14],'AUTO_EVIDENCE_READY_REVIEW');
  assert.equal(rows.at(-1)[10],'date_unknown_review');
});

test('existing candidate verification runs before slow ATS requests and public-worker intake', () => {
  const runStart = code.indexOf('function runVacatureRadar(event) {');
  const runEnd = code.indexOf('function enableVacatureRadar()', runStart);
  assert.ok(runStart >= 0 && runEnd > runStart);
  const runner = code.slice(runStart, runEnd);
  const verify = runner.indexOf('verification = radarVerifyExistingCandidates_(');
  const feed = runner.indexOf('radarFetchSource_(spec)');
  const publicWorker = runner.indexOf('radarWorkerImport_(');
  assert.ok(verify > 0, 'Expected scheduled candidate review');
  assert.ok(feed > verify, 'Feed requests must not consume the review time reserve');
  assert.ok(publicWorker > verify, 'Public worker intake must follow review');
  assert.equal((runner.match(/verification = radarVerifyExistingCandidates_\(/g)||[]).length,1);
  assert.match(runner,/verifyError[\s\S]*error_preserved_data/,
    'Review failure must not drop existing data or prevent normal intake');
});

test('on-demand candidate review uses the existing private sheets without scheduling, emailing, or source scans', () => {
  const actions=[],writes={};
  const register={};
  const dashboard={getRange(id){
    assert.equal(id,'A59:B63');
    return {setValues(rows){writes[id]=rows;}};
  }};
  const radar={getSheetByName(name){
    assert.equal(name,'Dashboard');
    return dashboard;
  }};
  const lock={tryLock(ms){actions.push('lock:'+ms);return true;},releaseLock(){actions.push('unlock');}};
  let reads=0;
  const props={getProperty(){return '';},setProperty(){throw Error('Do not change schedule');}};
  const s=load({
    LockService:{getScriptLock(){return lock;}},
    SpreadsheetApp:{openById(){return ++reads===1?register:radar;},flush(){actions.push('flush');}},
    PropertiesService:{getScriptProperties(){return props;}},
    ScriptApp:{getProjectTriggers(){throw Error('No new triggers or reads');},
      newTrigger(){throw Error('Never schedule');}},
    UrlFetchApp:{fetch(){throw Error('No source scan');}},
    MailApp:{sendEmail(){throw Error('No automatic mail');}}
  });
  s.radarConfig_=()=>({config:{allowed_work_locations:'NL',
    remote_scope:'worldwide',allowed_listing_languages:'nl,en',
    ingestion_schedule:'on_demand_chatgpt_only'}});
  s.radarVerifyExistingCandidates_=(a,b,config,started,p)=>{
    assert.equal(a,register);
    assert.equal(b,radar);
    assert.equal(p,props);
    assert.ok(started>0);
    actions.push('verified');
    return {status:'checked_pending_manual_evidence',updated:1,requests:1,evidenceReady:0,blocked:0};
  };
  const result=s.verifyVacatureRadarOnDemand();
  assert.equal(result.updated,1);
  assert.deepEqual(actions,['lock:2000','verified','flush','unlock']);
  assert.equal(reads,2);
  assert.equal(writes['A59:B63'][0][1],'op aanvraag: checked_pending_manual_evidence');
  assert.equal(writes['A59:B63'][1][1],1);
});

test('on-demand review refuses unknown country, conflicting language and concurrent scans', () => {
  const actions=[];
  const s=load({
    LockService:{getScriptLock(){return {tryLock(){return true;},releaseLock(){actions.push('unlock');}};}},
    SpreadsheetApp:{openById(){return {};},flush(){actions.push('flush');}}
  });
  s.radarConfig_=()=>({config:{allowed_work_locations:'US',
    remote_scope:'worldwide',allowed_listing_languages:'nl,en',
    ingestion_schedule:'on_demand_chatgpt_only'}});
  s.radarVerifyExistingCandidates_=()=>{throw Error('Must not review on policy drift');};
  assert.throws(()=>s.verifyVacatureRadarOnDemand(),/Remote Netherlands or language policy/);
  assert.deepEqual(actions,['unlock']);
  const busy=load({LockService:{getScriptLock(){return {tryLock(){return false;}};}}});
  assert.equal(busy.verifyVacatureRadarOnDemand().status,'busy');
});


test('HTTP redirect only follows one exact same-host HTTPS vacancy within four-fetch safety limit',()=>{
  let calls=[];
  const url='https://job-boards.greenhouse.io/acme/jobs/123';
  const redirect='https://job-boards.greenhouse.io/acme/jobs/123-new';
  function mock(target){
    calls.push(target);
    if(target===url) return {getResponseCode(){return 301;},
      getAllHeaders(){return {Location:'/acme/jobs/123-new'};}};
    if(target===redirect) return {getResponseCode(){return 200;},
      getAllHeaders(){return {'Content-Type':'text/html'};},
      getContentText(){return '<html><title>Exact role</title></html>';}};
    throw Error('Unexpected fetch: '+target);
  }
  const s=load({UrlFetchApp:{fetch:mock}});
  const out=s.radarVerificationFetch_(url,4);
  assert.equal(out.fetches,2);
  assert.equal(out.finalUrl,redirect);
  assert.match(out.html,/Exact role/);
  assert.deepEqual(calls,[url,redirect]);
  calls=[];
  const budget=s.radarVerificationFetch_(url,1);
  assert.equal(budget.status,'AUTO_REDIRECT_REVIEW');
  assert.equal(budget.fetches,1);
  assert.deepEqual(calls,[url]);
});

test('HTTP redirect refuses different hosts, plain HTTP, same-URL loops and careers root',()=>{
  const source='https://job-boards.greenhouse.io/acme/jobs/123';
  for(const bad of [
    'https://job-boards.greenhouse.io.evil.test/acme/jobs/123',
    'https://example.org/jobs/123',
    'http://job-boards.greenhouse.io/acme/jobs/123',
    source,
    '/acme'
  ]) {
    const requests=[];
    const s=load({UrlFetchApp:{fetch(url){requests.push(url);
      return {getResponseCode(){return 302;},getAllHeaders(){return {Location:bad};}};
    }}});
    const result=s.radarVerificationFetch_(source,4);
    assert.equal(result.status,'AUTO_REDIRECT_REVIEW');
    assert.equal(result.fetches,1);
    assert.deepEqual(requests,[source]);
  }
});

test('independent four-gate audit keeps all candidates pending until hard employer evidence',()=>{
  const s=load(),now=Date.parse('2026-11-22T07:00:00.000Z');
  const active=[{id:'greenhouse',type:'ats',url:'https://boards.greenhouse.io/'},
    {id:'google-jobs',type:'discovery',url:'https://www.google.com/search/'}];
  const evidence=[{id:'cv2026:wp',claim:'WordPress WooCommerce Elementor experience'}];
  const rows=Array.from({length:115},(_,i)=>{
    const r=new Array(17).fill('');
    r[0]='candidate-'+i;r[3]=i===114?'retired-source':i===113?'google-jobs':'greenhouse';
    r[6]=i===112?'Unrelated Sales Engineer':'WordPress Developer';
    r[7]=i===113?'https://www.jobleads.com/jobs/role':
      'https://job-boards.greenhouse.io/acme/jobs/'+i;
    r[10]=i===1?'historical_review':i===2?'geography_restricted_review':
      i===3?'excluded_listing_page':i===112?'role_scope_unverified_review':'date_unknown_review';
    if(i===0){r[13]=new Date(now-3600000).toISOString();
      r[14]='AUTO_EVIDENCE_READY_REVIEW';
      r[15]='Automatische voorlopige broncontrole: employer job posting signals';}
    return r;
  });
  const original=JSON.stringify(rows),result=s.radarFourGateRows_(
    rows,active,evidence,'wordpress_ecosystem,web_design_development',now);
  assert.equal(result.length,115);
  assert.equal(JSON.stringify(rows),original,'No in-place mutation');
  assert.ok(result.every(x=>x.length===12));
  assert.equal(result[0][4],'OFFICIELE_PAGINA_VOORBEWIJS');
  assert.equal(result[0][5],'DATEPOSTED_VOORBEWIJS_NIET_ORIGINEEL');
  assert.equal(result[0][6],'NL_WERKLOCATIE_VOORBEWIJS');
  assert.equal(result[0][7],'PROFIEL_VOORBEWIJS_TAKEN_NOG_CHECKEN');
  assert.equal(result[0][8],'TWIJFELGEVAL_NOG_GEEN_VOLLEDIG_BEWIJS');
  assert.equal(result[1][8],'UITGESLOTEN_OF_HISTORISCH');
  assert.equal(result[2][6],'NL_GEBLOKKEERD');
  assert.equal(result[3][8],'UITGESLOTEN_OF_HISTORISCH');
  assert.equal(result[112][7],'FUNCTIE_NIET_PASSEND');
  assert.equal(result[113][4],'OFFICIELE_LINK_ONBEWEZEN');
  assert.equal(result[114][8],'UITGESLOTEN_OF_HISTORISCH');
  assert.ok(result.every(x=>!/(?:^|_)VERIFIED(?:_|$)/.test(x[8])));
});

test('stale four-gate page evidence never becomes fresh official date or NL permission',()=>{
  const s=load(),now=Date.parse('2026-11-22T07:00:00Z'),row=new Array(17).fill('');
  row[0]='test';row[3]='greenhouse';row[6]='WordPress Developer';
  row[7]='https://job-boards.greenhouse.io/acme/jobs/123';
  row[10]='date_unknown_review';
  row[13]=new Date(now-100*3600000).toISOString();row[14]='AUTO_EVIDENCE_READY_REVIEW';
  const active=[{id:'greenhouse',type:'ats',url:'https://boards.greenhouse.io/'}];
  const res=s.radarFourGateRows_([row],active,[], 'wordpress_ecosystem',now)[0];
  assert.equal(res[4],'PAGINA_NOG_CONTROLEREN');
  assert.equal(res[5],'ORIGINELE_DATUM_ONBEKEND');
  assert.equal(res[6],'REMOTE_NL_NIET_BEWEZEN');
  assert.equal(res[8],'TWIJFELGEVAL_NOG_GEEN_VOLLEDIG_BEWIJS');
});

test('30m cloud run writes the four independent gate audit, without application mutation',()=>{
  const begin=code.indexOf('function runVacatureRadar(event) {');
  const finish=code.indexOf('function verifyVacatureRadarOnDemand()',begin);
  const run=code.slice(begin,finish);
  assert.match(run,/radarFourGateAudit_\(register,radar,config,Date\.now\(\)\)/);
  assert.match(run,/fourGateAudit\s*=\s*\{status:'error_preserved_data'/);
  assert.ok(run.indexOf('radarFourGateAudit_(')>run.indexOf('radarCandidateAssessment_('));
  const gateStart=code.indexOf('function radarFourGateAudit_(');
  const gate=code.slice(gateStart,code.indexOf('function radarCandidateAssessment_(',gateStart));
  assert.match(gate,/radarActiveProfileEvidence_\(register\)/);
  assert.match(gate,/Vierpuntscontrole/);
  assert.doesNotMatch(gate,/getSheetByName\('Vacatures'\)|MailApp|sendEmail/);
});

test('blocked official pages never become closed or verified; no redirect following', () => {
  const calls=[];
  const s=load({UrlFetchApp:{fetch(url,options) {
    calls.push(options);
    return {getResponseCode(){return 403;},getContentText(){return '';}};
  }}});
  const result=s.radarVerificationFetch_('https://job-boards.greenhouse.io/acme/jobs/123');
  assert.equal(result.status,'AUTO_SOURCE_BLOCKED_REVIEW');
  assert.equal(calls.length,1);
  assert.equal(calls[0].followRedirects,false);
});


test('four-gate audit checks all 115 candidates against only active private evidence and never approves', () => {
  const s=load(), at=Date.parse('2026-11-22T12:00:00Z');
  const sources=[{id:'greenhouse',type:'ats',url:'https://job-boards.greenhouse.io/'},
    {id:'google-jobs',type:'discovery',url:'https://www.google.com/search'}];
  const profile=[
    {id:'cv:wordpress',claim:'Build WordPress and WooCommerce websites'},
    {id:'cv:frontend',claim:'HTML CSS JavaScript frontend and React interfaces'},
    {id:'cv:ux',claim:'UX Figma accessibility and web design'}
  ];
  const rows=Array.from({length:115},(_,i)=>{
    const row=new Array(17).fill('');
    row[0]='candidate-'+i;
    row[3]=i===114?'retired':i===113?'google-jobs':'greenhouse';
    row[6]=i===4?'Senior Data Engineer':'WordPress Developer';
    row[7]=i===113?'https://www.jobleads.com/nl/job/123':
      'https://job-boards.greenhouse.io/acme/jobs/'+i;
    row[10]=i===0?'excluded_listing_page':i===1?'historical_review':
      i===2?'geography_restricted_review':'date_unknown_review';
    if(i===3)row[14]='AUTO_EVIDENCE_READY_REVIEW';
    return row;
  });
  const baseline=JSON.stringify(rows);
  const r=s.radarFourGateRows_(rows,sources,profile,
    'wordpress_ecosystem,web_design_development',at);
  assert.equal(JSON.stringify(rows),baseline);
  assert.equal(r.length,115);
  assert.ok(r.every(x=>x.length===12));
  assert.ok(r.every(x=>!x.join(' ').includes('APPROVED')&&!x.join(' ').includes('VERIFIED')));
  assert.equal(r[0][8],'UITGESLOTEN_OF_HISTORISCH');
  assert.equal(r[1][5],'OUD_OF_HISTORISCH_SIGNAAL');
  assert.equal(r[2][6],'NL_GEBLOKKEERD');
  assert.equal(r[3][4],'OFFICIELE_PAGINA_VOORBEWIJS');
  assert.equal(r[3][5],'DATEPOSTED_VOORBEWIJS_NIET_ORIGINEEL');
  assert.equal(r[3][6],'NL_WERKLOCATIE_VOORBEWIJS');
  assert.match(r[3][9],/cv:wordpress/);
  assert.equal(r[4][7],'FUNCTIE_EISEN_NOG_NIET_BEWEZEN');
  assert.equal(r[113][4],'OFFICIELE_LINK_ONBEWEZEN');
  assert.equal(r[114][8],'UITGESLOTEN_OF_HISTORISCH');
  const none=s.radarFourGateRows_(rows,sources,[],'wordpress_ecosystem',at);
  assert.equal(none[3][7],'FUNCTIE_EISEN_NOG_NIET_BEWEZEN');
});

test('four-gate readout preserves active evidence and fails closed on empty active claims', () => {
  const s=load(), evidence={getName(){return 'CandidateEvidence';},
    getDataRange(){return {getValues(){return [
      ['evidence_id','category','claim','source_type','source_ref','source_locator','language','confidence','verified_at','active','notes'],
      ['active','development','Build WordPress websites','','','','','high','','TRUE',''],
      ['inactive','education','Unsupported credential','','','','','high','','FALSE',''],
      ['low','education','Unsupported claim','','','','','low','','TRUE','']]}}}};
  const register={getSheetByName(name){assert.equal(name,'CandidateEvidence');return evidence;}};
  const active=s.radarActiveProfileEvidence_(register);
  assert.equal(active.length,1);
  assert.equal(active[0].id,'active');
  assert.equal(active[0].claim,'Build WordPress websites');
});

test('official vacancy redirect is bounded and stays on identical HTTPS host', () => {
  const requests=[],url='https://jobs.wordpress.net/job/wordpress-developer';
  const target='https://jobs.wordpress.net/job/wordpress-developer-new';
  const s=load({UrlFetchApp:{fetch(x,opts){
    requests.push(x);
    assert.equal(opts.followRedirects,false);
    return requests.length===1?
      {getResponseCode(){return 301;},getAllHeaders(){return {Location:'/job/wordpress-developer-new'};}}:
      {getResponseCode(){return 200;},getAllHeaders(){return {'Content-Type':'text/html'};},
        getContentText(){return '<html>JobPosting</html>';}};
  }}});
  const result=s.radarVerificationFetch_(url,2);
  assert.equal(result.fetches,2);
  assert.equal(result.finalUrl,target.replace(/\/+$/,''));
  assert.equal(requests.length,2);
  requests.length=0;
  const denied=s.radarVerificationFetch_(url,1);
  assert.equal(denied.fetches,1);
  assert.equal(denied.status,'AUTO_REDIRECT_REVIEW');
  assert.equal(requests.length,1);
});

test('cross-host redirect and blocked official vacancy cannot silently pass', () => {
  let call=0;
  const s=load({UrlFetchApp:{fetch(url,opts){
    call++;
    assert.equal(opts.followRedirects,false);
    return {getResponseCode(){return 302;},
      getAllHeaders(){return {Location:'https://jobs.wordpress.net.evil.example/role'};}};
  }}});
  const r=s.radarVerificationFetch_('https://jobs.wordpress.net/job/wordpress-developer',2);
  assert.equal(r.status,'AUTO_REDIRECT_REVIEW');
  assert.equal(r.fetches,1);
  assert.equal(call,1);
  const bad=s.radarVerificationFetch_('http://jobs.wordpress.net/job/wordpress-developer',2);
  assert.equal(bad.status,'AUTO_INVALID_URL_REVIEW');
  assert.equal(call,1);
});

test('production scanner invokes one four-gate assessment per normal 30m run', () => {
  const start=code.indexOf('function runVacatureRadar(event) {');
  const end=code.indexOf('function verifyVacatureRadarOnDemand()',start);
  const segment=code.slice(start,end);
  assert.equal((code.match(/function radarFourGateAudit_\(/g)||[]).length,1);
  assert.equal((code.match(/function radarFourGateRows_\(/g)||[]).length,1);
  assert.equal((segment.match(/result\.fourGateAudit = radarFourGateAudit_\(/g)||[]).length,1);
  assert.ok(segment.indexOf('result.fourGateAudit = radarFourGateAudit_(') >
    segment.indexOf('radarVerifyExistingCandidates_('));
  assert.ok(segment.indexOf('result.fourGateAudit = radarFourGateAudit_(') <
    segment.indexOf('radarUpdateDashboard_('));
});

test('independent GitHub fallback is disabled without explicit opt-in and never reads token', () => {
  const reads=[],calls=[];
  const props={getProperty(k){reads.push(k);return '';},setProperty(){throw Error('unexpected write');}};
  const script=load({UrlFetchApp:{fetch(){calls.push('network');throw Error('no network');}}});
  assert.equal(script.radarGithubDispatchFallback_(props,Date.now()).status,'disabled');
  assert.deepEqual(reads,['VACATURE_RADAR_GITHUB_FALLBACK_ENABLED']);
  assert.deepEqual(calls,[]);
});

test('GitHub fallback requires a scoped token before accessing API', () => {
  const props={getProperty(k){return k==='VACATURE_RADAR_GITHUB_FALLBACK_ENABLED'?'true':'';}};
  const s=load({UrlFetchApp:{fetch(){throw Error('no network without secret');}}});
  assert.equal(s.radarGithubDispatchFallback_(props,Date.now()).status,'missing_scoped_token');
});

test('GitHub fallback avoids duplicate runs and dispatches full mode only after staleness', () => {
  const now=Date.parse('2026-11-22T10:00:00Z'), token='test-only-not-a-secret';
  const settings=new Map([
    ['VACATURE_RADAR_GITHUB_FALLBACK_ENABLED','true'],
    ['VACATURE_RADAR_GITHUB_ACTIONS_TOKEN',token]
  ]);
  const calls=[],props={
    getProperty(k){return settings.get(k)||'';},
    setProperty(k,v){settings.set(k,String(v));}
  };
  const state={recent:true};
  const script=load({UrlFetchApp:{fetch(url,options){
    calls.push({url,method:options.method||'get'});
    assert.equal(options.headers.Authorization,'Bearer '+token);
    assert.equal(options.followRedirects,false);
    if(url.endsWith('/runs?per_page=12')){
      return {getResponseCode(){return 200;},getContentText(){
        return JSON.stringify({workflow_runs:state.recent?[{
          workflow_id:425926899,head_branch:'main',
          created_at:new Date(now-20*60000).toISOString(),status:'completed'
        }]:[]});
      }};
    }
    assert.ok(url.endsWith('/dispatches'));
    assert.equal(options.method,'post');
    assert.deepEqual(JSON.parse(options.payload),{ref:'main',inputs:{mode:'full'}});
    return {getResponseCode(){return 204;}};
  }}});
  assert.equal(script.radarGithubDispatchFallback_(props,now).status,'recent_github_run');
  assert.equal(calls.length,1);
  state.recent=false;
  assert.equal(script.radarGithubDispatchFallback_(props,now).status,'dispatch_accepted');
  assert.equal(calls.length,3);
  assert.equal(settings.get('VACATURE_RADAR_GITHUB_LAST_DISPATCH_AT'),String(now));
  assert.equal(script.radarGithubDispatchFallback_(props,now+5*60000).status,'recent_fallback_dispatch');
  assert.equal(calls.length,3);
});

test('recent public scan and failed GitHub access prevent blind dispatch', () => {
  const now=Date.parse('2026-11-22T10:00:00Z'),settings=new Map([
    ['VACATURE_RADAR_GITHUB_FALLBACK_ENABLED','true'],
    ['VACATURE_RADAR_GITHUB_ACTIONS_TOKEN','synthetic'],
    ['VACATURE_RADAR_LAST_PUBLIC_GENERATED_AT',new Date(now-12*60000).toISOString()]
  ]);
  const props={getProperty(k){return settings.get(k)||'';},
    setProperty(){throw Error('Do not write after skipped dispatch');}};
  let count=0;
  const s=load({UrlFetchApp:{fetch(url){
    count++;
    assert.ok(url.endsWith('/runs?per_page=12'));
    return {getResponseCode(){return 200;},getContentText(){return '{"workflow_runs":[]}';}};
  }}});
  assert.equal(s.radarGithubDispatchFallback_(props,now).status,'recent_public_snapshot');
  assert.equal(count,1);
  settings.delete('VACATURE_RADAR_LAST_PUBLIC_GENERATED_AT');
  const denied=load({UrlFetchApp:{fetch(){return {getResponseCode(){return 403;}};}}});
  assert.equal(denied.radarGithubDispatchFallback_(props,now).status,'github_run_check_http_403');
  assert.equal(count,1);
});

test('GitHub fallback cannot report PASS on rejected dispatch or API errors', () => {
  const now=Date.parse('2026-11-22T10:00:00Z'),settings=new Map([
    ['VACATURE_RADAR_GITHUB_FALLBACK_ENABLED','true'],
    ['VACATURE_RADAR_GITHUB_ACTIONS_TOKEN','synthetic']
  ]);
  const props={getProperty(k){return settings.get(k)||'';},
    setProperty(){throw Error('Do not write on failure');}};
  const failed=load({UrlFetchApp:{fetch(url){
    if(url.endsWith('/runs?per_page=12'))return {getResponseCode(){return 200;},
      getContentText(){return '{"workflow_runs":[]}';}};
    return {getResponseCode(){return 422;}};
  }}});
  assert.equal(failed.radarGithubDispatchFallback_(props,now).status,'dispatch_http_422');
  const offline=load({UrlFetchApp:{fetch(){throw Error('synthetic failure');}}});
  assert.equal(offline.radarGithubDispatchFallback_(props,now).status,'github_api_unavailable');
});
