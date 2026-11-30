import json
import tempfile
import unittest
from pathlib import Path

from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.provider_chain import ORDER, advance
from vacature_ingestion.source_batch import routes_for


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
