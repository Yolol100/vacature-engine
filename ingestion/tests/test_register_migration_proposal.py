import unittest
from vacature_engine.simple import policy_from_config
class MigrationProposalTests(unittest.TestCase):
 def test_new_revision_dry_run_only(self):
  config=dict(vacancy_policy_revision='andrew-2026-12-19-v2',vacancy_allowed_employer_regions='world_bank_high_income',vacancy_income_classification_id='world_bank_fy2027',allowed_work_locations='NL',vacancy_require_verified_salary_for_final='FALSE',vacancy_browser_fallback_if_under_target='TRUE',min_monthly_salary_eur='0',max_posting_age_days='28',max_output_roles='5',min_output_score='0',min_core_fit='0',min_evidence_fit='0',allowed_listing_languages='nl,en',target_role_families='wordpress_ecosystem')
  p=policy_from_config(config)
  self.assertEqual(p.max_posting_age_days,28)
  self.assertEqual(p.min_monthly_salary_eur,0)
  self.assertTrue(p.revised_review_policy)

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]