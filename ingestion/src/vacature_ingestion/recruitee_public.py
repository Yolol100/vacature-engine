"""Read-only discovery for exact reviewed, employer-owned Recruitee XML feeds."""

from datetime import datetime
from decimal import Decimal
import re
from xml.etree import ElementTree as ET

from .normalize import LISTING_INPUT_CHARS

SOURCE = "company-allyourbi"
CAREERS = "https://allyourbi.recruitee.com/jobs"
FEED = "https://allyourbi.recruitee.com/api/feeds/offers.xml"
SHOPWARE_SOURCE = "company-shopware"
SHOPWARE_CAREERS = "https://careers.shopware.com/en/"
SHOPWARE_FEED = "https://shopwareag.recruitee.com/api/feeds/offers.xml"
SHOPWARE_JOB = re.compile(r"https://shopwareag\.recruitee\.com/o/[a-z0-9][a-z0-9-]{0,179}\Z")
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
    shopware = task.get("source_ids") == [SHOPWARE_SOURCE]
    endpoint, job_pattern, employer = (
        (SHOPWARE_FEED, SHOPWARE_JOB, "shopware AG") if shopware
        else (FEED, JOB_URL, "All Your BI"))
    ids = task.get("source_ids")
    dynamic = isinstance(ids, list) and len(ids) == 2 and "recruitee" in ids
    if dynamic:
        hint = task.get("registered_employer_hint")
        match = re.fullmatch(
            r"https://([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)\.recruitee\.com/api/feeds/offers\.xml",
            task.get("base_url", ""))
        if (not match or match.group(1) in {"www", "api", "docs", "support", "jobs", "careers", "login"}
                or not isinstance(hint, dict)
                or not isinstance(hint.get("source_id"), str)
                or not re.fullmatch(r"data-tenant-[a-f0-9]{24}", hint["source_id"])
                or set(ids) != {"recruitee", hint["source_id"]}
                or not isinstance(hint.get("name"), str) or not hint["name"].strip()
                or task.get("scope") != "tenant_listing"):
            raise ValueError("recruitee_scope_mismatch")
        endpoint = match.group(0)
        job_pattern = re.compile(r"https://" + re.escape(match.group(1)) +
                                 r"\.recruitee\.com/o/[a-z0-9][a-z0-9-]{0,179}\Z")
        employer = hint["name"][:180]
    elif ids not in ([SOURCE], [SHOPWARE_SOURCE]):
        raise ValueError("recruitee_scope_mismatch")
    if (task.get("base_url") != endpoint or url != endpoint
            or state.get("page") != 1 or state.get("cursor") is not None):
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
                or not job_pattern.fullmatch(href) or uid in ids or href in links
                or (shopware and (field("company_name") != employer
                                  or field("slug") != href.rsplit("/", 1)[-1]))
                or (dynamic and field("slug") and field("slug") != href.rsplit("/", 1)[-1])):

            raise ValueError("recruitee_job_identity")
        ids.add(uid)
        links.add(href)
        if INBOX.match(title) or (shopware and href.endswith("/initiativ-mwd")):
            continue
        geo = field("country_code")
        remote, hybrid, onsite = (field(k) for k in ("remote", "hybrid", "on_site"))
        location = "Remote Netherlands" if geo == "NL" and (remote, hybrid, onsite) == ("true", "false", "false") else (
            "Hybrid Netherlands" if geo == "NL" and hybrid == "true" else
            "On-site Netherlands" if geo == "NL" and onsite == "true" else geo if re.fullmatch(r"[A-Z]{2}", geo) else ""
        )
        description, requirements = field("description"), field("requirements")
        text = description + ("\n\n" + requirements if requirements else "")
        records.append({
            "id": uid, "title": title, "url": href,
            "company": (field("company_name")[:180] or employer) if dynamic else employer,
            "datePosted": date_hint(field("published_at")), "location": location,
            "salary": _salary(offer), "published_at": field("published_at"),
            "updated_at": field("updated_at"), "remote": remote, "country": geo,
            "description": text[:LISTING_INPUT_CHARS],
            "_description_truncated": len(text) > LISTING_INPUT_CHARS,
        })
    return records
