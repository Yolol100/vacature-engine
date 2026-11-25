"""Offline review of the existing specialist evidence shape; no delivery."""
import unittest

from review.fast_path.alert_receipt_review import review_evidence


class ReviewEvidenceTests(unittest.TestCase):
    def test_verified_returns_only_the_existing_role_url(self):
        url = "https://jobs.ashbyhq.com/example/role-123"
        row = {"status": "verified", "engine_input": {"canonical_url": url, "private": "fixture"}}
        self.assertEqual(review_evidence(row), ("verified", url))
        self.assertEqual(review_evidence(row), ("verified", url))  # Pure; no state or dedupe.

    def test_pending_and_ineligible_do_not_expose_a_role_url(self):
        for status in ("pending", "ineligible"):
            with self.subTest(status=status):
                self.assertEqual(review_evidence({
                    "status": status, "engine_input": {"canonical_url": "not a result"},
                    "missing": ["fixture"],
                }), (status, None))

    def test_legacy_intents_and_unrecognized_statuses_are_not_assessments(self):
        for value in (None, False, "", "already_known", "verified_new", []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                review_evidence({"status": value})

    def test_invalid_verified_shape_is_not_forwarded(self):
        for value in (None, "unstructured", {}, {"canonical_url": " "}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                review_evidence({"status": "verified", "engine_input": value})

    def test_no_baseline_configuration_or_state_parameters(self):
        for bad in (None, "", 0, True):
            with self.subTest(initialize=bad), self.assertRaises(TypeError):
                review_evidence({"status": "verified"}, initialize=bad)

    def test_non_mapping_input_is_rejected(self):
        with self.assertRaises(ValueError):
            review_evidence(None)
