"""Candidate-only ATS egress. No production or register mutation."""
import ipaddress
import socket
from urllib.parse import urlsplit

from .current_discovery import data_first_plan
from .source_batch import PublicReader, StopScan, digest, safe_url

PERSONIO = frozenset({"verdure.jobs.personio.de", "mtr-rechtsanwaltsgesellschaft-mbh.jobs.personio.de"})
PRIOR = frozenset({"apply.workable.com"})
EXACT = PERSONIO | PRIOR
MAX_BYTES = 1048576
MAX_RECORDS = 1000
MAX_BATCH = 8
TIMEOUT = 7


def scoped_plan(config, specs):
    expected_location = "REMOTE_GENERAL" if config.get("vacancy_policy_revision") == "andrew-2026-12-20-v3" else "NL"
    if config.get("allowed_work_locations") != expected_location:
        raise ValueError("Current policy work-location scope required")
    a = data_first_plan(config, specs)
    b = data_first_plan(config, specs, include_release_candidates=True)
    old = {t["task_id"] for t in a["tasks"]}
    added = [t for t in b["tasks"] if t["task_id"] not in old]
    if len(added) != 4 or {urlsplit(t["base_url"]).hostname for t in added} != EXACT:
        raise ValueError("Unexpected candidate routes")
    if any(t.get("max_response_bytes") != MAX_BYTES or t.get("max_records") != MAX_RECORDS for t in added):
        raise ValueError("Candidate task budget changed")
    b["tasks"] = added
    ids = {t["task_id"] for t in added}
    b["sources"] = [{**row, "task_ids": [k for k in row["task_ids"] if k in ids]}
                    for row in b["sources"] if ids.intersection(row["task_ids"])]
    b["plan_sha256"] = digest({k: v for k, v in b.items() if k != "plan_sha256"})
    return b


def ipv4_pin(host, pin):
    try:
        p = ipaddress.IPv4Address(pin)
        answers = {ipaddress.ip_address(row[4][0]) for row in
                   socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except (ValueError, OSError) as e:
        raise StopScan("candidate_dns_unavailable", "unavailable") from e
    if not answers or any(not a.is_global or a.is_reserved or a.is_multicast for a in answers):
        raise StopScan("candidate_dns_nonpublic")
    if p not in answers:
        raise StopScan("candidate_dns_pin_changed")
    return str(p)


def scoped_reader(pins):
    if set(pins) != EXACT or any(not ipaddress.IPv4Address(ip).is_global
                                 or ipaddress.IPv4Address(ip).is_multicast
                                 or ipaddress.IPv4Address(ip).is_reserved for ip in pins.values()):
        raise ValueError("Exactly three public hostname pins required")

    class CandidateReader(PublicReader):
        def _raw(self, url, limit=MAX_BYTES):
            host = safe_url(url).hostname
            if host not in pins:
                raise StopScan("candidate_egress_host_not_approved")
            if host not in self.ips:
                self.ips[host] = ipv4_pin(host, pins[host])
            return super()._raw(url, min(limit, MAX_BYTES))

    return CandidateReader(timeout=TIMEOUT)


def completed(stage, receipt):
    """A returned receipt is not success unless the actual stage closed."""
    if receipt.get("verified_count") != 0 or receipt.get("register_writes") != 0:
        return False
    if stage == "searxng":
        return receipt.get("status") == "completed"
    if stage != "ats":
        return False
    tasks = receipt.get("tasks", ())
    return (len(tasks) == 4 and len({item["url"] for item in tasks}) == 4
            and all(item.get("pages", 0) > 0 and item.get("status") == "complete_query"
                    for item in tasks))