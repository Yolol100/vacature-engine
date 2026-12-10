"""Exact NoDesk listing-card dates; discovery hints only, never freshness proof."""
from collections import defaultdict
from datetime import datetime
from html.parser import HTMLParser
import re

LISTING = "https://nodesk.co/remote-jobs/wordpress/"
_ROLE_PATH = re.compile(r"(?:https://nodesk\.co)?(/remote-jobs/[a-z0-9][a-z0-9-]{0,199})/?\Z")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-][0-9]{2}:[0-9]{2})?\Z")
_VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())


def nodesk_role_key(url):
    m = _ROLE_PATH.fullmatch(url or "")
    return "https://nodesk.co" + m.group(1) + "/" if m else None


class _Cards(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.card = None
        self.dates = defaultdict(set)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = set((a.get("class") or "").split())
        if (self.card is None and tag == "li" and self.stack
                and self.stack[-1][0] == "ul"
                and {"list", "mv0", "pl0"} <= self.stack[-1][1]
                and {"dt-s", "dt-ns", "pa3", "w-100"} <= cls
                and ("bg-white" in cls or {"bg-indigo-050", "b--indigo-100"} <= cls)):
            self.card = {"depth": len(self.stack), "urls": [], "dates": []}
        c = self.card
        if c and not any(t == "li" for t, _ in self.stack[c["depth"]+1:]):
            if tag == "a" and self.stack and self.stack[-1][0] == "h2":
                c["urls"].append(nodesk_role_key(a.get("href")))
            elif tag == "time":
                v = a.get("datetime") or ""
                try:
                    c["dates"].append(v if _DATE.fullmatch(v) and datetime.fromisoformat(v) else None)
                except ValueError:
                    c["dates"].append(None)
        if tag not in _VOID:
            self.stack.append((tag, cls))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        i = next((i for i in range(len(self.stack)-1, -1, -1)
                  if self.stack[i][0] == tag), None)
        if i is None:
            return
        c = self.card
        if c and i <= c["depth"]:
            # Fail closed on ambiguous/malformed cards; never borrow a date
            # from an adjacent listing, nested list, heading or global banner.
            date = (c["dates"][0] if tag == "li" and i == c["depth"]
                    and len(c["urls"]) == 1 and len(c["dates"]) == 1 else None)
            for url in c["urls"]:
                if url:
                    self.dates[url].add(date)
            self.card = None
        del self.stack[i:]


def nodesk_card_dates(task, url, raw):
    if (task.get("kind") != "html" or "nodesk-wordpress" not in task.get("source_ids", ())
            or task.get("base_url") != LISTING or url != LISTING):
        return {}
    parser = _Cards()
    parser.feed(raw.decode("utf-8", "replace"))
    parser.close()
    # Incomplete and contradictory markup cannot add a date hint.
    if parser.card:
        for u in parser.card["urls"]:
            if u:
                parser.dates[u].add(None)
    return {u: next(iter(ds)) for u, ds in parser.dates.items()
            if len(ds) == 1 and None not in ds}
