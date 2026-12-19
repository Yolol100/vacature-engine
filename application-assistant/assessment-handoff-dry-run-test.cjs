'use strict';
const assert=require('node:assert/strict');
const {inspectAssessmentHandoff}=require('./assessment-handoff-dry-run.cjs');
const fs=require('node:fs');
const handoff=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const result=inspectAssessmentHandoff(handoff);
assert.equal(result.status,'DRAFT_ONLY');
assert.equal(result.packet.status,'DRAFT_ONLY');
assert.equal(result.approval_blocked,true);
assert.equal(result.send_allowed,false);
assert.equal(result.followup.status,'SIMULATED_NOT_SCHEDULED');
assert.equal(result.register_after,'draft_prepared_local_only');
console.log(JSON.stringify({test:'assessment-to-existing-runner',status:'PASS',packet:result.packet.status,approval_blocked:result.approval_blocked,send_allowed:result.send_allowed,followup:result.followup.status,register_after:result.register_after}));

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]