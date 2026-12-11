# Exact first-party ATS role checks (not full API/tenant ingestion)

**Operational truth:** live Vacature Register (`Config` and `Bronnen`).
Only an explicitly requested on-demand search is authorized. This contract does
not allow unbounded careers crawling, new paid providers, automated submissions,
periodic searches, or changes to source/application history.

## Providers missing dedicated all-jobs adapters

| Active Register ID | Exact public job detail | Role-bound application | All-jobs feed |
|---|---|---|---|
| `recruitee` | `https://{tenant}.recruitee.com/o/{role-slug}` | exact `/o/{same-role-slug}/c/new` when publicly accessible, or an embedded candidate form | **IMPLEMENTED, OPT-IN ONLY**: one pinned public tenant via the dedicated `recruitee` adapter; no configured deployment instance or tenant in `source-specs.deploy.json`. Public API authentication conditions may change. |
| `talentlyft-ats` | `https://{tenant}.talentlyft.com/jobs/{role-slug}` or `/{brand}/jobs/{role-slug}` | embedded first-party form on the same exact role URL | **NOT IMPLEMENTED**; the advertised API does not authorize arbitrary tenant-scanning. |
| `jobylon-ats` | `https://emp.jobylon.com/jobs/{numeric-id}-{role-slug}` | exact `/applications/jobs/{same-numeric-id}/create` or embedded form | **NOT IMPLEMENTED**; the Jobylon Feed API is customer-specific. |

**Custom-domain caveat:** a public Recruitee tenant feed can return a different
employer-branded `careers_url` hostname (observed from the Channable
public offers feed). This release deliberately refuses such a hostname
until an independent, pinned tenant-to-host ownership binding exists.
A working public offers API is not that binding. A dedicated bounded
public-feed reader now exists but is NOT configured to run in production;
it filters unpinned custom domains without inventing role IDs and never
turns an API response into verified Netherlands employer eligibility.

Only HTTPS exact hostname+tenant+role-path pairs are accepted. The live Register
must independently mark the provider active, including when Google supplied
the result. Reject generic home pages, `/jobs` lists, role-ID mismatches,
other-tenant applications, credentials in URLs, unexpected ports, embedded
redirects, malformed URL encoding and arbitrary endpoints.

## Evidence hierarchy

1. The link resolver only identifies *a plausible ATS provider and role key*.
2. Read one bounded first-party exact job page with no redirect following,
   no cookies/credentials, an 8-second timeout and 1 MiB response cap.
3. Require one matching visible `JobPosting` for the expected company/title,
   a first-party original publication date, and a real role-specific form
   containing candidate fields; a response HTTP 200 alone is insufficient.
4. Keep the employer legitimacy, **fully remote from the Netherlands**,
   contradictory EU-country restrictions, work/submit language, salary policy,
   private CandidateEvidence and prior applications as separate hard gates.
5. No `employer_verified=true` is set by the link/page probe. If uncertain:
   `unverified` or `pending`; never silently recommend or send an application.
6. A 401/403/429/3xx redirect is **UNKNOWN/BLOCKED**; never bypass it.

## Release evidence

- `ingestion/tests/test_exact_new_ats_probes.py`: three providers, malicious
  links, role/apply identity, first-party matches, 302 and Register-active gates.
- `ingestion/tests/test_source_coverage.py`: all three remain
  `live_web_required`, **not** `on_demand_adapter`.
- Root and ingestion unit/regression tests, mutation smoke, Python 3.11–3.13
  GitHub CI, then one bounded read-only reality check.
- Provider API/feed access and positive NL employment eligibility remain
  separate work; do not claim complete source coverage from this change.

Official/public references (public URLs only):
- https://help.talentlyft.com/en/articles/21777-set-up-your-domain-for-the-talentlyft-career-site
- https://developer.jobylon.com/feed-api
- https://help.talentlyft.com/en/articles/21960-what-are-the-differences-between-job-statuses
