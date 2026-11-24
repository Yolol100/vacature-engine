# Direct HTTP smoke benchmark — 2026-11-24 UTC

A bounded, read-only test against seven public sources ran in a real networked
runtime. Three workers, one request in flight per host, no retries, seven-second
transport timeout, response cap 3 MB. No login, submissions or persistent files.
This is HTTP fetch and JSON/RSS parse only; not full source pagination or
end-to-end role verification.

| Public source | HTTP | Parsed items | Completion from start |
| --- | ---: | ---: | ---: |
| Eneba (Ashby) | 200 | 34 | 0.946 s |
| We Work Remotely Frontend (RSS) | 200 | 20 | 1.631 s |
| Chromatic (Ashby) | 200 | 6 | 1.907 s |
| WordPress Development (RSS) | 200 | 0 | 2.119 s |
| Kinsta (Lever) | 200 | 3 | 2.346 s |
| Human Made (Workable) | 200 | 14 | 2.483 s |
| Awesome Motive (Workable) | 200 | 3 | 2.959 s |

An earlier sequential smoke test of five overlapping endpoints returned HTTP
200 in 5.75 s including process overhead. Do not treat these as an equal-work
controlled speedup. A separate six-page web sample compared the same pages and
found an advantage for a rolling pool; see BENCHMARK.md.

The Ashby endpoint produced valid JSON in direct HTTP even though an exact
listing could not be read through one web connector. Distinguish adapter limits
from the source being down. One WordPress RSS observation produced no parsed
items; do not infer closure or whole-board coverage.

The 60 current deployment specs matched 35 unique active registry IDs by
literal source or configured alias. That is a mapping check, not a total
coverage statement: other routes exist and need separate timed validation.
Keep the full scan distinct from private monitoring, and do not promise a
notification deadline from public feed timing.
