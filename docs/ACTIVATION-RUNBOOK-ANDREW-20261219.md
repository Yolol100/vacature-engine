# Review-only activation runbook — not executed

Owner approval required before ANY production mutation. Source of truth: Vacature Register Config; all other components must consume the versioned policy. Current workflow CwGyox1PUASI0Vbg is inactive and its Search Request webhook has authentication=none. Never publish in that state.

1. Review branch diff and full Python + Node acceptance; approve only if no real outbound sends, marketplace bypass or unverified vacancy promotions.
2. In a nonproduction n8n copy, set webhook authentication to a supported header credential, stored only in n8n credentials/secret manager; never in workflow code, logs, or report.
3. Require a signed/authenticated origin, strict run-ID, report hash bound to the actual immutable reviewed report (not merely 64 hex characters), review_complete, count, and durable atomic one-time run-ID claim with TTL. Reject missing token, invalid digest, duplicate/replay, unfinished review, count mismatch and mismatched report provenance. Never log token/header.
4. Test negative cases plus real SearXNG response in isolated environment; no application/send capability in the workflow. Keep request rate, timeout, SSRF, local-only transport, and provenance controls.
5. Prepare migration by Config key lookup (not hard-coded row numbers): max_posting_age_days=28; min_monthly_salary_eur=0 as compatibility sentinel only; vacancy_require_verified_salary_for_final=FALSE; vacancy_external_browser_fallback_age_days=28; vacancy_policy_revision=andrew-2026-12-19-v2; update vacancy_salary_qualification to evidence-based exclusion and SALARY_UNKNOWN; preserve exclude_freelance_marketplaces=TRUE and existing geography requirements. Reconcile all other 14-day policy keys before activation.
6. Create a backup of prior Config values and active worker release, then apply reviewed migration and deploy through existing owner-gated release process only after Andrew's approval. Read back all keys and release SHA. Never edit active worker directly.
7. Enable secured n8n workflow only after authenticated source and durable replay guard are proven. Test one reviewed synthetic receipt and one under-target result with no application side effects.
8. Rollback: deactivate workflow, restore prior Config values from backup, restore previous worker release via owner-gated rollback, invalidate webhook credential, verify no queued search or send, and record readback.

Approval checklist: [ ] GitHub PR reviewed; [ ] full regression; [ ] exact register diff approved; [ ] authenticated webhook and replay persistence; [ ] reviewed report signature/provenance; [ ] rollback proven; [ ] Andrew explicitly authorizes production.

This document is a proposed runbook only. No production changes authorized.

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]