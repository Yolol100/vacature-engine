"""Read-only discovery for one reviewed, employer-owned Recruitee XML feed."""

from datetime import datetime
from decimal import Decimal
import re
from xml.etree import ElementTree as ET

SOURCE = "company-allyourbi"
CAREERS = "https://allyourbi.recruitee.com/jobs"
FEED = "https://allyourbi.recruitee.com/api/feeds/offers.xml"
KIND = "recruitee_official_xml"
MAX_BYTES = 256_000
JOB_URL = re.compile(r"https://allyourbi\.recruitee\.com/o/[a-z0-9][a-z0-9-]{0,179}\Z")
DESIGN = re.compile(r"\b(?:ux\s*[/&-]?\s*ui|ui\s*[/&-]?\s*ux|user experience|product)\s+designer\b", re.I)
INBOX = re.compile(r"^(?:open (?:application|sollicitatie)|general application|initiativbewerbung)\b", re.I)


def date_hint(value):
    """Use a plausible explicit ISO timestamp only as a provider hint."""
    if not isinstance(value, str) or len(value) > 48:
        return ""
    stamp = value.strip().removesuffix(" UTC")
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return parsed.date().isoformat() if 2000 <= parsed.year < 2100 else ""


def _salary(offer):
    node = offer.find("salary")
    if node is None:
        return ""
    bounds = [(node.findtext(key) or "").strip() for key in ("min", "max")]
    period = (node.findtext("period") or "").strip().casefold()
    currency = (node.findtext("currency") or "").strip()
    if currency != "EUR" or period not in {"year", "yearly", "annual", "annually", "month", "monthly"}:
        return ""
    if not all(re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", value) for value in bounds):
        return ""
    low, high = map(Decimal, bounds)
    if not 0 < low <= high:
        return ""
    return f"EUR {low}–{high}/{'month' if period.startswith('month') else 'year'} (provider range)"


def parse_public_feed(task, url, raw, meta, state):
    if (task.get("source_ids") != [SOURCE] or task.get("base_url") != FEED
            or url != FEED or state.get("page") != 1 or state.get("cursor") is not None):
        raise ValueError("recruitee_scope_mismatch")
    media = (meta.get("content_type") or "").split(";", 1)[0].strip().lower()
    if meta.get("status") != 200 or media not in {"text/xml", "application/xml"} or len(raw) > MAX_BYTES:
        raise ValueError("recruitee_response_shape")
    decoded = raw.decode("utf-8-sig")
    if not decoded or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", decoded, re.I):
        raise ValueError("recruitee_unsafe_xml")
    root = ET.fromstring(decoded)
    if root.tag != "offers" or len(root) > 200 or any(x.tag != "offer" for x in root):
        raise ValueError("recruitee_xml_shape")
    records, ids, links = [], set(), set()
    for offer in root:
        def field(key):
            hits = offer.findall(key)
            if len(hits) > 1:
                raise ValueError("recruitee_conflicting_fields")
            return (hits[0].text or "").strip() if hits else ""

        uid, title, href = field("id"), field("title"), field("careers_url")
        if (not re.fullmatch(r"[1-9][0-9]{0,15}", uid) or not title or len(title) > 240
                or not JOB_URL.fullmatch(href) or uid in ids or href in links):
            raise ValueError("recruitee_job_identity")
        ids.add(uid)
        links.add(href)
        if INBOX.match(title):
            continue
        geo = field("country_code")
        remote, hybrid, onsite = (field(k) for k in ("remote", "hybrid", "on_site"))
        location = "Remote Netherlands" if geo == "NL" and (remote, hybrid, onsite) == ("true", "false", "false") else (
            "Hybrid Netherlands" if geo == "NL" and hybrid == "true" else
            "On-site Netherlands" if geo == "NL" and onsite == "true" else geo if re.fullmatch(r"[A-Z]{2}", geo) else ""
        )
        records.append({
            "id": uid, "title": title, "url": href, "company": "All Your BI",
            "datePosted": date_hint(field("published_at")), "location": location, "salary": _salary(offer),
            "description": field("description")[:12000],
        })
    return records
