from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deployment" / "novacloud"))
import vacancy_broker


class ConnectorPlanRequestTests(unittest.TestCase):
    def request(self, **overrides):
        request = {
            "action": "connector_plan",
            "run_id": "a" * 32,
            "sha256": "b" * 64,
            "snapshot_json": "{}",
        }
        request.update(overrides)
        return request

    def test_compare_may_be_omitted_or_false_for_offline_plan(self):
        with patch.object(vacancy_broker, "validate_snapshot", return_value={}):
            self.assertEqual("connector_plan", vacancy_broker.validate(self.request()))
            self.assertEqual(
                "connector_plan",
                vacancy_broker.validate(self.request(compare=False)),
            )

    def test_compare_true_is_rejected(self):
        with patch.object(vacancy_broker, "validate_snapshot", return_value={}):
            with self.assertRaisesRegex(ValueError, "invalid_comparison_flag"):
                vacancy_broker.validate(self.request(compare=True))

    def test_unexpected_plan_fields_are_rejected(self):
        with patch.object(vacancy_broker, "validate_snapshot", return_value={}):
            with self.assertRaisesRegex(ValueError, "invalid_request"):
                vacancy_broker.validate(self.request(unexpected="value"))


if __name__ == "__main__":
    unittest.main()
