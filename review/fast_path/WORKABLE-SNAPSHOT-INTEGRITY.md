# Workable: incomplete snapshots cannot mark vacancies closed

A temporary SQLite test seeded one valid Workable vacancy. Two subsequent
responses contained just one malformed row, not a confirmed empty list.

| Adapter | First response after seed | Second response | Persisted vacancy state |
| --- | --- | --- | --- |
| Baseline | Complete, no quarantine | Complete, 1 closure | Closed |
| Review patch | Partial, 1 quarantined row | Partial, no closure | Active |

Malformed or non-object rows are now counted before any absence inference;
valid sibling rows still go through normal discovery. Unexpected continuation
markers stop the snapshot instead of allowing an incomplete catalogue to count
as an empty one. The tests distinguish true empty responses and preserve
repeated roles with different location data. Existing strict Rocket.net
tenant and row checks are unchanged.

The regression used synthetic data. It is not evidence that a live employer's
vacancy was incorrectly closed, nor that the scanner can currently reach the
provider. Nothing was changed on main or in production.
