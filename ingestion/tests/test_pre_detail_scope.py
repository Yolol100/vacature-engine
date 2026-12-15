"""Test the shared material WordPress gate before the detail callback."""
import copy
import tempfile
import unittest

from vacature_ingestion.current_discovery import (
    prepare_registered_review, registered_scan_with_review,
)
from vacature_ingestion.role_scope import imported_scope_review
from vacature_ingestion.source_batch import task_url
from test_imported_review import imported_report, prepare, setup_plan, TODAY, CLAIM
from test_current_discovery import config
from test_source_batch import FixtureReader

def row(i,title,description):
    return {"id":i,"title":title,"company":"FixtureCo",
            "absolute_url":f"https://boards.greenhouse.io/fixture/jobs/{i}",
            "content":description,"first_published":TODAY.isoformat()}

# Independently constructed adversarial fixtures, not captured live vacancies.
CASES = [
    ("WordPress Developer", "", "detail_candidate"),
    ("QA - WordPress Plugin Tester", "Test new plugins.", "detail_candidate"),
    ("Full Stack Engineer", "Responsibilities: Maintain WordPress websites and develop custom PHP plugins.", "detail_candidate"),
    ("Web Developer", "Hands-on experience running WordPress in production: themes, plugins and core updates.", "detail_candidate"),
    ("CMS Editor", "Maintain WordPress websites and publish accessible content.", "detail_candidate"),
    ("Technical Support Specialist", "Troubleshoot WordPress hosting and plugin errors.", "detail_candidate"),
    ("Web Developer", "Experience with CMS platforms such as WordPress or Drupal.", "held_scope_review"),
    ("Java Developer", "Experience with WordPress, AEM or similar CMS platforms.", "held_scope_review"),
    ("Learning Programs Specialist", "Experience with WordPress; Adobe Creative Cloud, e-learning.", "held_scope_review"),
    ("Engineering Manager", "Our products include WordPress plugins.", "held_scope_review"),
    ("Software Engineer", "Nice to have:\nWordPress plugin development.", "held_scope_review"),
    ("Growth Marketing Specialist", "Hands-on experience building pages in a modern CMS like Contentful, WordPress or Webflow.", "held_scope_review"),
    ("Shopify and WordPress Developer", "Build WordPress themes.", "excluded_import_scope"),
    ("Account Executive", "Our customers include WordPress agencies.", "excluded_import_scope"),
    ("WordPress Sales Support Specialist", "Promote WordPress plugins and manage sales-related communications.", "excluded_import_scope"),
    ("Web Developer", "", "held_scope_review"),
    ("Java Developer", "About us:\nWe develop WordPress plugins.\nResponsibilities:\nMaintain Java services.", "held_scope_review"),
    ("Full Stack Engineer", "About us:\nWe develop WordPress plugins.\nResponsibilities:\nMaintain WordPress sites.", "detail_candidate"),
    ("Web Developer", "We do not develop WordPress sites.", "held_scope_review"),
    ("Web Developer", "Preferred: experience with WordPress.\nResponsibilities:\nBuild WordPress sites.", "detail_candidate"),
    ("Web Developer", "We build Shopify stores. WordPress migration experience is optional.", "held_scope_review"),
    ("Business Developer", "Build a partner channel with WordPress agencies.", "excluded_import_scope"),
    ("Business Developer & WordPress Engineer", "Develop WordPress themes.", "detail_candidate"),
    ("Web Engineer", "About us:\nWe build apps.\nWhat you will do:\nMaintain WordPress websites.", "detail_candidate"),
    ("Web Engineer", "About us:\nWe build apps.\nWhat you'll do:\nMaintain WordPress websites.", "detail_candidate"),
    ("Web Engineer", "About us:\nWe build WordPress websites.\nWhat you will do:\nMaintain Java services.", "held_scope_review"),
    ("Webontwikkelaar", "Over ons:\nWij maken apps.\nWat ga je doen:\nOnderhouden WordPress websites.", "detail_candidate"),
    ("Webbouwer", "Jouw verantwoordelijkheden:\nBouw WooCommerce webshops.", "detail_candidate"),
    ("Webontwikkelaar", "Functieomschrijving:\nOntwerp Elementor webpagina's.", "detail_candidate"),
    ("CMS Editor", "Beheren WordPress webinhoud.", "detail_candidate"),
    ("Webbouwer", "Bouw geen WooCommerce webshops.", "held_scope_review"),
    ("Webbouwer", "Werk met Drupal of WordPress.", "held_scope_review"),
]

class PreDetailScopeTests(unittest.TestCase):
    def test_scope_matrix(self):
        for title,body,expected in CASES:
            with self.subTest(title=title,body=body):
                out=imported_scope_review(title,body,"provided_text" if body else "missing")
                self.assertEqual(out["disposition"],expected)
                self.assertEqual(out["automatic_detail_candidate"],expected=="detail_candidate")
                self.assertFalse(out["final_scope_verified"])

    def test_dutch_and_content_role_titles_survive_acquisition_and_triage(self):
        records = [
            row(1, "Webontwikkelaar", "Bouw WooCommerce webshops."),
            row(2, "Webbouwer", "Ontwerp Elementor webpagina's."),
            row(3, "Webredacteur", "Beheren WordPress webinhoud."),
            row(4, "CMS Editor", "Maintain WordPress websites."),
            row(5, "Webontwikkelaar", "Build Drupal sites."),
            row(6, "Webbouwer", "Bouw geen WooCommerce webshops."),
        ]
        report = imported_report(records)
        self.assertEqual(len(report["candidate_discovery"]), 5)
        result = prepare(report)
        self.assertEqual({c["title"] for c in result["queue"]},
                         {"Webontwikkelaar", "Webbouwer", "Webredacteur", "CMS Editor"})
        self.assertEqual(result["counts"]["scope_deferred"], 1)
        self.assertEqual(result["verified_count"], 0)
        self.assertTrue(all(c["verification_status"] == "discovery_only" for c in result["queue"]))

    def test_held_entries_preserved_and_not_matched(self):
        records=[row(1,"WordPress Developer","Requirements:\nPHP experience required."),
                 row(2,"Java Developer","Experience with WordPress or Drupal."),
                 row(3,"Shopify and WordPress Developer","Build WordPress themes.")]
        report=imported_report(records)
        self.assertEqual(len(report["candidate_discovery"]),3)
        snapshot=copy.deepcopy(report)
        out=prepare(report)
        self.assertEqual(len(out["queue"]),1)
        self.assertEqual(out["counts"]["scope_deferred"],1)
        self.assertEqual(out["counts"]["scope_excluded"],1)
        self.assertEqual(len(out["held_scope"]),2)
        self.assertEqual(report,snapshot)
        self.assertEqual(out["verified_count"],0)
        self.assertEqual(out["network_requests"],0)
        self.assertTrue(all("technical_requirement_review" not in x for x in out["held_scope"]))

    def test_forged_provider_verdict_cannot_bypass_scope(self):
        report=imported_report([row(1,"Java Developer","Experience with WordPress or Drupal.")])
        c=report["candidate_discovery"][0]
        c["review_needs"]["scope_review"]["automatic_detail_candidate"]=True
        c["review_needs"]["scope_review"]["disposition"]="detail_candidate"
        result=prepare(report)
        self.assertEqual(result["queue"],[])
        self.assertEqual(result["counts"]["scope_deferred"],1)

    def test_both_callback_routes_skip_unrelated_imports(self):
        p=setup_plan()
        t,=p["tasks"]
        raw={"jobs":[row(1,"WordPress Developer","PHP experience required."),
                     row(2,"Java Developer","Experience with WordPress or Drupal."),
                     row(3,"Shopify and WordPress Developer","Build WordPress themes.")]}
        for private in (None,{"candidate_evidence":[CLAIM],"config":config(),"today":TODAY}):
            with self.subTest(private=private is not None), tempfile.TemporaryDirectory() as td:
                reader=FixtureReader({task_url(t,{"page":1,"cursor":None}):raw})
                visited=[]
                report,log=registered_scan_with_review(p,td,review_candidate=lambda c:visited.append(c["url"]),
                    prior_role_urls=[],private_review_context=private,batches=1,batch_size=8,reader=reader)
                self.assertEqual(len(reader.urls),1)
                self.assertEqual(len(report["candidate_discovery"]),3)
                self.assertEqual(len(visited),1)
                self.assertEqual(log["skipped"]["scope_excluded"],1)
                self.assertEqual(log["skipped"]["scope_deferred"],1)
                self.assertEqual(report["verified_count"],0)

    def test_incomplete_generic_description_is_held_not_rejected(self):
        for status in ("missing","truncated","summary_only"):
            scope=imported_scope_review("Software Engineer","WordPress experience." if status!="missing" else "",status)
            self.assertEqual(scope["disposition"],"held_scope_review")

if __name__=="__main__":
    unittest.main()
