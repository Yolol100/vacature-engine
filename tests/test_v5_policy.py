"""Selected 30-day EUR 2500 policy; synthetic fixtures and no network."""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch

from vacature_engine.current_search_policy import V5_PROFILE, V5_POLICY_REVISION
from vacature_engine.simple import eligibility, policy_from_config, top_vacancies
from vacature_ingestion.current_discovery import data_first_plan
from test_strict_v2_policy import STRICT
from test_v4_policy import V4
from test_direct_employer_review import direct_fixture, run
from test_verified_ranking_flow import TODAY
from vacature_ingestion.final_review import assessment_context
from test_connector_task_snapshot import TASK_MODULE, payload
from test_v4_regeneration_script import MODULE as REGEN

CONFIG = {**STRICT, **V5_PROFILE}


def plan(cfg):
    return data_first_plan(cfg, json.loads(Path("ingestion/source-specs.deploy.json").read_text()),
                           bindings=[], today=TODAY)


class V5PolicyTests(unittest.TestCase):
    def test_exact_profile_and_identical_route_descriptors(self):
        p = policy_from_config(CONFIG)
        self.assertTrue(p.v5)
        self.assertFalse(p.remote_general)
        self.assertFalse(p.conditional_salary_exception)
        first = plan(V5_PROFILE)
        old = plan(STRICT)
        self.assertEqual(first["current_search_policy"], {"target": 5, "max_age": 30, "salary_floor_eur": 2500})
        self.assertEqual(first["tasks"], old["tasks"])
        self.assertEqual(first["sources"], old["sources"])
        self.assertEqual(len(first["sources"]), 31)
        self.assertEqual(len(first["tasks"]), 51)
        self.assertEqual(len({urlsplit(t["base_url"]).hostname for t in first["tasks"]}), 21)
        self.assertEqual(first["plan_sha256"], plan(V5_PROFILE)["plan_sha256"])
        self.assertNotEqual(first["plan_sha256"], old["plan_sha256"])

    def test_partial_or_weakened_profile_fails_closed(self):
        for k, v in (("policy_version", "andrew-2026-12-19-v2"),
                     ("vacancy_policy_revision", "andrew-2026-12-23-v4"),
                     ("vacancy_salary_qualification", "unknown"),
                     ("min_monthly_salary_eur", "2499"),
                     ("max_posting_age_days", "31"),
                     ("max_posting_age_days", "14"),
                     ("allowed_work_locations", "REMOTE_GENERAL"),
                     ("vacancy_allowed_employer_regions", "high_income_europe_americas"),
                     ("vacancy_search_stop_when_target_verified", "TRUE"),
                     ("vacancy_require_verified_salary_for_final", "FALSE"),
                     ("max_output_roles", "6")):
            for f in (policy_from_config, plan):
                with self.subTest(field=k, entry=f.__name__), self.assertRaises(ValueError):
                    f({**CONFIG, k: v})
        broken = dict(CONFIG)
        broken.pop("vacancy_salary_qualification")
        with self.assertRaises(ValueError):
            policy_from_config(broken)

    def test_snapshot_requires_both_revision_and_salary_fields(self):
        rid, raw, sha = payload(V5_PROFILE)
        self.assertEqual(TASK_MODULE.validate_snapshot(raw, sha, rid)["config"], V5_PROFILE)
        for key in ("vacancy_policy_revision", "vacancy_salary_qualification"):
            cfg = dict(V5_PROFILE)
            del cfg[key]
            rid, raw, sha = payload(cfg)
            with self.assertRaises(ValueError):
                TASK_MODULE.validate_snapshot(raw, sha, rid)
        self.assertEqual(TASK_MODULE.ACTIVE_POLICY_REVISION, V5_POLICY_REVISION)

    def test_active_scan_rejects_historical_policy_before_engine_or_network(self):
        rid, raw, sha = payload({k:v for k,v in STRICT.items() if k in TASK_MODULE.CONFIG_KEYS
                                or k in {"vacancy_policy_revision","vacancy_salary_qualification"}})
        with patch.object(TASK_MODULE,"connector_engine_ready",return_value=True):
            with self.assertRaisesRegex(ValueError,"inactive_search_policy"):
                TASK_MODULE.execute("scan",TASK_MODULE.ACTIVE_REVISION,rid,sha,raw)

    def test_regeneration_preflight_requires_real_fresh_controller_snapshot(self):
        rid, raw, sha = payload(V5_PROFILE)
        self.assertEqual(REGEN.validate_selected_snapshot(raw,V5_PROFILE)["run_id"],rid)
        stale = json.loads(raw)
        stale["issued_at"] = "2026-01-01T00:00:00+00:00"
        with self.assertRaisesRegex(RuntimeError,"fresh_controller_snapshot_required"):
            REGEN.validate_selected_snapshot(json.dumps(stale).encode(),V5_PROFILE)
        for cfg in ({}, {**V5_PROFILE,"max_posting_age_days":"14"}):
            invalid = json.loads(raw); invalid["config"]=cfg
            with self.assertRaises(RuntimeError):
                REGEN.validate_selected_snapshot(json.dumps(invalid).encode(),V5_PROFILE)

    def test_regeneration_candidate_keeps_other_run_flow_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run-flow.py"
            root.write_text("CONFIG = " + repr(STRICT) + "\nOTHER = 42\n", encoding="utf-8")
            config = REGEN.update_run_flow(root, policy=V5_PROFILE)
            self.assertTrue(policy_from_config(config).v5)
            self.assertIn("OTHER = 42", root.read_text())

    def test_historical_profiles_explicitly_unchanged(self):
        self.assertEqual(policy_from_config(STRICT).max_posting_age_days, 14)
        self.assertEqual(policy_from_config(STRICT).min_monthly_salary_eur, 3000)
        self.assertEqual(policy_from_config(V4).max_posting_age_days, 14)
        self.assertTrue(policy_from_config(V4).remote_general)

    def test_ranker_enforces_exact_date_salary_and_nl_work(self):
        url = "https://fixture.example.org/jobs/wordpress-developer"
        row = {"title":"WordPress developer", "canonical_url":url, "posted_date":(TODAY-timedelta(days=30)).isoformat(),
               "fully_remote":True, "geography_compatible":True, "role_families":["wordpress_ecosystem"],
               "listing_language":"en", "application_language":"en", "required_languages":[],
               "employer_country_code":"JP", "hiring_market":"worldwide_including_nl",
               "hiring_market_verified":True, "employer_region_verified":True, "low_wage_targeted_offshore":False,
               "geography_evidence_urls":[url], "salary_floor_monthly_eur":2500,
               "salary_min_monthly_eur":2500, "salary_evidence":{"guaranteed_base_pay":True,
               "amount_is_actual_contract":True, "source_url":url, "lower_bound_amount":2500,
               "currency":"EUR","period":"month","eur_per_currency_unit":1,
               "gross_salary_quote":"EUR 2500 gross base pay per month."},
               "core_fit":50,"evidence_fit":25,"workstyle_fit":15}
        self.assertTrue(eligibility(row,today=TODAY,policy=CONFIG)["pass"])
        self.assertEqual(len(top_vacancies([row,row],today=TODAY,policy=CONFIG)),1)
        for change in ({"posted_date":(TODAY-timedelta(days=31)).isoformat()},
                       {"posted_date":None},{"geography_compatible":False},{"hiring_market":"us_only"},
                       {"employer_country_code":"BR"},{"already_applied":True},{"title":"Shopify developer"},
                       {"salary_evidence":None},
                       {"salary_floor_monthly_eur":2499.99,"salary_min_monthly_eur":2499.99,
                        "salary_evidence":{**row["salary_evidence"],"lower_bound_amount":2499.99,
                                           "gross_salary_quote":"EUR 2499.99 gross base pay per month."}}):
            with self.subTest(change=change):
                self.assertFalse(eligibility({**row,**change},today=TODAY,policy=CONFIG)["pass"])
        for invalid in ("EUR 2500 net base pay per month.", "EUR 2500 base pay per month."):
            change = {**row,"salary_evidence":{**row["salary_evidence"],"gross_salary_quote":invalid}}
            self.assertFalse(eligibility(change,today=TODAY,policy=CONFIG)["pass"])


class V5OfficialReviewTests(unittest.TestCase):
    def test_final_review_exact_boundary_and_gross(self):
        for days, basis, amount, country, expected in (
            (30,"gross",2500,"CA",1),(31,"gross",2500,"CA",0),
            (29,"gross",2499.99,"CA",0),(30,"net",2500,"CA",0),
            (30,"",2500,"CA",0),(30,"gross",2500,"BR",0),
        ):
            with self.subTest(days=days,basis=basis,amount=amount,country=country):
                posted=(TODAY-timedelta(days=days)).isoformat()
                markup={"@type":"JobPosting","title":"WordPress Developer 1",
                        "hiringOrganization":{"name":"FixtureCo"},"datePosted":posted,
                        "jobLocationType":"TELECOMMUTE","employmentType":"PERMANENT",
                        "applicantLocationRequirements":{"name":"Netherlands"},
                        "baseSalary":{"currency":"EUR","value":{"@type":"QuantitativeValue","value":amount,"unitText":"MONTH"}}}
                quote=f"EUR {amount}{' ' + basis if basis else ''} base pay per month."
                t,row,page,a=direct_fixture(days=days,
                    markup_override="<script type='application/ld+json'>"+json.dumps(markup)+"</script>",
                    replace_text=("Guaranteed actual contract base pay CAD 60000 per year.",quote))
                cfg={**{r["key"]:r["value"] for r in t["Config"]},**CONFIG}
                t["Config"]=[{"key":k,"value":v} for k,v in cfg.items()]
                proof=a["search_policy_evidence"]
                proof.update(employer_country_code=country,salary_quote=quote,hiring_market="nl")
                proof["salary_evidence"].update(currency="EUR",period="month",lower_bound_amount=amount,eur_per_currency_unit=1)
                a.update(assessment_context(row,page,cfg,t["CandidateEvidence"]))
                result=run(t,[row],{row["canonical_url"]:page},{row["canonical_url"]:a})
                self.assertEqual(len(result["final_recommendations"]),expected,result["review_candidates"])
