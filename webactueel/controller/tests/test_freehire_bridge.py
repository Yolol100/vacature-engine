import copy
import unittest
from unittest.mock import patch
from freehire_bridge import search_plan, import_pages, TERMS, specialist_review
from vacature_engine.current_search_policy import salary_monthly
from datetime import date

CONFIG={"policy_version":"current-high-income","vacancy_allowed_employer_regions":"world_bank_high_income",
        "vacancy_income_classification_id":"world_bank_fy2027","allowed_work_locations":"NL",
        "vacancy_require_verified_salary_for_final":"TRUE","vacancy_browser_fallback_if_under_target":"TRUE",
        "target_role_families":"wordpress_ecosystem","max_posting_age_days":"14","min_monthly_salary_eur":"3000"}
JOB={"public_slug":"wp-fixture-1","title":"WordPress developer","company":"Fixture only",
     "url":"https://example.org/jobs/wp-fixture-1","source":"fixture","external_id":"1",
     "description":"Build custom WordPress themes and plugins.","posted_at":"2026-12-12T00:00:00Z",
     "work_mode":"remote","countries":["NL"],"salary":{"min":48000,"currency":"EUR","period":"year"}}
def page(data,query="WordPress",**meta):
    return {"query":query,"response":{"data":data,"meta":{"offset":0,"limit":100,"total":len(data),**meta}}}
class BridgeTests(unittest.TestCase):
    def test_native_search_plan_and_no_salary_guess(self):
        p=search_plan(CONFIG)
        self.assertEqual(len(p["queries"]),len(TERMS))
        for q in p["queries"]:
            self.assertEqual(q["method"],"GET")
            self.assertEqual(q["path"],"/api/v1/jobs/search")
            self.assertEqual(q["params"]["regions"],"eu,global")
            self.assertNotIn("salary_min",q["params"])
        self.assertEqual(p["verified_count"],0)
    def test_missing_policy_fails_closed(self):
        for cfg in ({},dict(CONFIG,allowed_work_locations="US"),dict(CONFIG,max_posting_age_days="90")):
            with self.assertRaises(ValueError): search_plan(cfg)
    def test_discovery_cannot_verify_even_perfect_hints(self):
        r=import_pages([page([JOB])],CONFIG)
        self.assertEqual(r["verified_count"],0)
        item=r["candidates"][0]
        for key in ("original_publication_verified","remote_verified","salary_verified","final_score_authorized"):
            self.assertIs(item[key],False)
        self.assertEqual(item["verification_status"],"discovery_only")
    def test_native_search_salary_is_preserved_as_unverified_hint(self):
        raw=dict(JOB)
        raw.pop("salary")
        raw["enrichment"]={"salary_min":48000,"salary_max":60000,"salary_currency":"EUR","salary_period":"year","guaranteed_base_pay":True}
        r=import_pages([page([raw])],CONFIG)
        item=r["candidates"][0]
        self.assertEqual(item["provider_salary"],{"salary_min":48000,"salary_max":60000,"salary_currency":"EUR","salary_period":"year"})
        self.assertEqual(item["provider_salary_source"],"search_enrichment")
        self.assertFalse(item["salary_verified"])
        self.assertFalse(item["final_score_authorized"])
        self.assertEqual(r["verified_count"],0)
    def test_native_detail_salary_and_absent_hints(self):
        raw=dict(JOB,enrichment={"salary_min":1})
        item=import_pages([page([raw])],CONFIG)["candidates"][0]
        self.assertEqual(item["provider_salary"],JOB["salary"])
        self.assertEqual(item["provider_salary_source"],"detail_salary")
        for malformed in (None, [], "untrusted", {}):
            raw=dict(JOB,salary=None,enrichment=malformed)
            item=import_pages([page([raw])],CONFIG)["candidates"][0]
            self.assertIsNone(item["provider_salary"])
            self.assertIsNone(item["provider_salary_source"])
            self.assertFalse(item["salary_verified"])
    def test_exact_history_and_cross_query_dedupe(self):
        r=import_pages([page([JOB]),page([JOB],query="WooCommerce")],CONFIG)
        self.assertEqual(len(r["candidates"]),1)
        self.assertEqual(r["duplicate_observations"],1)
        r=import_pages([page([JOB])],CONFIG,excluded_history_urls=[JOB["url"]])
        self.assertEqual(r["excluded_history_observations"],1)
        self.assertEqual(r["candidates"],[])
    def test_different_role_same_title_is_not_duplicate(self):
        other=dict(JOB,public_slug="wp-fixture-2",external_id="2",url="https://example.org/jobs/wp-fixture-2")
        self.assertEqual(len(import_pages([page([JOB,other])],CONFIG)["candidates"]),2)
    def test_shared_generic_application_link_is_not_role_identity(self):
        first=dict(JOB,apply_url="https://example.org/careers")
        second=dict(JOB,public_slug="wp-fixture-2",external_id="2",url="https://example.org/jobs/wp-fixture-2",apply_url="https://example.org/careers")
        r=import_pages([page([first,second])],CONFIG,excluded_history_urls=["https://example.org/careers"])
        self.assertEqual(len(r["candidates"]),2)
        self.assertEqual(r["excluded_history_observations"],0)
    def test_unknown_end_does_not_claim_full_coverage(self):
        r=import_pages([page([JOB],total=1,total_is_lower_bound=True)],CONFIG)
        self.assertEqual(r["coverage_claim"],"partial")
        self.assertFalse(r["page_receipts"][0]["provider_terminal_hint"])
        self.assertTrue(r["page_receipts"][0]["unproven_end"])
    def test_ignored_filters_or_missing_urls_not_verified(self):
        unsafe=dict(JOB,url="https://localhost/private")
        r=import_pages([page([unsafe],ignored_params=["work_mode"])],CONFIG)
        self.assertEqual(r["candidates"][0]["provider_urls"],[])
        self.assertEqual(r["verified_count"],0)
        self.assertTrue(r["page_receipts"][0]["unproven_end"])
    def test_guest_redirect_is_navigation_only_not_employer_identity(self):
        redirect="https://freehire.me/api/v1/go/wp-fixture-1?src=web"
        guest=dict(JOB,url="",apply_url=redirect)
        r=import_pages([page([guest]),page([guest],query="WooCommerce")],CONFIG)
        self.assertEqual(r["duplicate_observations"],1)
        self.assertEqual(r["verified_count"],0)
        item=r["candidates"][0]
        self.assertEqual(item["provider_urls"],[])
        self.assertEqual(item["provider_navigation_urls"],[redirect])
        self.assertEqual(item["exact_role_url_hints"],[])
        self.assertIsNone(item["canonical_url_hint"])
        self.assertTrue(item["official_role_lookup_required"])
        self.assertTrue(item["history_check_pending"])
        self.assertFalse(item["final_score_authorized"])
        # A guest redirect cannot replace an independent history comparison.
        r=import_pages([page([guest])],CONFIG,excluded_history_urls=[JOB["url"],redirect])
        self.assertEqual(r["excluded_history_observations"],0)
        self.assertTrue(r["candidates"][0]["history_check_pending"])
    def test_hosted_links_in_any_field_are_not_canonical(self):
        for host in ("freehire.me","www.freehire.me","FREEHIRE.ME."):
            hosted="https://"+host+"/jobs/wp-fixture-1"
            item=import_pages([page([dict(JOB,url=hosted,source_url=hosted,apply_url=hosted)])],CONFIG)["candidates"][0]
            self.assertIsNone(item["canonical_url_hint"])
            self.assertTrue(item["official_role_lookup_required"])
    def test_native_origin_preserved_but_review_still_required(self):
        redirect="https://freehire.me/api/v1/go/wp-fixture-1?src=web"
        row=dict(JOB,apply_url=redirect)
        item=import_pages([page([row])],CONFIG)["candidates"][0]
        self.assertEqual(item["canonical_url_hint"],JOB["url"])
        self.assertEqual(item["provider_navigation_urls"],[redirect])
        self.assertFalse(item["official_role_lookup_required"])
        self.assertTrue(item["history_check_pending"])
        self.assertFalse(item["final_score_authorized"])
        self.assertEqual(import_pages([page([row])],CONFIG,excluded_history_urls=[JOB["url"]])["candidates"],[])
    def test_no_network(self):
        with patch("socket.socket",side_effect=AssertionError("network not allowed")):
            self.assertEqual(import_pages([page([JOB])],CONFIG)["verified_count"],0)
    def test_original_specialist_is_exact_callable(self):
        from vacature_ingestion.final_review import validate_assessment
        with patch("vacature_ingestion.final_review.validate_assessment",return_value={"status":"pending"}) as f:
            self.assertEqual(specialist_review("trusted fixture"),{"status":"pending"})
            f.assert_called_once_with("trusted fixture")
    def test_existing_salary_policy_rejects_estimate_and_accepts_fixture(self):
        proof={"guaranteed_base_pay":True,"amount_is_actual_contract":True,"source_url":"https://example.org/jobs/wp-fixture-1","lower_bound_amount":48000,"currency":"EUR","period":"year","eur_per_currency_unit":1}
        self.assertEqual(salary_monthly(proof,date(2026,12,14)),4000)
        self.assertIsNone(salary_monthly(dict(proof,guaranteed_base_pay=False),date(2026,12,14)))
