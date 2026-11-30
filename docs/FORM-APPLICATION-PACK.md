# Form application pack boundary

`vacature-search` may prepare an application pack (read-only by default) when a canonically verified vacancy uses an official employer/ATS form. This remains caller-owned behavior: `vacature-engine` does not browse forms, answer candidate questions, store personal application data, generate CV prose, create accounts, bypass CAPTCHA, accept consent, sign attestations, or submit applications.

## Output contract

For each form-based vacancy, the caller prepares:

1. **Vacancy name** - exact role title + employer.
2. **Answers to the questions** - in official form order, evidence-bound, short and ready for the user to review/fill.
3. **CV** - the canonical CV by default, tailored only on request or employer requirement.

Only the official canonical employer/ATS form may be used as the question source. Hidden or inaccessible questions must never be guessed.

## Field metadata

For every visible field, preserve the information that changes how the answer must be entered:

- exact question/label and visible help text;
- required vs optional;
- answer type;
- allowed options;
- visible character/word/date/number constraints;
- upload type/size/name/count requirements.

Structured fields must be answered in the accepted structure. Keep normal answers as short as the field allows; do not turn a simple field into a mini cover letter.

## Answer classes

- `verified_factual`: direct from verified candidate evidence or explicit current user input.
- `approved_reuse`: only when the user has explicitly approved the answer for an equivalent question and that approval can be verified from the current conversation or another authorized live source. The retired `ApplicationAnswers` sheet does not exist and must never be silently recreated.
- `evidence_bound_draft`: a concise draft for motivation/experience, using verified candidate facts only.
- `user_confirmation_required`: salary, availability/start date, work authorization/legal declarations, relocation, or other current-state decisions.
- `user_action_only`: privacy/GDPR acknowledgement, e-signature/attestation, CAPTCHA, voluntary demographic/EEO questions, or sensitive choices the user must make personally.
- `manual_assessment`: coding/writing tests, take-home assessments, quizzes, or questions where the employer requires the candidate's own response or prohibits AI-generated answers.

A vacancy requirement is never candidate evidence. Do not invent claims, dates, salary, legal status, eligibility, or experience.

## CV / attachments

User-facing delivery policy:

1. Use DOCX by default.
2. Switch to PDF only when the official form/site explicitly requires PDF or accepts only PDF.
3. Do not switch to PDF merely because the ATS also supports or generally prefers PDF.
4. If the employer prescribes an exact filename, use it exactly. Otherwise use `Andrew_Baeten_Resume.<ext>` when the official flow calls the document `Resume`; otherwise use `Andrew_Baeten_CV.<ext>`.
5. Keep vacancy-bound artifact identity/provenance internal; do not put employer/role/date/version text into the default visible filename.
6. Check supported extension, file size, file count and any upload constraints before readiness.

Keep the CV parser-friendly: simple one-column structure where practical, standard section headings, no photos/graphics/word art, no core content dependent on tables/text boxes, and no essential contact information only in headers/footers. Required extra attachments must be present or readiness is blocked.

## Safety and submission boundary

- Preparation and vacancy discovery remain read-only; no submission by default.
- A separate, explicitly authorized exact application batch may be executed by the owning skill, not this engine, only under live Register Config `application_pack_mode=authorized_batch_submit`, `vacancy_pack_no_auto_send=FALSE` and matching active skills. Authorization covers only the exact role IDs and approved package versions, not future roles or outreach. A policy edit is not batch authorization.
- Recheck official employer/ATS identity, active role, NL eligibility, salary, requirements, history, permitted automation, AI/original-work rules, exact target, actual runtime readiness, field constraints and attachment SHA-256. Test with synthetic data first; do not use a live employer submission as a test.
- Do not bypass login, CAPTCHA, verification, or restricted steps. Never infer consent, sign an attestation or answer unknown personal declarations. Required unresolved fields block that role; continue other authorized roles.
- After complete pre-submit QA, the authorized execution owner may submit once through the official form. Verify actual provider receipt; if outcome is uncertain, mark `submission_unknown` and reconcile before any further action. Never blindly retry.
- Follow explicit employer AI-disclosure/prohibition/original-work instructions before drafting application prose.
- A prepared pack is not an application submission. `submitted`/`applied` requires real provider evidence or explicit user confirmation.

## Readiness QA

A pack is only ready when every visible required field is accounted for with a valid answer or explicit user/manual-action marker; structured answers fit their field type/options/limits; all required files follow naming/format/size instructions; employer AI/original-work rules were checked; spelling/links were reviewed; and no final application action was taken during preparation. Execution readiness additionally requires all required answers resolved, explicit batch authorization and the checks above.

## Runtime ownership

The live `Vacature Register` owns feature switches, source/evidence registry, application state, approved reusable answers, and lifecycle evidence. The Skill owns form interpretation, field-constraint handling, answer drafting, evidence checks, user-action blockers, CV preparation, final pack presentation and separately authorized execution. The engine and CI never send applications.

See `docs/APPLICATION-PACK-BEST-PRACTICES.md` for the online evidence used to validate these defaults.

## Current live Config override (2026-11-08)

Use one verified canonical CV in the official application language by default. A second language or tailored CV is produced only on explicit user request or employer requirement. The visible filename follows current user/Config preference (for example `CV.docx`), not an obsolete fixed filename. Verify actual file contents and format before use.
