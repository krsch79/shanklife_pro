"""Resumable private archive, token refresh, and full-history reconciliation."""
import fcntl
import hashlib
import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from flask import current_app

from extensions import db
from services.secret_store import decrypt_secret, encrypt_secret
from services.time import server_now
from services.trackman_api import ROOTS, TrackManClient, TrackManError, has_next, items_of, named_type, oauth_form, own_record
from services.trackman_models import TrackManAccount, TrackManArchive, TrackManSyncRun
from services.trackman_rounds import save_scorecard
from services.trackman_retention import record_diagnostic, record_recovery, prune_history, golf_snapshot, contains_golf


@contextmanager
def account_lock(user_id):
    directory = Path(current_app.instance_path) / "trackman_locks"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory / (str(user_id) + ".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise TrackManError("En TrackMan-jobb kjører allerede. Vent til den er ferdig.") from None
        yield
    finally:
        os.close(fd)


def store_tokens(account, tokens):
    if not tokens.get("access_token"):
        raise TrackManError("TrackMan ga ingen tilgangsnøkkel.")
    old = json.loads(decrypt_secret(account.credentials)) if account.credentials else {}
    saved = {"access_token": tokens["access_token"], "refresh_token": tokens.get("refresh_token") or old.get("refresh_token"), "expires_at": time.time() + tokens.get("expires_in", 3600)}
    account.credentials = encrypt_secret(json.dumps(saved))
    account.device_credentials = None
    account.user_code = None
    account.verification_uri = None
    account.device_expires_at = None
    account.connected_at = account.connected_at or server_now()
    account.sync_state = "connected"
    account.sync_message = "Tilkoblet. Første synkronisering gjenstår."


def access_token(account):
    try:
        credentials = json.loads(decrypt_secret(account.credentials))
    except (ValueError, TypeError):
        raise TrackManError("TrackMan-tilkoblingen må fornyes.") from None
    if credentials["expires_at"] <= time.time() + 120:
        token = oauth_form("token", {"grant_type": "refresh_token", "refresh_token": credentials.get("refresh_token", "")})
        if token.get("error"):
            raise TrackManError("TrackMan-tilkoblingen er utløpt. Koble til igjen.")
        store_tokens(account, token)
        db.session.commit()
        return token["access_token"]
    return credentials["access_token"]


def archive(user_id, category, identity, data):
    data = own_record(data)
    identity = str(identity)
    row = TrackManArchive.query.filter_by(user_id=user_id, category=category, remote_id=identity).first()
    if row is None:
        row = TrackManArchive(user_id=user_id, category=category, remote_id=identity)
        db.session.add(row)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if row.payload == payload:
        return row  # fetched_at is last stored content; account.last_sync_at is last check.
    row.payload = payload
    row.typename = data.get("__typename") if isinstance(data, dict) else None
    row.fetched_at = server_now()
    return row


def preserve_known(previous, incoming):
    """An errored response cannot erase previously known fields or list items."""
    if incoming is None:
        return previous
    if isinstance(previous, dict) and isinstance(incoming, dict):
        return {key: preserve_known(previous.get(key), incoming.get(key)) for key in previous.keys() | incoming.keys()}
    if isinstance(previous, list) and isinstance(incoming, list):
        keys = ("id", "holeNumber", "shotNumber", "measurementId")
        def usable(k):
            valid = all(isinstance(v, dict) and isinstance(v.get(k), (str, int))
                        and not isinstance(v.get(k), bool) and str(v[k]).strip()
                        for v in previous + incoming)
            return valid and all(len({v[k] for v in values}) == len(values) for values in (previous, incoming))
        key = next((k for k in keys if usable(k)), None)
        if key:
            old = {v[key]: v for v in previous}
            result = [preserve_known(old.get(v[key]), v) for v in incoming]
            seen = {v[key] for v in incoming}
            return result + [v for v in previous if v[key] not in seen]
        return [preserve_known(previous[i] if i < len(previous) else None, value) for i, value in enumerate(incoming)] + previous[len(incoming):]
    return incoming


def archive_failed_read(user_id, category, identity, error):
    if not hasattr(error, "partial_data"):
        return
    record_diagnostic(user_id, category, identity, error.partial_data, error.partial_paths)
    record_recovery(user_id, category, identity, error.partial_data)
    db.session.commit()  # Release the writer lock before the next source read.


def archive_read(user_id, category, identity, data, client):
    data = own_record(data)
    errors = getattr(client, "read_errors", None)
    if errors is None:  # Test doubles / compatible clients report coverage only.
        errors = sorted(g for g in client.gaps if g.startswith("upstream error:"))
    if errors:
        errors = sorted(set(errors))
        # One small diagnostic per source identity; the canonical archive below
        # retains every usable golf value, including prior non-null fields.
        record_diagnostic(user_id, category, identity, data, errors)
        previous = TrackManArchive.query.filter_by(user_id=user_id, category=category, remote_id=str(identity)).first()
        if previous:
            old = own_record(json.loads(previous.payload))
            merged = preserve_known(old, data)
            current = golf_snapshot(merged, category)
            # Ambiguous lists and conflicting populated values cannot fit in
            # one current record. Keep those observations outside statistics.
            for observation in (old, data):
                if not contains_golf(current, golf_snapshot(observation, category)):
                    record_recovery(user_id, category, identity, observation)
            data = merged
    archive(user_id, category, identity, data)
    return data


def same_revision(index, stored):
    stamp = index.get('lastUpdatedAt')
    return isinstance(stamp, str) and bool(stamp.strip()) and stamp == stored.get('lastUpdatedAt') and index.get('version') == stored.get('version')


def sync_account(user_id, *, force_full=False):
    with account_lock(user_id):
        account = db.session.get(TrackManAccount, user_id)
        if not account or not account.credentials:
            raise TrackManError("Koble til TrackMan først.")
        run = TrackManSyncRun(user_id=user_id)
        db.session.add(run)
        account.sync_state = "syncing"
        account.sync_message = "Henter hele historikken fra TrackMan …"
        db.session.commit()
        client = None
        prune_history(user_id)
        db.session.commit()
        manifest = {"sources": {}, "errors": [], "scope": "Own player golf data, including hidden activities; no other players' scorecards or global discovery", "archive_version": 2,
                    "diagnostic_policy": "Metadata only; one record per source identity; 90 days, 2000 records and 10 MiB per user. Golf archives/recoveries never expire."}
        try:
            client = TrackManClient(access_token(account))
            schema = client.load_schema()
            schema_hash = hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest()
            checkpoint_row = TrackManArchive.query.filter_by(user_id=user_id, category='sync_state', remote_id='scorecards').first()
            checkpoint = json.loads(checkpoint_row.payload) if checkpoint_row else {}
            full_details = force_full or checkpoint.get('schema_sha256') != schema_hash or time.time() - checkpoint.get('last_full_epoch', 0) >= 7 * 86400
            manifest['scorecard_detail_mode'] = 'full' if full_details else 'revision_checked'
            archive(user_id, "schema", "current", schema)
            profile = client.query("{me{profile{id}}}")["me"]["profile"]
            remote_id = profile["id"]
            if account.remote_player_id and account.remote_player_id != remote_id:
                raise TrackManError("Dette er en annen TrackMan-konto. Eksisterende arkiv er ikke blandet med den nye kontoen.")
            account.remote_player_id = remote_id
            db.session.commit()
            scorecards = {}
            canonical_scorecards = set()
            for source in ROOTS:
                count = 0
                offset = 0
                seen = set()
                total = None
                detail_failures = 0
                detail_count = 0
                partial_reads = 0
                skipped_unchanged = 0
                source_oldest = None
                try:
                    while True:
                        value, paging = client.root(source, offset, detail=source not in {"activities", "scorecards"})
                        if value is None:
                            required = any(gap.startswith("Me." + source + ": required") for gap in client.gaps)
                            manifest["sources"][source] = {"state": "unavailable" if required else "fetched", "count": count}
                            break
                        if isinstance(value, dict) and "totalCount" in value:
                            if total is not None and total != value["totalCount"]:
                                raise TrackManError("TrackMan-historikken endret seg under synken. Prøv igjen.")
                            total = value["totalCount"]
                        records = items_of(value) if paging else [value]
                        for index, record in enumerate(records):
                            if not isinstance(record, dict):
                                record = {"value": record}
                            identity = record.get("id") or ("current" if not paging else record.get("kind") or record.get("dbId") or record.get("reportId") or hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest())
                            if identity in seen:
                                raise TrackManError("TrackMan gjentok en post i historikken. Ingen poster slettes.")
                            seen.add(identity)
                            timestamp = record.get("time") or record.get("startedAt")
                            if timestamp and (source_oldest is None or timestamp < source_oldest):
                                source_oldest = timestamp
                            if source in {"activities", "scorecards"}:
                                archive(user_id, source + "_index", identity, record)
                                db.session.commit()  # No SQLite writer lock during HTTP.
                                actual = record.get("__typename") or "Scorecard"
                                if source == 'scorecards' and not full_details:
                                    stored = TrackManArchive.query.filter_by(user_id=user_id, category='scorecards', remote_id=str(identity)).first()
                                    cached = json.loads(stored.payload) if stored else None
                                    if cached and same_revision(record, cached):
                                        scorecards[identity] = cached
                                        canonical_scorecards.add(identity)
                                        skipped_unchanged += 1; count += 1
                                        client.gaps.update(checkpoint.get('field_gaps') or [])
                                        continue
                                try:
                                    detail = client.node(identity, actual)
                                except TrackManError as exc:
                                    archive_failed_read(user_id, source, identity, exc)
                                    detail_failures += 1
                                    manifest["errors"].append({"source": source, "message": str(exc), "remote_id": identity})
                                    count += 1
                                    continue
                                detail_count += 1
                                partial_reads += bool(getattr(client, "read_errors", []))
                                detail = archive_read(user_id, source, identity, detail, client)
                                if isinstance(detail.get("strokes"), list) and detail.get("strokeCount") is not None and len(detail["strokes"]) != detail["strokeCount"]:
                                    client.gaps.add(actual + ": fetched stroke count differs from reported count")
                                if actual == "PerformanceCenterActivity":
                                    fetched = sum(len(t.get("strokes") or []) for t in (detail.get("report") or {}).get("targets") or [])
                                    if detail.get("strokeCount") != fetched:
                                        client.gaps.add(actual + ": report stroke count differs from reported count")
                                    client.gaps.add("QuickPlayStroke.measurementId: full launch measurements are not exposed by this schema")
                                if source == "scorecards":
                                    scorecards[identity] = detail
                                    canonical_scorecards.add(identity)
                                elif isinstance(detail.get("scorecard"), dict) and detail["scorecard"].get("id"):
                                    card = detail["scorecard"]
                                    scorecards[card["id"]] = card
                            else:
                                if paging:
                                    actual = record.get("__typename")
                                    if actual and record.get("id") and actual in client.node_types():
                                        client.expand_pages(record, ["node(id:" + json.dumps(record["id"]) + ")"], actual)
                                    elif actual:
                                        client.gaps.add(actual + ": nested pagination needs a Node identity")
                                else:
                                    client.expand_pages(record, ["me", source], record.get("__typename") or named_type(next(f for f in client.schema["Me"]["fields"] if f["name"] == source)["type"])["name"])
                                partial_reads += bool(getattr(client, "read_errors", []))
                                archive_read(user_id, source, identity, record, client)
                            count += 1
                            db.session.commit()
                        # Durable progress per page. A later error leaves originals intact.
                        account.sync_message = "Henter " + source + ": " + str(count) + " poster"
                        db.session.commit()
                        offset += len(records)
                        more = paging and has_next(value, len(records))
                        if more and not records:
                            raise TrackManError("TrackMan returnerte en tom side før siste side.")
                        if not more:
                            if total is not None and count != total:
                                raise TrackManError("TrackMan-antallet stemmer ikke med hentede poster.")
                            manifest["sources"][source] = {"state": "partial" if detail_failures or partial_reads else "fetched", "count": count, "detail_count": detail_count if source in {"activities", "scorecards"} else count, "skipped_unchanged": skipped_unchanged, "detail_failures": detail_failures, "partial_reads": partial_reads, "reported_count": total, "oldest": source_oldest}
                            break
                        if offset > 1000000:
                            raise TrackManError("TrackMan-pagineringen overskred sikkerhetsgrensen.")
                except TrackManError as exc:
                    db.session.rollback()
                    archive_failed_read(user_id, source, "page:" + str(offset), exc)
                    manifest["sources"][source] = {"state": "failed", "count": count}
                    manifest["errors"].append({"source": source, "message": str(exc)})
                run.manifest = json.dumps(manifest, ensure_ascii=False)
                db.session.commit()
                if source == 'scorecards' and full_details and manifest['sources'][source].get('state') in {'fetched', 'partial'} and not detail_failures:
                    archive(user_id, 'sync_state', 'scorecards', {'last_full_epoch': time.time(), 'schema_sha256': schema_hash, 'field_gaps': sorted(client.gaps)})
                    db.session.commit()
            for identity, card in scorecards.items():
                if identity not in canonical_scorecards:
                    try:
                        card = client.node(identity, "Scorecard")
                    except TrackManError as exc:
                        archive_failed_read(user_id, "scorecards", identity, exc)
                        manifest["errors"].append({"source": "referenced_scorecards", "remote_id": identity, "message": str(exc)})
                        continue
                    card = archive_read(user_id, "scorecards", identity, card, client)
                else:
                    archive(user_id, "scorecards", identity, card)
                save_scorecard(user_id, card)
                db.session.commit()
            manifest["referenced_scorecards"] = len(set(scorecards) - canonical_scorecards)
            # Cross-check server kind totals with enumerated activities when possible.
            summaries = TrackManArchive.query.filter_by(user_id=user_id, category="activitySummary").all()
            reported = {}
            for entry in summaries:
                item = json.loads(entry.payload)
                if item.get("kind") and item.get("activityCount") is not None:
                    reported[item["kind"]] = item["activityCount"]
            activity_rows = TrackManArchive.query.filter_by(user_id=user_id, category="activities").all()
            enumerated = {}
            for entry in activity_rows:
                kind = json.loads(entry.payload).get("kind", "UNKNOWN")
                enumerated[kind] = enumerated.get(kind, 0) + 1
            manifest["activity_kinds"] = enumerated
            manifest["reported_activity_kinds"] = reported
            if reported and any(enumerated.get(kind, 0) != count for kind, count in reported.items()):
                manifest["errors"].append({"source": "activitySummary", "message": "Antall per aktivitetstype avviker fra arkivet. Se datadekning."})
            manifest["field_gaps"] = sorted(client.gaps)
            manifest["privacy_boundaries"] = sorted(client.boundaries)
            manifest["asset_policy"] = "Original media/report URLs and metadata retained; binary videos/PDFs are not mirrored."
            manifest["raw_counts"] = {category: TrackManArchive.query.filter_by(user_id=user_id, category=category).count() for category in ROOTS}
            manifest["schema_sha256"] = schema_hash
            run.state = "partial" if manifest["errors"] or client.gaps else "fetched"
            run.finished_at = server_now()
            run.manifest = json.dumps(manifest, ensure_ascii=False)
            account.last_sync_at = server_now()
            account.sync_state = run.state
            account.sync_message = "Historikken er hentet. Se datadekning for begrensninger." if run.state == "partial" else "Historikken er hentet og antall kontrollert."
            prune_history(user_id)
            db.session.commit()
            return manifest
        except Exception as exc:
            db.session.rollback()
            run.state = "failed"
            run.finished_at = server_now()
            manifest["errors"].append({"source": "sync", "message": str(exc) if isinstance(exc, TrackManError) else "En intern synkfeil oppstod. Arkivet er beholdt."})
            run.manifest = json.dumps(manifest, ensure_ascii=False)
            account.sync_state = "failed"
            account.sync_message = manifest["errors"][-1]["message"]
            db.session.commit()
            if isinstance(exc, TrackManError):
                raise
            raise TrackManError(account.sync_message) from None
        finally:
            if client:
                client.close()


def start_sync(app, user_id):
    def worker():
        with app.app_context():
            try:
                sync_account(user_id, force_full=True)
            except TrackManError:
                pass  # Stored safely on the account/run; no private upstream body logged.
            finally:
                db.session.remove()
    thread = threading.Thread(target=worker, name="trackman-sync-" + str(user_id), daemon=True)
    thread.start()


def sync_rounds(user_id):
    """Check scorecard revisions only. Leave full-archive coverage and status intact."""
    with account_lock(user_id):
        account = db.session.get(TrackManAccount, user_id)
        if not account or not account.credentials or account.device_credentials or not account.remote_player_id:
            raise TrackManError("Fullfør vanlig TrackMan-synk først.")
        previous = (account.sync_state, account.sync_message)
        token = access_token(account)
        account.sync_state, account.sync_message = previous
        db.session.commit()
        client = TrackManClient(token)
        updated = failures = 0
        seen = set()
        try:
            client.load_schema()
            profile = client.query("{me{profile{id}}}")["me"]["profile"]
            if profile["id"] != account.remote_player_id:
                raise TrackManError("Feil TrackMan-konto.")
            while True:
                value, paging = client.root("scorecards", len(seen), detail=False)
                if not isinstance(value, (list, dict)):
                    raise TrackManError("Mangler scorekortliste.")
                records = items_of(value) if paging else [value]
                for record in records:
                    identity = record.get("id")
                    if not identity or identity in seen or len(seen) >= 100000:
                        raise TrackManError("Ugyldig scorekortliste.")
                    seen.add(identity)
                    saved = TrackManArchive.query.filter_by(user_id=user_id, category="scorecards", remote_id=identity).first()
                    if saved and same_revision(record, json.loads(saved.payload)):
                        continue
                    try:
                        detail = client.node(identity, "Scorecard")
                        if detail.get("id") != identity:
                            raise TrackManError("Mangler riktig scorekort.")
                        archive(user_id, "scorecards_index", identity, record)
                        card = archive_read(user_id, "scorecards", identity, detail, client)
                        save_scorecard(user_id, card)
                        db.session.commit()
                        updated += 1
                    except TrackManError:
                        db.session.rollback()
                        failures += 1
                if not paging or not has_next(value, len(records)):
                    return updated, failures
                if not records:
                    raise TrackManError("Ufullstendig side.")
        finally:
            client.close()
