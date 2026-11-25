# Fifteen vacancy source checks in batches of six

Date: 2026-11-25 UTC. Batches 9–23 contain 90 distinct, active Register source IDs
not counted in batches 1–8, bringing the running total to 138 source-route
checks. This is not a total of complete catalogues or of verified vacancies.

- [Batches 9–13, 30 sources](SOURCE-ROUTES-09-13.md)
- [Batches 14–18, 30 sources](SOURCE-ROUTES-14-18.md)
- [Batches 19–23, 30 sources](SOURCE-ROUTES-19-23.md)

## What was measured

The direct checks stopped at DNS preflight, before robots or catalogue HTTP
requests. The available paired device was offline. This is an execution
limitation, not 90 provider denials, closures or empty feeds. No DNS/network
control, robots policy, authentication, or rate limit was bypassed.

Separately, all 90 source routes were investigated using provider-owned
pages, public ATS tenants, or first-party API docs through the public web
reader. Its snapshot age can differ from direct live HTTP. The reporting
helper independently checks source IDs and batch membership and refuses to
count non-readable transport as authoritative catalogue evidence.

| Evidence from the indexed source review | Count |
| --- | ---: |
| Reconciled visible listing scope | 3 |
| Partial listing evidence | 59 |
| Explicitly empty in the employer's indexed positions section | 11 |
| Directory, general application, or API documentation | 12 |
| Public evidence inconclusive | 5 |
| **Total** | **90** |

Seven of the 59 partially verified sources also reconciled their displayed
counts in that one indexed view, without proving automated coverage. Among the
three reconciled listing scopes, Netlify's six entries were five roles plus a
talent pool. An explicit indexed zero is never used as production closure data.
Direct scanner catalogues validated in this round: **0/90**.

## Changes worth carrying forward

- **Correct source identities first.** Automattic's old jobs route is a scam
  warning, not its current vacancy inventory. Follow its first-party
  Work With Us link to the live role list. GoDaddy's search route and Human
  Made's employer-confirmed Workable board are candidates for revalidation.
  A similarly named company must not stand in for Pantheon.
- **Prioritize official, focused routes.** Sanity's official application links
  establish its Ashby tenant as a candidate. On a permitted scanner, validate
  the documented public endpoint against its employer board before switching
  or granting closure authority. Exclude talent pools and deduplicate location
  cards by exact job identity.
- **Polling limits are per provider.** [Jobicy](https://jobicy.com/jobs-rss-feed)
  permits new automated passes no more than hourly, with sequential cursor
  pages at least one second apart. [Remotive](https://remotive.com/remote-jobs/api)
  delays its free data by 24 hours; keep it out of the fast-alert tier.
  [Remote Landers](https://remotelanders.com/api) documents a separate server URL
  and link/attribution requirements. [RemoteJobs.org](https://remotejobs.org/developers/api)
  applies a shared API limit; a bounded v2 window does not prove whole-query
  coverage. [We Work Remotely](https://weworkremotely.com/remote-job-rss-feed)
  separately documents category feeds and attribution.
- **No alert or application outcome.** No role was promoted to a verified
  match. Source discovery, successful polling, original publication time, role
  fit, and alert delivery remain separate checks.

Validation: 90/90 reconciled IDs in exact groups of six; 36/36 offline review
tests passed. No change to main, the live Register, operating cadence, or
notifications.
