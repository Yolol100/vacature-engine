import unittest
from datetime import date
from vacature_ingestion.review_worklist import exact_route,requirements,build_queue,followup_plan
TODAY=date(2026,12,8)
URL="https://job-boards.greenhouse.io/fixture/jobs/123"
def fixture(url=URL,provider="greenhouse",kind="greenhouse"):
    c={"identity":"id1","title":"WordPress Engineer","employer":"Fixture","url":url,"provider":provider,"source_ids":["fixture","greenhouse"]}
    p={"sources":[{"source_id":"fixture","status":"active","source_type":"employer_direct","base_url":"https://fixture.example.org/careers"}],
       "tasks":[{"task_id":"task","source_ids":["fixture","greenhouse"],"kind":kind,"base_url":"https://boards-api.greenhouse.io/v1/boards/fixture/jobs"}]}
    s={"tasks":{"task":{"pages":[{"listing_content":True}],"candidates":[c.copy()]}}}
    t=[{"identity":"id1","status":"pending_official_review","priority":4}]
    return c,p,s,t
def observation(text,**kwargs):
    s={"is_job_posting":True,"date_posted_valid":True,"date_posted":"2026-11-01"}
    s.update(kwargs)
    return {"status":"official_content_retrieved","visible_text":text,"structured":s,"identity_matched":True,"visible_text_cap_reached":False}
class ReviewTests(unittest.TestCase):
    def test_exact_source(self):
        c,p,s,t=fixture()
        self.assertEqual(exact_route(c,p,s,{"fixture"},set())["kind"],"official_detail")
    def test_wrong_tenant(self):
        c,p,s,t=fixture("https://job-boards.greenhouse.io/other/jobs/123")
        self.assertIsNone(exact_route(c,p,s,{"fixture"},set()))
    def test_unapproved_source(self):
        c,p,s,t=fixture()
        self.assertIsNone(exact_route(c,p,s,set(),set()))
    def test_candidate_not_observed(self):
        c,p,s,t=fixture()
        s["tasks"]["task"]["candidates"]=[]
        self.assertIsNone(exact_route(c,p,s,{"fixture"},set()))
    def test_retired_source(self):
        c,p,s,t=fixture()
        p["sources"][0]["status"]="retired"
        self.assertIsNone(exact_route(c,p,s,{"fixture"},set()))
    def test_no_listing_proof(self):
        c,p,s,t=fixture()
        s["tasks"]["task"]["pages"][0]["listing_content"]=False
        self.assertIsNone(exact_route(c,p,s,{"fixture"},set()))
    def test_date_corroborated(self):
        self.assertEqual(requirements(observation("Date posted: 2026-11-01"),TODAY,14,3000)["state"],"excluded_original_date")
    def test_date_metadata_only(self):
        self.assertEqual(requirements(observation("Join our team"),TODAY,14,3000)["state"],"evidence_incomplete")
    def test_truncated_evidence_cannot_exclude(self):
        o=observation("Date posted: 2026-11-01");o["visible_text_cap_reached"]=True
        self.assertEqual(requirements(o,TODAY,14,3000)["state"],"evidence_incomplete")
    def test_salary_precise(self):
        o=observation("Guaranteed actual contract base salary: EUR 2400 per month",base_salary_currency="EUR",base_salary_unit="MONTH",base_salary_value=2400)
        self.assertEqual(requirements(o,TODAY,14,3000)["state"],"excluded_guaranteed_salary")
    def test_salary_ote(self):
        o=observation("OTE EUR 2400 per month",base_salary_currency="EUR",base_salary_unit="MONTH",base_salary_value=2400)
        self.assertEqual(requirements(o,TODAY,14,3000)["state"],"evidence_incomplete")
    def test_no_final_match(self):
        o=observation("Date posted: 2026-12-06\nGuaranteed actual contract base salary: EUR 4000 per month",date_posted="2026-12-06",base_salary_currency="EUR",base_salary_unit="MONTH",base_salary_value=4000)
        self.assertFalse(requirements(o,TODAY,14,3000)["verified"])
    def test_prior_attempt_no_replay(self):
        c,p,s,t=fixture()
        q=build_queue([c],t,p,s,approved_detail_ids={"fixture"},approved_board_ids=set(),observations={},prior_decisions={},prior_attempts={URL},denied_hosts=set(),today=TODAY,maximum_age=14,floor_eur=3000)
        self.assertEqual(q[0]["state"],"prior_evidence_review_needed")
    def test_host_denied(self):
        c,p,s,t=fixture()
        q=build_queue([c],t,p,s,approved_detail_ids={"fixture"},approved_board_ids=set(),observations={},prior_decisions={},prior_attempts=set(),denied_hosts={"job-boards.greenhouse.io"},today=TODAY,maximum_age=14,floor_eur=3000)
        self.assertEqual(q[0]["state"],"access_blocked")
    def test_missing_role_link_no_rejection(self):
        c,p,s,t=fixture()
        q=build_queue([c],t,p,s,approved_detail_ids=set(),approved_board_ids=set(),observations={},prior_decisions={},prior_attempts=set(),denied_hosts=set(),today=TODAY,maximum_age=14,floor_eur=3000)
        self.assertEqual(q[0]["state"],"needs_official_link_or_access_review")
        self.assertFalse(q[0]["verified"])
    def test_region_evidence_requires_exact_authorized_role(self):
        o=observation("Job Application for WordPress Engineer at Fixture\nWordPress Engineer\nLocation:\nRemote —\nUnited States\nPacific, Mountain, and Central Time zones (Open to all applicants within Pacific, Mountain, or Central time zones located within the United States)")
        o.update(title="WordPress Engineer",employer="Fixture",authorized_exact_role=True,structured=None)
        self.assertEqual(requirements(o,TODAY,14,3000)["state"],"excluded_official_location")
        o["authorized_exact_role"]=False
        self.assertEqual(requirements(o,TODAY,14,3000)["state"],"evidence_incomplete")
    def test_time_zone_not_country_restriction(self):
        o=observation("Job Application for WordPress Engineer at Fixture\nWordPress Engineer\nLocation:\nRemote – Japan and US time zones")
        o.update(title="WordPress Engineer",employer="Fixture",authorized_exact_role=True,structured=None)
        self.assertEqual(requirements(o,TODAY,14,3000)["state"],"evidence_incomplete")
    def test_conflicting_date_not_excluded(self):
        self.assertEqual(requirements(observation("Date posted: 2026-11-01\nPosted on: 2026-12-07"),TODAY,14,3000)["state"],"evidence_incomplete")
    def test_followup_never_guesses_employer(self):
        q=[{"identity":"one","state":"needs_official_link_or_access_review","title":"WordPress Developer","employer":""},
           {"identity":"two","state":"needs_official_link_or_access_review","title":"WordPress Developer","employer":"Fixture"},
           {"identity":"three","state":"excluded_exact_history"}]
        out=followup_plan(q)
        self.assertEqual(len(out),2)
        self.assertEqual(out[0]["kind"],"proof_or_access_gap")
        self.assertEqual(out[1]["execution_status"],"not_run")
        self.assertEqual(out[1]["query"],"Fixture WordPress Developer official careers")

class V5WorklistTests(unittest.TestCase):
    def test_v5_age_and_floor_require_exact_config(self):
        from datetime import timedelta
        from vacature_engine.current_search_policy import V5_PROFILE
        for days in (30,31):
            posted=(TODAY-timedelta(days=days)).isoformat()
            out=requirements(observation("Date posted: "+posted,date_posted=posted),TODAY,30,2500,config=V5_PROFILE)
            self.assertEqual(out["state"],"excluded_original_date" if days==31 else "evidence_incomplete")
            self.assertFalse(out["verified"])
        with self.assertRaises(ValueError):
            requirements({},TODAY,30,2500)


if __name__=="__main__":unittest.main()
