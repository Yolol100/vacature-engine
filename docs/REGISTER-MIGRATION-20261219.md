# Proposed Register Config migration (NOT APPLIED)

Sheet: Vacature Register, tab Config, columns A=key, B=value. Resolve rows by key before applying; do not assume fixed row indices.

| Key | Observed current | Proposed | Reason |
| --- | --- | --- | --- |
| max_posting_age_days | 14 | 28 | Four-week window; calculate relative to actual search date |
| min_monthly_salary_eur | 3000 | 0 | Legacy field compatibility only; zero is NOT a minimum salary preference |
| vacancy_require_verified_salary_for_final | TRUE | FALSE | Permit SALARY_UNKNOWN as a label |
| vacancy_salary_qualification | verified_actual_monthly_eur_gte_3000_required; below_floor_exclude; unknown_or_unconfirmed_pending_salary_not_counted; convert_currency_and_actual_contract_hours | evidence_based_low_wage_exclusion; SALARY_UNKNOWN_separate; no_undocumented_numeric_floor | Explicit new owner instruction |
| vacancy_external_browser_fallback_age_days | 14 | 28 | Same window across search routes |
| vacancy_policy_revision | absent | andrew-2026-12-19-v2 | Opt-in revision gate for future approved rollout |

Keep excluded hiring markets and marketplace exclusion active. Do not set low-wage status from salary unknown or country alone without verified evidence. The previous EUR 3000 preference existed in the prior policy; this is a requested supersession, not a claim that it was invented. Rollout requires versioned migration, full regression and rollback. No live Sheet update in this change set.

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]