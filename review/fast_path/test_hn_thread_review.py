import unittest
from datetime import datetime
from hn_thread_review import reconcile


class ThreadReviewTests(unittest.TestCase):
    now = datetime.fromisoformat("2026-11-24T10:00:00+00:00")
    def test_missing_is_not_implicitly_dead(self):
        rows = [{"id":123,"text":"Jobs","created_at":"2026-11-17T09:59:59+00:00"}]
        parts = reconcile([123,456], rows, now=self.now)
        self.assertEqual((parts["fresh_visible_count"],parts["unresolved_count"]), (0,1))
        self.assertFalse(parts["complete_visible_scope"])
        self.assertTrue(reconcile([123,456], rows, now=self.now,
                                  absent_confirmed=[456])["complete_visible_scope"])

    def test_boundary_and_nested_rows_ignored(self):
        rows = [{"id":123,"text":"Jobs","created_at":"2026-11-17T10:00:00+00:00"},
                {"id":789,"text":"Nested","created_at":"2026-11-24T10:00:00+00:00"}]
        self.assertEqual(reconcile([123],rows,now=self.now)["fresh_visible_count"],1)
        self.assertEqual(reconcile([123],rows,now=self.now)["index_only_count"],1)

    def test_unknown_date_or_wrong_absence_is_not_complete(self):
        rows = [{"id":123,"text":"Jobs","created_at":"2026-11-18T01:02:00"}]
        self.assertFalse(reconcile([123],rows,now=self.now)["complete_visible_scope"])
        with self.assertRaises(ValueError):
            reconcile([123],rows,now=self.now,absent_confirmed=[456])
