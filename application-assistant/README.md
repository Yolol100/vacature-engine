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

## V2.2 secure execution and mailbox receipt review
Status: production-candidate code only; no external submission or production register write is activated.

- `secure-executor.cjs` requires an owner-controlled Ed25519 trust key, explicit production enablement and an expiring signed permit for the exact payload and approved batch. No key, signer, production CLI, or enablement configuration is shipped. A signed assertion is not a substitute for the owner's actual verification of the user authorization and preflight gates.
- The deliberately narrow live transport candidate supports an independently reviewed native same-URL HTTPS multipart form only: one form, no hidden fields, JavaScript disabled, no session cookie, no cross-origin request, no redirects, no unsupported declarations or controls. It validates public IPv4 resolution and pins the destination with normal TLS validation. It rechecks the form digest, every field and attachment byte, validates the actual multipart POST against the approved plan, and exclusively reserves the ATS role identity in a fixed local journal before one network attempt. Any uncertain outcome stays unknown; it never retries automatically. Dynamic ATS forms, upload endpoints, CAPTCHA, mandatory personal declarations, session-dependent forms, and cross-URL actions require a separately approved adapter or manual action. Do not weaken these gates for coverage.
- A browser receipt requires an independently established exact JSON response contract, approved success marker, job identity and receipt identifier. No real ATS receipt format has been accepted by this release. A response with an error or an ambiguous outcome remains unknown. The receipt never invents an occurrence timestamp.
- `mailbox-verifier.cjs` normalizes full Gmail/Outlook connector responses, checks exact allowed sender and candidate recipient, receipt wording, role identity and the recorded attempt window. It returns a review-only candidate; original connector message and genuine sender authentication require independent adjudication before a separately signed exact receipt attestation. Sender text alone is not authentication. No automatic promotion of generic thank-you emails, old receipts or sent messages. The mailbox receipt time is not the submission time.
- The resulting evidence can be consumed by the existing register planner. That planner is not write authority. The owner must reconcile current Config, history, original proof and exact batch, establish exclusive access to the canonical register, verify the fresh proposed request, and read back any separately authorized real write. No fixture may update production.

### Live pilot gates (not yet satisfied)
1. Independent security/implementation review; select one exact currently verified eligible role with an explicit employer-permitted automation route.
2. Verify the actual public form and native transport/receipt contract (including all required fields). If unsupported, do not submit via this executor.
3. Verify live connector mailbox coverage and original authentication evidence for that exact role, actual CandidateEvidence, Config and prior applications; prepare/render the exact CV and answers.
4. Obtain explicit user approval of the exact role and package. Provision the private owner-controlled trust/signing process and protected persistent journal separately. No synthetic signing key may be used in production.
5. Perform one authorized attempt only, reconcile verified receipt or unknown status, and independently review the result before further roles.

### Reproduce local acceptance
```powershell
node .\acceptance.cjs "C:\path\to\existing\package.json"
node .\production-review-tests.cjs "C:\path\to\existing\package.json"
node .\secure-execution-tests.cjs "C:\path\to\existing\package.json"
```
The V2.2 suite generates an ephemeral synthetic signing key and exercises actual local browser POSTs, duplicate prevention, negative/missing receipts, permit expiry/tampering, forbidden form controls, mailbox normalization and register handoff. It uses representative fixtures, not real employer forms or actual authenticated receipts. Keep result files and journals private. No scheduling.

## V2.2.1 adversarial security review
This revision addresses review findings using a separate synthetic test suite, not a separate human reviewer or production penetration test. Production execution and production mailbox attestation are hard-disabled in this review build, including when a caller supplies an enablement flag or a self-selected signing key. Only an independently accepted release and owner-provisioned trust host may change that boundary.

Mailbox receipt review now requires the original attempt's role digest and package hash, and retains the attempt payload digest in the signed review. Reservations retain the exact role/package binding for later recovery. Trash and draft labels take precedence over spam. The register planner requires the complete Feedback schema and rejects orphaned prior exclusions or applied records carrying an exact labeled role URL; readback checks the evidence source and role identity as well as the event digest and status.

Run `node security-audit.cjs` for the new local-only negative cases, followed by the three existing acceptance suites above. No fixture or synthetic signing key is admissible for live registration. Keep runtime results and journals private. Prior green Python CI is not evidence of JavaScript coverage or independent approval.

Outstanding release gates: independent reviewer approval of the exact revision; private owner-controlled signing and persistent journal custody; exact employer-permitted native form and receipt contract; verified eligibility, compensation, recent posting and duplicate history; explicit approval of the exact rendered CV and answers; authenticated receipt evidence and serialized register write/readback. No pilot should run until all gates are met.

## V2.3 JOIN review adapter
JOIN is intentionally a manual-handoff provider in this review release. Its candidate forms can be dynamic, vacancy-specific, require account actions or contain anti-abuse controls; no live write, click, upload, hidden endpoint discovery or CAPTCHA bypass is provided.

- `join-adapter.cjs`: exact hosted company slug and numeric role ID, canonical role URL, manual-handoff observation review, German/English sensitive or legal field screening, and fixture-only approved-answer planning. Slug changes do not change the same account/job identity. No public application API is inferred.
- `ats-adapters.cjs`: recognize the strict JOIN role identity for duplicate matching; reject JOIN from the generic native-form execution route.
- `join-public-probe.cjs`: one bounded TLS-validated GET to the exact JOIN role, public IPv4 DNS pinning, no redirect/cookies/retry, inert offline HTML parsing in isolated Chromium with all requests/WebSockets blocked. Only public role/heading/control/field metadata is returned. An apply button is not a validated dynamic form. No runtime browser or candidate data is committed.
- `join-review-tests.cjs`: 18 synthetic checks including exact role identity, malicious URLs, dynamic/no-form observations, challenge and personal fields, blocked external loads, local form fill and PDF-byte readback, tampered plans, and zero POSTs.

Run the local review suite with the existing trusted Playwright installation:
```powershell
node .\join-review-tests.cjs "C:\path\to\existing\package.json"
```

The JOIN module does not provide production execution or live registration. Production locks remain intact. Validate the actual candidate-visible fields, privacy and permitted interaction separately before any future release. If the dynamic form cannot be inspected within a permitted route, the user may open it normally and supply the field list without personal data. A local fixture pass is not a live JOIN form acceptance or a receipt.
