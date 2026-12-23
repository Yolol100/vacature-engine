import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "deployment" / "novacloud" / "regenerate_v4_policy.py"
SPEC = importlib.util.spec_from_file_location("regenerate_v4_policy", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class V4RegenerationTests(unittest.TestCase):
    def test_policy_is_exact_v4(self):
        self.assertEqual(MODULE.POLICY["min_monthly_salary_eur"], "2500")
        self.assertEqual(MODULE.POLICY["max_posting_age_days"], "14")
        self.assertEqual(MODULE.POLICY["max_output_roles"], "5")
        self.assertEqual(MODULE.POLICY["vacancy_policy_revision"], "andrew-2026-12-23-v4")
        self.assertEqual(MODULE.POLICY["vacancy_income_classification_id"], "world_bank_fy2027")

    def test_updates_only_unique_policy_dictionary(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "run-flow.py"
            path.write_text("CONFIG = {'policy_version': 'old', 'max_posting_age_days': '14', "
                            "'min_monthly_salary_eur': '3000', 'target_role_families': 'wordpress_ecosystem', "
                            "'allowed_listing_languages': 'nl,en'}\nOTHER = 42\n", encoding="utf-8")
            config = MODULE.update_run_flow(path)
            self.assertEqual(config["min_monthly_salary_eur"], "2500")
            self.assertEqual(config["max_posting_age_days"], "14")
            self.assertIn("OTHER = 42", path.read_text(encoding="utf-8"))

    def test_ambiguous_config_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "run-flow.py"
            config = "{'policy_version':'old','max_posting_age_days':'14','min_monthly_salary_eur':'3000'," \
                     "'target_role_families':'wordpress_ecosystem','allowed_listing_languages':'nl,en'}"
            path.write_text("A = " + config + "\nB = " + config + "\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "not_unique"):
                MODULE.update_run_flow(path)

if __name__ == "__main__":
    unittest.main()
