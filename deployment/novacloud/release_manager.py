"""Fail-closed release transaction for an existing NovaCloud vacancy installation.

The caller supplies an authorized deployment adapter. This module never elevates
privileges, changes production paths itself, or relaxes service security.
"""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import re
import json
import zipfile

COMMIT = re.compile(r"[0-9a-f]{40}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class Release:
    commit: str
    bundle: Path
    checksum: str
    policy: Path
    policy_checksum: str


def validate(release: Release, *, expected_hosts: frozenset, policy_loader):
    if not COMMIT.fullmatch(release.commit) or not SHA256.fullmatch(release.checksum):
        raise ValueError('invalid_release_identity')
    if not release.bundle.is_file() or hashlib.sha256(release.bundle.read_bytes()).hexdigest() != release.checksum:
        raise ValueError('release_bundle_checksum_mismatch')
    # Reject incomplete bundles before any adapter can stage or switch.
    required = {
        'deployment/novacloud/vacancy_broker.py',
        'deployment/novacloud/connector_task.py',
        'deployment/novacloud/connector_egress.py',
        'deployment/novacloud/freehire_guest.py',
        'ingestion/src/vacature_ingestion/vacancy_review_policy.py',
        'ingestion/src/vacature_ingestion/joint_intake.py',
        'application-assistant/runner.cjs',
    }
    try:
        with zipfile.ZipFile(release.bundle) as archive:
            members = archive.namelist()
            if len(members) != len(set(members)) or not required <= set(members):
                raise ValueError('release_runtime_incomplete')
            if any(name.startswith('/') or '..' in Path(name).parts for name in members):
                raise ValueError('release_bundle_unsafe_path')
            if archive.testzip() is not None:
                raise ValueError('release_bundle_corrupt')
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError('release_bundle_invalid') from exc
    policy = policy_loader(release.policy_checksum, release.policy, running_commit=release.commit)
    if frozenset(policy['hosts']) != expected_hosts:
        raise ValueError('egress_scope_changed')
    return policy


def activate(release: Release, adapter, *, expected_hosts: frozenset, policy_loader):
    """Switch only via a pre-authorized adapter with verified rollback.

    An adapter must implement existing() / stage() / preflight() / switch() /
    healthy() / restore() / matches(). No direct systemd or marker writes here.
    """
    validate(release, expected_hosts=expected_hosts, policy_loader=policy_loader)
    previous = adapter.existing()
    if not adapter.preflight(previous, release):
        raise RuntimeError('release_preflight_blocked')
    # Staging may have already changed mutable state when it fails. Restore
    # the existing release on every failure after the preflight boundary.
    try:
        adapter.stage(release)
        if not adapter.healthy(release, staging=True):
            raise RuntimeError('staging_health_failed')
        adapter.switch(release)
        if not adapter.healthy(release, staging=False) or not adapter.matches(release):
            raise RuntimeError('production_readback_failed')
    except Exception:
        try:
            adapter.restore(previous)
            if not adapter.healthy(previous, staging=False) or not adapter.matches(previous):
                raise RuntimeError('rollback_verification_failed')
        except Exception as recovery_error:
            raise RuntimeError('rollback_verification_failed') from recovery_error
        raise
    return {'state': 'active', 'commit': release.commit, 'previous_commit': previous.commit}