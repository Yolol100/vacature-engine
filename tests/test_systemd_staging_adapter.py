import unittest
from unittest.mock import patch
from deployment.novacloud.systemd_staging_adapter import SystemdStagingAdapter,UNIT

class RestrictedSystemdAdapterTests(unittest.TestCase):
 def test_reject_unapproved_service(self):
  adapter=object.__new__(SystemdStagingAdapter)
  with self.assertRaises(PermissionError):adapter._run('restart','ssh.service')
 def test_reject_unapproved_command(self):
  adapter=object.__new__(SystemdStagingAdapter)
  with self.assertRaises(PermissionError):adapter._run('disable',UNIT)
 def test_exact_argv_no_shell(self):
  adapter=object.__new__(SystemdStagingAdapter)
  with patch('subprocess.run') as call:
   adapter._run('is-active',UNIT)
   call.assert_called_once()
   args,kwargs=call.call_args
   self.assertEqual(args[0],['/usr/bin/systemctl','is-active',UNIT])
   self.assertNotIn('shell',kwargs)
