# Exhaustive mode: a wider board without a wider verification budget

The actual on-demand caller used an 80-row observation cap for Greenhouse
even when the configured board supported a larger list and exhaustive
mode was requested. A GitLab-sized offline run used the checked-in employer
spec and one simulated provider list response with 252 rows and a matching
total. A known role at position 251 never reached evaluation before the
change. It reaches evaluation after the change, and all 252 rows normalize.

Only exhaustive mode on the existing Greenhouse list path uses a higher
observation ceiling (at most 400, respecting any lower source cap). It does
not add list requests or raise the existing detail-enrichment budget.
A board at the cap remains incomplete by the adapter's conservative rule.
These are replay results, not a fresh count for GitLab.

A second regression ran the evaluator twice with the same caches: two
discovery-to-ATS attempts used a budget of two; adding a direct ATS candidate
previously triggered a third check. A shared budget now gates direct,
parallel, and fallback branches. In the regression the third candidate
remains deferred rather than being promoted or checked over budget.

Scope still open: the global candidate review ceiling and official check
limit can defer the same roles on independent reruns. No durable candidate
cursor or cross-run verification state was added. Live response parity,
whole-workflow latency, and eligibility/alert delivery were not verified.
Main, the Register, and production notifications were not changed.

Validation: 332 engine/CLI tests, 336 ingestion tests and 36 review tests passed.
