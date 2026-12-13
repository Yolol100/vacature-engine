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
The existing live NovaCloud discovery worker is pinned to the
verified acquisition release e3f0a9c0a370a7439d540e6b613f55930dd296c1
(PR #432, deployed 2026-12-13). The prior d1642dd835b24e96c69a782b2a33b97aad0726f1
(PR #427) is historical/rollback, not the active acquisition revision. Its contract is connector-data-first-v1 with run_id, issued_at,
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
The approved acquisition worker is now at the PR #432 acquisition pin above;
this does not change the separately approved private review boundary.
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
