"""Durable, offline one-time review receipt claims using SQLite transactions."""
import sqlite3
import time
from pathlib import Path
from .secure_handoff_mock import verify_mock

class ReplayGuard:
    def __init__(self, database_path, *, ttl_seconds=86400):
        if ttl_seconds < 60: raise ValueError('invalid ttl')
        self.database_path = str(Path(database_path))
        self.ttl_seconds = ttl_seconds
        with self._db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS claims (run_id TEXT PRIMARY KEY, report_hash TEXT NOT NULL, expires_at INTEGER NOT NULL)')
    def _db(self):
        db=sqlite3.connect(self.database_path,timeout=5,isolation_level=None)
        db.execute('PRAGMA busy_timeout=5000')
        return db
    def accept(self, headers, body, expected_token, *, now=None):
        result=verify_mock(headers,body,expected_token)
        if result['status']!='accepted_dry_run': return result
        now=int(time.time() if now is None else now)
        run=body['run_id']
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            # Expired IDs remain reserved: never permit replay even after TTL.
            old=db.execute('SELECT 1 FROM claims WHERE run_id=?',(run,)).fetchone()
            if old:
                db.execute('ROLLBACK')
                return {'status':'rejected','reason':'duplicate_or_replay'}
            db.execute('INSERT INTO claims VALUES (?,?,?)',(run,body['report_sha256'],now+self.ttl_seconds))
            db.execute('COMMIT')
        return result
    def cleanup(self, *, now=None):
        # No automatic deletion of run IDs: retention/archival must preserve replay protection.
        # Cleanup is deliberately a no-op until durable archival is approved.
        return 0

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]