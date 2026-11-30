"""Bounded diagnostic metadata; golf observations have no age-based deletion.

Also supplies pure preservation helpers for the offline archive compactor.
No account credentials or upstream requests are accessed here.
"""
import hashlib
import json
from datetime import timedelta

from extensions import db
from services.time import server_now
from services.trackman_api import own_record
from services.trackman_models import TrackManArchive, TrackManSyncRun

DIAGNOSTIC_FORMAT = 'trackman-diagnostic-v2'
RECOVERY_FORMAT = 'trackman-recovered-golf-v1'
MAX_DIAGNOSTIC_BYTES = 64 * 1024
MAX_USER_DIAGNOSTIC_BYTES = 10 * 1024 * 1024
MAX_USER_DIAGNOSTICS = 2000
DIAGNOSTIC_DAYS = 90
GOLF_SOURCES = {'scorecards', 'activities', 'hcp', 'equipment', 'performanceTests', 'assignedPerformanceTests', 'plannedRounds', 'tournaments', 'leagues'}
NOISE = {'__typename', 'eventLogs', 'descriptionFileJson', 'player', 'facility', 'bay', 'images', 'image', 'videos', 'recipients', 'createdAt', 'lastUpdatedAt', 'updatedAt', 'reportLink'}
MEASUREMENTS = {'measurement', 'normalizedMeasurement', 'measurementDetails', 'clubData', 'impactLocation', 'aggregatedMeasurement'}
OBSERVATIONS = {'shots', 'strokes', 'stroke', 'ballTrajectory', 'clubTrajectory', 'pinPosition', 'aimPoint', 'launchPosition', 'finalPosition', 'dropPosition'}
OBSERVATION_NOISE = {'eventLogs', 'player', 'videos', 'reportLink', 'recipients', 'createdAt', 'lastUpdatedAt', 'updatedAt'}


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def content_hash(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def diagnostic_key(source, identity):
    return 'diag-v2:' + content_hash([source, str(identity)])


def diagnostic_summary(source, identity, errors, data, previous=None, now=None):
    now = now or server_now().isoformat()
    previous = previous if isinstance(previous, dict) and previous.get('format') == DIAGNOSTIC_FORMAT else {}
    paths = sorted({str(path) for path in errors})
    bounded = []; budget = 48 * 1024
    for path in paths:
        size = len(encode(path).encode()) + 1
        if size > budget:
            break
        bounded.append(path); budget -= size
    body = encode(own_record(data)).encode()
    result = {'format': DIAGNOSTIC_FORMAT, 'source': str(source)[:128], 'remote_id': str(identity)[:1024],
              'errors': bounded, 'errors_total': len(paths), 'errors_truncated': len(bounded) != len(paths),
              'first_seen': previous.get('first_seen') or now, 'last_seen': now,
              'occurrences': int(previous.get('occurrences', 0)) + 1,
              'body_sha256': hashlib.sha256(body).hexdigest(), 'body_bytes': len(body), 'body_retained': False}
    # These tiny null-parent observations are useful control state, not golf bodies.
    if isinstance(data, dict) and data and set(data) <= {'me', 'node'} and all(v is None for v in data.values()):
        result['data'] = data
    assert len(encode(result).encode()) <= MAX_DIAGNOSTIC_BYTES
    return result


def golf_snapshot(data, source):
    """Retain populated golf values, never volatile program/context histories.

    Null dictionary fields are absent observations; 0/False and null array
    positions remain distinct. Measurement objects retain every unknown field.
    """
    if source not in GOLF_SOURCES:
        return {}
    if isinstance(data, dict) and 'node' in data:
        data = data['node']
    elif isinstance(data, dict) and 'me' in data:
        data = data['me']
        if isinstance(data, dict):
            data = data.get(source)
    def clean(value, measured=False, observation=False):
        if isinstance(value, list):
            return [clean(child, measured, observation) for child in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, child in value.items():
            noise = OBSERVATION_NOISE if observation else NOISE
            if child is None or key in {'__typename', 'otherPlayersScorecards', 'playersScorecards'} or (not measured and key in noise):
                continue
            if not measured and key == 'course' and isinstance(child, dict):
                child = {k:v for k,v in child.items() if k in {'id', 'dbId', 'displayName', 'name'} and v is not None}
            cleaned = clean(child, measured or key in MEASUREMENTS, observation or key in OBSERVATIONS)
            if not isinstance(cleaned, (dict, list)) or cleaned:
                result[key] = cleaned
        return result
    result = clean(data)
    return result if isinstance(result, (dict, list)) and result else {}


def contains_golf(current, old):
    """Does current contain every populated old value? Do not equate False/0."""
    if old is None:
        return True
    if isinstance(old, dict):
        return isinstance(current, dict) and all(key in current and contains_golf(current[key], value) for key,value in old.items())
    if isinstance(old, list):
        if not isinstance(current, list):
            return False
        if not old:
            return True
        for key in ['id', 'holeNumber', 'shotNumber', 'measurementId']:
            def valid(item):
                return isinstance(item, dict) and isinstance(item.get(key), (str, int)) and not isinstance(item.get(key), bool) and str(item[key]).strip() != ''
            if all(valid(item) for item in current + old):
                # Duplicate identities are ambiguous; preserve rather than collapse them.
                if len({item[key] for item in current}) != len(current) or len({item[key] for item in old}) != len(old):
                    break
                mapping = {item[key]:item for item in current}
                return all(item[key] in mapping and contains_golf(mapping[item[key]], item) for item in old)
        return len(current) >= len(old) and all(contains_golf(current[index], value) for index,value in enumerate(old))
    if isinstance(old, bool) or isinstance(current, bool):
        return type(old) is type(current) and old == current
    return old == current


def record_diagnostic(user_id, source, identity, data, errors):
    key = diagnostic_key(source, identity)
    row = TrackManArchive.query.filter_by(user_id=user_id, category='partial_responses', remote_id=key).first()
    previous = json.loads(row.payload) if row else None
    summary = diagnostic_summary(source, identity, errors, data, previous)
    if row is None:
        row = TrackManArchive(user_id=user_id, category='partial_responses', remote_id=key)
        db.session.add(row)
    row.payload = encode(summary); row.typename = None; row.fetched_at = server_now()
    return row


def record_recovery(user_id, source, identity, data):
    snapshot = golf_snapshot(data, source)
    if not snapshot:
        return None
    key = 'golf-v1:' + content_hash([source, str(identity), snapshot])
    row = TrackManArchive.query.filter_by(user_id=user_id, category='recovered_golf', remote_id=key).first()
    if row is None:
        row = TrackManArchive(user_id=user_id, category='recovered_golf', remote_id=key,
            payload=encode({'format': RECOVERY_FORMAT, 'source': source, 'remote_id': str(identity), 'data': snapshot}), fetched_at=server_now())
        db.session.add(row)
    return row


def prune_history(user_id, now=None):
    """Only bounded diagnostic metadata and old finished sync logs expire."""
    now = now or server_now(); cutoff = now - timedelta(days=DIAGNOSTIC_DAYS)
    kept = 0; used = 0; removed = 0
    query = TrackManArchive.query.filter_by(user_id=user_id, category='partial_responses').filter(TrackManArchive.remote_id.like('diag-v2:%')).order_by(TrackManArchive.fetched_at.desc(), TrackManArchive.id.desc())
    for row in query.all():
        size = len(row.payload.encode())
        if row.fetched_at < cutoff or kept >= MAX_USER_DIAGNOSTICS or used + size > MAX_USER_DIAGNOSTIC_BYTES:
            db.session.delete(row); removed += 1
        else:
            kept += 1; used += size
    # Always keep the latest run, even if a disconnected user's last run is old.
    latest = TrackManSyncRun.query.filter_by(user_id=user_id).order_by(TrackManSyncRun.id.desc()).first()
    if latest:
        last_good = TrackManSyncRun.query.filter_by(user_id=user_id).filter(TrackManSyncRun.finished_at.isnot(None), TrackManSyncRun.state.in_(['fetched', 'partial'])).order_by(TrackManSyncRun.id.desc()).first()
        protected = [latest.id] + ([last_good.id] if last_good else [])
        TrackManSyncRun.query.filter_by(user_id=user_id).filter(TrackManSyncRun.id.notin_(protected), TrackManSyncRun.started_at < cutoff).delete(synchronize_session=False)
    return removed
