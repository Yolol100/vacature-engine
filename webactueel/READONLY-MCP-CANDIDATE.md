# Private Freehire catalogue MCP candidate

This branch adds a separate, unmounted native Go MCP handler. The existing mixed
account MCP, production router, existing vacancy connector, Register and archive
are unchanged. The candidate exposes exactly search_jobs, get_job, and
check_jobs_open. No account or write tools are registered. No public port or
new service is provisioned.

The existing private owner gateway must validate its owner credential on each
request and supply the current Register posting-age policy after validating the
full Config. Do not implement authorization using an incoming identity header.
Do not enable the route until the existing egress gates, private history,
controller's six REST searches, page receipts, deduplication and independent
specialist review are proven end-to-end on this exact revision. The catalogue
tools are a supplementary discovery interface, not a substitute for the
controller's REST JobSearchPage input or the final review.

The three tool outputs are always marked discovery_only, verified_count=0 and
final_score_authorized=false. Provider salary, posting date, geography and
liveness are not official verification. The existing manual-only constraints
remain unchanged. No scheduler or automatic application is enabled.

Before activation: test the candidate through the private authenticated MCP
transport, reject unauthenticated and unknown tools, verify the authoritative
Register criteria and history against the existing controller, and verify
rollback. Obtain explicit approval for production changes. Keep the old engine
available until a complete end-to-end acceptance test succeeds.

## Optional personal guest API input

The hosted guest API can return native JobSearchPage JSON with an empty original
URL and a Freehire navigation redirect. The controller now separates Freehire
navigation links from external role URL hints. A guest-only observation requires
independent official role lookup and private history comparison; no redirect is
unwrapped to obtain restricted fields. Native original role URL hints and exact
history exclusion remain unchanged. This is a manual import into the existing
controller, not a new live scanner, network grant, credential, commercial
licence, persistent hosted data store, or production release.

The guest API is limited to personal/non-commercial use, per
https://freehire.me/docs/api. No paid endpoint, plan or restricted original-link
API is used. The live route continues to require the existing source authorization
and exact fixed plan/report compatibility; the new hosted source must not be
added to the production egress allowlist by this candidate.
