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
        "https://www.hostinger.com/careers",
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


# Browser-only recovery targets from published, source-bound listing routes.
# The registration, engine task and access mode must all match. A public
# listing link is not proof of a current open role or complete pagination.
EXACT_REVIEW_HINTS = {
    # (source_type, registered_url, access_mode, actual engine task, review_url)
    "company-godaddy": ("employer_direct", "https://careers.godaddy/", "official_careers",
                        "https://careers.godaddy/jobs/search", "https://careers.godaddy/jobs/search"),
    "company-xwp": ("employer_direct", "https://xwp.co/about/careers/", "official_careers",
                    "https://xwp.co/about/careers/", "https://xwp.co/about/careers/"),
    "company-xfive": ("employer_direct", "https://www.xfive.co/jobs", "official_careers",
                      "https://www.xfive.co/jobs", "https://www.xfive.co/jobs"),
    "company-wpzoom": ("employer_direct", "https://www.wpzoom.com/careers/", "official_careers",
                       "https://www.wpzoom.com/careers/", "https://www.wpzoom.com/careers/"),
    "company-codeable": ("employer_direct", "https://codeable.applytojob.com/", "official_careers",
                         "https://codeable.applytojob.com/", "https://codeable.applytojob.com/"),
    "company-liquid-web": ("employer_direct", "https://www.liquidweb.com/careers/", "official_careers",
                           "https://www.liquidweb.com/careers/", "https://www.liquidweb.com/careers/"),
    "company-caballero": ("employer_direct", "https://www.caballero.lv/career/", "official_careers",
                          "https://www.caballero.lv/career/", "https://www.caballero.lv/career/"),
    "smashing-jobs": ("job_board", "https://www.smashingmagazine.com/jobs/", "public_web",
                      "https://www.smashingmagazine.com/jobs/", "https://www.smashingmagazine.com/jobs/"),
    "dynamite-jobs": ("job_board", "https://dynamitejobs.com/skill/remote-wordpress-jobs", "public_web",
                      "https://dynamitejobs.com/skill/remote-wordpress-jobs",
                      "https://dynamitejobs.com/skill/remote-wordpress-jobs"),
    "post-status-jobs": ("wordpress_discovery", "https://poststatus.com/jobs/", "public_web",
                         "https://poststatus.com/jobs/", "https://poststatus.com/jobs/"),
    "remote-io-europe": ("job_board", "https://remote.io/remote-jobs/europe", "public_web",
                         "https://remote.io/remote-jobs/europe", "https://remote.io/remote-jobs/europe"),
    "remote-rocketship": ("job_board", "https://www.remoterocketship.com/", "public_web",
                          "https://www.remoterocketship.com/", "https://www.remoterocketship.com/"),
    "justremote": ("job_board", "https://justremote.co/remote-jobs", "public_web",
                   "https://justremote.co/remote-jobs", "https://justremote.co/remote-jobs-in-netherlands"),
    # Public search forms and official career pages, not proof of fresh roles.
    "arbeitsagentur-de": ("job_board", "https://www.arbeitsagentur.de/jobsuche/", "public_web",
                         "https://www.arbeitsagentur.de/jobsuche/", "https://www.arbeitsagentur.de/jobsuche/"),
    "vdab-be": ("job_board", "https://www.vdab.be/vindeenjob/vacatures", "public_web",
                "https://www.vdab.be/vindeenjob/vacatures", "https://www.vdab.be/vindeenjob/vacatures"),
    "leforem-be": ("job_board", "https://www.leforem.be/citoyens/offres-emploi.html", "public_web",
                   "https://www.leforem.be/citoyens/offres-emploi.html",
                   "https://www.leforem.be/recherche-offres/resultat-recherche-offre"),
    "jobs-ch": ("job_board", "https://www.jobs.ch/en/", "public_web",
                "https://www.jobs.ch/en/", "https://www.jobs.ch/en/vacancies/?term="),
    "talent-com-nl": ("job_board", "https://nl.talent.com/", "public_web",
                      "https://nl.talent.com/", "https://nl.talent.com/"),
    "jobserve-nl": ("job_board", "https://www.jobserve.com/nl/en/Job-Search/", "public_web",
                    "https://www.jobserve.com/nl/en/Job-Search/", "https://www.jobserve.com/nl/en/Job-Search/"),
    "cord-tech": ("job_board", "https://cord.com/", "public_web+account_optional",
                  "https://cord.com/", "https://cord.com/"),
    "huzzle": ("discovery", "https://www.huzzle.com/", "public_web",
                "https://www.huzzle.com/", "https://www.huzzle.com/talents"),
    "findwork-dev": ("discovery", "https://findwork.dev/", "public_web",
                      "https://findwork.dev/", "https://findwork.dev/"),
    "company-accesstive": ("employer_direct", "https://accesstive.com/careers/", "official_careers",
                           "https://accesstive.com/careers/", "https://accesstive.com/careers/"),
    "sama-talent-careers": ("employer_direct", "https://samatalent.com/job/", "public_api",
                           "https://samatalent.com/job/", "https://samatalent.com/job/"),
    "company-10clouds": ("employer_direct", "https://10clouds.com/careers/", "official_careers",
                         "https://10clouds.com/careers/", "https://10clouds.com/careers/"),
    "company-3six5-digital": ("employer_direct", "https://www.3six5digital.co.uk/careers", "official_careers",
                             "https://www.3six5digital.co.uk/careers", "https://www.3six5digital.co.uk/careers"),
}

# Published access limits: inspect only the visible free preview; no login,
# subscription, alternate transport or claim of complete provider coverage.
PUBLIC_PREVIEW_HINTS = {
    "hiddenjobs": ("discovery", "https://hiddenjobs.dev/", "public_web", "https://hiddenjobs.dev/"),
}

# Actual public postings have been observed under these indexed ATS domains.
# This is a controller query hint, never a request to an ATS API or a claim
# of a current/eligible posting. Unrelated regions and role families still
# require the normal specialist filters. No individual tenant is invented.
PUBLIC_ATS_INDEX_HINTS = {
    "join-ats": ("https://join.com/", "official_ats", "join.com/companies"),
    "breezyhr": ("https://breezy.hr/", "official_ats", "breezy.hr"),
    "manatal-ats": ("https://careers-page.com/", "official_ats", "careers-page.com"),
    "jobylon-ats": ("https://emp.jobylon.com/jobs/", "public_api", "emp.jobylon.com/jobs"),
}


# These are exact registered employers associated with a public ATS tenant.
# The ATS provider ledger remains not_reached: tenant subsets never prove
# whole-provider coverage. Reference an existing employer review instead of
# generating another fetch. Never supply a guessed tenant or replay a refusal.
REGISTERED_TENANT_REVIEW = {
    "recruitee": ("https://recruitee.com/", "public_api+auth_uncertain", (
        ("company-hygraph", "https://hygraph.recruitee.com/", "https://hygraph.recruitee.com/"),
        ("company-xfive", "https://www.xfive.co/jobs", "https://www.xfive.co/jobs"),
    )),
    "jazzhr": ("https://www.jazzhr.com/", "official_ats", (
        ("company-codeable", "https://codeable.applytojob.com/", "https://codeable.applytojob.com/"),
    )),
    "jobvite": ("https://jobs.jobvite.com/", "official_ats", (
        ("company-liquid-web", "https://www.liquidweb.com/careers/", "https://www.liquidweb.com/careers/"),
    )),
    "rippling-ats": ("https://ats.rippling.com/", "official_ats", (
        ("company-domaine", "https://ats.rippling.com/domaine-careers/jobs",
         "https://ats.rippling.com/domaine-careers/jobs"),
    )),
}


def exact_html_task(row, specs, url):
    ids = row.get("task_ids", [])
    if len(ids) != 1:
        return False
    task = specs[ids[0]]
    return (task.get("kind") == "html" and task.get("scope") == "bounded_discovery"
            and task.get("source_ids") == [row["source_id"]]
            and task.get("params") == {} and task.get("base_url") == url)


def exact_review_hint(row, specs):
    hint = EXACT_REVIEW_HINTS.get(row["source_id"])
    if (hint and row.get("status") == "active"
            and (row.get("source_type"), row.get("base_url"), row.get("access_mode")) == hint[:3]
            and exact_html_task(row, specs, hint[3])):
        return hint[4]
    return None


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
        if reason in {"retired_by_user", "excluded_marketplace",
                      "provider_terms_no_automated_collection", "provider_catalog_closed"}:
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
        elif (source["status"] == "unavailable" and reasons == {PAGE_GAP}
              and sid in PUBLIC_PREVIEW_HINTS and row.get("status") == "active"
              and (row.get("source_type"), row.get("base_url"), row.get("access_mode")) ==
                  PUBLIC_PREVIEW_HINTS[sid][:3]
              and exact_html_task(row, specs, PUBLIC_PREVIEW_HINTS[sid][3])):
            action.update(route="public_preview_only_review", public_url=row["base_url"],
                          scope="visible_free_preview_only", allow_login=False,
                          allow_paid_access=False, provider_coverage_complete=False,
                          verify_exact_employer=True, verify_original_publication=True,
                          no_redirect_replay=True)
        elif (source["status"] == "unavailable" and reasons == {PAGE_GAP}
              and exact_review_hint(row, specs)):
            action.update(route="chatgpt_browser_review_required",
                          public_url=exact_review_hint(row, specs),
                          scope="exact_registered_listing_review",
                          verify_exact_employer=True,
                          verify_original_publication=True,
                          no_redirect_replay=True)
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
                   # Suggest a read-only review of the independently verified
                   # same-origin listing, never replay the observed redirect.
                   or (sid == "company-hostinger"
                       and reasons == {"http_301_no_redirect_or_retry"}
                       and exact_html_task(row, specs, hint[0]))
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
        # A targeted public search supplement is not a replacement for the
        # original cursor/listing. It requires the same controller verification.
        if (sid == "reed-uk" and action["route"] == "chatgpt_browser_review_required"
                and action.get("scope") == "unproven_pagination_review_preserved_cursor"):
            action["review_search_url"] = "https://www.reed.co.uk/jobs/wordpress-jobs"
        source["controller_recovery"] = action

    # Second pass uses the completed employer recovery annotations, independent
    # of Register order. No new requests, candidates, statuses or source rows.
    by_id = {source["source_id"]: source for source in sources}
    for sid, (registered, mode, bindings) in REGISTERED_TENANT_REVIEW.items():
        row, source = rows.get(sid), by_id.get(sid)
        if not row or not source:
            continue
        action = source["controller_recovery"]
        if (row.get("status") != "active" or row.get("source_type") != "ats"
                or (row.get("base_url"), row.get("access_mode")) != (registered, mode)
                or row["task_ids"] or source["status"] != "not_reached"
                or action["route"] != "exact_source_or_tenant_review_required"):
            continue
        related = []
        for employer_id, employer_url, task_url in bindings:
            employer, evidence = rows.get(employer_id), by_id.get(employer_id)
            if (not employer or not evidence or employer.get("status") != "active"
                    or employer.get("source_type") != "employer_direct"
                    or employer.get("access_mode") != "official_careers"
                    or employer.get("base_url") != employer_url
                    or not exact_html_task(employer, specs, task_url)
                    or refused(employer_id)):
                continue
            review = evidence["controller_recovery"]["route"]
            if review not in {"chatgpt_browser_review_required", "review_saved_content_and_cursors",
                              "content_available_review_candidates", "review_no_hiring_observation"}:
                continue
            related.append({"source_id": employer_id, "reuse_route": review})
        if related:
            action.update(route="review_registered_tenant_evidence",
                          related_sources=related, reuse_existing_review=True,
                          provider_coverage_complete=False,
                          verify_exact_employer=True, verify_original_publication=True,
                          no_redirect_replay=True)

    # Domain-bound public web searches require a fresh controller action.
    # Retain not_reached and require employer identity, date, region and salary
    # verification. No automated network work is added to the engine plan.
    for sid, (registered, mode, domain) in PUBLIC_ATS_INDEX_HINTS.items():
        row, source = rows.get(sid), by_id.get(sid)
        if not row or not source:
            continue
        action = source["controller_recovery"]
        if (row.get("status") != "active" or row.get("source_type") != "ats"
                or (row.get("base_url"), row.get("access_mode")) != (registered, mode)
                or row["task_ids"] or source["status"] != "not_reached"
                or action["route"] != "exact_source_or_tenant_review_required"):
            continue
        action.update(route="review_public_ats_index", provider_coverage_complete=False,
                      query_domain=domain,
                      review_queries=[f"site:{domain} WordPress developer remote",
                                      f"site:{domain} WooCommerce remote",
                                      f"site:{domain} Elementor Gutenberg ACF remote"],
                      requires_exact_posting=True, verify_exact_employer=True,
                      verify_original_publication=True, verify_work_location=True,
                      verify_salary=True, no_redirect_replay=True,
                      allow_login=False, allow_paid_access=False)

    # Browser queue metadata is explicitly advisory; every source remains in
    # the ledger. No priority-based early stopping or automatic fetching.
    for source in sources:
        action = source["controller_recovery"]
        if action["route"] == "chatgpt_browser_review_required":
            row = rows[source["source_id"]]
            if source["source_id"] in {"arbeitsagentur-de", "vdab-be", "leforem-be",
                                       "jobs-ch", "talent-com-nl", "jobserve-nl", "findwork-dev"}:
                action["review_surface"] = "public_search_form"
                action["review_keywords"] = ["WordPress", "WooCommerce", "Elementor", "Gutenberg", "ACF"]
            elif source["source_id"] == "cord-tech":
                action["review_surface"] = "rendered_javascript_required"
            elif source["source_id"] == "huzzle":
                action["review_surface"] = "candidate_landing_requires_exact_posting"
            action["allow_login"] = False
            action["allow_paid_access"] = False
            action["review_key"] = source["source_id"]
            action["review_priority"] = (
                "targeted_wordpress" if source["source_id"] in {
                    "reed-uk", "dynamite-jobs", "post-status-jobs"}
                else "registered_employer" if row.get("source_type") == "employer_direct"
                else "registered_public_listing")
        counts[action["route"]] += 1
    return dict(counts)
