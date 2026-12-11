'use strict';
// No Sheets client, credentials or writes. The search workflow owns real registration.
const {digest,validate,VERSION}=require('./runner.cjs');
const statuses=new Set(['ready','pending_user','blocked','submission_unknown','submitted_verified']);
function reviewSyntheticResult(batch,approval,result){
  validate(batch,approval);
  const fail=()=>{throw Error('RESULT_CONTRACT_MISMATCH');};
  if(!result || result.schema!=='application-assistant.result.v2' || result.mode!=='synthetic_pilot' ||
     result.runner_version!==VERSION || result.batch_id!==batch.batch_id ||
     result.batch_sha256!==digest(batch) || result.register_write_allowed!==false ||
     !Array.isArray(result.roles) || result.roles.length!==batch.roles.length) fail();
  const seen=new Set();
  const rows=result.roles.map((r,i)=>{
    if(!r || r.vacancy_id!==batch.roles[i].vacancy_id || seen.has(r.vacancy_id) ||
       !statuses.has(r.status) || typeof r.reason!=='string' || !/^[A-Z0-9_]+$/.test(r.reason)) fail();
    seen.add(r.vacancy_id);
    if(r.status==='submitted_verified'){
      if(r.reason!=='SYNTHETIC_RECEIPT_VERIFIED' || typeof r.receipt_id!=='string' || !/^[0-9a-f]{64}$/.test(r.receipt_id))fail();
    } else if(Object.hasOwn(r,'receipt_id')) fail();
    return {vacancy_id:r.vacancy_id,pilot_status:r.status,reason:r.reason,
      ...(r.status==='submitted_verified'?{synthetic_receipt_id:r.receipt_id}:{})};
  });
  return {schema:'application-assistant.register-review.v2',mode:'synthetic_pilot',
    batch_id:batch.batch_id,batch_sha256:digest(batch),register_write_allowed:false,
    applications_writes:[],application_events_writes:[],vacatures_writes:[],feedback_writes:[],
    review_only:rows};
}
module.exports={reviewSyntheticResult};
