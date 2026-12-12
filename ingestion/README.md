# Vacancy Ingestion — Read-Only Source Adapters

This independent Python package retrieves public employer, ATS, API,
RSS and JobPosting data **only when explicitly requested**.

## Boundaries

New searches use the [data-first plan](docs/PROVIDER-CHAIN.md) with live
Config, a compact reviewed data-source catalog and optional current reviewed
ATS bindings. Do not read Bronnen for the primary acquisition plan.
Existing pure adapters and legacy technical receipt readers remain available
for compatibility and explicitly authorized maintenance only. They are not a
second normal search entrypoint. The specialist verifies exact official
role facts and uses the original private history and candidate evidence.
No Register writes, automatic application, background work or paid API.

## Packages and tests

- `src/vacature_ingestion/adapters/`: provider-specific public adapters.
- `src/vacature_ingestion/ats_resolver.py`: URL-to-ATS hints, not employer proof.
- `src/vacature_ingestion/runner.py`: safe snapshots and observation history.
- `cli.py`: bounded, explicitly invoked technical commands.
- `tests/`: offline unit, security and regression tests.

The deterministic scoring and eligibility engine lives separately in the
repository root package `src/vacature_engine/`.

## Retired routes

Working Nomads, RemoteJobs, old HTML catalog scanning, Google/SerpApi and
SearXNG are not part of the new primary plan. Historical adapter fixtures
and observations may be read offline; no live authorization follows.
