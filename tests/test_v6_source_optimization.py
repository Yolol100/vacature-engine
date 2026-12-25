"""Exact V6 route additions and legacy age compatibility; no real network."""
import json, tempfile, unittest
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
from test_v6_policy import V6,plan
from test_v4_policy import V4
from test_strict_v2_policy import STRICT
from vacature_ingestion.source_batch import (parse_page,task_url,run_batch,report,digest,
    FeedContractError,StopScan,PublicReader,explicit_feed_task,V6_WWR_EXTRA_FEEDS,V6_WWR_SCOPE,V6_FOURDAY_SCOPE)
from vacature_ingestion.current_discovery import data_first_plan
from deployment.novacloud.plan_v6_source_optimization import validate_delta,bind_egress,BASE_COMMIT,BASE_PLAN,CANDIDATE_PLAN
STATE={"page":1,"cursor":None,"page_keys":[]}
JSON={"status":200,"content_type":"application/json"}
XML={"status":200,"content_type":"text/xml"}
def item(**kw):
    return {"id":"1","slug":"fixture-role-1","title":"WordPress Developer",
            "description":"WordPress, PHP, ACF and WooCommerce.",
            "url":"https://4dayweek.io/job/fixture-role-1",
            "company":{"name":"Fixture Employer"},"posted_at":"2026-12-10T12:00:00Z",
            "work_arrangement":"remote","locations":[{"country":"Netherlands"}],**kw}
def payload(records):
    return json.dumps({"data":records,"page":1,"limit":25,"total":len(records),"has_more":False}).encode()
class FixtureReader:
    def __init__(self,responses):self.responses=responses
    def get(self,url):
        if url not in self.responses:raise AssertionError("unexpected fixture request")
        return JSON,json.dumps(self.responses[url]).encode()
SPECS=json.loads(Path('ingestion/source-specs.deploy.json').read_text())
BASE=Path(__file__).resolve().parent/'fixtures/v6-source-optimization-base-plan.json'
def feed(url,role='Fixture WordPress Engineer',following=None):
    from xml.sax.saxutils import escape
    nxt='' if following is None else '<atom:link rel="next" href="'+escape(following, {'"':'&quot;'})+'"/>'
    return ('<rss xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>We Work Remotely – programming</title>'
        +nxt+'<item><title>'+escape(role)+'</title><guid>'+url+'</guid><link>'+url+'</link><description>WordPress PHP WooCommerce.</description></item></channel></rss>').encode()
class SourceSpeedTests(unittest.TestCase):
    def test_exact_delta_actual_approved_base(self):
        old=json.loads(BASE.read_text());new=plan(V6)
        result=validate_delta(old,new,{urlsplit(t['base_url']).hostname for t in old['tasks']})
        self.assertEqual(result['candidate_plan_sha256'],CANDIDATE_PLAN)
        for invalid in ({**new,'plan_sha256':'0'*64},{**new,'tasks':new['tasks'][:-1]}):
            with self.assertRaises(ValueError):validate_delta(old,invalid,{urlsplit(t['base_url']).hostname for t in old['tasks']})
        self.assertEqual(data_first_plan(V6,SPECS,today=date(2027,1,1))['plan_sha256'],CANDIDATE_PLAN)
    def test_egress_exact_host_map_and_old_pin(self):
        old=json.loads(BASE.read_text());new=plan(V6)
        hosts={urlsplit(t["base_url"]).hostname:"192.0.2.1" for t in old["tasks"]}
        e={"schema":"novacloud-vacancy-egress-v1","engine_commit":BASE_COMMIT,"plan_sha256":BASE_PLAN,
           "created_at":"fixture-only","hosts":hosts}
        _,out=bind_egress(old,new,e,candidate_commit="b"*40)
        self.assertEqual(out["hosts"],hosts)
        self.assertEqual({k for k in out if out[k]!=e[k]},{"engine_commit","plan_sha256"})
        for bad in ({**e,"hosts":{}},{**e,"plan_sha256":"0"*64},{**e,"engine_commit":"0"*40}):
            with self.assertRaises(ValueError):bind_egress(old,new,bad,candidate_commit="b"*40)
        with self.assertRaises(ValueError):bind_egress(old,new,e,candidate_commit=BASE_COMMIT)
    def test_v2_v4_legacy_unchanged(self):
        for cfg in (STRICT,V4):
            p=plan(cfg)
            self.assertEqual(len(p['tasks']),51)
            self.assertFalse(any(t['base_url'] in V6_WWR_EXTRA_FEEDS for t in p['tasks']))
            self.assertTrue(all(t['params']['posted_after']==14 and t['scope']=='keyword_query' for t in p['tasks'] if t['kind']=='fourdayweek'))
    def test_fourday_over_14_days_discovery_only(self):
        task=next(t for t in plan(V6)['tasks'] if t['kind']=='fourdayweek')
        url=task_url(task,STATE)
        self.assertEqual(set(parse_qs(urlsplit(url).query)),{'q','limit','page'})
        r=parse_page(task,url,payload([item(posted_at='2026-10-01T12:00:00Z')]),JSON,STATE)
        self.assertEqual(r['records'],1);c,=r['candidates']
        self.assertEqual(c['provider_date'],'2026-10-01T12:00:00Z')
        self.assertEqual(c['verification_status'],'discovery_only')
        self.assertIsNone(c['apply_url_hint'])
        for bad in ({**task,'params':{**task['params'],'posted_after':14}},
                    {**task,'scope':'keyword_query'}, {**task,'source_ids':['wrong']}):
            with self.assertRaises(ValueError):parse_page(bad,task_url(bad,STATE),payload([item()]),JSON,STATE)
    def test_fourday_old_cap_coverage_honest(self):
        p=plan(V6);p['tasks']=[t for t in p['tasks'] if t['kind']=='fourdayweek']
        p['sources']=[s for s in p['sources'] if s['source_id']=='four-day-week']
        p['plan_sha256']=digest({k:v for k,v in p.items() if k!='plan_sha256'})
        fixture={task_url(t,STATE):json.loads(payload([item(posted_at='2026-10-01T12:00:00Z')])) for t in p['tasks']}
        with tempfile.TemporaryDirectory() as d:
            r=report(p,run_batch(p,Path(d)/'state.json',reader=FixtureReader(fixture)))
        self.assertEqual(r['verified_count'],0)
        self.assertEqual(len(r['candidate_discovery']),1)
        self.assertEqual(r['sources'][0]['coverage_limit'],'bounded_keyword_api_not_complete_provider_catalog')
        self.assertFalse(r['sources'][0]['pagination_complete'])
    def test_two_wwr_feeds_independent_bounded(self):
        extra=[t for t in plan(V6)['tasks'] if t['base_url'] in V6_WWR_EXTRA_FEEDS]
        self.assertEqual(len(extra),2)
        for i,t in enumerate(extra):
            self.assertTrue(explicit_feed_task(t));self.assertEqual(t['scope'],V6_WWR_SCOPE)
            base=t['base_url'];url=f'https://weworkremotely.com/remote-jobs/fixture-employee-wordpress-{i}'
            r=parse_page(t,base,feed(url),XML,STATE)
            c,=r['candidates'];self.assertEqual(c['verification_status'],'discovery_only')
            self.assertFalse(r['complete']);self.assertIsNone(r['next'])
            # No cross-host or alternate category cursor.
            for bad in ('https://evil.example/x?page=2',next(k for k in V6_WWR_EXTRA_FEEDS if k!=base)+'?page=2'):
                with self.assertRaises((FeedContractError,StopScan)):
                    parse_page(t,base,feed(url,following=bad),XML,STATE)
            self.assertFalse(explicit_feed_task({**t,'scope':'bounded_discovery'}))
    def test_4day_never_html(self):
        with patch.object(PublicReader,'_raw') as raw:
            with self.assertRaises(StopScan):PublicReader().get('https://4dayweek.io/jobs')
            raw.assert_not_called()
