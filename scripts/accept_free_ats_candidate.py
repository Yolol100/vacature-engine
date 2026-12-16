"""Run only the PR #448 candidate in transient systemd units, never production."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ingestion/src"), str(ROOT / "src")]

from vacature_ingestion.controller_handoff import controller_to_worker, worker_main
from vacature_ingestion.current_discovery import external_query_plan
from vacature_ingestion.free_ats_candidate import EXACT, MAX_BATCH, completed, ipv4_pin, scoped_plan, scoped_reader
from vacature_ingestion.source_batch import report, run_batch


def unit(mode, pins=None):
    command = ["/usr/bin/systemd-run", "--quiet", "--pipe", "--wait", "--collect",
               "-p", "User=novacloud-vacancy", "-p", "NoNewPrivileges=yes",
               "-p", "ProtectSystem=strict", "-p", "ProtectHome=yes",
               "-p", "PrivateTmp=yes", "-p", "WorkingDirectory=/",
               "-p", "IPAddressDeny=any", "-p", "RuntimeMaxSec=80s"]
    if pins is None:
        command += ["-p", "RestrictAddressFamilies=AF_UNIX"]
    else:
        command += ["-p", "RestrictAddressFamilies=AF_INET AF_UNIX",
                    "-p", "IPAddressAllow=" + " ".join(sorted({*pins.values(), "127.0.0.53"}))]
    return [*command, "/usr/bin/python3", "-IB", str(Path(__file__).resolve()), mode]


def ats_main():
    packet = json.loads(sys.stdin.buffer.read(32769))
    specs = json.loads((ROOT / "ingestion/source-specs.deploy.json").read_text())
    plan, pins = scoped_plan(packet["config"], specs), packet["pins"]
    reader = scoped_reader(pins)
    with TemporaryDirectory(prefix="vacancy-ats-qa-") as td, redirect_stdout(sys.stderr):
        checkpoint = Path(td) / "checkpoint.json"
        for _ in range(2):
            result = run_batch(plan, checkpoint, reader=reader, limit=MAX_BATCH,
                               workers=4, page_cap=1, retry_transient=False)
    tasks = []
    for item in plan["tasks"]:
        task = result["tasks"][item["task_id"]]
        tasks.append({"url": item["base_url"], "status": task["status"],
                      "reason": task.get("reason"), "pages": len(task["pages"]),
                      "discovery_count": len(task["candidates"]),
                      "provider_records": sum(page["record_count"] for page in task["pages"])})
    receipt = report(plan, result, target=plan["current_search_policy"]["target"])
    fields = ("run_id", "registry_snapshot_sha256", "config_snapshot_sha256", "active_source_ids", "sources")
    print(json.dumps({"tasks": tasks, "registered_receipt": {k: receipt[k] for k in fields},
                      "verified_count": 0, "register_writes": 0}))


def ats_launch(config, pins):
    preflight = {name: ipv4_pin(name, ip) for name, ip in pins.items()}
    proc = subprocess.run(unit("ats", pins), input=json.dumps({"config": config, "pins": pins}).encode(),
                          stdout=subprocess.PIPE, check=True, timeout=90)
    return {"dns_pins": preflight, **json.loads(proc.stdout)}


def search_launch(report, gaps):
    plan = external_query_plan(report, reviewed_role_urls=[], registered_phase_closed=True,
                               documented_gaps=gaps, today=datetime.now(ZoneInfo("Europe/Amsterdam")).date())
    result = controller_to_worker(plan, worker_command=unit("import"))
    return {"status": result["provider_status"], "reason": result["provider_reason"],
            "queue": len(result["queue"]), "held": len(result["held_discovery_only"]),
            "plan_sha256": result["controller_plan_sha256"],
            "register_writes": result["register_writes"], "verified_count": result["verified_count"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["controller", "ats", "import"])
    p.add_argument("--policy")
    p.add_argument("--registered-receipt")
    args = p.parse_args()
    if args.mode == "ats":
        return ats_main()
    if args.mode == "import":
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        except OSError:
            pass
        else:
            probe.close()
            raise RuntimeError("Offline importer unexpectedly permits AF_INET")
        return worker_main()
    policy = json.loads(Path(args.policy).read_text())
    registered = json.loads(Path(args.registered_receipt).read_text()) if args.registered_receipt else None
    personio = json.loads((ROOT / "ingestion/egress-candidate/personio-egress.json").read_text())
    if personio["activation"] or personio["systemd_policy"]["IPAddressDeny"] != "any":
        raise ValueError("Refusing non-candidate configuration")
    pins = {**policy["prior_pins"], **personio["hosts"]}
    if set(pins) != EXACT:
        raise ValueError("Unexpected allowlist")
    if registered is None:
        ats = ats_launch(policy["config"], pins)
        receipt = ats.pop("registered_receipt")
        print(json.dumps({"stage": "ats", **ats}), flush=True)
        gaps = {row["source_id"]: f"Observed bounded ATS gap: {row.get('reason') or 'provider aggregate or partial pagination'}"
                for row in receipt["sources"] if row["status"] != "checked_content"
                or row.get("pagination_complete") is not True}
        result = search_launch(receipt, gaps)
        print(json.dumps({"stage": "searxng", **result}), flush=True)
        if not completed("ats", ats) or not completed("searxng", result):
            raise SystemExit(2)
        return
    with ThreadPoolExecutor(max_workers=2) as pool:
        ats = pool.submit(ats_launch, policy["config"], pins)
        search = pool.submit(search_launch, registered["report"], registered["gaps"])
        errors = []
        for name, future in (("ats", ats), ("searxng", search)):
            try:
                result = future.result()
                result.pop("registered_receipt", None)
                if not completed(name, result):
                    errors.append(name)
                print(json.dumps({"stage": name, **result}), flush=True)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                errors.append(name)
                print(json.dumps({"stage": name, "state": "blocked", "error": str(exc)}), flush=True)
        if errors:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
