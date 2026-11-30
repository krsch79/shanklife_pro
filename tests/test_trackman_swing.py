import json
import math
import unittest
from pathlib import Path

import test_trackman as trackman_fixture
from test_trackman import scorecard
from services.trackman_swing import finite_number, flatten, metric_definition


class SwingValueTests(unittest.TestCase):
    def test_only_finite_numbers_are_metrics_but_zero_and_false_are_preserved(self):
        self.assertTrue(finite_number(0))
        for value in [False, True, None, '3', math.inf, math.nan]:
            self.assertFalse(finite_number(value))
        flat = dict(flatten({'zero': 0, 'flag': False, 'empty': [], 'none': None, 'large': list(range(9)), 'invalid': math.nan}))
        self.assertEqual(flat['zero'], 0)
        self.assertIs(flat['flag'], False)
        self.assertEqual(flat['large'], {'items': 9, 'open_detail': True})
        self.assertNotIn('invalid', flat)
        self.assertNotIn('empty', flat)

    def test_unknown_and_normalized_fields_never_inherit_an_ambiguous_unit(self):
        known = metric_definition('measurement.clubSpeed')
        self.assertEqual(known['raw_unit'], 'm/s')
        self.assertEqual(known['unit'], 'speed')
        self.assertIn('normalisert', metric_definition('normalizedMeasurement.clubSpeed')['label'])
        self.assertEqual(metric_definition('measurement.nested.clubSpeed')['unit'], 'unknown')
        self.assertEqual(metric_definition('measurement.newField')['unit'], 'unknown')
        self.assertNotEqual(metric_definition('shot.total')['label'], metric_definition('measurement.total')['label'])


class SwingRouteTests(unittest.TestCase):
    setUp = trackman_fixture.TrackManIntegrationTests.setUp
    tearDown = trackman_fixture.TrackManIntegrationTests.tearDown
    seed_card = trackman_fixture.TrackManIntegrationTests.seed_card

    def dataset(self, **overrides):
        data = scorecard(**overrides)
        data['holes'][0]['shots'] = [
            {'id': 'physical', 'shotNumber': 1, 'club': 'Driver', 'shotResult': 'NormalShot', 'total': 240, 'launchLie': 'Tee', 'measurement': {'clubSpeed': 44.704, 'ballSpeed': 67.056, 'attackAngle': 0, 'impactHeight': .01, 'futureMetric': 0, 'missing': None, 'notNumeric': False}, 'normalizedMeasurement': {'ballSpeed': 70}, 'aimPoint': {'x': 0}, 'videos': [{'value': n} for n in range(10)]},
            {'id': 'gimme', 'shotNumber': 2, 'club': 'Driver', 'shotResult': 'Gimme', 'total': 0, 'measurement': {'clubSpeed': 999, 'ballSpeed': 999}},
            {'id': 'auto', 'shotNumber': 3, 'club': 'Driver', 'shotResult': 'AutoPutt', 'measurement': {'clubSpeed': 888}},
            {'id': 'drop', 'shotNumber': 4, 'club': 'Driver', 'shotResult': 'Drop', 'measurement': {'clubSpeed': 777}},
            {'id': 'putt', 'shotNumber': 5, 'club': 'Putter', 'shotResult': 'HoleOut', 'measurement': {'ballSpeed': 2}},
            {'id': 'rehit', 'shotNumber': 6, 'club': 'Driver', 'shotResult': 'Rehit', 'measurement': {'ballSpeed': 65}},
            {'id': 'unknown', 'shotNumber': 7, 'club': 'Driver', 'shotResult': 'FutureEvent', 'measurement': {'clubSpeed': 666}},
            {'id': 'missing', 'shotNumber': 8, 'club': 'Driver', 'shotResult': 'NormalShot'},
        ]
        self.seed_card(**data)
        response = self.client.get('/me/trackman/swing/data')
        self.assertEqual(response.status_code, 200)
        return response.json

    def test_real_swings_are_distinct_from_assigned_events_with_measurements(self):
        data = self.dataset()
        self.assertEqual(data['totals']['events'], 8)
        self.assertEqual(data['totals']['physical_shots'], 4)
        self.assertEqual([e['result'] for e in data['events'] if e['eligible']], ['NormalShot', 'HoleOut', 'Rehit', 'NormalShot'])
        speeds = next(m for m in data['metrics'] if m['key'] == 'measurement.clubSpeed')
        self.assertEqual(speeds['physical_count'], 1)
        self.assertEqual(speeds['count'], 5)
        self.assertEqual(data['speed_default'], 'mph')
        self.assertEqual(data['events'][0]['values']['measurement.clubSpeed'], 44.704)
        self.assertEqual(data['events'][0]['values']['normalizedMeasurement.ballSpeed'], 70)
        self.assertEqual(data['events'][0]['values']['measurement.attackAngle'], 0)
        self.assertNotIn('measurement.notNumeric', data['events'][0]['values'])
        self.assertIs(data['events'][0]['context']['measurement.notNumeric'], False)
        self.assertEqual(next(m for m in data['metrics'] if m['key'] == 'measurement.futureMetric')['unit'], 'unknown')

    def test_large_arrays_are_lazy_and_detail_contains_all_values_without_foreign_refs(self):
        data = self.dataset()
        row = data['events'][0]
        self.assertEqual(row['context']['videos'], {'items': 10, 'open_detail': True})
        response = self.client.get(f"/me/trackman/swing/shot/{row['round_id']}/{row['key']}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json['raw']['videos']), 10)
        self.assertEqual(response.json['raw']['aimPoint']['x'], 0)
        self.assertEqual(response.headers['Cache-Control'], 'private, no-store')
        self.assertEqual(self.client.get(f"/me/trackman/swing/shot/{row['round_id']}/{'0'*24}").status_code, 404)

    def test_compact_transport_preserves_every_field_zero_and_false(self):
        original = self.dataset()
        response = self.client.get('/me/trackman/swing/data?compact=1')
        packed = response.json
        self.assertEqual(packed['encoding'], 'columns-v1')
        self.assertEqual(packed['totals'], original['totals'])
        metric_keys = [f['key'] for f in packed['metrics']]
        context_keys = [f['key'] for f in packed['context_fields']]
        for old, new in zip(original['events'], packed['events']):
            values = {k: v for k, v in zip(metric_keys, new['values']) if v is not None}
            context = {k: v for k, v in zip(context_keys, new['context']) if v is not None}
            self.assertEqual(values, old['values'])
            self.assertEqual(context, old['context'])
        self.assertEqual(response.headers['Cache-Control'], 'private, no-store')

    def test_driver_selection_preserves_par_three_irons_and_hole_numbers(self):
        card = scorecard(numberOfHolesToPlay=18, grossScore=72)
        template = card['holes'][0]
        card['holes'] = []
        for number in range(1, 19):
            club = '7Iron' if number in (8, 11) else 'Driver'
            card['holes'].append({**template, 'holeNumber': number, 'par': None if number == 18 else 3 if number in (1, 8, 11) else 4,
                'shots': [{'id': str(number), 'shotNumber': 1, 'club': club, 'shotResult': 'NormalShot', 'measurement': {'spinRate': 3000}},
                          {'id': 'gimme-'+str(number), 'shotNumber': 2, 'club': 'Putter', 'shotResult': 'Gimme'}]})
        self.seed_card(**card)
        data = self.client.get('/me/trackman/swing/data').json
        drivers = [row for row in data['events'] if row['eligible'] and row['club'] == 'Driver']
        self.assertEqual(len(drivers), 16)
        self.assertEqual([row['hole'] for row in drivers], [n for n in range(1, 19) if n not in (8, 11)])
        self.assertEqual([(row['hole'], row['club'], row['par']) for row in data['events'] if row['eligible'] and row['hole'] in (8, 11)], [(8, '7Iron', 3), (11, '7Iron', 3)])
        self.assertEqual(drivers[0]['par'], 3)  # Par alone never overrides a recorded club.
        self.assertIsNone(drivers[-1]['par'])
        self.assertEqual(len(data['rounds'][0]['holes']), 18)
        self.assertIsNone(data['rounds'][0]['holes'][-1]['par'])

    def test_endpoints_are_owner_scoped_and_cannot_request_other_round_or_shot(self):
        self.dataset()
        self.seed_card(owner=self.other, id='foreign-private-round')
        from services.trackman_models import TrackManRound, TrackManAccount
        with self.app.app_context():
            foreign = TrackManRound.query.filter_by(user_id=self.other).one().id
            account = self.db.session.get(TrackManAccount, self.owner)
            account.credentials = 'must-never-leave-the-account-table'
            self.db.session.commit()
        for path in ['/me/trackman/swing', '/me/trackman/swing/data']:
            self.assertEqual(self.client.get(path + '?round_id=' + str(foreign)).status_code, 404)
            self.assertEqual(self.client.get(path + '?round_id=abc').status_code, 400)
            self.assertEqual(self.client.get(path + '?round_id=' + '9' * 100).status_code, 400)
        self.assertEqual(self.client.get(f"/me/trackman/swing/shot/{foreign}/{'a'*24}").status_code, 404)
        response = self.client.get('/me/trackman/swing/data')
        self.assertNotIn(b'foreign-private-round', response.data)
        self.assertNotIn(b'must-never-leave', response.data)
        self.assertEqual(response.headers['Cache-Control'], 'private, no-store')
        page = self.client.get('/me/trackman/swing')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'<option value="mph">mph</option>', page.data)
        with self.client.session_transaction() as session: session.clear()
        self.assertEqual(self.client.get('/me/trackman/swing/data').status_code, 302)

    def test_duplicate_references_are_omitted_but_missing_ids_stay_separate(self):
        data = scorecard()
        first = {'id': 'same', 'club': 'Driver', 'shotResult': 'NormalShot', 'measurement': {'ballSpeed': 40}}
        data['holes'][0]['shots'] = [first, first] + [{'shotResult': 'NormalShot'}, {'shotResult': 'NormalShot'}] + [
            {'id': identity, 'shotResult': 'NormalShot'} for identity in ['', '', '   ', '   ', 0, 0]
        ]
        data['holes'][1]['shots'] = [first]
        self.seed_card(**data)
        result = self.client.get('/me/trackman/swing/data').json
        self.assertEqual(result['totals']['events'], 8)
        self.assertEqual(result['totals']['duplicate_events_omitted'], 3)
        self.assertEqual(result['totals']['physical_shots'], 8)

    def test_team_unknown_and_unplayed_holes_remain_explicit_not_guessed(self):
        data = self.dataset(isTeamScorecard=True, bayKind='RANGE_BAY')
        self.assertEqual(data['rounds'][0]['scope'], 'team')
        self.assertEqual(data['rounds'][0]['environment'], 'unknown')
        card = scorecard(id='partial');card['holes'][0]['isPlayed'] = False
        card['holes'][0]['shots'] = [{'shotResult': 'NormalShot', 'measurement': {'ballSpeed': 30}}]
        self.seed_card(**card)
        result = self.client.get('/me/trackman/swing/data').json
        self.assertEqual(len(result['rounds']), 2)
        self.assertEqual(result['totals']['physical_shots'], 5)

    def test_empty_history_and_reads_do_not_change_original_archives(self):
        self.assertEqual(self.client.get('/me/trackman/swing/data').json['totals']['events'], 0)
        data = self.dataset()
        from services.trackman_models import TrackManArchive, TrackManRound
        def snapshot():
            with self.app.app_context():
                return ([(r.id,r.payload,r.fetched_at) for r in TrackManArchive.query.order_by(TrackManArchive.id)], [(r.id,r.summary,r.user_id) for r in TrackManRound.query.order_by(TrackManRound.id)])
        before=snapshot();row=data['events'][0]
        self.client.get('/me/trackman/swing')
        self.client.get('/me/trackman/swing/data')
        self.client.get(f"/me/trackman/swing/shot/{row['round_id']}/{row['key']}")
        self.assertEqual(before,snapshot())

    def test_round_without_archive_keeps_its_empty_selection(self):
        self.dataset()
        from services.trackman_rounds import save_scorecard
        from services.trackman_models import TrackManRound
        with self.app.app_context():
            save_scorecard(self.owner, scorecard(id='missing-archive'))
            self.db.session.commit()
            row_id = TrackManRound.query.filter_by(user_id=self.owner, remote_id='missing-archive').one().id
        result = self.client.get('/me/trackman/swing/data?round_id='+str(row_id)).json
        self.assertEqual(result['totals']['events'], 0)
        self.assertEqual([r['id'] for r in result['rounds']], [row_id])

    def test_changed_modules_have_matching_versioned_shell_assets(self):
        from services.version import APP_VERSION
        page = self.client.get('/me/trackman/swing').get_data(as_text=True)
        sw = Path('static/sw.js').read_text()
        for name in ['trackman-swing.css','trackman-swing.js','vendor/leaflet-1.9.4/leaflet.css']:
            self.assertIn(name+'?v='+APP_VERSION,page)
        self.assertIn("./trackman-swing-math.js?v="+APP_VERSION,Path('static/trackman-swing.js').read_text())
        self.assertIn("./trackman-shot-map.js?v="+APP_VERSION,Path('static/trackman-swing.js').read_text())
        self.assertIn("./vendor/leaflet-1.9.4/leaflet-src.esm.js?v="+APP_VERSION,Path('static/trackman-shot-map.js').read_text())
        for name in ['trackman-swing.css','trackman-swing.js','trackman-swing-math.js','trackman-shot-map.js','vendor/leaflet-1.9.4/leaflet.css','vendor/leaflet-1.9.4/leaflet-src.esm.js']:
            self.assertIn('/static/'+name+'?v='+APP_VERSION,sw)
