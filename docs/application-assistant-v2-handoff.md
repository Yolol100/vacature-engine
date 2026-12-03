# Application Assistant V2 — review handoff

Status: synthetic pilot implementation available under `application-assistant/`. No production application route is enabled. This document specifies the integration boundary; it is not production deployment or independent review evidence.

## Authority and data flow
- The Vacature Register remains authoritative for vacancies, application history, evidence and explicit batch approval. The existing search, ranking and CV pipelines are unchanged.
- Only an exact user-approved batch of verified roles, after all vacancy and applicant checks, may be handed to an execution module. Approval binds the exact canonical JSON digest, role IDs, package versions, field plan and attachment SHA-256. Any change invalidates approval.
- The review pilot accepts only mode `synthetic_pilot`, test-prefixed IDs, a synthetic employer, and HTTP targets on 127.0.0.1 with an explicit port. Never supply real CVs, applicant details or employer URLs to this pilot.
- The runner inspects a single form, fingerprints the form, fills only evidence-approved fields, validates required fields, and checks values and file metadata. Unsupported controls, ambiguous targets, sensitive questions, CAPTCHA, changed form or mismatched file hash stop execution.
- A durable local journal reserves each vacancy ID before the final action. A timeout, ambiguous receipt or interruption is `submission_unknown`; do not retry automatically. Only a matching verified receipt can establish a successful outcome.
- The result envelope identifies the batch, digest, runner version, mode and per-role status. Synthetic results always set `register_write_allowed=false` and must never enter production Applications or ApplicationEvents.
- Keep candidate data, CVs, credentials, private logs and approval material outside this repository.

## Production acceptance gates (not met)
1. Independently review the loopback-only pilot and reproduce its HTTP integration suite, including real local fixture receipts, transport-level no-retry behavior and duplicate protection.
2. Design and review live adapters only for explicitly permitted employers/ATS endpoints; do not bypass CAPTCHA, access restrictions, platform terms or human-only declarations.
3. Independently validate the register bridge, actual batch approval provenance, exact identity mapping, evidence and receipt semantics, privacy, recovery, concurrency and rollback. Do not create real records during fixture tests.
4. Obtain explicit approval of an exact live batch, verify every role immediately before submission, and preserve confirmation evidence. Only then may a separately reviewed production implementation update Applications and ApplicationEvents.
5. No scheduled submissions, no autonomous blanket authorization, no production enablement or merge from this review alone.

## Interface
Input schemas: `application-assistant.batch.v2`, `application-assistant.approval.v2`.
Output schema: `application-assistant.result.v2`.
Allowed status vocabulary: ready, pending_user, blocked, submission_unknown, submitted_verified.
Pilot limit: 1–5 synthetic roles. Production scope must be defined independently and approved.
