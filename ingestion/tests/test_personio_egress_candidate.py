import json
import unittest
from pathlib import Path

class CandidateEgressTests(unittest.TestCase):
    def test_exact_hosts_and_closed_egress(self):
        p = Path(__file__).resolve().parents[1] / 'egress-candidate' / 'personio-egress.json'
        c = json.loads(p.read_text())
        self.assertEqual(c['hosts'], ['verdure.jobs.personio.de', 'mtr-rechtsanwaltsgesellschaft-mbh.jobs.personio.de'])
        self.assertEqual(c['systemd_policy']['IPAddressDeny'], 'any')
        self.assertFalse(c['activation'])
        self.assertEqual(c['limits']['max_batch'], 8)
        self.assertEqual(c['limits']['max_response_bytes'], 1048576)
        self.assertEqual(c['limits']['timeout_seconds'], 7)
        self.assertEqual(c['limits']['retry_count'], 0)