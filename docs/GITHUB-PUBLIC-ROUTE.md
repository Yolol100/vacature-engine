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

One operator, one run on request — complete this five-step checklist:

1. **Collect once.** Follow the current owner-approved canonical policy in
   `Config!B123` and the owner skill `vacature-search`. Use the reviewed
   GitHub plan and authorized search-index legs in step 1a. Use LinkedIn and
   Indeed in the authorized ChatGPT webbrowser in step 1b only if zero new
   candidates remain after dedupe. Any returned roles pass through the same
   dedupe, preselection, assessment and linkcheck. Record unavailable legs;
   do not bypass provider restrictions, start a second VPS collector, change
   access, add an API, scrape protected sites, perform automated mass extraction,
   incur costs or repeat collect. Current SearXNG availability is ONBEWEZEN.
2. **Deduplicate.** Consult Muse's existing private register. Match on exact URL
   or stable ATS ID; company + normalized role title is a review hint, not
   automatic identity. Consolidate confirmed duplicate observations before review.
   No register data in the public collector artifact.
3. **Assess fit privately.** The live engine-run alone applies the current
   canonical policy and the owner skill's step 4. At most one bridge chat per
   run; no chat per vacancy or manual assessment fallback. Werkchat Muse
   provides control and advice on the run report only. Missing decisive evidence
   stays pending.
4. **Verify one exact link.** Reuse same-run evidence where sufficient;
   otherwise check the actual current role and application route once through
   the authorized exact-link check (independently verified public ATS role URL
   or same-host employer careers-page + role URL), with one targeted follow-up
   only for genuine ambiguity. Do not guess a URL or bypass a denial. A link
   pass alone is not GESCHIKT; checked, registered and shown URL must be identical.
5. **Report and register.** Show up to five verified suitable new roles; rank by
   evidenced fit only when there are more than five suitable roles, not guessed
   scores. If none, report zero. Update/read back
   the existing register only through Muse's authorized private route.
   Report actual completed steps (x/5), source and candidate counts,
   deduplicated and verified suitable counts, and pending reasons; no invented
   percentage or score. No separate reporting template, new schedule or automatic
   application, and no private data in public artifacts.

GitHub implements public collection with its bounded link checks, an exact
public-role verify mode and public evidence counts/statuses. It does not
implement the external search legs, private register dedupe or fit decisions,
private register writes or the controller checklist; those are private
controller responsibilities, not new collector adapters.

Historical cutover notes: the #477 candidate described above did not prove
automatic backend assessment or the old VPS bridge. This document is public
collector documentation, not a live release pin, policy or run receipt. Follow
the current canonical policy and owner skill; verify the active engine and
receipt before an explicitly requested run. No parallel VPS collector or
schedule; leave the VPS reserve on standby (do not start or remove it).
Preserve the existing bridge, register, skills, application history and
unrelated services.
