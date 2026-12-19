import zipfile
import hashlib
import tempfile
import unittest
from pathlib import Path
from deployment.novacloud.release_manager import Release,activate

def valid_bundle(path):
 with zipfile.ZipFile(path,'w') as archive:
  for name in ('deployment/novacloud/vacancy_broker.py','deployment/novacloud/connector_task.py',
               'deployment/novacloud/connector_egress.py','deployment/novacloud/freehire_guest.py',
               'ingestion/src/vacature_ingestion/vacancy_review_policy.py',
               'ingestion/src/vacature_ingestion/joint_intake.py','application-assistant/runner.cjs'):
   archive.writestr(name,b'fixture')

class Adapter:
 def __init__(self,old,fail=False):self.current=old;self.fail=fail;self.switched=[]
 def existing(self):return self.current
 def preflight(self,old,new):return True
 def stage(self,new):self.staged=new
 def healthy(self,release,staging):return not(self.fail and not staging and release==self.staged)
 def switch(self,new):self.current=new;self.switched.append('new')
 def restore(self,old):self.current=old;self.switched.append('old')
 def matches(self,release):return self.current==release

class ReleaseManagerTests(unittest.TestCase):
 def test_switch_and_rollback(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle.zip';valid_bundle(p)
   sha=hashlib.sha256(p.read_bytes()).hexdigest()
   old=Release('a'*40,p,sha,p,'b'*64)
   new=Release('c'*40,p,sha,p,'d'*64)
   loader=lambda expected,path,*,running_commit: {'hosts':{'example.org':'8.8.8.8'}}
   for fail in (False,True):
    a=Adapter(old,fail)
    if fail:
     with self.assertRaisesRegex(RuntimeError,'production_readback_failed'):
      activate(new,a,expected_hosts=frozenset({'example.org'}),policy_loader=loader)
     self.assertEqual(a.current,old)
     self.assertEqual(a.switched,['new','old'])
    else:
     result=activate(new,a,expected_hosts=frozenset({'example.org'}),policy_loader=loader)
     self.assertEqual(result['state'],'active')
 def test_checksum_fails_closed(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle.zip';valid_bundle(p)
   x=Release('c'*40,p,'0'*64,p,'d'*64)
   with self.assertRaisesRegex(ValueError,'release_bundle_checksum_mismatch'):
    activate(x,Adapter(x),expected_hosts=frozenset(),policy_loader=lambda *a,**k: {})

class ReleaseManagerGuardTests(unittest.TestCase):
 def test_scope_mismatch_rejected_before_switch(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle.zip';valid_bundle(p);sha=hashlib.sha256(p.read_bytes()).hexdigest()
   x=Release('c'*40,p,sha,p,'d'*64);a=Adapter(x)
   with self.assertRaisesRegex(ValueError,'egress_scope_changed'):
    activate(x,a,expected_hosts=frozenset({'approved.example'}),policy_loader=lambda *args,**kwargs:{'hosts':{'other.example':'8.8.8.8'}})
   self.assertEqual(a.switched,[])
 def test_preflight_denial(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle.zip';valid_bundle(p);sha=hashlib.sha256(p.read_bytes()).hexdigest()
   x=Release('c'*40,p,sha,p,'d'*64);a=Adapter(x);a.preflight=lambda old,new:False
   with self.assertRaisesRegex(RuntimeError,'release_preflight_blocked'):
    activate(x,a,expected_hosts=frozenset(),policy_loader=lambda *args,**kwargs:{'hosts':{}})
   self.assertEqual(a.switched,[])

class StageFailureRollbackTests(unittest.TestCase):
 def test_stage_exception_restores_previous(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle';valid_bundle(p);sha=hashlib.sha256(p.read_bytes()).hexdigest()
   old=Release('a'*40,p,sha,p,'b'*64);new=Release('c'*40,p,sha,p,'d'*64)
   adapter=Adapter(old)
   def broken_stage(release):
    adapter.current=release
    raise RuntimeError('staging_install_failed')
   adapter.stage=broken_stage
   with self.assertRaisesRegex(RuntimeError,'staging_install_failed'):
    activate(new,adapter,expected_hosts=frozenset(),policy_loader=lambda *args,**kw:{'hosts':{}})
   self.assertEqual(adapter.current,old)
 def test_failed_rollback_is_reported(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle';valid_bundle(p);sha=hashlib.sha256(p.read_bytes()).hexdigest()
   old=Release('a'*40,p,sha,p,'b'*64);new=Release('c'*40,p,sha,p,'d'*64)
   adapter=Adapter(old,fail=True)
   adapter.restore=lambda previous:None
   with self.assertRaisesRegex(RuntimeError,'rollback_verification_failed'):
    activate(new,adapter,expected_hosts=frozenset(),policy_loader=lambda *args,**kw:{'hosts':{}})

class BundleSafetyTests(unittest.TestCase):
 def test_incomplete_bundle_fails_before_switch(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle.zip'
   with zipfile.ZipFile(p,'w') as archive:archive.writestr('README.md','incomplete')
   sha=hashlib.sha256(p.read_bytes()).hexdigest()
   x=Release('c'*40,p,sha,p,'d'*64);adapter=Adapter(x)
   with self.assertRaisesRegex(ValueError,'release_runtime_incomplete'):
    activate(x,adapter,expected_hosts=frozenset(),policy_loader=lambda *a,**kw:{'hosts':{}})
   self.assertEqual(adapter.switched,[])
 def test_unsafe_archive_path_fails_before_switch(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'bundle.zip';valid_bundle(p)
   with zipfile.ZipFile(p,'a') as archive:archive.writestr('../outside','unsafe')
   sha=hashlib.sha256(p.read_bytes()).hexdigest()
   x=Release('c'*40,p,sha,p,'d'*64);adapter=Adapter(x)
   with self.assertRaisesRegex(ValueError,'release_bundle_unsafe_path'):
    activate(x,adapter,expected_hosts=frozenset(),policy_loader=lambda *a,**kw:{'hosts':{}})
   self.assertEqual(adapter.switched,[])