# V6 candidate: no salary or publication age gate (25 December 2026)

Not deployed. The only accepted new revision is andrew-2026-12-25-v6.
Use the exact policy values in deployment/novacloud/plan_v6_candidate.py
for both controller-issued connector snapshots AND the final-review Config.
The ranker additional fit-score keys remain caller-owned. Existing scheduled
shortlist, source owners and application register are unchanged.

- Read existing live release, controller snapshot, engine pin, and egress hash;
  back them up before ANY separately authorized live action. Do not activate PR #469.
- Install the reviewed new commit as a separate release directory, not in place.
  The existing connector_task deployment map is separately release-pinned;
  add the actual installed commit and release directory to REVISIONS and set
  ACTIVE_REVISION only during separately approved activation. Never hardcode
  a guessed commit. The same release must run scripts/one_pass_vacancies.py
  for final review; do not combine a V6 plan with an old final-review module.
- Preflight only (with a fresh existing controller snapshot with the same
  reviewed bindings, exact previous egress file, and explicit current date):
  PYTHONPATH=.:src:ingestion/src python -B deployment/novacloud/plan_v6_candidate.py
  --snapshot <existing-snapshot.json> --egress-policy <existing-egress.json>
  --installed-commit <verified-old-sha> --candidate-commit <verified-new-sha>
  --date YYYY-MM-DD
  This outputs a private candidate plan+egress packet to stdout; it will refuse
  old plan mismatch, changed source/tasks or new hosts. Approved IP map stays
  byte-equivalent in JSON semantics; deployment may update the policy timestamp
  and recompute the final egress file byte hash, using existing mechanism.
- Independently validate both policy snapshots and hashes, fresh connector
  plan and one authorized read-only scan. Existing service/engine fallback,
  existing run-flow.py, egress and pin backup must remain available.
- Preserve prior-application register checks, existing owner/user exclusion
  list and required-language/mandatory requirement evidence. No new browser
  stage or scheduler; the existing SearXNG/browser fallback remains controller
  only. The 4dayweek provider query retains its documented 14-day endpoint limit,
  reported as partial provider coverage; it is NOT a global vacancy age gate.
- V6 uses Europe (EU/EFTA and geographic Europe) plus the existing World Bank
  FY2027 high-income Americas set, with positive NL hiring-market evidence.
  Unknown/old publication and unreported/low salary can qualify, but only if
  role is independently open and all other gates pass. No wage estimate:
  verified original salary text is reported only if explicitly stated.
- Legacy V2/V3/V4 and legacy review-only joint intake remain historical,
  unchanged. Do not use those older entry points to finalize a V6 shortlist.
- The preflight is not an installer. No production switch/new permissions,
  no submissions, no mail, no external data writes.
