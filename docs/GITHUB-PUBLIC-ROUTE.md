# GitHub public vacancy route (candidate)

Restores the existing manual one-pass workflow name, not the old private Sheets
credential route. At the #477 baseline, the reviewed 33 sources / 58 public tasks
in [github-public-plan.json](../ingestion/github-public-plan.json) are projected
from the public source configuration, excluding policy, register snapshot and
personal history. Neither LinkedIn nor Indeed is configured in that plan or
[source-specs.deploy.json](../ingestion/source-specs.deploy.json).
Collection uses the existing guarded PublicReader; no provider denial is
bypassed. The artifact is **public discovery evidence only**, no candidate fit,
no private history, no full page bodies and no register writes.

One operator, one run on request: collect via GitHub, then use the existing
authorized SearXNG search on the VPS as a supplemental leg if reachable through
its existing approved interface. Current SearXNG availability is ONBEWEZEN; if
unavailable, record that fact without changing access or starting a VPS
collector. Resolve unresolved links with the authorized search route; verify an
independently verified exact public ATS URL or same-host employer careers-page
+ role URL if available. Assess privately via the existing authorized ChatGPT
Business review route, with manual review as needed. The private controller
alone does register deduplication (URL or normalized company + title), evidence
validation under the current owner-approved criteria, and any authorized
register write; Muse owns the register. A link pass is not GESCHIKT.

If no verified, suitable new role remains, the controller makes one fallback
pass using normal **LinkedIn and Indeed searches** in the user's current
authorized signed-in Chrome/ChatGPT Browser session, in separate tabs, where
available. Use the same approved role families. Public search-index results
are a fallback where direct access is unavailable; do not use them to bypass
site restrictions. No new login path, automated protected-site/mass scraping,
guessed URLs, new API, added cost, repeat collect run or automatic applications.
Treat results as discovery leads, not fit or application evidence; use genuine
vacancy text and resolve a working, current role-specific application URL.
Apply the same four owner-approved questions: material WordPress ecosystem work;
location-independent remote work and allowed employer region; named party with a
genuine application route; no explicit incompatible restriction. Missing evidence
stays pending; the checked, registered and shown URL must be identical.
Report up to five verified suitable new roles, best first, or zero if none.
These are controller steps in the same requested run, not collector adapters
or scheduled tasks.

Before cutover: verify the actual workflow on GitHub, prove the private Business
review consumes the public result, confirm exact URL equality and read back the
register. Automatic backend assessment, the old VPS bridge and full cutover
remain ONBEWEZEN. No parallel VPS collector or schedule; leave the VPS reserve
on standby (do not start or remove it). Retire only the old vacancy collection
runner/pins after successful cutover; preserve the bridge, register, skills,
application history and unrelated services.
