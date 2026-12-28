"""Root-pinned egress policy for the fixed data-first vacancy scan."""
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import stat
import socket

POLICY = Path('/opt/novacloud-vacancy/egress-policy.json')
SHA = re.compile(r'[0-9a-f]{64}\Z')
HOST = re.compile(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\Z')


def load_policy(expected, path=POLICY, *, running_commit):
    if not isinstance(running_commit, str) or not re.fullmatch(r'[0-9a-f]{40}', running_commit):
        raise ValueError('running_engine_commit_required')
    if not isinstance(expected, str) or not SHA.fullmatch(expected):
        raise ValueError('egress_hash_required')
    path = Path(path)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022 or st.st_size > 256*1024:
        raise ValueError('unsafe_egress_policy')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('egress_hash_mismatch')
    p = json.loads(raw)
    if set(p) != {'schema','engine_commit','plan_sha256','created_at','hosts'} or p['schema'] != 'novacloud-vacancy-egress-v1' or p['engine_commit'] != running_commit or not SHA.fullmatch(p['plan_sha256']):
        raise ValueError('invalid_egress_policy')
    if not isinstance(p['hosts'], dict) or not 1 <= len(p['hosts']) <= 2000:
        raise ValueError('invalid_egress_hosts')
    for host, ip in p['hosts'].items():
        if not isinstance(host,str) or not HOST.fullmatch(host) or '.' not in host:
            raise ValueError('invalid_egress_host')
        addr=ipaddress.IPv4Address(ip)
        if not addr.is_global or addr.is_reserved or addr.is_multicast or addr.is_loopback:
            raise ValueError('nonpublic_egress')
    return p


def select_approved_ipv4(host, approved_ip, stop_scan):
    # Validate every DNS answer, including IPv6, before using the existing pin.
    # DNS ordering or an additional public address cannot grant new egress.
    infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = {ipaddress.ip_address(item[4][0]) for item in infos}
    if not addresses or any(not ip.is_global or ip.is_multicast or
                            ip.is_reserved or ip.is_loopback for ip in addresses):
        raise stop_scan('nonpublic_dns')
    ipv4 = {str(ip) for ip in addresses if ip.version == 4}
    if not ipv4:
        raise stop_scan('no_public_ipv4', 'unavailable')
    if approved_ip not in ipv4:
        raise stop_scan('connector_egress_dns_changed')
    return approved_ip


def scoped_reader(plan, policy):
    if plan.get('plan_sha256') != policy.get('plan_sha256'):
        raise ValueError('egress_plan_hash_mismatch')
    from vacature_ingestion.source_batch import PublicReader, StopScan, safe_url
    approved=dict(policy['hosts'])
    current={safe_url(t['base_url']).hostname for t in plan['tasks']}

    class ScopedReader(PublicReader):
        def _raw(self,url,limit=6_000_000):
            host=safe_url(url).hostname
            if host not in current or host not in approved:
                raise StopScan('connector_egress_host_not_approved')
            if host not in self.ips:
                self.ips[host]=select_approved_ipv4(host, approved[host], StopScan)
            return super()._raw(url,limit)

    return ScopedReader()
