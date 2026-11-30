# On-demand provider chain

This is the preferred discovery path for an explicitly requested WordPress
vacancy search. The current Register, Config and the executing vacature-search
workflow remain authoritative. No new service, paid subscription, schedule,
Register write, or application submission is needed.

## One controller, one run

1. The trusted ChatGPT controller reads the current authorized Register and
   policy, uses routes_for with provider_chain=True, pins the public query
   batch and caller exclusions, then calls provider_chain.advance.
2. If pending is set, the controller executes that provider's real connector
   calls within the same task, or records its actual unavailable/blocked/skipped
   state. Pass response={provider,status,reason,queries,visited_urls,hits}
   back to advance with the same plan, directory and options. Never fabricate
   provider responses or treat snippets as verified listings. Exa is used only
   with existing authorization and free capacity. Do not ask for approval again
   when an already allowed alternative can proceed.
3. Order: Exa -> ChatGPT Web Search/browser -> Google -> local SearXNG ->
   direct registered-source batches -> local historical SQLite FTS5 search.
   All feasible stages are considered, even if the result target has been met.
   No retries against a denied provider and no hidden proxy or alternate
   account. Exclusions stay bound to the plan. The local CLI cannot call
   ChatGPT-native tools; those stages are skipped unless the controller supplies
   the actual results. Google via the existing SerpApi adapter requires explicit
   permission, a current free-plan/quota check and the active google-jobs row.
4. The controller verifies exact official employer vacancies and applies
   current location, date, salary, language and history gates. Discovery is
   never verification, and cached results are never evidence of current openings.

Use a new private output directory for a new run. Checkpoint files are
atomic and single-writer. A terminal stage is not replayed; a locally
interrupted stage is recorded unavailable rather than blindly retried.
Inspect any orphaned lock before removal. To continue a partial direct listing
in a separately authorized run, use the existing direct source-batch resume
options with its unchanged plan. Do not publish private artifacts.

## Local CLI

With the existing authorized read-only Register service account configured:

```powershell
python -m vacature_ingestion.source_batch --spreadsheet-id YOUR_REGISTER_ID --out-dir PRIVATE_NEW_RUN --provider-chain --public-query "WordPress developer remote Europe" --public-query "WooCommerce developer remote Netherlands"
```

Defaults: 20 direct batches, 32 tasks per batch, 6 pages per task per batch;
an explicit budget can reduce or bound the run. A transient direct-source
failure gets only the existing bounded recovery. Marketplace domains excluded
by the chain are not requested and remain visible in the coverage ledger.
The CLI exits 2 for partial discovery coverage. It is not an application runner.

Optional: an already authorized SearXNG instance on loopback, with its JSON
search API enabled and explicitly allowed upstream engines. Supply
--searxng-port 8888 --searxng-engine ENGINE_NAME. No public instances,
rotation, Google bypass, redirects or retry on access/quota denial.
At most three result pages per query; stop on empty/repeated results.
SearXNG is not installed or started by this repository. See the
[search API](https://docs.searxng.org/dev/search_api.html).
Use --historical-report PRIVATE_PUBLIC_DISCOVERY_REPORT.json to derive an
in-memory FTS5 index of earlier public observations from active sources only.
No extra persistent database is created. See [SQLite FTS5](https://sqlite.org/fts5.html).

## Audit and compatibility

provider-chain.json records completed and pending stages; direct-report.json
records actual registered-source coverage; coverage_report.json combines them
and retains the schema 2.1 three-stage compatibility projection. Its full
provider_chain array records all six stages. All hits are discovery-only;
provider/source failures, capped pagination and skipped sources are explicit.
No claim of full internet coverage, paid provider availability or verified
vacancy count is made. The existing one_pass_vacancies/deep_search_handoff
helpers remain available for legacy callers; do not start a second search
workflow in parallel. Use the existing direct-only mode if rollback is needed.
