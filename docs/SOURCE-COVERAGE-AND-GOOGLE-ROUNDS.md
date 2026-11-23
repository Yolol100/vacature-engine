# Source coverage and bounded Google discovery

**Operational truth:** Live `Vacature Register` tabs `Config` and `Bronnen`.
GitHub is not a vacancy-search entrypoint. GitHub Actions runs only CI.

On an explicit ChatGPT `vacature-search` request:
1. Read the live policy and active source IDs; record real attempts, not
   theoretical or cached counts.
2. Search employer/ATS first; Google and existing free feeds are supplemental
   and never automatically prove authenticity, age, NL eligibility or fit.
3. Default route: use bounded, rotating X-ray/source expansion. Stop once
   the verified output target is met; unverified observations cannot stop expansion.
   Exhaustive Register mode: do not stop at the target. Attempt all active
   registered sources once through approved ATS/feed adapters or bounded public
   landing-page checks, recording inaccessible/unsupported routes explicitly.
   Landing-page reachability is **not** verification of job availability.
4. If a provider fails, report `unknown/blocked`, never zero opportunities.
   Do not modify source priority from a failed index check.
5. Keep public source observations separate from private CandidateEvidence.
   Source-health updates require owner authorization and readback.

The optional `scripts/one_pass_vacancies.py` is a technical helper called only
within an authorized on-demand workflow. It is not a scheduler or separate
policy owner. `source-specs.deploy.json` and `source-specs.google-optional.json`
are technical source targets filtered by the Register, not a second registry.

## Full on-demand 195-source workflow (24 November 2026)

The live Register contains 195 active sources at this checkpoint; this is **not**
a hard-coded count. `Config.vacancy_search_mode=exhaustive_all_active_sources`
and `vacancy_search_stop_when_target_verified=FALSE` now request a complete
**attempt** of active approved adapters and public landing/listing sources. The
existing network runner is not a full-site crawler for every one of these
sources. Only the live job-specific content, relevant filtering and all listing
pagination prove an individual source was scanned deeply.

Required sequence after a user explicitly says "Zoek vacatures voor mij":

1. Read live Config, all active Bronnen, Vacatures, Applications, Feedback and
   applicable private CandidateEvidence under its original access controls.
2. Search every registered source by WordPress, WooCommerce, Elementor, webdesign,
   Shopify storefront, ecommerce and frontend roles, including part-time.
   Inspect listing pagination, complete official ATS job pages, NL remote
   eligibility and salary. Do not stop when five are found.
3. If fewer than five fully verified matches remain, use Google/X-ray with
   recorded queries, then the public web/browser route for both known and new
   jobboards. A Google hit is discovery only; verify the exact employer job.
4. Use a real browser only where the connected ChatGPT product supports it.
   `Browser.list_tabs/get_tab_context` in Chat mode only reads existing tabs.
   Cloud Browser navigation is a Work-mode capability; never claim it ran in Chat.
   If unavailable, record the missing capability and `partial`.
5. Keep source snapshots, attempted versus truly fully scanned counts, pagination
   cursors, actual URL observations, duplicate checks and evidence of salaries.
   Unknown pay or work geography remains pending, not a verified result.
6. Provide at most five real matches with separate user-V6-derived CVs,
   exact two-paragraph cover letters and actual employer form questions.
   Never submit or run unattended background sweeps.

Technical offline audit helper (reads manually prepared **public-only** source
snapshot and inspection evidence; performs NO network access):

```bash
python scripts/deep_search_handoff.py --active /path/active-sources.json \
    --ledger /path/run-source-evidence.json --verified 0 --target 5 \
    --google-attempted --out /path/deep-search-handoff.json
```

Its `coverage_claim=complete` refers only to actual evidence that every
registered source's **relevant listing pagination** was inspected; it is never
a guarantee that all internet jobs were discovered. Tests are synthetic:
`python -m unittest discover -s tests -p test_deep_search_handoff.py -v`.

**Change safety:** the GitHub repository contains only public software,
synthetic QA and documented routes. CVs, CandidateEvidence, mailbox material
and application status stay private in the source-of-truth Register.
No paid SerpApi, scheduled scans, auto-application or CAPTCHA workarounds.
