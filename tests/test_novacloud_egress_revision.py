import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from deployment.novacloud.connector_egress import load_policy, scoped_reader

class EgressRevisionTests(unittest.TestCase):
 def test_plan_hash_mismatch(self):
  with self.assertRaisesRegex(ValueError, "egress_plan_hash_mismatch"):
   scoped_reader({"plan_sha256":"a"*64,"tasks":[]},{"plan_sha256":"b"*64,"hosts":{}})

 def test_revision_bound_and_unapproved_host(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'policy.json'
   doc=dict(schema='novacloud-vacancy-egress-v1',engine_commit='a'*40,plan_sha256='b'*64,created_at='test',hosts={'example.org':'8.8.8.8'})
   p.write_text(json.dumps(doc));digest=hashlib.sha256(p.read_bytes()).hexdigest()
   with patch('os.geteuid',return_value=0):
    self.assertEqual(load_policy(digest,p,running_commit='a'*40)['engine_commit'],'a'*40)
    with self.assertRaisesRegex(ValueError,'invalid_egress_policy'):load_policy(digest,p,running_commit='c'*40)
    with self.assertRaisesRegex(ValueError,'egress_hash_mismatch'):load_policy('d'*64,p,running_commit='a'*40)
    doc['hosts']={'localhost':'127.0.0.1'};p.write_text(json.dumps(doc));digest=hashlib.sha256(p.read_bytes()).hexdigest()
    with self.assertRaises(ValueError):load_policy(digest,p,running_commit='a'*40)
