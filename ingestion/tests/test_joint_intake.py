import unittest
from vacature_ingestion.joint_intake import evaluate_routes,dry_run_lifecycle
class JointTests(unittest.TestCase):
 def test_cross_route_duplicate_and_marketplace(self):
  rows={"vps":[{"url":"https://wordpress.org/"},{"url":"https://upwork.com/job/1"}],
        "browser":[{"url":"https://wordpress.org/"},{"url":"https://example.org/jobs/1"}]}
  r=evaluate_routes(rows)
  self.assertEqual(r["vps"]["reasons"]["freelance_marketplace"],1)
  self.assertEqual(r["browser"]["reasons"]["duplicate_or_missing_url"],1)
  self.assertEqual(sum(len(x["verified"]) for x in r.values()),0)
 def test_dry_run_lifecycle_no_send(self):
  r=dry_run_lifecycle({"status":"verified"})
  self.assertEqual(r["packet"]["status"],"DRAFT_ONLY")
  self.assertFalse(r["send_allowed"])
  self.assertEqual(r["followup"]["status"],"SIMULATED_NOT_SCHEDULED")
  self.assertEqual(r["register_after"],"draft_prepared_local_only")

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]