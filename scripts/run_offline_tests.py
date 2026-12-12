"""Run the existing unittest suites without making network requests.

This process-local audit guard complements mocked provider fixtures. It is
not an operating-system sandbox and does not guard arbitrary subprocesses.
"""
from __future__ import annotations

import argparse
import sys
import unittest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-s", "--start-directory", required=True)
    parser.add_argument("-p", "--pattern", default="test_*.py")
    args = parser.parse_args()
    attempts = []
    denied = {
        "socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
        "socket.gethostbyname_ex", "socket.gethostbyaddr", "socket.sendto",
        "socket.sendmsg",
    }

    def guard(event, _args):
        if event in denied:
            attempts.append(event)
            raise RuntimeError("Network access forbidden in offline regression tests")

    sys.addaudithook(guard)
    suite = unittest.defaultTestLoader.discover(args.start_directory, pattern=args.pattern)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"Offline regression: {result.testsRun} tests, {len(attempts)} network attempts")
    if attempts:
        # A violation is distinct from an assertion failure, including for
        # mutation smoke. A test that catches the guard exception still fails.
        return 2
    if not result.testsRun:
        return 3
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
