import json
import tempfile
import unittest
from pathlib import Path

from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.provider_chain import ORDER, advance
from vacature_ingestion.source_batch import routes_for, run_batch
from vacature_ingestion.registry_filter import filter_source_specs
from vacature_ingestion.source_coverage import build_source_coverage
from vacature_ingestion.source_contract import RETIRED_SOURCE_IDS


class RetiredRoutesTests(unittest.TestCase):
    def test_order_excludes_google_and_searxng(self):
        self.assertEqual(ORDER, ("exa", "chatgpt_web_browser", "direct_sources", "local_index"))
        self.assertFalse({"google", "searxng", "serpapi_google"} & set(ORDER))

    def test_retired_adapter_is_not_registered_or_shipped(self):
        self.assertNotIn("serpapi_google", ADAPTERS)
        root = Path(__file__).resolve().parents[1]
        self.assertFalse((root / "source-specs.google-optional.json").exists())
        manifest = json.loads((root / "RELEASE-MANIFEST.json").read_text(encoding="utf-8"))
        self.assertNotIn("serpapi_google", manifest["adapters"])

    def test_all_retired_ids_excluded_from_cli_and_direct_routes(self):
        rows = [
            dict(source_id=sid, source_name=sid, status="active",
                 source_type="discovery", access_mode="public_web",
                 base_url="https://example.org/jobs")
            for sid in sorted(RETIRED_SOURCE_IDS)
        ]
        rows.append(dict(source_id="greenhouse", source_name="Greenhouse",
                         status="active", source_type="ats",
                         access_mode="official_ats",
                         base_url="https://job-boards.greenhouse.io/"))
        specs = [
            dict(source_id=sid, adapter="greenhouse", account="acme")
            for sid in RETIRED_SOURCE_IDS
        ] + [
            dict(source_id="greenhouse", adapter="serpapi_google", account="acme"),
            dict(source_id="greenhouse", adapter="greenhouse", account="acme",
                 options={"registry_source_id":"searxng"}),
        ]
        ids = {x["source_id"] for x in rows}
        accepted, blocked = filter_source_specs(specs, ids)
        self.assertEqual(accepted, [])
        self.assertEqual(len(blocked), len(specs))
        self.assertTrue(all(x["reason"] == "retired_provider" for x in blocked))
        routing = build_source_coverage(specs, rows)
        self.assertEqual(routing["execution_counts"]["retired_provider"], 3)
        self.assertEqual([x["source_id"] for x in routing["live_web_queue"]], ["greenhouse"])
        policy = {"max_posting_age_days":"7", "target_role_families":"wordpress_ecosystem"}
        plan = routes_for(rows, specs, policy)
        self.assertEqual(plan["tasks"], [])
        for row in plan["sources"]:
            if row["source_id"] in RETIRED_SOURCE_IDS:
                self.assertEqual(row["reason"], "retired_provider")
        with tempfile.TemporaryDirectory() as tmp:
            from unittest.mock import Mock
            reader = Mock()
            plan["tasks"] = [{"source_ids":["searxng"]}]
            with self.assertRaisesRegex(ValueError,"Retired search source"):
                run_batch(plan, Path(tmp)/"state.json", reader=reader)
            reader.get.assert_not_called()

    def test_google_register_row_is_retained_but_never_requested(self):
        rows = [dict(source_id="google-jobs", source_name="Google",
                     base_url="https://www.google.com/search",
                     source_type="discovery", access_mode="public_web",
                     status="active")]
        plan = routes_for(rows, [], {
            "max_posting_age_days":"7", "min_monthly_salary_eur":"3000",
            "target_role_families":"wordpress_ecosystem",
            "excluded_providers":[],
        })
        with tempfile.TemporaryDirectory() as tmp:
            state = advance(plan, tmp, ["WordPress Developer"],
                            wait_external=False,
                            excluded=["exa","google","searxng",
                                      "chatgpt_web_browser","local_index"],
                            direct_batches=1)
            self.assertEqual([x["provider"] for x in state["stages"]], list(ORDER))
            report = json.loads((Path(tmp) / "coverage_report.json").read_text())
            self.assertEqual([x["provider"] for x in report["discovery_stages"]],
                             ["exa", "chatgpt_web_browser"])
            self.assertNotIn("google", [x["provider"] for x in report["discovery_stages"]])


if __name__ == "__main__":
    unittest.main()
