# Historical registered-first discovery evidence

**Superseded for new searches by [API/ATS/feed-first discovery](../ingestion/docs/PROVIDER-CHAIN.md).** The sections below record prior implementation and tests, not the current primary execution procedure. No historical route may be automatically reactivated.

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

## Connector-first recovery for registered source gaps

The registered report exposes a per-source `controller_recovery` recommendation and aggregate `controller_recovery_counts`. These are planning metadata only: no source status, pagination, candidate count, or network evidence is promoted. Finish the existing batches and inspect saved content/cursors first. A refusal (including changed DNS pin) never grants another provider permission to replay the same route. Unmapped ATS sources require exact employer/tenant evidence. The owner must independently check access and reverify the exact employer and original role dates before following a browser hint. A shared group careers site is not an employer identity. No automatic fetch, added API key, Register change, or NovaCloud egress expansion is implied.

Public first-party route evidence: https://automattic.com/work-with-us/jobs/ ; https://wpengine.com/careers (links to its Workday board); https://wp-media.me/ (links to the shared Global SaaS Teamtailor site); https://saasglobal.teamtailor.com/jobs ; https://yoast.com/about-us/ (links to vacancies); https://wpmudev.com/careers/ ; https://onthegosystems.com/jobs/ ; https://sitecare.com/careers/ ; https://brainstormforce.com/join/ . These fixed hints require matching active Register IDs and exact registered URLs. They must be rechecked for current ownership/availability; they do not certify live roles or complete coverage.

## Acceptance

Existing final_review and current_search_policy remain ranking authority. External details are supplemental private evidence, not a bypass of registered ATS source ownership. The specialist validates external roles with the current skill report validator. Registered and external phases are separate from the final review, and user-visible shortlist counts only verified roles.

## Optional overlapped specialist review

A trusted private caller may invoke `registered_scan_with_review(plan, directory, review_candidate=..., prior_role_urls=...)`. It submits exact role URLs from saved batch reports to a single independent review worker while registered discovery continues. The existing default scan and source coverage remain unchanged. Provide a bounded, authorized read-only callback with independent state and provider limits; do not use the callback to initiate external discovery, write the Register, submit applications, or call a ChatGPT-native tool from an unsupported runtime. Exact history/role identities are deduplicated; generic URLs and queue-cap overflow remain in the final discovery report for specialist review. Callback exceptions remain provisional review errors. Results are returned privately and never counted as verified by the engine. Reconcile late source attribution and evidence against the final discovery report, apply every current policy gate, then perform the required external phase if necessary. No claim of live performance until equivalent real search runs have been measured.

### NoDesk listing dates

For the exact active `nodesk-wordpress` listing, recover the visible card's machine-readable date from the same unambiguous role card. Dates are provider hints, not employer publication or proof that a role is open. Retain every original candidate and unchanged coverage. Both observed white cards and indigo archive-style cards use the same exact role/date binding. Colour is not proof of expiry. Missing, invalid or conflicting dates remain unknown; no extra role-page request, permanent blacklist or extra network permission is introduced.

### Official career card evidence

The exact active WPRiders and Pressable careers URLs now recognize their observed visible role-card structures and same-origin role paths, even when titles are outside WordPress. This is listing-content evidence only, not complete pagination or eligibility. Existing WordPress candidate filtering remains in place; no role-page request is added. Hidden, ambiguous and mismatched cards do not supply this evidence. Melapress and Beaver Builder's explicit no-open-position declarations are recorded as provisional observations, never complete coverage or permanent exclusion. Rank Math's shared official hiring page is a controller review hint, not an individual role URL or verified original date. Recheck each observation in subsequent runs.

### Batched source-card profiles

The existing source-card parser uses declarative exact-URL profiles with same-origin role paths, observed card/container and title structure, visible content, and explicit status markers where required. The additional profiles cover Multidots, Zen WP (two specific support role paths), Authentic Jobs, WP Career Hub, NoDesk Europe, 4dayweek, EU Remote Jobs and Awwwards. They recognize listing content without changing WordPress-fit filtering, adding role requests, claiming pagination complete or treating a board as an employer. The three additional no-hiring declarations (InstaWP, Strategy11, Upstatement) remain provisional observations. The shared pages of FixMySite, Themeco, FixRunner, iThemeland, WPBay, StoreApps, SuperbThemes and Mallard & Claret require individual role verification; a browser hint is not a source visit. No changes to authorization, Register rows, ATS tenants, network scope or candidate acceptance policy.

Historical 4dayweek streamed HTML/card evidence has been superseded by the documented public v2 API below. The automated registered listing no longer fetches 4dayweek HTML or emits a browser-recovery URL. Existing saved markup can still be parsed offline; no network permission follows from it.

### Second batched career-evidence pass

Eight further exact static card profiles cover team.blue, DailyRemote, ITJobs Portugal, RemoteYeah, BerryBell, Boldare, Cycles and the published Domaine Rippling tenant. The shared team.blue and public board profiles do not assign the board/group brand as the employer. Role paths retain the observed case and trailing-slash convention; no new target is fetched by these profiles. 10Clouds and Bejamas supply exact no-opening observations, not exclusions. The published Hostinger, Barrel, Designity and Directus listings and six additional public board pages receive bounded review hints when their existing HTML task has a content gap. Remote.com's public Browse jobs link is the only different target; no login/account action, provider refusal replay or automatic request. Hidden pages, linked ATS roles and sibling-title cards remain review-only; original employer/date/salary/geography verification and incomplete-pagination reporting remain mandatory.

### Third batched employer-card evidence pass

Eight additional exact card profiles recognize Encelyte, Infinum, IVL Creatives, Parachute Design, Sanity, That Works, Vaimo and Saytar. Infinum's general application is not counted as a role. Saytar's visible title and single detail link are bound within one reviewed card container; missing, nested, unfinished or conflicting cards provide no evidence. No role URL is inferred from a title or slug. EvoEX, Finsweet and Litz Digital provide provisional no-hiring observations. Thirteen exact official careers bindings provide review-only hints for sibling-title, rendered or linked listings. These hints are not visits or complete coverage. Shopify and other non-WordPress roles remain outside final acceptance, and the existing network-denial and candidate verification gates remain intact.


## Data-first modernization: research, inventory and acceptance checklist (2026-12-13)

This section is the implementation checklist for PR #427, not a second register,
a new crawler, a deployment authorization, or a claim of live coverage.
Use this data-first route within the existing registered-first engine. Source
ownership, current policy, private history, and the final review remain binding.

### Inventory and architecture decision

The live Register read contained 198 active source IDs (111 direct employers,
63 boards, 7 discovery APIs, 6 ATS, 3 WordPress-specific and 8 other discovery
sources). There are 64 technical deploy specs; those are not 64 live providers.
The original candidate plan accounted for 198 IDs in 230 tasks: 44 source IDs
with data routes and 154 with HTML routes. The two proven Teamtailor RSS
replacements move this to 46 data / 152 HTML IDs, with 230 tasks and no source
removed. A planned source is not a visited source. HTML routes already use a
bounded automated reader; not all require an interactive browser.

Preferred path: authorized employer ATS/API or feed -> normalize provider
records -> preserve bounded description and provenance -> exact identity
deduplication and authoritative-copy preference -> local preliminary matching
-> one bounded review of missing/conflicting evidence -> specialist final gate.
Use the already existing reader, adapters, checkpoint, private SQLite/runner
where appropriate, MCP, GitHub, NovaCloud and Cloudflare access controls.
No second acquisition service, scheduler, database or scoring authority.

### External research: reuse patterns, not unapproved collectors

| Project / reference | Adopt | Do not adopt |
|---|---|---|
| [Freehire](https://github.com/strelov1/freehire) | Board catalog, source adapters, normalized records, change detection and one search API | Whole new stack, paid original-link access, bulk third-party data without terms review; repository license does not license job data |
| [Job Forager](https://github.com/nipunsomani/job-forager) | Small Python collectors, SQLite, incremental processing and provider-specific limits | Unrestricted scheduled scraping or scraping behind authentication; no new CI live crawler |
| [Ever Jobs](https://github.com/ever-co/jobs) | ATS adapter boundaries and uniform MCP search contract | Second NestJS service, unofficial scraping, proxy rotation |
| [ATS Job Board APIs](https://github.com/Mersetti/ats-job-board-apis) | Candidate endpoint and schema inventory | Treat community endpoint suggestions as grants of access or current provider contracts |
| [ATS job boards reference](https://github.com/gubidonius/ats-job-boards-reference) | Compare observed data availability, schema coverage and field semantics | Assume the research dataset is current, complete or authoritative |
| [Schema.org JobPosting](https://schema.org/JobPosting), [Google job posting specification](https://developers.google.com/search/docs/appearance/structured-data/job-posting) | Explicit date, hiring organization, job location, applicant location and salary unit | Confuse indexed, updated or refreshed timestamps with original publication |

Before copying any external implementation, inspect its license, dependencies,
security and maintained version; prefer a minimal compatible implementation
using the documented data contract. This tranche copies no external code.

### Acquisition inventory and order

| Family | Public route or reference | Contract / validation | Decision |
|---|---|---|---|
| Greenhouse | [Job Board API](https://docs.greenhouse.io/job-board), boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true | Known employer board token; list IDs, content; exact detail when necessary for first_published and other missing facts; never updated_at as original date | Existing adapter first; pinned Automattic board returned 404 in sample; reassess exact official route, do not guess tokens |
| Lever | [Postings API](https://github.com/lever/postings-api), api.lever.co/v0/postings/{site}?mode=json | Explicit global/EU binding, limit/skip; descriptionPlain, lists, additional, salaryRange and categories; createdAt alone not proven original date | Existing adapter; preserve separate text sections |
| Ashby | [Public job posting API](https://developers.ashbyhq.com/docs/public-job-posting-api), api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true | Published list, description, workplaceType, employmentType, compensation; isRemote does not prove NL and last published is not original | Existing exact employer binding; Webflow robots route returned 401, leave blocked |
| Workable | Explicit approved public employer widget endpoint | Validate account, details, title, stable ID and completeness; posted date/locations only with correct semantics | Existing adapter; sample Human Made public data successful; no private recruiting API |
| Teamtailor | [Official support](https://support.teamtailor.com/), careers page /jobs.rss where documented | Exact channel and active employer/provider; preserve subsidiary company_name, stable role URL, remoteStatus, locations, pubDate and description; bounded feed is not complete catalog | Implemented replacements for team.blue and Vaimo; do not infer legal employer from group |
| Personio | [Personio support](https://support.personio.de/), existing jobs.personio.com/xml?language=en | Exact employer/language; parse valid XML; zero rows do not prove all languages closed | Existing adapter; Syde sample empty |
| Recruitee | [Recruitee support](https://support.recruitee.com/), existing approved exact employer XML | Use only exposed public employer feed, current terms/authentication requirements, exact role binding | Reuse exact All Your BI route; no guessed private endpoints |
| WordPress REST | [WP REST API](https://developer.wordpress.org/rest-api/) and existing Elementor public job endpoint | Exact exposed public post type, pagination and rendered fields; no administrative endpoints | Existing adapter; sample empty |
| SmartRecruiters | [Posting API documentation](https://developers.smartrecruiters.com/) | Verify current public interface, tenant, paging, origin and Register eligibility | Dormant technical spec is not active authorization |
| Workday | Official employer link and current vendor documentation | Do not infer internal/undocumented POST endpoints or bypass controls | Investigate legal public GET or permitted page extraction, not a new default API |
| Rippling, BambooHR, Breezy, Pinpoint, JazzHR, iCIMS, Comeet, Jobylon, TalentLyft | Official employer published pages and current vendor documentation | Check whether a documented public job list exists, legal employer/tenant, methods, scope, schema, terms, pagination and origin | Candidate families for per-source research; no guessed endpoint or enabled adapter |
| Jobicy, RemoteOK, Remotive, Arbeitnow, Himalayas, RemoteJobs, RemoteLanders, WorkingNomads, RemoShift, DevRemotely | Existing exact registered public APIs/feeds | Provider-specific limits, attribution, date semantics, delayed feeds, query scope, exact link back to employer | Reuse eligible routes; provider results are discovery evidence |
| We Work Remotely, WordPress Jobs | Existing approved RSS/category feeds | Scope, terms, original employer link and feed freshness; do not assert complete employer listing | Existing routes; WWR programming sample returned 25 raw items |
| Other employer or board HTML | Authorized exact listing with visible roles, embedded JobPosting, rel=alternate/feed, sitemap or explicit ATS link | Identify public machine-readable route once; validate ownership and terms before replacing HTML; use exact source binding and no hidden/ambiguous content as proof | Existing bounded static parser first; rendered fallback only for eligible unresolved content |
| External web discovery / Exa | Existing authorized specialist route, proven free entitlement only | After registered accounting; preserve queries, blockers and unique new roles; no replay of a denied route | Existing fallback; do not convert arbitrary external hits to verified or automatically register sources |

For each of the 152 remaining HTML IDs: record the exact active ID, source
type, registered URL, owner and scope; inspect already available evidence for
explicit ATS links, feeds, sitemaps or structured data; verify current public
access and terms and precise provider/tenant; test one authorized bounded
listing; inspect actual counts, descriptions, stable IDs, date and compensation
semantics, pagination/cursors and attribution; compare against current route;
replace only on evidence. If no safe machine-readable route exists, keep the
existing automated static reader or an explicit controller-review gap. Never
invent an endpoint from a brand or perform discovery through a blocked route.
Do not remove a source because its data is missing, its response is empty, or
its roles are not suitable in one sample.

### Free cloud capabilities and decision

- NovaCloud: use the existing private bounded runtime and checkpoint for
  actual permitted acquisition. No additional VPS service, credentials or
  egress expansion.
- Cloudflare: retain current gateway/access security. Browser Run can obtain
  Markdown/HTML/JSON and bounded rendered content when an authorized static
  read cannot render a public listing. Official docs:
  https://developers.cloudflare.com/browser-rendering/ and
  https://developers.cloudflare.com/browser-rendering/platform/limits/ .
  Research at this date indicated a free 10 browser minutes/day, one Quick
  Action per 10 seconds and five crawl jobs/day with up to 100 pages/job.
  These advertised limits do not establish this account's entitlement or
  remaining quota. Never run a paid fallback or bypass a refusal.
- Workers: request, CPU, subrequest and concurrent connection limits make a
  thin gateway more suitable than moving the full collector into edge
  requests. See https://developers.cloudflare.com/workers/platform/limits/ .
- D1, R2, KV, Queues, Cron Triggers, Workflows, Workers AI, Vectorize:
  consider only if an identified measured requirement cannot be met by the
  existing private runtime, storage and MCP. See official product pricing
  and limits before any activation. Free allocations can have paid overages,
  per-operation constraints and retention limits. No new resource or paid
  entitlement is enabled by this PR.
- GitHub: versioned adapters, unit/integration tests and CodeQL on synthetic
  fixtures only, not recurring production acquisition. Use the existing
  draft branch; no deployment or automatic application.
- MCP: use existing authenticated status/page contract and bounded report
  pages. Check payload size and compatibility end-to-end before release; do
  not expose private CV, mailbox history, credentials or broad report dumps.

### Maximum implementation / verification checklist

**Scope and research**
- [x] Read live Register/Config; pin exact candidate revision and active IDs.
- [x] Inventory current provider specs, plan, worker status and missing data handoff.
- [x] Compare open-source architectures, documented ATS/feed interfaces and free cloud capabilities; decide reuse versus avoid.
- [x] Preserve the current policy and authorization boundary: no paid services, new credentials, schedules, applications, Register writes or production changes.
- [ ] Finish per-ID endpoint/terms/ownership inventory for all remaining HTML sources; do not claim untested availability.

**Source catalog and acquisition**
- [x] Prioritize exact active tenant and employer data routes, then other data routes, then HTML, while retaining source accounting.
- [x] Test two exact public Teamtailor feeds and replace their existing HTML routes; require active employer and ATS bindings.
- [x] Preserve group subsidiary attribution; employer hints are attached only to a single already-registered tenant when provider employer is missing, not legal proof.
- [x] Test bounded sample of existing APIs/feeds; retain 404/401 as unresolved; do not replay denials.
- [ ] Recover the exact permitted Automattic route, if available; assess Ashby access only through current official permission.
- [ ] Audit remaining employer/board HTML IDs for public data routes; introduce provider adapters only where current route cannot fulfill a proven contract.
- [ ] Verify real listing completeness, pagination, empty/invalid/truncated responses, redirects/denials and original dates per active source.
- [ ] Independently evaluate legitimate additional provider catalogs; never automatically activate external sources.

**Normalization and evidence**
- [x] Preserve bounded provider text with paragraph/list structure and selected provider fields rather than discarding descriptions after preliminary filtering.
- [x] Include Lever requirement sections, additional text and pay description; distinguish missing, summary-only, truncated and provided text.
- [x] Attach source IDs, response URL/hash, provider record ID, text hash and scope; bound text and metadata, remove executable/hidden markup from text.
- [x] Retain selected salary, currency, range/units, workplace, location and raw date fields without claiming eligibility or semantic equivalence.
- [x] Prefer the exact tenant copy at deduplication and keep all source provenance separate; do not blend incompatible salary/date facts.
- [x] Expose bounded text during the already permitted external detail read rather than requesting the same page again.
- [ ] Validate upstream/provider truncation (including existing Recruitee behavior), language/encoding, malformed/ambiguous records and complete extraction across providers.
- [ ] Derive explicit per-field evidence and date meanings from documented provider contracts; no silent default for unknown currency, hours, minimum or origin.
- [ ] Hydrate only necessary unresolved fields/links with one approved bounded official read; compare request counts before/after, do not assume every review is eliminated.

**Persistence, lifecycle and matching**
- [x] Keep current per-run atomic checkpoint, URL/ATS deduplication and provisional classification.
- [ ] Validate private SQLite/checkpoint integration for cross-run content hashes, freshness, new/changed/closed/unknown status, retention and restart. Existing storage is not proof of an active cross-run cache.
- [ ] Add conditional refresh only where supported and measured useful; never accept stale or inaccessible jobs as current.
- [ ] Reconcile exact URL/role aliases with private application/mail history; employer/title heuristics cannot prove identical roles.
- [ ] Use the retained text for local preliminary semantic matching to current WordPress-only profile and existing candidate evidence; no external disclosure of CV/history and no paid inference.
- [ ] Independently verify original publication within current 14-day limit, open role and actual employer, remote eligibility from NL, high-income origin, guaranteed actual contractual monthly minimum EUR 3,000, working hours/units, language, seniority and fit. Exclude Shopify/non-WordPress and other policy failures. Unknown stays unresolved.
- [ ] Produce five unique verified suitable roles if available; complete authorized external fallback if fewer; report remaining coverage gaps, not fabricated positives.

**Orchestration, security, cost**
- [x] Keep one current engine/controller; do not add DB, scheduler, broad crawler, separate web service or cloud resources.
- [x] Existing request/response caps, exact allowed hosts, robots, DNS pin, TLS and timeout/denial guards remain in place; no proxy/identity rotation.
- [x] Store only aggregate QA evidence in the public repo; test snapshots and real response bytes remain private and are cleaned up after acceptance.
- [ ] Validate the existing MCP page/status response contract with enriched text, including maximum serialized page size, truncation indicators and cursor resume.
- [ ] Verify end-to-end private runtime using authorized connectors, limited output and no data leaks, no new secrets and actual zero incremental cost.
- [ ] If a permitted rendered route remains necessary, first prove current Cloudflare quota and hard no-charge enforcement. Do not bypass robots/access, login, CAPTCHA or HTTP 401/403/429.

**Quality and release**
- [x] Add targeted synthetic tests of feed/source binding, extraction, caps, hidden markup, authoritative copy, provider field provenance, employer hint, external same-read text and final-gate separation.
- [x] Capture exact real public response samples with SHA-256 and replay them offline against old/new code; verify no common-route candidate identities lost, no premature verified matches.
- [ ] Complete regression, mutation and CI checks for the exact final candidate; record actual outcomes in PR.
- [ ] Full registered coverage/accounting with actual provider responses, not just a plan; measure no silent loss, repeat requests, source errors, latency, page/token sizes and costs against comparable baseline.
- [ ] Independent original-vacancy benchmark: representative positives, negatives and unknowns, all final-policy evidence and real current fit; no synthetic positive substituted for real evidence.
- [ ] Demonstrate existing MCP/worker integration, performance and rollback; obtain release authorization before merge/deploy. A green suite alone is not acceptance.

### Actual bounded sample evidence

Nine exact public data probes, seven successful payloads and two unresolved
routes (Greenhouse 404, Ashby robots 401). The same saved bytes were parsed
offline: 134 raw records total, 13 preliminary candidates with text, 61,568
UTF-8 description bytes in the first tested revision, zero clipped descriptions.
The five common successful routes contained nine candidates previously but no
retained descriptions; their exact keys were preserved. The two newly selected
RSS feeds returned 92 raw records and four additional preliminary candidates
from the group feed. Empty/nonmatching feeds do not certify closure or
completeness. All 13 remain discovery-only. No full 198-source network scan,
positive final ranking, measured browser-request savings, current cloud quota
or deployed MCP compatibility is established by this sample. See PR #427
for the exact final test revision and verification results.



### Second data-first conversion: systematic HTML route audit (2026-12-13)

The 152 HTML routes remaining after the first data-first tranche were
inventoried once in a bounded parallel pass using the existing PublicReader,
one exact listing URL each (21.02 seconds): 141 HTTP-successful captures,
11 unavailable, 12 sources with publisher-advertised data links, ten with
recognizable ATS links (these sets can overlap). No guessed tenant or
redirect follow. This is a visible-link/markup audit, not proof that every
remaining employer has no API. All 198 current Register IDs remain accounted
for. Eleven unavailable HTML sources were recorded, not retried: actiris-be
(301), company-wp-engine (307), dynamite-jobs (timeout), france-travail (301),
hn-who-is-hiring (crawl-delay limit), infojobs-es (405), jobup-ch (301),
remote-io-europe (503), wearedevelopers (302), workindenmark-dk (timeout),
workremotely-eu-nl (crawl-delay limit).

Sixteen bounded public data endpoint probes followed: twelve explicit feed
links, three documented ATS feed derivations from exact observed tenant
links, and the documented 4dayweek API. Fifteen parseable responses, one
malformed XML. Only the following five routes replace their previous HTML
tasks in this candidate:

| Registered source | Replacement | Actual observed raw items | Decision and evidence limits |
|---|---|---:|---|
| company-wpmu-dev | https://wpmudev.com/careers/feed/ | 3 | Exact channel and same-host /career/ links; all three previous candidate identities present. Prefer richer publisher content:encoded, not necessarily complete role text. |
| company-shopware | https://shopwareag.recruitee.com/api/feeds/offers.xml | 6 | Exact ATS tenant linked by employer. Require shopware AG, stable numeric ID and matching slug/role link; retain description and requirements, exclude observed open application inbox. No complete catalog or closure claim. |
| authentic-jobs | https://authenticjobs.com/job-feed.xml | 49 | Exact publisher RSS and same-host job paths; no prior candidate identities lost in sample. Bounded recent feed, not full employer text. |
| trulyremotework | https://trulyremotework.com/feed.json | 50 | Exact publisher JSON Feed, same-host /jobs/ path; no prior candidate identities lost in sample. Bounded feed. |
| four-day-week | https://4dayweek.io/api/v2/jobs | 20 | One actual WordPress query, 14-day provider window, limit 25; five current-policy keyword tasks with cursor/shape checks. Provider date not original publication proof; pay fields in cents remain unverified raw fields. |

Sources: [Teamtailor RSS documentation](https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide),
[Recruitee feed documentation](https://support.recruitee.com/en/articles/8213076-faq-api),
[Recruitee published job export](https://support.recruitee.com/en/articles/8206006-faq-data-export),
[4dayweek developer API](https://4dayweek.io/developers),
[4dayweek terms](https://4dayweek.io/terms).
4dayweek's terms prohibit automated site scraping and allow the documented
public API/MCP under its terms, attribution and rate limits; no competing
job board or bulk replication. Its free API can be up to 48h delayed. The
engine now allows only the exact listing API path for automated reads on
that host, with a per-host minimum 1.1-second request interval, no HTML
fallback and no automatic browser review hint. Use provider attribution
and the exact returned board URL in provisional discovery. No paid access,
new key or additional MCP service. The earlier HTML audit occurred before
that specific terms restriction was established; it is not repeated.

Non-replacement decisions from the same measured probes:
- Passionate Agency: 10 feed items but one prior unique candidate absent;
  retain HTML rather than discard it.
- Djinni (100) and DOU (50): broad recent RSS; equivalence to registered
  search/listing scope not established. No replacement.
- EU Remote Jobs and WP Career Hub: site-wide blog article feeds (15 and
  10 items); not vacancy sources despite valid RSS. Reject, do not ingest
  blog titles as jobs.
- Remote Rebellion and Smashing Jobs: valid but empty feed; insufficient
  evidence of equivalent vacancy scope, retain existing route.
- RemoteYeah: invalid XML, keep current HTML; no guess-based repair.
- Hygraph: documented Recruitee XML returned empty; no replacement or
  no-hiring conclusion.
- WP Media: 13 group Teamtailor RSS items but no division/employer field
  in sample; do not assign group roles to WP Media.
- 4dayweek's RSS (50) superseded by explicitly licensed JSON API, not
  activated. Hostinger's exact Ashby link is a tenant hint; prior API-host
  robots refusal is retained. Other recognized ATS links (including contact
  inbox, shared group, localized Rippling routes and Collage roles) lack a
  demonstrated permitted bulk interface. Do not guess private endpoints.

Planning comparison: 198 source IDs before/after, 230 -> 234 tasks,
46 -> 51 data-route source IDs, 152 -> 147 HTML-route source IDs. Additional
tasks are the five 4dayweek keyword queries replacing its one HTML task.
This does not establish complete source coverage; the remaining HTML routes
use bounded automatic extraction where permitted. Feed/API output is
discovery-only; no salary/date/remote/employer inference or final ranking.

Implementation: reuse existing source planner, RSS/JSON feed parser,
Recruitee XML parser, HTTP guards, checkpoint and dedupe; no new service,
database, dependencies, provider registration, credential, schedule, or
production change. Eight focused synthetic tests cover exact feed identity,
foreign links/articles, source binding, API pagination, duplicate IDs,
raw salary cents, no HTML route, preservation of role text and separation
of discovery from acceptance. Existing recovery tests reflect the
superseded HTML path. 978 offline tests and all 13 controlled mutations
passed on implementation revision d52b8298779fc8c33192b6fe2aa257bb20396539,
with zero in-process network attempts. Final code and actual bounded
workflow test evidence are recorded in PR #427; full final eligibility,
external fallback and live worker deployment are not implied.
