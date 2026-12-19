import unittest
from vacature_ingestion.secure_handoff_mock import verify_mock
TOKEN="synthetic-local-test-token-not-a-credential"
BODY=dict(run_id="a"*32,report_sha256="b"*64,review_complete=True,verified_count=2)
class MockTests(unittest.TestCase):
 def test_unauthenticated(self): self.assertEqual(verify_mock({},BODY,TOKEN)["reason"],"unauthenticated")
 def test_authenticated_dry_run(self):
  x=verify_mock({"X-Vacancy-Review-Token":TOKEN},BODY,TOKEN)
  self.assertEqual(x["status"],"accepted_dry_run");self.assertTrue(x["trigger_search"]);self.assertFalse(x["send"])
 def test_bad_receipt(self):
  self.assertEqual(verify_mock({"X-Vacancy-Review-Token":TOKEN},{**BODY,"report_sha256":"x"},TOKEN)["reason"],"invalid_report_hash")
 def test_unfinished(self):
  self.assertEqual(verify_mock({"X-Vacancy-Review-Token":TOKEN},{**BODY,"review_complete":False},TOKEN)["reason"],"unfinished_review")

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]