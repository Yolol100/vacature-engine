"""Fixed connector-first planning/scan task. No Google credentials or arbitrary commands."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import time
from urllib.parse import parse_qsl, urlsplit

BASE = Path('/opt/novacloud-vacancy/connector-first')
ROOT = Path('/var/lib/novacloud-vacancy')
MAX_INPUT = 256 * 1024
REVISIONS = {'release-d1642dd8': 'd1642dd835b24e96c69a782b2a33b97aad0726f1', 'release-e3f0a9c0': 'e3f0a9c0a370a7439d540e6b613f55930dd296c1', 'release-b4040243': 'b40402439172d0a8ec18f55fdad29a3416626dcb', 'release-285ef695': '285ef69519bb34632202caaeb71f2bf7a36b2fa8', 'release-11fe7a3e': '11fe7a3e1e610f70b337265709c8ecb7c98db51a', 'release-a9c16e32': 'a9c16e32235de265b48a110999623735ab85650f', 'release-6d2f2503': '6d2f2503f7ce7ddc9d01577c6bfcccdc144a84b2', 'release-0ac60b88': '0ac60b886d6da713e0ee1d9d0f5879a24e52f339', 'release-67b34509': '67b34509f6f8516366a549405dd796cc0ceacf30', 'release-beb25731': 'beb257315d911739ffc63426d69d76f373a96265'}
ACTIVE_REVISION = 'release-beb25731'
ACTIVE_POLICY_REVISION = 'andrew-2026-12-24-v5'  # Candidate; release pin still requires approved rollout.
CONFIG_KEYS = {'policy_version', 'max_posting_age_days', 'min_monthly_salary_eur',
    'target_role_families', 'allowed_listing_languages', 'vacancy_search_mode',
    'vacancy_search_stop_when_target_verified', 'vacancy_allowed_employer_regions',
    'vacancy_income_classification_id', 'allowed_work_locations',
    'vacancy_require_verified_salary_for_final', 'vacancy_browser_fallback_if_under_target',
    'vacancy_external_browser_fallback_min_verified', 'max_output_roles'}
HEX32 = re.compile(r'[0-9a-f]{32}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')


def unique_object(items):
    result = {}
    for key, val in items:
        if key in result:
            raise ValueError('duplicate_json_key')
        result[key] = val
    return result


def validate_snapshot(raw, sha, run_id, *, check_fresh=True):
    if not isinstance(raw, bytes) or len(raw) > MAX_INPUT or not HEX64.fullmatch(sha) or not HEX32.fullmatch(run_id):
        raise ValueError('invalid_snapshot')
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError('snapshot_hash_mismatch')
    data = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(data, dict) or set(data) != {'schema', 'run_id', 'issued_at', 'bindings', 'config'} or data['schema'] != 'connector-data-first-v1' or data['run_id'] != run_id:
        raise ValueError('invalid_snapshot_schema')
    stamp = datetime.fromisoformat(data['issued_at'])
    if stamp.tzinfo is None or (check_fresh and not -60 <= (datetime.now(timezone.utc)-stamp).total_seconds() <= 600):
        raise ValueError('stale_snapshot')
    config = data['config']
    required = CONFIG_KEYS
    allowed = required | {'vacancy_policy_revision', 'vacancy_salary_qualification'}
    if (not isinstance(config, dict) or not required <= set(config) <= allowed
            or any(not isinstance(v, str) or not 0 < len(v) <= 500 for v in config.values())):
        raise ValueError('invalid_policy_fields')
    if ACTIVE_POLICY_REVISION in (config.get('policy_version'), config.get('vacancy_policy_revision')):
        if set(config) != allowed or config['policy_version'] != ACTIVE_POLICY_REVISION or config['vacancy_policy_revision'] != ACTIVE_POLICY_REVISION:
            raise ValueError('invalid_active_policy_fields')
    bindings = data['bindings']
    if not isinstance(bindings, list) or len(bindings) > 50:
        raise ValueError('invalid_binding_count')
    for row in bindings:
        if (not isinstance(row, dict)
                or set(row) != {'employer','employer_url','board_url','checked_on','ownership_evidence'}
                or any(not isinstance(v,str) or not 0 < len(v) <= 2048 for v in row.values())):
            raise ValueError('invalid_reviewed_binding')
        for key in ('employer_url', 'board_url'):
            url = urlsplit(row[key])
            if (url.username is not None or url.password is not None
                    or any(re.search(r'token|secret|password|credential|api.?key|signature|session|authorization|^key$', k, re.I)
                           for k, _ in parse_qsl(url.query, keep_blank_values=True))):
                raise ValueError('credential_url_denied')
    # The engine independently validates exact provider routes and date.
    return data


def connector_engine_ready():
    marker = BASE / ACTIVE_REVISION / 'ENGINE_COMMIT'
    try:
        st = marker.lstat()
        return (marker.is_file() and not marker.is_symlink() and st.st_uid == 0
                and not st.st_mode & 0o022
                and marker.read_text().strip() == REVISIONS[ACTIVE_REVISION])
    except OSError:
        return False


def execute(mode, revision, run_id, sha, raw, directory=None):
    if mode not in ('plan', 'scan') or revision not in REVISIONS:
        raise ValueError('invalid_fixed_task')
    if mode == 'scan' and (revision != ACTIVE_REVISION or not connector_engine_ready()):
        raise ValueError('inactive_scan_revision')
    data = validate_snapshot(raw, sha, run_id, check_fresh=True)
    if mode == 'scan' and (data['config'].get('policy_version') != ACTIVE_POLICY_REVISION or data['config'].get('vacancy_policy_revision') != ACTIVE_POLICY_REVISION):
        raise ValueError('inactive_search_policy')
    tree = BASE/revision
    if (tree/'ENGINE_COMMIT').read_text().strip() != REVISIONS[revision]:
        raise ValueError('unverified_engine_pin')
    sys.path[:0] = [str(tree/'src'), str(tree/'ingestion/src')]
    from vacature_ingestion.current_discovery import data_first_plan, registered_scan
    specs = json.loads((tree/'ingestion/source-specs.deploy.json').read_text())
    start = time.monotonic()
    plan = data_first_plan(data['config'], specs, bindings=data['bindings'])
    if plan['source_strategy'] != 'api_ats_feed_first' or plan['legacy_register_used_for_primary']:
        raise ValueError('invalid_data_first_plan')
    if mode == 'plan':
        return {'state':'plan_only', 'engine_commit':REVISIONS[revision], 'input_sha256':sha,
                'source_strategy':plan['source_strategy'], 'source_count':len(plan['sources']), 'sources_with_routes':sum(bool(x['task_ids']) for x in plan['sources']),
                'route_tasks':len(plan['tasks']), 'plan_sha256':plan['plan_sha256'],
                'target_count':plan['current_search_policy']['target'], 'plan_ms':round((time.monotonic()-start)*1000,3),
                'network_pages':0, 'verified_count':0, 'plan':plan}
    directory = Path(directory)
    if directory.parent != ROOT or directory.name != run_id or directory.is_symlink():
        raise ValueError('invalid_output_directory')
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from connector_egress import load_policy,scoped_reader
    policy=load_policy(os.environ.get('NOVA_VACANCY_EGRESS_SHA256',''), running_commit=REVISIONS[ACTIVE_REVISION])
    if policy['engine_commit'] != REVISIONS[revision]:
        raise ValueError('egress_engine_pin_mismatch')
    reader=scoped_reader(plan,policy)
    registered_scan(plan, directory, target=plan['current_search_policy']['target'], batches=20, batch_size=32, page_cap=6, reader=reader)
    return 2


if __name__ == '__main__':
    mode, revision, run_id, sha = sys.argv[1:5]
    if mode == 'plan' and len(sys.argv) == 5:
        print(json.dumps(execute(mode, revision, run_id, sha, sys.stdin.buffer.read(MAX_INPUT+1))))
    elif mode == 'scan' and len(sys.argv) == 6:
        directory = Path(sys.argv[5])
        with (directory/'connector-input.json').open('rb') as f:
            raw = f.read(MAX_INPUT+1)
        raise SystemExit(execute(mode, revision, run_id, sha, raw, directory))
    else:
        raise ValueError('invalid_fixed_task')