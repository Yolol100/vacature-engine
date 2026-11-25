from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import threading
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from vacature_ingestion.adapters.jobicy import JobicyAdapter
from vacature_ingestion.http import FetchError, HttpClient, _JobicyGate, _jobicy_retry_delay
from vacature_ingestion.models import SourceSpec
from test_http import FakeResponse


class FakeClock:
    value = 0.0

    def now(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class JobicyRequestGateTests(unittest.TestCase):
    def test_four_instances_share_one_request_clock(self):
        clock = FakeClock()
        starts = []
        gate = _JobicyGate(clock=clock.now, sleep=clock.sleep)
        specs = [SourceSpec("jobicy-api", "discovery_api", "jobicy", tag,
                            options={"tag": tag}) for tag in ("wordpress", "woocommerce", "web", "ui")]

        def open_jobicy(request, *, timeout):
            starts.append(clock.now())
            return FakeResponse(b'{"jobs": []}')

        def fetch(spec):
            return JobicyAdapter().fetch(HttpClient(retries=1), spec)

        with patch("vacature_ingestion.http._JOBICY_GATE", gate), \
             patch("vacature_ingestion.http._JOBICY_OPENER", side_effect=open_jobicy), \
             ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(fetch, specs))
        self.assertEqual(results, [[], [], [], []])
        self.assertEqual(starts, [0, 1, 2, 3])

    def test_retry_after_defers_only_jobicy_and_does_not_retry(self):
        clock = FakeClock()
        gate = _JobicyGate(clock=clock.now, sleep=clock.sleep)
        url = "https://jobicy.com/api/jobs"
        limited = HTTPError(url, 429, "rate limited", {"Retry-After": "120"}, BytesIO())
        with patch("vacature_ingestion.http._JOBICY_GATE", gate), \
             patch("vacature_ingestion.http._JOBICY_OPENER",
                   side_effect=[limited, FakeResponse(b"{}")]) as jobicy, \
             patch("vacature_ingestion.http.urlopen", return_value=FakeResponse(b"{}")) as other:
            for _ in range(4):
                with self.assertRaises(FetchError) as captured:
                    HttpClient(retries=3).get_json(url)
                self.assertEqual((captured.exception.category, captured.exception.status),
                                 ("rate_limited", 429))
            self.assertEqual(jobicy.call_count, 1)
            self.assertEqual(HttpClient().get_json("https://other.example/jobs"), {})
            other.assert_called_once()
            clock.value = 119.9
            with self.assertRaises(FetchError):
                HttpClient().get_text("https://jobicy.com/feed")
            clock.value = 120
            self.assertEqual(HttpClient().get_json(url), {})
            self.assertEqual(jobicy.call_count, 2)

    def test_http_date_and_malformed_retry_after(self):
        self.assertEqual(_jobicy_retry_delay("Thu, 01 Jan 1970 00:02:00 GMT", now=30), 90)
        self.assertEqual(_jobicy_retry_delay(None, now=30), 3600)
        self.assertEqual(_jobicy_retry_delay("invalid", now=30), 3600)

    def test_non_jobicy_request_does_not_wait_for_inflight_jobicy(self):
        entered, employer_done = threading.Event(), threading.Event()
        gate = _JobicyGate()

        def open_jobicy(request, *, timeout):
            entered.set()
            if not employer_done.wait(2):
                raise AssertionError("unrelated host was blocked by Jobicy")
            return FakeResponse(b"{}")

        with patch("vacature_ingestion.http._JOBICY_GATE", gate), \
             patch("vacature_ingestion.http._JOBICY_OPENER", side_effect=open_jobicy), \
             patch("vacature_ingestion.http.urlopen", return_value=FakeResponse(b"{}")), \
             ThreadPoolExecutor(max_workers=2) as pool:
            running = pool.submit(HttpClient().get_json, "https://jobicy.com/api/jobs")
            self.assertTrue(entered.wait(2))
            try:
                self.assertEqual(HttpClient().get_json("https://other.example/jobs"), {})
            finally:
                employer_done.set()
            self.assertEqual(running.result(timeout=2), {})
