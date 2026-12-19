import unittest
from vacature_ingestion.vacancy_review_policy import review_listing, dry_run_handoff

BASE = {"role_id":"fixture-1","official_role_url":"https://example.org/jobs/1","publication_date":"2026-12-10","publication_evidence":"official datePosted","remote_evidence":"Europe remote","netherlands_allowed":True,"wordpress_central":True,"apply_open":True,"source_official":True,"salary":None}
class PolicyTests(unittest.TestCase):
    def test_pass_salary_unknown_and_no_send(self):
        result=dry_run_handoff(BASE)
        self.assertEqual(result["decision"]["status"],"verified")
        self.assertEqual(result["decision"]["salary_status"],"SALARY_UNKNOWN")
        self.assertEqual(result["draft_packet"]["status"],"DRAFT_ONLY")
        self.assertFalse(result["send_allowed"])
        self.assertEqual(result["followup"]["status"],"SIMULATED")
    def test_marketplaces_excluded(self):
        for host in ("upwork.com","fiverr.com","freelancer.com","malt.com"):
            with self.subTest(host=host):
                self.assertEqual(review_listing({**BASE,"official_role_url":"https://"+host+"/job"})["reason"],"freelance_marketplace")
    def test_prior_applied(self):
        self.assertEqual(review_listing(BASE,{"fixture-1"})["reason"],"already_applied")
    def test_old(self):
        self.assertEqual(review_listing({**BASE,"publication_date":"2026-11-20"})["reason"],"outside_window")
    def test_nl_excluded(self):
        self.assertEqual(review_listing({**BASE,"netherlands_excluded":True})["reason"],"netherlands_excluded")
    def test_missing_date(self):
        self.assertEqual(review_listing({**BASE,"publication_date":None})["status"],"pending")
    def test_low_wage(self):
        self.assertEqual(review_listing({**BASE,"clearly_too_low_wage":True})["reason"],"clearly_too_low_wage")
    def test_low_wage_country(self):
        self.assertEqual(review_listing({**BASE,"target_low_wage_country":True})["reason"],"low_wage_country_targeted")
    def test_not_open(self):
        self.assertEqual(review_listing({**BASE,"apply_open":False})["status"],"pending")
    def test_not_official(self):
        self.assertEqual(review_listing({**BASE,"source_official":False})["status"],"pending")
    def test_not_nl_confirmed(self):
        self.assertEqual(review_listing({**BASE,"netherlands_allowed":False})["status"],"pending")
if __name__ == "__main__": unittest.main()

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]