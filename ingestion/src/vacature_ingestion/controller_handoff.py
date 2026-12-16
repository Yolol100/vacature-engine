"""Controller-only collection; a private, bounded pipe to the isolated worker."""
from __future__ import annotations

import json
import subprocess
import sys

from .searxng_handoff import MAX_FILE_BYTES, collect, import_handoff


def _encode(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("Handoff exceeds byte budget")
    return raw


def worker_import(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_FILE_BYTES:
        raise ValueError("Handoff exceeds byte budget")
    packet = json.loads(raw)
    if not isinstance(packet, dict) or set(packet) != {"plan", "handoff"}:
        raise ValueError("Invalid controller packet")
    return import_handoff(**packet, registered_role_urls=[], prior_role_urls=[],
                          seen_external_urls=[])


def controller_to_worker(plan, *, worker_command=None):
    """Collect on the trusted controller and import through an inherited pipe.

    The configured systemd command is supplied by the deployment, never by a
    request or by provider output. Workers receive no files or credentials.
    """
    if (not isinstance(worker_command, (list, tuple)) or not worker_command
            or not all(isinstance(arg, str) and arg for arg in worker_command)
            or not worker_command[0].startswith("/")):
        raise ValueError("Explicit isolated worker command required")
    handoff = collect(plan)
    packet = _encode({"plan": plan, "handoff": handoff})
    p = subprocess.run(worker_command, check=True, timeout=90, input=packet,
                       stdout=subprocess.PIPE, env={"PATH": "/usr/bin:/bin"})
    if len(p.stdout) > MAX_FILE_BYTES:
        raise ValueError("Worker result exceeds byte budget")
    result = json.loads(p.stdout)
    if (not isinstance(result, dict)
            or result.get("controller_plan_sha256") != handoff["plan_sha256"]
            or result.get("register_writes") != 0 or result.get("verified_count") != 0
            or result.get("provider_status") != handoff["status"]):
        raise ValueError("Worker violated discovery-only handoff contract")
    return result


def worker_main():
    sys.stdout.buffer.write(_encode(worker_import(sys.stdin.buffer.read(MAX_FILE_BYTES + 1))))


if __name__ == "__main__":
    worker_main()
