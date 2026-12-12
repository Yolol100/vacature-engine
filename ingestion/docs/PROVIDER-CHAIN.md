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

## Dynamic discovery and optional legacy research

When needed, the existing external_query_plan and prepare_external_hits
support the authorized ChatGPT web/browser route. Exact supported ATS role URLs
yield deduplicated ats_board_hints, never automatic activation. After a
same-day independent check of an employer-owned page linking to its public
ATS board, the trusted controller may supply a binding with exactly employer,
employer_url, board_url, checked_on (Amsterdam date), ownership_evidence.
The planner derives only documented Greenhouse global, Lever global/EU and
Ashby public GET routes. It rejects missing evidence fields, stale dates,
duplicate tenants, generic/private/malformed URLs, raw hit objects and
unsupported routes. The caller remains responsible for actual ownership and
terms; a text assertion is not cryptographic proof. EU Greenhouse and other
unimplemented dynamic adapters remain research-only. Existing NovaCloud
egress pinning is still mandatory; no new DNS/IP/host authorization follows
from this plan. No persistent source promotions or Register edits.

Only after the primary review phase is closed with zero verified roles and
documented gaps may the controller optionally read legacy Bronnen and pass
legacy_research_sources to external_query_plan. At most 20 public source
references are returned as manual_online_research_only, automatic_fetch=false.
Known primary IDs, retired/held sources, generic ATS entries and marketplaces
are excluded. Do not replay refusals or treat the reference as access approval.
Fresh online discovery is allowed at any unmet target; the old source list is
not required. Official role/form verification is still allowed and necessary;
no automatic broad HTML collection.

## Runtime and compatibility

Offline plan: python -m vacature_ingestion.current_discovery data-plan
--input PRIVATE.json --out PLAN.json (input: config, optional bindings, today).
The existing service-account source_batch CLI reads only live Config for its
new data plan. It accepts the old search-mode string during migration, while
api_ats_feed_first is the replacement mode. The old direct
scripts/one_pass_vacancies.py live CLI fails closed; its private history and
ranking helpers remain importable. Older parser/receipt and explicit technical
adapter fixtures remain for compatibility, not automatic primary acquisition.
The existing live NovaCloud discovery worker remains pinned to the
verified data-first release d1642dd835b24e96c69a782b2a33b97aad0726f1
(PR #427). Its contract is connector-data-first-v1 with run_id, issued_at,
config and bindings, no sources field. Keep the existing five owner-gated
MCP methods, snapshot hash, private socket, network pins and bounded
next_offset pagination. Use separate fresh run IDs for offline planning
and live acquisition, since planning reserves its run ID.

### Private review release boundary

The same controller owns both acquisition and private review. The fixed
worker is discovery-only; never pass candidate evidence or application
history to it. The controller uses the tested, merged private review
implementation in PR #428 (merge f3dc7f81ccc0d35363f1532a99e45a8e08f7536e,
final_review.py blob 64e2a4db5fd3cb2ad2fc1d858358ced6c375aeed) for
private final assessment, with its existing dependencies and verified
evidence. Read the exact approved review revision for the private
assessment, not the worker's discovery pin. Do not count imported hints
as final evidence. This is one existing workflow, not a second live
worker or a new scoring system.

PR #428 only changes private assessment rules and their tests/docs.
The acquisition planner, source_batch and deploy manifest, current
policy, role matcher, official-page and ranking modules have identical
blobs to the live discovery release. The changed final_review module is
imported by current_discovery for the private evidence-index function;
its date parsing is a behavior-preserving extraction. The changed
source-check and optional scoring rules are called during private
assessment, not by registered_scan. Thus the approved existing
acquisition release need not be replaced solely for this review-only
change. CI passed on the exact PR #428 head. Reuse unchanged active
user-confirmed proof within valid dates, check mutable sources as
before, and leave unsupported optional requirements/optional workstyle
at unknown or zero. Preserve all mandatory evidence and eligibility
gates. For future updates affecting acquisition or the runtime
contract, still require the separately authorized deployment and live
pin verification. This release note does not authorize production
host changes, old live scans, new permissions or scheduled searches.

Historical evidence: ../../docs/REGISTERED-FIRST-DISCOVERY-OFFLOAD.md .
