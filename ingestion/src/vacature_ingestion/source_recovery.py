"""Read-only controller handoff for registered discovery gaps.

These exact public links are routing hints, not a second source register,
network permission, coverage evidence, or a reason to replay a refusal.
"""
from collections import Counter

# Exact source/registered-URL bindings, checked against employer-published
# careers links. Shared group boards require exact employer verification.
# Never use these entries without the matching active Register row.
OFFICIAL_BROWSER_HINTS = {
    "company-flowout": (
        "https://www.flowout.com/careers",
        "https://www.flowout.com/careers",
        "official_listing_review_linked_roles"),
    "company-foursets": (
        "https://www.foursets.com/careers",
        "https://www.foursets.com/careers",
        "shared_careers_page_verify_individual_role"),
    "company-framer": (
        "https://www.framer.com/careers/",
        "https://www.framer.com/careers/",
        "official_listing_review_linked_roles"),
    "company-hygraph": (
        "https://hygraph.recruitee.com/",
        "https://hygraph.recruitee.com/",
        "rendered_official_listing_review"),
    "company-kortingscodeheld": (
        "https://kortingscodeheld.nl/vacatures/",
        "https://kortingscodeheld.nl/vacatures/",
        "shared_careers_page_verify_individual_role"),
    "company-mmg-studio": (
        "https://www.mmg.studio/careers",
        "https://www.mmg.studio/careers",
        "shared_careers_page_verify_individual_role"),
    "company-monterail": (
        "https://www.monterail.com/careers",
        "https://www.monterail.com/careers",
        "shared_careers_page_verify_individual_role"),
    "company-proof-of-work-studio": (
        "https://proofofwork.studio/jobs",
        "https://proofofwork.studio/jobs",
        "shared_careers_page_verify_individual_role"),
    "company-refokus": (
        "https://www.refokus.com/careers",
        "https://www.refokus.com/careers",
        "shared_careers_page_verify_individual_role"),
    "company-shopware": (
        "https://careers.shopware.com/en/",
        "https://careers.shopware.com/en/",
        "official_listing_review_linked_roles"),
    "company-storyblok": (
        "https://www.storyblok.com/jobs",
        "https://www.storyblok.com/jobs",
        "rendered_official_listing_review"),
    "company-sylius": (
        "https://sylius.com/company/join/",
        "https://sylius.com/company/join/",
        "official_listing_review_linked_roles"),
    "company-walterions": (
        "https://walterions.io/career/",
        "https://walterions.io/career/",
        "shared_careers_page_verify_individual_role"),
    "company-hostinger": (
        "https://www.hostinger.com/career",
        "https://www.hostinger.com/career",
        "official_listing_review_linked_roles"),
    "company-barrel": (
        "https://www.barrelny.com/careers",
        "https://www.barrelny.com/careers",
        "shared_careers_page_verify_individual_role"),
    "company-designity": (
        "https://www.designity.com/careers",
        "https://www.designity.com/careers",
        "shared_careers_page_verify_individual_role"),
    "company-directus": (
        "https://directus.com/careers",
        "https://directus.com/careers",
        "shared_careers_page_verify_individual_role"),
    "company-automattic": (
        "https://automattic.com/work-with-us/jobs/",
        "https://automattic.com/work-with-us/jobs/",
        "official_employer_listing"),
    "company-wp-engine": (
        "https://wpengine.com/careers/",
        "https://wpengine.wd1.myworkdayjobs.com/WP_Engine",
        "official_linked_ats_listing"),
    "company-wp-media": (
        "https://wp-media.me/",
        "https://saasglobal.teamtailor.com/jobs",
        "shared_group_listing_verify_exact_employer"),
    "company-yoast": (
        "https://yoast.com/careers/",
        "https://yoast.com/jobs/",
        "official_employer_listing"),
    "company-wpmu-dev": (
        "https://wpmudev.com/careers/",
        "https://wpmudev.com/careers/",
        "rendered_official_listing_review"),
    "company-onthegosystems": (
        "https://onthegosystems.com/jobs/",
        "https://onthegosystems.com/jobs/",
        "rendered_official_listing_review"),
    "company-sitecare": (
        "https://sitecare.com/careers/",
        "https://sitecare.com/careers/",
        "rendered_official_listing_review"),
    "company-brainstorm-force": (
        "https://brainstormforce.com/join/",
        "https://brainstormforce.com/join/",
        "rendered_official_listing_review"),
    "company-rank-math": (
        "https://rankmath.com/hiring/",
        "https://rankmath.com/hiring/",
        "shared_careers_page_verify_individual_role"),
    "company-fixmysite": (
        "https://fixmysite.com/join-the-team/",
        "https://fixmysite.com/join-the-team/",
        "shared_careers_page_verify_individual_role"),
    "company-themeco": (
        "https://theme.co/careers",
        "https://theme.co/careers",
        "shared_careers_page_verify_individual_role"),
    "company-fixrunner": (
        "https://apply.fixrunner.org/open-positions/",
        "https://apply.fixrunner.org/open-positions/",
        "shared_careers_page_verify_individual_role"),
    "company-ithemeland": (
        "https://ithemelandco.com/hiring/",
        "https://ithemelandco.com/hiring/",
        "shared_careers_page_verify_individual_role"),
    "company-wpbay": (
        "https://wpbay.com/careers/",
        "https://wpbay.com/careers/",
        "shared_careers_page_verify_individual_role"),
    "company-storeapps": (
        "https://www.storeapps.org/careers/",
        "https://www.storeapps.org/careers/",
        "shared_careers_page_verify_individual_role"),
    "company-superbthemes": (
        "https://superbthemes.com/careers/",
        "https://superbthemes.com/careers/",
        "shared_careers_page_verify_individual_role"),
    "company-mallard-claret": (
        "https://mallardandclaret.com/careers/",
        "https://mallardandclaret.com/careers/",
        "shared_careers_page_verify_individual_role"),
}

# A separate board binding: no employer attribution, account action or
# automatic request. Static HTML must remain unproven if the cards are hidden.
PUBLIC_BOARD_BROWSER_HINTS = {
    "undutchables": ("https://undutchables.nl/vacancies", "public_web", "https://undutchables.nl/vacancies"),
    "alfred-is": ("https://alfred.is/", "public_web", "https://alfred.is/"),
    "arbeidsplassen-no": ("https://arbeidsplassen.nav.no/stillinger", "public_web", "https://arbeidsplassen.nav.no/stillinger"),
    "dou-ua-jobs": ("https://jobs.dou.ua/", "public_web", "https://jobs.dou.ua/"),
    "eures": ("https://europa.eu/eures/portal/jv-se/home?lang=en", "public_web", "https://europa.eu/eures/portal/jv-se/home?lang=en"),
    "hellowork-fr": ("https://www.hellowork.com/fr-fr/", "public_web", "https://www.hellowork.com/fr-fr/"),
    "jobindex-dk": ("https://www.jobindex.dk/", "public_web", "https://www.jobindex.dk/jobsoegning"),
    "jobnet-dk": ("https://jobnet.dk/", "public_web", "https://jobnet.dk/"),
    "net-empregos-pt": ("https://www.net-empregos.com/", "public_web", "https://www.net-empregos.com/"),
    "powertofly": ("https://powertofly.com/jobs", "public_web", "https://powertofly.com/jobs"),
    "the-hub": ("https://thehub.io/jobs", "public_web", "https://thehub.io/jobs?countryCode=REMOTE&sorting=mostPopular"),
    "together-abroad": ("https://www.togetherabroad.nl/jobs/", "public_web", "https://www.togetherabroad.nl/jobs/"),
    # Registered URL, exact access mode, separately reviewed public target.
    "four-day-week": ("https://4dayweek.io/jobs", "public_web+account_optional",
        "https://4dayweek.io/jobs"),
    "aworkado-nl-remote": ("https://aworkado.co/remote/software-engineering/netherlands", "public_web",
        "https://aworkado.co/remote/software-engineering/netherlands"),
    "consultant-nl-freelance": ("https://www.consultant.nl/freelance", "public_web",
        "https://www.consultant.nl/freelance"),
    "remote-com": ("https://remote.com/jobs", "public_web",
        "https://remote.com/jobs/all"),
    "remote-rebellion": ("https://remoterebellion.com/weekly-remote-jobs", "public_web",
        "https://remoterebellion.com/weekly-remote-jobs"),
    "remoteleaf": ("https://remoteleaf.com/", "public_web",
        "https://remoteleaf.com/"),
    "trulyremotework": ("https://trulyremotework.com/", "public_web",
        "https://trulyremotework.com/"),
}

PUBLIC_DISCOVERY_BROWSER_HINTS = {
    "jobdex-eu": ("https://jobdex.io/", "public_web", "https://jobdex.io/jobs"),
    "openjobseu": ("https://openjobseu.org/", "public_web", "https://openjobseu.org/"),
}

# Exact bounded HTML routes observed to paginate without recognized records.
# A rel=next link alone is not sufficient evidence of a job-listing page.
# Preserve the next cursor for controller review instead of repeatedly reading
# unproven HTML. Positive listing evidence still allows ordinary pagination.
UNPROVEN_PAGINATION_REASON = "unproven_html_pagination_cursor_preserved"
UNPROVEN_PAGINATION_SOURCES = {
    "secretremote": ("https://secretremote.com/", "discovery"),
    "reed-uk": ("https://www.reed.co.uk/jobs", "job_board"),
    "magnetme": ("https://magnet.me/nl-NL/vacatures", "job_board"),
}


def is_unproven_pagination_route(task):
    ids = task.get("source_ids", [])
    binding = UNPROVEN_PAGINATION_SOURCES.get(ids[0]) if len(ids) == 1 else None
    return bool(binding and task.get("kind") == "html"
                and task.get("scope") == "bounded_discovery"
                and task.get("params") == {}
                and task.get("base_url") == binding[0])


DENIALS = frozenset({
    "http_401", "http_403", "http_429", "robots_disallow",
    "robots_unavailable_or_denied", "challenge_or_access_denied",
    "terms_disallow", "provider_refused",
    "connector_egress_host_not_approved", "connector_egress_dns_changed",
    "nonpublic_dns", "unsafe_url", "literal_ip",
})
PAGE_GAP = "page_has_no_proven_job_listing"
REDIRECTS = frozenset("http_"+str(code)+"_no_redirect_or_retry"
                      for code in (301, 302, 303, 307, 308))
TERMINAL = frozenset({"complete_query", "partial", "blocked",
                      "unavailable", "page_only"})


def annotate_recovery(plan, state, sources):
    """Annotate existing ledger entries without changing any status or count.

    A pending or refused task is never routed to a different search provider.
    Only exact active bindings can suggest a published browser URL. Unknown
    routes need specialist evidence, not guessed tenants.
    """
    rows = {row["source_id"]: row for row in plan["sources"]}
    specs = {t["task_id"]: t for t in plan["tasks"]}
    tasks = state["tasks"]
    counts = Counter()
    def refused(sid):
        row = rows.get(sid)
        return bool(row and any(
            tasks[k]["status"] == "blocked" or
            tasks[k].get("reason") in DENIALS
            for k in row["task_ids"]))

    for source in sources:
        sid = source["source_id"]
        row = rows[sid]
        items = [tasks[k] for k in row["task_ids"]]
        reasons = {s.get("reason") for s in items}
        reason = source.get("reason")
        hint = OFFICIAL_BROWSER_HINTS.get(sid)
        # Every entry is a recommendation, not a performed action.
        action = {"state": "not_run", "coverage_effect": "none",
                  "network_requests": 0, "automatic_fetch": False,
                  "requires_controller_review": True}
        if reason in {"retired_by_user", "excluded_marketplace"}:
            action["route"] = "do_not_reactivate"
        elif (sid == "eneba-ashby-careers" and
              row.get("base_url") == "https://jobs.ashbyhq.com/eneba" and
              refused("ashby")):
            action["route"] = "provider_refused_do_not_retry"
        elif refused(sid) or reason in DENIALS or source["status"] == "blocked":
            action["route"] = ("network_policy_review_required"
                               if reasons & {"connector_egress_dns_changed",
                                             "connector_egress_host_not_approved"}
                               else "provider_refused_do_not_retry")
        elif items and any(s["status"] not in TERMINAL for s in items):
            action["route"] = "existing_engine_batch_pending"
        elif source.get("pagination_complete") is True:
            action["route"] = "content_available_review_candidates"
        elif source["status"] == "checked_content":
            action["route"] = "review_saved_content_and_cursors"
        elif source.get("official_no_hiring_observations"):
            action["route"] = "review_no_hiring_observation"
        elif not items:
            action["route"] = "exact_source_or_tenant_review_required"
        elif (sid in UNPROVEN_PAGINATION_SOURCES
              and row.get("status") == "active"
              and (row.get("base_url"), row.get("source_type")) ==
                  UNPROVEN_PAGINATION_SOURCES[sid]
              and row.get("access_mode") == "public_web"
              and source["status"] == "unavailable"
              and reasons == {UNPROVEN_PAGINATION_REASON}
              and len(items) == 1
              and is_unproven_pagination_route(specs[row["task_ids"][0]])
              and items[0].get("cursor") is not None):
            action.update(route="chatgpt_browser_review_required",
                          public_url=row["base_url"],
                          scope="unproven_pagination_review_preserved_cursor",
                          verify_exact_employer=True,
                          verify_original_publication=True,
                          no_redirect_replay=True)
        elif (hint and row.get("status") == "active"
              and row.get("source_type") == "employer_direct"
              and row.get("access_mode") == "official_careers"
              and row.get("base_url") == hint[0]
              and source["status"] == "unavailable"
              and (reasons == {PAGE_GAP}
                   or (sid == "company-wp-engine"
                       and reasons and reasons <= REDIRECTS)
                   or (sid == "company-automattic"
                       and reasons == {"http_404_no_redirect_or_retry"}
                       and len(row["task_ids"]) == 1
                       and specs[row["task_ids"][0]]["base_url"] ==
                       "https://boards-api.greenhouse.io/v1/boards/automatticcareers/jobs"))):
            action.update(route="chatgpt_browser_review_required",
                          public_url=hint[1], scope=hint[2],
                          verify_exact_employer=True,
                          verify_original_publication=True,
                          no_redirect_replay=True)
        elif (sid in (PUBLIC_BOARD_BROWSER_HINTS if row.get("source_type") == "job_board"
                      else PUBLIC_DISCOVERY_BROWSER_HINTS if row.get("source_type") == "discovery"
                      else {})
              and row.get("status") == "active"
              and (row.get("base_url"), row.get("access_mode")) ==
                  (PUBLIC_BOARD_BROWSER_HINTS if row.get("source_type") == "job_board"
                   else PUBLIC_DISCOVERY_BROWSER_HINTS)[sid][:2]
              and source["status"] == "unavailable"
              and reasons == {PAGE_GAP}
              and len(row["task_ids"]) == 1
              and specs[row["task_ids"][0]]["kind"] == "html"
              and specs[row["task_ids"][0]]["base_url"] == row["base_url"]
              and specs[row["task_ids"][0]]["source_ids"] == [sid]):
            target = (PUBLIC_BOARD_BROWSER_HINTS if row.get("source_type") == "job_board"
                      else PUBLIC_DISCOVERY_BROWSER_HINTS)[sid][2]
            action.update(route="chatgpt_browser_review_required",
                          public_url=target,
                          scope=("rendered_public_board_verify_individual_role"
                                 if target == row["base_url"] else
                                 "public_linked_board_verify_individual_role"),
                          verify_exact_employer=True,
                          verify_original_publication=True,
                          no_redirect_replay=True)
        elif reason == PAGE_GAP:
            # No automatic URL extraction from arbitrary markup or error bodies.
            action["route"] = "manual_listing_evidence_review_required"
        else:
            action["route"] = "review_transport_or_source_gap"
        counts[action["route"]] += 1
        source["controller_recovery"] = action
    return dict(counts)
