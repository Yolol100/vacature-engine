from __future__ import annotations

import io
import unittest
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch

from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.adapters.breezy import (
    BreezyAdapter, _BoardParser, _get_public_board_html, _public_role_url,
)
from vacature_ingestion.http import FetchError
from vacature_ingestion.models import SourceSpec

BOARD = "https://jumpseat.breezy.hr/"
ROLE = "https://jumpseat.breezy.hr/p/00cd3dcf4277-wordpress-shopify-developer-freelance"

HTML = """
<ul class="positions">
  <li class="position transition">
    <ul class="position-wrap">
      <li class="position-details">
        <a href="/p/00cd3dcf4277-wordpress-shopify-developer-freelance" title="Apply">
          <h2>WordPress &amp; Shopify Developer - Freelance</h2>
          <ul class="meta">
            <li class="location"><span>Capital Federal, AR</span><span>Remote (within locations)</span></li>
            <li class="type"><span>Other</span></li>
          </ul>
        </a>
      </li>
      <li class="position-actions">
        <a href="/p/00cd3dcf4277-wordpress-shopify-developer-freelance" title="Apply">Apply</a>
      </li>
    </ul>
  </li>
  <li class="position">
    <a href="https://evil.example/p/00cd3dcf4277-wordpress-shopify-developer-freelance">Spoofed role</a>
  </li>
</ul>
"""


def spec(**kwargs):
    return SourceSpec(
        source_id=kwargs.get("source_id", "breezy"),
        source_type=kwargs.get("source_type", "ats"),
        adapter=kwargs.get("adapter", "breezy"),
        account=kwargs.get("account", "jumpseat"),
        employer=kwargs.get("employer", "JumpSeat"),
        endpoint=kwargs.get("endpoint"),
        listing_language="en",
        max_jobs=kwargs.get("max_jobs", 20),
        options=kwargs.get("options", {}),
    )


class BreezyAdapterTests(unittest.TestCase):
    def test_registered_public_board_adapter(self):
        self.assertIn("breezy", ADAPTERS)
        self.assertIsInstance(ADAPTERS["breezy"], BreezyAdapter)
        self.assertFalse(ADAPTERS["breezy"].complete_snapshot)

    def test_public_board_extracts_role_and_deduplicates_apply_link(self):
        parser = _BoardParser(BOARD, "jumpseat.breezy.hr")
        parser.feed(HTML)
        self.assertEqual(len(parser.jobs), 1)
        self.assertEqual(parser.jobs[0]["id"], "00cd3dcf4277")
        self.assertEqual(parser.jobs[0]["title"], "WordPress & Shopify Developer - Freelance")
        self.assertIn("Remote (within locations)", parser.jobs[0]["location"])
        self.assertEqual(parser.jobs[0]["employment_type"], "Other")

    def test_fetch_uses_public_board_without_credentials(self):
        with patch("vacature_ingestion.adapters.breezy._get_public_board_html",
                   return_value=HTML) as getter:
            rows = BreezyAdapter().fetch(None, spec())
        getter.assert_called_once_with(BOARD)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], ROLE)

    def test_normalization_keeps_original_date_and_employee_status_unknown(self):
        adapter = BreezyAdapter()
        parser = _BoardParser(BOARD, "jumpseat.breezy.hr")
        parser.feed(HTML)
        record = adapter.normalize_record(parser.jobs[0], spec(), "2026-12-20T00:00:00Z")
        self.assertEqual(record["canonical_url"], ROLE)
        self.assertEqual(record["source_job_id"], "jumpseat:00cd3dcf4277")
        self.assertEqual(record["source_instance"], "breezy:jumpseat")
        self.assertIsNone(record["published_at"])
        self.assertEqual(record["employment_type"], "Other")
        self.assertTrue(record["remote"])
        self.assertFalse(record["source_metadata"]["original_publication_date_verified"])
        self.assertFalse(record["source_metadata"]["regular_employee_verified"])
        self.assertFalse(adapter.is_complete_snapshot(spec(), parser.jobs))

    def test_unapproved_tenant_endpoint_or_options_fail_before_network(self):
        bad = (
            spec(account="https://evil.example"),
            spec(source_id="other"),
            spec(source_type="discovery"),
            spec(endpoint="https://evil.example/"),
            spec(options={"authorized_careers_host": "evil.example"}),
        )
        with patch("vacature_ingestion.adapters.breezy._get_public_board_html") as getter:
            for item in bad:
                with self.subTest(item=item):
                    with self.assertRaises(ValueError):
                        BreezyAdapter().fetch(None, item)
            getter.assert_not_called()

    def test_exact_host_role_path_and_job_id_required(self):
        self.assertEqual(_public_role_url(ROLE, host="jumpseat.breezy.hr"),
                         (ROLE, "00cd3dcf4277"))
        for url in (
            "http://jumpseat.breezy.hr/p/00cd3dcf4277-wordpress-shopify-developer-freelance",
            "https://jumpseat.breezy.hr.evil.example/p/00cd3dcf4277-wordpress-shopify-developer-freelance",
            "https://jumpseat.breezy.hr/p/00cd3dcf4277-wordpress-shopify-developer-freelance?redirect=evil",
            "https://jumpseat.breezy.hr/p/00cd3dcf4277-wordpress-shopify-developer-freelance#x",
            "https://jumpseat.breezy.hr/p/not-an-id-wordpress-developer",
        ):
            with self.subTest(url=url):
                self.assertIsNone(_public_role_url(url, host="jumpseat.breezy.hr"))

    @patch("vacature_ingestion.adapters.breezy.build_opener")
    def test_public_http_get_has_no_auth_and_no_redirect_handler(self, build):
        response = MagicMock()
        response.headers.get.return_value = "text/html; charset=utf-8"
        response.read.return_value = HTML.encode("utf-8")
        build.return_value.open.return_value.__enter__.return_value = response
        self.assertEqual(_get_public_board_html(BOARD), HTML)
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, BOARD)
        self.assertEqual(request.get_method(), "GET")
        self.assertNotIn("Authorization", request.headers)
        response.read.assert_called_with(1024 * 1024 + 1)

    @patch("vacature_ingestion.adapters.breezy.build_opener")
    def test_http_403_429_and_redirect_are_not_empty_success(self, build):
        for status, category in ((302, "http_error"), (403, "blocked_or_auth_required"),
                                 (429, "rate_limited")):
            with self.subTest(status=status):
                build.return_value.open.side_effect = HTTPError(
                    BOARD, status, "blocked", {}, io.BytesIO()
                )
                with self.assertRaises(FetchError) as ctx:
                    _get_public_board_html(BOARD)
                self.assertEqual(ctx.exception.category, category)
                self.assertEqual(ctx.exception.status, status)

    @patch("vacature_ingestion.adapters.breezy.build_opener")
    def test_wrong_content_type_and_oversize_fail_closed(self, build):
        response = MagicMock()
        response.headers.get.return_value = "application/json"
        build.return_value.open.return_value.__enter__.return_value = response
        with self.assertRaises(FetchError) as ctx:
            _get_public_board_html(BOARD)
        self.assertEqual(ctx.exception.category, "malformed_result")
        response.headers.get.return_value = "text/html"
        response.read.return_value = b"x" * (1024 * 1024 + 1)
        with self.assertRaises(FetchError) as ctx:
            _get_public_board_html(BOARD)
        self.assertEqual(ctx.exception.category, "response_too_large")


if __name__ == "__main__":
    unittest.main()
