import json
import unittest
from vacature_ingestion.source_batch import routes_for, parse_page, task_url

POLICY={"max_posting_age_days":"14","target_role_families":"wordpress_ecosystem"}
def row(sid, url, kind):
    return {"source_id":sid,"source_name":sid,"source_type":kind,"base_url":url,"access_mode":"public_api","status":"active"}

def task(provider, account, employer, sid):
    rows=[row(provider,"https://"+("boards.greenhouse.io" if provider=="greenhouse" else "apply.workable.com"),"ats"),
          row(sid,"https://example.com/careers","employer_direct")]
    spec={"source_id":provider,"adapter":provider,"account":account,"employer":employer,"options":{"registry_source_id":sid}}
    return next(t for t in routes_for(rows,[spec],POLICY)["tasks"] if t["kind"]==provider)

def parse(t,data):
    state={"page":1,"cursor":None,"page_keys":[]}
    return parse_page(t,task_url(t,state),json.dumps(data).encode(),{"status":200,"content_type":"application/json"},state)

class RouteRepairTests(unittest.TestCase):
    def test_gitlab_full_content_and_total(self):
        t=task("greenhouse","gitlab","GitLab","company-gitlab")
        self.assertEqual(t["params"],{"content":"true"})
        j={"jobs":[{"id":123,"title":"Engineer","content":"WordPress engineering","absolute_url":"https://boards.greenhouse.io/gitlab/jobs/123"}],"meta":{"total":1}}
        self.assertTrue(parse(t,j)["complete"])
        self.assertEqual(len(parse(t,j)["candidates"]),1)
        with self.assertRaises(ValueError):parse(t,{"jobs":[{k:v for k,v in j["jobs"][0].items() if k!="content"}],"meta":{"total":1}})
        for bad in [{"jobs":j["jobs"],"meta":{"total":2}},{"jobs":j["jobs"]*2,"meta":{"total":2}},{"jobs":j["jobs"]}]:
            with self.assertRaises(ValueError):parse(t,bad)
    def test_other_greenhouse_unchanged(self):
        self.assertEqual(task("greenhouse","trusted","Other","company-other")["params"],{"content":"true"})
    def test_workable_exact_identity_and_zero(self):
        for account,employer,sid in [("crowd-favorite","Crowd Favorite","company-crowd-favorite"),("awesomemotive","Awesome Motive","company-awesome-motive")]:
            t=task("workable",account,employer,sid)
            self.assertEqual(t["base_url"],"https://apply.workable.com/api/v1/widget/accounts/"+account)
            self.assertTrue(parse(t,{"name":employer,"jobs":[]})["complete"])
            self.assertEqual(t["params"],{"details":"true"})
            job={"title":"Developer","shortcode":"ABC","url":"https://apply.workable.com/j/ABC","full_description":"WordPress development"}
            self.assertEqual(len(parse(t,{"name":employer,"jobs":[job]})["candidates"]),1)
            with self.assertRaises(ValueError):parse(t,{"name":employer,"jobs":[{k:v for k,v in job.items() if k!="full_description"}]})
            with self.assertRaises(ValueError):parse(t,{"name":"Wrong employer","jobs":[]})
            self.assertTrue(task("workable",account,employer,"company-other")["base_url"].startswith("https://www.workable.com/"))
    def test_defiant_registered_and_provider_names_distinct(self):
        t=task("workable","defiant","Defiant / Wordfence","company-wordfence")
        self.assertEqual(t["base_url"],"https://apply.workable.com/api/v1/widget/accounts/defiant")
        self.assertTrue(parse(t,{"name":"Defiant, Inc. dba Wordfence","jobs":[]})["complete"])
        with self.assertRaises(ValueError):parse(t,{"name":"Defiant","jobs":[]})
