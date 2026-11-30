"""Safe canonical public vacancy URL validation."""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import unquote, urlsplit

from .normalize import normalize_canonical_url


def safe_candidate_url(value: object) -> str | None:
    """Normalize an HTTPS public role URL; reject Google navigation wrappers."""
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value.strip())
        host = (parts.hostname or "").casefold()
        if parts.scheme != "https" or not host or parts.username or parts.password:
            return None
        if re.fullmatch(r"(?:[a-z0-9-]+\.)*google\.[a-z]{2,3}(?:\.[a-z]{2,3})?", host.rstrip(".")):
            decoded_path = parts.path
            for _ in range(5):
                next_path = unquote(decoded_path)
                if next_path == decoded_path:
                    break
                decoded_path = next_path
            first_path_part = decoded_path.strip("/").split("/", 1)[0].casefold()
            if first_path_part in {"goto", "url", "aclk"}:
                return None
        if host == "localhost" or host.endswith((".localhost", ".local", ".test")):
            return None
        tld = host.rsplit(".", 1)[-1] if "." in host else ""
        if not re.fullmatch(r"(?:[a-z]{2,63}|xn--[a-z0-9-]{2,59})", tld):
            return None
        try:
            if not ipaddress.ip_address(host).is_global:
                return None
        except ValueError:
            pass
        if parts.port not in (None, 443):
            return None
    except ValueError:
        return None
    return normalize_canonical_url(value)


_safe_candidate_url = safe_candidate_url
