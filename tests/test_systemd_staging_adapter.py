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

class PreflightAndHealthTests(unittest.TestCase):
 def test_preflight_refuses_inactive_socket(self):
  from unittest.mock import patch
  adapter=object.__new__(SystemdStagingAdapter)
  adapter.root=__import__('pathlib').Path('/tmp/wa-broker-staging-20261219/vacancy-release-test')
  with patch.object(SystemdStagingAdapter,'_run') as command:
   command.return_value.stdout='inactive\n'
   with patch('deployment.novacloud.staging_release_adapter.StagingReleaseAdapter.preflight',return_value=True):
    self.assertFalse(adapter.preflight(None,None))
 def test_post_switch_requires_broker_health(self):
  adapter=object.__new__(SystemdStagingAdapter)
  adapter.health=lambda release,staging:False
  self.assertFalse(adapter.healthy(None,False))

class RuntimeSwitchGateTests(unittest.TestCase):
 def test_marker_only_switch_fails_closed(self):
  adapter=object.__new__(SystemdStagingAdapter)
  with self.assertRaisesRegex(RuntimeError,'versioned_systemd_execstart_switch_not_implemented'):
   adapter.switch(None)