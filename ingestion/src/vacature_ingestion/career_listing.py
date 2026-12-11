"""Reviewed, exact source-card profiles for bounded HTML listing evidence.

Profiles are not new network routes, source authorization, complete pagination,
freshness proof or eligibility. A provider card may show an old or unsuitable role.
"""
from collections import defaultdict
from dataclasses import dataclass
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from .career_state import VOID, HIDDEN, fold


def sel(tag, classes=""):
    return tag, frozenset(classes.split())


@dataclass(frozen=True)
class Profile:
    source_id: str
    company: str
    path: str
    anchor: tuple
    ancestors: tuple = ()
    parent: tuple | None = None
    title_node: tuple | None = None
    open_node: tuple | None = None
    trailing_slash: bool = True
    card_node: tuple | None = None
    role_origin: str | None = None
    redundant_anchor: tuple | None = None


SLUG = r"[a-z0-9][a-z0-9-]{0,239}"
CAREER = r"/careers/" + SLUG + r"/?"
JOB = r"/job/" + SLUG + r"/?"
PROFILES = {
    "https://wp-media.me/": Profile(
        "company-wp-media", "WP Media", r"/jobs/[0-9]{1,12}-" + SLUG,
        sel("a", "job-item"), (sel("section", "main-section section-gray-light section-with-shadow"),),
        title_node=sel("h3", "job-title"), trailing_slash=False,
        role_origin="https://saasglobal.teamtailor.com"),
    "https://www.mmg.studio/careers": Profile(
        "company-mmg-studio", "MMG Studio", CAREER,
        sel("a", "button is-link w-inline-block"), (sel("div", "careers-cms_list w-dyn-items"),),
        title_node=sel("h3", "heading-style-h5"), card_node=sel("div", "careers-card_wrapper"),
        trailing_slash=False, redundant_anchor=sel("a", "absolute-link w-inline-block")),
    "https://www.monterail.com/careers": Profile(
        "company-monterail", "Monterail", CAREER,
        sel("a", "button button--primary button--white"), (),
        title_node=sel("h3", "font-dr text-24"), trailing_slash=False,
        card_node=sel("div", "flex flex-col items-start gap-24 border-b border-gray-700 py-32")),
    "https://sitecare.com/careers/": Profile(
        "company-sitecare", "SiteCare", r"/apply/[A-Za-z0-9]{10}/[A-Za-z0-9][A-Za-z0-9-]{0,180}",
        sel("a", "wp-block-button__link wp-element-button"), (sel("div", "sitecare-careers"),),
        title_node=sel("span", "sitecare-job-title"), card_node=sel("details", "sitecare-job"),
        trailing_slash=False, role_origin="https://sitecare.applytojob.com"),
    "https://sylius.com/company/join/": Profile(
        "company-sylius", "Sylius", r"/job-offer/" + SLUG + r"/?",
        sel("a", "lead-bold text-lead mb-2 d-inline-block"),
        (sel("div", "post-type-page"), sel("div", "wp-block-group alignwide"))),
    "https://careers.shopware.com/en/": Profile(
        "company-shopware", "Shopware", r"/l/en/o/" + SLUG,
        sel("a", "tw-group tw-relative tw-flex tw-flex-col tw-gap-2"),
        (sel("ul", "collapsible--content"),),
        title_node=sel("span", "type-body-lg tw-font-semibold"),
        trailing_slash=False, role_origin="https://shopwareag.recruitee.com"),
    # Independently reviewed visible cards, limited to their official source.
    "https://wpmudev.com/careers/": Profile(
        "company-wpmu-dev", "WPMU DEV", r"/career/" + SLUG + r"/?",
        sel("a", "dev-jobs__item-link"), (sel("div", "dev-jobs__items"),),
        title_node=sel("h4"), card_node=sel("div", "dev-jobs__item")),
    "https://www.refokus.com/careers": Profile(
        "company-refokus", "Refokus", CAREER,
        sel("a", "c-button cc-main w-inline-block"), (sel("div", "c-roles_list w-dyn-items"),),
        title_node=sel("h3", "c-heading-7"), card_node=sel("div", "c-role_item w-dyn-item"),
        trailing_slash=False),
    "https://careers.godaddy/jobs/search": Profile(
        "company-godaddy", "GoDaddy", r"/jobs/" + SLUG,
        sel("a"), (sel("article", "job-search-results-card-col"),),
        parent=sel("h3", "card-title job-search-results-card-title"), trailing_slash=False),
    "https://directus.com/careers": Profile(
        "company-directus", "Directus", CAREER,
        sel("a", "framer-1b5emzg framer-1ei4roq"),
        (sel("div", "framer-1aj2m11-container"),),
        title_node=sel("div", "framer-1v5vf84"), card_node=sel("div", "framer-hh9m2w"),
        trailing_slash=False),
    # First-party Framer role cards use ./slug under the registered /careers/ URL.
    "https://www.framer.com/careers/": Profile(
        "company-framer", "Framer", CAREER,
        sel("a", "framer-1jjs129 framer-15ri6b4"),
        (sel("div", "framer-qb8tyw"), sel("div", "framer-i6kktg")),
        title_node=sel("div", "framer-lrntck"), trailing_slash=False),
    # The employer publishes these exact tenant links on its own career page.
    "https://www.hostinger.com/careers": Profile(
        "company-hostinger", "Hostinger",
        r"/hostinger/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",
        sel("a", "careers-positions-section__position-item"),
        (sel("div", "careers-positions-section__position"),),
        title_node=sel("div", "careers-positions-section__position-title"),
        trailing_slash=False, role_origin="https://jobs.ashbyhq.com"),
    # Fourth batch: public board cards are discovery evidence, not employer attribution.
    "https://www.getonbrd.com/jobs-remote": Profile(
        "getonboard", "", r"/jobs/" + SLUG + r"/" + SLUG,
        sel("a", "results-item tooltipster"),
        (sel("div", "main-container"), sel("ul", "gb-results-list")),
        title_node=sel("strong", "pr-3"), trailing_slash=False),
    "https://www.jobbird.com/nl/dienstverband/thuiswerk": Profile(
        "jobbird-thuiswerk", "", r"/nl/vacature/[0-9]{1,12}-" + SLUG,
        sel("a", "job-search__result-list__result__title"),
        (sel("h2", "fw-bold"),), trailing_slash=False),
    "https://builtin.com/jobs": Profile(
        "built-in", "", r"/job/" + SLUG + r"/[0-9]{1,12}",
        sel("a", "card-alias-after-overlay text-break"),
        (sel("div", "left-side-tile-item-3"),),
        parent=sel("h2", "font-barlow fw-medium"), trailing_slash=False),
    "https://www.ycombinator.com/jobs": Profile(
        "yc-jobs", "", r"/companies/" + SLUG + r"/jobs/[A-Za-z0-9]{7}-" + SLUG,
        sel("a", "font-semibold leading-tight text-linkColor"),
        (sel("div", "flex flex-col justify-start gap-x-2 gap-y-2 md:flex-row"),),
        parent=sel("div", "flex flex-col items-start gap-y-1"), trailing_slash=False),
    "https://www.iamexpat.nl/career/jobs-netherlands": Profile(
        "iamexpat", "", r"/career/jobs-netherlands/" + SLUG + r"/" + SLUG + r"/[A-Za-z0-9]{22}",
        sel("a", "JobBoardItemCard_cardWrapper__zmd_i"),
        (sel("div", "relative flex flex-col gap-[18px]"), sel("div", "flex flex-col gap-6 w-full")),
        title_node=sel("span", "title-7 line-clamp-3 break-words"), trailing_slash=False),
    "https://designbetter.com/jobs": Profile(
        "designbetter-jobs", "", r"/jobs/[a-z0-9]{25}",
        sel("a", "fg-board-link"), (sel("ol", "fg-board"), sel("div", "fg-board-row")),
        parent=sel("h3", "fg-board-title"), trailing_slash=False),
    "https://www.karriere.at/jobs": Profile(
        "karriere-at", "", r"/jobs/[0-9]{1,12}",
        sel("a", "m-jobsListItem__titleLink"), (sel("div", "m-jobsListItem__dataContainer"),),
        parent=sel("h2", "m-jobsListItem__title"), trailing_slash=False),
    "https://www.ifyoucouldjobs.com/": Profile(
        "ifyoucouldjobs", "", r"/jobs/[0-9]{1,12}",
        sel("a", "job-link"), (sel("article", "job-item"),),
        title_node=sel("h2", "heading-2"), trailing_slash=False),
    "https://www.youngcapital.nl/thuiswerk-vacatures": Profile(
        "youngcapital-thuiswerk", "", r"/vacatures/[0-9]{1,12}-" + SLUG,
        sel("a", "card__body job-opening__item"),
        (sel("div", "job-opening-grouping-extended"), sel("div", "card--job-opening")),
        title_node=sel("h3"), trailing_slash=False),
    "https://remotehunt.app/jobs": Profile(
        "remotehunt", "", r"/job/" + SLUG + r"-[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}",
        sel("a", "flex w-full flex-col rounded-xl border border-line"),
        (sel("main"), sel("ul", "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3")),
        title_node=sel("span", "font-display text-base font-bold leading-snug text-ink"),
        trailing_slash=False),
    "https://encelyte.com/careers": Profile(
        "company-encelyte", "Encelyte", CAREER,
        sel("a", "group flex w-full scroll-mt-28 items-center justify-between"),
        (sel("main"), sel("div", "overflow-hidden divide-y")),
        title_node=sel("h3", "font-sans font-semibold text-white"), trailing_slash=False),
    "https://infinum.com/careers/": Profile(
        "company-infinum", "Infinum",
        r"/careers/(?!(?:open-job-application|benefits)/?$)" + SLUG + r"/?",
        sel("a", "job-item__link"),
        (sel("ul", "block-jobs-filter__jobs-wrapper js-block-jobs-filter-container"),
         sel("li", "job-item js-block-jobs-filter-job")),
        title_node=sel("p", "job-item__title")),
    "https://www.ivlcreatives.com/team/careers": Profile(
        "company-ivl-creatives", "IVL Creatives", CAREER,
        sel("a", "job_title_link w-inline-block"),
        (sel("div", "open_positions_component w-dyn-items"), sel("div", "row w-dyn-item")),
        title_node=sel("div", "text-size-large-n"), trailing_slash=False),
    "https://parachutedesign.ca/careers/": Profile(
        "company-parachute-design", "Parachute Design", CAREER,
        sel("a", "smart-animation animation--from-bottom-fade"),
        (sel("section", "career-intro-section"), sel("ul", "accordion-list")),
        parent=sel("li")),
    "https://www.sanity.io/careers": Profile(
        "company-sanity", "Sanity", CAREER,
        sel("a", "absolute inset-0"),
        (sel("ul", "flex flex-col md:col-span-8"),
         sel("li", "group relative border-t border-border-base py-24")),
        title_node=sel("span", "sr-only"), trailing_slash=False),
    "https://careers.thatworks.agency/": Profile(
        "company-thatworks-agency", "That Works", r"/jobs/" + SLUG,
        sel("a", "group flex items-center justify-between no-underline"),
        (sel("main"), sel("div", "scroll-mt-24"), sel("aside", "bg-white shadow-panel")),
        title_node=sel("h3", "font-semibold"), trailing_slash=False),
    "https://careers.vaimo.com/jobs": Profile(
        "company-vaimo", "Vaimo", r"/jobs/[0-9]{1,12}-" + SLUG,
        sel("a", "@sm:line-clamp-2 flex wrap-anywhere"),
        (sel("div", "jobs-list-container"), sel("ul", "company-links"), sel("li", "w-full")),
        trailing_slash=False),
    "https://saytar.net/careers/": Profile(
        "company-saytar", "Saytar", r"/career/" + SLUG + r"/?",
        sel("a", "elementor-button elementor-button-link elementor-size-sm"),
        (sel("div", "e-con-inner"),),
        title_node=sel("h3", "elementor-heading-title elementor-size-default"),
        card_node=sel("div", "sx-card card-shadow")),
    # Group board: the team.blue brand is not proof of the legal employer.
    "https://careers.team.blue/": Profile(
        "company-team-blue", "", r"/jobs/[0-9]{1,12}-" + SLUG,
        sel("a", "no-company-style wrap-anywhere hyphens-auto"),
        (sel("ul", "company-links"), sel("li", "group")),
        parent=sel("div", "flex w-full flex-col"), trailing_slash=False),
    "https://dailyremote.com/": Profile(
        "dailyremote", "", r"/remote-job/" + SLUG + r"-[0-9]{1,12}",
        sel("a"), (sel("div", "lst-feed"), sel("article", "lst-card js-card")),
        parent=sel("h2", "lst-card__title"), trailing_slash=False),
    "https://www.itjobs.pt/emprego": Profile(
        "itjobs-pt", "", r"/oferta/[0-9]{1,12}/" + SLUG,
        sel("a", "title"), (sel("ul", "list-unstyled listing"), sel("li")),
        parent=sel("div", "list-title"), trailing_slash=False),
    "https://remoteyeah.com/": Profile(
        "remote-yeah", "", r"/jobs/remote-" + SLUG,
        sel("a", "job-card-title"),
        (sel("article", "job-card"), sel("div", "job-card-inner")),
        parent=sel("div", "job-card-details"), trailing_slash=False),
    "https://berrybell.ai/careers/": Profile(
        "company-berrybell", "BerryBell", CAREER,
        sel("a", "card group flex h-full flex-col"),
        (sel("main"), sel("div", "grid gap-5 md:grid-cols-2"), sel("div", "bb-rise h-full")),
        title_node=sel("h3", "mb-0 mt-4 font-bold")),
    "https://www.boldare.com/career/offers/": Profile(
        "company-boldare", "Boldare", r"/career/[A-Za-z0-9][A-Za-z0-9-]{0,239}/?",
        sel("a", "link offer__container"),
        (sel("div", "offers__container"), sel("div", "offers__container-row")),
        title_node=sel("h3", "offer__detail--short")),
    "https://cycles.agency/careers": Profile(
        "company-cycles-agency", "Cycles", CAREER,
        sel("a", "card link-card career w-inline-block"),
        (sel("div", "grid-3-columns careers w-dyn-items"), sel("div", "w-dyn-item")),
        title_node=sel("h3", "heading-h4-size mg-bottom-10px"), trailing_slash=False),
    "https://ats.rippling.com/domaine-careers/jobs": Profile(
        "company-domaine", "Domaine",
        r"/domaine-careers/jobs/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}",
        sel("a", "css-1f4uuoy epvls061"),
        (sel("div", "css-oxhdrx"), sel("div", "css-aapqz6")),
        trailing_slash=False),
    "https://inside.wpriders.com/careers/": Profile(
        "company-wpriders", "WPRiders", CAREER,
        sel("a", "careercardbig-con-title"),
        (sel("div", "careers-main-items"), sel("div", "careercardbig"))),
    "https://pressable.com/careers/": Profile(
        "company-pressable", "Pressable", CAREER, sel("a", "job-listing"),
        (sel("div", "job-listings-container"),),
        title_node=sel("h2", "job-title"), open_node=sel("span", "tag status-open")),
    "https://careers.multidots.com/": Profile(
        "company-multidots", "Multidots", CAREER, sel("a"),
        (sel("div", "job-listing-details"), sel("div", "job-listing-box")),
        parent=sel("h3", "name")),
    "https://zenwp.co/careers/": Profile(
        "company-zen-wp", "Zen WP", r"/careers/junior-support-engineer-(?:non-)?usa/?",
        sel("a"), (sel("div", "entry-content-wrapper"),
                   sel("section", "av_textblock_section"), sel("div", "avia_textblock")),
        parent=sel("p")),
    "https://authenticjobs.com/": Profile(
        "authentic-jobs", "", r"/job/[0-9]{1,12}/" + SLUG + r"/?",
        sel("a", "job-card__link"), (sel("ol", "job-list"), sel("li", "job-card")),
        title_node=sel("h3")),
    "https://wpcareerhub.com/jobs/": Profile(
        "wp-career-hub", "", JOB, sel("a"),
        (sel("div", "wch-jobs-list"), sel("article", "wch-job-row")),
        parent=sel("h2", "wch-job-title")),
    "https://nodesk.co/remote-jobs/europe/": Profile(
        "nodesk-europe", "", r"/remote-jobs/" + SLUG + r"/?",
        sel("a"), (sel("ul", "list mv0 pl0"), sel("li", "dt-s dt-ns pa3 w-100")),
        parent=sel("h2", "fw6 lh-title")),
    "https://4dayweek.io/jobs": Profile(
        "four-day-week", "", r"/job/" + SLUG + r"-[a-f0-9]{8}/?",
        sel("a", "group-hover:underline"), (sel("div", "group relative grid"),),
        parent=sel("h3", "line-clamp-2 font-bold"), trailing_slash=False),
    "https://euremotejobs.com/": Profile(
        "eu-remote-jobs", "", JOB, sel("a", "job-card-link"),
        (sel("div", "job-listings-container"),), title_node=sel("h2", "job-title")),
    "https://www.awwwards.com/jobs/": Profile(
        "awwwards-jobs", "", r"/jobs/" + SLUG + r"\.html",
        sel("a"), (sel("ul", "grid-cards js-ajax-entries"), sel("div", "card-job")),
        parent=sel("h3", "card-job__title"), trailing_slash=False),
}
# Preserve the existing caller-facing mapping.
BINDINGS = {url: (p.source_id, p.company) for url, p in PROFILES.items()}


def exact_role_url(href, base):
    """Only the reviewed role origin and path, without query, fragment or redirect."""
    profile = PROFILES.get(base)
    if not profile or not isinstance(href, str):
        return None
    origin = profile.role_origin or ("https://" + urlsplit(base).netloc)
    if profile.role_origin and not href.startswith(origin + "/"):
        return None
    path = href[len(origin):] if href.startswith(origin + "/") else href
    if base == "https://sitecare.com/careers/":
        path = path.removesuffix("?source=Our%20Career%20Page%20Widget")
    if base == "https://directus.com/careers" and path.startswith("./careers/"):
        path = path[1:]
    if base == "https://www.framer.com/careers/" and re.fullmatch(r"\./" + SLUG, path):
        path = "/careers/" + path[2:]
    if not re.fullmatch(profile.path, path):
        return None
    return origin + path.rstrip("/") + ("/" if profile.trailing_slash else "")


def matches(node, selector):
    return node[0] == selector[0] and selector[1] <= node[1]


_HOSTINGER_PAGE = "https://www.hostinger.com/careers"


class _HostingerPages(HTMLParser):
    """Recognize Hostinger's client-side masking of its public numbered cards."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards = []
        self.buttons = []

    def handle_starttag(self, tag, attrs):
        a = {}
        for key, value in attrs:
            a.setdefault(key, value)
        cls = set((a.get("class") or "").split())
        qa = a.get("data-qa") or ""
        if tag == "div" and "careers-positions-section__position" in cls:
            slot = re.fullmatch(r"careers-page-positions-section-position-item-([0-9]{1,3})", qa)
            if slot:
                self.cards.append((int(slot[1]), qa, a.get("style") or ""))
        if tag == "button" and "templates-pagination__button" in cls:
            page = re.fullmatch(r"pagination-page-([1-9][0-9]?)", qa)
            if page and a.get("aria-label") == page[1]:
                self.buttons.append(int(page[1]))

    def masked_slots(self):
        count = len(self.cards)
        if (not 10 < count <= 100
                or [slot for slot, _, _ in self.cards] != list(range(count))
                or self.buttons != list(range(1, (count + 9) // 10 + 1))
                or any(style != ("" if slot < 10 else "display:none;")
                       for slot, _, style in self.cards)):
            return frozenset()
        return frozenset(qa for slot, qa, _ in self.cards if slot >= 10)


class _Cards(HTMLParser):
    def __init__(self, base, profile, public_page_slots=frozenset()):
        super().__init__(convert_charrefs=True)
        self.base, self.profile = base, profile
        self.public_page_slots = public_page_slots
        self.stack = []
        self.card = None
        self.roles = defaultdict(set)

    def handle_starttag(self, tag, attrs):
        # HTML uses the first occurrence of a duplicate attribute.
        a = {}
        for key, value in attrs:
            a.setdefault(key, value)
        cls = set((a.get("class") or "").split())
        known_public_slot = (tag == "div" and self.base == _HOSTINGER_PAGE
                             and "careers-positions-section__position" in cls
                             and a.get("data-qa") in self.public_page_slots
                             and a.get("style") == "display:none;")
        hidden = (tag in HIDDEN or "hidden" in a
                  or (a.get("aria-hidden") or "").lower() == "true"
                  or (not known_public_slot and bool(re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)\b",
                                    a.get("style") or "", re.I)))
                  or bool(self.stack and self.stack[-1][2]))
        node = (tag, cls, hidden)
        p = self.profile
        if tag == "a":
            if self.card is not None:
                self.card["invalid"] = True
            elif not hidden and matches(node, p.anchor):
                u = exact_role_url(a.get("href"), self.base)
                parent_ok = p.parent is None or bool(
                    self.stack and matches(self.stack[-1], p.parent))
                context_ok = all(any(matches(n, s) for n in self.stack)
                                 for s in p.ancestors)
                if u and parent_ok and context_ok:
                    self.card = {"url": u, "depth": len(self.stack),
                                 "title": [], "open": [], "invalid": False,
                                 "title_count": 0, "open_count": 0}
        elif self.card is not None and not hidden:
            if p.title_node and matches(node, p.title_node):
                self.card["title_count"] += 1
            if p.open_node and matches(node, p.open_node):
                self.card["open_count"] += 1
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, text):
        c = self.card
        if not c or not self.stack or self.stack[-1][2]:
            return
        p = self.profile
        path = self.stack[c["depth"]+1:]
        if p.title_node is None or any(matches(n, p.title_node) for n in path):
            c["title"].append(text)
        if p.open_node and any(matches(n, p.open_node) for n in path):
            c["open"].append(text)

    def handle_endtag(self, tag):
        i = next((i for i in range(len(self.stack)-1, -1, -1)
                  if self.stack[i][0] == tag), None)
        if i is None:
            return
        c = self.card
        if c and i <= c["depth"]:
            p = self.profile
            title = re.sub(r"\s+", " ", "".join(c["title"])).strip()
            valid = (tag == "a" and i == c["depth"] and not c["invalid"]
                     and 3 <= len(title) <= 240
                     and (p.title_node is None or c["title_count"] == 1)
                     and (p.open_node is None or (c["open_count"] == 1
                          and fold("".join(c["open"])) == "open position")))
            self.roles[c["url"]].add(title if valid else None)
            self.card = None
        del self.stack[i:]


class _ContainerCards(_Cards):
    """Bind a sibling title and detail link inside one exact observed card.

    Only a single closed, visible heading and a single closed, exact role
    anchor can supply evidence. No title inferred from a URL or CTA.
    """
    def handle_starttag(self, tag, attrs):
        a = {}
        for key, value in attrs:
            a.setdefault(key, value)
        cls = set((a.get("class") or "").split())
        hidden = (tag in HIDDEN or "hidden" in a
                  or (a.get("aria-hidden") or "").lower() == "true"
                  or bool(re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)\b",
                                    a.get("style") or "", re.I))
                  or bool(self.stack and self.stack[-1][2]))
        node = (tag, cls, hidden)
        p = self.profile
        depth = len(self.stack)
        c = self.card
        if not hidden and matches(node, p.card_node):
            if c is not None:
                c["invalid"] = True
            elif all(any(matches(n, a) for n in self.stack) for a in p.ancestors):
                self.card = {"depth": depth, "urls": [], "title": [],
                             "title_depth": None, "anchor_depth": None,
                             "title_closed": 0, "anchor_closed": 0,
                             "redundant_seen": False, "invalid": False}
        elif c is not None and not hidden:
            if matches(node, p.title_node):
                if c["title_depth"] is not None or c["title_closed"]:
                    c["invalid"] = True
                else:
                    c["title_depth"] = depth
            if tag == "a":
                url = exact_role_url(a.get("href"), self.base)
                if p.redundant_anchor and matches(node, p.redundant_anchor):
                    # A single reviewed redundant link may only repeat the exact
                    # primary target. It contributes no additional record.
                    if (not url or c["urls"] != [url] or c["anchor_closed"] != 1
                            or c["redundant_seen"]):
                        c["invalid"] = True
                    c["redundant_seen"] = True
                elif not matches(node, p.anchor) or not url:
                    c["invalid"] = True
                else:
                    c["urls"].append(url)
                    if c["anchor_depth"] is not None or c["anchor_closed"]:
                        c["invalid"] = True
                    else:
                        c["anchor_depth"] = depth
        if tag not in VOID:
            self.stack.append(node)

    def handle_data(self, text):
        c = self.card
        if c and c["title_depth"] is not None and self.stack and not self.stack[-1][2]:
            c["title"].append(text)

    def handle_endtag(self, tag):
        i = next((i for i in range(len(self.stack)-1, -1, -1)
                  if self.stack[i][0] == tag), None)
        if i is None:
            return
        c = self.card
        if c:
            if c["title_depth"] is not None and i <= c["title_depth"]:
                if i == c["title_depth"] and i == len(self.stack)-1:
                    c["title_closed"] += 1
                else:
                    c["invalid"] = True
                c["title_depth"] = None
            if c["anchor_depth"] is not None and i <= c["anchor_depth"]:
                if i == c["anchor_depth"] and i == len(self.stack)-1:
                    c["anchor_closed"] += 1
                else:
                    c["invalid"] = True
                c["anchor_depth"] = None
            if i <= c["depth"]:
                title = re.sub(r"\s+", " ", "".join(c["title"])).strip()
                valid = (i == c["depth"] and i == len(self.stack)-1
                         and not c["invalid"] and len(c["urls"]) == 1
                         and c["title_closed"] == c["anchor_closed"] == 1
                         and 3 <= len(title) <= 240)
                for url in c["urls"]:
                    self.roles[url].add(title if valid else None)
                self.card = None
        del self.stack[i:]


def official_role_cards(task, url, raw, meta, state):
    """Existing interface, now shared across reviewed employer and board profiles."""
    p = PROFILES.get(url)
    if (not p or task.get("kind") != "html" or task.get("base_url") != url
            or task.get("source_ids") != [p.source_id] or task.get("params")
            or meta.get("status") != 200
            or "text/html" not in str(meta.get("content_type", "")).lower()
            or state.get("page") != 1 or state.get("cursor") is not None):
        return []
    text = raw.decode("utf-8", "replace")
    if url == _HOSTINGER_PAGE:
        pages = _HostingerPages()
        pages.feed(text)
        pages.close()
        parser = _Cards(url, p, pages.masked_slots())
    else:
        parser = (_ContainerCards if p.card_node else _Cards)(url, p)
    parser.feed(text)
    parser.close()
    if parser.card:
        unfinished = parser.card["urls"] if p.card_node else [parser.card["url"]]
        for u in unfinished:
            parser.roles[u].add(None)
    # A board name is not the employer. Ambiguous duplicates stay unproven.
    return [{"title": next(iter(titles)), "url": u, "company": p.company}
            for u, titles in parser.roles.items()
            if len(titles) == 1 and None not in titles]


# These employers publish roles inline without separate detail links. They
# supply bounded listing evidence, never a synthetic application or role URL.
MALLARD_CAREERS = "https://mallardandclaret.com/careers/"


@dataclass(frozen=True)
class _InlineProfile:
    source: str
    company: str
    section: tuple
    listing: tuple
    card: tuple
    section_id: str | None = None
    count: tuple | None = None
    count_pattern: str | None = None
    marker: tuple | None = None
    title_parent: tuple | None = None


_INLINE = {
    MALLARD_CAREERS: _InlineProfile(
        "company-mallard-claret", "Mallard & Claret", sel("section","open-positions"),
        sel("ul","open-positions__list"), sel("li","open-positions__list__item"),
        section_id="open-positions", count=sel("span","open-positions__count"),
        count_pattern=r"\(([0-9]{1,3})\)"),
    "https://wpbay.com/careers/": _InlineProfile(
        "company-wpbay", "WPBay", sel("section","wpbay-careers"), sel("div","wpbay-grid"),
        sel("article","wpbay-role"), count=sel("span","wpbay-count"),
        count_pattern=r"([0-9]{1,3}) positions"),
    "https://walterions.io/career/": _InlineProfile(
        "company-walterions", "Walterions", sel("div","elementor-element"),
        sel("div","elementor-loop-container elementor-grid"),
        sel("div","e-loop-item jobs type-jobs status-publish"), section_id="positions",
        title_parent=sel("div","elementor-widget-theme-post-title")),
    "https://www.storeapps.org/careers/": _InlineProfile(
        "company-storeapps", "StoreApps", sel("section", "wide"),
        sel("div", "row"), sel("div", "column one-half"),
        title_parent=sel("aside")),
    "https://buddydevelopers.com/career/": _InlineProfile(
        "company-buddydevelopers", "BuddyDevelopers", sel("section", "section bg-white"),
        sel("div", "grid grid-cols-1 md:grid-cols-2 gap-6 mb-14 max-w-4xl mx-auto"),
        sel("div", "card p-8 flex flex-col")),
    "https://theme.co/careers": _InlineProfile(
        "company-themeco", "Themeco", sel("section", "tco-careers-section"),
        sel("ul", "tco-careers-available-positions"), sel("li"),
        title_parent=sel("header", "tco-flex")),
    "https://superbthemes.com/careers/": _InlineProfile(
        "company-superbthemes", "SuperbThemes", sel("div","superbthemes-careers-page-inner"),
        sel("div","superbthemes-job-wrapper"), sel("div","superbthemes-job"),
        marker=sel("h3"), title_parent=sel("div","superbthemes-job-description")),
}


class _InlinePositions(HTMLParser):
    def __init__(self, profile):
        super().__init__(convert_charrefs=True)
        self.profile = profile
        self.stack = []
        self.counts = []
        self.titles = []
        self.listings = 0
        self.card_count = 0

    def handle_starttag(self, tag, attrs):
        a = {}
        for k, v in attrs:
            a.setdefault(k, v)
        node = (tag, set((a.get("class") or "").split()))
        hidden = (tag in HIDDEN or "hidden" in a
                  or (a.get("aria-hidden") or "").casefold() == "true"
                  or bool(re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)\b",
                                    a.get("style") or "", re.I))
                  or bool(self.stack and self.stack[-1][1]))
        p = self.profile
        context = {n[2] for n in self.stack}
        parent = self.stack[-1] if self.stack else None
        kind = None
        if not hidden:
            if matches(node,p.section) and (not p.section_id or a.get("id")==p.section_id):
                kind = "section"
            elif "section" in context and parent:
                if matches(node,p.listing) and (not p.marker or parent[2]=="section" and parent[3]==["open positions"]):
                    kind = "list"
                    self.listings += 1
                elif parent[2]=="list" and matches(node,p.card):
                    kind = "card"
                    self.card_count += 1
                elif tag=="h3" and "card" in context:
                    card_index = next(i for i in range(len(self.stack)-1,-1,-1)
                                      if self.stack[i][2]=="card")
                    if (not p.title_parent and parent[2]=="card"
                            or p.title_parent and any(matches(n[0],p.title_parent)
                                                     for n in self.stack[card_index+1:])):
                        kind = "title"
                elif p.count and matches(node,p.count) and "card" not in context:
                    kind = "size"
                elif p.marker and parent[2]=="section" and matches(node,p.marker):
                    kind = "marker"
        if tag not in VOID:
            self.stack.append((node,hidden,kind,[]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.stack and not self.stack[-1][1]:
            for _, _, kind, pieces in self.stack:
                if kind in {"title","size","marker"}:
                    pieces.append(data)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            node, _, kind, pieces = self.stack[i]
            if node[0]==tag:
                value = re.sub(r"\s+"," ","".join(pieces)).strip()
                if kind=="title":
                    for _,_,role,titles in reversed(self.stack[:i]):
                        if role=="card":
                            titles.append(value)
                            break
                elif kind=="card":
                    self.titles.append(value if len(pieces)==1 else "")
                elif kind=="size":
                    self.counts.append(value)
                elif kind=="marker":
                    self.stack[i-1][3].append(fold(value))
                del self.stack[i:]
                return


def official_inline_card_records(task, url, raw, meta, state):
    profile = _INLINE.get(url)
    if (profile is None or task.get("base_url") != url
            or task.get("kind") != "html" or task.get("source_ids") != [profile.source]
            or task.get("params") or state.get("page") != 1 or state.get("cursor") is not None
            or meta.get("status") != 200
            or "text/html" not in str(meta.get("content_type","")).lower()):
        return []
    parser = _InlinePositions(profile)
    parser.feed(raw.decode("utf-8","replace"))
    count = parser.card_count
    if profile.count_pattern:
        size = re.fullmatch(profile.count_pattern,parser.counts[0]) if len(parser.counts)==1 else None
        if size is None or int(size[1]) != count:
            return []
    if (parser.listings != 1 or not 0 < count <= 100
            or len(parser.titles) != count or len({fold(t) for t in parser.titles}) != count
            or any(not 3 <= len(t) <= 180 for t in parser.titles)):
        return []
    return [{"title":t,"company":profile.company} for t in parser.titles]
