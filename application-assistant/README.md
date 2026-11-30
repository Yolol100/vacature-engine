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
