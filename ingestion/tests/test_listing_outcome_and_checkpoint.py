"""Report evidence (not match counts) and retain atomic task progress offline."""

import importlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_source_batch import FixtureReader, POLICY, plan_for, row, StopScan

batch = importlib.import_module("vacature_ingestion.source_batch")


class ListingProof(TestCase):
    def ledger(self, total, jobs):
        board = row("greenhouse", "https://boards.greenhouse.io", "ats", "official_ats")
        company = row("example-company", "https://example.com/careers", "employer_direct", "official_careers")
        spec = {"source_id": "greenhouse", "adapter": "greenhouse", "account": "example",
                "options": {"registry_source_id": "example-company"}}
        plan = batch.routes_for([board, company], [spec], POLICY)
        task, = plan["tasks"]
        url = batch.task_url(task, {"cursor": None, "page": 1})
        return self.scan(plan, FixtureReader({url: {"jobs": jobs, "meta": {"total": total}}}))

    def scan(self, plan, reader):
        with TemporaryDirectory() as folder:
            state = batch.run_batch(plan, Path(folder) / "state.json", reader=reader, workers=1)
        return batch.report(plan, state)

    def test_empty_exact_tenant_does_not_mean_empty_provider(self):
        result = self.ledger(0, [])
        lookup = {v["source_id"]: v for v in result["sources"]}
        self.assertEqual(lookup["example-company"]["listing_outcome"], "empty_tenant_listing")
        self.assertEqual(lookup["greenhouse"]["listing_outcome"], "listing_unconfirmed")
        self.assertEqual(sum(result["listing_outcome_counts"].values()), 2)
        self.assertEqual(result["verified_count"], 0)

    def test_incomplete_zero_is_not_empty(self):
        result = self.ledger(2, [])
        self.assertEqual(result["listing_outcome_counts"], {"listing_unconfirmed": 2})

    def test_actual_records_do_not_mean_qualified_vacancies(self):
        result = self.ledger(1, [{"id": 123, "title": "Support Manager",
                                  "absolute_url": "https://boards.greenhouse.io/example/jobs/123"}])
        self.assertEqual(result["listing_outcome_counts"], {"records_observed": 2})
        self.assertEqual(result["verified_count"], 0)
        self.assertEqual(result["shortlist"], [])

    def test_blocked_or_never_planned_are_not_empty(self):
        plan = plan_for(row("blocked-site", "https://example.com/jobs"),
                        row("google-jobs", "https://www.google.com/search"))
        result = self.scan(plan, FixtureReader({"https://example.com/jobs": StopScan("http_403")}))
        self.assertEqual(result["listing_outcome_counts"], {"blocked": 1, "not_reached": 1})

    def test_terminal_page_and_finished_timestamp_written_together(self):
        url = "https://example.com/jobs"
        plan = plan_for(row("site", url))
        t, = plan["tasks"]
        recorded = []
        real = batch.atomic_json

        def save(path, state):
            item = state["tasks"][t["task_id"]]
            recorded.append((item["status"], len(item["pages"]), bool(item.get("finished_at"))))
            return real(path, state)

        with patch.object(batch, "atomic_json", side_effect=save):
            self.scan(plan, FixtureReader({url: b'<a href="/jobs/1">WordPress Developer</a>'}))
        self.assertEqual(recorded, [("not_reached", 0, False), ("in_progress", 0, False),
                                    ("partial", 1, True), ("partial", 1, True)])

    def test_intermediate_page_remains_durable_before_next_network_call(self):
        import json
        plan = plan_for(row("himalayas", "https://himalayas.app/jobs"))
        task = plan["tasks"][0]
        target, = [t for t in plan["tasks"] if t["task_id"] == task["task_id"]]
        # Keep a single task under test without changing the public planner.
        plan["tasks"] = [target]
        plan["sources"][0]["task_ids"] = [target["task_id"]]
        plan["plan_sha256"] = batch.digest({k:v for k,v in plan.items() if k!="plan_sha256"})
        with TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            class Reader:
                reads = 0

                def get(self, url):
                    self.reads += 1
                    if self.reads == 2:
                        previous = json.loads(path.read_text())["tasks"][target["task_id"]]
                        assert previous["status"] == "in_progress"
                        assert len(previous["pages"]) == 1
                        assert previous["cursor"] is not None
                        raise TimeoutError()
                    return {"status": 200, "content_type": "application/json"}, b'{"jobs":[{"id":"1","title":"WordPress Developer"}]}'
            reader = Reader()
            state = batch.run_batch(plan, path, reader=reader, workers=1)
        self.assertEqual(reader.reads, 2)
        stored = state["tasks"][target["task_id"]]
        self.assertEqual(stored["status"], "unavailable")
        self.assertEqual(len(stored["pages"]), 1)
        self.assertEqual(batch.report(plan, state)["listing_outcome_counts"], {"records_observed": 1})
