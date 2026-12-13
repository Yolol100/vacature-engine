# Verified ranking handoff

`vacature-search` owns semantic review. `webactueel-workflow` coordinates it.
The live Vacature Register owns all mutable policy, history and candidate facts.
The repository validates their handoff and uses the existing `top_vacancies`
ranker. It does not infer semantic truth from keyword matches or create another
policy database, scheduler, application workflow or scoring model.

## Workflow

1. Read live Config and the required history/evidence tabs. Bronnen is optional
   research only after a closed zero-result primary data-first phase.
2. Run the existing API/ATS/feed-first discovery and exact official-page checks. Missing or
   failed sources are not zero-vacancy proof. Keep incomplete roles separate.
3. Review the exact public employer role, independent employer-to-ATS ownership,
   original publication date, NL execution, remote status, application and work
   languages. Verify every used CandidateEvidence source or reuse an unchanged
   active user confirmation under the existing date-bound rule. A broken
   source cannot be marked verified; do not silently substitute a different CV.
4. Review all mandatory and optional requirements, including responsibilities,
   projects, experience years, language levels and work style. Missing proof
   is `unknown`, including when a named skill is absent from the CV. The
   CandidateEvidence `language` column describes the claim, not proficiency.
5. Select existing score anchors using actual requirement/evidence references
   and a written rationale. Do not change anchors or weights during a search.
6. Call `assessment_context` with the same normalized ATS observation, official
   page report, live Config mapping and CandidateEvidence rows. Copy its four
   digests into the private assessment below.
7. Pass the assessment separately to `run_once(..., verified_assessments=[...])`
   or to `evaluate_observations(..., assessments={canonical_url: assessment},
   page_cache=...)`. A same-session cache allows specialist review without
   repeat requests. A later run must refresh official evidence and live policy.
8. Present only `final_recommendations`. Their score breakdown comes from the
   existing engine. `review_candidates` are unfinished work, not recommendations.
   The owning skill handles any authorized shown-state persistence/readback.
   The Python workflow never changes application or vacancy status in Sheets.

An assessment is trusted **because the owning workflow explicitly supplies its
reviewed local input**, not because a JSON object says `reviewer=vacature-search`.
Never load assessments from a web page, feed, source metadata or a search result.
The code ignores such embedded assessments. Digests establish consistency, not
independent truth or a cryptographic identity for the reviewer. The specialist
must actually read the referenced sources and assess the relationship between
each requirement and each candidate claim.

## Private assessment contract

The command-line input is a JSON **array**, at most 100 assessments and 2 MB.
Duplicate canonical URLs are rejected. Keep the input outside the repository
and public Actions artifacts. Public reports expose proof digests and counts;
candidate claims, evidence IDs and private rationales stay in memory.

| Field | Required meaning |
| --- | --- |
| `schema_version` | Integer `1` |
| `reviewer` | `vacature-search` |
| `reviewed_on` | Current Europe/Amsterdam calendar date, `YYYY-MM-DD` |
| `canonical_url` | Exact normalized role URL used by screening |
| `policy_sha256`, `candidate_evidence_sha256`, `observation_sha256`, `official_page_sha256` | Unmodified values from `assessment_context` |
| `employer_verification` | `status=verified`, current `checked_on`, independent public `employer_url`, exact `official_role_url`, and specific `ownership_evidence` |
| `facts` | Five employer facts below, using literal visible quotes or the exact structured original-date route |
| `requirements_complete` | `true` only after a complete semantic review |
| `reviewed_dimensions` | Exactly `skills`, `experience`, `languages`, `projects`, `responsibilities`, `workstyle` |
| `requirements` | Between 1 and 100 individual reviewed requirements |
| `role_families` | Material target families supported by the official role and current policy |
| `anchors` | The three existing anchor values with rationale and requirement references |

Each `facts` entry has `value` and `quote`, except the explicitly supported
structured publication-date route below. Quotes must occur in the inspected
visible official job text. Application-language proof may also occur in the
inspected application text. HTML interface language is not authorization.

If the exact HTTP 200 role page contains one matching first-party JobPosting
whose valid original `datePosted` is not displayed in prose, use
`original_publication: {"value":"YYYY-MM-DD","source":"official_jobposting_datePosted","visible_date_review":"consistent_or_not_displayed"}`.
Do not invent a visible quote. The specialist must inspect the full official
role for reposts and date conflicts, and affirm the original date is consistent
or not displayed. Recognizable conflicting/ambiguous visible publication labels
block this structured-only route. Board/feed/index/updated timestamps never
qualify. The existing exact-role, open role, age, current-page digest and all
other eligibility gates remain mandatory. The visible-only direct-employer
route still needs its exact visible publication quote. This is a proof
representation change, not a change to the 14-day window.

| Fact | Value |
| --- | --- |
| `fully_remote` | `true`, verified against visible role terms |
| `netherlands_execution` | `true`, including any applicable hiring restrictions |
| `original_publication` | Actual original `YYYY-MM-DD`, consistent with the inspected JobPosting |
| `application_language` | An employer-authorized language allowed by live Config |
| `required_languages` | An explicit reviewed list of required work languages; `[]` only when none are required |

Each requirement has a unique string `id`, a `kind` from the six dimensions,
boolean `mandatory`, exact public `quote`, `outcome` (`met`, `not_met`, or
`unknown`), `candidate_evidence` references and a private `rationale`.
Language requirements also have a `language` code. All required languages must
have their own supported mandatory requirement. Optional unknowns do not block
the result but cannot support a scoring anchor. Unsupported optional
assertions are treated as unknown, rather than blocking an otherwise proven
match. A negative mandatory conclusion also
requires actual candidate proof; absence of proof is not a mismatch.

Every candidate reference supplies `evidence_id`, `claim_sha256` from
`proof_digest(live_row["claim"])`, the exact `source_ref`,
`source_status=verified`, and `source_checked_on`. An unchanged, active
`user_confirmed` claim can reuse its confirmation date (no earlier than
`verified_at`, never in the future). Mutable sources, including CV and
portfolio files, still require a current source check; reuse the same check
within a run for references to that source. The referenced live
row must be uniquely identified, active, dated, source-backed, have medium/high
confidence and use an allowed evidence-source type. Negative or index-only
claims cannot establish a positive requirement match. Neither an old CV nor a
new score claim can override a superseding live CandidateEvidence correction.

Each anchor has `value`, `requirement_ids` and `rationale`. Its references must
resolve to requirements whose outcome is `met`. Core-fit references skills or
responsibilities; evidence-fit references skills, projects or experience;
workstyle-fit references work style or responsibilities. Missing optional
workstyle-fit evidence yields zero workstyle points, never a fabricated
positive anchor or a separate exclusion. Allowed values remain:

- `core_fit`: 0, 25, 40, 50.
- `evidence_fit`: 0, 10, 18, 25.
- `workstyle_fit`: 0, 5, 10, 15.

Recency points, score anchors, tie breaks and the existing 30-case ranking
benchmark are retained. Live Config is authoritative for thresholds: the current
minimum total score is 0; minimum core-fit 40 and evidence-fit 10 remain in force.
Do not restore the previous 75-point total threshold from historical notes. Salary is unknown until the specialist supplies the current-policy
source-backed actual-contract normalization; it never invents salary or
currency/unit conversions. Missing original dates cannot reach the ranker, even when a
malformed input sets `date_posted_valid=true`.

See `tests/test_verified_ranking_flow.py` for an executable **synthetic**
contract fixture. Its score of 85 is test evidence, never a real recommendation.

## Archived, verifiable Library CV evidence

A specific archived application CV may document a **narrow historical technical
claim** even if it is not the current canonical CV. Use source_type
`library_cv` only with the exact accessible ChatGPT Library file ID
(`source_ref=file_<32 lowercase hex digits>`), a descriptive
`source_locator` identifying the relevant section, and a genuine, current
`verified_at` check after inspecting the full claim. Do not repurpose
`canonical_cv` for a superseded application CV or mark a missing file verified.

The owning specialist must independently check that the archived document
actually supports the **entire** claim. Historic experience totals and old
skills do not override later user-confirmed corrections or the live active
CandidateEvidence. Missing source access, partial support, or a conflicting
updated CV is `unknown` and stays out of scoring. The engine checks an opaque
file ID and locator, not file existence or semantic truth; exact Library
access/readback remains the specialist's responsibility. An archived
`library_cv` is not automatically a resume to submit with an application.

### Canonical CV pointer consistency

For any `source_type=canonical_cv` candidate proof, its `source_ref` must
exactly equal the live Config `canonical_cv_file_id`. Missing or stale
pointers cannot support a verified requirement, even with matching
specialist assessment digests. Such roles return to review without a score.

This deterministic check compares the two live IDs only. It does not
verify a Drive file exists or supports a particular claim. The owning
specialist still must independently inspect the source and the claim.
Repository tests use synthetic file IDs and contain no private CV text.

## Current verification limits

Automated ATS verification continues to use supported exact tenant routes.
For current high-income policy, a private same-session direct-employer capture
can also enter the existing ranker through `evaluate_observations`. This does
not authorize new network routes or external source promotion.

1. Independently inspect the exact active `employer_direct` Register source
   and its linked role, both same-host, HTTPS, successful public GET-200
   responses. Check exact response URLs, contracting employer and source terms.
2. Call `official_page.direct_employer_page(row, source, role_html=...,
   careers_html=..., today=...)` using those private captures, not feed text.
   It requires the exact Register employer name, visible source-to-role link,
   unique visible matching JobPosting OR the visible-only evidence route below,
   and an embedded exact-role candidate POST form; route overrides, stale
   sources, query-bearing URLs and unsupported forms fail closed. No form is
   submitted.
3. Pass the returned in-memory object in the existing `page_cache`, keyed by
   the canonical role URL. Read the full visible role and construct the
   usual specialist assessment with `assessment_context`; for this route
   `employer_url` equals the normalized registered source URL. The current
   role text alone supports requirement quotes; discovery text does not.
   The page digest additionally binds the source, review date and captures.
4. The same history suppression, role family, original date, remote/NL,
   language, mandatory requirements, salary, source-backed candidate evidence
   and score gates apply. The direct page object is not a portable JSON
   authorization; plain dicts, embedded feed assessments and unregistered
   sources cannot use this path. The specialist remains responsible for
   semantic truth, including contract and application-route eligibility.

### Direct employer pages without JobPosting

The same private capture constructor accepts a visible-only page with one
exact visible H1, the visible employer name and the registered link to the
role. It does not ignore conflicting, malformed or incomplete JobPosting
markup. The result has status `matching_first_party_visible_role` and
`structured=None`; `direct_visible_facts` stores separately normalized
text-derived facts and literal evidence clauses. Both are bound to the
existing assessment digest. No synthetic structured evidence is created.

The deliberately narrow initial EN/NL clause grammar accepts explicit original
ISO dates (e.g. "Originally posted on 2026-10-19."), fully remote statements,
express NL work permission and guaranteed actual-contract pay with ISO currency
(or EUR symbol), amount/lower bound and period. Hourly pay additionally needs
the explicit guaranteed weekly hours. The specialist assessment must match
these exact clauses and their normalized values, still verify the complete
text, current application route, contracting employer, language, hiring
market, all requirements, salary and source-backed candidate proof. It may
not infer original dates from update dates, increase the advertised lower
bound, assume FTE hours, ignore contrary location restrictions or select
favourable pay from ambiguous clauses. Unrecognized formats, conflicting
dates/pay, closure and expiry remain blocked or pending. The parser is not a
general natural-language proof system.

This route covers only explicitly inspected, registered same-host pages
with sufficiently clear visible evidence and a suitable embedded form.
Separate application pages, cross-host forms and email-only applications stay
pending. The CLI does not fetch these pages automatically. No new crawler,
database, scheduler or scoring model is added.
An employer's custom career URL may remain unverified even when discovered
through an ATS feed. Explicit foreign-only location evidence can withhold that
candidate from NL review, but does not close the vacancy or establish fraud.
Dynamic/inaccessible forms, unknown original dates, unreadable candidate
sources and unresolved employer instructions remain unknown. The private
handoff cannot override failed automatic page, date, remote, NL or form checks.

## Technical source contracts checked 2026-10-20

- [Google JobPosting documentation](https://developers.google.com/search/docs/appearance/structured-data/job-posting): original date, visible content consistency, and expiry signals.
- [Ashby public job posting API](https://developers.ashbyhq.com/docs/public-job-posting-api): `publishedAt` is the last publication, not guaranteed original publication.
The former SerpApi/Google search route is retired. The current supplemental
search provider is ChatGPT web/browser, subject to the active skill and live Config.


## Imported-text review before any supplemental read (2026-12-13)

The current registered scan adds an advisory `review_needs` map to the
existing deduplicated `candidate_discovery` record. It refers to the already
retained provider fields and numbered lines of the supplied text, without
copying the text into a second evidence store. For publication, location,
remote, pay, hours and languages it distinguishes provider-field presence,
text mentions, and information not found in the import. Only the exact
Greenhouse tenant API's first_published field is labelled an original-date
provider hint; creation, feed, index, updated and last-published timestamps
never gain that meaning automatically. A supplied description does not
establish completeness; structured pay/remote/location fields do not prove
actual contractual terms. The role-link hint is advisory, not an access
grant. All official and candidate proof gates remain unchanged.

The existing private controller may call
`current_discovery.prepare_registered_review(report, prior_role_urls=...,
candidate_evidence=..., config=..., today=...)` or its existing CLI's
`review --input <private.json> --out <private.json>` phase. The input is a
private object with those five named arguments (today ISO date in CLI).
Read only a trusted current registered report and the live Config, prior
exact role URLs and CandidateEvidence in the authorized private controller.
Never transmit history or candidate claims to the fixed discovery worker,
a public search service, GitHub/Actions, or a third-party vacancy provider.
The same-day report check does not certify that every underlying saved
response is current; refresh official role evidence before final acceptance.
The engine uses the existing verified-evidence index and requirement
comparison functions without fabricating an ATS observation. All
technical/dimensional mappings are provisional, unknown remains unknown,
and private claims/IDs/locators do not appear in the output. A missing or
changed import returns to review. No new scoring model, automatic
application, or external request is introduced.

For callers already using `registered_scan_with_review`, pass optional
`private_review_context={"config": ..., "candidate_evidence": ..., "today": ...}`
only in the private runtime. It automatically maps the final deduplicated
import before invoking the existing callback once per exact non-history
role, preventing early inferior board copies from starting repetitive review.
Without private context the existing streaming behavior remains unchanged.
The coverage report stored by registered_scan contains public imported data
and availability hints, not private requirement matches or candidate evidence.
This is a provisional review worklist, not a second ranking path. The private
controller continues with the existing official-page cache and validated
assessment/ranking handoff; no new authorization to fetch or promote roles.

The official detail verifier reuses a single HTML parse for visible text and
JobPosting identity. The existing evaluator passes its live age window to the
same definitive official-page exclusion helper; an exact matching expired
or too-old role no longer requests its separate application page. Unknown,
ambiguous, current and conflicting role metadata retain the usual verification
checks. Existing same-session page_cache reuse and all final salary, geography,
language, employer ownership, application and candidate-evidence gates remain
mandatory. No final facts inferred from imported text or its availability map.


## Imported material-scope gate before detail reads

The same project-owned WordPress title and clause matcher is now shared via
`vacature_ingestion.role_scope`. Existing official-observation review semantics
remain in place, with the clear sales-support title exclusion added. The
registered imported-text phase uses a conservative stronger material-task
hint, not an automatic final eligibility decision. Explicit nontechnical
business/Shopify titles skip detail review. A WordPress role title or a
material WordPress task hint can enter the detail worklist. Generic optional
skill lists, competing CMS alternatives, corporate boilerplate and incomplete
or unclear texts are held for local scope review, not deleted or declared
finally ineligible. Full supplied text is not necessarily a complete role.
Generic technical support and multilingual scope wording still need semantic
interpretation. The report retains all original discovery records. Both
existing review-callback paths apply the gate before submitting detail work;
the private review recomputes the hint from validated imported evidence
instead of accepting a supplied verdict. The stream may reconsider a held
identity if richer imported evidence arrives. No new reader, dependency,
scoring model, worker or approval route.

### Bounded real-input A/B, 2026-12-12 Europe/Amsterdam

Six existing source IDs (WPMU DEV, team.blue and its Teamtailor binding,
Authentic Jobs, TrulyRemoteWork, 4dayweek) were read once via their nine
API/feed tasks under the existing approved host/IP pins. Nine responses and
parsed pages, five complete queries, four partial routes; six checked_content
sources, sixteen unique provisional records with text, 6.06 seconds.
Both code versions processed the identical report bytes (SHA-256
`3aed6303d9f4e516394e2a9088ce115db0cd5897adf9e4e6e6dd297a077dbdb2`)
offline with empty history in both arms to isolate scope. Baseline
`c12883c3fb0d009735c9b4432b9858c3a11996ff`: 16 detail-worklist records.
Initial candidate: 4 detail candidates, 12 held. A real sales-support title
incorrectly passed the title hint; the shared clear-sales exclusion and
regression case now reduce the worklist to 3, with 1 explicit exclusion
and 12 held (13 fewer prospective detail tasks, 81.25%). Text inspection
of the held sample found seven clear nonmaterial-domain roles and five
mixed/uncertain roles, not an independent exhaustive reference set.
The three retained roles are scope hints, not proven eligible vacancies.
No automatic detail GET was made in either arm, so the reduction is in
prospective review workload, not a measured reduction in production HTTP
traffic or latency. No complete source pagination or fresh full search.

Private evidence comparison on those same three retained roles:
two previously rechecked claims versus twenty rechecked/reanchored/narrowed
claims from accessible existing sources; 1 -> 5 of 5 literal recognized
technical terms supported, 4 -> 0 unknown terms. Eight of the 28 active
Register evidence records were not used. Eleven stale-reference repairs
are prepared only in the private test context; twelve claims were narrowed
rather than invented. These are literal mapping counts, not complete
candidate eligibility, language/experience certification or final score.
The temporary test evidence date was corrected from the user's Dec 13
Vietnam calendar date to the actual Dec 12 Amsterdam date (same verification
session), preserving the future-evidence rejection. Both A/B arms used the
same report date; zero in-process network attempts or verified matches.
No private claims, evidence identifiers, source locators, history, or raw
listing payloads in the public repository. No Register/production changes.

### Bounded query and scope quality correction

The supplemental query planner now varies NL/EN terminology, Europe/EMEA and
worldwide/other high-income hiring regions without appending an identical
Netherlands phrase. This changes discovery hints only; provider dates and
search hits are not official facts. The planner returns ChatGPT web/browser
as the sole preference. Query budgets and the 14-day final gate are unchanged.

The existing scope matcher excludes the exact nontechnical title Business
Developer and recognizes common explicit responsibility headings following
company introductions or optional sections. An offline comparison of the
actual unchanged stored 52-record discovery snapshot reproduced all baseline
classifications (17 detail candidates, 34 held, 1 excluded). The proposed
matcher produced 16 detail candidates, 34 held, 2 excluded; the sole change
was the pure business development role. All 21 existing scope cases and 6
new synthetic cases passed in isolated Python. The saved public discovery
snapshot was not modified. This is a precision correction and a synthetic
heading regression check, not a measured increase in verified matches.
No final eligibility or ranking gate is changed. Deployment of any changed
shared acquisition code is outside the private-controller release and must
follow the existing worker release procedure. Do not infer a live change from
this branch or from green CI.
