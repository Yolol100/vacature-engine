# Vacature Engine — On-Demand Vacancy Search

This repository supports **explicitly requested job searches** through the
`vacature-search` and `webactueel-workflow` skills. It does **not**
automatically submit applications, send messages, or change application states.

## Authoritative sources

- [Vacature Register](https://docs.google.com/spreadsheets/d/1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0/edit)
  - `Config`: live selection rules and thresholds
  - `Bronnen`: the sole source registry; only `active` entries may be queried
  - `Vacatures`, `Applications`, `ApplicationEvents`, `Feedback`,
    `CandidateEvidence` and `JobSnapshots`: identity, prior applications,
    recorded rejections and verified experience
- [Vacature Radar – Nieuwe Vacatures](https://docs.google.com/spreadsheets/d/1uLr7snvnCw2JmzdIL_yN4Jln0tMZJnOZK-mfh_DygwQ/edit)
  - Existing `Nieuwe vacatures` sheet is an optional view, **not** a second
    authoritative registry.

## Workflow for a user-requested search

Live `Vacature Register:Config` is the policy source, including the
`vacancy_on_demand_search_sequence`, `vacancy_candidate_primary_gates`,
`vacancy_candidate_missing_secondary_max`, `vacancy_search_web_fallback`
and `vacancy_candidate_storage_and_dedupe` rules.

1. **Read the Register and Radar first.** Always check prior vacancies/applications and
   `Feedback` before presenting a job. Load `Config`, all active
   `Bronnen`, `Radar:Bronvondsten`, `Vacatures`, `Applications`,
   `ApplicationEvents`, `Feedback`, `JobSnapshots`, and relevant
   `CandidateEvidence`. Recheck promising pending leads, and deduplicate
   exact role URLs, tenant-specific ATS job IDs, and employer + exact title.
   Do not reintroduce previously submitted or rejected roles. Different jobs
   on one generic careers page are distinct.
2. **Always run the explicit on-demand exhaustive search after reviewing the Radar**, even when it already contains enough verified roles. The live Config selects
   `vacancy_search_mode=exhaustive_all_active_sources` and
   `vacancy_search_stop_when_target_verified=FALSE`, and
   `vacancy_on_demand_search_sequence=register_radar_first_then_exhaustive_all_active_sources_google_browser_always`; attempt every active
   registered source ID (192 active as of 2026-11-22). Record a separate attempt
   and limitation for each. A single HTML reachability check does not
   prove all jobs at that source were inspected.
3. **Always expand beyond the Register after the active-source pass.** Search current public
   Google results (including targeted ATS X-ray queries) and other permitted
   public employer/ATS/web pages; use a browser when rendering is necessary,
   available and authorized. On-demand native web search does not require a
   paid SerpApi account. Do not bypass blocked sites, CAPTCHA, logins or
   access restrictions; do not incur a paid browser cost without permission.
4. **Keep promising incomplete candidates.** The two main signals are
   **fully remote** and **material WordPress, WooCommerce, Elementor,
   Gutenberg, website design/development or frontend web work**. A role
   missing one or two *other* facts (e.g. original posting date, salary,
   contract type or NL work eligibility) may be saved as an **unverified
   candidate** in `Radar:Bronvondsten`, with an exact role link, source and
   missing-fact notes. Do not discard it solely for those omissions.
   Unknown permission to work from NL remains pending, never verified.
   Proved non-remote, unrelated or NL-ineligible work is not suitable.
5. **Only verify and recommend with evidence.** Confirm the official exact
   job URL, original publication date within the live age limit (normally
   seven days), fully remote work permitted from the Netherlands, NL/EN
   language, legitimate employer, open application and candidate experience.
   Google snippets, RSS timestamps and ATS update dates are not proof of
   original publication. Unknown salary is a preference issue, not an
   automatic disqualification. Present only verified opportunities as
   application-ready; preserve the existing Register application history.

The existing **30-minute Apps Script Radar** reads 30 technical ATS/feed
descriptors, but only **24 live supported feed configurations** across
**13 unique source IDs** (including five WordPress Jobs category RSS feeds)
qualify for direct Apps Script requests. Four `publicfeeds` adapters
(`remote-landers-api`, `remotejobs-org`, `arbeitnow-api`,
`working-nomads`) are **not implemented in Apps Script** and must be
checked by GitHub, not silently delegated. Two company-specific Ashby
descriptors are currently inactive by the Register source policy.
The Radar also imports public observations from a separately scheduled
**GitHub Actions browser worker**.
This worker records all **192 active public source IDs** after retiring 50
recent failed sources and adding nine HTTP-200-checked relevant sources. It reads a
sanitized snapshot, renders JavaScript pages in headless Chrome and also
performs public Google discovery queries. Public observations live on the
isolated \`radar-public-data\` branch and go to **unverified**
Radar \`Bronvondsten\`. No personal application history leaves Google Sheets.

The first direct Apps Script 233-source sweep exceeded the hard
360.7-second execution limit on 2026-11-21, and remains disabled.
The browser worker reports honest HTTP status, JS coverage and Google
blocking. It does NOT guarantee every vacancy on a generic portal was
found or prove a candidate eligible to work from the Netherlands.
Up to 90 public JS pages are rendered per run on a rotating basis.
The source mirror must match live active source IDs/URLs; Apps Script
rejects stale or mismatched inventories. The source list is only
refreshed by an authorized update. No extra paid provider is needed.

See [30-minute public browser worker](ingestion/docs/SCHEDULED-30M-BROWSER-WORKER.md).
The GitHub job also uses a private, ephemeral SearXNG Docker process for
DuckDuckGo/Bing/Brave/Google search fallback, started after checkout with
inherited engine defaults and JSON output. Search snippets remain pending
leads only; blocked employer websites are never bypassed.

Scheduled GitHub scans delegate only the **13 source IDs with an actually
supported Apps Script adapter**, recorded as `delegated_fastlane` without
a duplicate GitHub HTTP check. The other **181 source IDs**, including all
four unsupported `publicfeeds` adapters, receive direct public GitHub attempts.
Explicit `deep` workflow dispatch attempts all 192 active source IDs. A source
reachability result is not a verified vacancy.

The on-demand \`vacature-search\` skill still verifies exact employer
role, posting date, and NL eligibility. Never automatically apply.

Example: “Find new suitable remote jobs posted within the last seven days.”

## Automatic and on-demand verification: one source of truth

**Automatic:** the existing Google Apps Script trigger runs every 30 minutes.
Each run checks at most 15 eligible pending candidates and makes at most
four official HTTPS job-page requests. The public GitHub source worker uses
its existing :14/:44 UTC cron; native GitHub events can be delayed or dropped.
The optional Windows watchdog remains a fallback only while the PC is on.
Blocked sources are checked only by permitted public/API methods; 403 and
CAPTCHA restrictions are never bypassed and remain explicitly recorded.

**Independent GitHub fallback without Cloudflare (opt-in):**
The already-installed `runVacatureRadar` clock trigger can also check the
latest GitHub Actions run and public snapshot. If both are stale (at least
42 minutes), it can dispatch the existing workflow ID `425926899` in
`mode=full` on `main`. It uses the existing script lock and 30-minute clock
trigger; it **does not create an additional timer or scanner**. Windows
Task Scheduler remains a secondary fallback when the MSI PC is online.
The GitHub native `event=schedule` still has to be audited separately.

To activate, the owner must enter two Script Properties in the **existing
bound Google Apps Script project**, never in GitHub source or a spreadsheet:
- `VACATURE_RADAR_GITHUB_ACTIONS_TOKEN`: a secret fine-grained GitHub
  credential restricted to **only** `Yolol100/vacature-engine`, with
  **Actions: write** (required by GitHub's workflow_dispatch endpoint).
- `VACATURE_RADAR_GITHUB_FALLBACK_ENABLED`: `true`, only after verifying
  the token's rights and expiry. Do **not** share its value in a chat.

Until those properties are set, fallback remains deliberately disabled.
The dashboard records its status in `A64:B65`. A 200/204 response means
only that GitHub accepted the **dispatch request**. A completed successful
`workflow_dispatch` run plus privacy-safe JSON and Sheets import must be
checked before claiming production PASS; it never proves a native
`event=schedule` occurred. No cookies, CVs, private application data or
secrets are included in GitHub requests. On GitHub 401/403/429, the
fallback **fails closed**; it does not send blind retries or bypass access.

**On request (no new ChatGPT scheduled tasks):**
- Say **"Zoek nieuwe vacatures"** in ChatGPT: review private Register/Radar
  and all application history first, then research every active source ID,
  official ATS and permitted public search. The vacancy-search skill owns
  final independent official role and NL eligibility verification.
- In the **existing bound Google Apps Script editor**, manually run
  **verifyVacatureRadarOnDemand()**. One bounded batch is reviewed immediately.
  Repeat the function to continue with other pending candidates. It uses
  the same Radar N:Q evidence queue, creates no trigger, and never changes
  submitted applications or manually assessed candidate evidence.
  Dashboard A59:B63 labels the outcome "op aanvraag".
- In the existing GitHub Actions workflow vacancy-public-browser-30m.yml,
  choose **Run workflow -> deep** to attempt all currently active registered public
  source IDs (including delegated ATS/RSS feeds). Its public snapshot is
  imported by the next regular Apps Script run. It does not touch
  private application history and does not independently verify candidates.

**Evidence boundary:** AUTO_EVIDENCE_READY_REVIEW is preliminary page
evidence, never a confirmed open, eligible or application-ready vacancy.
The exact employer, original date, work-from-NL permission, vacancy opening
and candidate-fit requirements require separate proof. Unknown remains
unverified. No automatic email or job application.

## Maintained components

- `src/vacature_engine/`: deterministic canonicalization, gates,
  ranking and optional CV metadata. The `vacature-engine` does not generate CV or motivation prose and does not infer candidate experience.
- `ingestion/`: bounded, read-only public ATS/feed adapters and a
  supplementary Google discovery adapter. Static `source-specs.*` files are
  **examples**, not authority to activate a source.
- `tests/` and `ingestion/tests/`: deterministic regression suites.
- `.github/workflows/ingestion-tests.yml`: offline tests only.
- GitHub Actions runs offline CI for vacancy logic. A separate, opt-in
  [code-only Apps Script sync workflow](automation/google-apps-script/SYNC.md)
  can update the **existing** scanner after Google OAuth and an exact live-hash
  check. It does not perform vacancy searches, create a trigger or run a
  second scheduler. The separate public-only browser worker runs on a schedule and on request.
  It publishes unverified public observations only; applications are never automated.
- `ingestion/source-specs.deploy.json` and
  `ingestion/source-specs.google-optional.json` are technical adapter examples;
  neither activates a source. Only live `Vacature Register:Bronnen` does.
- On explicit user requests, ChatGPT `vacature-search` reads the live
  `Config` and active sources, performs discovery and specialist validation,
  then delegates deterministic selection to `vacature-engine`.
- Public observations are **unverified** until the exact official employer/ATS
  role, original publication date, remote-NL execution, language, authenticity
  and CandidateEvidence have been checked. No code or GitHub workflow
  automatically submits or changes application status.

## Performance and safety

- The authorized live `Vacature Register` is now fetched via **one** Google
  Sheets read-only `values:batchGet` call, instead of 7–8 sequential tab
  requests. Public discovery explicitly omits private `CandidateEvidence`.
  Missing or misordered tab results still stop the run before discovery.
- The core ranking code submits no scheduled job searches or applications. Concurrent reads
  are limited to avoid provider rate limits. No source, application history
  or mandatory vacancy verification gate is removed.
- CI tests assert overlapping public fetches, sequential SQLite writes,
  deterministic source order, private evidence exclusion and failed provider
  isolation. Relative time savings depend on actual API latency.

## Verified ranking and bounded expansion

The default requested run inspects up to **20 existing active adapter sources
in batches of 8 → 8 → 4** and may stop when the verified-output target is met.
When live Register `vacancy_search_mode=exhaustive_all_active_sources` and
`vacancy_search_stop_when_target_verified=FALSE`, an explicitly requested
non-check run instead attempts **every active registered source**:

- The registered `wordpress-jobs` source now has dedicated, bounded
  **official WordPress Jobs RSS** discovery for the Development and Design
  categories. This reads curated feed items rather than only the homepage,
  but the RSS date is *not* employer-original posting proof, and `Remote`
  or work-from-Netherlands permission is never inferred from the feed.
  Exact employer/ATS, original date and candidate evidence must still be
  verified separately. Feed failures cannot mark roles absent or closed.
- All Register-approved configured ATS/feed adapter instances run in bounded
  batches of up to 8, with no early stop at the output target. Each instance
  is attempted once even on failure; existing per-adapter caps/retries remain.
  Exhaustive mode fetches up to **three independent ATS/feed sources at once**,
  then writes observations and handles deduplication **sequentially on one
  SQLite thread**. This avoids unsafe concurrent database access, duplicate
  requests and changing the source order. Default mode remains sequential.
- Registered sources without adapters get one limited, redirect-disabled public
  landing-page HTML read. Up to 25 visible, role-specific WordPress/WooCommerce
  links may be collected for **unverified** specialist review; sources without
  readable HTML or matching visible links retain explicit statuses. This is
  **not** a full site search, employer authenticity check or verified listing.
  JavaScript-only listings, search pages, multi-page boards, blocked/logged-in
  content and vacancies beyond the first HTML page may not be visible.
  No CAPTCHA/robots/login bypass or bulk page crawling is performed.
- Free Google search still requires the existing account/quota gate. Without
  authorization, its registered public page can be checked for reachability
  only; no paid searches are initiated.
- The report records a per-source attempt ledger,
  `source_visit_summary.all_active_sources_attempted` and
  `public_job_links_discovered_unverified`. Adapter ingestion, unverified
  public HTML link discovery, plain reachability and verified matches remain
  separate. An empty HTML link pass is **not** zero-vacancy proof.
- Final recommendations still require the independent official-page and
  candidate evidence gates. Official-role checks are cached. Normal mode
  retains its **10-role** safety budget; exhaustive mode can use explicit,
  bounded live Register limits without relaxing any evidence gate.
  A full source-attempt audit must not be mistaken for exhaustive vacancy
  verification.

### Optional exhaustive verification limits (live Config)

- `vacancy_exhaustive_review_candidate_budget`: maximum candidates screened
  after full discovery (1–500; absent = existing normal cap).
- `vacancy_exhaustive_official_page_budget`: maximum unique official ATS job
  pages checked for date/remote/NL/form evidence (1–100; absent = 10).
- `vacancy_exhaustive_return_all_verified`: `TRUE` returns **all actually
  verified matches within the above review/official budgets**, rather than
  using the normal `max_output_roles` display cap. Unverified roles remain
  pending and cannot become CV-ready recommendations.
- Reports now expose the configured review/official budgets, number exceeding
  the candidate review budget and how many verified matches were ranked.
- Exhaustive official ATS page evidence uses at most three concurrent reads,
  retaining the same strict page budget, original candidate order, exact URL
  cache, no login/redirect access and all existing eligibility gates. This
  reduces waiting, but a successful test is not proof of real-world vacancy
  coverage.
  Exceeding a budget is *incomplete coverage*, not proof of no jobs.
- These are on-demand limits, not a recurring search. Official role pages
  can be slow or inaccessible; external ATS, search results and country/age
  restrictions still determine real completeness. The specialist skill, not
  this deterministic engine, produces per-role CVs and motivation text.

The `check` mode remains completely offline/read-only: it plans and reports
source coverage without making website requests.

Known unsafe Arbeitnow links are quarantined per record. Safe results remain
available, and an incomplete feed cannot mark existing vacancies missing or
closed. Other adapter failures retain their existing fail-closed behavior.

Reports include a bounded `source_attempts` audit trail with actual attempt
times, result counts and safe failure categories. The owning workflow can use
it for authorized Register health updates. Total source failure still exits
with code 2 and writes a blocked report; private claims and raw error messages
are excluded from this audit trail.

`Feedback`, `ApplicationEvents`, `Applications`, `Vacatures` and linked
`JobSnapshots` participate in history checks. Provider IDs include the ATS
tenant, so an ID used by two employers cannot merge their vacancies.
Nonproduction records are excluded before canonicalization.

The expanded requirement review covers mandatory and optional skills,
experience years, languages, projects, responsibilities and work style.
It is an aid to specialist review, never an inferred match score.

Use `--verified-assessments /private/assessments.json` only after
`vacature-search` has completed the documented
[verified ranking handoff](docs/VERIFIED-RANKING-HANDOFF.md).
The handoff is tied to the current policy, CandidateEvidence, exact role and
visible official page. Changed inputs, unavailable evidence, unknown mandatory
requirements, missing original dates or unsupported anchors return to review.
Only complete verified inputs reach `top_vacancies`; existing score anchors,
thresholds, weights and ordering are unchanged. Public output contains the
score components and proof digests, not private CandidateEvidence claims/IDs.

GitHub Actions retains offline CI and separate code-only Apps Script API
sync. As explicitly authorized on 21 November 2026, a **public-only**
30-minute browser worker now researches public employer/source pages and
search results, publishing public observations without private applicant
information. Specialist verification, private ranking and applications still
require explicit ChatGPT/user requests. A caller using the Python API can retain the
observations and page cache, review them and call `evaluate_observations` again
within the same current evidence session. Never commit these private inputs or
upload them as public workflow artifacts. A local run may use Python 3.13 when
an HTTP proxy requires HTTP/1.1 CONNECT; Python 3.11 and 3.13 remain regression
targets. CI also runs the actual Python 3.12 suite under the existing protected
branch's required check name; repository protection is unchanged.

Google discovery is optional. It requires a verified free SerpApi account
and active `google-jobs` registration, uses no paid plan, and returns
**unverified discovery candidates only**. See
[the English setup guide](ingestion/docs/FREE-GOOGLE-DISCOVERY.md).

## Ownership and safety

CV and portfolio presentation remain caller-owned. See the [career-presentation evidence handoff](docs/CAREER-PRESENTATION-HANDOFF.md); the engine does not generate claims, assess portfolio design or change vacancy scores from this guidance.

`webactueel-workflow` coordinates multi-step work. `vacature-search`
owns semantic verification, suitability and application drafts. The live
Vacature Register owns mutable search and application policies. The engine
must not become a scheduler, policy owner or second application database.

No automatic submissions, mailbox changes, source activation, or application
status changes. Follow the source registry and the security contract in
[AGENTS.md](AGENTS.md).
