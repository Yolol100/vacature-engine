import hashlib,tempfile,unittest
from pathlib import Path
from deployment.novacloud.release_manager import Release,activate
from deployment.novacloud.staging_release_adapter import StagingReleaseAdapter

class StagingAdapterTests(unittest.TestCase):
 def test_forward_rollback_forward(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)/'vacancy-release-test';root.mkdir();(root/'TEST_ONLY').touch()
   b=root/'bundle';b.write_bytes(b'fixture');sha=hashlib.sha256(b.read_bytes()).hexdigest()
   old=Release('a'*40,b,sha,b,'b'*64);new=Release('c'*40,b,sha,b,'d'*64)
   loader=lambda *a,**kw:{'hosts':{'example.org':'8.8.8.8'}}
   health=lambda release,staging:True
   a=StagingReleaseAdapter(root,old,health=health)
   activate(new,a,expected_hosts=frozenset({'example.org'}),policy_loader=loader)
   self.assertTrue(a.matches(new))
   a.restore(old);self.assertTrue(a.matches(old))
   activate(new,a,expected_hosts=frozenset({'example.org'}),policy_loader=loader)
   self.assertTrue(a.matches(new))
 def test_reject_nonisolated_root(self):
  with tempfile.TemporaryDirectory() as td:
   with self.assertRaises(PermissionError):StagingReleaseAdapter(td,None,health=lambda *a:True)
