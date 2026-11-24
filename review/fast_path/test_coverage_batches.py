import unittest
from coverage_batches import plan_batches


class CoverageBatchTests(unittest.TestCase):
    def rows(self):
        names = ['lever', 'job-board', *(f'company-{i}' for i in range(11))]
        return [{'source_id': name, 'status': 'active'} for name in names]

    def test_complete_partition_and_stable_order(self):
        rows = self.rows()
        first = plan_batches(rows, [])
        self.assertEqual(first, plan_batches(list(reversed(rows)), []))
        self.assertEqual([len(i) for i in first], [6, 6, 1])
        self.assertEqual(len({r['source_id'] for b in first for r in b}), len(rows))
        self.assertTrue(all(r['live_result'] == 'not_run' for b in first for r in b))

    def test_missing_tenant_does_not_count_provider_or_imply_zero(self):
        rows = self.rows()
        specs = [
            {'source_id':'lever','adapter':'lever','account':'present',
             'options':{'registry_source_id':'company-0'}},
            {'source_id':'lever','adapter':'lever','account':'absent',
             'options':{'registry_source_id':'company-99'}},
            {'source_id':'job-board','adapter':'serpapi_google','account':'optional'},
        ]
        flat = {r['source_id']:r for b in plan_batches(rows, specs) for r in b}
        self.assertEqual(flat['lever']['adapter_instances'], ['lever:present'])
        self.assertEqual(flat['company-0']['mapping'], 'direct_adapter')
        self.assertEqual(flat['job-board']['mapping'], 'needs_route')
        self.assertEqual(flat['company-0']['live_result'], 'not_run')
        self.assertNotIn('company-99', flat)

    def test_duplicate_active_register_id_is_fatal(self):
        rows = self.rows()
        with self.assertRaises(ValueError):
            plan_batches([*rows, rows[0]], [])
