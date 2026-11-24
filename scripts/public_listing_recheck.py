"""Explicit, read-only recheck of two previously verified public listings.

Never writes the Register or claims employer eligibility. Network transport is
injected for tests; CLI uses bounded HTTPS, robots checks and no redirects.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import ssl
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin
from urllib.request import Request, HTTPSHandler, build_opener
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

from scripts.exhaustive_source_scan import _NoRedirect, _public_url

ROUTES = {
    'the-hub': 'https://thehub.io/jobs',
    'undutchables': 'https://undutchables.nl/vacancies',
}
AGENT = 'Webactueel-Vacature-SourceCheck/1.0'
MAX_BYTES = 4 * 1024 * 1024


def page_url(source_id, page):
    base = ROUTES[source_id]
    if source_id == 'the-hub':
        return f'{base}?sorting=newJobs&page={page}'
    return base if page == 1 else f'{base}/p{page}'


class Listing(HTMLParser):
    def __init__(self, source_id):
        super().__init__(convert_charrefs=True)
        self.source_id = source_id
        self.ids = []
        self.next_links = []
        self.pages = []
        self.current = []
        self.text = []
        self._pag = None
        self._depth = 0
        self._skip = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('script', 'style'):
            self._skip = tag
        if self._skip:
            return
        href = a.get('href', '')
        classes = (a.get('class') or '').split()
        if self.source_id == 'the-hub':
            if tag == 'a' and 'card-job-find-list__link' in classes:
                if not re.fullmatch(r'/jobs/[0-9a-f]{24}', href):
                    raise ValueError('Unexpected The Hub role URL')
                self.ids.append(href)
            if tag == 'a' and a.get('aria-label') == 'Go to next page':
                self.next_links.append(urljoin(ROUTES[self.source_id], href))
        else:
            if tag == 'a' and re.fullmatch(r'https://undutchables\.nl/vacancies/[^/?#]+', href) and not re.search(r'/p\d+$', href):
                if href not in self.ids:
                    self.ids.append(href)
            if tag == 'div' and 'paginate_item' in classes:
                self._pag = [a.get('onclick'), []]
                self._depth = 1
            elif self._pag and tag == 'div':
                self._depth += 1

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._pag:
            self._pag[1].append(data)

    def handle_endtag(self, tag):
        if self._skip:
            if tag == self._skip:
                self._skip = None
            return
        if self._pag and tag == 'div':
            self._depth -= 1
            if not self._depth:
                onclick, parts = self._pag
                label = ' '.join(''.join(parts).split())
                if label.isdigit():
                    self.pages.append(int(label))
                    if not onclick:
                        self.current.append(int(label))
                if label == 'Next':
                    m = re.fullmatch(r"location\.href='([^']+)'", onclick or '')
                    if not m:
                        raise ValueError('Unrecognized next-page control')
                    self.next_links.append(m.group(1))
                self._pag = None


def parse(source_id, body, page):
    p = Listing(source_id)
    p.feed(body.decode('utf-8', errors='strict'))
    p.close()
    if not p.ids or len(set(p.ids)) != len(p.ids):
        raise ValueError('Empty or repeated role identities')
    if source_id == 'the-hub':
        totals = re.findall(r'Showing:\s*([\d,]+)\s+filtered jobs', ' '.join(' '.join(p.text).split()))
        if not totals or len(set(totals)) != 1:
            raise ValueError('Missing or inconsistent advertised total')
        total = int(totals[0].replace(',', ''))
        pages = (total + 14) // 15
        expected_count = min(15, total - (page - 1) * 15)
    else:
        if not p.pages or p.current != [page]:
            raise ValueError('Unrecognized current page')
        pages = max(p.pages)
        total = None
        expected_count = 24 if page < pages else len(p.ids)
        if not 1 <= len(p.ids) <= 24:
            raise ValueError('Unexpected page size')
    if not 1 <= page <= pages or len(p.ids) != expected_count:
        raise ValueError('Unexpected page count or size')
    expected_next = [page_url(source_id, page + 1)] if page < pages else []
    if p.next_links != expected_next:
        raise ValueError('Missing or unexpected continuation')
    return p.ids, pages, total


def recheck(source, fetch, *, max_pages=40, pause=lambda: None):
    source_id = source.get('source_id')
    if (source_id not in ROUTES or source.get('status') != 'active'
            or source.get('base_url') != ROUTES[source_id]):
        raise ValueError('Not an active exact registered route')
    if type(max_pages) is not int or not 1 <= max_pages <= 60:
        raise ValueError('Invalid page budget')
    evidence = []
    all_ids = []
    def read(page):
        url = page_url(source_id, page)
        body = fetch(url)
        if not isinstance(body, bytes) or len(body) > MAX_BYTES:
            raise ValueError('Invalid listing body')
        ids, pages, total = parse(source_id, body, page)
        evidence.append({'page': page, 'url': url, 'count': len(ids),
                         'sha256': hashlib.sha256(body).hexdigest()})
        return ids, pages, total
    first, pages, total = read(1)
    if pages > max_pages:
        raise ValueError('Page budget exhausted; no complete claim')
    all_ids.extend(first)
    for page in range(2, pages + 1):
        pause()
        ids, n, t = read(page)
        if (n, t) != (pages, total):
            raise ValueError('Listing changed during pagination')
        all_ids.extend(ids)
    pause()
    if read(1) != (first, pages, total):
        raise ValueError('First page changed during scan')
    if len(set(all_ids)) != len(all_ids) or (total is not None and total != len(all_ids)):
        raise ValueError('Listing identities do not reconcile')
    return {'source_id': source_id, 'listing_url_checked': page_url(source_id, 1),
            'checked_at': datetime.now(timezone.utc).isoformat(),
            'pagination_complete': True, 'records_observed': len(all_ids),
            'pages': pages, 'advertised_total': total, 'page_evidence': evidence,
            'identity_set_sha256': hashlib.sha256('\n'.join(sorted(all_ids)).encode()).hexdigest(),
            'scope': 'published_listing_only', 'role_review_complete': False,
            'register_written': False}


def transport(source_id, ca_file=None):
    context = ssl.create_default_context(cafile=ca_file)
    opener = build_opener(_NoRedirect(), HTTPSHandler(context=context))
    base = ROUTES[source_id]
    origin = base.split('/', 3)[:3]
    origin = '/'.join(origin)
    def get(url):
        if not url.startswith(origin + '/') or not _public_url(url):
            raise ValueError('Unsafe public route')
        with opener.open(Request(url, headers={'User-Agent': AGENT}), timeout=12) as r:
            if r.status != 200:
                raise ValueError('Unexpected response')
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ValueError('Response budget exceeded')
            return body
    robot_url = origin + '/robots.txt'
    robot = RobotFileParser()
    try:
        robot.parse(get(robot_url).decode('utf-8').splitlines())
    except HTTPError as e:
        if e.code not in (404, 410):
            raise
        robot.parse([])
    def fetch(url):
        if not robot.can_fetch(AGENT, url):
            raise ValueError('Robots access restriction')
        return get(url)
    return fetch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-id', required=True, choices=ROUTES)
    parser.add_argument('--register-json', required=True, help='Current active Register row JSON')
    parser.add_argument('--ca-file', help='Trusted CA bundle; TLS verification always enabled')
    parser.add_argument('--max-pages', type=int, default=40)
    args = parser.parse_args()
    source = json.loads(args.register_json)
    if source.get('source_id') != args.source_id or source.get('status') != 'active' or source.get('base_url') != ROUTES[args.source_id]:
        parser.error('Active exact Register row required')
    print(json.dumps(recheck(source, transport(args.source_id, args.ca_file), max_pages=args.max_pages, pause=lambda: time.sleep(1)), indent=2))


if __name__ == '__main__':
    main()
