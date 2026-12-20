from __future__ import annotations

import io
import unittest
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch

from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.adapters.jazzhr import (
    JazzHRAdapter, _BoardParser, _get_public_board_html, _public_role_url,
)
from vacature_ingestion.http import FetchError
from vacature_ingestion.models import SourceSpec

BOARD = "https://colab.applytojob.com/apply/"
ROLE = "https://colab.applytojob.com/apply/TeJpHjx6y1/Senior-WordPress-Developer"

HTML = """
<ul>
  <li class="list-group-item">
    <h3 class="list-group-item-heading">
      <a href="https://colab.applytojob.com/apply/TeJpHjx6y1/Senior-WordPress-Developer">
        Senior WordPress Developer
      </a>
    </h3>
    <ul class="list-inline"><li>Remote</li></ul>
  </li>
  <li class="list-group-item">
    <h3><a href="/apply/DiAuT1vEDs/Development-Lead-PHP-WordpressShopify">
      Development Lead (PHP + Wordpress + Shopify)
    </a></h3>
    <ul><li>Remote</li></ul>
  </li>
  <li class="list-group-item">
    <a href="https://evil.example/apply/AAAAAAAAAA/WordPress-Developer">Spoofed role</a>
  </li>
</ul>
"""


def spec(**kwargs):
    return SourceSpec(
        source_id=kwargs.get("source_id", "jazzhr"),
        source_type=kwargs.get("source_type", "ats"),
        adapter=kwargs.get("adapter", "jazzhr"),
        account=kwargs.get("account", "colab"),
        employer=kwargs.get("employer", "Colab"),
        endpoint=kwargs.get("endpoint"),
        listing_language="en",
        max_jobs=kwargs.get("max_jobs", 20),
        options=kwargs.get("options", {}),
    )


def rows_record():
    parser = _BoardParser(BOARD, "colab.applytojob.com")
    parser.feed(HTML)
    return parser.jobs[0]


class JazzHRAdapterTests(unittest.TestCase):
    def test_registered_public_board_adapter(self):
        self.assertIn("jazzhr", ADAPTERS)
        self.assertIsInstance(ADAPTERS["jazzhr"], JazzHRAdapter)
        self.assertFalse(ADAPTERS["jazzhr"].complete_snapshot)

    def test_public_board_extracts_exact_first_party_role_links(self):
        parser = _BoardParser(BOARD, "colab.applytojob.com")
        parser.feed(HTML)
        self.assertEqual(len(parser.jobs), 2)
        self.assertEqual(parser.jobs[0]["id"], "TeJpHjx6y1")
        self.assertEqual(parser.jobs[0]["title"], "Senior WordPress Developer")
        self.assertIn("Remote", parser.jobs[0]["location"])
        self.assertEqual(
            parser.jobs[1]["url"],
            "https://colab.applytojob.com/apply/DiAuT1vEDs/Development-Lead-PHP-WordpressShopify",
        )

    def test_fetch_uses_public_board_without_credentials(self):
        with patch("vacature_ingestion.adapters.jazzhr._get_public_board_html",
                   return_value=HTML) as getter:
            rows = JazzHRAdapter().fetch(None, spec())
        getter.assert_called_once_with(BOARD)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["url"], ROLE)

    def test_normalization_keeps_missing_date_and_employment_unknown(self):
        adapter = JazzHRAdapter()
        parser = _BoardParser(BOARD, "colab.applytojob.com")
        parser.feed(HTML)
        record = adapter.normalize_record(parser.jobs[0], spec(), "2026-12-20T00:00:00Z")
        self.assertEqual(record["canonical_url"], ROLE)
        self.assertEqual(record["source_job_id"], "colab:TeJpHjx6y1")
        self.assertEqual(record["source_instance"], "jazzhr:colab")
        self.assertIsNone(record["published_at"])
        self.assertIsNone(record["employment_type"])
        self.assertTrue(record["remote"])
        self.assertFalse(record["source_metadata"]["original_publication_date_verified"])
        self.assertFalse(record["source_metadata"]["employment_type_verified"])
        self.assertFalse(adapter.is_complete_snapshot(spec(), parser.jobs))

    def test_unapproved_tenant_endpoint_or_options_fail_before_network(self):
        bad = (
            spec(account="https://evil.example"),
            spec(source_id="other"),
            spec(source_type="discovery"),
            spec(endpoint="https://evil.example/"),
            spec(options={"authorized_careers_host": "evil.example"}),
        )
        with patch("vacature_ingestion.adapters.jazzhr._get_public_board_html") as getter:
            for item in bad:
                with self.subTest(item=item):
                    with self.assertRaises(ValueError):
                        JazzHRAdapter().fetch(None, item)
            getter.assert_not_called()

    def test_exact_host_role_path_and_job_id_required(self):
        self.assertEqual(_public_role_url(ROLE, host="colab.applytojob.com"),
                         (ROLE, "TeJpHjx6y1"))
        for url in (
            "http://colab.applytojob.com/apply/TeJpHjx6y1/Senior-WordPress-Developer",
            "https://colab.applytojob.com.evil.example/apply/TeJpHjx6y1/Senior-WordPress-Developer",
            "https://colab.applytojob.com/apply/TeJpHjx6y1/Senior-WordPress-Developer?redirect=evil",
            "https://colab.applytojob.com/apply/TeJpHjx6y1/Senior-WordPress-Developer#x",
            "https://colab.applytojob.com/apply/AAAAAAAAAA/../evil",
        ):
            with self.subTest(url=url):
                self.assertIsNone(_public_role_url(url, host="colab.applytojob.com"))
        self.assertIsNone(JazzHRAdapter().normalize_record(
            {**rows_record(), "id": "AAAAAAAAAA"}, spec(), "2026-12-20"
        ))

    @patch("vacature_ingestion.adapters.jazzhr.build_opener")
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

    @patch("vacature_ingestion.adapters.jazzhr.build_opener")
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

    @patch("vacature_ingestion.adapters.jazzhr.build_opener")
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
