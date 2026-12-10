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


SLUG = r"[a-z0-9][a-z0-9-]{0,239}"
CAREER = r"/careers/" + SLUG + r"/?"
JOB = r"/job/" + SLUG + r"/?"
PROFILES = {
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
    """Only the reviewed same-origin role path, no query, fragment or redirect."""
    profile = PROFILES.get(base)
    if not profile or not isinstance(href, str):
        return None
    origin = "https://" + urlsplit(base).netloc
    path = href[len(origin):] if href.startswith(origin + "/") else href
    if not re.fullmatch(profile.path, path):
        return None
    return origin + path.rstrip("/") + ("/" if profile.trailing_slash else "")


def matches(node, selector):
    return node[0] == selector[0] and selector[1] <= node[1]


class _Cards(HTMLParser):
    def __init__(self, base, profile):
        super().__init__(convert_charrefs=True)
        self.base, self.profile = base, profile
        self.stack = []
        self.card = None
        self.roles = defaultdict(set)

    def handle_starttag(self, tag, attrs):
        # HTML uses the first occurrence of a duplicate attribute.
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


def official_role_cards(task, url, raw, meta, state):
    """Existing interface, now shared across reviewed employer and board profiles."""
    p = PROFILES.get(url)
    if (not p or task.get("kind") != "html" or task.get("base_url") != url
            or task.get("source_ids") != [p.source_id] or task.get("params")
            or meta.get("status") != 200
            or "text/html" not in str(meta.get("content_type", "")).lower()
            or state.get("page") != 1 or state.get("cursor") is not None):
        return []
    parser = _Cards(url, p)
    parser.feed(raw.decode("utf-8", "replace"))
    parser.close()
    if parser.card:
        parser.roles[parser.card["url"]].add(None)
    # A board name is not the employer. Ambiguous duplicates stay unproven.
    return [{"title": next(iter(titles)), "url": u, "company": p.company}
            for u, titles in parser.roles.items()
            if len(titles) == 1 and None not in titles]
