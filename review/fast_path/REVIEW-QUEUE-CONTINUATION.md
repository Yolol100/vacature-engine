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

## Process several batches with one discovery pass

On the same exhaustive command, `--review-batch-size 6` processes the
selected window against one in-memory queue, in groups of at most six.
The lower of the two existing live verification limits still caps the entire
run, not each group. The report lists actual group sizes and any rows left.
Final ranking and existing eligibility and history checks still operate on the
full processed window. A new command using the cursor still repeats source
discovery; there is deliberately no persisted raw listing snapshot.

An offline fixture used six provisional rows, a five-check global allowance
and group size two. One source-discovery pass produced groups 2, 2 and 1,
five distinct official probe attempts and one explicit deferred candidate.
It demonstrated request reuse, not real-provider latency, eligibility or
delivery. No production path or schedule was enabled.

## Internal verification can start when a detail fetch finishes

Previously, ordered prefetch drained the entire group before any eligibility
check. With the opt-in batch flag, each completed first-party result can pass
through the existing verification gates immediately. The caller still waits
for the complete report; deterministic pending order, final ranking and the
per-run verification limit are unchanged. Other probe types and the next
batch still wait for the current group. No partial match or alert is emitted.

In five offline repetitions per path, six candidate details included one
250 ms held response and one fast candidate with synthetic specialist proof.
The baseline is the unchanged ordered-prefetch path over the same queue.

| Median elapsed | Ordered | Completion-driven |
|---|---:|---:|
| Fast candidate detail finished | 12 ms | 12 ms |
| Fast candidate passed specialist verification | 253 ms | 13 ms |
| Complete report returned | 253 ms | 253 ms |
| Detail attempts | 6 | 6 |

The regression checks actual verification/ranking, equal reports apart from
batch metadata, and release of the held job after the fast job is verified.
These are fixture measurements, not live timings or an alert-delivery claim.
