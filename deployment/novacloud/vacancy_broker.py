"""Private, fixed-task vacancy runner; no arbitrary execution interface."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from connector_task import (validate_snapshot, MAX_INPUT, ACTIVE_REVISION,
                            REVISIONS, connector_engine_ready)
from retention import lookup as lookup_retained_run, make_slot as make_retained_slot

SOCKET = '/run/novacloud-vacancy.sock'
CONNECTOR_TASK = Path(__file__).resolve().with_name('connector_task.py')
MAX_REQUEST = 512 * 1024
ROOT = Path('/var/lib/novacloud-vacancy')
MAX_REPORT = 32 * 1024 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
MAX_RUNS = 8
TIMEOUT = 900
PAGE_SIZE = 20
ID = re.compile(r'[0-9a-f]{32}\Z')
SHA = re.compile(r'[0-9a-f]{64}\Z')
PIN = re.compile(r'[0-9a-f]{40}\Z')
FIELDS = {'probe': {'action'}, 'start': {'action', 'run_id'},
          'status': {'action', 'run_id'},
          'page': {'action', 'run_id', 'sha256', 'kind', 'offset'},
          'connector_plan': {'action','run_id','sha256','snapshot_json','compare'},
          'connector_start': {'action','run_id','sha256','snapshot_json'},
          'freehire_search': {'action','run_id','sha256','snapshot_json','term','limit','offset'}}


def validate(request):
    if not isinstance(request, dict) or not isinstance(request.get('action'), str):
        raise ValueError('invalid_request')
    action = request['action']
    if action not in FIELDS:
        raise ValueError('invalid_request')
    keys = set(request)
    expected = FIELDS[action]
    # The published connector schema makes compare optional. Normalize omission
    # to the only safe value (False) instead of rejecting an otherwise valid
    # offline plan before the broker can create its status/receipt record.
    if action == 'connector_plan':
        if keys not in (expected, expected - {'compare'}):
            raise ValueError('invalid_request')
    elif keys != expected:
        raise ValueError('invalid_request')
    if action != 'probe' and (not isinstance(request['run_id'], str) or not ID.fullmatch(request['run_id'])):
        raise ValueError('invalid_run_id')
    if action == 'page' and (not isinstance(request['sha256'], str) or not SHA.fullmatch(request['sha256'])
                             or request['kind'] not in ('sources', 'candidate_discovery')
                             or type(request['offset']) is not int or not 0 <= request['offset'] <= 100000):
        raise ValueError('invalid_page')
    if action in ('connector_plan','connector_start'):
        if not isinstance(request['sha256'],str) or not isinstance(request['snapshot_json'],str):
            raise ValueError('invalid_connector_snapshot')
        if action == 'connector_plan' and request.get('compare', False) is not False:
            raise ValueError('invalid_comparison_flag')
        validate_snapshot(request['snapshot_json'].encode('utf-8'),request['sha256'],request['run_id'])
    if action == 'freehire_search':
        from freehire_guest import TERMS, MAX_LIMIT, MAX_WINDOW, TARGETED_EXTRA_TERMS, TARGETED_MAX_RECORDS
        if not isinstance(request['sha256'],str) or not isinstance(request['snapshot_json'],str):
            raise ValueError('invalid_connector_snapshot')
        if request['term'] not in TERMS or type(request['limit']) is not int or type(request['offset']) is not int or not (1 <= request['limit'] <= MAX_LIMIT and 0 <= request['offset'] <= MAX_WINDOW-request['limit']):
            raise ValueError('invalid_guest_search')
        if request['term'] in TARGETED_EXTRA_TERMS and request['offset'] + request['limit'] > TARGETED_MAX_RECORDS:
            raise ValueError('targeted_page_budget_exceeded')
        data=validate_snapshot(request['snapshot_json'].encode('utf-8'),request['sha256'],request['run_id'])
        if data['bindings']:
            raise ValueError('guest_search_does_not_accept_bindings')
    return action


def save(path, value):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8') as file:
        json.dump(value, file, separators=(',', ':'))
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, path)


def report_at(directory):
    path = directory / 'coverage_report.json'
    if not path.is_file():
        return None, None
    with path.open('rb') as file:
        raw = file.read(MAX_REPORT + 1)
    if len(raw) > MAX_REPORT:
        raise ValueError('report_too_large')
    report = json.loads(raw)
    if not isinstance(report, dict) or report.get('verified_count') != 0 or report.get('shortlist') != []:
        raise ValueError('invalid_discovery_report')
    if not all(isinstance(report.get(k), list) for k in ('sources', 'candidate_discovery')):
        raise ValueError('invalid_discovery_report')
    return hashlib.sha256(raw).hexdigest(), report


class Broker:
    def __init__(self, root, register_id, pin, enabled, credentials, launch=subprocess.Popen):
        self.root = Path(root)
        self.register_id = register_id
        self.pin = pin
        self.enabled = enabled
        self.credentials = credentials
        self.launch = launch
        self.connector_scan_enabled = False
        # Opt-in only; a private archive must be staged separately.
        self.retention_archive_enabled = False
        self.lock = threading.Lock()
        self.active = None
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def ready(self):
        return (self.enabled is True and bool(PIN.fullmatch(self.pin))
                and bool(re.fullmatch(r'[A-Za-z0-9_-]{20,100}', self.register_id))
                and self.credentials is not None and self.credentials.is_file())

    def retained_run(self, run_id):
        archive = self.root / "archive"
        if self.retention_archive_enabled or archive.exists() or archive.is_symlink():
            return lookup_retained_run(self.root.resolve(strict=True), run_id)
        path = self.root / run_id
        return path if path.exists() else None

    def reserve_run_capacity(self):
        if sum(1 for p in self.root.iterdir() if ID.fullmatch(p.name)) < MAX_RUNS:
            return None
        if not self.retention_archive_enabled:
            return {'state': 'blocked', 'reason': 'retention_limit'}
        try:
            result = make_retained_slot(
                self.root.resolve(strict=True),
                protected_ids=([self.active] if self.active else []),
                max_active=MAX_RUNS)
        except (OSError, ValueError, TypeError):
            return {'state': 'blocked', 'reason': 'retention_archive_unavailable'}
        return result if result['state'] == 'blocked' else None

    def freehire_policy(self):
        if not self.connector_scan_enabled or not connector_engine_ready():
            raise ValueError('connector_scan_gate_disabled')
        from connector_egress import load_policy
        from freehire_guest import approved_pin
        policy=load_policy(os.environ.get('NOVA_VACANCY_EGRESS_SHA256',''), running_commit=REVISIONS[ACTIVE_REVISION])
        approved_pin(policy)
        return policy

    def freehire_ready(self):
        try:
            self.freehire_policy()
            return True
        except (OSError,ValueError,TypeError,ImportError):
            return False

    def handle(self, request):
        action = validate(request)
        if action == 'probe':
            try:
                canary = subprocess.run([sys.executable, '-I', '-c', 'print("NOVA_FIXED_PYTHON_OK")'],
                                        cwd=self.root, env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'},
                                        shell=False, stdin=subprocess.DEVNULL, capture_output=True, timeout=3)
                python_ok = canary.returncode == 0 and canary.stdout.strip() == b'NOVA_FIXED_PYTHON_OK'
            except (OSError, subprocess.TimeoutExpired):
                python_ok = False
            legacy_ready = self.ready()
            connector_ready = self.connector_scan_enabled and connector_engine_ready()
            return {'state': 'configured' if (legacy_ready or connector_ready) else 'disabled',
                    'legacy_state': 'configured' if legacy_ready else 'disabled',
                    'connector_state': 'configured' if connector_ready else 'disabled',
                    'legacy_route_retired': True,
                    'fixed_python_ok': python_ok,
                    'connector_plan_available': CONNECTOR_TASK.is_file(),
                    'retention_archive_enabled': self.retention_archive_enabled,
                    'connector_live_scan_enabled': self.connector_scan_enabled,
                    'connector_engine_commit': REVISIONS[ACTIVE_REVISION] if connector_ready else None,
                    'python': sys.version.split()[0], 'configured_pin': self.pin if PIN.fullmatch(self.pin) else None,
                    'freehire_guest_read_enabled': self.freehire_ready()}
        if action == 'freehire_search':
            from freehire_guest import read_page
            with self.lock:
                if self.active is not None:
                    return {'state':'blocked','reason':'runner_busy'}
                return read_page(request,self.freehire_policy())
        if action in ('connector_plan','connector_start'):
            return self.connector_request(request)
        run_id = request['run_id']
        with self.lock:
            existing = self.retained_run(run_id)
            directory = existing or self.root / run_id
            status_path = directory / 'status.json'
            if action == 'start':
                return {'state': 'blocked', 'reason': 'retired_legacy_live_route'}
            if not status_path.is_file():
                return {'state': 'not_found'}
            if action == 'status':
                return self.status(directory, run_id)
            sha, report = report_at(directory)
            if report is None or sha != request['sha256']:
                return {'state': 'snapshot_changed', 'sha256': sha}
            items = report[request['kind']]
            start = request['offset']
            end = min(start + PAGE_SIZE, len(items))
            if start >= len(items):
                return {'state': 'discovery_only', 'sha256': sha, 'total': len(items),
                        'offset': start, 'items': [], 'next_offset': None}
            while end > start:
                result = {'state': 'discovery_only', 'sha256': sha, 'total': len(items),
                          'offset': start, 'items': items[start:end],
                          'next_offset': end if end < len(items) else None}
                if len(json.dumps(result, ensure_ascii=True).encode('utf-8')) + 1 <= MAX_RESPONSE:
                    return result
                end -= 1
            return {'state': 'blocked', 'reason': 'page_item_too_large',
                    'sha256': sha, 'offset': start, 'total': len(items)}

    def connector_request(self, request):
        run_id, sha = request['run_id'], request['sha256']
        is_plan = request['action'] == 'connector_plan'
        raw = request['snapshot_json'].encode('utf-8')
        with self.lock:
            existing = self.retained_run(run_id)
            directory = existing or self.root / run_id
            if existing is not None:
                receipt_path = directory / 'connector-request.json'
                if not receipt_path.is_file() or json.loads(receipt_path.read_text()) != {'sha256':sha,'action':request['action'],'compare':request.get('compare',False)}:
                    return {'state':'blocked','reason':'run_id_conflict'}
                if is_plan and (directory/'connector-plan.json').is_file():
                    return json.loads((directory/'connector-plan.json').read_text())
                return self.status(directory,run_id)
            if not is_plan and not self.connector_scan_enabled:
                return {'state':'blocked','reason':'connector_live_egress_not_approved'}
            if self.active is not None:
                return {'state':'blocked','reason':'runner_busy'}
            blocked = self.reserve_run_capacity()
            if blocked:
                return blocked
            directory.mkdir(mode=0o700)
            save(directory/'connector-request.json',{'sha256':sha,'action':request['action'],'compare':request.get('compare',False)})
            save(directory/'status.json',{'state':'running','started_at':time.time()})
            self.active = run_id
            env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','HOME':str(directory)}
            if is_plan:
                try:
                    plans=[]
                    for revision in (ACTIVE_REVISION,):
                        result=subprocess.run([sys.executable,'-I','-B',str(CONNECTOR_TASK),'plan',revision,run_id,sha],input=raw,env=env,cwd=directory,capture_output=True,timeout=8,check=True)
                        plan=json.loads(result.stdout)
                        if plan['input_sha256'] != sha or plan['state'] != 'plan_only' or plan['network_pages'] != 0 or plan['verified_count'] != 0:
                            raise ValueError('invalid_plan_receipt')
                        plans.append(plan)
                    out={'state':'plan_finished','run_id':run_id,'input_sha256':sha,'plans':plans,'verified_count':0,'network_pages':0}
                    save(directory/'connector-plan.json',out)
                    save(directory/'status.json',{'state':'plan_finished','finished_at':time.time()})
                    return out
                except Exception:
                    save(directory/'status.json',{'state':'failed','reason':'connector_plan_failed'})
                    return {'state':'failed','reason':'connector_plan_failed','run_id':run_id}
                finally:
                    self.active=None
            try:
                with (directory/'connector-input.json').open('xb') as f:
                    f.write(raw); f.flush(); os.fsync(f.fileno())
                env['NOVA_VACANCY_EGRESS_SHA256']=os.environ.get('NOVA_VACANCY_EGRESS_SHA256','')
                process=self.launch([sys.executable,'-I','-B',str(CONNECTOR_TASK),'scan',ACTIVE_REVISION,run_id,sha,str(directory)],env=env,cwd=directory,shell=False,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            except Exception:
                (directory/'connector-input.json').unlink(missing_ok=True)
                save(directory/'status.json',{'state':'failed','reason':'launch_failed'})
                self.active=None
                return {'state':'failed','reason':'launch_failed'}
            threading.Thread(target=self.wait,args=(process,directory),daemon=True).start()
            return {'state':'running','run_id':run_id}

    def status(self, directory, run_id):
        path = directory / 'status.json'
        if not path.is_file():
            return {'state': 'interrupted', 'run_id': run_id}
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['state'] == 'running' and self.active != run_id:
            data['state'] = 'interrupted'  # never automatically replay
        sha, report = report_at(directory)
        return {**data, 'run_id': run_id, 'sha256': sha, 'verified_count': 0,
                'source_count': len(report['sources']) if report else 0,
                'candidate_count': len(report['candidate_discovery']) if report else 0,
                'network_pages': report.get('network_pages', 0) if report else 0,
                'report_metadata': {k: v for k, v in report.items() if k not in ('sources', 'candidate_discovery')} if report else None}

    def wait(self, process, directory):
        reason = 'engine_failed'
        state = 'failed'
        try:
            code = process.wait(timeout=TIMEOUT)
            if code == 2 and report_at(directory)[1] is not None:
                state, reason = 'discovery_finished', 'specialist_review_required'
        except subprocess.TimeoutExpired:
            reason = 'timeout'
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        except Exception:
            reason = 'invalid_report'
        finally:
            with self.lock:
                try:
                    (directory / 'connector-input.json').unlink(missing_ok=True)
                    save(directory / 'status.json', {'state': state, 'reason': reason, 'finished_at': time.time()})
                finally:
                    self.active = None


def exchange(request):
    validate(request)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(20 if request['action'] in ('connector_plan','freehire_search') else 5)
        sock.connect(SOCKET)
        sock.sendall(json.dumps(request).encode('utf-8') + b'\n')
        with sock.makefile('rb') as stream:
            raw = stream.readline(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError('response_too_large')
    return json.loads(raw)


def serve_connection(conn, broker, allowed_uid):
    conn.settimeout(2)
    try:
        _, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != allowed_uid:
            return
        with conn.makefile('rb') as stream:
            raw = stream.readline(MAX_REQUEST+1)
        if len(raw) > MAX_REQUEST or not raw.endswith(b'\n'):
            raise ValueError('invalid_request')
        req=json.loads(raw)
        if len(raw)>4096 and (not isinstance(req,dict) or req.get('action') not in ('connector_plan','connector_start','freehire_search')):
            raise ValueError('request_too_large')
        response = broker.handle(req)
        payload = json.dumps(response, ensure_ascii=True).encode() + b'\n'
        if len(payload) > MAX_RESPONSE:
            raise ValueError('response_too_large')
        conn.sendall(payload)
    except Exception:
        try:
            conn.sendall(b'{"state":"blocked","reason":"request_or_runner_error"}\n')
        except OSError:
            pass


def serve():
    if os.environ.get('LISTEN_PID') != str(os.getpid()) or os.environ.get('LISTEN_FDS') != '1':
        raise RuntimeError('systemd_socket_required')
    credential_dir = os.environ.get('CREDENTIALS_DIRECTORY')
    credential = Path(credential_dir) / 'register-readonly.json' if credential_dir else None
    pin = os.environ.get('NOVA_VACANCY_ENGINE_PIN', '')
    # Root-owned installed revision marker is an additional gate, not proof of source parity.
    marker = Path('/opt/novacloud-vacancy/ENGINE_COMMIT')
    installed = marker.is_file() and marker.read_text().strip() == pin
    # -I omits the script directory: expose only this versioned, trusted runtime path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    enabled = (os.environ.get('NOVA_VACANCY_ENABLE') == '1' and installed
               and importlib.util.find_spec('vacature_ingestion') is not None)
    broker = Broker(ROOT, os.environ.get('NOVA_VACANCY_REGISTER_ID', ''), pin, enabled, credential)
    # Explicit separate admin deployment gate. Default remains isolated/no network.
    broker.connector_scan_enabled = False
    broker.retention_archive_enabled = os.environ.get('NOVA_VACANCY_RETENTION_ARCHIVE') == '1'
    if (enabled and pin == REVISIONS[ACTIVE_REVISION]
            and os.environ.get('NOVA_VACANCY_CONNECTOR_SCAN')=='1'
            and os.environ.get('NOVA_VACANCY_EGRESS_VERIFIED')=='1'):
        try:
            sys.path.insert(0,str(Path(__file__).resolve().parent))
            from connector_egress import load_policy
            policy=load_policy(os.environ.get('NOVA_VACANCY_EGRESS_SHA256',''), running_commit=REVISIONS[ACTIVE_REVISION])
            if policy['engine_commit'] != REVISIONS[ACTIVE_REVISION] or not connector_engine_ready():
                raise ValueError('inactive_engine_pin')
            broker.connector_scan_enabled=True
        except (OSError,ValueError,TypeError,ImportError):
            pass
    allowed_uid = pwd.getpwnam('cloudcomputer-github').pw_uid
    with socket.socket(fileno=3) as listener:
        while True:
            conn, _ = listener.accept()
            with conn:
                serve_connection(conn, broker, allowed_uid)


if __name__ == '__main__':
    serve()
