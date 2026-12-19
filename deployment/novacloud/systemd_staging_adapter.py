"""Restricted systemd adapter for a pre-existing, isolated vacancy staging unit.

No production paths, service names, arbitrary commands, sudo or shell expansion.
"""
from pathlib import Path
import hashlib
import json
import subprocess
from .staging_release_adapter import StagingReleaseAdapter

UNIT = 'wa-vacancy-stage.service'
SOCKET = 'wa-vacancy-stage.socket'
ROOT = Path('/tmp/wa-broker-staging-20261219/vacancy-release-test')


class SystemdStagingAdapter(StagingReleaseAdapter):
    def __init__(self, previous, *, health):
        super().__init__(ROOT, previous, health=health)

    def _run(self, action, unit):
        if action not in ('restart', 'is-active') or unit not in (UNIT, SOCKET):
            raise PermissionError('unapproved_systemd_operation')
        return subprocess.run(['/usr/bin/systemctl', action, unit], check=True,
                              capture_output=True, text=True, timeout=15)

    def preflight(self, previous, release):
        if not super().preflight(previous, release):
            return False
        # A release must not start unless the isolated service and socket are
        # already active. No production service may be substituted.
        return all(self._run('is-active', unit).stdout.strip() == 'active'
                   for unit in (UNIT, SOCKET))

    def switch(self, release):
        super().switch(release)
        self._run('restart', SOCKET)
        self._run('restart', UNIT)

    def restore(self, previous):
        super().restore(previous)
        self._run('restart', SOCKET)
        self._run('restart', UNIT)

    def healthy(self, release, staging):
        if staging:
            return self.health(release, True)
        # A successful restart is not sufficient: require the caller's actual
        # broker/socket health probe for the requested release.
        return self.health(release, False) and self.matches(release)

    def matches(self, release):
        return super().matches(release) and all(
            self._run('is-active', unit).stdout.strip() == 'active'
            for unit in (UNIT, SOCKET))