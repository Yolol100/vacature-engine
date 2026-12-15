"""Compare exact WordPress.org category totals and role bookmarks to RSS."""
import tempfile
import unittest
from pathlib import Path
from vacature_ingestion.source_batch import (
    FeedContractError, StopScan, WP_CATEGORY_FEEDS, run_batch, task_url,
)
from test_explicit_feed_repair import plan_for
from test_source_batch import FixtureReader

BASE = "https://jobs.wordpress.net"
FEED = BASE + "/job_category/development/feed/"
ARCHIVE = FEED.removesuffix("feed/")


def rss(feed, roles, *, channel_link=True):
    link = "<link>" + feed.removesuffix("feed/") + "</link>" if channel_link else ""
    return ("<rss><channel><title>WordPress Jobs</title>" + link + "".join(
        f"<item><title>WordPress Developer</title><guid>{n}</guid><link>{BASE}/job/job-{n}/</link>"
        "<description>WordPress PHP</description></item>" for n in roles
    ) + "</channel></rss>").encode()


def html(feed, roles, *, count=None, nav=False, slug=None, hidden=False):
    archive = feed.removesuffix("feed/")
    category = slug or archive.rstrip("/").rsplit("/", 1)[-1]
    return (f'<html><body><div class="jobs-group"><div class="row row-head">'
            f'<div class="job-list-head"><h2 class="job-cat-item job-cat-item-{category}">'
            f'<a href="{feed}" title="Category"></a><a href="{archive}">Category</a>'
            f'<span class="posts-count">({len(roles) if count is None else count})</span></h2></div>'
            f'<div class="jobs-count"><a href="{feed}">RSS</a></div></div>'
            + "".join(f'<div class="row row-1"><div class="job-title"{" hidden" if hidden else ""}>'
                      f'<a href="{BASE}/job/job-{n}/" rel="bookmark">Role</a></div></div>' for n in roles)
            + ('<nav class="paging-navigation"></nav>' if nav else '')
            + '</div></body></html>').encode()


class Reader(FixtureReader):
    def get(self, url):
        meta, raw = super().get(url)
        return {**meta, "content_type": "text/html" if url.endswith("/") and not url.endswith("/feed/") else "application/rss+xml"}, raw


class CategoryWitnessTests(unittest.TestCase):
    def scan(self, feed, roles, archive_body, **kw):
        p = plan_for(feed)
        t = p["tasks"][0]
        reader = Reader({feed:rss(feed, roles, **kw), feed.removesuffix("feed/"): archive_body})
        with tempfile.TemporaryDirectory() as td:
            s = run_batch(p, Path(td)/"checkpoint.json", reader=reader)["tasks"][t["task_id"]]
        return s, reader

    def test_all_six_exact_categories(self):
        self.assertEqual(len(WP_CATEGORY_FEEDS), 6)
        for feed in WP_CATEGORY_FEEDS:
            for roles in ([1, 2], []):
                with self.subTest(feed=feed, roles=roles):
                    s, reader = self.scan(feed, roles, html(feed, roles))
                    self.assertEqual(s["status"], "complete_query")
                    self.assertEqual(s["reason"], "wordpress_category_total_and_roles_match")
                    self.assertEqual(len(s["candidates"]), len(roles))
                    self.assertTrue(s["pages"][1]["wordpress_category_witness"]["exact_roles_matched"])
                    self.assertEqual(reader.urls, [feed, feed.removesuffix("feed/")])

    def test_wordpress_core_homepage_link_requires_exact_atom_self(self):
        # Mirror the published WordPress core RSS2 header.
        for feed in WP_CATEGORY_FEEDS:
            for roles in ([1, 2], []):
                for self_link, expected in (
                    (f'<atom:link href="{feed}" rel="self" type="application/rss+xml"/>', True),
                    ("", False),
                    ('<atom:link href="https://jobs.wordpress.net/feed/" rel="self" type="application/rss+xml"/>', False),
                    (f'<atom:link href="{feed}" rel="self" type="text/html"/>', False),
                    (f'<atom:link href="{feed}" rel="self" type="application/rss+xml"/>' * 2, False),
                ):
                    with self.subTest(feed=feed, roles=roles, self_link=self_link):
                        archive = feed.removesuffix("feed/")
                        raw = rss(feed, roles).replace(
                            b"<rss>", b'<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">')
                        raw = raw.replace(
                            f"<link>{archive}</link>".encode(),
                            (self_link + "<link>https://jobs.wordpress.net/</link>").encode())
                        p = plan_for(feed)
                        t = p["tasks"][0]
                        reader = Reader({feed: raw, archive: html(feed, roles)})
                        with tempfile.TemporaryDirectory() as td:
                            state = run_batch(p, Path(td)/"checkpoint.json", reader=reader)["tasks"][t["task_id"]]
                        self.assertEqual(state["status"], "complete_query" if expected else "partial")
                        self.assertEqual(reader.urls, [feed, archive] if expected else [feed])

    def test_count_role_navigation_and_hidden_mismatches(self):
        for body in (html(FEED,[1,2], count=3), html(FEED,[1,3]),
                     html(FEED,[1,1]), html(FEED,[1,2],nav=True),
                     html(FEED,[1,2],slug="wrong"), html(FEED,[1,2],hidden=True),
                     b"<html>There are no jobs</html>"):
            with self.subTest(body=body):
                s, reader = self.scan(FEED,[1,2],body)
                self.assertEqual(s["status"],"partial")
                self.assertEqual(s["reason"],"wordpress_category_catalogue_unconfirmed")
                self.assertEqual(len(s["candidates"]),2)
                self.assertIsNone(s["cursor"])

    def test_no_explicit_channel_link_no_extra_read(self):
        s, reader = self.scan(FEED,[1],html(FEED,[1]),channel_link=False)
        self.assertEqual(reader.urls,[FEED])
        self.assertEqual(s["status"],"partial")

    def test_resume_witness_and_reject_corrupted_checkpoint(self):
        p=plan_for(FEED); t=p["tasks"][0]
        reader=Reader({FEED:rss(FEED,[1]),ARCHIVE:html(FEED,[1])})
        with tempfile.TemporaryDirectory() as td:
            cp=Path(td)/"checkpoint.json"
            first=run_batch(p,cp,reader=reader,page_cap=1)["tasks"][t["task_id"]]
            self.assertEqual(first["cursor"],ARCHIVE)
            self.assertEqual(first["reason"],"page_budget_reached_cursor_preserved")
            with self.assertRaises(FeedContractError):
                task_url(t,{"cursor":ARCHIVE,"pages":[]})
            second=run_batch(p,cp,reader=reader,page_cap=1,resume_partial=True)["tasks"][t["task_id"]]
        self.assertEqual(reader.urls,[FEED,ARCHIVE])
        self.assertEqual(second["status"],"complete_query")

    def test_denied_witness_preserves_feed_and_does_not_replay(self):
        p=plan_for(FEED); t=p["tasks"][0]
        reader=Reader({FEED:rss(FEED,[1]),ARCHIVE:StopScan("robots_disallow")})
        with tempfile.TemporaryDirectory() as td:
            cp=Path(td)/"checkpoint.json"
            first=run_batch(p,cp,reader=reader)["tasks"][t["task_id"]]
            second=run_batch(p,cp,reader=reader,resume_partial=True)["tasks"][t["task_id"]]
        self.assertEqual(first["status"],"partial")
        self.assertEqual(first["reason"],"robots_disallow")
        self.assertEqual(len(first["candidates"]),1)
        self.assertEqual(first,second)
        self.assertEqual(reader.urls,[FEED,ARCHIVE])
