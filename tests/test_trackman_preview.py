import unittest

import test_trackman as fixture
from test_trackman import scorecard
from services.trackman_swing import shot_preview


class PreviewTests(unittest.TestCase):
    def test_independent_mph_conversion_zero_signed_angles_and_distinct_sources(self):
        event = {'eligible': True, 'values': {'measurement.ballSpeed': 44.704,
                 'measurement.clubSpeed': 20, 'measurement.clubPath': -2.3,
                 'measurement.spinRate': 0, 'measurement.carry': 100,
                 'measurement.total': 120, 'shot.total': 115,
                 'normalizedMeasurement.carry': 110, 'measurement.futureUnknown': 123}}
        original = event['values'].copy()
        rows = {r['key']: r for r in shot_preview(event, 'en')}
        self.assertEqual(rows['measurement.ballSpeed']['value'], '100,0')
        self.assertEqual(rows['measurement.ballSpeed']['unit'], 'mph')
        self.assertEqual(rows['measurement.ballSpeed']['speed_ms'], 44.704)
        self.assertEqual(rows['measurement.clubPath']['value'], '-2,3')
        self.assertEqual(rows['measurement.spinRate']['value'], '0')
        self.assertEqual(rows['shot.total']['value'], '115,0')
        self.assertEqual(rows['measurement.total']['value'], '120,0')
        self.assertEqual(rows['normalizedMeasurement.carry']['value'], '110,0')
        self.assertNotEqual(rows['measurement.total']['label'], rows['shot.total']['label'])
        self.assertIn('Normalized', rows['normalizedMeasurement.carry']['label'])
        self.assertNotIn('measurement.futureUnknown', rows)
        self.assertEqual(event['values'], original)
        nb = {r['key']: r for r in shot_preview(event, 'nb')}
        self.assertNotEqual(nb['measurement.clubPath']['label'], rows['measurement.clubPath']['label'])

    def test_missing_and_assigned_measurements_are_not_presented_as_swings(self):
        for value in [None, False, float('inf'), float('nan'), '40']:
            self.assertEqual(shot_preview({'eligible': True, 'values': {'measurement.ballSpeed': value}}), [])
        self.assertEqual(shot_preview({'eligible': False, 'values': {'measurement.ballSpeed': 999}}), [])


class PreviewRouteTests(unittest.TestCase):
    setUp = fixture.TrackManIntegrationTests.setUp
    tearDown = fixture.TrackManIntegrationTests.tearDown
    seed_card = fixture.TrackManIntegrationTests.seed_card

    def test_hole_length_preview_sources_and_user_language(self):
        data = scorecard()
        data['holes'][0].update(distance=560, shots=[{'id': 'one', 'shotNumber': 1,
            'shotResult': 'NormalShot', 'club': 'Driver', 'total': 241,
            'measurement': {'ballSpeed': 44.704, 'clubSpeed': 30, 'clubPath': -2.3, 'carry': 230, 'spinRate': 0}}])
        self.seed_card(**data)
        from services.trackman_models import TrackManRound
        from services.trackman_swing import round_shot_view
        with self.app.app_context():
            rid = TrackManRound.query.filter_by(user_id=self.owner).one().id
            view = round_shot_view(self.owner, rid)
            self.assertEqual(view['groups'][0]['length'], 560)
            self.assertIsNone(view['groups'][1]['length'])
        page = self.client.get(f'/me/trackman/round/{rid}/shots')
        self.assertEqual(page.status_code, 200)
        self.assertIn('560 m', page.text)
        self.assertIn('Club Path', page.text)
        self.assertIn('100,0', page.text)
        self.assertIn('data-speed-ms="44.704"', page.text)
        self.assertIn('<details class="round-shot-expand"', page.text)
        self.assertIn('Alle slagdata og kart', page.text)
        from services.version import APP_VERSION
        self.assertIn('trackman-round-shots.js?v=' + APP_VERSION, page.text)
        with self.client.session_transaction() as state:state['user_id'] = self.other
        self.assertEqual(self.client.get(f'/me/trackman/round/{rid}/shots').status_code, 404)
