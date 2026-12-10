"""Source-bound official career cards, separate from WordPress-fit filtering."""
from collections import defaultdict
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from .career_state import VOID, HIDDEN, fold

BINDINGS = {
    "https://inside.wpriders.com/careers/": ("company-wpriders", "WPRiders"),
    "https://pressable.com/careers/": ("company-pressable", "Pressable"),
}
ROLE_PATH = re.compile(r"/careers/[a-z0-9][a-z0-9-]{0,199}/?\Z")


def exact_role_url(href, base):
    """Only same-origin, exact role paths; no query, fragment or redirect."""
    if not isinstance(href, str):
        return None
    origin = "https://" + urlsplit(base).netloc
    path = href[len(origin):] if href.startswith(origin + "/") else href
    if not ROLE_PATH.fullmatch(path):
        return None
    return origin + path.rstrip("/") + "/"


class _Cards(HTMLParser):
    def __init__(self, base, sid):
        super().__init__(convert_charrefs=True)
        self.base, self.sid = base, sid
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
        if tag == "a":
            if self.card is not None:
                self.card["invalid"] = True
            elif not hidden:
                u = exact_role_url(a.get("href"), self.base)
                ancestors = set().union(*(x[1] for x in self.stack))
                wpr = (self.sid == "company-wpriders"
                       and "careercardbig-con-title" in cls
                       and {"careers-main-items", "careercardbig"} <= ancestors)
                press = (self.sid == "company-pressable" and "job-listing" in cls
                         and "job-listings-container" in ancestors)
                if u and (wpr or press):
                    self.card = {"url": u, "depth": len(self.stack),
                                 "title": [], "open": [], "invalid": False,
                                 "press": press}
        if tag not in VOID:
            self.stack.append((tag, cls, hidden))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, text):
        c = self.card
        if not c or not self.stack or self.stack[-1][2]:
            return
        if not c["press"]:
            c["title"].append(text)
        else:
            path = self.stack[c["depth"]+1:]
            if any(t == "h2" and "job-title" in cls for t, cls, _ in path):
                c["title"].append(text)
            if any(t == "span" and {"tag", "status-open"} <= cls for t, cls, _ in path):
                c["open"].append(text)

    def handle_endtag(self, tag):
        i = next((i for i in range(len(self.stack)-1, -1, -1)
                  if self.stack[i][0] == tag), None)
        if i is None:
            return
        c = self.card
        if c and i <= c["depth"]:
            title = re.sub(r"\s+", " ", "".join(c["title"])).strip()
            valid = (tag == "a" and i == c["depth"] and not c["invalid"]
                     and 3 <= len(title) <= 240
                     and (not c["press"] or fold("".join(c["open"])) == "open position"))
            self.roles[c["url"]].add(title if valid else None)
            self.card = None
        del self.stack[i:]


def official_role_cards(task, url, raw, meta, state):
    spec = BINDINGS.get(url)
    if (not spec or task.get("kind") != "html" or task.get("base_url") != url
            or task.get("source_ids") != [spec[0]] or task.get("params")
            or meta.get("status") != 200
            or "text/html" not in str(meta.get("content_type", "")).lower()
            or state.get("page") != 1 or state.get("cursor") is not None):
        return []
    parser = _Cards(url, spec[0])
    parser.feed(raw.decode("utf-8", "replace"))
    parser.close()
    if parser.card:
        parser.roles[parser.card["url"]].add(None)
    # An ambiguous duplicate or incomplete card is not positive evidence.
    return [{"title": next(iter(titles)), "url": u, "company": spec[1]}
            for u, titles in parser.roles.items()
            if len(titles) == 1 and None not in titles]
