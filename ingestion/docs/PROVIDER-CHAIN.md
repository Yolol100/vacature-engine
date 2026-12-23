# On-demand API / ATS / feed-first discovery

This replaces the registered-first automatic listing search for new runs.
No new service, credentials, subscription, scheduler, or application runner.

## One primary plan

Use current_discovery.data_first_plan(config, specs, bindings=None) with the
existing trusted deploy manifest (ingestion/source-specs.deploy.json).
The compact source catalog is defined once in current_discovery; the initial
25 source IDs produce 41 public data tasks (15 hosts, zero HTML listing tasks).
The catalog contains targeted queries to Himalayas, Jobicy and 4dayweek v2,
WordPress Jobs, relevant WWR feeds, publisher RSS/JSON feeds, and exact
Greenhouse, Workable, Personio and Teamtailor/employer API/feed bindings.
Previously refused, stale broad board routes and unproven HTML lists are not
automatically activated. A catalog entry is not proof that any vacancy is open.
Official provider documentation: https://docs.greenhouse.io/job-board.html ;
https://github.com/lever/postings-api ; https://developers.ashbyhq.com/docs/public-job-posting-api ;
https://himalayas.app/api ; https://4dayweek.io/developers and /terms.
Keep attribution, unmodified apply links, public-data-only access, source
terms and rate limits. Providers do not provide a universal cross-tenant ATS
search. Do not guess employer accounts, use hidden APIs, or treat index dates
as original publication dates.

Existing current_discovery.registered_scan executes the plan with the same
PublicReader, pagination, exclusive checkpoint, data normalization, and
deduplication. The compatibility report field registry_snapshot_sha256 now
hashes the selected data rows, NOT a live Bronnen read; source_strategy and
source_authority explicitly distinguish the new plan. Keep original provider
payload semantics, incomplete cursors and denials. No HTML fallback is added
when an API fails. Continue private prepare_registered_review against the
live Config, CV evidence and prior applications. All current original-date,
NL-remote, high-income, salary, language, ownership, fit and history gates
remain mandatory. A provisional record never counts toward five verified roles.

Operational goal: timely, relevant, fully verified new vacancies, not a 100% historical pagination score. Preserve all source and task evidence, but do not retry terminal bounded feeds without a published continuation or run another full scan merely to improve the completeness metric. Complete or bounded terminal tasks do not require an empty follow-up batch. Saved runnable cursors and explicitly authorized transient retry decisions remain intact. No provider outreach, additional credentials, or new background searches are required by this goal.
For an explicitly new search, acquire a fresh run even on the same Amsterdam date. Reuse a matching same-day receipt only when continuing that same request. Use the exact existing policy, plan, report and engine checks; never replay a full run as recovery. Verify each remaining unique official role once, in parallel within the existing reader limits; only use targeted external discovery for an unmet verified target.

## Dynamic discovery and optional legacy research

When needed, the existing external_query_plan and prepare_external_hits
support the authorized ChatGPT web/browser route. Exact supported ATS role URLs
yield deduplicated ats_board_hints, never automatic activation. After a
same-day independent check of an employer-owned page linking to its public
ATS board, the trusted controller may supply a binding with exactly employer,
employer_url, board_url, checked_on (Amsterdam date), ownership_evidence.
The candidate planner derives documented Greenhouse global, Lever global/EU,
Ashby, Workable public account, Personio XML, Teamtailor RSS, SmartRecruiters
public Posting API, Pinpoint public posting JSON, Gem Job Board API and
Polymer Public API, and Recruitee public XML offer-feed routes for independently reviewed bindings. Existing egress authorization is still required; the
candidate code is not deployment or host approval. It rejects missing evidence fields, stale dates,
duplicate tenants, generic/private/malformed URLs, raw hit objects and
unsupported routes. The caller remains responsible for actual ownership and
terms; a text assertion is not cryptographic proof. EU Greenhouse and other
unimplemented dynamic adapters remain research-only. Existing NovaCloud
egress pinning is still mandatory; no new DNS/IP/host authorization follows
from this plan. No persistent source promotions or Register edits.

For the selected V5 policy, after primary review and documented gaps, the
trusted controller may use Google Search AI, Gemini and ChatGPT Browser
as independent public discovery prompts, only through available browser
sessions (no automatic third-party API, sign-in, credentials, extra subscription
or new provider scope). Use the same bounded external plan and record each
attempt/status privately; submit only candidate titles and exact official
employer or ATS role URLs (optional employer and provider-date hints) to the
existing provider-agnostic `prepare_external_hits` queue. Never send CVs,
private history or candidate evidence to those search services. URLs repeated
between sources, prior applications or registered review are deduplicated
before any approved detail read. Provider labels, agreement between AI models,
quoted salaries, dates and claims of verification are not independent
employer evidence; only the existing independent official-role and specialist
final-review gates may count a role. Apply the exact V5 30-day, €2,500 guaranteed
gross/month, Netherlands remote eligibility, employer, role, history and
CandidateEvidence rules. Keep missing evidence pending. Complete the source
review, then stop when the target is verified or actual availability limits
are recorded. This is controller-driven browser research, not an automated
Google/Gemini pipeline, and does not reactivate retired SearXNG.

Only after the primary review phase is closed with zero verified roles and
documented gaps may the controller optionally read legacy Bronnen and pass
legacy_research_sources to external_query_plan. At most 20 public source
references are returned as manual_online_research_only, automatic_fetch=false.
Known primary IDs, retired/held sources, generic ATS entries and marketplaces
are excluded. Do not replay refusals or treat the reference as access approval.
Fresh online discovery is allowed at any unmet target; the old source list is
not required. Official role/form verification is still allowed and necessary;
no automatic broad HTML collection.

## Indie/open-source source discovery

Use the public provider and tenant directories in [freehire](https://github.com/strelov1/freehire),
[openroles](https://github.com/datascry/openroles),
[Job Forager](https://github.com/nipunsomani/job-forager), and the
[ATS job boards dataset](https://huggingface.co/datasets/storesignalhq/ats-job-boards)
as research references, not authoritative source activations. Their breadth,
shared normalization and per-employer adapters are useful design precedents;
no third-party code, whole dataset, scheduler, personal profile, or paid API
is added. Public board lists remain untrusted hints until current employer
ownership, source terms and access are independently reviewed. A provider's
advertised total is not our verified coverage. Do not guess slugs or scrape
all tenants just because an external directory contains them.

Official docs for additional routes:
- https://help.workable.com/hc/en-us/articles/115012771647-Using-the-Workable-API-to-create-a-careers-page
- https://developer.personio.de/v1.0/reference/get_xml
- https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide
- https://developers.smartrecruiters.com/docs/endpoints
- https://developers.pinpointhq.com/docs/jobs-json-endpoint
- https://api.gem.com/job_board/v0/reference
- https://developer.polymer.co/

Research-only (not active adapters or egress approval): BambooHR,
Breezy, Rippling, Workday, Oracle HCM, iCIMS, SAP SuccessFactors, ADP,
UKG, Paylocity, Taleo, Jobvite, Zoho Recruit, JazzHR, JOIN, Jobylon,
TalentLyft, Factorial, Manatal, Homerun, Eightfold, Phenom, PageUp,
ApplicantPro, ApplicantStack, CareerPlug, Hireology, HRMDirect,
Hirebridge, Workstream, Apploi, Cornerstone, Softgarden, Coveto,
Hireserve, Bullhorn, Avature, Freshteam, Comeet, Deel, HiBob and
all other providers in the upstream catalogs. Recruitee requires a customer
Careers Site token from 2027-02-10 (https://docs.recruitee.com/reference/authentication-1);
the documented XML offer feed is explicitly outside that token scope.
Use only https://{reviewed-tenant}.recruitee.com/api/feeds/offers.xml with
the existing bounded XML parser, exact same-tenant role URLs and independently
reviewed ownership; no JSON /api/offers or credential route is added.
Official feed documentation:
https://support.recruitee.com/en/articles/8213076-faq-api and
https://support.recruitee.com/en/articles/8206006-faq-data-export .
BambooHR job summaries require authenticated ATS permissions
(https://documentation.bamboohr.com/reference/get-job-summaries).
Breezy requires authorized API access
(https://help.breezy.hr/en/articles/15948850-can-i-generate-a-breezy-api-access-token).
Rippling's official REST API requires an authorized token
(https://developer.rippling.com/documentation/rest-api/essentials/api-tokens).
Undocumented public UI endpoints remain research-only, not automatic acquisition.
Rippling's developer program prohibits scraping/reverse engineering outside
approved methods (https://developer.rippling.com/documentation/rippling-platform/developer-program/guidelines).
Breezy provides its own supported widget/API, not a documented third-party
JSON collection contract (https://breezy.hr/attract). Do not treat a third-party
scraper's availability as source permission.
Ashby and Lever public posting APIs accept the exact reviewed path tenant name
(https://developers.ashbyhq.com/docs/public-job-posting-api and
https://github.com/lever/postings-api). Dotted account names are supported
only for these two providers, with bounded segments, same-tenant role checks,
and unchanged employer ownership and egress gates. Jobylon feeds require
customer setup (https://developer.jobylon.com/feed-api); do not guess feed hashes.
For offline catalog triage, prepare_ats_catalog_hints(board_urls,
blocked_route_prefixes=...) accepts up to 5,000 public URLs per batch. It
recognizes supported exact board links, deduplicates them, and preserves
unrecognized provider URLs for manual research. It makes no network requests
or writes and never supplies an authorized binding. Exact Teamtailor /jobs
listing URLs normalize to the recognized tenant root for research only; this
is not employer verification. The same classifier supports a full local CSV:
python -m vacature_ingestion.current_discovery catalog --input boards.csv
--out PRIVATE-HINTS.json (100,000 rows / 16 MiB maximum, global deduplication,
board_url column required, provider API URLs ignored). Source attribution:
StoreSignal ATS job boards directory, CC BY 4.0,
https://github.com/storesignalhq/ats-job-boards . Store the output in private
research workspace only; no second source administration. Only separately
reviewed bindings may enter the existing 50-binding plan. Use public exact role pages
for permitted manual research until a provider's public contract, terms,
pagination, ownership and egress are proven. No authenticated endpoints,
hidden APIs, bypasses or automatic source promotions.

Google Sheets remains the single private policy, CV evidence, feedback and
application history source. The old Bronnen tab is optional research only;
GitHub owns adapter code and tested source definitions, not personal data.
New tenant bindings are reviewed per run via the existing bounded snapshot.
Do not create a second register or duplicate application tracking.

## Runtime and compatibility

Offline plan: python -m vacature_ingestion.current_discovery data-plan
--input PRIVATE.json --out PLAN.json (input: config, optional bindings, today).
The existing service-account source_batch CLI reads only live Config for its
new data plan. It accepts the old search-mode string during migration, while
api_ats_feed_first is the replacement mode. The old direct
scripts/one_pass_vacancies.py live CLI fails closed; its private history and
ranking helpers remain importable. Older parser/receipt and explicit technical
adapter fixtures remain for compatibility, not automatic primary acquisition.
### Current acquisition release (verified 2026-12-15/16 UTC)

At the verified 2026-12-15/16 acquisition checkpoint, the NovaCloud worker
and protected `main` both reported `67b34509f6f8516366a549405dd796cc0ceacf30` ([PR #445](https://github.com/Yolol100/vacature-engine/pull/445)).
The retained production receipt proves 25/25 source IDs reached, 33/41
complete tasks, 8 partial tasks without saved cursors, and 59 network pages.
Source reach (100%) and proven task completion (80.49%) are separate metrics.
The existing 18 approved egress hosts cover the 15 task hosts per the released
plan; this does not authorize any additional host, DNS pin, path or source
access. A new live run requires the existing fresh owner-gated offline plan
and egress preflight. Do not replay a full scan to inflate coverage.

[PR #446](https://github.com/Yolol100/vacature-engine/pull/446) is parked,
with its tested branch and evidence retained, but no isolated live witness
validation. Experimental Freehire PR #436 is also parked; the existing
optional fallback remains. Do not merge or deploy these experiments merely
because CI is green. Do not use
GitHub Actions for live searches or a generic shell to bypass the fixed worker.
For rollback, verify the previously authorized exact release and its retained
recovery evidence before any production action; no new rollback is authorized
by this documentation. The specialist review pin remains separate.

### Historical acquisition release (2026-12-13)

The earlier NovaCloud discovery worker was pinned to the verified
acquisition release b40402439172d0a8ec18f55fdad29a3416626dcb (PR #434,
deployed 2026-12-13). Its tree is identical to tested candidate
217df46752e0386b2e3a1ddf98ea2fb489b31728. PR #432 acquisition release
e3f0a9c0a370a7439d540e6b613f55930dd296c1 is the immediate rollback;
PR #427 is historical. The live probe and fresh owner-gated plan confirmed
the new pin, unchanged 25 default source IDs / 41 tasks and identical
baseline plan hash. Existing 17 approved egress hosts and IP pins were
preserved. A one-off smoke run completed 44 network pages, 51 provisional
candidates, 23 source IDs checked_content and 4 blocked, zero verified.
The newly reviewed dotted Ashby tenant was refused by robots policy; the
reviewed Lever endpoint had a changed DNS pin and was not retried. This
proves deployment and fail-closed behavior, not live coverage of every
new ATS or employer. No Register writes or blanket catalog promotion.
Its contract is connector-data-first-v1 with run_id, issued_at,
config and bindings, no sources field. Keep the existing five owner-gated
MCP methods, snapshot hash, private socket, network pins and bounded
next_offset pagination. Use separate fresh run IDs for offline planning
and live acquisition, since planning reserves its run ID.

### Private review release boundary

The same controller owns both acquisition and private review. The fixed
worker is discovery-only; never pass candidate evidence or application
history to it. The approved private review implementation is [PR #430](https://github.com/Yolol100/vacature-engine/pull/430)
(merge 42adf7db6317ae20526839336d5dae47b0108b39,
final_review.py blob 1f3af5bf235df0161ae7a0700828c0e9b99bf0fa),
which incorporates PR #428. Use that tested revision with its existing
dependencies and verified evidence for private final assessment, not
the worker's discovery pin. Do not count imported hints as final evidence.
This is one existing workflow, not a second live worker or scoring system.

PRs #428 and #430 change private assessment rules and their tests/docs
only. PR #430 leaves the acquisition planner, source_batch, deploy
manifest, policy, role matcher, official-page and ranking modules unchanged.
The current acquisition worker is at the PR #445 live pin above; the private review boundary remains separate.
The private evidence-index function imported by current_discovery retains
its behavior; the updated source-check, optional scoring and original-date
proof rules are used in private assessment, not registered_scan.
CI passed on the exact PR #430 head (9980e7b7376979fd2cc662c94170a67fd142e57e;
run https://github.com/Yolol100/vacature-engine/actions/runs/49045039420).
Reuse unchanged active user-confirmed proof within valid dates, verify
mutable sources as before, and leave unsupported optional requirements
or workstyle at unknown or zero. Reuse exact matched official JobPosting
datePosted proof only under the specialist conflict-review contract in
../../docs/VERIFIED-RANKING-HANDOFF.md. All mandatory eligibility,
evidence, original-date and candidate-fit gates remain intact.
The same-day negative replay accepted no provider-only date hints as
official proof. A full positive real-vacancy assessment is not yet proven.
No acquisition deployment is required solely for these private review
changes. Future acquisition or runtime-contract updates still require
separately authorized deployment and live pin verification. This note
does not authorize production host changes, old live scans, new
permissions or scheduled searches.

Historical evidence: ../../docs/REGISTERED-FIRST-DISCOVERY-OFFLOAD.md .
