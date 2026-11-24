"""Require same-run terminal pagination evidence, not just a headline count."""


def verify_listing(pages, advertised_total):
    if type(advertised_total) is not int or advertised_total < 0:
        raise ValueError("An explicit source total is required")
    if not pages or any(page.get("status") != "checked_content" for page in pages):
        return False
    keys = set()
    visited = set()
    for index, page in enumerate(pages):
        endpoint = page["url"]
        if endpoint in visited:
            return False
        visited.add(endpoint)
        paths = page["ids"]
        if any(not isinstance(path, str) or not path for path in paths):
            return False
        page_keys = set(paths)
        if len(page_keys) != len(paths) or keys & page_keys:
            return False
        keys.update(page_keys)
        expected_next = pages[index + 1]["url"] if index + 1 < len(pages) else None
        if "next" not in page or page["next"] != expected_next:
            return False
    return len(keys) == advertised_total
