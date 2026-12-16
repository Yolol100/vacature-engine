import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from pathlib import Path
from unittest.mock import patch

from vacature_ingestion.controller_handoff import controller_to_worker, worker_import
from vacature_ingestion.searxng_handoff import MAX_FILE_BYTES
from vacature_ingestion.source_batch import digest
from test_current_discovery import plan


class ControllerWorkerTests(unittest.TestCase):
    def test_requires_isolated_worker(self):
        with self.assertRaises(ValueError):
            controller_to_worker(plan())

    def test_refuses_untrusted_result(self):
        p = plan()
        with patch("vacature_ingestion.controller_handoff.collect",
                   return_value={"plan_sha256": digest(p), "hits": [], "status": "completed"}):
            with patch("vacature_ingestion.controller_handoff.subprocess.run",
                       return_value=subprocess.CompletedProcess([], 0, b'{"verified_count":1}')) as run:
                with self.assertRaisesRegex(ValueError, "discovery-only"):
                    controller_to_worker(p, worker_command=["/usr/bin/false"])
                self.assertEqual(json.loads(run.call_args.kwargs["input"])["plan"], p)
                self.assertEqual(run.call_args.kwargs["env"], {"PATH": "/usr/bin:/bin"})

    def test_subprocess_worker_uses_pipe_and_returns_receipt(self):
        p = plan()
        h = {"schema":"controller-searxng-handoff.v1", "plan_sha256":digest(p),
             "engine":"bing", "status":"completed", "reason":"test",
             "attempted_queries":[q["query"] for q in p["queries"]], "hits":[]}
        source = Path(__file__).resolve().parents[1] / "src"
        command = [sys.executable, "-I", "-c",
                   f"import sys; sys.path[:0] = {[str(source), str(source.parents[1] / 'src')]!r};"
                   "from vacature_ingestion.controller_handoff import worker_main; worker_main()"]
        with patch("vacature_ingestion.controller_handoff.collect", return_value=h):
            self.assertEqual(controller_to_worker(p, worker_command=command)["provider_status"], "completed")

    def test_worker_rejects_oversized_or_extra_fields(self):
        for raw in (b" " * (MAX_FILE_BYTES + 1), b'{"endpoint":"x"}'):
            with self.assertRaises(ValueError):
                worker_import(raw)

    def test_existing_discovery_cli_uses_isolated_dispatch(self):
        from vacature_ingestion.current_discovery import main
        p = plan()
        r = {"provider_status": "completed", "queue": [], "register_writes": 0, "verified_count": 0}
        with TemporaryDirectory() as td:
            src, out = Path(td) / "plan.json", Path(td) / "out.json"
            src.write_text(json.dumps(p))
            with patch("vacature_ingestion.controller_handoff.controller_to_worker", return_value=r) as send:
                self.assertEqual(main(["searxng-handoff", "--input", str(src), "--out", str(out)]), 0)
                send.assert_called_once()
                self.assertEqual(send.call_args.args[0], p)
                cmd = send.call_args.kwargs["worker_command"]
                self.assertIn("IPAddressDeny=any", cmd)
                self.assertIn("RestrictAddressFamilies=AF_UNIX", cmd)
                self.assertNotIn("IPAddressAllow", " ".join(cmd))
                self.assertEqual(json.loads(out.read_text()), r)
