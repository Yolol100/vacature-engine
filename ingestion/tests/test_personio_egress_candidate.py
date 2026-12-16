import json
import unittest
import socket
from unittest.mock import patch
from vacature_ingestion.free_ats_candidate import completed, ipv4_pin, scoped_plan
from vacature_ingestion.source_batch import StopScan
from test_current_discovery import config
from pathlib import Path

class CandidateEgressTests(unittest.TestCase):
    def test_exact_hosts_and_closed_egress(self):
        p = Path(__file__).resolve().parents[1] / 'egress-candidate' / 'personio-egress.json'
        c = json.loads(p.read_text())
        self.assertEqual(set(c['hosts']), {'verdure.jobs.personio.de', 'mtr-rechtsanwaltsgesellschaft-mbh.jobs.personio.de'})
        self.assertEqual(c['systemd_policy']['IPAddressDeny'], 'any')
        self.assertFalse(c['activation'])
        self.assertEqual(c['limits']['max_batch'], 8)
        self.assertEqual(c['limits']['max_response_bytes'], 1048576)
        self.assertEqual(c['limits']['timeout_seconds'], 7)
        self.assertEqual(c['limits']['retry_count'], 0)
    def test_dns_refuses_unpinned_or_nonpublic_answer(self):
        host, ip = "verdure.jobs.personio.de", "18.238.243.111"
        def row(addr):
            return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, 443))
        for values in ([row("18.238.243.55")], [row(ip), row("127.0.0.1")]):
            with patch("vacature_ingestion.free_ats_candidate.socket.getaddrinfo", return_value=values):
                with self.assertRaises(StopScan):
                    ipv4_pin(host, ip)
        with patch("vacature_ingestion.free_ats_candidate.socket.getaddrinfo", return_value=[row(ip)]):
            self.assertEqual(ipv4_pin(host, ip), ip)

    def test_exact_nine_and_no_foreign_policy(self):
        specs = json.loads((Path(__file__).resolve().parents[1] / "source-specs.deploy.json").read_text())
        self.assertEqual(len(scoped_plan(config(), specs)["tasks"]), 9)
        with self.assertRaises(ValueError):
            scoped_plan({**config(), "allowed_work_locations": "DE"}, specs)

    def test_returned_partial_receipt_is_not_acceptance(self):
        r = {"register_writes": 0, "verified_count": 0}
        self.assertFalse(completed("searxng", dict(r, status="blocked")))
        self.assertTrue(completed("searxng", dict(r, status="completed")))
        tasks = [{"url": str(i), "status": "complete_query", "pages": 1} for i in range(9)]
        self.assertTrue(completed("ats", dict(r, tasks=tasks)))
        tasks[4].update(status="blocked", pages=0)
        self.assertFalse(completed("ats", dict(r, tasks=tasks)))
