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


---

## Policy v3 proposal — 2026-12-20 (STAGED, NOT APPLIED)

Andrew's new decision changes only the remote-country rule: fully remote roles can be anywhere; a named applicant-country restriction is recorded exactly and does not itself fail the role. Hybrid/office/on-site still fail. All other filters remain in force, including original official datePosted on/after 2026-11-22, WordPress central, direct application/current opening, regular employment, marketplace exclusion, duplicate/already-submitted exclusion, and explicit low-wage-targeting/clearly-too-low-pay exclusions. Unknown salary is recorded as `SALARY_UNKNOWN`.

Proposed Config values: `policy_version=andrew-2026-12-20-v3`, `vacancy_policy_revision=andrew-2026-12-20-v3`, `allowed_work_locations=REMOTE_GENERAL`, `vacancy_allowed_employer_regions=rich_america_canada_europe`, `vacancy_income_classification_id=world_bank_fy2027`, `min_monthly_salary_eur=0`, `vacancy_require_verified_salary_for_final=FALSE`, `vacancy_salary_qualification=evidence_based_low_wage_exclusion; SALARY_UNKNOWN_separate; no_undocumented_numeric_floor`. The employer-region scope must change to `rich_america_canada_europe` for v3 while retaining the existing classification ID and explicit low-wage-targeted-offshore checks. Record structured `applicantLocationRequirements` plus the exact visible restriction; use `not stated` only after inspecting the official role page. The numeric 3000 value is not a minimum under the user-approved v2/v3 policy.

**Not applied to live Config:** changing the authoritative Config would activate production policy. This task explicitly forbids production activation. The v3 engine and source-query changes are staged in a draft PR; the live Config and installed skill remain unchanged pending safe approval/merge.
