# Free ATS discovery and local SearXNG rollout

## Scope and trust boundary

The existing connector-first vacancy worker and the live Vacature Register remain authoritative. Search snippets and newly added ATS feeds provide **discovery only**, never verified vacancies. Original posting date, active exact official role, Dutch remote eligibility, guaranteed salary, employer ownership, and application route still require independent evidence.

## Verified public feeds in this branch

Nine accounts were checked against their public JSON/XML job endpoints (HTTP 200 and a parseable jobs collection) on 2026-12-16:

- Ashby: `seon`, `devsavant`, `onhires`, `hirehangar`, `scale army careers`.
- Personio: `verdure` (German), `mtr-rechtsanwaltsgesellschaft-mbh` (German).
- Workable: `ebeacon`, `kanopi`.

The manifest stages the exact nine sources with a 1 MiB response cap, 1,000 records, 7-second timeout, zero retries and a maximum of eight tasks per data-first batch. The default 41-task plan remains unchanged; explicit candidate planning produces 50 tasks. The candidate flag is not an egress authorization.

Some returned WordPress-titled roles; this does **not** prove Dutch eligibility or salary. Existing Greenhouse, Lever and Ashby adapters remain in place. Each employer is a distinct source instance and must be deduplicated by exact role URL or stable ATS role ID, not company name.

## Local search provider

`provider_chain.advance(..., searxng={"port": 18080, "engines": ["bing"]})` opts into local-only search and skips Exa/ChatGPT browser stages. Without this explicit argument, legacy behavior is preserved. The Google provider remains retired; Google is not reintroduced through the local SearXNG adapter. Only approved independent upstreams (`bing`, `brave`, `mojeek`) may be requested; a local listener and upstream terms must be verified before enabling.

The candidate handoff module provides explicit controller collect and offline worker import phases. The envelope binds to the exact fixed public query round with a digest, permits only the fixed loopback endpoint and Bing, and uses bounded request time, pacing, input size and hit count. It is not a signature or a new authorization mechanism. Keep the files private and pass them only via the existing trusted controller boundary. The isolated worker must never connect to SearXNG itself. Snippets with explicit foreign-residency restrictions or without material WordPress hints are held, not verified.

The SearXNG process on NovaCloud currently binds `127.0.0.1:18080`. This is not sufficient proof that the isolated vacancy worker can reach it. Never weaken the worker's DNS/egress gate or reuse the n8n SSRF exception for the vacancy worker. Establish an explicitly approved local-only transport and test it separately before promotion.

## Controlled activation requirements

1. Confirm this branch's unit tests and release checks, including old checkpoint compatibility and unchanged provider security restrictions.
2. Validate every new feed's source ownership, parser response, stable job identity, geographic relevance and terms; exclude non-NL roles at final review.
3. Reconcile the 18 pinned egress hosts with each new source endpoint and authorize only necessary exact hosts through the existing owner-gated release mechanism.
4. Rebuild the fixed data-first plan, inspect source/task/host diffs, and run a network-free plan check before any live run.
5. Confirm local SearXNG connectivity on the controller and prove the worker imports only the bounded handoff under its unchanged network isolation. Integrate with the existing owner-gated runtime before promotion.
6. Activate via the existing verified release path with rollback and readback. Never directly patch the active worker, its allowlist, or the live Register.

This document does not authorize or claim a production deployment.

## Isolated candidate entry point

The existing discovery CLI adds the candidate controller phase `searxng-handoff --input PLAN --out RECEIPT`, which accepts only the bounded current external plan. The integrated ATS/systemd acceptance command `scripts/accept_free_ats_candidate.py controller` calls that same runtime dispatch. It accepts a local owner-reviewed test policy and optionally a completed registered-phase receipt. Without a receipt it first closes the bounded nine-source candidate scan and derives its gap list from the observed source outcomes. The production broker and its live policy are not changed by this entry point.

Run from a readable, root-owned candidate checkout outside the systemd private temporary mounts. The trusted controller calls SearXNG on 127.0.0.1:18080, then uses a bounded stdin pipe to distribute the plan-bound handoff. The importer runs as the vacancy service user with only AF_UNIX and IPAddressDeny=any. It checks that creating an AF_INET socket fails before processing the handoff. The ATS unit retains IPAddressDeny=any and permits only the four exact host pins and the local DNS stub; the HTTPS reader validates the hostname, DNS pin and TLS identity independently. Shared CDN addresses never authorize other hostnames.

The ATS phase uses no retries, source batches of no more than eight, 7-second socket timeout, 1 MiB response cap and 1,000-record cap. The selected policy must constrain applicant work location to NL. All output is provisional: no role is verified and no register write is allowed. A provider exceeding the byte cap remains blocked; do not raise the cap or silently retry.
