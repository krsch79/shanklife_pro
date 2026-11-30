import hashlib
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_trackman as fixture
from test_trackman import scorecard
from services.trackman_retention import (DIAGNOSTIC_FORMAT, contains_golf, diagnostic_summary,
    golf_snapshot, record_diagnostic, record_recovery, prune_history)


class GolfPreservationTests(unittest.TestCase):
    def test_context_queries_stay_thin_without_dropping_unknown_measurements(self):
        from services.trackman_api import TrackManClient
        def field(name,kind,target):return {'name':name,'args':[],'type':{'kind':kind,'name':target}}
        client=TrackManClient()
        client.schema={
            'Scorecard':{'kind':'OBJECT','fields':[field('id','SCALAR','ID'),field('course','OBJECT','Course'),field('measurement','OBJECT','Measurement'),field('eventLogs','OBJECT','EventLog')]},
            'Course':{'kind':'OBJECT','fields':[field('id','SCALAR','ID'),field('displayName','SCALAR','String'),field('descriptionFileJson','SCALAR','String')]},
            'Measurement':{'kind':'OBJECT','fields':[field('clubSpeed','SCALAR','Float'),field('futureMetric','SCALAR','Float'),field('descriptionFileJson','SCALAR','String')]},
            'EventLog':{'kind':'OBJECT','fields':[field('eventData','SCALAR','String')]}}
        try:
            query=client.selection('Scorecard')
            self.assertIn('course { __typename id displayName }',query)
            self.assertIn('clubSpeed',query);self.assertIn('futureMetric',query)
            self.assertEqual(query.count('descriptionFileJson'),1)  # Unknown measurement scalars remain available.
            self.assertNotIn('eventLogs {',query)
        finally:client.close()

    def test_golf_snapshot_keeps_unknown_measurements_zero_false_and_vectors(self):
        card=scorecard();card.update(eventLogs={'items':[{'nonce':'one'}]},createdAt='volatile')
        card['holes'][0]['shots']=[{'id':'shot','club':'7Iron','measurement':{'future':0,'flag':False,'vector':[None,0,False],'nested':{'createdAt':17}},'launchPosition':{'image':{'x':0,'flag':False}},'videos':[{'url':'unused'}]}]
        core=golf_snapshot(card,'scorecards');values=core['holes'][0]['shots'][0]['measurement']
        self.assertEqual(values['future'],0);self.assertIs(values['flag'],False)
        self.assertEqual(values['vector'],[None,0,False]);self.assertEqual(values['nested']['createdAt'],17)
        self.assertNotIn('eventLogs',core);self.assertNotIn('createdAt',core)
        self.assertEqual(core['holes'][0]['shots'][0]['launchPosition']['image'],{'x':0,'flag':False})
        self.assertFalse(contains_golf({'flag':0},{'flag':False}))
        self.assertTrue(contains_golf({'items':[{'id':'b','value':2},{'id':'a','value':0}]},{'items':[{'id':'a','value':0}]}))
        self.assertFalse(contains_golf({'items':[{'id':'a','value':1}]},{'items':[{'id':'a','value':0}]}))

    def test_diagnostics_have_fixed_identity_and_bounded_paths_not_bodies(self):
        body={'measurement':{'spinRate':3000},'eventLogs':['x'*200000]}
        paths=['node.'+str(i)+'.'+('x'*200) for i in range(2000)]
        result=diagnostic_summary('scorecards','one',paths,body,now='2026-11-30T12:00:00')
        self.assertLess(len(json.dumps(result).encode()),65536)
        self.assertTrue(result['errors_truncated']);self.assertEqual(result['errors_total'],2000)
        self.assertFalse(result['body_retained']);self.assertNotIn('data',result)
        next_value=diagnostic_summary('scorecards','one',['node.changed'],body,result,now='2026-11-30T13:00:00')
        self.assertEqual(next_value['first_seen'],result['first_seen']);self.assertEqual(next_value['occurrences'],2)


class RetentionIntegrationTests(unittest.TestCase):
    setUp=fixture.TrackManIntegrationTests.setUp
    tearDown=fixture.TrackManIntegrationTests.tearDown
    seed_card=fixture.TrackManIntegrationTests.seed_card

    def test_repeated_partial_responses_do_not_accumulate_full_bodies(self):
        from services.trackman_sync import archive_read
        from services.trackman_models import TrackManArchive
        with self.app.app_context():
            for i in range(40):
                card=scorecard();card['eventLogs']={'nonce':str(i),'data':'x'*100000}
                card['holes'][0]['shots']=[{'id':'zero','club':'Driver','shotResult':'NormalShot','measurement':{'speed':0,'flag':False}}]
                archive_read(self.owner,'scorecards','own-card',card,SimpleNamespace(read_errors=['node.optional.'+str(i%2)]));self.db.session.commit()
            rows=TrackManArchive.query.filter_by(user_id=self.owner,category='partial_responses').all()
            self.assertEqual(len(rows),1);self.assertLess(len(rows[0].payload),3000)
            self.assertEqual(json.loads(rows[0].payload)['occurrences'],40)
            current=json.loads(TrackManArchive.query.filter_by(user_id=self.owner,category='scorecards').one().payload)
            self.assertEqual(current['holes'][0]['shots'][0]['measurement'],{'speed':0,'flag':False})
            record_diagnostic(self.other,'scorecards','own-card',{},['other-only']);self.db.session.commit()
            self.assertEqual(TrackManArchive.query.filter_by(category='partial_responses').count(),2)

    def test_unchanged_content_does_not_rewrite_and_false_is_not_zero(self):
        from services.trackman_sync import archive
        with self.app.app_context():
            row=archive(self.owner,'profile','one',{'flag':False,'a':1});row.fetched_at=datetime(2026,1,1);self.db.session.commit()
            same=archive(self.owner,'profile','one',{'a':1,'flag':False});self.db.session.commit()
            self.assertEqual(same.fetched_at,datetime(2026,1,1))
            changed=archive(self.owner,'profile','one',{'a':1,'flag':0});self.db.session.commit()
            self.assertNotEqual(changed.fetched_at,datetime(2026,1,1))

    def test_ambiguous_partial_shots_preserve_items_and_conflicting_values(self):
        from services.trackman_sync import archive, archive_read
        from services.trackman_models import TrackManArchive
        for identity in ['', 'duplicate', None]:
            with self.subTest(identity=identity), self.app.app_context():
                old={'shots':[{'id':identity,'measurement':{'a':1,'conflict':0}},
                              {'id':identity,'measurement':{'b':2}}]}
                incoming={'shots':[{'id':identity,'measurement':{'c':3,'conflict':False}}]}
                archive(self.owner,'activities','ambiguous',old);self.db.session.commit()
                result=archive_read(self.owner,'activities','ambiguous',incoming,SimpleNamespace(read_errors=['node.optional']))
                self.db.session.commit()
                self.assertEqual(len(result['shots']),2)
                self.assertEqual(result['shots'][0]['measurement'],{'a':1,'c':3,'conflict':False})
                self.assertEqual(result['shots'][1]['measurement'],{'b':2})
                recoveries=[json.loads(r.payload)['data'] for r in TrackManArchive.query.filter_by(user_id=self.owner,category='recovered_golf').all()]
                self.assertTrue(any(contains_golf(value,golf_snapshot(old,'activities')) for value in recoveries))

    def test_recovery_is_deduplicated_and_not_counted_as_current_round(self):
        from services.trackman_models import TrackManArchive,TrackManRound
        self.seed_card()
        with self.app.app_context():
            for i in range(10):
                card=scorecard();card['eventLogs']={'nonce':i};card['holes'][0]['shots']=[{'club':'7Iron','measurement':{'unknown':0,'flag':False}}]
                record_recovery(self.owner,'scorecards','own-card',{'node':card})
            self.db.session.commit()
            self.assertEqual(TrackManArchive.query.filter_by(category='recovered_golf').count(),1)
            self.assertEqual(TrackManRound.query.count(),1)
        self.assertEqual(len(self.client.get('/me/trackman/swing/data').json['rounds']),1)

    def test_retention_only_prunes_current_users_metadata_not_golf_or_legacy(self):
        from services.trackman_sync import archive
        from services.trackman_models import TrackManArchive
        now=datetime(2026,11,30)
        with self.app.app_context():
            self.seed_card()
            for uid in [self.owner,self.other]:
                for i in range(3):
                    row=record_diagnostic(uid,'scorecards',str(i),{},['node.optional']);row.fetched_at=now-timedelta(days=i)
            archive(self.owner,'partial_responses','legacy',{'data':{'keep':'until migration'}})
            record_recovery(self.owner,'activities','old',{'strokes':[{'measurement':{'speed':0}}]})
            self.db.session.commit()
            with patch('services.trackman_retention.MAX_USER_DIAGNOSTICS',1):self.assertEqual(prune_history(self.owner,now),2)
            self.db.session.commit()
            self.assertEqual(TrackManArchive.query.filter_by(user_id=self.other,category='partial_responses').count(),3)
            self.assertEqual(TrackManArchive.query.filter_by(user_id=self.owner,category='partial_responses').count(),2)
            self.assertEqual(TrackManArchive.query.filter_by(category='recovered_golf').count(),1)

    def test_index_revision_weekly_and_manual_refresh_do_not_miss_changes(self):
        from services.trackman_sync import sync_account,store_tokens
        from services.trackman_models import TrackManAccount,TrackManArchive
        calls=[];revision=['2026-11-28T12:00:00Z']
        class Client:
            def __init__(self,*args):self.schema={};self.gaps=set();self.boundaries=set();self.read_errors=[]
            def load_schema(self):return {}
            def query(self,*args):return {'me':{'profile':{'id':'own-player'}}}
            def root(self,*args,**kwargs):return [{'id':'one','__typename':'Scorecard','version':3,'lastUpdatedAt':revision[0]}],True
            def node(self,*args):calls.append(revision[0]);return scorecard(id='one',version=3,lastUpdatedAt=revision[0])
            def close(self):pass
        with self.app.app_context(),patch('services.trackman_sync.TrackManClient',Client),patch('services.trackman_sync.ROOTS',('scorecards',)):
            store_tokens(self.db.session.get(TrackManAccount,self.owner),{'access_token':'fake-only','expires_in':86400});self.db.session.commit()
            sync_account(self.owner);report=sync_account(self.owner)
            self.assertEqual(len(calls),1);self.assertEqual(report['sources']['scorecards']['skipped_unchanged'],1)
            sync_account(self.owner,force_full=True);self.assertEqual(len(calls),2)
            revision[0]='2026-11-29T12:00:00Z';sync_account(self.owner);self.assertEqual(len(calls),3)
            checkpoint=TrackManArchive.query.filter_by(category='sync_state').one();data=json.loads(checkpoint.payload);data['last_full_epoch']-=8*86400;checkpoint.payload=json.dumps(data);self.db.session.commit()
            sync_account(self.owner);self.assertEqual(len(calls),4)
            revision[0]=None;sync_account(self.owner);sync_account(self.owner);self.assertEqual(len(calls),6)


class OfflineCompactionTests(unittest.TestCase):
    def test_shadow_copy_preserves_all_other_data_and_recovers_unique_golf(self):
        from services.trackman_compaction import compact_database
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'source.db';candidate=Path(folder)/'candidate.db';c=sqlite3.connect(source)
            c.executescript('''CREATE TABLE users(id INTEGER PRIMARY KEY,secret BLOB);
                CREATE TABLE trackman_archives(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),category TEXT,remote_id TEXT,typename TEXT,payload TEXT,fetched_at TEXT,UNIQUE(user_id,category,remote_id));
                CREATE TABLE trackman_rounds(id INTEGER PRIMARY KEY,user_id INTEGER,summary TEXT);
                CREATE TABLE surveys(id INTEGER PRIMARY KEY AUTOINCREMENT,geometry TEXT);
                CREATE TABLE access_map(user_id INTEGER,app TEXT,PRIMARY KEY(user_id,app));
                CREATE VIEW public_scores AS SELECT id,summary FROM trackman_rounds;
                CREATE TABLE audit_log(value TEXT);
                CREATE TRIGGER survey_audit AFTER INSERT ON surveys BEGIN INSERT INTO audit_log VALUES('survey saved'); END;''')
            c.execute('INSERT INTO users VALUES(1,?)',(b'private-token-unchanged',));c.execute('INSERT INTO trackman_rounds VALUES(1,1,?)',('original-score',));c.execute('INSERT INTO surveys VALUES(9,?)',('original-geometry',));c.execute('INSERT INTO access_map(rowid,user_id,app) VALUES(57,1,?)',('shanklife-pro',))
            card=scorecard();card['holes'][0]['shots']=[{'id':'s','club':'Driver','measurement':{'speed':40,'flag':False}}]
            c.execute('INSERT INTO trackman_archives VALUES(1,1,?,?,?,?,?)',('scorecards','own-card','Scorecard',json.dumps(card),'2026-11-30 10:00:00'))
            for i in range(2,8):
                old=json.loads(json.dumps(card));old['eventLogs']={'nonce':i,'irrelevant':'x'*10000}
                if i in [4,5]:old['holes'][0]['shots'][0]['measurement']['future']=0
                partial={'source':'scorecards','remote_id':'own-card','errors':['node.optional'],'data':old}
                c.execute('INSERT INTO trackman_archives VALUES(?,1,?,?,?,?,?)',(i,'partial_responses','digest'+str(i),None,json.dumps(partial),'2026-11-30 '+('12:00:00' if i==3 else '11:00:00')))
            c.commit();c.close();before=hashlib.sha256(source.read_bytes()).hexdigest()
            report=compact_database(source,candidate)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),before)
            self.assertEqual(report['responses_checked'],6);self.assertEqual(report['diagnostic_groups'],1);self.assertEqual(report['recovered_golf_snapshots'],1)
            d=sqlite3.connect(candidate);self.assertEqual(d.execute('SELECT secret FROM users').fetchone()[0],b'private-token-unchanged')
            self.assertEqual(d.execute('SELECT rowid FROM access_map').fetchone()[0],57)
            self.assertEqual(d.execute("SELECT geometry FROM surveys WHERE id=9").fetchone()[0],'original-geometry')
            self.assertEqual(d.execute('SELECT COUNT(*) FROM audit_log').fetchone()[0],1)
            diagnostic=json.loads(d.execute("SELECT payload FROM trackman_archives WHERE category='partial_responses'").fetchone()[0])
            self.assertEqual(diagnostic['last_seen'],'2026-11-30 12:00:00');self.assertFalse(diagnostic['body_retained'])
            recovery=json.loads(d.execute("SELECT payload FROM trackman_archives WHERE category='recovered_golf'").fetchone()[0]);self.assertEqual(recovery['data']['holes'][0]['shots'][0]['measurement']['future'],0)
            d.close()
