# Scheduled public vacancy discovery — 30 minute worker

Owner-requested extension (21 November 2026). The existing Google Apps Script
Radar remains the only writer of preliminary vacancy leads to the private
Google Sheet. The separate GitHub Actions job performs browser/network work
that exceeded Apps Script's six-minute execution limit.

## Local SearXNG multi-engine discovery

After checkout (never as a pre-checkout Actions service), the runner starts
a private Docker container with the trusted \`searxng/settings.yml\` mounted
read-only. Docker exposes **only 127.0.0.1:8080**, never a public port.
\`use_default_settings: true\` preserves SearXNG's built-in engine settings
and timeouts; \`search.formats\` explicitly enables JSON.

Every half-hour run with a healthy container adds four targeted WordPress,
WooCommerce, Elementor and website/frontend queries to SearXNG. It requests
results from DuckDuckGo, Brave, Bing and Google, subject to upstream engines'
actual availability. If Google or another engine blocks the runner IP,
the remaining engines may still supply results. SearXNG **cannot guarantee**
that any engine will return results and does not provide permission to
circumvent CAPTCHAs, access restrictions or paid APIs.

Only links with explicit remote and material web-role evidence become
**unverified** candidates. Search-index snippets are not evidence of employer
authenticity, original posting date or permission to work from the Netherlands.
Failures are labeled \`searxng_unavailable_or_invalid_json\` or
\`searxng_no_results_or_engines_blocked\`, not silently treated as zero jobs.
If Docker fails, the approved official ATS/RSS sources keep running.
The existing SerpApi Free Plan route remains optional, at its separate
4-hour, verified-zero-cost limit. No new API keys or subscriptions are needed.

## Flow

1. \`Vacature Register:Bronnen\` remains authoritative. This repository contains
   a **public URL-only snapshot** of the 191 active IDs, with no private
   applications, candidate evidence, emails, or credentials. When the live
   active ID/URL list changes, update this snapshot via an authorized
   register-to-repo sync before declaring coverage complete. Apps Script checks
   the full current active list against each worker report and **refuses
   stale/mismatched inventories**.
2. GitHub Actions \`vacature-public-browser-30m.yml\` is scheduled at minutes
   14 and 44 UTC. These off-peak minutes were changed by an account-owner
   commit to re-register the GitHub cron actor after native scheduled events
   were absent despite successful manual \`workflow_dispatch\` runs. It tries the public HTTPS entrypoint of every registered
   active source, parses role-specific JobPosting/remote links, uses
   headless Chromium on a rotating subset of pages requiring JavaScript,
   and runs up to four SearXNG multi-engine public queries, with a strictly
   free/verified SerpApi Google Jobs search on at most one four-hour slot.
   Every source gets an honest status and browser coverage label.
3. GitHub writes **only public job observations** to the isolated
   \`radar-public-data\` branch as \`latest.json\`; no personal history is
   fetched or published. Job pages, titles, URLs and search queries are public.
4. The existing Apps Script \`runVacatureRadar\` 30-minute trigger imports
   the most recent snapshot by fixed GitHub Raw URL. It validates timestamp,
   all current active source identities/URLs, role scope, remote evidence, per-source provenance
   and duplicates against \`Vacatures\`, \`Applications\`, \`JobSnapshots\`
   and \`Radar:Bronvondsten\`. New leads are written to **unverified**
   \`Bronvondsten\` only; \`Broncontrole 30m\` records source coverage.
   No automated sending, applications, or promotion to verified roles.

## Blocked-source public index fallback

A direct 401/403/404/429/502, DNS or connection failure never becomes
a successful HTTP scan. When local SearXNG is working, a rotating queue
tries up to **four** additional \`site:<source-host>\` public search queries
for blocked registered sources per half-hour. The exact host of any
result must match the registered source; cross-domain suggestions are
discarded. Any individual job link is stored as **unverified** with the
origin source ID and a site-index warning. The per-source audit retains
its original direct HTTP failure and includes \`site_index=...\` evidence.

With 53 consistently failing URLs, roughly 14 successful half-hour
runs would *attempt* an index search for every affected source. Search
results are not guaranteed. This does not bypass 403/429 restrictions,
does not reopen invalid ATS roots, and cannot prove full vacancy coverage.
Missing employer-specific ATS tenants remain a separate mapping task.
No new paid service, fingerprint impersonation or private data is used.

## Limits and safety

- Public source homepages, generic ATS roots, search results and directories
  are **not full job catalogues**. \`http_200\` means the page was reachable,
  not that all openings were reviewed. Unavailable/captcha/403/429 sites
  are recorded as incomplete, never bypassed or labeled empty.
- Headless Chrome is an actual JS renderer on the GitHub-hosted runner.
  Browser rendering is rotated across up to 90 relevant pages per run,
  with strict timeouts. The remainder may be visited in later runs.
  Browsers may be absent, blocked or delayed; the report says so.
- Google HTML scraping is disabled. A Google Jobs search runs via the
  existing SerpApi account only when it has a verified zero-price Free Plan,
  no extra credits, and at least 20 searches left. At most one search every
  four hours (six per day, maximum 186 in a 31-day month). Other half-hour
  runs are explicitly reported as not scheduled. The account-only preflight
  costs zero search credits. The service must not spend paid API credits,
  bypass CAPTCHA, reveal the API key, or store private applicant data.
- GitHub schedules can be delayed, so the private Apps Script importer may
  show results from the previous scan. Results older than three hours
  are rejected. The fallback 27 approved ATS/feed adapters continue.
- Only fully remote, material WordPress/WooCommerce/Elementor or frontend/
  website roles can become pending leads. Unknown original date, contract,
  salary and NL work permission remain missing evidence. **No result is
  automatically marked suitable to apply from the Netherlands**.
- GitHub Actions standard runners are free in this public repository,
  subject to GitHub's service limits and policies. Publish uses the built-in
  \`GITHUB_TOKEN\` with contents:write only in the isolated worker job,
  and only after browsing is complete. Keep no secrets in public outputs.

## Directe publieke bronronde vanuit ChatGPT (geen nieuwe login)

Een geauthenticeerde GitHub-connector met het bestaande repo-account kan
**precies** één vaste publieke opdracht geven. Plaats als eigenaar
`Yolol100` een nieuw issue-comment met **exact** `/radar full` op
[het vaste privé-vrije controle-issue #356](https://github.com/Yolol100/vacature-engine/issues/356).
De bestaande `.github/workflows/vacature-public-browser-30m.yml`
verwerkt het GitHub `issue_comment:created`-event uitsluitend wanneer
de issue-ID 356 is, de afzender exact `Yolol100` met GitHub-rol
`OWNER` is en de gehele tekst exact `/radar full` is. Eén comment
start hoogstens één door de bestaande concurrency-guard beheerde **publieke**
scan; het is geen Google Apps Script-hercontrole en geen bewijs van succes.

Verifieer achtereenvolgens het concrete `event=issue_comment`-workflowresultaat,
de geslaagde privacyguard, een daadwerkelijk nieuw
`radar-public-data/latest.json` met 191 actieve bronnen en daarna een
**latere echte** cloud Apps Script-ronde die de publieke resultaten in de
privé-Radar importeert. GitHub Actions krijgt geen Applicant/CV-informatie.
Plaats **nooit** privézoektermen, sollicitatiegegevens of geheime sleutels in
dit publieke issue. Privébeoordeling en handmatige sollicitatie blijven
in het gekoppelde Google Sheet en ChatGPT.

De bestaande cloud `runVacatureRadar`-trigger elke 30 minuten blijft leidend.
Deze issue-command-koppeling voegt geen extra schema, Web App of token toe.
Een onmiddellijke **privé** Apps Script-hercontrole vanuit ChatGPT is hiermee
niet beschikbaar; die vereist afzonderlijk beveiligde Google autorisatie.
Geen extra trigger en geen automatische sollicitaties.

## Best-effort GitHub schedule and Windows backup

GitHub Actions schedules are **best effort**, not a guaranteed timer: GitHub
can delay/drop events. As of 2026-11-21, no \`schedule\` events were visible
for this new workflow even though eight manual runs were recorded and the
workflow was enabled. The user requested a resilient automatic GitHub scan,
so the cron was re-registered at minutes **14 / 44 UTC**, with only the
minute-14 run eligible for the existing free SerpApi 4-hour slot.

On an **authorized, logged-in Windows computer** with GitHub CLI already
authenticated to \`Yolol100\`, optional
\`automation/windows-fallback/Install-Watchdog.ps1\` installs exactly **one**
non-elevated Windows user task named
\`Webactueel Vacature Radar GitHub Fallback\`. It fires every 30 minutes
starting at the next local **:22 / :52** minute, 8 minutes after the
native GitHub cron. It skips when a full/deep/scheduled sweep is active, or when
the actual published \`radar-public-data/latest.json\` is at most 26 minutes old.
A successful smoke or free-account check **never** proves a new snapshot.
If publication is stale and no full sweep is active, the watchdog dispatches
the existing \`mode=full\` public workflow using the **existing local gh CLI
credential**; no new API tokens or cloud services are stored.
The GitHub concurrency group serializes simultaneous dispatches.

The local task never reads private candidate data, does not automatically
apply, does not remove GitHub's native cron, and never treats a dispatch
request as proof of a successful scan. Logs live under
\`%LOCALAPPDATA%/Webactueel/VacatureRadar/watchdog.log\` with no secrets.
For a controlled script upgrade, use \`Install-Watchdog.ps1 -Upgrade\` from a
reviewed checkout. The task owner, 30-minute trigger and non-elevated action
are checked before updating; the prior script is retained as
\`%LOCALAPPDATA%/Webactueel/VacatureRadar/Watchdog.ps1.previous\` for rollback.
The upgrade performs a read-only \`-VerifyOnly\` check (never dispatches).
Rollback of the entire task: \`Unregister-ScheduledTask -TaskName
'Webactueel Vacature Radar GitHub Fallback' -Confirm:$false\` on the same PC.

**Important:** Windows Task Scheduler with interactive user credentials
requires the PC to remain on and the owner to remain logged in. It will
run missed tasks once available, not run while the machine is powered off.
The Windows task and GitHub cron together improve reliability, but do
**not** make the platform's job execution 100% guaranteed. A formal GO
requires at least one real \`event=schedule\` run, or a verified Windows
task dispatch followed by a successful full GitHub job, and a current
\`radar-public-data/latest.json\` plus Apps Script ingest readback.

## Verification

- Run \`python -m unittest discover -s ingestion/tests -p test_scheduled_worker.py\`.
- Run \`node --test automation/google-apps-script/radar.test.cjs\`.
- Manual GitHub smoke: \`gh workflow run vacature-public-browser-30m.yml -f mode=smoke\`.
- Manual real run: \`gh workflow run vacature-public-browser-30m.yml -f mode=full\`.
  Correlate the GitHub run with \`radar-public-data/latest.json\`.
- After the existing Apps Script trigger: confirm an updated
  \`Dashboard\`, \`Broncontrole 30m\` and deduplicated \`Bronvondsten\`.
  **Never claim GO from local tests or a GitHub run alone.**
