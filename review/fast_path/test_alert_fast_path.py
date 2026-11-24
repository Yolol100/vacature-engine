import asyncio
import unittest

from alert_fast_path import Outcome, stream_sources


class FastPathTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_fast_result_does_not_wait_for_slow_source(self):
        released = asyncio.Event()

        async def fetch(source):
            if source == "slow":
                await released.wait()
            return source

        stream = stream_sources(["slow", "fast"], fetch)
        self.assertEqual(await asyncio.wait_for(anext(stream), 0.8),
                         Outcome("fast", "fetched", "fast"))
        released.set()
        self.assertEqual([r.source async for r in stream], ["slow"])

    async def test_bounded_workers_and_duplicate_sources(self):
        working = high = 0

        async def fetch(source):
            nonlocal working, high
            working += 1
            high = max(high, working)
            await asyncio.sleep(0.005)
            working -= 1
            return source

        results = [r async for r in stream_sources(
            ["a", "b", "c", "d", "a"], fetch, concurrency=2)]
        self.assertEqual(high, 2)
        self.assertEqual({r.source for r in results}, {"a", "b", "c", "d"})
        self.assertEqual(len(results), 4)

    async def test_source_timeout_does_not_hide_error_or_fast_result(self):
        async def fetch(source):
            if source == "slow":
                await asyncio.Event().wait()
            if source == "error":
                raise RuntimeError("not surfaced in outcome")
            return 1

        results = {r.source: r.status async for r in stream_sources(
            ["slow", "error", "ok"], fetch, per_source_s=0.04, total_s=0.5)}
        self.assertEqual(results, {
            "slow": "source_timeout", "error": "source_error", "ok": "fetched"})

    async def test_global_timeout_accounts_for_queued_sources(self):
        async def fetch(_):
            await asyncio.Event().wait()

        results = {r.source: r.status async for r in stream_sources(
            ["a", "b", "c"], fetch, concurrency=1, per_source_s=0.05, total_s=0.07)}
        self.assertEqual(results, {
            "a": "source_timeout", "b": "run_timeout", "c": "run_timeout"})

    async def test_closing_stream_cancels_inflight_work(self):
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def fetch(source):
            if source == "fast":
                await started.wait()
                return "fast"
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        stream = stream_sources(["slow", "fast"], fetch)
        self.assertEqual((await anext(stream)).source, "fast")
        await stream.aclose()
        self.assertTrue(cancelled.is_set())

    async def test_slow_consumer_cannot_accept_late_completion(self):
        release = asyncio.Event()

        async def fetch(source):
            if source == "slow_gate":
                await asyncio.sleep(0.055)
            if source == "late":
                await release.wait()
            return source

        stream = stream_sources(["slow_gate", "late"], fetch, concurrency=1, per_source_s=0.09, total_s=0.10)
        self.assertEqual((await anext(stream)).source, "slow_gate")
        await asyncio.sleep(0.06)
        release.set()
        await asyncio.sleep(0.02)
        self.assertEqual([r async for r in stream], [Outcome("late", "run_timeout")])

    async def test_slow_consumer_keeps_already_finished_result(self):
        release, finished = asyncio.Event(), asyncio.Event()

        async def fetch(source):
            if source == "early":
                await release.wait()
                finished.set()
            return source

        stream = stream_sources(["fast", "early"], fetch, per_source_s=0.15, total_s=0.15)
        self.assertEqual((await anext(stream)).source, "fast")
        release.set()
        await asyncio.wait_for(finished.wait(), 0.1)
        await asyncio.sleep(0.18)
        self.assertEqual([r async for r in stream], [Outcome("early", "fetched", "early")])

    async def test_no_sources_no_reads(self):
        async def fetch(_):
            self.fail("must not run")

        self.assertEqual([r async for r in stream_sources([], fetch)], [])
