"""Public Recruitee offers: only pinned tenant, exact role and no redirects.

Tests never access the internet, Google keys, candidate info or live Register.
"""
from __future__ import annotations

import io
import json
import unittest
from urllib.error import HTTPError
from unittest.mock import MagicMock, patch

from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.adapters.recruitee import (
    RecruiteeAdapter, _allowed_host, _get_public_tenant_offers, _role_link,
)
from vacature_ingestion.http import FetchError
from vacature_ingestion.models import SourceSpec
from vacature_ingestion.registry_filter import filter_source_specs
from vacature_ingestion.source_coverage import build_source_coverage


ROLE = "https://acme.recruitee.com/o/wordpress-developer"
APPLY = ROLE + "/c/new"
API = "https://acme.recruitee.com/api/offers/"
OFFER = {
    "id": 42, "title": "WordPress Developer",
    "company_name": "Acme", "careers_url": ROLE,
    "careers_apply_url": APPLY,
    "description": "<p>Build WordPress websites.</p>",
    "remote": True, "hybrid": False,
    "published_at": "2026-11-22T00:00:00Z",
    "updated_at": "2026-11-23T00:00:00Z",
    "location": {"name": "Netherlands"},
}


def spec(**kwargs):
    return SourceSpec(
        source_id=kwargs.get("source_id", "recruitee"),
        source_type=kwargs.get("source_type", "ats"),
        adapter="recruitee", account=kwargs.get("account", "acme"),
        employer=kwargs.get("employer", "Acme"), max_jobs=kwargs.get("max_jobs", 8),
        endpoint=kwargs.get("endpoint"), options=kwargs.get("options", {}),
    )


class RecruiteeAdapterTests(unittest.TestCase):
    def test_registered_but_not_automatically_installed_as_deploy_source(self):
        self.assertIn("recruitee", ADAPTERS)
        self.assertIsInstance(ADAPTERS["recruitee"], RecruiteeAdapter)
        self.assertFalse(ADAPTERS["recruitee"].complete_snapshot)
        rows = [{"source_id": "recruitee", "source_type": "ats",
                 "base_url": "https://recruitee.com/", "status": "active"}]
        coverage = build_source_coverage([], rows)
        self.assertEqual(coverage["sources"][0]["execution_mode"], "live_web_required")
        self.assertTrue(coverage["sources"][0]["supports_exact_role_probe"])
        self.assertNotIn("recruitee", coverage["adapter_registry_source_ids"])

    @patch("vacature_ingestion.adapters.recruitee._get_public_tenant_offers")
    def test_explicit_tenant_fetch_and_normalize_role(self, getter):
        getter.return_value = {"offers": [dict(OFFER)]}
        adapter = RecruiteeAdapter()
        rows = adapter.fetch(None, spec())
        getter.assert_called_once_with(API)
        self.assertEqual(len(rows), 1)
        record = adapter.normalize_record(rows[0], spec(), "2026-11-23T12:00:00Z")
        self.assertEqual(record["canonical_url"], ROLE)
        self.assertEqual(record["apply_url"], APPLY)
        self.assertEqual(record["source_job_id"], "acme:42")
        self.assertEqual(record["source_instance"], "recruitee:acme")
        self.assertEqual(record["source_type"], "ats")
        self.assertTrue(record["remote"])
        self.assertIn("WordPress websites", record["description"])
        self.assertEqual(record["source_metadata"]["provider"], "recruitee")
        self.assertEqual(record["published_at"], "2026-11-22T00:00:00Z")
        self.assertTrue(record["source_metadata"]["provider_remote_claim"])

    @patch("vacature_ingestion.adapters.recruitee._get_public_tenant_offers")
    def test_bounded_feed_does_not_treat_absent_jobs_as_closed(self, getter):
        getter.return_value = {"offers": [dict(OFFER), {**OFFER, "id": 43, "title": "Other role"}]}
        ad = RecruiteeAdapter()
        limited = spec(max_jobs=1)
        self.assertEqual(len(ad.fetch(None, limited)), 1)
        self.assertFalse(ad.is_complete_snapshot(limited, []))
        self.assertFalse(ad.is_complete_snapshot(limited, [dict(OFFER)]))

    @patch("vacature_ingestion.adapters.recruitee._get_public_tenant_offers")
    def test_unapproved_endpoint_or_tenant_fails_before_network(self, getter):
        wrong = (
            spec(account="http://evil.test"),
            spec(source_id="other"),
            spec(source_type="discovery"),
            spec(endpoint="https://evil.test/api/offers/"),
            spec(options={"endpoint": "https://evil.test/"}),
            spec(options={"authorized_careers_host": "localhost"}),
            spec(options={"authorized_careers_host": "jobs.acme.com"}),
            spec(options={"authorized_careers_host": "127.0.0.1",
                          "registry_source_id": "company-acme"}),
        )
        for item in wrong:
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    RecruiteeAdapter().fetch(None, item)
        getter.assert_not_called()

    def test_provider_custom_host_untrusted_by_default(self):
        item = {**OFFER,
                "careers_url": "https://jobs.acme.com/o/wordpress-developer",
                "careers_apply_url": "https://jobs.acme.com/o/wordpress-developer/c/new"}
        self.assertIsNone(RecruiteeAdapter().normalize_record(item, spec(), "2026-11-23"))
        self.assertIsNone(_role_link("https://jobs.acme.com/o/wordpress-developer",
                                     host="acme.recruitee.com"))
        # Manual host binding is separate and requires a pinned company source.
        approved = spec(options={
            "authorized_careers_host": "jobs.acme.com",
            "registry_source_id": "company-acme",
        })
        self.assertEqual(_allowed_host(approved), "jobs.acme.com")
        adapted = RecruiteeAdapter().normalize_record(item, approved, "2026-11-23")
        self.assertTrue(adapted["source_metadata"]["custom_host_pinned"])
        raw = [{"source_id": "recruitee", "account": "acme",
                "options": approved.options}]
        accepted, blocked = filter_source_specs(raw, {"recruitee"})
        self.assertEqual(accepted, [])
        self.assertEqual(blocked[0]["missing_active_registry_ids"], ["company-acme"])
        accepted, blocked = filter_source_specs(raw, {"recruitee", "company-acme"})
        self.assertEqual(len(accepted), 1)
        self.assertEqual(blocked, [])

    def test_cross_tenant_or_cross_role_apply_link_never_accepted(self):
        adapter = RecruiteeAdapter()
        bad = (
            "https://evil.test/o/wordpress-developer/c/new",
            "https://acme.recruitee.com/o/another-role/c/new",
            "http://acme.recruitee.com/o/wordpress-developer/c/new",
            "https://acme.recruitee.com@evil.test/o/wordpress-developer/c/new",
        )
        for apply in bad:
            with self.subTest(apply=apply):
                record = adapter.normalize_record({**OFFER, "careers_apply_url": apply},
                                                  spec(), "2026-11-23")
                self.assertEqual(record["apply_url"], ROLE)
        self.assertIsNone(adapter.normalize_record({**OFFER, "id": True}, spec(), "2026-11-23"))
        self.assertIsNone(adapter.normalize_record({**OFFER, "company_name": "Other"}, spec(), "2026-11-23"))
        self.assertIsNone(adapter.normalize_record({**OFFER, "careers_url": "https://acme.recruitee.com/o"}, spec(), "2026-11-23"))

    def test_only_exact_public_role_link_not_generic_or_redirect(self):
        for url in (
            "https://acme.recruitee.com", "https://acme.recruitee.com/jobs",
            "https://acme.recruitee.com/o",
            "https://acme.recruitee.com/o/wordpress-developer?job=other",
            "https://acme.recruitee.com/o/wordpress-developer#fragment",
            "https://acme.recruitee.com/o/wordpress-developer%2fother",
            "https://acme.recruitee.com.evil.test/o/wordpress-developer",
            "https://acme.recruitee.com@evil.test/o/wordpress-developer",
        ):
            with self.subTest(url=url):
                self.assertIsNone(_role_link(url, host="acme.recruitee.com"))
        self.assertEqual(_role_link(ROLE, host="acme.recruitee.com"), ROLE)

    @patch("vacature_ingestion.adapters.recruitee.build_opener")
    def test_no_redirect_or_auth_on_public_feed(self, build):
        response = MagicMock()
        response.status = 200
        response.headers.get.return_value = "application/json"
        response.read.return_value = json.dumps({"offers": [OFFER]}).encode()
        build.return_value.open.return_value.__enter__.return_value = response
        self.assertEqual(len(_get_public_tenant_offers(API)["offers"]), 1)
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, API)
        self.assertEqual(request.get_method(), "GET")
        self.assertNotIn("Authorization", request.headers)
        response.read.assert_called_with(1024*1024+1)

    @patch("vacature_ingestion.adapters.recruitee.build_opener")
    def test_http_rate_limit_auth_and_redirect_unknown_not_zero_roles(self, build):
        for status,cat in ((302, "http_error"), (401, "blocked_or_auth_required"),
                           (403, "blocked_or_auth_required"), (429, "rate_limited")):
            with self.subTest(status=status):
                build.return_value.open.side_effect = HTTPError(API, status, "blocked", {}, io.BytesIO())
                with self.assertRaises(FetchError) as ctx:
                    _get_public_tenant_offers(API)
                self.assertEqual(ctx.exception.category, cat)
                self.assertEqual(ctx.exception.status, status)

    @patch("vacature_ingestion.adapters.recruitee.build_opener")
    def test_malformed_json_and_oversize_fail_closed(self, build):
        response = MagicMock()
        response.status = 200
        response.headers.get.return_value = "application/json"
        build.return_value.open.return_value.__enter__.return_value = response
        for body,cat in ((b"not-json", "malformed_result"),
                         (b"x"*(1024*1024+1), "response_too_large")):
            with self.subTest(cat=cat):
                response.read.return_value = body
                with self.assertRaises(FetchError) as ctx:
                    _get_public_tenant_offers(API)
                self.assertEqual(ctx.exception.category, cat)


if __name__ == "__main__":
    unittest.main()
