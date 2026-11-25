# Public catalogue checks, 25 November 2026

A browser-based reader fetched official public responses. The local review
runner replayed parsed responses through its HTTP client and Greenhouse adapter,
with a mocked transport and a temporary database. No job descriptions or raw
payloads are retained here.

| Source | Evidence | Result |
| --- | --- | --- |
| [Storyblok Greenhouse](https://boards-api.greenhouse.io/v1/boards/storyblok/jobs?content=true) | Configured review request replayed | 11/11 exact provider IDs; all 11 original publication fields preserved; no date detail request |
| [GitLab Greenhouse](https://boards-api.greenhouse.io/v1/boards/gitlab/jobs) | Minimal response replayed with the exhaustive planner limit of 400 | 248/248 exact IDs; all 248 original publication fields preserved; ID `8860287002` from row 81 was normalized; no date detail request |
| [That Works v1](https://careers.thatworks.agency/api/v1/jobs) | Browser response replayed through the standalone review parser | 6/6 unique roles; no original publication dates; the catalogue timestamp was not substituted |
| [Kinsta Lever](https://api.lever.co/v0/postings/kinsta?mode=json) | IDs extracted from the browser's rendered response only | 3/3 expected UUIDs; rendered response was not valid JSON, so there is no adapter replay or scanner parity claim |

Storyblok and GitLab both reconciled response totals without quarantine. The
reader truncated GitLab's larger `content=true` representation, so that exact
configured route was not replayed. The browser response, local replay, and
live scanner transport are distinct measurements. The checks establish no
current match, full source coverage, alert delivery, or production change.
