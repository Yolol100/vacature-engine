"""Manual, owner-gated Freehire guest page. No redirect, write, or arbitrary URL."""
import http.client
import ipaddress
import json
import math
import socket
import ssl
import sys
from urllib.parse import urlencode

from connector_task import ACTIVE_REVISION, BASE, REVISIONS, validate_snapshot

HOST = "freehire.me"
PATH = "/api/v1/jobs/search"
LEGACY_TERMS = ("WordPress", "WooCommerce", "Elementor", "Gutenberg", "ACF", "Advanced Custom Fields")
TARGETED_EXTRA_TERMS = ('title:WordPress OR title:WooCommerce OR title:Elementor OR title:Gutenberg OR title:"Advanced Custom Fields"', 'title:"WP Developer" OR title:"WP Engineer" OR title:"WP Webmaster" OR title:"Woo Commerce" OR title:"Word Press"', '"Advanced Custom Fields"', '"WordPress plugin" OR "WordPress theme" OR "WordPress support" OR "WordPress hosting" OR "WordPress website"',)
TERMS = LEGACY_TERMS + TARGETED_EXTRA_TERMS
TARGETED_MAX_RECORDS = 100
MAX_BYTES = 512 * 1024
MAX_LIMIT = 20
MAX_WINDOW = 10000

def parameters(request):
    term, limit, offset = request["term"], request["limit"], request["offset"]
    if term not in TERMS or type(limit) is not int or type(offset) is not int or not (1 <= limit <= MAX_LIMIT and 0 <= offset <= MAX_WINDOW-limit):
        raise ValueError("invalid_guest_search")
    if term in TARGETED_EXTRA_TERMS and offset + limit > TARGETED_MAX_RECORDS:
        raise ValueError("targeted_page_budget_exceeded")
    data = validate_snapshot(request["snapshot_json"].encode("utf-8"), request["sha256"], request["run_id"])
    if data["bindings"]:
        raise ValueError("guest_search_does_not_accept_bindings")
    config = data["config"]
    sys.path.insert(0, str(BASE / ACTIVE_REVISION / "src"))
    try:
        from vacature_engine.current_search_policy import current_scope, revised_policy, v5_policy
        revised = revised_policy(config)
        v5 = v5_policy(config)
        if not current_scope(config):
            raise ValueError("current_policy_required")
    finally:
        sys.path.pop(0)
    days = int(config["max_posting_age_days"])
    floor = float(config["min_monthly_salary_eur"])
    if (config["target_role_families"] != "wordpress_ecosystem" or config["vacancy_search_mode"] != "api_ats_feed_first"
            or not math.isfinite(floor) or (revised and (days != 28 or floor != 0))
            or (v5 and (days != 30 or floor != 2500))
            or (not v5 and not revised and (not 1 <= days <= 14 or floor <= 0))):
        raise ValueError("current_policy_required")
    return {"q":term, "countries":"NL", "regions":"eu,global", "work_mode":"remote", "posted_within_days":days,
            "sort":"posted_at", "order":"desc", "limit":limit, "offset":offset}

def approved_pin(policy):
    if policy["engine_commit"] != REVISIONS[ACTIVE_REVISION] or HOST not in policy["hosts"]:
        raise ValueError("freehire_host_not_approved")
    pin = str(ipaddress.IPv4Address(policy["hosts"][HOST]))
    if not ipaddress.ip_address(pin).is_global:
        raise ValueError("invalid_guest_pin")
    return pin

class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, pin):
        super().__init__(HOST, 443, timeout=6, context=ssl.create_default_context())
        self.pin = pin
    def connect(self):
        sock = socket.create_connection((self.pin, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=HOST)
        except BaseException:
            sock.close()
            raise

def read_page(request, policy):
    params = parameters(request)
    pin = approved_pin(policy)
    ips = {row[4][0] for row in socket.getaddrinfo(HOST, 443, socket.AF_INET, socket.SOCK_STREAM)}
    if pin not in ips:
        raise ValueError("freehire_dns_pin_changed")
    conn = PinnedHTTPS(pin)
    try:
        conn.request("GET", PATH + "?" + urlencode(params), headers={"Accept":"application/json","Accept-Encoding":"identity","User-Agent":"Webactueel-personal-vacancy-discovery/1.0"})
        res = conn.getresponse()
        # Do not follow redirects, retry refusals, or request paid fields.
        if res.status != 200 or res.getheader("Content-Type", "").split(";",1)[0].strip().lower() != "application/json":
            raise ValueError("guest_api_unavailable")
        raw = res.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("guest_response_too_large")
        obj = json.loads(raw)
    finally:
        conn.close()
    if not isinstance(obj, dict) or not isinstance(obj.get("data"), list) or not isinstance(obj.get("meta"), dict):
        raise ValueError("invalid_guest_response")
    meta = obj["meta"]
    if (any(type(meta.get(k)) is not int for k in ("offset","limit","total")) or meta["offset"] != params["offset"]
            or meta["limit"] != params["limit"] or meta["total"] < 0 or len(obj["data"]) > params["limit"]
            or any(not isinstance(x,dict) for x in obj["data"])):
        raise ValueError("invalid_guest_page")
    return {"state":"discovery_only","query":params["q"],"response":obj,
            "verification_status":"discovery_only","verified_count":0,"final_score_authorized":False,
            "coverage_claim":"partial","history_check_pending":True}
