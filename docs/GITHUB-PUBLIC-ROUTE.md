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

One operator, one run on request: collect, then resolve unresolved links via the
existing authorized public search leg and supply independently verified exact
public ATS role URLs or same-host employer careers-page + role URLs to verify
mode. Assess privately via the existing authorized ChatGPT Business review
route, with manual review as needed, not a second VPS collector. The private
controller alone does register deduplication (URL or normalized company +
title), evidence validation under the current owner-approved criteria and any
authorized register write; Muse owns the register. A link pass is not GESCHIKT.

If the private review yields no verified, suitable new role, the controller
automatically makes one fallback pass over **both LinkedIn and Indeed public
search-index results**, using the existing authorized search capability and the
same approved role families. Treat results as discovery leads, not fit or
application evidence; use genuine vacancy text and resolve a working, current
role-specific application URL for the named hiring party. Apply the same private
register deduplication and owner-approved suitability criteria; the checked,
registered and shown URL must be identical. Missing evidence stays pending.
This is a controller step within the same requested run, not a new collector
adapter, repeat collect run or scheduled task. No protected-site scraping,
login bypass, guessed URLs, new API, added cost or automatic applications.
Report up to five verified suitable new roles, best first, or zero if none.

Before cutover: verify the actual workflow on GitHub, prove the private Business
review consumes the public result, confirm exact URL equality and read back the
register. Automatic backend assessment, the old VPS bridge and full cutover
remain ONBEWEZEN. No parallel VPS collector or schedule; leave the VPS reserve
on standby (do not start or remove it). Retire only the old vacancy collection
runner/pins after successful cutover; preserve the bridge, register, skills,
application history and unrelated services.
