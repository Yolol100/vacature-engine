# Registered-first discovery offload (current policy)

## Execution and privacy boundary

The current source_batch CLI requires the live read-only Register and validates the current high-income, salary, NL work-location, 14-day and five-role configuration before starting. It scans registered routes first in bounded batches, preserves pagination checkpoints and never stops because of raw hit count. It does not claim that every registered provider has complete listing coverage. A trusted controller can call routes_for and run_batch after its own fresh authorized Register read; a local JSON file alone is not source authorization.

Then run vacature_ingestion.current_discovery as a private, on-demand helper. Its plan, prepare and hydrate commands each accept --input and --out paths. The plan input contains report (current registered coverage_report), reviewed_role_urls (already verified by the owning specialist), registered_phase_closed (explicit decision), documented_gaps (source-ID to actual reason), today (ISO date), and optional target, max_age, round_index. It emits four public query requests per round only when the verified target is unmet and registered review/gaps are accounted for. A round limit is not proof of internet exhaustion. Exa publication dates are hints only. Use Exa only with proven free entitlement and a hard no-charge route, otherwise authorized ChatGPT web/browser. No paid API, account creation or retired Google/SearXNG route is enabled.

The prepare input is hits (title/url/employer/publishedDate, optional employer), registered_role_urls, prior_role_urls, seen_external_urls and optional blocked_route_prefixes. Pass prior role identities from the private cross-run history, including mailbox reconciliation; never publish that history. The engine normalizes exact role IDs, ATS application aliases and tracking URL variants, excludes known and blocked routes, and emits a discovery-only worklist. Weak employer/title aliases still require private history review.

The hydrate input is queue (the exact prepare output queue), approved_urls (exact URLs whose automated public read is permitted by the trusted controller), today and optional max_age/max_reads. It reads up to 60 exact role detail pages using existing PublicReader (robots, public DNS pinned to TLS, host throttling, response cap, no redirects/cookies/writes). Structured date/location/salary hints are extracted once. No structured hint, HTTP success, provider result or missing datum can establish a verified role. Verify independent employer ownership, visible facts, current hiring from NL, guaranteed actual monthly salary and candidate fit before ranking. Outside-register sources are not automatically promoted. Do not replay an uncertain/denied action; keep unresolved results and cursors.

## Research and implementation decisions

- Official Greenhouse and Lever public job listing APIs first: https://docs.greenhouse.io/job-board and https://github.com/lever/postings-api . Greenhouse first_published and updated_at are different facts.
- Schema.org JobPosting evidence: https://developers.google.com/search/docs/appearance/structured-data/job-posting . Use datePosted, not indexed or changed date; structured data is corroborative, not sufficient.
- Page-refresh research: https://doi.org/10.1145/958942.958945 . Reuse per-run checkpoint and deduplicated exact role reads; no claim of cross-run freshness cache.
- Scrapy AutoThrottle and robots: https://docs.scrapy.org/en/latest/topics/autothrottle.html and https://datatracker.ietf.org/doc/html/rfc9309 . Existing conservative per-host throttling, denial and cursor guards remain; no new broad crawler or proxy.
- Exa: https://exa.ai/pricing . A advertised free tier is not proof of an account's remaining credits or zero-charge execution.
- GitHub: https://docs.github.com/en/actions/concepts/billing-and-usage and https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features . Standard public runners can test this repository's code; do not turn Actions into an unrestricted hosting service. Use synthetic fixtures in public CI, keep live private snapshots, CV, mailbox data and results in a trusted runtime. The existing repo remains public; no live-hosted workflow, secret or schedule is activated by this change.

Metrics for a later real run: registered unique source IDs accounted for, actual listing pagination completeness, exact unique roles before/after history suppression, detail requests and blockers, verified count, provider round evidence, wall time and actual token/cost where available. Do not invent a percentage saved.

## Acceptance

Existing final_review and current_search_policy remain ranking authority. External details are supplemental private evidence, not a bypass of registered ATS source ownership. The specialist validates external roles with the current skill report validator. Registered and external phases are separate from the final review, and user-visible shortlist counts only verified roles.
