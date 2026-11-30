# Source coverage and on-demand search rounds

The live Vacature Register is authoritative for active source IDs and
application lifecycle. scripts/source_coverage.py classifies every Register
row; it does not plan web queries, call providers or claim a source was visited.

## Controller provider order

1. Exa, only while the free account/capacity remains available.
2. ChatGPT Web search/open/click.
3. Supported browser inspection for remaining pages and exact employer/ATS
   evidence.
4. Registered employer-owned sites, ATS tenants, public APIs and RSS feeds.
5. Local historical index for deduplication and recovery only.

Google Search, SerpApi and SearXNG are retired. The historical google-jobs
Register row is reported as retired_provider; do not mutate the Register
without separate authorization. It is excluded from the searchable-source
coverage denominator and source-health proposals.

## Coverage semantics

- public_adapter: a current registered adapter is configured.
- public_page_fallback: a safe public URL can be checked directly.
- retired_provider: deliberately removed from the search chain.
- missing_safe_public_site: no permitted public route is available.
- non_vacancy_evidence: application evidence, not a vacancy source.
- excluded_inactive: source is retired or consolidated in the Register.

A successful adapter request is not proof that every relevant listing page was
exhausted. A public landing-page response is not a complete listing scan.
Only exact official role pages and verified pagination can count as
checked_content. Unavailable/blocked/not-reached states remain explicit.

## Safety and persistence

Runs are on-demand only. Exa credit exhaustion must not trigger a paid request.
Do not bypass robots, login, CAPTCHA, quota or source restrictions. Do not
repeat completed or ambiguous in-flight requests. Preserve checkpoints and
partial evidence; never infer a zero-result source from a failed request.

The engine does not write source health, application history or candidate
records to Google Sheets. It produces read-only proposals for human comparison.
No application is sent by discovery code.
