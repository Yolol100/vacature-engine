import unittest
from audit_ledger import reconcile


class AuditLedgerTest(unittest.TestCase):
    roster = [{"id": "sample", "batch": 9}]
    index = [{"id": "sample", "checked_mode": "indexed_public",
              "classification": "complete_snapshot", "evidence_url": "https://example.com/jobs",
              "evidence": "Two advertised cards found", "next": "Test direct route"}]

    def run_ledger(self, direct):
        return reconcile(self.roster, direct, self.index, batch_count=1, batch_size=1)

    def test_indexed_counts_do_not_promote_failed_probe(self):
        results = self.run_ledger([{"id": "sample", "batch": 9, "status": "dns_failed"}])
        self.assertEqual(results[0]["indexed_outcome"], "indexed_scope_reconciled")
        self.assertFalse(results[0]["direct_complete"])

    def test_transport_success_alone_is_not_coverage(self):
        results = self.run_ledger([{"id": "sample", "batch": 9, "status": "readable"}])
        self.assertFalse(results[0]["direct_complete"])

    def test_unreadable_probe_cannot_claim_empty(self):
        with self.assertRaises(ValueError):
            self.run_ledger([{"id": "sample", "batch": 9, "status": "dns_failed",
                              "validated_coverage": "explicit_empty"}])

    def test_missed_or_duplicated_rows_are_invalid(self):
        row = {"id": "sample", "batch": 9, "status": "dns_failed"}
        for bad in ([], [row, row], [{**row, "batch": 10}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_ledger(bad)
