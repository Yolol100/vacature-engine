# Source coverage: batches 4 and 5

## Batch 4: six exact data routes

One initial three-worker pass over six known public routes took 11.503 s.
Five returned parseable data. Workable returned a redirect, which the probe
did not follow. We separately validated the explicitly identified Workable
widget URL from the response and the existing employer route evidence.

| Source | Evidence | Scanner disposition |
|---|---|---|
| [Hostinger](https://www.hostinger.com/career) | [Ashby response](https://api.ashbyhq.com/posting-api/job-board/hostinger?includeCompensation=true): 41 listed, unique URLs. A separate adapter-level attempt received HTTP 403. | Candidate config only, not a verified repeatable route. No retries against 403. |
| [team.blue](https://careers.team.blue/jobs.rss?per_page=100&offset=0) | 92 unique GUIDs in the first page, 0 at offset 100. Prior six smaller pages in the Register also totaled 92. | One larger documented page and a single boundary check instead of six page requests. Stock Teamtailor adapter only accepts Servebolt. New parser in review only; employer brands on other hosts remain unresolved. |
| [Huzzle](https://apply.workable.com/api/v1/widget/accounts/huzzle) | 2,124 rows, 510 distinct shortcodes; 1,614 rows are repeated codes. | Do not use the current cap-and-truncate adapter. Group location variants before filtering, prove per-code consistency, and retain an endpoint size cap. |
| [RemoWork EU](https://remowork.life/job-feeds) | 100/100 distinct RSS GUIDs. Provider states latest 100 and 15-minute refresh. | Bounded discovery feed, not full inventory or original posting evidence. |
| [Dev Remotely NL](https://devremotely.com/feeds/netherlands.json) | 42/42 distinct IDs. All 42 have a 1970 publication date. | Use as discovery only. Reject timestamp as freshness evidence; verify original employer date before alerting. |
| [RemoShift](https://remoshift.com/developers) | One matching record, total 1, on the documented open WordPress/NL query. | Only that query reached the end. Provider refreshes hourly; do not poll more often. Preserve source attribution. |

## Batch 5: six employers

- [Infinum](https://infinum.com/careers/): two specific roles (US business
  development and Croatian cybersecurity), alongside a general application.
  The Netherlands is mentioned on the general application, not proof of a
  matching live role.
- [Vaimo](https://careers.vaimo.com/jobs.rss?per_page=100&offset=0): documented
  public feed returned 23 unique GUIDs in one request. The
  [exact Lead Frontend role](https://careers.vaimo.com/jobs/8212878-lead-frontend-engineer)
  lists Toronto despite the fully remote label. No Dutch eligibility proven.
- [Xfive](https://www.xfive.co/jobs): the open-positions section points to a
  broad Work at Xfive entry, not a separately proved role.
- [Sylius](https://sylius.com/company/join/): explicit Web Designer listing,
  remote and PLN B2B pay; the exact listing did not establish the Dutch
  location and original date requirements.
- [10Clouds](https://10clouds.com/careers/) and
  [Codeable](https://codeable.applytojob.com/): explicit no-openings notices.

The parser is pinned to these two Teamtailor employers and parses RSS without a
network client. Tests cover duplicate IDs, malformed and empty pages, foreign
role hosts, and provider date distinct from verified original publication.
The existing production scanner and notifications are unchanged.
