# Source-route checks: batches 9–13

[Method and results](SIX-SOURCE-ROUTES-09-23.md)

Every exact direct preflight below failed at DNS. Indexed observations are separate and provide no scanner completeness or job closure.

## Batch 9

| Source | Indexed result | Observed | Next validation |
| --- | --- | --- | --- |
| [company-automattic](https://automattic.com/work-with-us/) | Directory / API documentation | Old jobs route is a hiring-scam notice that points to the official Work With Us page; the old response is not the job inventory. | Verify canonical role section or employer-endorsed public feed from Work With Us. |
| [company-yoast](https://yoast.com/careers/) | Directory / API documentation | Yoast's page delegates recruiting to parent Newfold, whose careers page links to Workday, not a standalone Yoast catalogue. | Use only employer-identified Workday roles; do not treat all Newfold roles as Yoast. |
| [company-wp-engine](https://wpengine.wd1.myworkdayjobs.com/WP_Engine) | Directory / API documentation | WP Engine's native page links to its employer-specific Workday board; that board did not expose role records to the indexed reader. | Check employer-specific approved Workday access; no completion from redirects or employer copy. |
| [company-kinsta](https://jobs.lever.co/kinsta/) | Indexed listing evidence | Official Lever tenant HTML shows three unique role links, constrained to Mexico City, London and Manila. The registered JSON could not be read on this run. | Reconcile the live JSON feed and terminal condition with this exact employer tenant in the scanner. |
| [company-siteground](https://careers.siteground.com/) | Public reader inconclusive | First-party page exposes the roles section but its status is still Loading open roles; no actual inventory or explicit zero. | Use a provider-documented public catalogue or run the employer's rendered view, then compare actual IDs. |
| [company-godaddy](https://careers.godaddy/jobs/search) | Indexed listing evidence | Official search shows exact job links and requisition identifiers, including different location-specific records; no exhaustive traversal or reconciled total. | Verify linked paging on official search rather than the recruiting homepage. |

## Batch 10

| Source | Indexed result | Observed | Next validation |
| --- | --- | --- | --- |
| [company-10up](https://fueled.com/careers/) | Indexed listing evidence | Canonical Fueled careers page exposed nine open-role links across role families, including two distinct Senior Content Designer links. EMEA UX and full-stack roles are only discovery, not timing/pay/fit proof. | Keep distinct role IDs/URLs even for matching titles; verify official pagination or a real end boundary and role details. |
| [company-human-made](https://humanmade.com/careers/) | Directory / API documentation | Human Made officially links to the confirmed Workable tenant; this reader did not return list rows or registered JSON, and no zero can be inferred. | Use the same officially linked public Workable employer feed when permitted, reconcile location variants by shortcode. |
| [company-xwp](https://xwp.co/about/careers/) | Directory / API documentation | Open positions section had a generic application link via Rippling, with no role-specific cards or explicit all-role zero. | Do not treat general applications as openings; only use a confirmed employer-specific catalogue. |
| [company-rtcamp](https://careers.rtcamp.com/) | Indexed listing evidence | Open Positions showed 12 distinct links; the listed Senior UX/UI Designer is US-remote and some other posts have specific country constraints. | Verify a stable listing boundary and Netherlands eligibility per detail; employer-wide remote language is not enough. |
| [company-syde](https://syde.com/career/) | Indexed explicit zero | Employer explicitly says it is not currently hiring; no open-role record was claimed. This is manual first-party evidence, not scanner closure authority. | Confirm the same explicit zero in an approved scanner run before trusting vacancy lifecycle suppression. |
| [company-wpmu-dev](https://wpmudev.com/careers/) | Indexed listing evidence | Official page shows two remote position titles (WordPress support and sales support), but the reader did not expose distinct detail links or original posting dates. | Verify individual job URLs and status via the employer before promotion; do not treat a general careers URL as a job. |

## Batch 11

| Source | Indexed result | Observed | Next validation |
| --- | --- | --- | --- |
| [company-awesome-motive](https://awesomemotive.com/careers/) | Indexed listing evidence | Employer page links one remote AI Engineer (Product) to Workable; registered JSON was not readable in this run. | Reconcile with the provider-documented public employer feed and preserve unique posting IDs rather than location rows. |
| [company-wp-media](https://wp-media.me/) | Indexed listing evidence | Employer lists three direct openings on the Global SaaS Teamtailor tenant. That tenant is shared across brands; a tenant-wide count is not a WP Media count. | Pin the three current links or a validated WP Media attribution filter; do not import unrelated brand records. |
| [company-pantheon](https://pantheon.io/about/careers/openings) | Public reader inconclusive | Official careers page rendered a job-loading shell without visible cards. Search found Pantheon Ventures, a different employer, not evidence of an alternate feed. | Require employer-verified WebOps tenant or rendered role list; do not attach the similarly named Greenhouse board. |
| [company-acquia](https://www.acquia.com/careers/open-positions) | Indexed listing evidence | Official view explicitly showed 5 positions and five Greenhouse detail links: four United States roles and one Japan role. This proves a same-view count, not a scanner run. | Reconcile the five listed IDs with the officially linked Acquia tenant once direct read is available; check scope before closure. |
| [company-digitalocean](https://www.digitalocean.com/careers) | Public reader inconclusive | Official careers page shows Loading roles; surfaced search alternate labelled DNU is not a validated route and yielded no comparable inventory. | Use only an employer-endorsed active board, validated against displayed roles. |
| [company-gitlab](https://job-boards.greenhouse.io/gitlab/) | Indexed listing evidence | Correct Greenhouse employer board advertises 252 current openings in the indexed open; the extract shows just the first 50 identifiers, not the complete catalogue. | Use provider-documented public job board API for this exact tenant; reconcile all rows and stable scope without assuming extract completeness. |

## Batch 12

| Source | Indexed result | Observed | Next validation |
| --- | --- | --- | --- |
| [company-multidots](https://careers.multidots.com/) | Indexed listing evidence | Employer current openings section shows two exact engineering manager links, with country requirements not certified for each. | Check both exact role pages and listing boundary; remote company description is not NL eligibility. |
| [company-onthegosystems](https://onthegosystems.com/jobs/) | Indexed listing evidence | Employer lists one Content Marketing Lead and explicitly says it is not hiring for other roles. The general contact form is excluded. | Validate the exact role's original posting date and configured hard criteria; one-off indexed evidence is not connector completeness. |
| [company-brainstorm-force](https://brainstormforce.com/join/) | Indexed listing evidence | Official page repeats role groups, and several apply links are shared. WordPress Plugin Developer and WordPress/Hosting DevOps postings explicitly specify remote India. | Deduplicate based on trusted role identities and scope, not card count or repeated apply hrefs. |
| [company-wordfence](https://apply.workable.com/defiant/) | Public reader inconclusive | Employer current-positions block did not expose role rows; directly linked Defiant Workable board required rendering and did not prove zero. | Use the officially linked tenant and documented public route; blank markup is not absence. |
| [company-servebolt](https://careers.servebolt.com/jobs) | Indexed listing evidence | Official Teamtailor view gives a count of 2 and exactly two direct role links marked Oslo and fully remote. The same-view count was 2/2; live scanner transport still not proved. | Read the already mapped employer feed in a permitted run; verify jurisdiction on role pages. |
| [company-liquid-web](https://www.liquidweb.com/careers/) | Public reader inconclusive | First-party careers page embeds Jobvite; the embedded account opened a Jobvite support/invalid page in the reader rather than role rows. | Require a valid Liquid Web-endorsed ATS listing or supported rendered view; do not classify as zero. |

## Batch 13

| Source | Indexed result | Observed | Next validation |
| --- | --- | --- | --- |
| [company-rocket-net](https://apply.workable.com/rocket-dot-n-et/?lng=en) | Indexed listing evidence | Indexed employer-branded Workable result advertises and lists 3 jobs, but opening that board was not validated. Official career page only shows an empty heading, not an explicit zero. Indexed WordPress support roles were four to five months old. | Confirm employer board linkage and read this specific Workable tenant using its documented public route; don't turn the bare employer-page heading into zero. |
| [company-elegant-themes](https://www.elegantthemes.com/careers/) | Indexed explicit zero | Official indexed careers page explicitly says there are no open positions at this time. | Check explicit zero on direct run; page or network failure is not a zero. |
| [company-crowd-favorite](https://crowdfavorite.com/careers/general-application-join-crowd-favorite/) | Directory / API documentation | The employer's openings CTA leads to an open/general application. No specific role observed in linked evidence. | Keep the general application out of vacancy counts; pin exact employer role URLs only if listed. |
| [company-webdevstudios](https://webdevstudios.com/careers/) | Indexed explicit zero | Official indexed openings section explicitly says there are no opportunities yet. | Keep explicit empty distinct from unattempted/retrieval failure. |
| [company-illustrate-digital](https://illustrate.digital/careers/) | Indexed listing evidence | Two official links: Client Partner and Freelance Developers. Developer detail seeks local freelancers; no verified fully remote NL match. | Parse the openings section only and retain exact /jobpositions/ links; don't include the CV pool. |
| [company-higglo](https://www.higglo.io/careers) | Indexed listing evidence | Page advertises 48 remote roles and exposes numbered role cards through 48; separate Webflow / WordPress Developer page confirms remote and full-time, not Dutch eligibility, original date or pay. | Reconcile every numbered card against unique exact role URLs and application links before assigning catalogue completeness. |
