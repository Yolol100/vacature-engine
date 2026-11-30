# Vacancy discovery provider chain

## Ownership and order

The user-facing vacancy-search controller owns one on-demand search run.
The live Google Sheets Vacature Register owns source policy, application
history, feedback and lifecycle. This repository is a deterministic ingestion
and ranking helper; it is not a scheduler or a second policy owner.

The controller uses these routes in order:

1. Exa search and text extraction, only while free capacity is available.
2. ChatGPT Web search/open/click and supported browser inspection.
3. Registered employer-owned career pages and exact ATS tenants.
4. Registered public APIs, RSS feeds and job-board adapters.
5. The local historical discovery index as a deduplication/recovery aid.

Exa and ChatGPT Web are external controller tools; this repository does not
pretend to execute them. The local engine only reads the current Register,
runs its allowlisted ATS/feed adapters, and inspects permitted public source
pages in bounded batches. A page reachability check is not a complete listing
scan, and a discovered link is not a verified vacancy.

## Retired providers

Google Search, SerpApi and SearXNG are removed from the search chain. No API
key, account/quota request, local proxy or alternate Google wrapper is used.
The google-jobs row can remain in the historical/live Register until a
separately authorized Register update; code marks it retired_provider and
never routes it or updates its source health.

The old SerpApi adapter module has been removed. Provider-neutral URL safety remains in the ingestion package; historical SerpApi metadata is read-only.
Old Google snippets are not official role evidence and cannot update or close
an employer-owned job.

## Source access and safety

- Every employer/ATS/API/RSS route must be active in the current Register.
- Shared ATS requests require all configured employer-specific Register IDs.
- Public page reads use HTTPS, public DNS, robots checks, bounded response
  sizes, no cookies, no credentials, no redirects and no writes.
- Access denial, rate limits, CAPTCHA, login, DNS/TLS errors and robots refusal
  are recorded as blocked/unavailable. No bypass or blind retry is permitted.
- Each source/request is checkpointed. Interrupted in-flight requests are not
  automatically replayed; completed pages and candidates remain recoverable.
- Direct adapter failures consume their reserved attempt and do not trigger
  provider rotation, paid search or repeated retries.
- Public discovery remains unverified until the exact official employer/ATS
  role, publication date, remote eligibility, salary and application form are
  checked against current criteria and the application history.

## Execution boundaries

No scheduled worker, background queue, mailbox mutation, application send,
Register write or production deployment is included. The engine writes only
temporary local SQLite/checkpoint/report artifacts for an explicitly requested
run. The controller reads the Register through its authorized read-only route.
