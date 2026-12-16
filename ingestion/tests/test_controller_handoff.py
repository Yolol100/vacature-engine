import unittest
from unittest.mock import patch
from vacature_ingestion.controller_handoff import controller_to_worker
from test_current_discovery import plan

class ControllerWorkerTests(unittest.TestCase):
    def test_requires_isolated_worker(self):
        with self.assertRaises(ValueError):
            controller_to_worker(plan())
    def test_refuses_untrusted_result(self):
        with patch('vacature_ingestion.controller_handoff.collect', return_value={'plan_sha256':'a'*64, 'hits': []}):
            with patch('vacature_ingestion.controller_handoff.subprocess.run') as run:
                with self.assertRaises(FileNotFoundError):
                    controller_to_worker(plan(), worker_command=['/usr/bin/false'])
                run.assert_called_once()