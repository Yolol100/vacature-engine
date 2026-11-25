# Candidate verification continuation (review only)

Re-running the same exhaustive scan could spend all its verification slots on
the same first candidates. The previous caller had no way to request a later
window. There is now an opt-in CLI argument:

1. Add `--review-cursor start` to an existing exhaustive on-demand command.
2. Repeat the same command with `--review-cursor <next_cursor>`, using the
   value under `review_window` in the previous output file.
3. A null next cursor means the end of this screened candidate queue, not
   completed source coverage or verification that every candidate qualifies.

Each run respects the smaller of the two existing candidate/official-check
budgets, and uses the existing evidence and ranking gates. The cursor is bound
to the ordered, deduplicated URL sequence and Amsterdam scan date. It does not
store applicant evidence, page responses or rankings. If membership, order,
or date changes, the continuation is rejected before official detail requests;
restart from the first window rather than silently dropping a new candidate.
Only the current window is scored. Discovery is repeated on each invocation:
there is no durable capture, scheduling, automatic alert or merged ranking.
The default invocation behaves as before.

The offline five-candidate fixture with a check limit of two verified distinct
windows of 2, 2, and 1, including reversed observation input on continuation.
No unverified role became a recommendation. Removing an eligible URL or
advancing the date rejected continuation before any detail request. Sources,
Register, production jobs and alerts were not changed.
