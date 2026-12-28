import json
import unittest

from scripts.github_public_vacancy_search import (
    load_plan, public_role, verify_role, verify_batch, authorized_collected,
)

URL="https://jobs.lever.co/kinsta/1131121f-95b2-41d8-ac04-5774ce5b901d"
TITLE="Support Engineer - EMEA - FTC"
ROW={"title":TITLE,"employer":"Kinsta","url":URL}
class FakeReader:
    def __init__(self,pages):
        self.pages=pages;self.calls=[]
    def get(self,url):
        self.calls.append(url)
        return {"status":200,"content_type":"text/html"},self.pages[url].encode()
def page(h=TITLE,apply=True):
    return f"<h2>{h}</h2><p>Kinsta WordPress support remote vacancy</p>"+(f'<a href="{URL}/apply">Apply for this job</a>' if apply else "")
FORM=f'<h2>{TITLE}</h2><form action=""><input name="full_name"><input type="email"><button>Apply</button></form>'

class GithubPublicTests(unittest.TestCase):
    def test_reviewed_scope(self):
        p=load_plan()
        self.assertEqual((len(p["sources"]),len(p["tasks"])),(33,54))
        self.assertTrue(all(t["kind"]!="html" for t in p["tasks"]))
        self.assertTrue(all("posted_after" not in t["params"] for t in p["tasks"] if t["kind"]=="fourdayweek"))
    def test_lever_h2_and_role_form(self):
        r=FakeReader({URL:page(),URL+"/apply":FORM})
        result=verify_role(ROW,r)
        self.assertEqual(result["status"],"link_pass")
        self.assertEqual(result["checked_url"],URL)
        self.assertEqual(r.calls,[URL,URL+"/apply"])
    def test_wrong_heading_or_missing_apply(self):
        for h in [page("Different role"),page(apply=False)]:
            r=FakeReader({URL:h})
            self.assertEqual(verify_role(ROW,r)["status"],"link_pending")
    def test_reject_generic_or_board(self):
        self.assertFalse(public_role("https://remotejobs.org/remote-jobs/wordpress-dev-company"))
        self.assertFalse(public_role("https://jobs.lever.co/kinsta"))
    def test_unapproved_source_is_not_fetched(self):
        p=load_plan()
        self.assertFalse(authorized_collected(dict(ROW,source_ids=["remotejobs-org"]),p))
        r=FakeReader({})
        result=verify_batch(json.dumps([dict(ROW,url="https://remotejobs.org/remote-jobs/wordpress-dev-company")]),r)
        self.assertEqual(result["candidates"][0]["status"],"link_pending")
        self.assertFalse(r.calls)
    def test_pinned_greenhouse_board_account(self):
        p=load_plan()
        row={"title":"Full Stack Web Engineer","employer":"Fueled","url":"https://job-boards.greenhouse.io/fueledcareers/jobs/5428960008","source_ids":["company-10up","greenhouse"]}
        self.assertTrue(authorized_collected(row,p))
        for candidate in (
            dict(row,url="https://job-boards.greenhouse.io/other/jobs/5428960008"),
            dict(row,url="https://job-boards.greenhouse.io/fueledcareers"),
            dict(row,url="https://boards-api.greenhouse.io/v1/boards/other/jobs/5428960008"),
            dict(row,url="https://jobs.lever.co/fueledcareers/1131121f-95b2-41d8-ac04-5774ce5b901d"),
            dict(row,employer="Different employer"),
            dict(row,source_ids=["remotejobs-org"]),
        ):
            self.assertFalse(authorized_collected(candidate,p))
        for job in ("5496712008","5434016008"):
            self.assertTrue(authorized_collected(dict(row,url="https://job-boards.greenhouse.io/fueledcareers/jobs/"+job),p))
    def test_direct_employer_link_and_same_role_form(self):
        url="https://example.org/careers/wordpress-developer"
        owner="https://example.org/careers/"
        row={"title":"WordPress Developer","employer":"Example","url":url,"employer_url":owner}
        role='<h1>WordPress Developer</h1><p>Example remote WordPress</p><form action=""><input name="full_name"><input type="file" name="resume"><button>Send</button></form>'
        r=FakeReader({owner:f'<p>Example Careers</p><a href="{url}">WordPress Developer</a>',url:role})
        out=verify_batch(json.dumps([row]),r)
        self.assertEqual(out["candidates"][0]["status"],"link_pass")
        r=FakeReader({owner:'<p>No role link</p>'})
        self.assertEqual(verify_batch(json.dumps([row]),r)["candidates"][0]["status"],"link_pending")
        self.assertEqual(r.calls,[owner])
    def test_reject_private_fields(self):
        with self.assertRaises(ValueError):
            verify_batch(json.dumps([dict(ROW,applicant_email="a@example.test")]),FakeReader({}))
