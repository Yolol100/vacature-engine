'use strict';
// Read-only connector result normalization and conservative receipt review.
// No mailbox credentials, sending, raw MIME transfer or registration.
const crypto=require('node:crypto');
const {digest,canonical,hash}=require('./runner.cjs');
const {exactRoute,roleURL,identity}=require('./ats-adapters.cjs');
const {verifyPermit}=require('./secure-executor.cjs');
const fail=m=>{throw Error(m);};
const mail=x=>{if(typeof x!=='string')return '';const m=x.trim().match(/^(?:[^<>]*<)?([A-Za-z0-9.!#$%&'*+/=?^_{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63})>?$/);return m?m[1].toLowerCase():'';};
const text=x=>typeof x==='string'?x:'';
const date=x=>typeof x==='string'&&Number.isFinite(Date.parse(x))?new Date(x).toISOString():'';
const unique=xs=>[...new Set(xs.filter(Boolean))].sort();
const sha=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
function normalize(provider,message,folder){
 if(!message||typeof message.id!=='string'||!message.id||message.error)fail('MISSING_OR_UNAVAILABLE_MESSAGE');
 if(provider==='gmail'){
  if(!Array.isArray(message.labels)||!Array.isArray(message.to)||typeof message.body!=='string')fail('FULL_GMAIL_READ_REQUIRED');
  return {provider,id:message.id,folder:message.labels.includes('TRASH')?'trash':message.labels.includes('DRAFT')?'draft':message.labels.includes('SENT')?'sent':message.labels.includes('SPAM')?'spam':'received',
    from:mail(message.from),to:unique(message.to.map(mail)),subject:text(message.subject),body:message.body,received_at:date(message.email_ts)};
 }
 if(provider==='outlook'){
  // Normalize both Graph-style and connector snake-case names; never infer unknown folder identity.
  const field=(o,...ks)=>ks.map(k=>o?.[k]).find(x=>x!==undefined);
  const address=o=>mail(field(field(o,'emailAddress','email_address'),'address')||field(o,'address')||o);
  const body=message.body,bodyText=typeof body==='string'?body:field(body,'content');
  const contentType=field(body,'contentType','content_type');
  const recipients=field(message,'toRecipients','to_recipients','to');
  if(!['received','sent','spam','trash','draft'].includes(folder)||!Array.isArray(recipients)||typeof bodyText!=='string'||
    !['text','html',undefined].includes(contentType?.toLowerCase())||/\.\.\. \(truncated\)$/.test(bodyText))fail('FULL_OUTLOOK_READ_AND_FOLDER_REQUIRED');
  return {provider,id:message.id,folder,from:address(message.from||message.sender),to:unique(recipients.map(address)),
    subject:text(message.subject),body:bodyText,received_at:date(field(message,'receivedDateTime','received_date_time','received_at','received_datetime'))};
 }
 fail('UNSUPPORTED_MAIL_PROVIDER');
}
const receiptWords=/\b(?:thank(?:s| you) for (?:applying|your application)|(?:we (?:have )?received|we have successfully received) your application|your application (?:has been|was) (?:received|submitted)|application received|application successfully submitted|sollicitatie (?:is |werd )?ontvangen|bedankt voor (?:je|uw) sollicitatie|dank voor (?:je|uw) sollicitatie)\b/i;
const contrary=/\b(?:not received|not submitted|not complete|incomplete application|finish your application|complete your application|application reminder|application unsuccessful|application failed|could not submit|job alert|unsubscribe|withdrawn|afgewezen|niet ontvangen|sollicitatie afronden)\b/i;
function extractRoleLinks(body){
 const matches=body.match(/https:\/\/[A-Za-z0-9.-]+\/[^\s<>"'()[\]{}]+/g)||[];
 const out=[];
 for(const raw of matches){try{
   const u=new URL(raw.replace(/[.,;:]+$/,'').replace(/&amp;/g,'&'));
   // Only tracking decoration stripped for identification, never followed.
   u.search='';u.hash='';const r=roleURL(u.href);out.push(identity(r));
 }catch{}}
 return unique(out);
}
function reviewReceipt({role,approvalBatchSha256,attempt,expectedRecipient,allowedSenders,message,now=Date.now()}){
 const bound=exactRoute(role);
 const empty=(reason)=>({schema:'application-assistant.mail-review.v2',status:'submission_unknown',reason,register_write_allowed:false});
 if(!sha(approvalBatchSha256)||!attempt||attempt.role_identity!==bound.identity||attempt.vacancy_id!==role.vacancy_id||
   attempt.batch_sha256!==approvalBatchSha256||!sha(attempt.payload_sha256)||!date(attempt.attempted_at)||
   !sha(role.package_sha256)||attempt.package_sha256!==role.package_sha256||attempt.role_sha256!==digest(role)||
   !['submission_unknown','submitted_verified'].includes(attempt.status))return empty('ATTEMPT_NOT_BOUND');
 const recipient=mail(expectedRecipient),senders=unique((allowedSenders||[]).map(mail));
 if(!recipient||!senders.length||senders.length>20||!message||!['gmail','outlook'].includes(message.provider)||!['received','spam'].includes(message.folder)||
   !message.id||!message.from||!message.to?.includes(recipient)||!senders.includes(message.from)||!date(message.received_at))return empty('MAIL_IDENTITY_OR_FOLDER_UNVERIFIED');
 const at=Date.parse(attempt.attempted_at),received=Date.parse(message.received_at);
 if(received<at||received>now||received-at>14*86400000)return empty('RECEIPT_OUTSIDE_ATTEMPT_WINDOW');
 if(message.subject.length>1000||message.body.length>250000||!receiptWords.test(message.subject+' '+message.body)||contrary.test(message.subject+' '+message.body))return empty('NOT_CLEAR_RECEIPT');
 // Exact job URL or strong exact employer + title only proposes manual adjudication.
 // Never infer role identity solely from a recruiter sender or role title.
 const links=extractRoleLinks(message.body);
 const exactLink=links.includes(bound.identity);
 const title=role.title.toLowerCase(),employer=role.employer.toLowerCase(),hay=(message.subject+' '+message.body).toLowerCase();
 const exactText=title.length>=5&&employer.length>=3&&hay.includes(title)&&hay.includes(employer);
 if(!exactLink&&!exactText)return empty('ROLE_NOT_PROVEN');
 if(links.length&&(!exactLink||links.some(x=>x!==bound.identity)))return empty('AMBIGUOUS_ROLE_LINKS');
 const projection={provider:message.provider,id:message.id,folder:message.folder,from:message.from,to:message.to,
  subject:message.subject,body_sha256:hash(message.body),received_at:message.received_at};
 return {schema:'application-assistant.mail-review.v2',status:'receipt_candidate',role_identity:bound.identity,vacancy_id:role.vacancy_id,
  package_sha256:role.package_sha256,role_sha256:attempt.role_sha256,attempt_payload_sha256:attempt.payload_sha256,batch_sha256:approvalBatchSha256,message_sha256:digest(projection),
  received_at:message.received_at,match:exactLink?'exact_role_url':'exact_title_employer_review',
  sender_authentication_required:true,original_connector_read_required:true,register_write_allowed:false};
}
function confirmReceipt({review,attestation,trustPublicKey,mode}){
 // A review build cannot attest production receipts using a caller-supplied key.
 if(mode==='production')fail('PRODUCTION_RECEIPT_DISABLED');
 if(!review||review.status!=='receipt_candidate'||review.register_write_allowed!==false||!sha(review.message_sha256)||
   !sha(review.package_sha256)||!sha(review.role_sha256)||!sha(review.attempt_payload_sha256)||!sha(review.batch_sha256)||!['synthetic_fixture','production'].includes(mode))fail('MAIL_REVIEW_NOT_READY');
 const key=crypto.createPublicKey(trustPublicKey);
 const claims=verifyPermit(key,attestation,'confirm_original_mail_receipt',mode,review);
 if(claims.batch_sha256!==review.batch_sha256)fail('RECEIPT_APPROVAL_MISMATCH');
 if((mode==='synthetic_fixture')!==review.vacancy_id.startsWith('test:'))fail('MODE_MISMATCH');
 // This attestation is issued only by the owning workflow after inspecting original
 // authenticated sender evidence and independently confirming the exact role/attempt.
 return {vacancy_id:review.vacancy_id,role_identity:review.role_identity,package_sha256:review.package_sha256,
  approval_batch_sha256:review.batch_sha256,kind:'mailbox_receipt',synthetic:mode==='synthetic_fixture',status:'submitted_verified',
  evidence_ref_sha256:review.message_sha256,occurred_at:''}; // Mail receipt time is not submission time.
}
module.exports={normalize,reviewReceipt,confirmReceipt};
