from __future__ import annotations

import html
import re
from hashlib import sha256
from typing import Any, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_QUERY_KEYS = {"fbclid", "gclid", "msclkid"}
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_text(value: Any, *, max_chars: int = 2_000_000) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    value = value.replace("\x00", " ")[:max_chars]
    text = " ".join(value.strip().split())
    return text or None


def html_to_text(value: Any, *, max_chars: int = 2_000_000) -> str | None:
    if not isinstance(value, str):
        return clean_text(value, max_chars=max_chars)
    text = _TAG_RE.sub(" ", value[:max_chars])
    return clean_text(html.unescape(text), max_chars=max_chars)


def normalize_canonical_url(value: Any) -> str | None:
    """Match vacature-engine 5.4.0 URL identity normalization."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    if scheme not in {"http", "https"} or not host:
        return None
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    netloc = host if port is None or default_port else f"{host}:{port}"
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    query_items: list[tuple[str, str]] = []
    for key, val in parse_qsl(parts.query, keep_blank_values=True):
        folded = key.casefold()
        if folded.startswith("utm_") or folded in _TRACKING_QUERY_KEYS:
            continue
        query_items.append((key, val))
    query_items.sort()
    return urlunsplit((scheme, netloc, path, urlencode(query_items, doseq=True), ""))


def strong_identity_keys(row: Mapping[str, Any]) -> tuple[str, ...]:
    keys: list[str] = []
    url = normalize_canonical_url(row.get("canonical_url") or row.get("url"))
    if url:
        keys.append(f"url:{url}")
    source_id = clean_text(row.get("source_id"))
    source_job_id = clean_text(row.get("source_job_id"))
    if source_id and source_job_id:
        keys.append(f"source:{source_id.casefold()}:{source_job_id.casefold()}")
    return tuple(keys)


def weak_fingerprint(row: Mapping[str, Any]) -> str | None:
    employer = clean_text(row.get("employer"))
    title = clean_text(row.get("title"))
    location = clean_text(row.get("location")) or ""
    if not employer or not title:
        return None
    raw = "\x1f".join((employer.casefold(), title.casefold(), location.casefold())).encode("utf-8")
    return "fingerprint:" + sha256(raw).hexdigest()


# Private listing handoff: retain useful text, not executable markup.
# Limits are explicit so a clipped provider response cannot masquerade as full text.
LISTING_TEXT_BYTES = 48_000
LISTING_INPUT_CHARS = 192_000


def listing_text(value: Any) -> tuple[str, bool]:
    """Readable, bounded, untrusted listing text; no network or rendering.

    Provider descriptions may be HTML, entity-encoded HTML, plain text or
    WP REST rendered objects. Preserve paragraph/list boundaries and ignore
    explicitly hidden/script content. A text result is not proof of completeness.
    """
    from html.parser import HTMLParser

    if isinstance(value, dict):
        value = value.get("rendered")
    if not isinstance(value, str):
        return "", False
    clipped = len(value) > LISTING_INPUT_CHARS
    value = value[:LISTING_INPUT_CHARS].replace("\x00", " ")
    # Greenhouse and RSS can encode HTML tags as entities.
    for _ in range(2):
        if re.search(r"&(?:amp;)?lt;/?[a-zA-Z]", value):
            value = html.unescape(value)
        else:
            break

    class VisibleText(HTMLParser):
        blocks = frozenset({"p", "div", "section", "article", "li", "ul", "ol",
                            "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6",
                            "tr", "td", "blockquote", "pre", "header", "footer"})
        voids = frozenset({"area", "base", "br", "col", "embed", "hr", "img",
                           "input", "link", "meta", "param", "source", "track", "wbr"})

        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts = []
            self.stack = []
            self.hidden = 0

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            style = re.sub(r"\s+", "", str(attrs.get("style") or "").casefold())
            hidden = (tag in {"script", "style", "template", "noscript", "head", "svg"}
                      or "hidden" in attrs
                      or str(attrs.get("aria-hidden") or "").casefold() == "true"
                      or "display:none" in style or "visibility:hidden" in style)
            if not self.hidden and not hidden and tag in self.blocks:
                self.parts.append("\n")
            if tag not in self.voids:
                self.stack.append((tag, hidden))
                self.hidden += int(hidden)

        def handle_endtag(self, tag):
            for index in range(len(self.stack) - 1, -1, -1):
                if self.stack[index][0] == tag:
                    self.hidden -= sum(hidden for _, hidden in self.stack[index:])
                    del self.stack[index:]
                    break
            if not self.hidden and tag in self.blocks:
                self.parts.append("\n")

        def handle_data(self, data):
            if not self.hidden:
                self.parts.append(data)

    if re.search(r"</?[A-Za-z][A-Za-z0-9:-]*(?:\s|/?>)", value):
        parser = VisibleText()
        try:
            parser.feed(value)
            parser.close()
        except (ValueError, RecursionError):
            return "", True
        value = "".join(parser.parts)
    lines = [" ".join(line.split()) for line in value.splitlines()]
    text = "\n".join(line for line in lines if line)
    data = text.encode("utf-8", errors="replace")
    clipped = clipped or len(data) > LISTING_TEXT_BYTES
    return data[:LISTING_TEXT_BYTES].decode("utf-8", errors="ignore"), clipped
