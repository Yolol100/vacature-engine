# Source coverage: batch 6

Six registered sources, no production changes. Each WordPress request used
the documented [REST pagination headers](https://developer.wordpress.org/rest-api/using-the-rest-api/pagination/),
a strict body size, and no redirect following.

| Source | Verified observation | Scope |
|---|---|---|
| [Elementor Careers](https://elementor.careers/explore/) | One unique published post, 1 of 1 per REST headers. Ingest gate 4.482 s. | Catalog read; one DevOps role, not a frontend match. |
| [FUN Studio](https://thisisfun.studio/careers/) | One unique published post, 1 of 1. Ingest gate 7.399 s. | Catalog read; REST date is December 2025, not a fresh lead. |
| [Sama Talent](https://samatalent.com/job/) | 91 unique published posts, 91 of 91 on one page. Ingest gate 6.642 s. Previously 80 in the Register snapshot. | Current collection read, not 91 new roles or recommendations. |
| [WP Career Hub](https://wpcareerhub.com/jobs/?feed=wch_jobs) | 72 RSS entries, 72 distinct keys, no empty IDs, 6.119 s. The [index](https://wpcareerhub.com/jobs/) also reports 72. | Discovery only; feed dates and index flags do not prove original employer publication or open status. |
| [Jobylon](https://support.jobylon.com/en/articles/69909-embedding-your-published-jobs-on-your-career-page) | Generic root unavailable to this reader; vendor describes employer-specific credentials and IDs. | No proof of an accessible global feed; no guessing IDs, login or retries. |
| [WorkRemotely.eu NL](https://workremotely.eu/remote-jobs/netherlands) | Page reports 1,064; provider says its index updates daily. | Visible landing and reported total only, not a complete enumerated catalog or suitable alert latency. |

The review WordPress validator refuses inconsistent pagination, off-site role
links and duplicate IDs; only matching inventory headers and exact content
yield listing-scope evidence. This is not proof of role freshness, eligibility,
current application status or salary.

## Alternate-route acceptance

The stock caller reserves mapped IDs before adapter execution. That can
suppress even owned alternate discovery when an approved mapped source later
fails or returns partial observations; the attempted counter is insufficient.
The review planner explicitly separates a transient failure, partial result,
complete control, denial, rate limit, and unknown result. It creates no
network requests itself, must receive separately approved employer IDs,
and does not treat a plan as an observed recovery.

An actual comparison: the Recruitee candidate for Shopware returned seven
records in batch 1 including the general application. The
[official employer listing](https://careers.shopware.com/en/) was successfully
read as a separate route for the same source ID, and showed six concrete
recruitment links. That corroborates the split; it does not make the
production Recruitee adapter a complete-snapshot closure authority. Exact
role-ID reconciliation was not performed. Transient-failure and complete
controls were deterministic tests, not simulated live outages. No denied
route was overridden.
