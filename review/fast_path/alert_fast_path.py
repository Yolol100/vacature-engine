"""Async, read-only discovery primitive; no schedule, network client or sender."""
import asyncio
import math
from dataclasses import dataclass
from typing import Awaitable, Callable, Sequence


@dataclass(frozen=True)
class Outcome:
    source: str
    status: str
    result: object = None


async def stream_sources(
    source_ids: Sequence[str],
    fetch: Callable[[str], Awaitable[object]],
    *,
    concurrency: int = 3,
    per_source_s: float = 12,
    total_s: float = 45,
):
    """Yield outcomes as sources complete. Caller owns eligibility and delivery.

    The fetch coroutine must be cancellation-cooperative and enforce transport
    deadlines. It should not retry 429s; the caller owns provider cooldowns.
    Select stable IDs from live active, allowed sources before calling.
    """
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or not 1 <= concurrency <= 8:
        raise ValueError("concurrency must be between 1 and 8")
    if not (math.isfinite(per_source_s) and math.isfinite(total_s)
            and 0 < per_source_s <= total_s):
        raise ValueError("invalid deadline")
    if any(not isinstance(s, str) or not s.strip() for s in source_ids):
        raise ValueError("source IDs must be non-empty strings")
    ids = list(dict.fromkeys(source_ids))
    gate = asyncio.Semaphore(concurrency)

    loop = asyncio.get_running_loop()
    end = loop.time() + total_s

    async def one(source):
        async with gate:
            source_end = loop.time() + per_source_s
            deadline = min(source_end, end)
            remaining = deadline - loop.time()
            if remaining <= 0:
                return Outcome(source, "run_timeout")
            try:
                result = await asyncio.wait_for(fetch(source), timeout=remaining)
            except asyncio.TimeoutError:
                status = "run_timeout" if source_end >= end or loop.time() >= end else "source_timeout"
                return Outcome(source, status)
            except Exception:
                status = "run_timeout" if loop.time() >= end else "source_error"
                return Outcome(source, status)
            if loop.time() >= end:
                return Outcome(source, "run_timeout")
            return Outcome(source, "fetched", result)

    tasks = {asyncio.create_task(one(source)): source for source in ids}
    pending = set(tasks)
    try:
        while pending:
            done, pending = await asyncio.wait(
                pending, timeout=max(0, end - loop.time()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                break
            for task in done:
                yield task.result()
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    timed_out = {tasks[task] for task in pending}
    for source in ids:
        if source in timed_out:
            yield Outcome(source, "run_timeout")
