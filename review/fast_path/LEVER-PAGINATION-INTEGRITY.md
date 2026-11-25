# Lever: mark anomalous page sequences incomplete

The [official Postings API](https://github.com/lever/postings-api) uses skip and
limit. Previously the scanner counted only object rows toward the page length
and offset. A malformed item on a full page could cause a premature stop
before reading valid jobs on the next page. Separately, repeated role IDs
could be accepted as an ordinary complete sequence.

A temporary state-database regression reproduced both problems. The patch
uses raw row counts for advancing offsets; it quarantines malformed or repeated
records, retains valid distinct siblings, and stops at a page with no new
provider IDs if it repeats IDs already seen. Partial batches cannot authorize
job closure. A clean terminal page still yields a complete snapshot under the
existing adapter rules. An oversized response fails safe instead of inferring
the next offset.

The four regression tests include a mixed page, a fully repeated page, a partially
overlapping page, and a clean control. Three checks failed before the patch.
After the patch, 330 ingestion tests and 36 review tests passed. The repeated-page
fixture took two requests instead of three. This is not a live speed result or
a validation of Kinsta's current feed. Offset pagination alone cannot detect all
possible concurrent reorderings with no visible overlap. No deployment, source
cadence change, or vacancy alert was made.
