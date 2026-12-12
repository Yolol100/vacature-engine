"""Offline domain-relevance benchmark, not a final eligibility or ranking test.

Run on a private labelled JSON reference or the pinned external CSV (no downloads).
Print aggregate confusion matrices only; never export job or candidate text.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"relevant", "not_relevant", "ambiguous"}


def public_cases(path: Path):
    manifest = json.loads((ROOT / "tests/fixtures/wordpress_role_scope_external_labels.json").read_text())
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["csv_sha256"]:
            raise ValueError("External CSV does not match the pinned revision")
    labels = {}
    for label, indices in manifest["labels"].items():
        for i in indices:
            if label not in LABELS or type(i) is not int or i < 0 or i in labels:
                raise ValueError("Invalid public label manifest")
            labels[i] = label
    csv.field_size_limit(1000000)
    cases = []
    total = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for index, row in enumerate(csv.DictReader(stream)):
            total += 1
            if index in labels:
                cases.append({"case": index, "title": row["job_title"],
                              "description": row["job_description"],
                              "domain_label": labels[index]})
    if total != manifest["source_rows"] or len(cases) != len(labels):
        raise ValueError("Public reference inventory differs from its manifest")
    return cases


def evaluate(cases):
    from vacature_engine.simple import VacancyPolicy
    from vacature_ingestion.source_batch import candidate
    from scripts.one_pass_vacancies import _role_hints

    # Only domain-scope inputs are exercised. Other current-policy values do
    # not make an advertisement eligible and are not scored by this benchmark.
    policy = VacancyPolicy(3000, 14, 5, 75, 40, 10,
                           frozenset({"nl", "en"}), high_income_required=True)
    if not isinstance(cases, list) or not cases or len(cases) > 10000:
        raise ValueError("Bounded labelled case list required")
    ids = set()
    counters = {mode: collections.Counter() for mode in
                ("registered_candidate", "ats_review_hints", "direct_review_hints")}
    for row in cases:
        if (not isinstance(row, dict) or not isinstance(row.get("title"), str)
                or not row["title"].strip() or not isinstance(row.get("description"), str)
                or row.get("domain_label") not in LABELS
                or type(row.get("case")) not in (int, str)
                or row["case"] in ids):
            raise ValueError("Invalid or duplicate labelled case")
        ids.add(row["case"])
        role = {"title": row["title"], "description": row["description"],
                "id": str(len(ids)), "company": "Synthetic employer",
                "url": f"https://fixture.example.org/jobs/{len(ids)}"}
        predicted = {
            "registered_candidate": bool(candidate(role, {"kind": "html",
                "source_ids": ["fixture"], "base_url": "https://fixture.example.org/careers"})),
            "ats_review_hints": bool(_role_hints(dict(role, source_type="ats"), policy)),
            "direct_review_hints": bool(_role_hints(dict(role, source_type="employer_direct"), policy)),
        }
        for mode, pred in predicted.items():
            if row["domain_label"] == "ambiguous":
                key = "ambiguous_admitted" if pred else "ambiguous_omitted"
            else:
                truth = row["domain_label"] == "relevant"
                key = "tp" if pred and truth else "tn" if not pred and not truth else "fp" if pred else "fn"
            counters[mode][key] += 1
    results = {}
    for mode, counts in counters.items():
        tp, tn, fp, fn = (counts[k] for k in ("tp", "tn", "fp", "fn"))
        results[mode] = {"tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "precision": round(tp / (tp + fp), 6) if tp + fp else None,
            "recall": round(tp / (tp + fn), 6) if tp + fn else None,
            "ambiguous_admitted": counts["ambiguous_admitted"],
            "ambiguous_omitted": counts["ambiguous_omitted"]}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--reference-json", type=Path)
    inputs.add_argument("--public-csv", type=Path)
    args = parser.parse_args()
    attempts = []
    def guard(event, _args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                     "socket.gethostbyname_ex", "socket.gethostbyaddr",
                     "socket.sendto", "socket.sendmsg"}:
            attempts.append(event)
            raise RuntimeError("Benchmark does not permit network access")
    sys.addaudithook(guard)
    cases = (public_cases(args.public_csv) if args.public_csv
             else json.loads(args.reference_json.read_text(encoding="utf-8"))["cases"])
    results = evaluate(cases)
    print(json.dumps({"scope": "provisional_domain_relevance_only",
                      "cases": len(cases), "results": results,
                      "network_attempts": len(attempts)}, sort_keys=True))
    return 2 if attempts else 0


if __name__ == "__main__":
    raise SystemExit(main())
