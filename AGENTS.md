# vacature-engine repository agent contract

## Scope
- This repository provides deterministic vacancy normalization, filtering/ranking helpers and isolated public ingestion.
- Muse owns vacancy policy and the live Vacature Register; `webactueel-workflow` remains the sole cross-skill controller. The register remains authoritative for candidate evidence and application history; this repository must not become a second scheduler or policy owner.
- Never infer candidate experience, application status, work authorization or sensitive facts.

## Agent capability and impact policy
- Classify every intended action as `read_only`, `safe_write` or `high_risk_write`.
- `read_only`: inspect/search/test without external mutation.
- `safe_write`: bounded, reversible repository/runtime changes with preflight, deterministic inputs and exact readback.
- `high_risk_write`: submissions, mailbox mutation, account creation, destructive changes, permission/security changes, production deploys or broad external mutation. These remain outside the engine unless an owning workflow explicitly authorizes them.
- Tool availability or green CI never expands repository authority.

Before non-trivial source changes, build a bounded impact context from changed paths, direct imports/dependencies, contracts and affected tests. Generated code graphs or indexes are commit-bound evidence/cache only and never replace the Vacature Register, project sources or candidate evidence.

GitHub Trending and external repositories are discovery-only. Reuse patterns only after owner-fit, current primary/official verification where needed and license/usage-rights review. Do not import job-board source policy, candidate data or mutable platform assumptions from trend repositories.

## On-demand vacancy discovery

For new explicitly requested searches, follow the single [current five-step route](docs/GITHUB-PUBLIC-ROUTE.md). Keep policy and private evidence in the trusted controller, not public collector artifacts. The old [data-first provider contract](ingestion/docs/PROVIDER-CHAIN.md) and Bronnen inventory are historical or authorized maintenance context, not a second live search plan. Never invent visits, bypass refusal, spend paid credits, create another worker, or schedule scans. Preserve the standby VPS route until the documented cutover conditions are proven.

## Validation
Run the repository's existing deterministic, boundary, property/metamorphic and adversarial tests for every affected behavior. Preserve the separation between ingestion state, engine policy and caller-owned application workflows.
