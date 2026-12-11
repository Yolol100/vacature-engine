# Current discovery route

Use [the on-demand provider chain](../ingestion/docs/PROVIDER-CHAIN.md) for new
searches. The older implementation notes below are historical; live Register
Config, WordPress scope, provider exclusions and exhaustive coverage take precedence.

# Source coverage and bounded Google discovery

**Operational truth:** Live `Vacature Register` tabs `Config` and `Bronnen`.
GitHub is not a vacancy-search entrypoint. GitHub Actions runs only CI.

On an explicit ChatGPT `vacature-search` request:
1. Read the live policy and active source IDs; record real attempts, not
   theoretical or cached counts.
2. Search employer/ATS first; Google and existing free feeds are supplemental
   and never automatically prove authenticity, age, NL eligibility or fit.
3. Default route: use bounded, rotating X-ray/source expansion. Stop once
   the verified output target is met; unverified observations cannot stop expansion.
   Exhaustive Register mode: do not stop at the target. Attempt all active
   registered sources once through approved ATS/feed adapters or bounded public
   landing-page checks, recording inaccessible/unsupported routes explicitly.
   Landing-page reachability is **not** verification of job availability.
4. If a provider fails, report `unknown/blocked`, never zero opportunities.
   Do not modify source priority from a failed index check.
5. Keep public source observations separate from private CandidateEvidence.
   Source-health updates require owner authorization and readback.

The optional `scripts/one_pass_vacancies.py` is a technical helper called only
within an authorized on-demand workflow. It is not a scheduler or separate
policy owner. `source-specs.deploy.json` and `source-specs.google-optional.json`
are technical source targets filtered by the Register, not a second registry.

## Full on-demand 195-source workflow (24 November 2026)

The live Register contains 195 active sources at this checkpoint; this is **not**
a hard-coded count. `Config.vacancy_search_mode=exhaustive_all_active_sources`
and `vacancy_search_stop_when_target_verified=FALSE` now request a complete
**attempt** of active approved adapters and public landing/listing sources. The
existing network runner is not a full-site crawler for every one of these
sources. Only the live job-specific content, relevant filtering and all listing
pagination prove an individual source was scanned deeply.

Required sequence after a user explicitly says "Zoek vacatures voor mij":

1. Read live Config, all active Bronnen, Vacatures, Applications, Feedback and
   applicable private CandidateEvidence under its original access controls.
2. Search every registered source by WordPress, WooCommerce, Elementor, webdesign,
   Shopify storefront, ecommerce and frontend roles, including part-time.
   Inspect listing pagination, complete official ATS job pages, NL remote
   eligibility and salary. Do not stop when five are found.
3. If fewer than five fully verified matches remain, use Google/X-ray with
   recorded queries, then the public web/browser route for both known and new
   jobboards. A Google hit is discovery only; verify the exact employer job.
4. Use a real browser only where the connected ChatGPT product supports it.
   `Browser.list_tabs/get_tab_context` in Chat mode only reads existing tabs.
   Cloud Browser navigation is a Work-mode capability; never claim it ran in Chat.
   If unavailable, record the missing capability and `partial`.
5. Keep source snapshots, attempted versus truly fully scanned counts, pagination
   cursors, actual URL observations, duplicate checks and evidence of salaries.
   Unknown pay or work geography remains pending, not a verified result.
6. Provide at most five real matches with separate user-V6-derived CVs,
   exact two-paragraph cover letters and actual employer form questions.
   The search workflow never submits or runs unattended background sweeps. Any separately authorized exact batch is handled by the execution owner under [the application contract](FORM-APPLICATION-PACK.md).

Technical offline audit helper (reads manually prepared **public-only** source
snapshot and inspection evidence; performs NO network access):

```bash
python scripts/deep_search_handoff.py --active /path/active-sources.json \
    --ledger /path/run-source-evidence.json --verified 0 --target 5 \
    --google-attempted --out /path/deep-search-handoff.json
```

Its `coverage_claim=complete` refers only to actual evidence that every
registered source's **relevant listing pagination** was inspected; it is never
a guarantee that all internet jobs were discovered. Tests are synthetic:
`python -m unittest discover -s tests -p test_deep_search_handoff.py -v`.

**Change safety:** the GitHub repository contains only public software,
synthetic QA and documented routes. CVs, CandidateEvidence, mailbox material
and application status stay private in the source-of-truth Register.
No paid SerpApi, scheduled scans, application sending by search code or CAPTCHA workarounds. Separate batch execution is not part of source discovery.

## Public feed expansion and alternative search (2026-11-24)

- The existing Register-gated adapters gain eight scoped discovery instances:
  WWR design/front-end RSS, Himalayas and Jobicy Shopify, web designer and
  frontend developer. Existing WordPress queries remain. Official WWR feeds:
  https://weworkremotely.com/remote-job-rss-feed (attribution required).
- Himalayas uses the documented NL country filter (includes worldwide roles),
  short-page-safe search pagination and documented cursor-based browse pagination
  with explicit bounded request caps, and never
  upgrades filtered or capped discovery to complete source evidence. See
  https://himalayas.app/api. Jobicy /api/jobs count is bounded to the documented 100;
  no RSS fallback after access denial or rate limiting. Respect Jobicy's hourly
  automated polling limit; cache shared RSS responses and do not schedule scans. See
  https://jobicy.com/jobs-rss-feed. Both still require independent employer proof.
- Google Custom Search JSON API is closed to new customers and existing access
  ends 2027-01-01 (https://developers.google.com/custom-search/v1/overview).
  Do not introduce that API as a new dependency. The existing optional Google
  adapter remains subject to its own authorization, quota and availability.
- Native ChatGPT web and authorized Exa search may discover exact public
  employer pages when the Google route is unavailable. Log provider identity,
  actual queries, URLs, and missing capabilities independently. Neither Exa
  nor native web is proof of a Google request or interactive browser execution.
- Offline tests do not establish live API access, current listing coverage,
  verified salary, remote eligibility, or completed pagination.

## Bounded cursor continuation and additional employer routes

Jobicy documents cursor pagination across the public seven-day feed: https://jobicy.com/jobs-rss-feed. Use the opaque returned nextCursor with unchanged filters and page size, at least one second between pages, and at most three pages per configured query. Never bypass a rate limit, and never equate a bounded feed traversal with complete employer coverage. The public API's per-page count remains at most 100. Himalayas frontend search has a six-page/120-record budget rather than four pages/80 records; do not treat a capped or changing snapshot as exhausted. Additional optional public ATS instances are bound to existing active Register employer IDs (Fueled, Defiant/Wordfence, Crowd Favorite, Webflow, Netlify, Vercel). No new provider, credentials, schedules, or automatic applications. Public API listing evidence is separate from exact job verification.

## RemoteJobs.org scoped discovery expansion (2026-11-24)

Official documentation https://remotejobs.org/developers/api confirms q, sort=recent, limit<=50 and offset pagination. The registered on-demand manifest adds eight query instances (WordPress, WooCommerce, Elementor, Shopify, web designer, web developer, frontend developer, Webflow), each at most two pages/100 records, with pinned host, duplicate-ID and total/offset/continuation checks. The legacy Actions bridge retains its two-request bound (WordPress and Shopify). The public API's limit is 200 requests/hour/IP; no polling or access-limit bypass. These are bounded discovery routes, never a complete catalog claim. Provider posted_at and location normalization are not original employer date or NL eligibility proof. A separately recorded direct live audit reached the seven-day date boundary for all eight terms; the adapter still requires official role verification and explicit continuation evidence.

### Webflow provider correction

The official Webflow employer role page (https://webflow.com/company/careers/roles) and official Ashby posting API (https://api.ashbyhq.com/posting-api/job-board/webflow?includeCompensation=true) were reconciled in the private live Register on 2026-11-24: 31 matching distinct listed posting IDs. Replace the stale Greenhouse tenant mapping with Ashby for the existing employer source binding. The zero-result former tenant was not proof of zero employer vacancies. Ashby publishedAt is last-published metadata, not proof of original employer publication. No production deployment in this PR.


### Reusable public listing rechecks (on-demand only)

For an exact active Register row, `python -m scripts.public_listing_recheck --source-id the-hub --register-json '<current row JSON>'` (or `undutchables`) checks the known published pagination route with bounded HTTPS, robots, no redirects, identity reconciliation, page hashes and first-page stability. A trusted CA bundle may be supplied with `--ca-file`. The Hub uses New jobs ordering; Undutchables uses the published onclick page links. The script fails closed on missing evidence, duplicate IDs, changing totals or access failures. It emits listing-only evidence, never marks a candidate eligible, closes jobs, writes the Register, or starts a schedule. The recovery handoff indicates whether this exact route is available; an access restriction still wins.

### We Work Remotely RSS discovery breadth

Official public RSS documentation: https://weworkremotely.com/remote-job-rss-feed . Keep the legacy programming instance and all documented individual categories plus general RSS. On 2026-11-24 the general feed exposed 98 unique links, while the ten individual categories exposed 1,002 unique links, including 904 not in the general feed. Feed entries can be historical, duplicated or restricted by work country; the adapter remains `complete_snapshot=False`. The explicit exhaustive run uses a bounded 400-item maximum per WWR feed; ordinary selection retains its 80-item bound and all other adapters keep existing limits. The legacy read-only bridge remains unchanged. Attribution and exact employer verification still apply; no feed-only full-source or eligibility claim.
