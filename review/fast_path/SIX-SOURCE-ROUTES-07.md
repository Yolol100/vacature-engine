# Source coverage: batch 7

| Registered source | Observed result | Disposition |
|---|---|---|
| [Awwwards](https://www.awwwards.com/jobs/) | Exact unfiltered HTML listing reached its linked second page. 12 plus 5 unique role paths, no overlap, page 2 links back to page 1 and has no forward path; advertised count 17, 9.196 s for the paired raw requests. | Complete published listing snapshot for this route, not proof of role fit or ongoing bulk access. |
| Caballero [EN](https://www.caballero.lv/career/) and [LV](https://www.caballero.lv/lv/karjera/) | Raw HTML exposed one vacancy array per locale: four EN and two LV records. The first-party content loader is not visible in the public text view. | Six records, not necessarily six jobs. A translation is not automatically new, and a title alone is not a cross-locale identity. |
| [Aworkado](https://aworkado.co/remote/software-engineering/netherlands) | Provider landing reports 110 category postings, 13 recent; prior Register scope enumerated 109 on a different snapshot. [Documented MCP](https://aworkado.co/ai-assistants) attempt returned 403, no retry. Later category pages were not readable from the text route. | Current category incomplete. Documented MCP results would show at most ten per query even if access succeeds. |
| [Hacker News](https://news.ycombinator.com/item?id=50338728) | Official root: 300 top-level IDs and 378 descendants. In one run, 239 distinct dated index rows, all within the official ID set; 61 not rechecked individually this run, zero visible dated rows in the last seven days. 7.037 s. | No claim of a fully reconciled new run; historical proof is separate. Top-level comments are not individual vacancies. |
| [Frontend Engineers Europe](https://www.frontendengineers.com/remote-frontend-jobs-europe) | 50 visible role links against 439 advertised in this view; link to all jobs points to general homepage. | Partial, no verified complete route. |
| [Dribbble](https://developer.dribbble.com/terms/) | Public page was readable for discovery. Official developer terms prohibit job-search applications and restrict use of the listing data. | Manual discovery only, no automated application integration. |

Review tests distinguish missing HN records from closed/deleted ones and
separate recent visible content from complete coverage. Pagination tests
require exact count, distinct observations, explicit sequential links and a
terminal page. No production modification or alert.
