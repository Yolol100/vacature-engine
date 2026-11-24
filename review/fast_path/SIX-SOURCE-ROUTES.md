# Source coverage in batches of six

Frozen Register count: 249 active IDs. The inventory puts each ID in exactly
one sorted batch: 41 batches of six, plus a last batch of three. The inventory
does not make requests, and a planned mapping is not a successful source read.
No Register, production config, scheduling or private application data changed.

## Batch 1: official employer endpoints, wired only in review

Tested all six through the existing ingestion runner with a temporary SQLite
database: 11.571 seconds, six successful fetch/normalization outcomes,
90 distinct source records, no quarantine. Raw JSON checks also matched record
counts, found no duplicate IDs and used exact endpoints without following
redirects. These are not 90 matched vacancies.

| Employer | Official route | Records | Limits |
|---|---|---:|---|
| Eneba | [Ashby](https://api.ashbyhq.com/posting-api/job-board/eneba) | 34 | Ashby's last publication is not necessarily the original date. |
| Superside | [Lever](https://api.lever.co/v0/postings/superside?mode=json) | 16 | Still confirm original publication and eligible locations by exact role. |
| Storyblok | [Greenhouse](https://boards-api.greenhouse.io/v1/boards/storyblok/jobs) | 12 | Listed count matched provider total. Original date enrichment intentionally outside this request-count test. |
| Shopware | [Recruitee](https://shopwareag.recruitee.com/api/offers/) | 7 | Includes an open application; adapter does not treat absence as closure. |
| Netguru | [Workable](https://apply.workable.com/api/v1/widget/accounts/netguru?details=true) | 21 | Includes an open application; exact role eligibility still needed. |
| Hygraph | [Recruitee](https://hygraph.recruitee.com/api/offers/) | 0 | Explicit empty jobs feed matches [its careers page](https://hygraph.recruitee.com/); separate talent pool. |

Existing planner: 60 adapter instances for 35 Register IDs. With review
specs: 66 instances for 42 IDs (six employer IDs, plus the Recruitee
provider ID). A mapped provider ID is not a complete scan of its tenants.
207 IDs still have no deploy mapping in this projected case. The review
specs require independently active provider and employer IDs; they are not
loaded by the default runner. The run did not verify automatic polling
permissions, role fit, original date, pay or cross-run deduplication.

## Batch 2: first-party HTML, official detail overrides listing

- [Melapress](https://melapress.com/careers/) and [Beaver Builder](https://www.wpbeaverbuilder.com/jobs/): explicit no-openings messages.
- [WPZOOM](https://www.wpzoom.com/careers/) lists a role, but the
  [exact detail](https://www.wpzoom.com/careers/wordpress-front-end-developer/)
  explicitly does not accept new applications. Do not alert based on the list.
- [Refokus](https://www.refokus.com/careers): four visible role cards.
- [Boldare](https://www.boldare.com/career/offers/): three visible offers, talent pool separate; no confirmed Dutch work-location match.
- [Saucal](https://secure.collage.co/jobs/saucal): three visible role links; confirm individual location, pay and date.

These six were read through the public web interface, not assigned production
adapters. An explicitly empty board differs from a failed page or an open
application.

## Batch 3: false positives and unavailable pages

- [EvoEX](https://evoex.eu/en/careers/) and [Gravity Forms](https://www.gravityforms.com/careers/):
  no active recruitment, with unsolicited or future applications separately available.
- [Ecom Landers](https://www.ecomlanders.co/careers/): two relevant role blocks;
  no proven original date and minimum pay.
- [StoreApps](https://www.storeapps.org/careers/): read timed out this round,
  so no new catalog result was claimed.
- [Upstatement](https://upstatement.com/jobs): indexed official page reports no
  openings, but its older cache prevents treating that as a fresh empty snapshot.
- [SiteCare](https://sitecare.com/careers/): its official listing links to a role-specific
  application page; original date and minimum pay not demonstrated.

Remaining: verified permissible routes for the uncovered IDs, then a
same-snapshot comparison of the full workflow before any alert activation.
For restricted sources, settle on official search, first-party alerts or an
explicit unavailable status, not scraping or a synthetic zero.
