"""Review-only persistent alert intent dedupe. No network, scheduler or sender.

The caller must supply canonical exact-role keys and statuses from the existing
eligibility gate. A staged intent is not a delivered message. A failed send
would need an idempotent transport and receipt before any retries are enabled.
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path


def decide(path, observations, *, initialize=False, full_read=False):
    allowed = {"verified_new", "already_known", "pending"}
    items = tuple(observations)
    if any(not isinstance(key, str) or not key.strip() or status not in allowed
           for key, status in items):
        raise ValueError("Expected a canonical role key and known status")
    if len({key for key, _ in items}) != len(items):
        raise ValueError("Canonicalize duplicate roles before recording decisions")
    if initialize and full_read is not True:
        raise ValueError("Cannot establish a silent baseline from partial coverage")
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE TABLE IF NOT EXISTS setup (id INTEGER PRIMARY KEY CHECK(id=1))")
        connection.execute("CREATE TABLE IF NOT EXISTS roles (role_key TEXT PRIMARY KEY, state TEXT NOT NULL)")
        initialized = connection.execute("SELECT 1 FROM setup").fetchone() is not None
        if initialized == initialize:
            raise ValueError("Initialize once before staging new intents")
        if initialize:
            connection.execute("INSERT INTO setup VALUES (1)")
        planned = []
        for key, status in items:
            if status == "pending":
                continue
            state = "silent" if initialize or status == "already_known" else "intent_only"
            inserted = connection.execute(
                "INSERT OR IGNORE INTO roles VALUES (?, ?)", (key, state)
            ).rowcount
            if inserted and state == "intent_only":
                planned.append(key)
        connection.commit()
        return planned
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


class ReviewControls(unittest.TestCase):
    def test_silent_baseline_new_repeat_and_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "private.sqlite"
            self.assertEqual(decide(file, [("old", "verified_new")], initialize=True, full_read=True), [])
            self.assertEqual(decide(file, [("old", "verified_new"), ("fresh", "verified_new"),
                                          ("unknown", "pending"), ("prior", "already_known")]), ["fresh"])
            self.assertEqual(decide(file, [("fresh", "verified_new"), ("unknown", "pending"),
                                          ("prior", "verified_new")]), [])
            self.assertEqual(decide(file, [("unknown", "verified_new")]), ["unknown"])

    def test_partial_baseline_and_duplicate_inputs_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "private.sqlite"
            with self.assertRaises(ValueError):
                decide(file, [], initialize=True, full_read=False)
            with self.assertRaises(ValueError):
                decide(file, [("fresh", "verified_new")])
            decide(file, [], initialize=True, full_read=True)
            with self.assertRaises(ValueError):
                decide(file, [("same", "verified_new"), ("same", "pending")])
            with self.assertRaises(ValueError):
                decide(file, [], initialize=True, full_read=True)
            self.assertEqual(decide(file, [("same", "verified_new")]), ["same"])


if __name__ == "__main__":
    unittest.main()
