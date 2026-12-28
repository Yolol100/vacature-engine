import json
import unittest
from unittest.mock import patch

from scripts.github_public_vacancy_search import (
    load_plan, public_role, verify_role, verify_batch, authorized_collected,
    collect, review_metadata,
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
        self.assertEqual((len(p["sources"]),len(p["tasks"])),(33,58))
        self.assertTrue(all(t["kind"]!="html" for t in p["tasks"]))
        self.assertTrue(all("posted_after" not in t["params"] for t in p["tasks"] if t["kind"]=="fourdayweek"))
    def test_role_family_query_coverage_and_scope(self):
        from vacature_ingestion.source_batch import PUBLIC_ROLE_FAMILY_SCOPE, task_url
        from urllib.parse import urlsplit, parse_qs
        p=load_plan()
        supplemental=[t for t in p["tasks"] if t["scope"]==PUBLIC_ROLE_FAMILY_SCOPE]
        self.assertEqual(len(supplemental),4)
        expected=[
            "WordPress developer","WooCommerce developer","PHP plugin theme engineer","Full stack web software engineer","CMS engineer frontend developer",
            "Elementor Gutenberg ACF developer","UX UI web designer","WordPress platform hosting engineer","Technical support engineer",
            "Happiness VIP support engineer","QA plugin tester","Performance accessibility technical SEO","Website manager","Implementation migration consultant",
            "Technical lead","Direct freelance ZZP engineer",
        ]
        self.assertEqual([term for t in supplemental for term in t["params"]["tag"].split(",")],expected)
        core={"wordpress","woocommerce","elementor","gutenberg","acf"}
        for kind in ("himalayas","remotejobs","jobicy","fourdayweek"):
            self.assertEqual({t["params"].get("tag") if kind=="jobicy" else t["params"].get("q") for t in p["tasks"] if t["kind"]==kind and t not in supplemental},core)
        for t in supplemental:
            self.assertEqual((t["kind"],t["base_url"],t["source_ids"]),("jobicy","https://jobicy.com/api/jobs",["jobicy-api"]))
            self.assertLessEqual(len(t["params"]["tag"]),140)
            self.assertEqual(parse_qs(urlsplit(task_url(t,{"cursor":None})).query),{"count":["100"],"tag":[t["params"]["tag"]]})
        j=next(s for s in p["sources"] if s["source_id"]=="jobicy-api")
        self.assertEqual(set(j["task_ids"]),{t["task_id"] for t in p["tasks"] if t["kind"]=="jobicy"})
        self.assertEqual(len(p["tasks"])-len(supplemental),54)

    def test_family_batch_status_not_individual_result_claim(self):
        from vacature_ingestion.source_batch import PUBLIC_ROLE_FAMILY_SCOPE
        t={"task_id":"one","base_url":"https://jobicy.com/api/jobs","kind":"jobicy",
           "scope":PUBLIC_ROLE_FAMILY_SCOPE,"params":{"count":100,"tag":"WordPress developer,WooCommerce developer"},"source_ids":["jobicy-api"]}
        state={"tasks":{"one":{"status":"partial","candidates":[]}}}
        with patch("scripts.github_public_vacancy_search.run_batch",return_value=state), patch("scripts.github_public_vacancy_search.task_ready",return_value=False):
            result=collect({"sources":[],"tasks":[t]},FakeReader({}),".")
        self.assertEqual(result["role_family_queries"],[{"task_id":"one","provider":"jobicy","families":["WordPress developer","WooCommerce developer"],"status":"partial"}])
        self.assertEqual(result["verified_eligibility"],0)
        self.assertEqual(result["link_attempts"],0)

    def test_lever_h2_and_role_form(self):
        r=FakeReader({URL:page(),URL+"/apply":FORM})
        result=verify_role(ROW,r)
        self.assertEqual(result["status"],"link_pass")
        self.assertEqual(result["checked_url"],URL)
        self.assertNotIn("reason",result)
        self.assertEqual(r.calls,[URL,URL+"/apply"])
    def test_pending_reasons_are_bounded_and_do_not_export_page(self):
        from vacature_ingestion.source_batch import StopScan
        cases=[
            (dict(ROW,url="https://remotejobs.org/remote-jobs/wordpress-developer"), {}, "invalid_public_role", []),
            (ROW, {URL:page("Different role")}, "role_identity_unconfirmed", [URL]),
            (ROW, {URL:page(apply=False)}, "application_route_unconfirmed", [URL]),
            (ROW, {URL:page(apply=False)+"<p>job closed PRIVATE-SENTINEL</p>"}, "closed_role", [URL]),
            (ROW, {URL:page(),URL+"/apply":"<p>Not a role form</p>"},
             "application_route_unconfirmed", [URL,URL+"/apply"]),
        ]
        for row,pages,reason,calls in cases:
            with self.subTest(reason=reason):
                reader=FakeReader(pages)
                out=verify_role(row,reader)
                self.assertEqual((out["status"],out["reason"]),("link_pending",reason))
                self.assertEqual(reader.calls,calls)
                self.assertNotIn("PRIVATE-SENTINEL",json.dumps(out))
        for status,ctype in ((404,"text/html"),(200,"application/json")):
            reader=FakeReader({})
            with patch.object(reader,"get",return_value=({"status":status,"content_type":ctype},b"PRIVATE-SENTINEL")):
                out=verify_role(ROW,reader)
            self.assertEqual(out["reason"],"role_page_unavailable")
            self.assertNotIn("PRIVATE-SENTINEL",json.dumps(out))
        for provider_reason,expected in (("http_301_no_redirect_or_retry","http_301_no_redirect_or_retry"),
                                         ("raw secret?=PRIVATE-SENTINEL","source_unavailable")):
            reader=FakeReader({})
            with patch.object(reader,"get",side_effect=StopScan(provider_reason)):
                self.assertEqual(verify_role(ROW,reader)["reason"],expected)
        reader=FakeReader({})
        with patch.object(reader,"get",side_effect=OSError("PRIVATE-SENTINEL")):
            self.assertEqual(verify_role(ROW,reader)["reason"],"source_unavailable")

    def test_discovery_reason_distinguishes_authority_from_actual_budget(self):
        from scripts.github_public_vacancy_search import MAX_ROLES
        self.assertEqual(MAX_ROLES,50)
        candidates=[{"title":"WordPress Developer "+str(i),"employer":"Example",
                     "url":"https://example.org/careers/wp-"+str(i),"source_ids":["unknown"],
                     "listing_evidence":{"text":"WordPress PRIVATE-SENTINEL","text_status":"provided_text"}}
                    for i in range(MAX_ROLES+2)]
        state={"tasks":{"one":{"status":"complete_query","candidates":candidates}}}
        plan={"sources":[],"tasks":[{"task_id":"one","base_url":"https://example.org/careers"}]}
        reader=FakeReader({})
        with patch("scripts.github_public_vacancy_search.run_batch",return_value=state), \
                patch("scripts.github_public_vacancy_search.task_ready",return_value=False), \
                patch("scripts.github_public_vacancy_search.authorized_collected",
                      side_effect=lambda row,plan: row["url"] != candidates[-1]["url"]), \
                patch("scripts.github_public_vacancy_search.verify_role",
                      side_effect=lambda row,reader: {"status":"link_pass","checked_url":row["url"]}) as verify:
            result=collect(plan,reader,".")
        self.assertEqual((result["raw_candidates"],len(result["candidates"]),result["link_attempts"],verify.call_count),(52,52,50,50))
        self.assertTrue(all(row["status"]=="link_pass" and "reason" not in row for row in result["candidates"][:50]))
        self.assertEqual([(row["status"],row["reason"]) for row in result["candidates"][-2:]],[
            ("discovery_only","link_budget_deferred"),
            ("discovery_only","no_independently_authorized_observation")])
        self.assertEqual((result["verified_eligibility"],result["register_writes"],result["applications"]),(0,0,0))
        self.assertNotIn("PRIVATE-SENTINEL",json.dumps(result))
        self.assertFalse(reader.calls)
    def test_reject_generic_or_board(self):
        self.assertFalse(public_role("https://remotejobs.org/remote-jobs/wordpress-dev-company"))
        self.assertFalse(public_role("https://jobs.lever.co/kinsta"))
    def test_unapproved_source_is_not_fetched(self):
        p=load_plan()
        self.assertFalse(authorized_collected(dict(ROW,source_ids=["remotejobs-org"]),p))
        r=FakeReader({})
        result=verify_batch(json.dumps([dict(ROW,url="https://remotejobs.org/remote-jobs/wordpress-dev-company")]),r)
        self.assertEqual(result["candidates"][0]["status"],"link_pending")
        self.assertEqual(result["candidates"][0]["reason"],"public_controller_review_required")
        self.assertFalse(r.calls)
    def test_review_metadata_prioritizes_but_never_decides_fit(self):
        full = {"text": "Develop WordPress plugins. Fully remote worldwide.", "text_status": "provided_text"}
        result = review_metadata("Senior PHP Developer", full)
        self.assertEqual(result["review_priority"], "first")
        self.assertTrue(result["review_signals"]["wp_near_work_words"])
        self.assertEqual(result["review_text_status"], "provided_text")
        self.assertNotIn(full["text"], json.dumps(result))
        restriction = review_metadata("WordPress Developer", dict(full, text="Remote – Canada only"))
        self.assertEqual(restriction["review_priority"], "next")
        self.assertTrue(restriction["review_signals"]["country_presence_words"])
        unspecified = review_metadata("WordPress Developer", dict(full, text="Fully remote."))
        self.assertEqual(unspecified["review_priority"], "first")
        self.assertFalse(unspecified["review_signals"]["country_presence_words"])
        self.assertFalse(unspecified["review_signals"]["unrestricted_location_words"])
        hybrid = review_metadata("WordPress Developer", dict(full, text="Hybrid with two office days"))
        self.assertEqual(hybrid["review_priority"], "next")
        self.assertTrue(hybrid["review_signals"]["onsite_words"])
        self.assertFalse(hybrid["review_signals"]["country_presence_words"])
        worldwide = review_metadata("WordPress Developer", dict(full, text="Work from anywhere."))
        self.assertEqual(worldwide["review_priority"], "first")
        self.assertFalse(worldwide["review_signals"]["country_presence_words"])

        incidental = review_metadata("Paid Media Specialist", {"text": "WordPress is a bonus.", "text_status": "summary_only"})
        self.assertEqual(incidental["review_priority"], "other")
        self.assertEqual(incidental["review_text_status"], "summary_only")
        self.assertEqual(review_metadata("WordPress Support", {})["review_text_status"], "unknown")
        self.assertEqual(review_metadata("WordPress Support", {})["review_priority"], "first")

    def test_collect_metadata_is_not_text_export_or_eligibility_filter(self):
        shared = {"text": "Develop WordPress plugins remotely worldwide. Keep PRIVATE-SENTINEL here.", "text_status": "provided_text"}
        candidates = [
            {"title": "WordPress Developer", "employer": "Example", "url": "https://example.org/careers/wp", "source_ids": ["unknown"], "listing_evidence": shared},
            {"title": "Senior WordPress Developer", "employer": "Example", "url": "https://example.org/careers/wp", "source_ids": ["unknown"], "listing_evidence": shared},
            {"title": "Marketing", "employer": "Example", "url": "https://example.org/careers/marketing", "source_ids": ["unknown"], "listing_evidence":{"text":"WordPress is a bonus", "text_status":"summary_only"}},
        ]
        state={"tasks":{"one":{"status":"complete_query", "candidates":candidates}}}
        plan={"sources":[], "tasks":[{"task_id":"one","base_url":"https://example.org/careers"}]}
        reader=FakeReader({})
        with patch("scripts.github_public_vacancy_search.run_batch",return_value=state), patch("scripts.github_public_vacancy_search.task_ready",return_value=False):
            result=collect(plan,reader,".")
        self.assertEqual(result["raw_candidates"],3)
        self.assertEqual([x["title"] for x in result["candidates"]],[x["title"] for x in candidates])
        self.assertEqual(result["review_priority_counts"],{"first":2,"next":0,"other":1})
        self.assertEqual(result["link_attempts"],0)
        self.assertEqual((result["verified_eligibility"],result["register_writes"],result["applications"]),(0,0,0))
        self.assertNotIn("PRIVATE-SENTINEL",json.dumps(result))
        self.assertFalse(reader.calls)

    def test_canonical_wordpress_aliases_and_negative(self):
        for phrase in ("Word Press", "Gutenberg", "ACF", "Advanced Custom Fields", "WP developer", "WP-engineer"):
            self.assertTrue(review_metadata(phrase,{})["review_signals"]["wp_in_title"])
        for phrase in ("Word spreadsheet", "Shopify Designer", "General web application developer"):
            self.assertFalse(review_metadata(phrase,{})["review_signals"]["wp_in_title"])
        candidates=[{"title":phrase,"employer":"Example","url":"https://example.org/careers/"+str(i),"source_ids":["unknown"],"listing_evidence":{}}
                    for i,phrase in enumerate(("Gutenberg Developer","ACF Specialist","WP engineer","Word spreadsheet"))]
        state={"tasks":{"one":{"status":"complete_query","candidates":candidates}}}
        plan={"sources":[],"tasks":[{"task_id":"one","base_url":"https://example.org/careers"}]}
        with patch("scripts.github_public_vacancy_search.run_batch",return_value=state), patch("scripts.github_public_vacancy_search.task_ready",return_value=False):
            result=collect(plan,FakeReader({}),".")
        self.assertEqual([x["title"] for x in result["candidates"]],["Gutenberg Developer","ACF Specialist","WP engineer"])
        self.assertEqual(result["raw_candidates"],4)

    def test_board_first_direct_later_preserves_sources_and_own_authority(self):
        k=next(t for t in load_plan()["tasks"] if t["kind"]=="lever" and (t.get("registered_employer_hint") or {}).get("name")=="Kinsta")
        board={"task_id":"board","base_url":"https://remotejobs.org/"}
        plan={"sources":[],"tasks":[board,k]}
        role=dict(ROW,source_ids=k["source_ids"],listing_evidence={"text":"WordPress support, fully remote worldwide.","text_status":"provided_text","scope":"tenant_listing"})
        board_role=dict(ROW,url="https://remotejobs.org/remote-jobs/support-engineer-kinsta",apply_url_hint=URL,source_ids=["remotejobs-org"],
                        listing_evidence={"text":"WordPress","text_status":"summary_only","scope":"bounded_discovery"})
        # The board's explicit ATS hint and tenant role bind to the same job key.
        # Only the independently authorized tenant observation can grant a GET.
        for tenant,expect_pass in ((role,True),(dict(role,employer="Wrong employer"),False)):
            state={"tasks":{"board":{"status":"complete_query","candidates":[board_role]},k["task_id"]:{"status":"complete_query","candidates":[tenant]}}}
            reader=FakeReader({URL:page(),URL+"/apply":FORM})
            with patch("scripts.github_public_vacancy_search.run_batch",return_value=state), patch("scripts.github_public_vacancy_search.task_ready",return_value=False):
                result=collect(plan,reader,".")
            self.assertEqual(result["raw_candidates"],2)
            self.assertEqual(len(result["candidates"]),1)
            row=result["candidates"][0]
            self.assertEqual(row["source_ids"],sorted(set(k["source_ids"]+["remotejobs-org"])))
            self.assertEqual(row["url"],URL)
            self.assertEqual(row["review_text_status"],"provided_text")
            self.assertEqual(row["review_priority"],"first")
            self.assertEqual(result["link_attempts"],int(expect_pass))
            self.assertEqual(row["status"],"link_pass" if expect_pass else "discovery_only")
            self.assertEqual(reader.calls,[URL,URL+"/apply"] if expect_pass else [])

    def test_title_and_deliverable_priority_not_incidental(self):
        full={"text_status":"provided_text"}
        core=[
            ("WordPress Developer","Remote"),
            ("Gutenberg Engineer","Fully remote"),
            ("ACF Developer","Remote"),
            ("PHP Developer","Develop WordPress plugins. Fully remote worldwide."),
            ("Web Designer","Build websites using WordPress. Work from anywhere."),
        ]
        adjacent=[
            ("Marketing Operations Manager","Build marketing campaigns. WordPress experience is a bonus. Remote worldwide."),
            ("Copywriter","WordPress familiarity. Develop compelling articles. Remote worldwide."),
            ("Ruby on Rails Engineer","Develop Rails APIs. Our WordPress product is growing. Work from anywhere."),
            ("Customer Support Specialist","Support customers via API. WordPress knowledge desired. Work from anywhere."),
            ("Graphic Designer","Design graphics. WordPress exposure useful. Fully remote worldwide."),
        ]
        self.assertTrue(all(review_metadata(t,dict(full,text=b))["review_priority"]=="first" for t,b in core))
        self.assertTrue(all(review_metadata(t,dict(full,text=b))["review_priority"]!="first" for t,b in adjacent))

    def test_scoped_workable_preferred_only_with_independent_authority(self):
        t=next(t for t in load_plan()["tasks"] if t["kind"]=="workable" and (t.get("registered_employer_hint") or {}).get("name")=="Rocket.net")
        opaque="https://apply.workable.com/j/ABC123"
        scoped="https://apply.workable.com/rocket-dot-n-et/j/ABC123"
        title="WordPress Developer"
        row={"title":title,"employer":"Rocket.net","source_ids":t["source_ids"],"listing_evidence":{"text":"Build WordPress plugins.","scope":"tenant_listing","text_status":"provided_text"}}
        self.assertTrue(authorized_collected(dict(row,url=scoped),{"tasks":[t]}))
        self.assertTrue(authorized_collected(dict(row,url=opaque),{"tasks":[t]}))
        for bad in ("https://apply.workable.com/wrong/j/ABC123","http://apply.workable.com/rocket-dot-n-et/j/ABC123"):
            self.assertFalse(authorized_collected(dict(row,url=bad),{"tasks":[t]}))
        plan={"sources":[],"tasks":[t]}
        state={"tasks":{t["task_id"]:{"status":"complete_query","candidates":[dict(row,url=opaque),dict(row,url=scoped)]}}}
        role=f'<h1>{title}</h1><p>Rocket.net</p><form action=""><input name="full_name"><input type="email"><button>Apply</button></form>'
        reader=FakeReader({scoped:role})
        with patch("scripts.github_public_vacancy_search.run_batch",return_value=state), patch("scripts.github_public_vacancy_search.task_ready",return_value=False):
            result=collect(plan,reader,".")
        self.assertEqual(len(result["candidates"]),1)
        self.assertEqual(result["candidates"][0]["checked_url"],scoped)
        self.assertEqual(reader.calls,[scoped])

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
