# Discovery access benchmark — 2026-11-24 UTC

Measured caller wall time using the same six public pages through a search/open connector. This is a live access sample, not direct HTTP origin timing, an end-to-end repository run, full provider pagination or production alert latency.

| Strategy | First readable | Round ended | Readable |
| --- | ---: | ---: | ---: |
| Serial | 2.461 s | 6.491 s | 5/6 |
| Groups of three | 0.864 s | 3.074 s | 5/6 |
| Rolling pool of three | 0.805 s | 1.801 s | 5/6 |

Scope: WordPress Jobs, We Work Remotely Front-End, Kinsta Careers, one exact
Chromatic Ashby posting, WorkRemotely.eu Netherlands, The Hub. The Ashby exact
role produced an empty application shell on the measured connector path;
it was not counted as read. This is not a finding that the original vacancy is
closed. Raw ATS JSON and RSS were not proven by the benchmark.

One observation per variant; different request order and cache state may
influence results. No performance SLA or linear extrapolation. No applications,
new-match notifications or candidate data were involved.

Decision: use rolling, bounded discovery and explicit per-source outcomes for
the private integration; do not wait on fixed batches. Treat a role as verified
only after exact official evidence, geographic/remote, role and compensation
checks, and history/feedback dedup. Next release gate: a complete timed dry run
against the current active register in an authorized runtime with per-source
pagination and failure reporting; then validate new-only alert delivery
separately. Keep the existing on-demand route and default branch unchanged.
