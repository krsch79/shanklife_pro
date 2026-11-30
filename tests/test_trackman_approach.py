import copy,json,math,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
import test_trackman as fixture
from test_trackman import scorecard
from services.trackman_geometry import horizontal_distance,shot_geometry,map_geometry,green_hit
from services.trackman_swing import METRICS,metric_definition
from services.trackman_language import ENGLISH


def shot(**overrides):
    value={'id':'approach','shotNumber':2,'shotResult':'NormalShot','club':'8Iron','launchLie':'Fairway','finalLie':'Rough','launchPosition':{'x':3,'y':900,'z':4,'worldLocation':{'latitude':56,'longitude':-2}},'finalPosition':{'x':0,'y':-30,'z':0,'worldLocation':{'latitude':56.001,'longitude':-2.001}},'measurement':{'clubSpeed':40,'spinRate':3000}}
    value.update(overrides);return value


def hole(**overrides):
    value={'holeNumber':1,'par':4,'isPlayed':True,'pinPosition':{'x':0,'y':0,'z':0,'worldLocation':{'latitude':56.001,'longitude':-2.001}}}
    value.update(overrides);return value


class ApproachGeometryTests(unittest.TestCase):
    def test_horizontal_meter_distance_ignores_elevation_and_keeps_zero(self):
        result=shot_geometry(hole(),shot());self.assertEqual(result['values']['derived.distanceToPinBefore'],5)
        self.assertEqual(result['values']['derived.distanceToPinAfter'],0);self.assertEqual(result['values']['derived.regulationProximity'],0)
        self.assertTrue(result['regulation_approach'])  # A missed green remains in the population.
        for invalid in [None,{}, {'x':False,'z':0},{'x':float('nan'),'z':0},{'x':0,'z':float('inf')}]:
            self.assertIsNone(horizontal_distance(invalid,{'x':0,'z':0}))

    def test_only_the_requested_par_slot_and_real_approaches_qualify(self):
        for par,number in [(3,1),(4,2),(5,3)]:
            self.assertTrue(shot_geometry(hole(par=par),shot(shotNumber=number))['regulation_approach'])
            self.assertFalse(shot_geometry(hole(par=par),shot(shotNumber=number+1))['regulation_approach'])
        for changes in [{'club':'Putter'},{'launchLie':'Green'},{'launchLie':'HoleCup'},{'shotResult':'Gimme'},{'shotResult':'AutoPutt'},{'shotResult':'Drop'},{'shotResult':None},{'club':None},{'shotNumber':True}]:
            self.assertFalse(shot_geometry(hole(),shot(**changes))['regulation_approach'])
        for changes in [{'par':None},{'par':True},{'par':6},{'isPlayed':False}]:self.assertFalse(shot_geometry(hole(**changes),shot())['regulation_approach'])
        self.assertNotIn('derived.regulationProximity',shot_geometry(hole(pinPosition=None),shot())['values'])
        self.assertEqual(shot_geometry(hole(),shot(shotResult='Gimme'))['values'],{})

    def test_unknown_lie_is_not_reported_as_a_missed_green(self):
        self.assertTrue(green_hit('Green'));self.assertTrue(green_hit('HoleCup'))

        for value in ['Rough','Sand','Semirough','Deeprough','Scrub','Mulch','Earth','Concrete']:self.assertFalse(green_hit(value))
        for value in [None,'','Unknown','FutureLie']:self.assertIsNone(green_hit(value))

    def test_geo_coordinates_are_recorded_endpoints_with_safe_missing_state(self):
        result=map_geometry(hole(),shot());self.assertEqual(result['start'],{'lat':56,'lng':-2});self.assertEqual(result['pin'],result['end']);self.assertEqual(result['method'],'recorded-endpoints')
        for invalid in [{'latitude':91,'longitude':0},{'latitude':True,'longitude':0},{'latitude':0,'longitude':float('nan')},{}]:
            self.assertIsNone(map_geometry(hole(),shot(launchPosition={'worldLocation':invalid}))['start'])
        self.assertEqual(map_geometry(hole(),shot(launchPosition={'worldLocation':{'latitude':0,'longitude':0}}))['start'],{'lat':0,'lng':0})
        self.assertFalse(map_geometry(hole(),shot(shotResult='AutoPutt'))['physical'])

    def test_every_known_metric_has_english_terminology_and_separate_units(self):
        self.assertEqual(set(METRICS)-set(ENGLISH),set())
        self.assertEqual(metric_definition('measurement.attackAngle','en')['label'],'Attack Angle')
        self.assertEqual(metric_definition('measurement.attackAngle','en')['short_label'],'Attack Ang.')
        self.assertEqual(metric_definition('measurement.clubSpeed','en')['raw_unit'],'m/s')
        self.assertIn('Normalized',metric_definition('normalizedMeasurement.clubSpeed','en')['label'])
        self.assertNotEqual(metric_definition('measurement.total','en')['label'],metric_definition('shot.total','en')['label'])
        self.assertTrue(metric_definition('derived.regulationProximity','en')['derived'])
        self.assertEqual(metric_definition('measurement.nested.clubSpeed','en')['unit'],'unknown')

    def test_two_migration_processes_create_only_the_new_table(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'old.db';c=sqlite3.connect(path);c.execute('create table users(id integer primary key,username text)');c.execute("insert into users values(7,'unchanged')");c.commit();c.close()
            args=[sys.executable,'scripts/migrate_trackman_preferences.py','--database',str(path)]
            processes=[subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
            for p in processes:
                out,err=p.communicate(timeout=30);self.assertEqual(p.returncode,0,err.decode())
            c=sqlite3.connect(path);self.assertEqual(c.execute('select * from users').fetchall(),[(7,'unchanged')]);self.assertEqual(c.execute('select * from trackman_preferences').fetchall(),[])
            c.execute('insert into trackman_preferences(user_id) values(7)');self.assertEqual(c.execute('select field_language from trackman_preferences').fetchone()[0],'en')
            with self.assertRaises(sqlite3.IntegrityError):c.execute("update trackman_preferences set field_language='de'")
            c.close()


class ApproachRouteTests(unittest.TestCase):
    setUp=fixture.TrackManIntegrationTests.setUp
    tearDown=fixture.TrackManIntegrationTests.tearDown
    seed_card=fixture.TrackManIntegrationTests.seed_card

    def seed_approach(self):
        card=scorecard();card['holes'][0].update(hole());card['holes'][0]['shots']=[shot()];self.seed_card(**card)
        return self.client.get('/me/trackman/swing/data').json

    def token(self):
        with self.client.session_transaction() as state:state['trackman_csrf']='test-trackman-csrf'
        return {'X-CSRF-Token':'test-trackman-csrf'}

    def test_gets_add_derived_data_and_map_without_rewriting_original_archive(self):
        from services.trackman_models import TrackManArchive
        data=self.seed_approach();event=data['events'][0]
        with self.app.app_context():before=TrackManArchive.query.filter_by(category='scorecards',user_id=self.owner).one().payload
        self.assertEqual(data['field_language'],'en');self.assertEqual(event['values']['derived.regulationProximity'],0);self.assertTrue(event['regulation_approach']);self.assertIs(event['approach_green'],False)
        detail=self.client.get(f"/me/trackman/swing/shot/{event['round_id']}/{event['key']}").json
        self.assertEqual(detail['geometry']['distance_before'],5);self.assertEqual(detail['geometry']['distance_after'],0);self.assertNotIn('derived',detail['raw'])
        with self.app.app_context():self.assertEqual(TrackManArchive.query.filter_by(category='scorecards',user_id=self.owner).one().payload,before)
        response=self.client.get('/me/trackman/swing');self.assertIn(b'OpenStreetMap',self.client.get('/static/trackman-shot-map.js').data);self.assertIn(b'id="field-language"',response.data)

    def test_language_is_english_by_default_and_saved_only_for_authenticated_owner(self):
        from services.trackman_models import TrackManPreference
        self.seed_approach();headers=self.token()
        response=self.client.post('/me/trackman/preferences',json={'field_language':'nb','user_id':self.other},headers=headers);self.assertEqual(response.status_code,200)
        data=self.client.get('/me/trackman/swing/data').json;self.assertEqual(data['field_language'],'nb');self.assertEqual(next(m['label'] for m in data['metrics'] if m['key']=='measurement.clubSpeed'),'Køllehastighet')
        with self.app.app_context():self.assertIsNone(self.db.session.get(TrackManPreference,self.other));self.assertEqual(self.db.session.get(TrackManPreference,self.owner).field_language,'nb')
        with self.client.session_transaction() as state:state['user_id']=self.other
        self.assertEqual(self.client.get('/me/trackman/swing/data').json['field_language'],'en')
        with self.client.session_transaction() as state:state['user_id']=self.owner
        self.assertEqual(self.client.get('/me/trackman/swing/data').json['field_language'],'nb')
        response=self.client.post('/me/trackman/preferences',json={'field_language':'en'},headers=self.token());self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.get('/me/trackman/swing/data').json['field_language'],'en')

    def test_invalid_language_and_missing_csrf_do_not_write_preferences(self):
        from services.trackman_models import TrackManPreference
        for body in [{'field_language':'de'},{'field_language':True},{'field_language':[]},[],None]:
            response=self.client.post('/me/trackman/preferences',json=body,headers=self.token());self.assertEqual(response.status_code,400)
        response=self.client.post('/me/trackman/preferences',json={'field_language':'nb'});self.assertEqual(response.status_code,400)
        with self.app.app_context():self.assertEqual(TrackManPreference.query.count(),0)

    def test_derived_and_geo_data_cannot_be_read_by_another_user(self):
        data=self.seed_approach();row=data['events'][0]
        with self.client.session_transaction() as state:state['user_id']=self.other
        self.assertEqual(self.client.get(f"/me/trackman/swing/data?round_id={row['round_id']}").status_code,404)
        self.assertEqual(self.client.get(f"/me/trackman/swing/shot/{row['round_id']}/{row['key']}").status_code,404)
