"""Private review imports must not require the HTML extraction packages."""

import subprocess
import sys
import unittest
from pathlib import Path


class PrivateReviewOfflineImportTests(unittest.TestCase):
    def test_review_import_and_extraction_fail_closed_without_html_dependencies(self):
        root = Path(__file__).resolve().parents[2]
        code = r'''
import importlib.abc
import sys

sys.path[:0] = sys.argv[1:]

class NoHtmlDependencies(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".", 1)[0] in {"extruct", "trafilatura"}:
            raise ModuleNotFoundError(fullname, name=fullname)

sys.meta_path.insert(0, NoHtmlDependencies())

def offline_guard(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo",
                 "socket.gethostbyname", "socket.sendto"}:
        raise RuntimeError("Network not allowed in private review import test")

sys.addaudithook(offline_guard)

from vacature_ingestion.current_discovery import prepare_registered_review
from vacature_ingestion.final_review import assessment_context, validate_assessment
from vacature_ingestion.adapters import ADAPTERS
from vacature_ingestion.adapters.jsonld import _structured_payloads, _fallback_page_text

assert callable(prepare_registered_review)
assert callable(assessment_context)
assert callable(validate_assessment)
assert "jsonld" in ADAPTERS
assert "extruct" not in sys.modules and "trafilatura" not in sys.modules

for fn, args, required in (
    (_structured_payloads, ("<html/>", "https://example.org/"), "extruct"),
    (_fallback_page_text, ("<html/>",), "trafilatura"),
):
    try:
        fn(*args)
    except ModuleNotFoundError as exc:
        assert exc.name == required, exc.name
    else:
        raise AssertionError("Real extraction must fail closed without " + required)
'''
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", code,
             str(root / "src"), str(root / "ingestion" / "src")],
            capture_output=True, text=True, timeout=15, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
