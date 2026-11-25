# Recheck one retained role after specialist review

On the existing two-call path, both the discovery run and the subsequent run
with a specialist assessment plan and read catalogues. In a synthetic
one-catalogue run that meant one catalogue call in each stage. The final
ranking stage also rechecked the exact role.

The new trusted, in-process opt-in calls keep one selected, canonical
official ATS observation and its evidence fingerprints in memory:
`discover_local_role(..., role_url)` returns an ordinary report and an
optional private handoff; `finalize_local_role(handoff, assessment)` reloads
the authoritative Register and uses the same screening, exact-page check,
specialist validation and ranking. An inactive source or a stale/unbound
handoff is rejected; newly applied roles are suppressed before HTTP. The
handoff must stay in the same trusted process and be used on the same
Amsterdam calendar date. It is not in the report, not a public CLI input
and not a new persistent snapshot format.

In the unchanged test, stage two used **zero catalogue fetches**, one fresh
Register read and one official-role verification (which may also fetch the
same role’s application route). The resulting ranking matched the ordinary
two-call flow exactly. Changed visible/structured role proof cannot reuse the
old assessment. Changed salary at the same URL, a transient detail failure,
and changed policy or candidate evidence did not rank. This path has no
coverage claim, does not refresh the catalogue-only fields, and does not
merge rankings across captures. No live source, scheduler, application or
alert action was performed.
