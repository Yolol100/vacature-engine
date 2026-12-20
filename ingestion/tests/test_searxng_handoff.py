"""Synthetic controller/worker handoff and staged source contract."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from test_current_discovery import config, plan, TODAY, URL
from vacature_ingestion.current_discovery import data_first_plan
from vacature_ingestion.searxng_handoff import collect, import_handoff, load, MAX_FILE_BYTES
from vacature_ingestion.registry_filter import filter_source_specs
from vacature_ingestion.source_batch import digest

SPECS = json.loads((Path(__file__).resolve().parents[1] / "source-specs.deploy.json").read_text())


class HandoffTests(unittest.TestCase):
    def test_collect_exact_public_queries_and_offline_import(self):
        p = plan()
        queries = [q["query"] for q in p["queries"]]
        with patch("vacature_ingestion.searxng_handoff.searxng_search", return_value={
            "status": "completed", "reason": "bounded_search_only", "queries": queries,
            "hits": [{"url": URL, "title": "WordPress Developer", "snippet": "Remote",
                      "verified": True, "employer": "not authority"}]
        }) as search:
            h = collect(p)
            search.assert_called_once_with(queries, 18080, ["bing"], timeout=8, min_interval=1.0)
        with patch("vacature_ingestion.searxng_handoff.searxng_search", side_effect=AssertionError("worker network")):
            r = import_handoff(p, h, registered_role_urls=[], prior_role_urls=[], seen_external_urls=[])
        self.assertEqual(r["verified_count"], 0)
        self.assertEqual(r["register_writes"], 0)
        self.assertEqual(r["controller_plan_sha256"], digest(p))
        self.assertEqual(len(r["queue"]), 1)

    def test_refuse_changed_plan_injected_private_query_and_hit_fields(self):
        p = plan()
        bad = copy.deepcopy(p)
        bad["queries"][0]["query"] = "private arbitrary query"
        with patch("vacature_ingestion.searxng_handoff.searxng_search") as s:
            with self.assertRaises(ValueError):
                collect(bad)
            s.assert_not_called()
        h = {"schema": "controller-searxng-handoff.v1", "plan_sha256": digest(p),
             "engine": "bing", "status": "completed", "reason": "fixture",
             "attempted_queries": [q["query"] for q in p["queries"]],
             "hits": [{"url": URL, "title": "WordPress Developer", "snippet": "remote", "verified": True}]}
        with self.assertRaises(ValueError):
            import_handoff(p,h,registered_role_urls=[],prior_role_urls=[],seen_external_urls=[])
        h["hits"][0].pop("verified")
        h["plan_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            import_handoff(p,h,registered_role_urls=[],prior_role_urls=[],seen_external_urls=[])

    def test_keep_explicit_foreign_remote_role_and_hold_non_wordpress(self):
        p = plan()
        h = {"schema": "controller-searxng-handoff.v1", "plan_sha256": digest(p),
             "engine": "bing", "status": "completed", "reason": "fixture",
             "attempted_queries": [q["query"] for q in p["queries"]],
             "hits": [
                 {"url": URL, "title": "WordPress Developer", "snippet": "Fully remote. Applicants must reside in Germany."},
                 {"url": URL + "/other", "title": "Accounting Assistant", "snippet": "Bookkeeping"},
             ]}
        r = import_handoff(p, h, registered_role_urls=[], prior_role_urls=[], seen_external_urls=[])
        self.assertEqual(len(r["queue"]), 1)
        self.assertEqual(r["queue"][0]["url"], URL)
        self.assertEqual(r["verified_count"], 0)
        self.assertEqual(len(r["held_discovery_only"]), 1)
        self.assertNotIn("explicit_non_nl_restriction_hint", str(r["held_discovery_only"]))

    def test_input_size_limit(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/"oversized.json"
            p.write_bytes(b" " * (MAX_FILE_BYTES + 1))
            with self.assertRaises(ValueError):
                load(p)

    def test_staged_catalog_four_without_silent_release(self):
        a = data_first_plan(config(), SPECS, today=TODAY)
        b = data_first_plan(config(), SPECS, today=TODAY, include_release_candidates=True)
        old = {x["task_id"] for x in a["tasks"]}
        added = [t for t in b["tasks"] if t["task_id"] not in old]
        self.assertEqual(len(a["tasks"]), 51)
        self.assertEqual(len(added), 4)
        self.assertEqual(len(b["tasks"]), 55)
        self.assertTrue(all(t["max_response_bytes"] == 1048576 and t["max_records"] == 1000 for t in added))
        self.assertEqual({urlsplit(t["base_url"]).hostname for t in added},
            {"apply.workable.com", "verdure.jobs.personio.de",
             "mtr-rechtsanwaltsgesellschaft-mbh.jobs.personio.de"})
        self.assertTrue(all(t["kind"] != "html" for t in added))
        staged = [s for s in SPECS if s.get("options",{}).get("release_candidate")]
        allowed, _ = filter_source_specs(staged, {"workable","personio"})
        self.assertEqual(allowed, [])
        with self.assertRaises(ValueError):
            data_first_plan(config(), SPECS[:-1], today=TODAY, include_release_candidates=True)