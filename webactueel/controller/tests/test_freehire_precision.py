import hashlib
import json
import unittest
from unittest.mock import patch

from freehire_bridge import search_plan, import_pages, combine_discovery
from freehire_precision import (TITLE_QUERY, TITLE_ALIASES, MATERIAL_QUERY, EXACT_ACF_QUERY,
                                TARGETED_TERMS, exact_acf_phrase_match, role_url_keys, triage)
from test_freehire_bridge import CONFIG, JOB, page

def report(rows):
    value={"schema_version":"2.1","verified_count":0,"shortlist":[],"coverage_claim":"partial",
           "review_complete":False,"register_writes":0,"external_submissions":0,
           "active_source_ids":["greenhouse"],"sources":[{"source_id":"greenhouse","status":"checked_content"}],
           "candidate_discovery":rows}
    raw=json.dumps(value)
    return raw,hashlib.sha256(raw.encode()).hexdigest()

def direct(url,title="WordPress Developer",employer="Fixture only",text="Build custom WordPress themes."):
    return {"source_ids":["greenhouse"],"url":url,"title":title,"employer":employer,
            "listing_evidence":{"text":text,"provider_fields":{}}}

class PrecisionTests(unittest.TestCase):
    def test_targeted_profile_has_title_exact_phrase_material_and_broad_fallback(self):
        p=search_plan(CONFIG,profile="targeted")
        terms=[x["params"]["q"] for x in p["queries"]]
        self.assertEqual(terms,list(TARGETED_TERMS))
        self.assertEqual(terms[0],TITLE_QUERY)
        self.assertIn(TITLE_ALIASES,terms)
        self.assertIn(MATERIAL_QUERY,terms)
        self.assertIn(EXACT_ACF_QUERY,terms)
        self.assertNotIn("Advanced Custom Fields",terms)
        for term in ("WordPress","WooCommerce","Elementor","Gutenberg","ACF"):
            self.assertIn(term,terms)
        for q in p["queries"]:
            self.assertEqual(q["params"]["limit"],20)
            self.assertEqual(q["params"]["posted_within_days"],14)
            self.assertEqual(q["params"]["work_mode"],"remote")
            self.assertNotIn("salary_min",q["params"])
        self.assertEqual(p["per_query_record_cap"],100)
        self.assertEqual(p["verified_count"],0)
        self.assertEqual(p["coverage_claim"],"partial")
        for args in ({"profile":"arbitrary"},{"profile":"targeted","limit":21},{"profile":"targeted","offset":100}):
            with self.assertRaises(ValueError):
                search_plan(CONFIG,**args)
    def test_only_fixed_targeted_queries_import(self):
        for q in TARGETED_TERMS:
            self.assertEqual(import_pages([page([JOB],query=q)],CONFIG)["verified_count"],0)
        with self.assertRaises(ValueError):
            import_pages([page([JOB],query="title:anything")],CONFIG)
    def test_acf_quoted_query_is_locally_enforced_as_exact_phrase(self):
        title_match=dict(JOB,public_slug="acf-title",url="https://example.org/jobs/acf-title",
                         title="Advanced Custom Fields Developer",description="Build custom plugins.")
        body_match=dict(JOB,public_slug="acf-body",url="https://example.org/jobs/acf-body",
                        title="WordPress Engineer",description="<p>Maintain Advanced&nbsp;Custom Fields plugins.</p>")
        non_adjacent=dict(JOB,public_slug="acf-non-adjacent",url="https://example.org/jobs/acf-non-adjacent",
                          title="Advanced WordPress Custom Fields Engineer",description="Build websites.")
        split_fields=dict(JOB,public_slug="acf-split",url="https://example.org/jobs/acf-split",
                          title="Advanced",description="Custom Fields support.")
        exact=import_pages([page([title_match,body_match,non_adjacent,split_fields],query=EXACT_ACF_QUERY)],CONFIG)
        self.assertEqual({x["identity"] for x in exact["candidates"]},{"freehire:acf-title","freehire:acf-body"})
        self.assertEqual(exact["exact_phrase_rejected"],2)
        self.assertEqual(exact["verified_count"],0)
        broad=import_pages([page([non_adjacent],query=TITLE_QUERY)],CONFIG)
        self.assertEqual(len(broad["candidates"]),1)

    def test_company_profile_mentions_do_not_trigger_wordpress_role_or_acf_match(self):
        company_copy = (
            "<p>WP Engine empowers companies and agencies of all sizes to build, power, manage, "
            "and optimize their WordPress websites and applications with confidence.</p>"
            "<p>Serving 1.5 million customers, the company provides specialized platforms for WordPress "
            "and developer-centric tools like Local, Advanced Custom Fields, and more.</p>"
            "<h3>What’s cool about this job:</h3>"
            "<p>WP Engine is a growing tech company powering the WordPress and digital experience landscape "
            "with innovative solutions. We’re seeking a Senior FP&A Analyst.</p>"
            "<h3>Responsibilities</h3><p>Prepare monthly forecasts and financial models.</p>"
        )
        self.assertFalse(exact_acf_phrase_match("Senior FP&A Analyst", company_copy))
        self.assertEqual(triage("Senior FP&A Analyst", company_copy)["review_rank"], 2)
        real_role = "<h2>Responsibilities</h2><p>Build Advanced Custom Fields integrations for WordPress.</p>"
        self.assertTrue(exact_acf_phrase_match("Web Developer", real_role))

    def test_html_section_normalization_avoids_optional_and_company_noise(self):
        for text in ("<h2>About us</h2><p>Build WordPress sites.</p><h2>Responsibilities</h2><p>Prepare financial statements.</p>",
                     "<h2>Nice to have</h2><p>Build WordPress plugins.</p>",
                     "<script>Build WordPress plugins.</script><p>Maintain Kubernetes.</p>"):
            p=triage("FP&A Analyst",text)
            self.assertGreaterEqual(p["review_rank"],2)
            self.assertEqual(p["disposition"],"retain_for_local_review")
        self.assertEqual(triage("Web Developer","<h2>Responsibilities</h2><p>Maintain WordPress plugins.</p>")["review_rank"],1)
    def test_generic_wordpress_specialist_title_needs_material_technical_work(self):
        description = (
            "<h2>Responsibilities</h2>"
            "<p>Help build and maintain the company WordPress website.</p>"
            "<p>Plan and publish social media content.</p>"
        )
        self.assertEqual(
            triage("Digital and Social Media Specialist (WordPress)", description)["review_rank"],
            1,
        )
        self.assertEqual(
            triage("WordPress Specialist", "Coordinate stakeholder meetings.")["review_rank"],
            2,
        )

    def test_material_title_and_pay_signals_never_certify(self):
        p=triage("WP Engineer","<p>Salary: EUR 48,000 per year.</p>")
        self.assertEqual(p["review_rank"],0)
        self.assertTrue(p["salary_amount_hint"])
        self.assertFalse(p["salary_verified"])
        self.assertTrue(p["official_salary_check_required"])
        self.assertFalse(p["final_score_authorized"])
        self.assertEqual(triage("WordPress Sales Support Specialist","Build WordPress sites.")["review_rank"],3)
        self.assertEqual(triage("Shopify and WordPress Developer","Build WordPress sites.")["review_rank"],3)
    def test_exact_ats_aliases_and_separate_region_or_tenant(self):
        a=role_url_keys("https://boards.greenhouse.io/example/jobs/123?utm_source=feed")
        b=role_url_keys("https://job-boards.greenhouse.io/example/jobs/123/apply")
        self.assertTrue(set(a)&set(b))
        self.assertFalse(set(a)&set(role_url_keys("https://job-boards.eu.greenhouse.io/example/jobs/123")))
        self.assertFalse(set(a)&set(role_url_keys("https://job-boards.greenhouse.io/other/jobs/123")))
        self.assertFalse(role_url_keys("https://example.org/careers"))
        self.assertFalse(role_url_keys("https://example.org/apply"))
        apply_only=dict(JOB,url="",apply_url="https://job-boards.greenhouse.io/example/jobs/123/apply")
        self.assertEqual(import_pages([page([apply_only])],CONFIG)["candidates"][0]["exact_role_url_hints"],[apply_only["apply_url"]])
        self.assertFalse(role_url_keys("https://freehire.me/api/v1/go/example"))
    def test_transitive_identity_preserves_observations(self):
        a=dict(JOB,public_slug="a",url="https://boards.greenhouse.io/example/jobs/123")
        b=dict(JOB,public_slug="b",url="https://example.org/jobs/role-b")
        bridge=dict(JOB,public_slug="a",url=b["url"])
        r=import_pages([page([a,b,bridge])],CONFIG)
        self.assertEqual(len(r["candidates"]),1)
        self.assertEqual(r["duplicate_observations"],2)
        item=r["candidates"][0]
        self.assertEqual(item["observation_count"],3)
        self.assertEqual(len(item["related_observations"]),2)
        self.assertEqual(r["verified_count"],0)
    def test_bare_provider_id_does_not_merge_tenants(self):
        a=dict(JOB,public_slug="a",company="A",company_slug="a",url="")
        b=dict(JOB,public_slug="b",company="B",company_slug="b",url="")
        self.assertEqual(len(import_pages([page([a,b])],CONFIG)["candidates"]),2)
        a.pop("company_slug")
        b.pop("company_slug")
        self.assertEqual(len(import_pages([page([a,b])],CONFIG)["candidates"]),2)
    def test_history_uses_ats_alias_but_not_guest_navigation(self):
        a=dict(JOB,url="https://boards.greenhouse.io/example/jobs/123")
        r=import_pages([page([a])],CONFIG,excluded_history_urls=["https://job-boards.greenhouse.io/example/jobs/123/apply"])
        self.assertEqual(r["excluded_history_observations"],1)
        self.assertEqual(r["candidates"],[])
        a=dict(a,url="",apply_url="https://freehire.me/api/v1/go/a")
        r=import_pages([page([a])],CONFIG,excluded_history_urls=["https://job-boards.greenhouse.io/example/jobs/123/apply",a["apply_url"]])
        self.assertEqual(len(r["candidates"]),1)
        self.assertTrue(r["candidates"][0]["history_check_pending"])
    def test_combined_queue_one_exact_review_weak_duplicate_kept(self):
        first=dict(JOB,url="https://boards.greenhouse.io/example/jobs/123")
        guest=dict(JOB,public_slug="guest",external_id="guest",url="",apply_url="https://freehire.me/api/v1/go/guest")
        rows=[direct("https://job-boards.greenhouse.io/example/jobs/123/apply"),
              direct("https://job-boards.greenhouse.io/example/jobs/124")]
        raw,digest=report(rows)
        with patch("socket.socket",side_effect=AssertionError("no network")):
            r=combine_discovery([page([first,guest])],CONFIG,registered_report_json=raw,registered_report_sha256=digest)
        self.assertEqual(r["registered_discovery"]["candidate_discovery"],rows)
        self.assertEqual(len(r["cross_source_url_hints"]),1)
        q=r["review_queue"]
        self.assertEqual(q["observation_count"],4)
        self.assertEqual(q["exact_identity_groups"],3)
        self.assertEqual(q["duplicate_review_observations"],1)
        self.assertEqual(len(q["possible_same_employer_title"]),1)
        self.assertEqual(len(q["possible_same_employer_title"][0]),3)
        self.assertEqual(q["verified_count"],0)
    def test_direct_history_not_dropped_and_salary_never_authorized(self):
        rows=[direct("https://job-boards.greenhouse.io/example/jobs/123/apply")]
        raw,digest=report(rows)
        r=combine_discovery([page([])],CONFIG,registered_report_json=raw,registered_report_sha256=digest,
                            excluded_history_urls=["https://boards.greenhouse.io/example/jobs/123"])
        self.assertEqual(r["registered_discovery"]["candidate_discovery"],rows)
        q=r["review_queue"]["groups"][0]
        self.assertTrue(q["history_url_match"])
        self.assertEqual(q["next_action"],"check_history_locally")
        self.assertFalse(q["final_score_authorized"])

if __name__=="__main__":
    unittest.main()