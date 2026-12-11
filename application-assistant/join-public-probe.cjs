'use strict';
// One exact public GET; no cookies, redirects, JS execution, form interaction or retries.
const https=require('node:https'),{Resolver}=require('node:dns/promises'),path=require('node:path'),{createRequire}=require('node:module');
const {parseJoinRole,reviewJoinPage}=require('./join-adapter.cjs');
const {publicIPv4}=require('./secure-executor.cjs');
async function getRole(raw){
 const role=parseJoinRole(raw),u=new URL(role.url);
 const ips=await new Resolver({timeout:2500,tries:1}).resolve4('join.com');
 if(!ips.length||ips.some(ip=>!publicIPv4(ip)))throw Error('JOIN_DNS_NOT_PUBLIC');
 return new Promise((resolve,reject)=>{
  let done=false,req;const finish=(err,data)=>{if(done)return;done=true;clearTimeout(timer);err?reject(err):resolve(data);};
  const timer=setTimeout(()=>{req?.destroy();finish(Error('JOIN_GET_TIMEOUT'));},10000);
  try{req=https.request({hostname:'join.com',port:443,method:'GET',path:u.pathname,servername:'join.com',rejectUnauthorized:true,agent:false,
   lookup(host,opts,cb){if(host!=='join.com')return cb(Error('JOIN_HOST_CHANGED'));return opts.all?cb(null,[{address:ips[0],family:4}]):cb(null,ips[0],4);},
   headers:{Accept:'text/html','Accept-Encoding':'identity'}},res=>{
    if(res.statusCode!==200){res.destroy();return finish(null,{http_status:res.statusCode});}
    if(res.headers.location||!String(res.headers['content-type']).toLowerCase().includes('text/html')){res.destroy();return finish(Error('JOIN_UNEXPECTED_RESPONSE'));}
    let size=0;const chunks=[];
    res.on('data',b=>{size+=b.length;if(size>4194304){res.destroy();finish(Error('JOIN_PAGE_TOO_LARGE'));}else chunks.push(b);});
    res.on('error',finish);res.on('aborted',()=>finish(Error('JOIN_RESPONSE_ABORTED')));
    res.on('end',()=>finish(null,{http_status:200,html:Buffer.concat(chunks).toString('utf8')}));
   });req.on('error',finish);req.end();}catch(e){finish(e);}
 });
}
async function parseHTML(pw,html,url,expectedEmployer){
 const browser=await pw.chromium.launch({headless:true});
 try{
  const ctx=await browser.newContext({serviceWorkers:'block',acceptDownloads:false});
  await ctx.route('**/*',r=>r.abort());
  if(typeof ctx.routeWebSocket!=='function')throw Error('JOIN_WEBSOCKET_GUARD_MISSING');
  await ctx.routeWebSocket('**/*',ws=>ws.close());
  const p=await ctx.newPage();
  // Inert DOM; never insert page content into the active document or execute it.
  return await p.evaluate(({html,url,expectedEmployer})=>{
   const doc=new DOMParser().parseFromString(html,'text/html'),norm=s=>String(s||'').replace(/\s+/g,' ').trim(),eq=(a,b)=>norm(a).normalize('NFKC').toLowerCase()===norm(b).normalize('NFKC').toLowerCase();
   const headings=[...doc.querySelectorAll('h1')].map(x=>norm(x.textContent).slice(0,300)).slice(0,10);
   const employer_labels=[...doc.querySelectorAll('h2,h3,a,span,p,div')].filter(x=>!x.querySelector('*')&&eq(x.textContent,expectedEmployer)).slice(0,10).map(x=>norm(x.textContent));
   const apply_controls=[...doc.querySelectorAll('button,a,[role=button],input[type=submit]')].map(x=>({label:norm(x.getAttribute('aria-label')||x.textContent||x.value).slice(0,120),disabled:!!x.disabled||x.getAttribute('aria-disabled')==='true'})).filter(x=>/^(?:jetzt bewerben|bewerben|apply now|apply|solliciteer(?: nu)?|solliciteren)$/i.test(x.label)).slice(0,20);
   const forms=[...doc.forms],f=forms[0];
   const fields=forms.length===1?[...f.elements].filter(x=>!['hidden','submit','button','reset','image'].includes(x.type)).slice(0,150).map(x=>({key:String(x.name||x.id||'').slice(0,120),label:norm([...x.labels||[]].map(y=>y.textContent).join(' ')||x.getAttribute('aria-label')).slice(0,300),type:x.type,required:!!x.required})): [];
   return {kind:'static_public_html',url,http_status:200,headings,employer_labels,apply_controls,form_count:forms.length,fields,
    challenge:!!doc.querySelector('[data-sitekey],[data-captcha],iframe[src*="recaptcha"],script[src*="recaptcha"],script[src*="turnstile"]'),
    login:!!doc.querySelector('input[type=password]')};
  },{html,url,expectedEmployer});
 }finally{await browser.close();}
}
async function main(){
 const [url,title,employer,moduleAnchor]=process.argv.slice(2);
 if(!url||!title||!employer||!moduleAnchor)throw Error('EXACT_ROLE_TITLE_EMPLOYER_AND_RUNTIME_REQUIRED');
 const role=parseJoinRole(url);
 const data=await getRole(url);
 let observation={url,http_status:data.http_status,kind:'static_public_html'};
 if(data.http_status===200){
  const pw=createRequire(path.resolve(moduleAnchor))('playwright');
  observation=await parseHTML(pw,data.html,url,employer);
 }
 const review=reviewJoinPage({official_url:url,source_hint:{provider:'join',account:role.account},expected_title:title,expected_employer:employer},observation);
 console.log(JSON.stringify({observation,review}));
}
if(require.main===module)main().catch(e=>{console.log(JSON.stringify({status:'blocked',reason:e.message.slice(0,160),submission_enabled:false}));process.exitCode=1;});
module.exports={parseHTML,getRole};
