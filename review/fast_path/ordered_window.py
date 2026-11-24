"""Offline review prototype: bounded rolling fetches with ordered delivery.

This module doesn't do network I/O or write SQLite. The caller must validate
its whole plan and assign provider-group keys before calling it. Fetchers own
their timeout/retry policies and should convert individual failures to results
so a failure cannot be mistaken for an empty successful source.
"""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Callable, Hashable, Iterator, Sequence, TypeVar

T = TypeVar("T")
R = TypeVar("R")


def ordered_window(
    items: Sequence[T],
    fetch: Callable[[T], R],
    group: Callable[[T], Hashable],
    *,
    workers: int = 3,
    window: int = 8,
) -> Iterator[tuple[T, R]]:
    """Use at most one in-flight fetch per provider and emit in input order."""
    if type(workers) is not int or type(window) is not int or not 1 <= workers <= 3 or not workers <= window <= 8:
        raise ValueError("Worker/window budget exceeds the review limits")
    items = tuple(items)
    groups = tuple(group(item) for item in items)
    if any(key is None or key == "" for key in groups):
        raise ValueError("Every source needs a provider rate-limit group")
    # Validate hashability for all groups before starting network callbacks.
    set(groups)
    ready = {}
    inflight = {}
    active_groups = set()
    next_emit = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            while next_emit < len(items):
                pending_indices = {index for index, _ in inflight.values()}
                for i in range(next_emit, min(len(items), next_emit + window)):
                    if len(inflight) >= workers:
                        break
                    key = groups[i]
                    if i not in ready and i not in pending_indices and key not in active_groups:
                        inflight[pool.submit(fetch, items[i])] = (i, key)
                        active_groups.add(key)
                if next_emit in ready:
                    result = ready.pop(next_emit).result()
                    item = items[next_emit]
                    next_emit += 1
                    yield item, result
                else:
                    done, _ = wait(inflight, return_when=FIRST_COMPLETED)
                    for future in done:
                        i, key = inflight.pop(future)
                        active_groups.remove(key)
                        ready[i] = future
        finally:
            for future in inflight:
                future.cancel()
