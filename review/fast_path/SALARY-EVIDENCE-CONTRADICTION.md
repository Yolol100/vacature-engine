# Conflicting employer salary evidence (review only)

A synthetic specialist-verified role previously passed the strict salary gate
with €48,000/year in matching first-party JobPosting data even though the
same page visibly stated €3,200/month. Four contradictory fixture variants
reproduced the unsafe promotion. This is not evidence of any live bad match.

The gate now keeps disjoint, explicitly labeled EUR monthly or annual base
pay in pending review if it contradicts the structured amount or range.
This applies in either direction: contradictory evidence cannot produce a
shortlist item or a definitive below-floor exclusion. Compatible monthly and
annual values, overlapping ranges, unrelated amounts, obvious net or
hours-qualified values, and non-EUR text do not act as a contradiction.
Only explicitly labeled patterns are covered; no general compensation
parser was added. Missing visible pay does not become an independent gate.

Structured first-party evidence is still required; visible text alone does
not promote a listing. Current residency, remote, candidate-fit and salary
floor policies are unchanged. Google documents the general [structured-data
and visible-content consistency rule](https://developers.google.com/search/docs/appearance/structured-data/job-posting#content-doesnt-match-the-structured-data).
No Register, source or production notification changes.
