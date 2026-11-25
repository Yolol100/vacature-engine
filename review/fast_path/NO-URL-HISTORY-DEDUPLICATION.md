# Application history without a role URL

Duplicate mail records for one historically submitted vacancy must not
create multiple role identities. A synthetic history fixture with no URL
confirmed that the existing employer/title hold handled an exact match,
but harmless whitespace around a slash or parentheses could miss it.

The weak hold now normalizes Unicode text composition, case and spacing.
It does not remove words, infer employer aliases, or treat different job
titles as equivalent. The weak hold still reports only a possible prior
match. A confirmed role URL or scoped provider ID linked to recorded
history can suppress an actual retitle using the existing strong gate.
A distinct role at the same employer remains in review.

All controls use synthetic data. No real employer history, mailbox records,
Register writes, outreach, or production alerts are included.
