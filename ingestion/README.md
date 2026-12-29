# Vacancy Ingestion — Read-Only Source Adapters

This independent Python package retrieves public employer, ATS, API,
RSS and JobPosting data **only when explicitly requested**.

## Boundaries

New searches use the single [current five-step route](../docs/GITHUB-PUBLIC-ROUTE.md), with Webactueel Workflow as controller and Muse as register and policy owner. Public ingestion supplies discovery evidence, not suitability decisions or private history. The [old data-first plan](docs/PROVIDER-CHAIN.md), pure adapters and legacy technical receipt readers remain available for compatibility and explicitly authorized maintenance only. They are not a second normal search entrypoint. No Register writes by public ingestion, automatic application, background work or paid API.

## Packages and tests

- `src/vacature_ingestion/adapters/`: provider-specific public adapters.
- `src/vacature_ingestion/ats_resolver.py`: URL-to-ATS hints, not employer proof.
- `src/vacature_ingestion/runner.py`: safe snapshots and observation history.
- `cli.py`: bounded, explicitly invoked technical commands.
- `tests/`: offline unit, security and regression tests.

The deterministic scoring and eligibility engine lives separately in the
repository root package `src/vacature_engine/`.

## Historical and standby routes

Use the reviewed sources and permitted search legs documented in the [current route](../docs/GITHUB-PUBLIC-ROUTE.md); historical adapter availability is not live authorization. Preserve historical fixtures, observations and standby VPS components for maintenance or rollback until the documented cutover conditions are proven.
