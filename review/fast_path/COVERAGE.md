# Coverage reconciliation — 2026-11-24 UTC

The current register had 201 active source IDs. Its prior continuation audit
contained 198 of those IDs: 174 checked-content, 10 unavailable, 13 not
reached, and 1 blocked; 3 had no prior row. 77 were marked listing-complete
in that audit (35 API-JSON-complete); those historic completion flags were
not reverified by opening a first page.

A rolling pool of three queried the 16 not-reached or absent routes in
5.347 seconds (web connector wall time). Fifteen exposed listing content;
one was unavailable on this adapter. A separate timed pool reopened 10
historically unavailable routes in 3.616 seconds, with follow-up on
readable paths. Only one more source, Remote Rebellion, clearly exposed a
list of individual vacancies in that check. A generic vendor page,
account prompt, iframe, rendered filter form, or JS shell did not count.
The known blocked route was not retried.

The reconciled union is 190/201 source IDs with an observation of listing
content, mixing the dated audit and this run. It is not 190 sources read in
one run, a full pagination claim or a verified-vacancy count. The fresh
coverage additions are 16 IDs. Strict acceptance for a real full-run
benchmark is a per-source ledger with complete/truncated/blocked/unavailable
states, a wall clock for the same source set, and the official-role verification
step measured separately.

On-demand entry-point readback: the live configuration is exhaustive. The
current implementation runs its broad HTML recovery pass prior to adapter
batches, runs each adapter batch with bounded parallel I/O, writes results
in deterministic order, then evaluates exhaustive results once. The
`--mode check` path returns plan and coverage only with zero source attempts;
it is not a runnable full-search timing. Directory/root listings alone do
not make a whole provider covered. No schedule, application or main-branch
changes were introduced by this coverage check.
