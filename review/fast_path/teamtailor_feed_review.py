"""Review parser for two explicitly identified Teamtailor employer feeds.

No networking, scheduling, closure inference or authorization changes.
A list is a discovery input, not proof of role freshness or eligibility.
"""
from urllib.parse import urlencode, urlsplit
import re
from xml.etree import ElementTree

_ROUTES = {"company-team-blue": "careers.team.blue", "company-vaimo": "careers.vaimo.com"}
_LIMIT = 4_000_000
_JOB_PATH = re.compile(r"/jobs/[1-9][0-9]*(?:-[a-z0-9-]+)?/?$", re.I)


def endpoint(source_id, *, offset=0):
    if source_id not in _ROUTES or type(offset) is not int or offset not in (0, 100):
        raise ValueError("Only approved employer routes and bounded offsets are allowed")
    return f"https://{_ROUTES[source_id]}/jobs.rss?" + urlencode(
        {"per_page": 100, "offset": offset}
    )


def parse_page(source_id, body):
    if source_id not in _ROUTES:
        raise ValueError("Unapproved Teamtailor employer")
    if (not isinstance(body, bytes) or len(body) > _LIMIT or
            re.search(br"<!DOCTYPE|<!ENTITY", body, re.I)):
        raise ValueError("Unexpected RSS body")
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise ValueError("Invalid RSS XML") from exc
    channels = root.findall("channel")
    if root.tag != "rss" or len(channels) != 1 or not channels[0].findtext("title"):
        raise ValueError("Invalid RSS channel")
    items = channels[0].findall("item")
    if len(items) > 100:
        raise ValueError("RSS page exceeds documented request size")
    seen = set()
    records = []
    for item in items:
        key = (item.findtext("guid") or "").strip()
        title = (item.findtext("title") or "").strip()
        value = (item.findtext("link") or "").strip()
        if not key or len(key) > 512 or not title or key in seen:
            raise ValueError("Missing or duplicate RSS job identity")
        seen.add(key)
        u = urlsplit(value)
        same_host_role = (u.scheme == "https" and u.netloc == _ROUTES[source_id]
                          and _JOB_PATH.fullmatch(u.path))
        records.append({
            "guid": key, "title": title,
            "canonical_url": (f"https://{u.netloc}{u.path.rstrip('/')}"
                              if same_host_role else None),
            "provider_pub_date": item.findtext("pubDate"),
            "original_published_at": None,
        })
    return records
