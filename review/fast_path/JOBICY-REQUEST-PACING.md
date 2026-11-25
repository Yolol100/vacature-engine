# Jobicy request pacing and cooldown

[Jobicy's provider documentation](https://jobicy.com/jobs-rss-feed) describes
a one-second minimum interval between requests per IP, Retry-After handling
on HTTP 429, and no more than one new automated pass per hour. The public API's
three-hour publication delay makes it a supplemental discovery source, not a
source to count on for earliest alerts.

Four configured Jobicy instances may run concurrently with isolated HTTP
clients. Cursor pacing in one adapter instance did not protect another
instance or a retry. The production-path change proposed on this branch uses
one process-local pacing gate for the exact Jobicy hosts. It serializes
requests, avoids implicit redirects for these hosts, and handles HTTP 429
without a quick retry. A valid Retry-After is honored; a missing or malformed
header suppresses further requests in that process for an hour. Other
employer hosts keep their existing HTTP behavior.

Four real adapter instances with fake transport start at t=0,1,2,3 in the
regression. A 120-second Retry-After test issues only one request before the
cooldown, without blocking an unrelated employer read. The safety scope is
one process: do not run separate Jobicy entry points or parallel scans from
the same IP without an outer cadence and shared cooldown. This does not add
a scheduler or change source ordering. No live throttling, throughput, or
notification timing was measured.

Validation: 340 ingestion tests; 332 engine/CLI tests; 36 review tests.
No change to main or production.
