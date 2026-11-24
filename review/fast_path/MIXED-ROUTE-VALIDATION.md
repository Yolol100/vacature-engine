# Mixed-route validation — 2026-11-24 UTC

The live active source set was re-read before testing: 231 unique IDs. Compared
with the 201-source first-pass snapshot, 30 IDs were added and none removed.
The new 30 starting URLs were probed using four rolling workers, and 29
were readable in 7.109 seconds. This is an incremental entry-point check,
not a new simultaneous full-catalog scan. An explicit no-openings message,
a generic page and a complete paginated result are distinct outcomes.

The existing repository's guarded pagination adapter was exercised on the
two exact, active, public routes it supports, concurrently across hosts.
Results: Undutchables reconciled 65 unique records across three pages and
re-read page one; 14.589 seconds. The Hub failed TLS validation at 0.691
seconds; no insecure retry. The permitted web route could read the public
landing page, but not the requested pagination. Total adapter wall time
14.591 seconds. This is technical listing coverage, not role eligibility.

The subsequent checks used official employer/ATS evidence for representative
international roles. Filters excluded an open ATS record with an old
publication timestamp despite a recently indexed copy; kept compensation
or date unknown rather than guessing; and withheld a role whose official
text described hybrid arrangements. Register history was cross-checked for
the key old-posting example. No candidate identities or application history
are included here.

The review component also now enforces the run deadline while its caller
pauses to process an earlier result. The regression failed on the original
code and the fixed suite passed all eight tests. A timely buffered result
still survives a slow consumer. No main-branch, live-skill, scheduler, or
notification changes. This mixed-route section is not evidence of a complete
end-to-end run across 231 sources and does not clear the delivery phase.
