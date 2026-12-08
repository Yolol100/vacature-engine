import unittest
from datetime import date
from vacature_ingestion.review_triage import identities, triage
U="https://jobs.lever.co/example/12345678-1234-1234-1234-123456789012"
T=date(2026,12,8)
def row(url=U,**kw):
    return {"url":url,"title":"WordPress developer","employer":"Example",
            "salary_hint":"EUR 4000","location_hint":"Remote Netherlands",
            "provider_date":"2026-12-07",**kw}
class TestTriage(unittest.TestCase):
    def test_exact_ats_alias(self):
        r=triage([row()],[row(U+"/apply")],T)
        self.assertEqual(r["counts"]["excluded_exact_history"],1)
    def test_tracking_alias(self):
        self.assertEqual(identities(row(U+"?utm_source=api")),identities(row()))
    def test_no_generic_ats_suppression(self):
        self.assertFalse(identities(row("https://jobs.lever.co/example")))
    def test_other_role_same_employer(self):
        q=triage([row(U[:-1]+"3")],[row()],T)["queue"][0]
        self.assertEqual(q["status"],"pending_official_review")
        self.assertIn("possible_prior_role_requires_review",q["hints"])
    def test_exact_duplicates(self):
        r=triage([row(),row(U+"/apply")],[],T)
        self.assertEqual(r["counts"]["duplicate_exact_role"],1)
    def test_hint_not_hard_exclusion(self):
        r=triage([row(location_hint="US only",provider_date="2024-01-01")],[],T)
        self.assertEqual(r["queue"][0]["status"],"pending_official_review")
        self.assertFalse(r["queue"][0]["verified"])
    def test_never_confirm(self):
        r=triage([row(verified=True)],[],T)
        self.assertEqual(r["verified_count"],0)
        self.assertFalse(r["queue"][0]["verified"])
    def test_untrusted_url(self):
        self.assertFalse(identities(row("https://example.org/jobs/123?token=private")))
    def test_semantic_query_preserved(self):
        a=row("https://example.org/job?job=1")
        b=row("https://example.org/job?job=2")
        self.assertFalse(identities(a)&identities(b))
if __name__=="__main__":unittest.main()
