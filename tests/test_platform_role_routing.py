from datetime import date
import unittest

from scripts.one_pass_vacancies import _role_hints, screen_review_candidates
from test_one_pass_vacancies import CONFIG, observation, tables
from vacature_engine.simple import policy_from_config


class PlatformRoleRouting(unittest.TestCase):
    def test_precise_platform_titles_route_to_provisional_website_review(self):
        expected_routes = {
            "Shopify Developer": "web_design_development",
            "Shopify Theme Developer": "web_design_development",
            "Senior Shopify Storefront Developer": "web_design_development",
            "Webflow Developer": "web_design_development",
            "Framer Website Developer": "web_design_development",
            "Framer Developer": "web_design_development",
            "Ecommerce UI/UX Designer": "web_design_development",
            "WordPress Developer": "wordpress_ecosystem",
        }
        rows = [{**observation(f"https://jobs.ashbyhq.com/route-fixture/role-{i}", title),
                 "employer": "Platform Fixture"}
                for i, title in enumerate(expected_routes)]
        result, counts = screen_review_candidates(rows, tables(), policy_from_config(CONFIG),
                                                  today=date(2026, 11, 25))
        self.assertEqual(counts["off_target"], 0)
        self.assertEqual({x["title"]: x["role_family_hints"] for x in result},
                         {title: [family] for title, family in expected_routes.items()})
        self.assertTrue(all(x["status"] == "unverified_review_only" and
                            "original_publication_date" in x["still_to_verify"] for x in result))

    def test_brand_alone_does_not_qualify_business_app_or_advocacy_roles(self):
        policy = policy_from_config(CONFIG)
        for title in ("Shopify Account Manager", "Shopify App Developer", "Shopify Developer Advocate",
                      "Webflow Recruiter", "Shopify+ Operations Manager", "Shopify Developers Community"):
            with self.subTest(title=title):
                self.assertEqual(_role_hints({"title": title, "source_type": "ats",
                                             "description": "Shopify theme builds and web design"}, policy), [])

    def test_platform_alias_does_not_override_role_policy_or_non_remote_gate(self):
        narrow = policy_from_config({**CONFIG, "target_role_families": "wordpress_ecosystem"})
        self.assertEqual(_role_hints({"title": "Shopify Theme Developer"}, narrow), [])
        row = observation("https://jobs.ashbyhq.com/route-fixture/onsite", "Shopify Theme Developer", remote=False)
        result, counts = screen_review_candidates([row], tables(), policy_from_config(CONFIG),
                                                  today=date(2026, 11, 25))
        self.assertEqual(result, [])
        self.assertEqual(counts["explicit_mismatch"], 1)
