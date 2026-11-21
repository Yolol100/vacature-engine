#!/usr/bin/env python3
"""Fail-closed public-data contract. No network, credentials, or private Register reads."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from ipaddress import ip_address
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, unquote, urlsplit

ROOT_FIELDS = frozenset({
    "schema_version", "generated_at", "registry_snapshot_date", "source_count",
    "sources", "google", "observations", "summary",
})
SOURCE_FIELDS = frozenset({
    "source_id", "status", "checked_at", "browser", "candidate_count",
    "coverage", "url", "site_index_status", "site_index_candidates",
})
GOOGLE_FIELDS = frozenset({
    "status", "browser", "candidate_count", "query", "search_index",
    "engines_used", "blocked_engine_count", "source_id",
})
OBSERVATION_FIELDS = frozenset({
    "source_id", "source_type", "job_id", "employer", "title", "url",
    "published_hint", "location", "description", "evidence", "review_status",
})
SUMMARY_FIELDS = frozenset({
    "registered", "delegated_fastlane", "attempted", "http_ok",
    "browser_rendered", "discovered", "saved_in_report", "elapsed_sec",
    "source_error_counts", "source_error_total",
})
REQUIRED_SOURCE = SOURCE_FIELDS - {"site_index_status", "site_index_candidates"}
REQUIRED_OBSERVATION = OBSERVATION_FIELDS
REQUIRED_SUMMARY = SUMMARY_FIELDS - {"source_error_counts", "source_error_total"}
NO_ERROR_STATUSES = frozenset({"http_200", "delegated_fastlane", "not_attempted_test_limit"})
PRIVATE_KEYS = frozenset({
    "token", "access_token", "refresh_token", "id_token", "api_key",
    "secret", "password", "passwd", "auth", "authorization", "session",
    "session_id", "email", "phone", "applicant", "candidate_email",
    "resume", "cv", "signature", "sig", "private_key", "client_secret",
})
EMAIL = re.compile(r"(?i)[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}")
CREDENTIAL = re.compile(
    r"(?i)\b(?:bearer\s+[a-z0-9._~+/-]{18,}|"
    r"gh[pousr]_[a-z0-9_]{20,}|sk-(?:proj-)?[a-z0-9_-]{20,}|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)"
)
MOBILE_NL = re.compile(r"(?<!\d)(?:\+31[\s().-]?6|06)[\s().-]?(?:\d[\s().-]?){8}(?!\d)")
FIELD_NAME = re.compile(r"^[a-z0-9_-]{1,120}$")
MAX_PUBLIC_BYTES = 1_500_000


def _fail(category: str) -> None:
    # Do not echo data, keys from untrusted documents, URL query strings, or secrets.
    raise ValueError("public report rejected: " + category)


def _shape(value: object, allowed: frozenset[str],
           required: frozenset[str], category: str) -> dict:
    if not isinstance(value, dict):
        _fail(category + "_not_object")
    if set(value) - allowed or required - set(value):
        _fail(category + "_fields")
    return value


def _text(value: object, category: str) -> str:
    if not isinstance(value, str) or len(value) > 10_000:
        _fail(category + "_text")
    decoded = unquote(value)
    if EMAIL.search(decoded) or CREDENTIAL.search(decoded) or MOBILE_NL.search(decoded):
        _fail(category + "_private_content")
    return value


def _url(value: object, category: str) -> None:
    s = _text(value, category)
    if len(s) > 1600 or re.search(r"[\s\x00-\x1f<>\\]", s):
        _fail(category + "_unsafe_url")
    try:
        parsed = urlsplit(s)
        hostname = (parsed.hostname or "").lower()
        if (parsed.scheme != "https" or not hostname or "." not in hostname
                or parsed.username or parsed.password
                or parsed.port not in (None, 443)
                or hostname in {"localhost"} or hostname.endswith((".local", ".internal", ".invalid"))
                or parsed.fragment):
            _fail(category + "_unsafe_url")
        try:
            ip_address(hostname)
        except ValueError:
            pass
        else:
            _fail(category + "_ip_literal")
        if any(k.lower() in PRIVATE_KEYS for k, _ in parse_qsl(
                parsed.query, keep_blank_values=True)):
            _fail(category + "_private_query")
    except (UnicodeError, ValueError) as exc:
        # A deliberately raised ValueError contains only an approved category.
        if isinstance(exc, ValueError) and str(exc).startswith("public report rejected: "):
            raise
        _fail(category + "_invalid_url")


def _checked_record(value: dict, allowed: frozenset[str],
                    required: frozenset[str], category: str) -> dict:
    record = _shape(value, allowed, required, category)
    for key, item in record.items():
        if isinstance(item, str):
            _text(item, category)
        elif isinstance(item, list):
            if key != "engines_used" or len(item) > 20:
                _fail(category + "_unexpected_array")
            for element in item:
                _text(element, category)
        elif type(item) not in (int, float):
            _fail(category + "_unexpected_type")
    return record


def _counter(sources: list[dict]) -> dict[str, int]:
    result: dict[str, int] = {}
    for source in sources:
        status = source["status"]
        if status not in NO_ERROR_STATUSES:
            result[status] = result.get(status, 0) + 1
    return dict(sorted(result.items()))


def validate_public_report(report: object, expected_sources: int | None = None) -> dict:
    report = _shape(report, ROOT_FIELDS, ROOT_FIELDS, "root")
    if type(report["schema_version"]) is not int or report["schema_version"] != 1:
        _fail("schema_version")
    if type(report["source_count"]) is not int or report["source_count"] < 1:
        _fail("source_count")
    if expected_sources is not None and report["source_count"] != expected_sources:
        _fail("unexpected_registry_size")
    timestamp = _text(report["generated_at"], "generated_at")
    try:
        generated = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if generated.tzinfo is None or generated.astimezone(timezone.utc).year < 2020:
            _fail("generated_at")
    except ValueError as exc:
        if str(exc).startswith("public report rejected: "):
            raise
        _fail("generated_at")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", _text(
            report["registry_snapshot_date"], "registry_snapshot_date")):
        _fail("registry_snapshot_date")
    if not isinstance(report["sources"], list) or not isinstance(report["google"], list) or not isinstance(report["observations"], list):
        _fail("arrays")
    if len(report["sources"]) != report["source_count"]:
        _fail("source_count_mismatch")
    if len(report["observations"]) > 150 or len(report["google"]) > 100:
        _fail("entry_limit")
    ids = set()
    for item in report["sources"]:
        row = _checked_record(item, SOURCE_FIELDS, REQUIRED_SOURCE, "source")
        if (not row["source_id"] or not FIELD_NAME.fullmatch(row["source_id"])
                or not FIELD_NAME.fullmatch(row["status"]) or row["source_id"] in ids):
            _fail("source_identity")
        ids.add(row["source_id"])
        if type(row["candidate_count"]) is not int or row["candidate_count"] < 0:
            _fail("source_candidate_count")
        _url(row["url"], "source")
    for item in report["google"]:
        row = _checked_record(item, GOOGLE_FIELDS, frozenset({"status"}), "google")
        if not FIELD_NAME.fullmatch(row["status"]):
            _fail("google_status")
    for item in report["observations"]:
        row = _checked_record(item, OBSERVATION_FIELDS, REQUIRED_OBSERVATION, "observation")
        if row["review_status"] != "unverified":
            _fail("verification_claim")
        _url(row["url"], "observation")
        if row["job_id"].startswith("https://"):
            _url(row["job_id"], "job_identity")
    summary = _shape(report["summary"], SUMMARY_FIELDS, REQUIRED_SUMMARY, "summary")
    for key, value in summary.items():
        if key == "source_error_counts":
            if not isinstance(value, dict) or any(
                    not isinstance(k, str) or not FIELD_NAME.fullmatch(k)
                    or type(v) is not int or v < 0 for k, v in value.items()):
                _fail("source_error_counts")
            if value != _counter(report["sources"]):
                _fail("source_error_counts_mismatch")
        elif key == "elapsed_sec":
            if type(value) not in (int, float) or not (0 <= value < 86400):
                _fail("elapsed_sec")
        elif type(value) is not int or value < 0:
            _fail("summary_count")
    if (summary["registered"] != report["source_count"]
            or summary["attempted"] != sum(bool(s["checked_at"]) for s in report["sources"])
            or summary["delegated_fastlane"] != sum(s["status"] == "delegated_fastlane" for s in report["sources"])
            or summary["http_ok"] != sum(s["status"] == "http_200" for s in report["sources"])
            or summary["browser_rendered"] != sum(s["browser"] == "rendered" for s in report["sources"])
            or summary["saved_in_report"] != len(report["observations"])
            or ("source_error_total" in summary and summary["source_error_total"] != sum(_counter(report["sources"]).values()))):
        _fail("summary_mismatch")
    return {"sources": report["source_count"], "observations": len(report["observations"]),
            "source_errors": sum(_counter(report["sources"]).values())}


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a public-only snapshot before publication")
    parser.add_argument("path", type=Path)
    parser.add_argument("--expected-sources", type=int, default=None)
    args = parser.parse_args()
    try:
        data = args.path.read_bytes()
        if len(data) > MAX_PUBLIC_BYTES:
            _fail("size_limit")
        report = json.loads(data)
        result = validate_public_report(report, args.expected_sources)
    except (OSError, ValueError, TypeError, UnicodeError):
        print("BLOCKED_PUBLIC_REPORT: public-data safety/shape validation failed", file=sys.stderr)
        return 2
    print("PASS_PUBLIC_REPORT: sources={sources} observations={observations} source_errors={source_errors}".format(**result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
