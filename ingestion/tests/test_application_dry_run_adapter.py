import unittest
from vacature_ingestion.application_dry_run_adapter import prepare

BASE = dict(role_id='synthetic-a',official_role_url='https://example.org/jobs/wordpress',publication_date='2026-12-10',publication_evidence='official datePosted',remote_evidence='Netherlands fully remote',netherlands_allowed=True,wordpress_central=True,apply_open=True,source_official=True,salary=None)
class AssessmentToApplicationTests(unittest.TestCase):
 def test_case_a_draft_only_and_followup(self):
  r=prepare(BASE)
  self.assertEqual(r['assessment']['status'],'verified')
  self.assertEqual(r['assessment']['salary_status'],'SALARY_UNKNOWN')
  self.assertEqual(r['status'],'DRAFT_ONLY')
  self.assertEqual(r['register_before'],'verified')
  self.assertEqual(r['register_after'],'draft_prepared_local_only')
  self.assertFalse(r['send_allowed'])
  self.assertEqual(r['packet']['status'],'DRAFT_ONLY')
  self.assertEqual(r['followup']['status'],'SIMULATED_NOT_SCHEDULED')
  self.assertFalse(r['application_assistant_contract']['real_vacancy_transmission_allowed'])
 def test_case_b_real_candidate_unverified(self):
  r=prepare({**BASE,'publication_date':None,'publication_evidence':None})
  self.assertEqual(r['status'],'HOLD')
  self.assertIsNone(r['packet'])
  self.assertIsNone(r['application_assistant_contract'])
 def test_case_c_marketplace_and_low_wage(self):
  for change in ({'official_role_url':'https://upwork.com/jobs/test'},{'clearly_too_low_wage':True},{'target_low_wage_country':True}):
   with self.subTest(change=change):
    r=prepare({**BASE,**change})
    self.assertEqual(r['status'],'HOLD')
    self.assertIsNone(r['packet'])
 def test_duplicate(self):
  self.assertEqual(prepare(BASE,prior_ids={'synthetic-a'})['status'],'HOLD')

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]