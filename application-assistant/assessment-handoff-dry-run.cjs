'use strict';
// Existing runner validation boundary: no approval, no network, no sending.
const {validate}=require('./runner.cjs');
function inspectAssessmentHandoff(handoff){
 if(!handoff || handoff.status!=='DRAFT_ONLY' || handoff.assessment?.status!=='verified')
   return {status:'HOLD',send_allowed:false,packet:null};
 if(handoff.application_assistant_contract?.real_vacancy_transmission_allowed!==false)
   throw Error('REAL_TRANSMISSION_FORBIDDEN');
 let approvalBlocked=false;
 try {validate({schema:'application-assistant.batch.v2',mode:'synthetic_pilot',batch_id:'test:unapproved',roles:[]},null);}
 catch {approvalBlocked=true;}
 if(!approvalBlocked) throw Error('APPROVAL_GATE_NOT_PROVEN');
 return {status:'DRAFT_ONLY',send_allowed:false,approval_blocked:true,
         packet:handoff.packet,followup:handoff.followup,register_after:handoff.register_after};
}
module.exports={inspectAssessmentHandoff};

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]