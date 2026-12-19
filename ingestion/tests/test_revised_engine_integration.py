import unittest
from datetime import date
from vacature_engine.simple import policy_from_config, eligibility

CONFIG = dict(vacancy_policy_revision='andrew-2026-12-19-v2', vacancy_allowed_employer_regions='world_bank_high_income', vacancy_income_classification_id='world_bank_fy2027', allowed_work_locations='NL', vacancy_require_verified_salary_for_final='FALSE', vacancy_browser_fallback_if_under_target='TRUE', min_monthly_salary_eur='0', max_posting_age_days='28', max_output_roles='5', min_output_score='0', min_core_fit='0', min_evidence_fit='0', allowed_listing_languages='en,nl', target_role_families='wordpress_ecosystem')
class RevisedEngineIntegration(unittest.TestCase):
 def test_config_opt_in(self):
  p=policy_from_config(CONFIG)
  self.assertTrue(p.revised_review_policy)
  self.assertEqual(p.max_posting_age_days,28)
 def test_marketplace_excluded(self):
  from vacature_ingestion.source_batch import is_marketplace
  for host in ('upwork.com','fiverr.com','freelancer.com'):
   self.assertTrue(is_marketplace('https://'+host+'/job'))
 def test_revised_gate_exclusions(self):
  p=policy_from_config(CONFIG)
  base=dict(title='Senior WordPress Developer',role_families=['wordpress_ecosystem'],posted_date='2026-12-10',fully_remote=True,geography_compatible=True,listing_language='en',application_language='en',required_languages=['en'],role_open=True,authenticity='verified',canonical_url='https://example.org/job',employer_country_code='NL',hiring_market='nl',employer_region_verified=True,hiring_market_verified=True,low_wage_targeted_offshore=False,geography_evidence_urls=['https://example.org/job'])
  cases=[('marketplace',{'canonical_url':'https://upwork.com/job'},'freelance_marketplace'),('too_low',{'clearly_too_low_wage':True},'clearly_too_low_wage'),('low_wage_country',{'low_wage_targeted_offshore':True},'low_wage_country_targeted'),('applied',{'already_applied':True},'already_applied'),('old',{'posted_date':'2026-11-20'},'older_than_max_age'),('missing_date',{'posted_date':None},'original_publication_date_required'),('not_remote',{'fully_remote':False},'not_remote')]
  for name,extra,reason in cases:
   with self.subTest(name=name):
    out=eligibility({**base,**extra},today=date(2026,12,19),policy=p)
    self.assertIn(reason,out['reasons'])
  ok=eligibility(base,today=date(2026,12,19),policy=p)
  self.assertTrue(ok['pass'],ok)
  self.assertIn('SALARY_UNKNOWN',ok['warnings'])

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]