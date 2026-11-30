# Application Assistant V2 — synthetic pilot
This is the execution module for the existing Vacature Search workflow, not a second vacancy engine. It runs only against controlled loopback test forms and fixed synthetic candidate data. The module has no production ATS adapter, mailbox access, credentials, scheduler, Sheets client, or live submission route.

## Run acceptance
Use Node.js 24 and a trusted existing Playwright 1.65.1 installation with Chromium available. No real browser profile is used.
```powershell
node .\acceptance.cjs "C:\path\to\existing\package.json"
```
The optional argument is the absolute package.json path used to resolve Playwright from a trusted local installation. If omitted, Playwright must already resolve from the module directory. The suite generates its own synthetic PDF and loopback HTTP fixture, binds only to 127.0.0.1 on an ephemeral port, and exits with a nonzero code on test failure. Keep acceptance-result.json and temporary journals private.

## Integration contract
- `runner.cjs`: `runBatch({batch,approval,cv,journalDir,playwrightModule,dryRun})` validates the canonical batch digest, exact approved role IDs, synthetic form fingerprint and attachment hash, fills and checks the form, then reserves the vacancy ID using an exclusive file before the final action.
- `bridge.cjs`: `reviewSyntheticResult(batch,approval,result)` verifies the result envelope, exact role identities, digest and status/receipt format. It returns review-only rows and empty write arrays for Vacatures, Applications, ApplicationEvents and Feedback. This is a local interface test, not a real register connector.
- `acceptance.cjs`: tests actual browser interaction and receipt over local HTTP, malformed inputs, approval changes, wrong/lost receipts, dry runs, no automatic retry, redirects and concurrent reservations, and the review bridge.

Browser-created multipart requests are forwarded using Playwright route.fetch with zero retries and zero redirects; the browser receives a controlled response rather than retrying a failed POST. A lost response stays unknown and retains its reservation. Do not clear or reuse a journal for real applications.

## Production boundary
Do not point this pilot at employer URLs or provide personal data. Its approval object is synthetic and cannot authorize a live action. A production adapter requires separately verified employer permission, real approval provenance, durable cross-session identity/deduplication, secure file handling, independent review, actual provider receipt and a separately tested register reconciliation path. Neither this module nor CI may send live applications. See ../docs/application-assistant-v2-handoff.md.

## V2.1 production-candidate adapters (review only)
`ats-adapters.cjs` binds exact hosted ATS role and application URLs to the upstream vacancy-engine provider/account hint. Greenhouse (non-EU public detail/questions), Lever (global/EU public detail and applyUrl), Ashby (public listed job board and exact applyUrl), and Recruitee (exact hosted role/form route only) are supported for candidate preparation. Employer-controlled application APIs are not used. Custom domains, tracking/query URLs, ambiguous forms, unsupported providers and changed identity fail closed. A public role response is NOT employer, eligibility, permission, active-form or submission evidence.

`form-inspector.cjs` reads one exact visible candidate form without submitting anything; it rejects ambiguous or manual challenge forms. The field planner requires explicit approved evidence-bound answers, exact form digest, supported input types and attachment constraints. Actual filling is deliberately limited to isolated loopback fixtures; it verifies values and attachment bytes inside Chromium, with network and WebSockets blocked. There is no live upload or final submission implementation in V2.1.

`register-reconciliation.cjs` maps a proven role/receipt to an atomic Sheets batch request using the existing Vacatures, Applications, Feedback and ApplicationEvents headers. It checks the live Config contract, role/package identity, prior history and duplicate events, preserves unrelated fields, and leaves unknown occurrence time empty. It returns a proposed update only. The source receipt/approval must be independently authenticated by the owning vacancy-search workflow; a self-asserted evidence object or hash is not authority.

`native-register-connector.cjs` constructs exact native connector read ranges from live metadata, validates returned ranges, binds the production target to the existing canonical Register, checks freshness and creates the proposed raw batchUpdate argument. No connector credentials or live write action are present in the repository.

### Native connector handoff (owner: vacature-search)
1. Read the canonical Register metadata and ACL; require authorized private source. Build readSpec from metadata. Use the connected Sheets range reader with exact sheet_name, range, and FORMULA values; verify all returned ranges with snapshotFromReadback. Read CandidateEvidence and applicable mailbox evidence separately via the owning skill, not the public repository.
2. Independently verify the exact approved batch, original provider/ATS or mailbox receipt, vacancy identity, package hash, allowed route, lifecycle, and any unknown outcome; synthetic results must never qualify.
3. Build planRegistration; if blocked, already registered, or unknown, do not write. Verify approval/evidence and ensure only one authorized Register writer and no concurrent editor. Sheets batchUpdate applies requests atomically but is not a compare-and-swap lock. Without proven exclusivity, defer to owner review.
4. Under an explicit authorized real application and registration action, the owner can use the native Sheets batchUpdate connector with the proposed_connector_args only after re-reading metadata/rows and verifyFreshPlan. Never use it during fixture tests. Every plan has register_write_allowed=false because the planner cannot grant permission. No automatic retry after a transport ambiguity; re-read and reconcile instead.
5. Re-read the original Register and verifyRegistrationReadback. An uncertain result must not trigger a second application or blind duplicate event. Keep the original receipt private; publish no runtime data.

### Reproduce both fixture suites
```powershell
node .\acceptance.cjs "C:\path\to\existing\package.json"
node .\production-review-tests.cjs "C:\path\to\existing\package.json"
```
The second suite uses representative synthetic HTML for each provider and simulated atomic register writes, not the real employers' forms. Test file bytes are synthetic fixtures, not CV render-quality evidence. Keep `production-review-result.json` private. Live production ATS form submit, mailbox receipt normalization and actual native write/readback with real receipt are NOT enabled or accepted. No schedule or second Register.
