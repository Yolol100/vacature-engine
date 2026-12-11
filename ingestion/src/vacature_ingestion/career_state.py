"""Conservative observations on exact employer careers pages.

A no-hiring declaration is not proof of an exhaustive vacancy listing, nor
authority to exclude an employer. Do not use cached declarations in new runs.
"""
import re
from html.parser import HTMLParser

HYGRAPH_CAREERS = "https://hygraph.recruitee.com/"
HYGRAPH_JOBS_SECTION = "section-jobs-c88dea0d"
HYGRAPH_EMPTY_CLASS = "sc-745l0q-0"

DECLARATIONS = {
    HYGRAPH_CAREERS: (
        "company-hygraph", "job openings", "currently we don't have any open positions."),
    "https://poststatus.com/jobs/": (
        "post-status-jobs", "open wordpress vacancies", "there are currently no vacancies."),
    "https://www.wpzoom.com/careers/": (
        "company-wpzoom", "current openings", "no available positions at the moment."),
    "https://codeable.applytojob.com/": (
        "company-codeable", "there are no open positions at this time.", None),
    "https://evoex.eu/en/careers/": (
        "company-evoex", "we are not accepting new applications right now",
        "our team is currently complete. when a new position opens, we will post it on this page."),
    "https://finsweet.com/jobs/home": (
        "company-finsweet", "open positions at finsweet",
        "there are no open positions right now! check back soon"),
    "https://litzdigital.com/about/careers/": (
        "litz-digital-careers", "current openings",
        "there are no open positions at this time."),
    "https://10clouds.com/careers/": (
        "company-10clouds", "current opportunities",
        "no open positions at the moment. check back soon!"),
    "https://bejamas.com/careers": (
        "company-bejamas", "open positions.(0)",
        "we don't have an open role today. check back soon"),
    "https://www.elegantthemes.com/careers/": (
        "company-elegant-themes", "no open positions",
        "we don't have any open positions at this time"),
    "https://webdevstudios.com/careers/": (
        "company-webdevstudios", "no opportunities yet", None),
    "https://melapress.com/careers/": (
        "company-melapress", "current vacancies",
        "we currently have no open vacancies."),
    "https://www.wpbeaverbuilder.com/jobs/": (
        "company-beaver-builder", "no open positions at this time.", None),
    "https://instawp.com/careers/": (
        "company-instawp", "we're not actively hiring at the moment.",
        "no open roles right now"),
    "https://strategy11.com/careers/": (
        "company-strategy11", "let's work together!",
        "we don't have any open positions right now, but check back later."),
    "https://upstatement.com/jobs": (
        "company-upstatement", "jobs",
        "we don't have any open positions right now, but check back soon."),
    "https://www.gravityforms.com/careers/": (
        "company-gravityforms", "not currently hiring.but you can submit for common roles to get on a list.",
        "not currently hiring."),
}
VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
HEADINGS = frozenset("h1 h2 h3 h4 h5 h6".split())
HIDDEN = frozenset("head script style noscript template".split())

def fold(text):
    return re.sub(r"\s+", " ", text).strip().casefold().replace("’", "'")

class StaticHeadingReader(HTMLParser):
    def __init__(self, *, read_hygraph=False):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.headings = []
        self.text = []
        self.melapress_markers = []
        self.read_hygraph = read_hygraph
        self.hygraph_markers = []
        self.hygraph_active_link = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        hidden = (tag in HIDDEN or "hidden" in a or
                  str(a.get("aria-hidden") or "").lower() == "true" or
                  bool(re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)\b",
                                 str(a.get("style") or ""), re.I)))
        hidden = hidden or bool(self.stack and self.stack[-1][1])
        classes = set((a.get("class") or "").split())
        melapress_marker = (tag == "p" and "mls-current-vacancies-not-found" in classes
                            and any(t == "section" and "wp-block-mls-block-current-vacancies" in cls
                                    for t, _, _, cls, _, _ in self.stack))
        hygraph_section = (self.read_hygraph and tag == "div"
                           and a.get("data-scroll-point") == HYGRAPH_JOBS_SECTION)
        hygraph_in_section = self.read_hygraph and any(n[4] for n in self.stack)
        hygraph_marker = (hygraph_in_section and tag == "div"
                          and HYGRAPH_EMPTY_CLASS in classes)
        if (hygraph_in_section and not hidden and tag == "a" and
                re.match(r"(?:(?:https:)?//hygraph\.recruitee\.com)?/(?:l/[a-z-]+/)?o/[^/?#]+",
                         a.get("href") or "", re.I)):
            self.hygraph_active_link = True
        if tag not in VOID:
            capture = tag in HEADINGS or melapress_marker or hygraph_marker
            self.stack.append((tag, hidden, [] if capture and not hidden else None,
                               classes, hygraph_section, hygraph_marker))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, text):
        if self.stack and self.stack[-1][1]:
            return
        self.text.append(text.strip())
        for _, _, pieces, _, _, _ in self.stack:
            if pieces is not None:
                pieces.append(text)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                for j, (t, _, pieces, _, _, hygraph_marker) in enumerate(self.stack[i:], i):
                    if pieces is not None:
                        if t in HEADINGS:
                            self.headings.append(fold("".join(pieces)))
                        elif t == "p" and tag == "p":
                            self.melapress_markers.append(fold("".join(pieces)))
                        elif j == i and hygraph_marker:
                            self.hygraph_markers.append(fold("".join(pieces)))
                del self.stack[i:]
                return

def official_no_hiring_statement(task, url, raw, meta, state, records, next_links):
    spec = DECLARATIONS.get(url)
    if (spec is None or task.get("base_url") != url or task.get("kind") != "html"
            or task.get("source_ids") != [spec[0]] or task.get("params")
            or meta.get("status") != 200
            or "text/html" not in str(meta.get("content_type", "")).lower()
            or state.get("page") != 1 or state.get("cursor") is not None
            or records or next_links):
        return None
    reader = StaticHeadingReader(read_hygraph=url == HYGRAPH_CAREERS)
    reader.feed(raw.decode("utf-8", "replace"))
    sid, heading, supporting = spec
    normalized = [h.replace(". ", ".") for h in reader.headings]
    if heading.replace(". ", ".") not in normalized:
        return None
    if supporting and fold(supporting) not in fold(" ".join(reader.text)):
        return None
    if sid == "company-melapress" and reader.melapress_markers != [fold(supporting)]:
        return None
    if url == HYGRAPH_CAREERS and (
            reader.hygraph_active_link or reader.hygraph_markers != [fold(supporting)]):
        return None
    # Deliberately never promote the generic HTML route to a complete listing.
    return {"source_id":sid, "kind":"official_no_active_hiring_statement",
            "marker":heading, "scope":"static_careers_page_only",
            "proves_complete_listing":False, "employer_exclusion":False}
