# Private Freehire catalogue MCP candidate

This branch adds a separate, unmounted native Go MCP handler. The existing mixed
account MCP, production router, existing vacancy connector, Register and archive
are unchanged. The candidate exposes exactly search_jobs, get_job, and
check_jobs_open. No account or write tools are registered. No public port or
new service is provisioned.

The existing private owner gateway must validate its owner credential on each
request and supply the current Register posting-age policy after validating the
full Config. Do not implement authorization using an incoming identity header.
Do not enable the route until the existing egress gates, private history,
controller's six REST searches, page receipts, deduplication and independent
specialist review are proven end-to-end on this exact revision. The catalogue
tools are a supplementary discovery interface, not a substitute for the
controller's REST JobSearchPage input or the final review.

The three tool outputs are always marked discovery_only, verified_count=0 and
final_score_authorized=false. Provider salary, posting date, geography and
liveness are not official verification. The existing manual-only constraints
remain unchanged. No scheduler or automatic application is enabled.

Before activation: test the candidate through the private authenticated MCP
transport, reject unauthenticated and unknown tools, verify the authoritative
Register criteria and history against the existing controller, and verify
rollback. Obtain explicit approval for production changes. Keep the old engine
available until a complete end-to-end acceptance test succeeds.

## Optional personal guest API input

The hosted guest API can return native JobSearchPage JSON with an empty original
URL and a Freehire navigation redirect. The controller now separates Freehire
navigation links from external role URL hints. A guest-only observation requires
independent official role lookup and private history comparison; no redirect is
unwrapped to obtain restricted fields. Native original role URL hints and exact
history exclusion remain unchanged. This is a manual import into the existing
controller, not a new live scanner, network grant, credential, commercial
licence, persistent hosted data store, or production release.

The guest API is limited to personal/non-commercial use, per
https://freehire.me/docs/api. No paid endpoint, plan or restricted original-link
API is used. The live route continues to require the existing source authorization
and exact fixed plan/report compatibility; the new hosted source must not be
added to the production egress allowlist by this candidate.

## 2026-12-14 complementary source coverage

The four suggested alternative boards (Himalayas, Jobicy, Arbeitnow, Remotive)
are already registered Freehire adapters and exist in the retained acquisition
code. A fresh offline plan from the released b4040243 runtime (synthetic policy,
no network) still has 25 sources / 41 routes; Himalayas and Jobicy each have
five routes, WordPress Jobs six, TrulyRemoteWork one. Arbeitnow and Remotive
are not active. WordPress Jobs and TrulyRemoteWork have no corresponding
native adapter identified in the pinned Freehire candidate. Do not discard
their authorized existing direct feeds.

Bounded public, manual WordPress probes (not a new scanner; December 14):
Freehire 30/30 records with no exposed original URL; Himalayas 20 of 29
reported (NL filter), including a recent Hivex title/company not found in
that Freehire query, but already covered by the retained Himalayas route;
Jobicy 4 records, listed eligibility Mexico/Philippines/UK; Arbeitnow 300
first-page rows, one WordPress text hit explicitly non-remote; Remotive 12
records, two WP text hits (one office assistant, one older Americas listing).
No definitive eligible roles. Additional absent native providers:
RemoteJobs.org NL known eligibility 0; possible eligibility first page
20/26 with no recent materially suitable role established; Really Remote
worldwide design 44/44 and engineering first 100/479, no WP text hits;
Remoshift NL since Nov 30 returned 0; DevRemotely WP feed 11, none with a
date within the 14-day window (two malformed 1970 dates). Do not activate
these extra sources merely because they have free API endpoints. RemoWork
RSS, Remote Landers and other untested feeds remain research-only.

The offline combine action now retains the original hash-bound 2.1
registered discovery report alongside the existing Freehire imports, preserving
all original source receipts and provisional observations, including the
WordPress Jobs and TrulyRemoteWork gaps. Shared exact URL hints are flagged
without merging facts or dropping any direct source row. Guest navigation
links cannot establish employer identity. A fresh authorized primary report,
private history, independent official employer review, and existing specialist
validation remain required. No second scanner, new egress grant, private
history export, or release of the unified engine is implied by this addition.

## 2026-12-14 targeted search and review candidate

A bounded public API comparison (same NL/EU/global remote, 14-day window) showed 910 results for the unquoted Advanced Custom Fields query, one for its quoted phrase, and nine results for the native title-scoped group, all with WordPress ecosystem terms in the title. The alternate title group returned zero and the focused material-phrase group returned nine. A skill-facet experiment reported ignored WooCommerce/Elementor/Gutenberg values; do not use that facet as a hard filter. No sample is a verified vacancy. Use the supported title: and quoted/OR syntax, without assuming ignored filters narrow search. Source: https://freehire.me/docs/api and the pinned internal/search/search/query_syntax.go and query_params.go.

The opt-in targeted plan prioritizes precise title groups, exact phrase and material-task variants, retains the five broad single-term fallbacks, and caps each query at 100 records (20 per page). Legacy plan remains compatible. Coverage stays partial. The controller normalizes visible HTML using the retained listing_text implementation and prioritizes explicit technical titles or material tasks; ambiguous observations stay local, and a pay hint never certifies salary. It groups transitive exact URL/ATS role identity hints without merging different employers, regional ATS namespaces, generic URLs or guest redirect links; weak same-company/title matches remain flags. Original direct-source report and duplicate provider observations are preserved, no facts blended. Review queue uses one official review per exact group and tracks private prior URL hints. Dynamic employer discovery and independent official salary verification remain the existing specialist process; no automated speculative fetch. Production worker's fixed terms require a separately tested scoped update; no production deployment, egress change, or new tool privilege is implied by this branch.
