# On-demand provider chain (legacy compatibility)

For the current high-income / NL / verified-salary policy, the authoritative
path is [registered-first discovery](../../docs/REGISTERED-FIRST-DISCOVERY-OFFLOAD.md).
The current `source_batch` CLI rejects provider-chain mode and delegates to
`registered_plan` and `registered_scan`. External discovery takes place only
after registered review and gap accounting, when the verified target is unmet.
Use the executing vacature-search skill's authorized ChatGPT web/browser route.
The order and CLI example below describe legacy compatibility only, not the
current search policy or authorization for a second controller, schedule or scan.

The current Register, Config and executing vacature-search workflow remain
authoritative. No new service, paid subscription, schedule, Register write,
or application submission is needed.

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
3. Order: Exa -> ChatGPT Web Search/browser -> direct registered-source
   batches -> local historical SQLite FTS5 discovery. Google/SerpApi and SearXNG
   are retired; their old stage slots are inert compatibility markers with
   not_reached/retired_by_user. Legacy flags cannot reactivate them. No MSI is
   required for the controller's online work; a failed route does not prevent
   other permitted routes. All feasible sources are considered regardless of
   the result target; no retry against a denied provider or hidden proxy.
   Local CLI cannot call ChatGPT-native tools and cannot prove online coverage.
4. The controller verifies exact official employer vacancies and applies
   current location, date, salary, language and history gates. Discovery is
   never verification, and cached results are never evidence of current openings.

Use a new private output directory for a new run. Checkpoint files are
atomic and single-writer. A terminal stage is not replayed. If a previously
pending external stage is resumed without its response, mark it unavailable
(interrupted, no replay) and advance to the next eligible stage. A late
response for an already closed stage is rejected.
A shared transient DNS failure on at least three distinct attempted hosts, with no successful pages or other outcomes, ends the direct route for that run; untouched sources remain not reached and the controller may use permitted online routes. A direct stage with an exact saved checkpoint keeps completed pages and can
use the remaining reserved batch budget. An ambiguous in-flight request is
not replayed. First attempts take priority over extra pages or retries.
An orphaned writer lock requires inspection, never automatic deletion. Do not publish private artifacts.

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

Historical SearXNG and SerpApi parser/adapter fixtures are retained for regression and receipt compatibility only; do not execute them for new vacancy searches.

RemoteJobs is capped at two pages (at most 100 records) per query, independent
of the controller batch budget. Each response is capped at its requested
50-record page size, the first-page total is pinned, and record IDs must remain
unique across both pages. With page_cap=1, the first page remains resumable
once so the second permitted page can be fetched; after page two the provider
cap is terminal. A legacy one-page checkpoint with a pinned total but no saved
record-ID ledger is re-read once within the selected task's request budget
and resumed only when its body hash, page key, record count, cursor and total
exactly match the saved page. A one-request batch may therefore need a separate
migration batch. Missing totals,
changed pages, or unverifiable legacy checkpoints are terminalized without
continuing the query.
Use --historical-report PRIVATE_PUBLIC_DISCOVERY_REPORT.json to derive an
in-memory FTS5 index of earlier public observations from active sources only.
The resolved report paths and content SHA-256 digests are pinned to the run;
a changed report requires a new run and is rechecked before indexing.
No extra persistent database is created. See [SQLite FTS5](https://sqlite.org/fts5.html).

## Audit and compatibility

provider-chain.json records completed and pending stages; direct-report.json
records actual registered-source coverage; coverage_report.json combines them
and retains the schema 2.1 three-stage compatibility projection. Its full
provider_chain array records all six stages. Direct-only reports leave
connector stages not reached; direct-source reads are not browser evidence.
Historical provider receipts retain result URLs separately from actually visited URLs. Decoded structured credential keys (including
OAuth, API-key and signed-URL aliases) are rejected before requests. Public-feed
job links must match one shared registered-provider host contract; historical
imports recheck that attribution by registered source ID, including serialized
chain reports, and any provider-supported apply hint. Nested credential keys
are rejected; generic filter/search and structured job-category or pagination
links are not source-bound vacancy candidates. The query
parser is field-bounded and strictly decodes keys, following Python
[parse_qsl guidance](https://docs.python.org/3/library/urllib.parse.html#urllib.parse.parse_qsl)
and the [OAuth 2.0 Security BCP](https://www.rfc-editor.org/rfc/rfc9700.html)
on credentials in URI query parameters. All hits are discovery-only;
provider/source failures, capped pagination and skipped sources are explicit.
No claim of full internet coverage, paid provider availability or verified
vacancy count is made. The existing one_pass_vacancies/deep_search_handoff
helpers remain available for legacy callers; do not start a second search
workflow in parallel. Use the existing direct-only mode if rollback is needed.
