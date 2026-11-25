# Greenhouse: reconcile listings to the provider's inventory

The [Greenhouse list contract](https://docs.greenhouse.io/job-board.html#list-jobs)
reports a total and identifies postings separately from internal jobs. A
posting explicitly tied to no internal job is a prospect/general application.

A temporary database proved that absent, malformed, or mismatched totals
previously carried closure authority for otherwise readable, under-cap
responses. Repeated posting IDs and malformed rows were not accounted for.
The review patch retains valid discoveries, compares the total against the
raw response before capping, and quarantines duplicate or malformed postings.
Two distinct posting IDs for one internal job remain distinct. Explicit
prospect rows do not count as vacancies or consume detail-enrichment calls.
A counted empty list retains the existing two-snapshot closure policy.

The total survives parallel prefetch and cannot be inferred from the count
of normalized observations. This guard applies to provider fetches;
explicit offline record ingestion retains its existing caller contract.

All 336 ingestion tests and 36 review tests passed. Evidence used synthetic
responses, not live provider data. No changes to main, production, or alerts.
