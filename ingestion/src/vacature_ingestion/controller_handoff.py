"""Controller-owned SearXNG collection and isolated, network-free worker import.

The controller writes a private bounded handoff; the worker receives only the
serialized plan and handoff, never a network endpoint or credential.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .searxng_handoff import MAX_FILE_BYTES, collect, import_handoff
from .source_batch import atomic_json


def controller_to_worker(plan, *, worker_command=None):
    """Collect on controller, then import in a separately invoked worker.

    worker_command must be a trusted local executable configured by the owner;
    it receives only file paths, and must run under the worker's isolation.
    """
    if not worker_command or not isinstance(worker_command, (list, tuple)):
        raise ValueError('Explicit isolated worker command required')
    handoff = collect(plan)
    if len(json.dumps(handoff).encode('utf-8')) > MAX_FILE_BYTES:
        raise ValueError('Controller handoff too large')
    with TemporaryDirectory(prefix='wa-controller-handoff-') as directory:
        root = Path(directory)
        os.chmod(root, 0o700)
        plan_path, handoff_path, output_path = (root / x for x in ('plan.json', 'handoff.json', 'result.json'))
        atomic_json(plan_path, plan)
        atomic_json(handoff_path, handoff)
        for path in (plan_path, handoff_path):
            os.chmod(path, 0o600)
        command = [*worker_command, str(plan_path), str(handoff_path), str(output_path)]
        subprocess.run(command, check=True, timeout=90, env={'PATH': '/usr/bin:/bin'})
        with output_path.open('rb') as f:
            raw = f.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError('Worker result too large')
        result = json.loads(raw)
        if result.get('controller_plan_sha256') != handoff['plan_sha256'] or result.get('register_writes') != 0 or result.get('verified_count') != 0:
            raise ValueError('Worker violated discovery-only handoff contract')
        return result


def worker_main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        raise ValueError('Expected plan, handoff and output paths')
    plan_path, handoff_path, out = map(Path, args)
    for path in (plan_path, handoff_path):
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError('Input exceeds bound')
    plan = json.loads(plan_path.read_text())
    handoff = json.loads(handoff_path.read_text())
    result = import_handoff(plan, handoff, registered_role_urls=[], prior_role_urls=[], seen_external_urls=[])
    atomic_json(out, result)


if __name__ == '__main__':
    worker_main()