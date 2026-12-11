# NL/EU remote and applicant-eligibility evidence gate

Authority: live Vacature Register Config/Bronnen; exact, first-party
employer/ATS vacancy and application text. This document does not change
the user's live target (fully remote jobs executable from Netherlands).

## Distinct proof fields

| Field | PASS needs | BLOCK/UNKNOWN |
|---|---|---|
| Role identity | Current *exact* employer/ATS job ID, employer and title matching the real visible page | Aggregator/Google listing alone, generic careers root, employer mismatch |
| Publication/status | Original employer publication date within live age policy and live exact application route | Third-party `updated_at` or unavailable posting date => UNKNOWN; expired/closed/too old => BLOCK |
| Fully remote | Employer states no regular on-site obligation; first-party JobPosting remote evidence plus contextual check | Hybrid/on-site/mandatory recurring travel => BLOCK; remote tag alone => UNKNOWN |
| Region | Employer explicitly accepts applicants working from Netherlands, or broad EU/Europe/worldwide scope explicitly inclusive of NL *without contradictory role text* | Explicit NL exclusion, exclusive residence in a foreign country => BLOCK; Spain-only/Germany-only without NL => BLOCK; ambiguous => UNKNOWN |
| Legal/operational feasibility | Specialist verifies employer contracting/payroll/residency requirements relevant to NL, with official evidence | EU citizenship or remote label alone cannot establish employer willingness to hire/pay someone resident in NL |
| Application route | Exact job-linked ATS form responds 200 and has real candidate fields; application language permitted | Redirect, generic sign-up form, stale URL, unsupported language => UNKNOWN/BLOCK |
| Candidate fit | Current private CandidateEvidence reviewed against *exact* role requirements, language and scoring limits | Missing proof cannot receive final score |
| Dedupe | No same official role ID or already-applied/explicitly-rejected URL in the history | Prior application or rejection suppresses repeat; different role at same employer preserved |

## Regional classification examples

- **IN_SCOPE_PENDING_PROOF**: official fully remote EU/Europe/worldwide statement includes NL, official employer and hiring mechanism still needs review.
- **IN_SCOPE_PENDING_PROOF**: official fully remote Netherlands explicit; employment type/contract + date/form/fit still checked.
- **BLOCK**: `Applicants must be based in Germany`, `Only hiring candidates based in Spain`, `Candidates must reside in France` with NL absent—even alongside EU JSON-LD.
- **BLOCK**: `No applicants from the Netherlands`, `Not hiring from Nederland`, `European Union excluding Netherlands`.
- **UNKNOWN**: `Remote` or `Europe` on a jobboard, employer HQ in Germany, or `We serve clients in Spain`. These are not employer applicant restrictions.
- **UNKNOWN**: conflicting job-specific language; refer to specialist, never auto-promote to verified.

## Acceptance and privacy

The deterministic runner may confirm **negative** explicit first-party evidence,
but only the specialist/verified handoff may confirm employment rights from
Netherlands. Keep source URL, checked time, role ID, source digest and
minimal visible employer quote in **private** QA evidence; do not commit
private CandidateEvidence, applicant data, CV or application events to GitHub.

Validation must cover positive/negative/ambiguous examples, history dedupe,
source activation, release tests and a bounded on-demand read-only live run.
Absence of currently suitable open roles is not a test failure; accidentally
recommending an unverified role is.
