# Candidate V5 — one-month policy (not deployed)

The live Register remains authoritative. The selected candidate profile is
`andrew-2026-12-24-v5`: original publication at most 30 calendar days old
(inclusive), actual guaranteed gross monthly contractual base salary at least
EUR 2500, fully remote from the Netherlands, verified high-income contracting
employer under the existing World Bank FY2027 policy, NL hiring eligibility,
Dutch or English language, material WordPress work, no Shopify/marketplaces,
exact history/deduplication, at most five verified roles. Unknown salary or
publication, net/FTE/OTE/estimated pay, ineligible country, and unverified
evidence cannot qualify. No application, sending, automation or register writes
are part of discovery. V2/V3/V4 are historical compatibility only: the candidate
worker scan refuses them once the candidate is explicitly released.

Use the exact 16 public fields in `V5_PROFILE` (both revision fields and
`vacancy_salary_qualification` required), with a fresh controller-issued
`connector-data-first-v1` snapshot. No private history or CandidateEvidence
enters the acquisition worker. The final-review receipt must bind the live
Config and actual official page. The existing source catalog, routes and
host/IP access policy are unchanged. The FourDayWeek fixed API request remains
14 days; its age-15–30 gap is explicit partial coverage, not permission to
broaden provider access. External fallback may plan/hydrate 30 days only with
the exact V5 Config (planning binds the registered report's config digest), and
the existing access-review limits and final verification remain mandatory.

## Separate owner-approved release acceptance
- Confirm the live Register's exact Config is intended to be replaced, preserve
  all historical rows and candidate/application data, update only obsolete
  policy values/descriptions to match V5; verify both revision fields,
  30/2500 and current NL geography. Do not change an existing active production
  policy until the exact reviewed candidate is ready.
- Install the exact reviewed release into the existing release directory and
  explicitly register its engine SHA in the existing fixed connector pin.
  Do not set `ACTIVE_REVISION` to an unverified commit or guess it in source.
  The new `ACTIVE_POLICY_REVISION` rejects old policies for live scan; historical
  offline test/plan compatibility is retained. Private final-review runtime must
  also use the exact approved V5-capable review release.
- In an idle, separately authorized operator window, use the existing
  `regenerate_v5_policy.py` wrapper with fresh V5 controller snapshot, exact
  registered release and approved egress policy. The wrapper maintains existing
  hosts; it refuses a change in host set. Retain the previous file and service
  configuration for rollback; compare the host/IP map and systemd approved
  public IPs exactly, regenerate and verify the plan hash and policy-file
  SHA-256 from the same current snapshot. Do not edit only max_age in a stored
  plan or copy an old plan hash. The helper does not authorize new hosts or
  alter/restart the service. A separately approved operator must update the
  dedicated policy-file hash in service configuration and restart only this
  vacancy service; verify active state and the exact release/plan/hash.
- Fresh owner-gated probe + offline plan must return the pinned release and
  matching policy/egress, 31 sources / 51 routes / zero network pages, with 21
  distinct hosts unchanged. Then one fresh live request ID, no blind replay.
  Read its terminal status and report SHA; discovery is not verified output
  until the separate review confirms the official facts.

No production change, live search, approval or deployment is implied by this
candidate source or its synthetic test evidence.
