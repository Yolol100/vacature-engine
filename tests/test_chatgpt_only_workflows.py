from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ManualOnlyWorkflowTests(unittest.TestCase):
    def test_offline_ci_only(self):
        workflows = ROOT / ".github" / "workflows"
        self.assertEqual(["ingestion-tests.yml", "one-pass-vacancy-review.yml"],
                         sorted(p.name for p in workflows.glob("*.yml")))
        ci = (workflows / "ingestion-tests.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", ci)
        self.assertIn("python -m scripts.run_offline_tests -s tests", ci)
        self.assertIn("python -m scripts.run_offline_tests -s ingestion/tests", ci)
        self.assertNotIn("schedule:", ci)
        self.assertNotIn("apps-script-regression", ci)
        public=(workflows/"one-pass-vacancy-review.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:",public)
        for value in ("schedule:","pull_request:","secrets.","contents: write"):
            self.assertNotIn(value,public)

    def test_offline_guard_fails_even_when_attempt_exception_is_caught(self):
        # Trigger a synthetic audit event rather than performing real DNS.
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "test_fixture.py").write_text(
                "import sys, unittest\n"
                "class Fixture(unittest.TestCase):\n"
                "    def test_attempt(self):\n"
                "        try:\n"
                "            sys.audit('socket.getaddrinfo', 'fixture.invalid', 443, 0, 0, 0)\n"
                "        except RuntimeError:\n"
                "            pass\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, "-m", "scripts.run_offline_tests", "-s", directory],
                cwd=ROOT, capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn("1 network attempts", result.stdout)

    def test_automated_scan_components_removed(self):
        for path in ("automation", "searxng", "ingestion/scheduled_worker.py",
                     "ingestion/public_report_guard.py", "ingestion/sources.public-snapshot.json"):
            self.assertFalse((ROOT / path).exists(), path)

    def test_manual_source_specs_retained(self):
        self.assertTrue((ROOT / "ingestion/source-specs.deploy.json").exists())
        self.assertTrue((ROOT / "ingestion/source-specs.google-optional.json").exists())
        self.assertIn("Vacature Register", (ROOT / "README.md").read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
