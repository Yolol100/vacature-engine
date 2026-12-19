# Review-only policy proposal (not production)

Owner: vacancy-search. Canonical live policy: Google Sheets Vacature Register / Config. This branch is a proposed policy adapter and tests, not an activated release.

- Window for this 2026-12-19 batch: 2026-11-21 through 2026-12-19 inclusive (28-day policy). Future runs must derive dates from the actual search date.
- Marketplace exclusion: reuse `ingestion/src/vacature_ingestion/source_batch.py:is_marketplace` and MARKETPLACES. Do not duplicate domain inventory.
- Exclude targeted low-wage-country roles and clearly-too-low wage only with explicit evidence. Neither has a numeric threshold defined here; upstream reviewer must provide evidence-backed flags.
- Unknown salary: `SALARY_UNKNOWN`, not fabricated or automatically rejected.
- Employer eligibility, publication date, current official apply route, WordPress centrality: first-party proof required. Reject unconfirmed claims from final output.
- Register is sole authority for prior applications; the adapter receives role-specific prior IDs and never writes the Register.
- `dry_run_handoff` creates only simulated draft and follow-up records; send is always false.
- n8n remains inactive and is not an authorization mechanism; actual review receipts and webhook authentication require separate verification.

## Conflicts requiring an approved migration

Current live Config: `max_posting_age_days=14`, `min_monthly_salary_eur=3000`, `vacancy_require_verified_salary_for_final=TRUE`, and related salary gate. The EUR 3000 floor was present in earlier user-selected criteria but the latest explicit instruction supersedes it for this search. This review-only change set does NOT modify those production values. The current production engine in `src/vacature_engine/current_search_policy.py`, `src/vacature_engine/simple.py`, `ingestion/src/vacature_ingestion/current_discovery.py`, and `ingestion/src/vacature_ingestion/final_review.py` still enforces them. Do not deploy the adapter alone.

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]