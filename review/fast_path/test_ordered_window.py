import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from statistics import median

from ordered_window import ordered_window

JOBS = [('job-' + str(i), 'host-' + str(i % 3)) for i in range(16)]


class OrderedWindowTests(unittest.TestCase):
    def test_can_start_next_batch_while_slow_tail_is_in_flight(self):
        later_started = threading.Event()

        def fetch(item):
            if item == JOBS[7] and not later_started.wait(3):
                raise AssertionError("Another provider in the next batch did not start")
            if item == JOBS[8]:
                later_started.set()
            return item[0]

        self.assertEqual(list(ordered_window(JOBS, fetch, lambda x: x[1])),
                         [(job, job[0]) for job in JOBS])

    def test_budget_provider_exclusion_and_input_order(self):
        lock = threading.Lock()
        active = set()
        calls = []
        high = 0

        def fetch(item):
            nonlocal high
            with lock:
                self.assertNotIn(item[1], active)
                active.add(item[1])
                calls.append(item)
                high = max(high, len(active))
            time.sleep(.005)
            with lock:
                active.remove(item[1])
            return {"ok": item != JOBS[5]}

        output = list(ordered_window(JOBS, fetch, lambda x: x[1]))
        self.assertEqual(high, 3)
        self.assertCountEqual(calls, JOBS)
        self.assertEqual([x[0] for x in output], JOBS)
        self.assertEqual([x[0] for x in output if not x[1]["ok"]], [JOBS[5]])

    def test_invalid_plan_does_not_start_fetch(self):
        for kwargs in ({'workers': 4}, {'window': 9}, {'window': 2}):
            with self.assertRaises(ValueError):
                list(ordered_window(JOBS, self.fail, lambda x: x[1], **kwargs))
        with self.assertRaises(ValueError):
            list(ordered_window(JOBS, self.fail, lambda x: '' if x == JOBS[-1] else x[1]))

    def test_empty_plan(self):
        self.assertEqual(list(ordered_window([], self.fail, self.fail)), [])


def benchmark():
    def fetch(item):
        time.sleep(.15 if item in (JOBS[7], JOBS[15]) else .015)
        return {"ok": item != JOBS[5]}

    def baseline():
        result = []
        for offset in (0, 8):
            batch = JOBS[offset:offset + 8]
            with ThreadPoolExecutor(max_workers=3) as pool:
                result.extend(zip(batch, pool.map(fetch, batch)))
        return result

    def revised():
        return list(ordered_window(JOBS, fetch, lambda x: x[1]))

    results = {"fixed": [], "rolling": []}
    for i in range(6):
        outputs = {}
        pair = [("fixed", baseline), ("rolling", revised)]
        for name, run in (pair if i % 2 == 0 else reversed(pair)):
            start = time.perf_counter()
            outputs[name] = run()
            results[name].append(time.perf_counter() - start)
        assert outputs["fixed"] == outputs["rolling"]
    for name, values in results.items():
        print(f"{name}: median {median(values):.3f}s; samples {[round(x, 3) for x in values]}")


if __name__ == "__main__":
    benchmark()
