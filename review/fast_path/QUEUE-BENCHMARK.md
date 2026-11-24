# Exhaustive scan: route plan and bounded queue benchmark

The live register snapshot observed on 24 November 2026 contained 249 distinct
active source IDs. With main at `7d35e43f32b3823b28766c93bf50d4cd729fd232`,
the exact exhaustive planner selects 60 adapter instances across 35 distinct
registered IDs (seven batches of eight and one batch of four). The other 214
are not mapped to those adapters. They depend on the public landing route or
separate documented verification, not on a verified full listing snapshot.
This is a plan count from the frozen snapshot, not a live coverage result.

## Measured isolated run

In the cloud environment, an allowlisted read-only run of the actual
`run_once` entry point completed the Kinsta Lever snapshot: three records
in one request (5.738 seconds). The overall restricted run took 5.752
seconds. A second Lever route was deliberately outside the allowlist. The
six selected HTML landing routes failed the stock public URL/DNS preflight
in this environment. No guard was relaxed. No official detail, private
history or final qualification work was run, and no Google query was made.
The active-source-attempt flag was true in this isolated run despite the failed
routes. This demonstrates why attempted is not the same as readable or
complete.

## Offline comparable queue run

A fixed replay drove sixteen source jobs through two batches of eight under
the current three-worker batch shape and through the review rolling window
(three workers, eight pending/ready jobs, one in-flight fetch per provider).
Two simulated sources were slow and one returned a failed result. Both paths
emitted exactly the same results in the same order. Six paired samples,
alternating run order:

- Fixed batches: 0.362, 0.377, 0.371, 0.363, 0.362, 0.404 s (median 0.367 s).
- Rolling window: 0.332, 0.332, 0.334, 0.332, 0.333, 0.337 s (median 0.333 s).

Approximately 9% lower wall time in this fixture, not a live speedup claim.
An independent synchronization fixture verifies that a task in batch two can
start while the slow tail of batch one is still fetching. Tests also verify
one in-flight fetch per provider, three-worker cap, one visit per input,
exact ordering, and a failure that stays a failure. The prototype is not
wired into the production runner, notifier, or schedule.

## Remaining validation

- A ready Google API is called before the free adapters by this entry point;
  the live fallback policy calls for checking free results first. No Google
  request occurred in this benchmark. Confirm the owning invocation and
  enforce the policy before benchmarking with the optional provider enabled.
- Separate Greenhouse board and detail request counts; the stock adapter
  may make up to eight serial detail calls per configured employer route to
  check original publication evidence. Do not drop this check for speed.
- Run a paired live benchmark from a permitted runtime for the same verified
  routes and snapshot, with exact canonical and status parity before any
  main change. Include authorized pagination, original publication data,
  remote and salary checks, and private deduplication in a separate full
  acceptance run. Do not switch on alerts based on these timing figures.
