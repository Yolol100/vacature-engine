import tempfile,unittest
from pathlib import Path
from vacature_ingestion.handoff_replay_guard import ReplayGuard
class ReplayTests(unittest.TestCase):
 def test_auth_hash_restart_duplicate_replay_expiry(self):
  with tempfile.TemporaryDirectory() as td:
   path=Path(td)/'claims.sqlite'
   token='synthetic-test-not-secret'
   body={'run_id':'a'*32,'report_sha256':'b'*64,'review_complete':True,'verified_count':0}
   h={'X-Vacancy-Review-Token':token}
   g=ReplayGuard(path,ttl_seconds=60)
   self.assertEqual(g.accept({},body,token,now=100)['reason'],'unauthenticated')
   self.assertEqual(g.accept(h,{**body,'report_sha256':'bad'},token,now=100)['reason'],'invalid_report_hash')
   self.assertEqual(g.accept(h,body,token,now=100)['status'],'accepted_dry_run')
   g=ReplayGuard(path,ttl_seconds=60)
   self.assertEqual(g.accept(h,body,token,now=110)['reason'],'duplicate_or_replay')
   self.assertEqual(g.accept(h,{**body,'report_sha256':'c'*64},token,now=200)['reason'],'duplicate_or_replay')
   self.assertEqual(g.cleanup(now=999999),0)

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]