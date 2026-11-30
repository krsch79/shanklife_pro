"""Offline shadow-copy compaction. The original database is always read-only.

All non-diagnostic rows and schema objects are copied and independently hashed.
Every old response is checked for golf data absent/different from its canonical
record; distinct such observations are preserved outside round statistics.
"""
import collections
import functools
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import time

from services.trackman_retention import (DIAGNOSTIC_FORMAT, RECOVERY_FORMAT, contains_golf, content_hash,
    diagnostic_key, diagnostic_summary, encode, golf_snapshot)


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def row_digest(connection, table, where='', parameters=()):
    schema = connection.execute('SELECT sql FROM sqlite_master WHERE type=\'table\' AND name=?', (table,)).fetchone()[0]
    columns = connection.execute('PRAGMA table_info('+quote(table)+')').fetchall()
    primary = [r[1] for r in sorted(columns, key=lambda r:r[5]) if r[5]]
    order = ','.join(map(quote,primary)) if 'WITHOUT ROWID' in schema.upper() else '_rowid_'
    digest = hashlib.sha256();count = 0
    for row in connection.execute('SELECT * FROM '+quote(table)+(' WHERE '+where if where else '')+' ORDER BY '+order, parameters):
        digest.update(b'R');count += 1
        for value in row:
            if value is None:tag, raw = b'N', b''
            elif isinstance(value,int):tag, raw = b'I', str(value).encode()
            elif isinstance(value,float):tag, raw = b'F', struct.pack('>d',value)
            elif isinstance(value,bytes):tag, raw = b'B', value
            else:tag, raw = b'S', value.encode()
            digest.update(tag+struct.pack('>Q',len(raw))+raw)
    return {'rows':count, 'sha256':digest.hexdigest()}


def compact_database(source, destination, *, progress=None):
    source=Path(source).resolve();destination=Path(destination).resolve()
    assert source.is_file() and not source.is_symlink()
    assert source != destination and not destination.exists(), 'Destination must be new'
    free = os.statvfs(destination.parent).f_bavail * os.statvfs(destination.parent).f_frsize
    assert free > 2 * 1024**3, 'Need at least2GiB working space; candidate growth is checked below'
    before = source.stat();start=time.monotonic()
    original=sqlite3.connect('file:'+str(source)+'?mode=ro&immutable=1',uri=True);original.execute('PRAGMA query_only=ON')
    assert original.execute('PRAGMA integrity_check').fetchone()[0]=='ok', 'Source integrity failed'
    objects=original.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
    assert not any(sql and 'CREATE VIRTUAL TABLE' in sql.upper() for _,_,_,sql in objects), 'Virtual tables need explicit migration support'
    max_id=original.execute('SELECT COALESCE(MAX(id),0) FROM trackman_archives').fetchone()[0]
    protected={}
    for kind,name,_,_ in objects:
        if kind=='table':protected[name]=row_digest(original,name,"category!='partial_responses'" if name=='trackman_archives' else '')
    if progress:progress({'stage':'source_verified','tables':len(protected),'source_bytes':before.st_size})
    target=sqlite3.connect('file:'+str(destination)+'?mode=rwc',uri=True);os.chmod(destination,0o600)
    target.execute('PRAGMA foreign_keys=OFF');target.execute('PRAGMA journal_mode=DELETE')
    target.execute('PRAGMA page_size='+str(original.execute('PRAGMA page_size').fetchone()[0]))
    target.execute('PRAGMA user_version='+str(original.execute('PRAGMA user_version').fetchone()[0]))
    target.execute('PRAGMA application_id='+str(original.execute('PRAGMA application_id').fetchone()[0]))
    target.execute('ATTACH DATABASE ? AS original',('file:'+str(source)+'?mode=ro&immutable=1',))
    for kind,name,_,sql in objects:
        if kind=='table':
            target.execute(sql)
            info=original.execute('PRAGMA table_xinfo('+quote(name)+')').fetchall()
            columns=[r[1] for r in info if r[6]==0]
            integer_pk=[r for r in info if r[5]]
            implicit = 'WITHOUT ROWID' not in sql.upper() and not (len(integer_pk)==1 and integer_pk[0][2].upper()=='INTEGER')
            if implicit:
                alias=next(n for n in ['_rowid_','rowid','oid'] if n not in columns);columns=[alias]+columns
            listing=','.join(map(quote,columns))
            target.execute('INSERT INTO main.'+quote(name)+'('+listing+') SELECT '+listing+' FROM original.'+quote(name)+(" WHERE category!='partial_responses'" if name=='trackman_archives' else ''))
    if original.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
        target.execute('DELETE FROM main.sqlite_sequence');target.execute('INSERT INTO main.sqlite_sequence SELECT * FROM original.sqlite_sequence')
    target.commit()
    canonical={(uid,category,remote):rid for rid,uid,category,remote in original.execute("SELECT id,user_id,category,remote_id FROM trackman_archives WHERE category!='partial_responses'")}
    @functools.lru_cache(maxsize=64)
    def reference(key):
        rid=canonical.get(key)
        if rid is None:return {}
        row=original.execute('SELECT payload FROM trackman_archives WHERE id=?',(rid,)).fetchone()
        return golf_snapshot(json.loads(row[0]),key[1])
    covered=collections.defaultdict(set);diagnostics={};recovery_keys={(uid,remote) for uid,category,remote in canonical if category=='recovered_golf'};new_id=max_id
    scanned=0;input_bytes=0;recovered=0;legacy=0
    cursor=original.execute("SELECT id,user_id,payload,fetched_at FROM trackman_archives WHERE category='partial_responses' ORDER BY id")
    for rid,user,payload,when in cursor:
        observed=json.loads(payload);assert isinstance(observed,dict)
        category=observed.get('source');identity=str(observed.get('remote_id',''))
        assert isinstance(category,str) and category and identity, 'Unrecognised diagnostic: preserve original and stop'
        key=(user,category,identity);scanned+=1;input_bytes+=len(payload.encode())
        group=diagnostics.setdefault(key,{'first':when,'last':when,'id':rid,'count':0,'legacy_versions':0})
        group['first']=min(group['first'],observed.get('first_seen') or when)
        if (when,rid)>=(group['last'],group['id']):group.update(last=when,id=rid)
        group['count']+=int(observed.get('occurrences',1));group['legacy_versions']+=int(observed.get('format')!=DIAGNOSTIC_FORMAT)
        if observed.get('format')!=DIAGNOSTIC_FORMAT:
            legacy+=1;snapshot=golf_snapshot(observed.get('data'),category)
            if snapshot:
                digest=content_hash(snapshot)
                if digest not in covered[key]:
                    if not contains_golf(reference(key),snapshot):
                        recovery_id='golf-v1:'+content_hash([category,identity,snapshot])
                        if (user,recovery_id) not in recovery_keys:
                            new_id+=1;body=encode({'format':RECOVERY_FORMAT,'source':category,'remote_id':identity,'data':snapshot})
                            target.execute('INSERT INTO main.trackman_archives(id,user_id,category,remote_id,typename,payload,fetched_at) VALUES(?,?,?,?,?,?,?)',(new_id,user,'recovered_golf',recovery_id,None,body,when));recovery_keys.add((user,recovery_id));recovered+=1
                    covered[key].add(digest)
        if scanned%500==0:
            target.commit()
            if progress:progress({'stage':'golf_preservation','responses_checked':scanned,'bytes_checked':input_bytes,'recovered_snapshots':recovered,'seconds':round(time.monotonic()-start,1)})
            available=os.statvfs(destination.parent).f_bavail*os.statvfs(destination.parent).f_frsize
            assert available > 1024**3,'Working disk nearing safety margin; source untouched'
    cursor.close();target.commit()
    for (user,category,identity),group in diagnostics.items():
        observed=json.loads(original.execute('SELECT payload FROM trackman_archives WHERE id=?',(group['id'],)).fetchone()[0])
        if observed.get('format')==DIAGNOSTIC_FORMAT:
            summary=observed
        else:
            summary=diagnostic_summary(category,identity,observed.get('errors') or [],observed.get('data'),now=group['last'])
        summary.update(first_seen=group['first'],last_seen=group['last'],occurrences=group['count'],historical_versions=group['legacy_versions'],historical_count_is_lower_bound=True)
        target.execute('INSERT INTO main.trackman_archives(id,user_id,category,remote_id,typename,payload,fetched_at) VALUES(?,?,?,?,?,?,?)',(group['id'],user,'partial_responses',diagnostic_key(category,identity),None,encode(summary),group['last']))
    target.commit()
    for kind,_,_,sql in objects:
        if kind!='table' and sql:target.execute(sql)
    target.commit();target.execute('DETACH DATABASE original')
    actual_objects=target.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
    assert actual_objects==objects, 'Schema changed'
    checks={}
    for name,expected in protected.items():
        where="category!='partial_responses' AND id<="+str(max_id) if name=='trackman_archives' else ''
        checks[name]=row_digest(target,name,where);assert checks[name]==expected,'Protected rows differ: '+name
    assert target.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    old_fk=set(original.execute('PRAGMA foreign_key_check'));new_fk=set(target.execute('PRAGMA foreign_key_check'))
    assert new_fk==old_fk, 'Foreign-key violations changed'
    assert target.execute('PRAGMA freelist_count').fetchone()[0]==0
    original.close();target.close()
    after=source.stat();assert (before.st_size,before.st_mtime_ns,before.st_ino)==(after.st_size,after.st_mtime_ns,after.st_ino),'Source changed'
    report={'format':'trackman-compaction-report-v1','source_bytes':before.st_size,'candidate_bytes':destination.stat().st_size,'responses_checked':scanned,'legacy_responses_replaced':legacy,'response_payload_bytes':input_bytes,'diagnostic_groups':len(diagnostics),'recovered_golf_snapshots':recovered,'protected_tables':checks,'schema_unchanged':True,'integrity':'ok','foreign_keys_unchanged':True,'source_unchanged':True,'seconds':round(time.monotonic()-start,2)}
    if progress:progress({k:v for k,v in report.items() if k!='protected_tables'})
    return report
