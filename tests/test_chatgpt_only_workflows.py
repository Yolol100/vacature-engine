from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ManualOnlyWorkflowTests(unittest.TestCase):
    def test_offline_ci_only(self):
        workflows = ROOT / ".github" / "workflows"
        self.assertEqual(["ingestion-tests.yml"],
                         sorted(p.name for p in workflows.glob("*.yml")))
        ci = (workflows / "ingestion-tests.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", ci)
        self.assertIn("python -m unittest discover", ci)
        self.assertNotIn("schedule:", ci)
        self.assertNotIn("apps-script-regression", ci)

    def test_automated_scan_components_removed(self):
        for path in ("automation", "searxng", "ingestion/scheduled_worker.py",
                     "ingestion/public_report_guard.py", "ingestion/sources.public-snapshot.json"):
            self.assertFalse((ROOT / path).exists(), path)

    def test_manual_source_specs_retained(self):
        self.assertTrue((ROOT / "ingestion/source-specs.deploy.json").exists())
        self.assertFalse((ROOT / "ingestion/source-specs.google-optional.json").exists())
        self.assertIn("Vacature Register", (ROOT / "README.md").read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
