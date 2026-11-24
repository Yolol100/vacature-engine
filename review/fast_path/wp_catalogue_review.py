"""Review gate for three explicitly known WordPress public job collections."""
from urllib.parse import urlencode, urlsplit

_BASE = {
    "company-elementor": ("elementor.careers", "internal-jobs"),
    "company-fun-studio": ("thisisfun.studio", "job-offers"),
    "sama-talent-careers": ("samatalent.com", "job_listing"),
}
_PARAMS = {"per_page": 100, "page": 1, "status": "publish", "_fields": "id,title,link,date"}


def endpoint(source_id):
    host, post_type = _BASE[source_id]
    return f"https://{host}/wp-json/wp/v2/{post_type}?" + urlencode(_PARAMS)


def assess_first_page(source_id, rows, total_header, pages_header):
    """Validate only first-page evidence; never infer a source is empty on error."""
    host, _ = _BASE[source_id]
    if (not isinstance(rows, list) or len(rows) > 100
            or not isinstance(total_header, str) or not total_header.isascii() or not total_header.isdecimal()
            or not isinstance(pages_header, str) or not pages_header.isascii() or not pages_header.isdecimal()
            or len(total_header) > 12 or len(pages_header) > 12):
        raise ValueError("Missing or malformed WordPress pagination evidence")
    total, pages = int(total_header), int(pages_header)
    if pages != (total + 99) // 100 or len(rows) != min(total, 100):
        raise ValueError("WordPress page count does not agree with inventory headers")
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] < 1 or row["id"] in ids:
            raise ValueError("Missing or duplicate WordPress post IDs")
        title = row.get("title")
        if not isinstance(title, dict) or not isinstance(title.get("rendered"), str) or not title["rendered"].strip():
            raise ValueError("Unknown WordPress title")
        link = row.get("link")
        if not isinstance(link, str):
            raise ValueError("Missing WordPress permalink")
        parts = urlsplit(link)
        if parts.scheme != "https" or parts.netloc not in (host, "www." + host) or parts.path in ("", "/"):
            raise ValueError("WordPress permalink is not on the expected site")
        ids.add(row["id"])
    return {"observed_count": len(ids), "reported_total": total,
            "scope": "verified_listing" if pages <= 1 else "partial",
            "original_employer_publication_verified": False}
