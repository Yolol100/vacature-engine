# Bounded official-job verification from discovery boards

Authoritative configuration: live Vacature Register `Config` and `Bronnen`.
The discovery runner operates **only when explicitly requested**. This document
does not authorize cron, GitHub scheduled searches, provider upgrades, CV export
or automatic applications.

## Decision path

1. A candidate survives live source activation, exact URL, role-family,
   explicit geographic mismatch and application-history checks.
2. If its URL already references an approved, role-specific ATS tenant, a
   bounded first-party role/application GET checks the listing. A GET or
   `JobPosting` snippet alone does not verify employer ownership.
3. A `remotejobs-org` or `wordpress-jobs` discovery role may have its exact
   public job-detail HTML read once. Only one unique, direct, role-specific ATS
   link from an active provider may be probed; ambiguous and unsafe links fail
   closed. Google results may use these boards only if the board itself is
   separately active in the Register.
4. A `himalayas` role uses the supported JSON route
   `GET https://himalayas.app/jobs/api/companies/:company/jobs/:slug`.
   The provider protects its public HTML job pages against automation.
   API 200 means only that its matching `guid`, company and title are
   currently in the provider listing; 410/404/429 are logged distinctly.
   `locationRestrictions` are a *provider* region hint. `pubDate` is last
   updated, not an original employer publication timestamp.
5. A direct ATS hint from Himalayas can be checked independently, but
   any Apply action displayed for that API-sourced listing must preserve
   its `applicationLink` unchanged (provider requirement). Keep the
   original provider attribution. No application is submitted by this code.
6. Exact first-party employer identity, original date, fully remote work,
   permission to work from the Netherlands, role-specific application
   form, work/application language and private candidate fit are separate
   hard gates. Unknown = pending, not verified.

## Safety and budgets

- Restrict board GET to statically recognized source IDs and exact job paths.
- Restrict first-party ATS GET to known approved providers/tenants, HTTPS,
  the exact job ID, no redirects, short timeout and 1 MiB HTML cap.
- Restrict Himalayas to the constructed exact API job endpoint; 256 KiB JSON
  cap; no private credentials, cookies, CVs or applicant details.
- Default on-demand review budget is at most ten candidate verification
  attempts, with a run-local cache. Each candidate may need a provider/board
  check and one exact ATS role/application check.
- `board_pages_checked`, `board_api_checks`, `discovery_ats_probes`
  and `official_pages_checked` are separate audit counters. Successful
  board/API requests must not inflate confirmed official ATS page counts.
- Unit/regression tests exercise positive/negative role-ID, company/title,
  provider activation, redirect, unsafe host, unknown response, budget and
  duplicate-application cases.

Provider references:
- https://himalayas.app/docs/remote-jobs-api
- https://himalayas.app/terms
