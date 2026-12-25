"""Isolated filesystem rehearsal only. Refuses any non-test root.

This is not a production deployment adapter; systemd authorization remains separate.
"""
from pathlib import Path
import os
import hashlib
import zipfile

class StagingReleaseAdapter:
    def __init__(self, root, previous, *, health):
        original_root = Path(root)
        if original_root.is_symlink():
            raise PermissionError('staging_root_symlink_forbidden')
        self.root = original_root.resolve()
        if self.root.name != 'vacancy-release-test' or not (self.root/'TEST_ONLY').is_file():
            raise PermissionError('isolated_staging_root_required')
        self.current = previous
        self.health = health
        self._write_state(previous)

    def _write_state(self, release):
        for filename, value in (('ENGINE_COMMIT', release.commit), ('ACTIVE_REVISION', release.commit),
                                ('EGRESS_POLICY_SHA256', release.policy_checksum),
                                ('ACTIVE_RELEASE', release.commit), ('RUNTIME_RELEASE', release.commit),
                                ('EGRESS_POLICY_PATH', str(release.policy))):
            target = self.root/filename
            temp = self.root/(filename+'.next')
            temp.write_text(value+'\n')
            os.replace(temp,target)
        self.current = release

    def existing(self):return self.current
    def preflight(self, previous, release):return (self.root/'TEST_ONLY').is_file()
    def stage(self, release):
        # Stage a complete, validated archive beside the active test release.
        # Refuse symlinks, hardlinks and unexpected archive entries.
        destination = self.root / 'releases' / release.commit
        if destination.is_symlink():
            raise ValueError('staging_release_path_unsafe')
        if destination.exists():
            if not destination.is_dir():
                raise ValueError('staging_release_path_unsafe')
            marker = destination / 'ENGINE_COMMIT'
            if marker.is_symlink() or not marker.is_file() or marker.read_text().strip() != release.commit:
                raise ValueError('staging_release_collision')
        else:
            destination.mkdir(parents=True)
            try:
                with zipfile.ZipFile(release.bundle) as archive:
                    for member in archive.infolist():
                        if member.is_dir():
                            continue
                        if member.filename.startswith('/') or '..' in Path(member.filename).parts:
                            raise ValueError('unsafe_archive_path')
                        if (member.external_attr >> 16) & 0o170000 not in (0, 0o100000):
                            raise ValueError('unsafe_archive_type')
                        target = destination / member.filename
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(archive.read(member))
                (destination / 'ENGINE_COMMIT').write_text(release.commit + '\n')
            except Exception:
                # This is a test-only newly created release directory, not a backup.
                import shutil
                shutil.rmtree(destination)
                raise
        self.staged = release
    def healthy(self, release, staging):return self.health(release,staging)
    def switch(self, release):self._write_state(release)
    def restore(self, previous):self._write_state(previous)
    def matches(self, release):
        return all((self.root/name).read_text().strip()==value for name,value in
                   (('ENGINE_COMMIT',release.commit),('ACTIVE_REVISION',release.commit),
                    ('EGRESS_POLICY_SHA256',release.policy_checksum),
                    ('ACTIVE_RELEASE',release.commit), ('RUNTIME_RELEASE',release.commit),
                    ('EGRESS_POLICY_PATH',str(release.policy))))