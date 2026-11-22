# Vacancy Ingestion — Read-Only Source Adapters

This independent Python package retrieves public employer, ATS, API,
RSS and JobPosting data **only when explicitly requested**.

## Boundaries

1. Read current `Config` and the active `Bronnen` entries in the existing
   Vacature Register before acquisition. A registry access failure blocks scans.
2. Use permitted public source adapters. The repository's static
   `source-specs.*.json` are configuration *examples*, not a source registry.
3. Normalize observations without asserting vacancy authenticity, first
   publication date, language eligibility or candidate suitability.
4. The `vacature-search` skill verifies the actual role on the employer's
   official page and compares strong vacancy IDs with the Register.
5. Never write to the Register, send messages or apply automatically.
6. Technical `ingest` and `ingest-many` commands require `--spreadsheet-id`
   and read-only access to live `Bronnen`. Every requested provider and
   employer-bound source must be active. Partial approval, missing credentials
   and duplicate source IDs stop before HTTP fetches or SQLite state changes.

The local SQLite store is temporary technical state for explicit runs;
it is **not** an authoritative application or vacancy database.

## Packages and tests

- `src/vacature_ingestion/adapters/`: provider-specific public adapters.
- `src/vacature_ingestion/ats_resolver.py`: URL-to-ATS hints, not employer proof.
- `src/vacature_ingestion/runner.py`: safe snapshots and observation history.
- `cli.py`: bounded, explicitly invoked technical commands.
- `tests/`: offline unit, security and regression tests.

The deterministic scoring and eligibility engine lives separately in the
repository root package `src/vacature_engine/`.

## Bounded Working Nomads source

The active `working-nomads` registry ID can use the existing `publicfeeds`
adapter against its fixed public `/api/exposed_jobs/` endpoint. The feed is
an observed, bounded subset, **not** a complete employer or job catalog.
Only board-hosted job/go URLs are accepted. The provider's `pub_date`
remains metadata, not an independently verified employer posting date.
`remote` and `apply_url` remain unknown until the specialist validates
the exact official vacancy. GitHub never schedules this adapter.

Remote Jobs/Remote.com is scheduled to close on 30 November 2026. A bounded
on-demand inspection of `jobs.remote.com` may use the existing `jsonld`
adapter with approved current detail URLs, but does not justify a permanent
provider-specific scraper or source closure before official confirmation.

## Optional free Google discovery

The `serpapi_google` adapter retrieves organic Google results through a
**verified free SerpApi plan**; the key never belongs in code or committed
configuration. Only the registered `google-jobs` discovery source is allowed.
Search hits are *not* final verified vacancies and are never complete
snapshots for vacancy closure.

Only explicitly requested, on-demand Google/ATS/feed discovery is permitted.
The live Register's `ingestion_schedule=on_demand_chatgpt_only` is authoritative.
GitHub Actions runs offline tests, not scheduled searches or public workers.
A validated zero-price SerpApi account and adequate free quota are required
before a Google request. Every hit still needs official employer/ATS verification.
No credentials or private evidence may be committed or published.


See [FREE-GOOGLE-DISCOVERY.md](docs/FREE-GOOGLE-DISCOVERY.md).
See [BOARD-TO-ATS-VERIFICATION.md](docs/BOARD-TO-ATS-VERIFICATION.md) for bounded board-to-first-party checks and Himalayas API rules.
