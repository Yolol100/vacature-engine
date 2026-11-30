"""Offline regression cases for safely bounded free Google discovery."""
from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from vacature_ingestion.url_safety import safe_candidate_url as _safe_candidate_url
from vacature_ingestion.ats_resolver import resolve_ats_url
from vacature_ingestion.models import SourceSpec
from vacature_ingestion.runner import IngestionRunner


def spec(**options):
    opts = {
        "queries": ["WordPress remote"], "max_pages": 2,
        "max_requests_per_run": 2, "free_quota_reserve": 10,
    }
    opts.update(options)
    return SourceSpec("google-jobs", "discovery", "serpapi_google",
                      "worldwide", max_jobs=100, options=opts)


class LegacyDiscoverySafetyTests(unittest.TestCase):
    def test_valid_ats_accounts_are_hints_not_proof(self):
        self.assertEqual(resolve_ats_url("https://jobs.ashbyhq.com/Eneba/abc")["account"], "Eneba")
        self.assertEqual(resolve_ats_url("https://syde.jobs.personio.com/job/123")["provider"], "personio")
        self.assertEqual(resolve_ats_url("https://jobs.lever.co/kinsta/xyz")["provider"], "lever")

    def test_malicious_or_ambiguous_ats_links_are_rejected(self):
        for url in (
            "http://jobs.ashbyhq.com/evil",
            "https://jobs.ashbyhq.com.evil.test/acme",
            "https://jobs.ashbyhq.com/%2e%2e/job",
            "https://jobs.ashbyhq.com/%252e%252e/job",
            "https://apply.workable.com/j/1234",
            "https://user:secret@jobs.ashbyhq.com/acme",
            "javascript:alert(1)",
        ):
            with self.subTest(url=url):
                self.assertIsNone(resolve_ats_url(url))

    def test_malicious_candidate_links_are_rejected(self):
        for url in (
            "javascript:alert(1)", "http://example.com/job",
            "https://user:pwd@example.com/job", "https://localhost/job",
            "https://127.0.0.1/job", "https://example.com:8443/job",
            "https://example.test/job", "https://example.com:broken/job",
            "https://foo.localhost/job", "https://sub.foo.localhost/job",
            "https://127.1/job", "https://0177.0.0.1/job", "https://0x7f000001/job",
            "https://10.0.0.1/job", "https://192.168.1.50/job", "https://[::1]/job",
        ):
            with self.subTest(url=url):
                self.assertIsNone(_safe_candidate_url(url))

    def test_google_navigation_links_cannot_masquerade_as_job_urls(self):
        # Three live google.com/goto hits reached the specialist queue before
        # this regression guard. Redirect wrappers have no role identity.
        for link in (
            "https://www.google.com/goto",
            "https://www.google.com/goto/",
            "https://WWW.GOOGLE.COM/GOTO?job=wordpress",
            "https://google.com/goto/redirect?url=https://jobs.lever.co/acme/42",
            "https://www.google.com/url?q=https%3A%2F%2Fjobs.lever.co%2Facme%2F42",
            "https://www.google.nl/url?url=https://jobs.lever.co/acme/42",
            "https://www.google.co.uk/aclk?adurl=https://jobs.lever.co/acme/42",
            "https://m.google.com/goto?url=https://jobs.lever.co/acme/42",
            "https://www.google.com./goto?job=wordpress",
            "https://www.google.nl/%75rl?url=https://jobs.lever.co/acme/42",
            "https://www.google.com/%2575rl?url=https://jobs.lever.co/acme/42",
            "https://docs.google.com/aclk?adurl=https://jobs.lever.co/acme/42",
        ):
            with self.subTest(link=link):
                self.assertIsNone(_safe_candidate_url(link))
        for link in (
            "https://jobs.lever.co/acme/42",
            "https://www.google.com/about/careers/applications/jobs/results/12345",
            "https://careers.google.com/jobs/results/12345",
            "https://example.org/goto/job/42",
            "https://google.com/gotoaway/wordpress-role",
        ):
            with self.subTest(valid=link):
                self.assertIsNotNone(_safe_candidate_url(link))

    def test_historical_google_redirects_filtered_before_normalization(self):
        links = [
            "https://www.google.com/goto",
            "https://www.google.com/url?q=https://jobs.lever.co/acme/42",
            "https://google.co.uk/aclk",
            "https://jobs.lever.co/acme/42",
        ]
        self.assertEqual(
            [_safe_candidate_url(url) for url in links if _safe_candidate_url(url)],
            ["https://jobs.lever.co/acme/42"],
        )












    def test_only_offline_ci_remains(self):
        root = Path(__file__).resolve().parents[2]
        workflows = root / ".github/workflows"
        self.assertEqual(["ingestion-tests.yml"], sorted(p.name for p in workflows.glob("*.yml")))
        ci = (workflows / "ingestion-tests.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", ci)
        self.assertIn("contents: read", ci)
        self.assertNotIn("schedule:", ci)
        self.assertFalse((root / "automation").exists())










    def test_retired_google_adapter_cannot_ingest_or_resurrect_official_job(self):
        import json
        from vacature_ingestion.adapters import ADAPTERS
        self.assertNotIn("serpapi_google", ADAPTERS)
        employer = SourceSpec("greenhouse", "ats", "greenhouse", "acme", employer="Acme")
        detail = {
            "id": 42, "title": "Senior WordPress Engineer",
            "absolute_url": "https://careers.example.org/jobs/42",
            "content": "<p>Verified employer description with full responsibilities.</p>",
            "location": {"name": "Europe"},
        }
        snippet = {
            "title": "Senior WordPress Engineer",
            "url": "https://careers.example.org/jobs/42",
            "snippet": "A short Google excerpt that is not official evidence.",
        }
        with tempfile.TemporaryDirectory() as td:
            runner = IngestionRunner(Path(td) / "test.sqlite")
            try:
                official = runner.ingest_records(employer, [detail])
                self.assertTrue(official.success)
                original = runner.state.list_jobs()[0]
                original_payload = json.loads(original["payload_json"])
                original_snapshots = runner.state.snapshot_count()
                with self.assertRaisesRegex(ValueError, "unknown adapter"):
                    runner.ingest_records(spec(), [snippet], complete_snapshot=True)
                observed = runner.state.list_jobs()[0]
                self.assertEqual(json.loads(observed["payload_json"]), original_payload)
                self.assertEqual(runner.state.snapshot_count(), original_snapshots)

                # Only the authoritative employer can close the vacancy.
                runner.ingest_records(employer, [])
                closed = runner.ingest_records(employer, [])
                self.assertEqual(closed.closed, 1)
                self.assertEqual(runner.state.list_jobs()[0]["status"], "closed")
                with self.assertRaisesRegex(ValueError, "unknown adapter"):
                    runner.ingest_records(spec(), [snippet], complete_snapshot=True)
                self.assertEqual(runner.state.list_jobs()[0]["status"], "closed")
            finally:
                runner.close()

    def test_public_feed_discovery_metadata_updates_without_false_closure(self):
        # PublicFeedsAdapter also sets discovery_only=True; unlike Google
        # snippets, its changing content must create updates and memberships.
        import json
        feed = SourceSpec("remotejobs-org", "job_board", "publicfeeds",
                          "remotejobs-org", listing_language="en")
        first = {
            "id": 42, "title": "WordPress Engineer",
            "url": "https://remotejobs.org/jobs/wordpress-42",
            "description": "First job description",
            "company_name": "Acme",
        }
        second = dict(first, description="Updated official public feed text")
        with tempfile.TemporaryDirectory() as td:
            runner = IngestionRunner(Path(td) / "state.sqlite3")
            try:
                original = runner.ingest_records(feed, [first])
                self.assertTrue(original.success)
                self.assertEqual(original.new, 1)
                payload = json.loads(runner.state.list_jobs()[0]["payload_json"])
                self.assertTrue(payload["source_metadata"]["discovery_only"])
                self.assertEqual(payload["source_metadata"]["provider"], "remotejobs-org")
                count = runner.state.snapshot_count()
                # A stale membership from a previous bounded-feed version
                # must not hide legitimate feed updates during migration.
                feed_job = runner.state.list_jobs()[0]
                runner.state.db.execute(
                    "INSERT INTO source_membership(source_instance,job_id,missing_runs,last_seen_run,close_threshold) VALUES (?,?,?,?,?)",
                    (feed.instance_id, feed_job["job_id"], 0, "legacy-feed", 2),
                )
                runner.state.db.commit()
                change = runner.ingest_records(feed, [second])
                self.assertTrue(change.success)
                self.assertEqual(change.updated, 1)
                self.assertEqual(len(change.review_observations), 1)
                self.assertEqual(runner.state.snapshot_count(), count + 1)
                updated_payload = json.loads(runner.state.list_jobs()[0]["payload_json"])
                self.assertIn("Updated official public feed text", updated_payload["description"])
                skipped_once = runner.ingest_records(feed, [])
                skipped_twice = runner.ingest_records(feed, [])
                self.assertEqual((skipped_once.missing, skipped_once.closed), (0, 0))
                self.assertEqual((skipped_twice.missing, skipped_twice.closed), (0, 0))
                self.assertEqual(runner.state.list_jobs()[0]["status"], "active")
            finally:
                runner.close()

    def test_partial_public_adapters_never_close_jobs_from_omissions(self):
        from vacature_ingestion.adapters import ADAPTERS
        for adapter in ("publicfeeds", "himalayas", "jobicy", "jsonld",
                        "remoteok", "remotive", "weworkremotely"):
            with self.subTest(adapter=adapter):
                source = SourceSpec("test-public", "job_board", adapter,
                                    "some-source", max_jobs=500)
                self.assertFalse(ADAPTERS[adapter].is_complete_snapshot(source, []))

    def test_employer_ats_cap_does_not_count_as_full_snapshot(self):
        from vacature_ingestion.adapters import ADAPTERS
        role = {
            "id": 7, "title": "WP Developer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/7",
            "content": "Developer role",
        }
        full = SourceSpec("acme-greenhouse", "ats", "greenhouse", "acme", max_jobs=10)
        capped = SourceSpec("acme-greenhouse", "ats", "greenhouse", "acme", max_jobs=1)
        self.assertTrue(ADAPTERS["greenhouse"].is_complete_snapshot(full, [role]))
        self.assertFalse(ADAPTERS["greenhouse"].is_complete_snapshot(capped, [role]))
        with tempfile.TemporaryDirectory() as td:
            runner = IngestionRunner(Path(td) / "test.sqlite")
            try:
                first = runner.ingest_records(capped, [role])
                other = dict(role, id=8,
                             absolute_url="https://boards.greenhouse.io/acme/jobs/8")
                second = runner.ingest_records(capped, [other])
                self.assertTrue(first.success and second.success)
                self.assertEqual((second.missing, second.closed), (0, 0))
                self.assertEqual(len(runner.state.list_jobs()), 2)
                runner.ingest_records(full, [other])
                definitive = runner.ingest_records(full, [other])
                self.assertEqual(definitive.closed, 1)
            finally:
                runner.close()

    def test_partial_feed_cannot_overwrite_or_reopen_official_role(self):
        import json
        official = SourceSpec("acme-greenhouse", "ats", "greenhouse",
                              "acme", max_jobs=10)
        feed = SourceSpec("remotejobs-org", "job_board", "publicfeeds",
                          "remotejobs-org", max_jobs=10)
        url = "https://remotejobs.org/jobs/42"
        canonical = {
            "id": 42, "title": "WordPress Engineer",
            "absolute_url": url,
            "content": "<p>Employer-confirmed responsibilities.</p>",
        }
        external = {
            "id": 42, "title": "WordPress Engineer",
            "url": url, "description": "Short feed copy",
            "company_name": "Acme",
        }
        with tempfile.TemporaryDirectory() as td:
            runner = IngestionRunner(Path(td) / "test.sqlite")
            try:
                self.assertEqual(runner.ingest_records(official, [canonical]).new, 1)
                before = runner.state.list_jobs()[0]
                original = json.loads(before["payload_json"])
                count = runner.state.snapshot_count()

                # Simulate a stale membership left by the previous version.
                runner.state.db.execute(
                    "INSERT INTO source_membership(source_instance,job_id,missing_runs,last_seen_run,close_threshold) VALUES (?,?,?,?,?)",
                    (feed.instance_id, before["job_id"], 0, "legacy-run", 2),
                )
                runner.state.db.commit()

                observation = runner.ingest_records(feed, [external])
                self.assertEqual(observation.updated, 0)
                self.assertEqual(observation.review_observations, [])
                self.assertEqual(runner.state.snapshot_count(), count)
                self.assertEqual(json.loads(runner.state.list_jobs()[0]["payload_json"]), original)
                old_membership = runner.state.db.execute(
                    "SELECT COUNT(*) FROM source_membership WHERE source_instance=?",
                    (feed.instance_id,),
                ).fetchone()[0]
                self.assertEqual(old_membership, 0)

                runner.ingest_records(official, [])
                closed = runner.ingest_records(official, [])
                self.assertEqual(closed.closed, 1)
                self.assertEqual(runner.state.list_jobs()[0]["status"], "closed")

                # Even after closure, a stale third-party hit cannot revive it.
                repeated = runner.ingest_records(feed, [external])
                self.assertEqual(repeated.updated, 0)
                self.assertEqual(repeated.review_observations, [])
                self.assertEqual(runner.state.list_jobs()[0]["status"], "closed")
            finally:
                runner.close()

    def test_retired_google_adapter_is_not_registered(self):
        bad = SourceSpec("not-google-jobs", "discovery",
                         "serpapi_google", "worldwide")
        row = {
            "title": "WordPress Developer",
            "url": "https://jobs.ashbyhq.com/acme/42",
            "snippet": "Unverified snippet",
        }
        with tempfile.TemporaryDirectory() as td:
            runner = IngestionRunner(Path(td) / "state.sqlite")
            try:
                with self.assertRaises(ValueError):
                    runner.ingest_records(bad, [row])
                self.assertEqual(runner.state.list_jobs(), [])
                self.assertEqual(
                    runner.state.db.execute("SELECT COUNT(*) FROM source_runs").fetchone()[0],
                    0,
                )
            finally:
                runner.close()

    def test_empty_invalid_google_ingest_preserves_official_memberships(self):
        # An empty batch skips per-record validation. It must never be able
        # to impersonate an ATS source and clear its closure-tracking state.
        employer = SourceSpec("greenhouse", "ats", "greenhouse", "acme")
        invalid = SourceSpec("greenhouse", "discovery", "serpapi_google", "acme")
        original = {
            "id": 42, "title": "WordPress Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/42",
        }
        with tempfile.TemporaryDirectory() as td:
            runner = IngestionRunner(Path(td) / "state.sqlite")
            try:
                self.assertEqual(runner.ingest_records(employer, [original]).new, 1)
                rows_before = runner.state.run_rows()
                membership_before = [
                    tuple(row) for row in runner.state.db.execute(
                        "SELECT source_instance, job_id, missing_runs, close_threshold "
                        "FROM source_membership ORDER BY source_instance, job_id"
                    ).fetchall()
                ]
                self.assertEqual(len(membership_before), 1)
                with self.assertRaises(ValueError):
                    runner.ingest_records(invalid, [])
                membership_after = [
                    tuple(row) for row in runner.state.db.execute(
                        "SELECT source_instance, job_id, missing_runs, close_threshold "
                        "FROM source_membership ORDER BY source_instance, job_id"
                    ).fetchall()
                ]
                self.assertEqual(membership_after, membership_before)
                self.assertEqual(runner.state.run_rows(), rows_before)
                self.assertEqual(runner.state.list_jobs()[0]["status"], "active")
            finally:
                runner.close()

    def test_actions_use_immutable_full_commit_ids(self):
        root = Path(__file__).resolve().parents[2]
        paths = (
            root / ".github/workflows/ingestion-tests.yml",
        )
        for path in paths:
            for line in path.read_text(encoding="utf-8").splitlines():
                if "uses:" not in line:
                    continue
                action = line.split("uses:", 1)[1].split("#", 1)[0].strip()
                with self.subTest(workflow=path.name, action=action):
                    # GitHub-maintained CodeQL subactions are allowed, but must
                    # satisfy the same immutable full-commit pin requirement.
                    self.assertRegex(
                        action,
                        r"^(?:actions/[a-z-]+|github/codeql-action/(?:init|analyze))@[0-9a-f]{40}$",
                    )



if __name__ == "__main__":
    unittest.main()
