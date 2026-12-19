"""Isolated filesystem rehearsal only. Refuses any non-test root.

This is not a production deployment adapter; systemd authorization remains separate.
"""
from pathlib import Path
import os

class StagingReleaseAdapter:
    def __init__(self, root, previous, *, health):
        self.root = Path(root).resolve()
        if self.root.name != 'vacancy-release-test' or not (self.root/'TEST_ONLY').is_file():
            raise PermissionError('isolated_staging_root_required')
        self.current = previous
        self.health = health
        self._write_state(previous)

    def _write_state(self, release):
        for filename, value in (('ENGINE_COMMIT', release.commit), ('ACTIVE_REVISION', release.commit),
                                ('EGRESS_POLICY_SHA256', release.policy_checksum)):
            target = self.root/filename
            temp = self.root/(filename+'.next')
            temp.write_text(value+'\n')
            os.replace(temp,target)
        self.current = release

    def existing(self):return self.current
    def preflight(self, previous, release):return (self.root/'TEST_ONLY').is_file()
    def stage(self, release):
        self.staged = release
    def healthy(self, release, staging):return self.health(release,staging)
    def switch(self, release):self._write_state(release)
    def restore(self, previous):self._write_state(previous)
    def matches(self, release):
        return all((self.root/name).read_text().strip()==value for name,value in
                   (('ENGINE_COMMIT',release.commit),('ACTIVE_REVISION',release.commit),
                    ('EGRESS_POLICY_SHA256',release.policy_checksum)))
