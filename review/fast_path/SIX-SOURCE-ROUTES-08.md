# Batch 8: six employer catalogues and a snapshot regression

Independent, one-off read-only probes on 2026-11-25 UTC. A bounded four-worker harness
made eight catalog/schema requests across seven hosts in 19.939 s including
robots preflights; no automatic retry on denial, redirects, or submissions.
That elapsed time includes the schema and a duplicate-representation check; it
is not a benchmark of a complete vacancy scan or match notification.

| Employer | Observed on this run | Status and consequence |
| --- | --- | --- |
| That Works Agency | [Documented v1 JSON feed](https://careers.thatworks.agency/api-policy) and OpenAPI responded. Six unique slugs matched total 6, no pagination field, six same-employer role-specific apply paths. The review parser validated all six. | Strong candidate for automated discovery. The feed timestamp is not role publication. The official Shopify developer and UI/UX designer pages prove advertised remote scope, not posting date or pay. |
| Webflow | Current [Webflow careers page](https://webflow.com/company/careers/roles) included 31 unique Ashby role UUIDs. The exact configured compensation-feed request returned HTTP 401. | The careers page was readable; direct adapter parity is not proved. No retries, alternate query parameters or credential changes. Do not treat 401 as an empty catalogue. |
| Framer | [Open roles](https://www.framer.com/careers/) had nine role-specific links in the active role component. | Listing scope only. Remote labels do not prove Netherlands eligibility or freshness. |
| Shopify | [Careers](https://www.shopify.com/careers) direct response contained 120 unique role-path UUIDs in the raw HTML/loader state, covering all 25 initially displayed UUIDs; the same body advertised 120 total. Separately, the indexed public view said 119. | 120/120 **same-response** inventory, not a permanent number. Do not sum overlapping categories or substitute the indexed count for the direct snapshot. |
| BruntWork | [Search](https://apply.bruntworkcareers.co/search) direct response contained 624 distinct role IDs in links and the same 624 in embedded state, with exact set equality. | Verified inventory for this response. No inference of salary, publication or country scope. |
| Themeco | [Careers](https://theme.co/careers) exposed three specific role headings; all share one generic application URL. | Keep separate listing observations by employer and role, but do not treat the shared page as individual vacancy verification. |

## Ashby snapshot integrity

The unpatched adapter silently discarded a posted row with no title or URL and
could still report a complete snapshot. Independently reproduced that result in
temporary SQLite using synthetic rows (five malformed cases failed the new
assertions against main). No live disappearance or false closure was observed.

A review-branch patch now counts invalid listed rows as quarantined while
retaining valid siblings. This prevents the incomplete input from increasing
missing/closed counts. Explicitly unlisted rows still do not count as errors:
a known row closes only after the existing two complete absence observations
in the control test. No applicant data or history is part of the repository.

Validation: 322 ingestion tests, 329 engine tests, 32 review tests pass.
No production configuration, deployment, interval or alerts changed; no
source result was promoted to a verified match in this batch.
