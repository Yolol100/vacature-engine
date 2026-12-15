# Fast decision contract

Purpose: keep normal vacancy runs fast without moving source policy into the repository.

## One decision path

`Live Config and history -> data-first acquisition -> exact-role dedupe -> official verification and private review -> verified ranking -> compact output`

The [current provider contract](../ingestion/docs/PROVIDER-CHAIN.md) governs new searches; the former registry fast lane is historical only. The live Register owns policy, history and candidate evidence. The reviewed technical catalog and authorized per-run ATS bindings determine acquisition. Finish the planned tasks within their documented limits; then review exact unique roles once and use the existing authorized external fallback only when the verified target is unmet. No repeated scan just to raise historical pagination completeness. The existing engine validates and ranks verified handoffs; it does not own candidate facts, application state or user-facing prose.

## Compact user result

The normal caller output is limited to:
`title, employer, fit reason, direct official URL, date, salary status, discovery source`.

Extra provenance remains internal unless it changes a decision or explains a warning/blocker.

## Safety

Early blockers should stop downstream work. No layer may weaken remote/geography/language/target-role-family/authenticity/evidence gates to fill the requested result count. The live Register defines the accepted target role families; the engine only validates membership.

## Register integrity boundary

Before normalized production candidates reach `vacature_engine`, the caller must exclude live-configured nonproduction IDs (for example `test:` and `history:`) and preserve Register referential integrity. Production vacancy IDs must be unique; production Applications/JobSnapshots must resolve to a Vacatures anchor; and non-empty historical `last_run_id` values must resolve to Runs or a neutral recovery stub. Recovery stubs preserve provenance only and must never invent metrics or success.

Preparation-only application states are caller-owned and never count as submitted/outcome states. Legacy status aliases may be normalized at read/metrics time without rewriting historical evidence.
