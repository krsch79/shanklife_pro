import copy
import json
import unittest

import test_trackman as fixture
from test_trackman import scorecard
from services.trackman_scoring import is_physical_shot, missing_gimme
from services.trackman_geometry import shot_geometry


def first_hole():
    return {'holeNumber': 1, 'par': 5, 'grossScore': 5, 'putts': 1,
            'isPlayed': True, 'gimmeWasGiven': True, 'pinPosition': {'x': 0, 'z': 0}, 'shots': [
        {'id': 'drive', 'shotNumber': 1, 'club': 'Driver', 'shotResult': 'NormalShot'},
        {'id': 'wood', 'shotNumber': 2, 'club': '3Wood', 'shotResult': 'NormalShot'},
        {'id': 'iron', 'shotNumber': 3, 'club': '7Iron', 'shotResult': 'NormalShot'},
        {'id': 'wedge', 'shotNumber': 4, 'club': '52Wedge', 'shotResult': 'Gimme',
         'launchLie': 'Rough', 'finalLie': 'Green', 'total': 17.900057536187884,
         'launchPosition': {'x': 16.768, 'z': 0}, 'finalPosition': {'x': 1.611930711, 'z': 0},
         'measurement': {'ballSpeed': 9, 'spinRate': 0}},
    ]}


class ConcessionSemanticsTests(unittest.TestCase):
    def test_preceding_wedge_and_conceded_fifth_stroke_are_distinct(self):
        h = first_hole(); s = h['shots'][-1]
        self.assertTrue(is_physical_shot(h, s))
        self.assertEqual(missing_gimme(h)['number'], 5)
        result = shot_geometry(h, s)
        self.assertAlmostEqual(result['values']['derived.distanceToPinAfter'], 1.611930711)
        self.assertNotIn('derived.regulationProximity', result['values'])  # par 5 slot is stroke 3
        h['par'] = 6
        self.assertFalse(shot_geometry(h, s)['regulation_approach'])
        h['par'] = 4; h['grossScore'] = 3; s['shotNumber'] = 2
        h['shots'] = [h['shots'][0], s]
        self.assertTrue(shot_geometry(h, s)['regulation_approach'])

    def test_standalone_gimme_is_not_a_swing_and_is_not_added_twice(self):
        h = first_hole()
        h['shots'][-1]['shotResult'] = 'NormalShot'
        h['shots'].append({'id': 'conceded', 'shotNumber': 5, 'shotResult': 'Gimme',
                           'club': 'Putter', 'finalLie': 'HoleCup', 'measurement': {'ballSpeed': 999}})
        self.assertIsNone(missing_gimme(h))
        self.assertFalse(is_physical_shot(h, h['shots'][-1]))

    def test_measurements_alone_never_turn_an_assigned_event_into_a_swing(self):
        for changes in [{'grossScore': None}, {'grossScore': True}, {'grossScore': 4},
                        {'isPlayed': False}, {'isEdited': True}, {'gimmeWasGiven': False}]:
            h = first_hole();h.update(changes)
            self.assertFalse(is_physical_shot(h, h['shots'][-1]))
        for changes in [{'shotResult': 'AutoPutt'}, {'shotResult': 'Drop'}, {'shotResult': 'FutureEvent'},
                        {'total': None}, {'total': False}, {'total': float('nan')}, {'total': 0}]:
            h = first_hole();h['shots'][-1].update(changes)
            self.assertFalse(is_physical_shot(h, h['shots'][-1]))
        h = first_hole();h['shots'][-1]['shotNumber'] = True
        self.assertFalse(is_physical_shot(h, h['shots'][-1]))
        self.assertIsNone(missing_gimme(h)['number'])


class ConcessionRouteTests(unittest.TestCase):
    setUp = fixture.TrackManIntegrationTests.setUp
    tearDown = fixture.TrackManIntegrationTests.tearDown
    seed_card = fixture.TrackManIntegrationTests.seed_card

    def test_repeated_terminal_reference_preserves_physical_sample_after_deduplication(self):
        for identity in ['terminal', 0]:
            h = first_hole();h['shots'][-1]['id'] = identity
            h['shots'].append(copy.deepcopy(h['shots'][-1]))
            self.seed_card(**scorecard(id='terminal-' + str(identity), holes=[h], grossScore=5))
        data = self.client.get('/me/trackman/swing/data').json
        self.assertEqual(data['totals']['physical_shots'], 8)
        self.assertEqual(data['totals']['duplicate_events_omitted'], 2)
        self.assertTrue(all(e['eligible'] for e in data['events'] if e['number'] == 4))

    def test_score_row_distances_owner_scope_and_immutable_archive(self):
        h = first_hole()
        self.seed_card(**scorecard(holes=[h], grossScore=5))
        from services.trackman_models import TrackManArchive, TrackManRound
        from services.trackman_swing import round_shot_view
        with self.app.app_context():
            rid = TrackManRound.query.filter_by(user_id=self.owner).one().id
            archive = TrackManArchive.query.filter_by(user_id=self.owner, category='scorecards').one()
            before = archive.payload
            view = round_shot_view(self.owner, rid)
            self.assertEqual((view['score'], view['gimmes'], view['to_par']), (5, 1, 0))
            rows = view['groups'][0]['rows']
            self.assertEqual([r['number'] for r in rows], [1, 2, 3, 4, 5])
            self.assertTrue(rows[3]['eligible'])
            self.assertAlmostEqual(rows[3]['distance_after'], 1.611930711)
            self.assertEqual(rows[4]['distance_after'], 0)
            self.assertIsNone(rows[4]['display_total'])
            self.assertIsNone(rows[4]['key'])
            self.assertEqual(round_shot_view(self.other, rid)['groups'], [])
        page = self.client.get(f'/me/trackman/round/{rid}/shots')
        self.assertEqual(page.status_code, 200)
        self.assertIn('5 slag', page.text)
        self.assertIn('1,61', page.text)
        self.assertIn('Gimmie · +1 slag', page.text)
        self.assertIn('Til flagget etter', page.text)
        self.assertIn('trackman-round-shots.css?v=', page.text)
        dataset = self.client.get(f'/me/trackman/swing/data?round_id={rid}').json
        self.assertEqual(dataset['totals']['physical_shots'], 4)
        self.assertEqual(len(dataset['events']), 4)  # synthetic concession never enters swing samples
        wedge = dataset['events'][-1]
        detail = self.client.get(f"/me/trackman/swing/shot/{rid}/{wedge['key']}").json
        self.assertTrue(detail['geometry']['physical'])
        self.assertEqual(detail['raw']['shotResult'], 'Gimme')  # original kept
        with self.app.app_context():
            self.assertEqual(TrackManArchive.query.filter_by(user_id=self.owner, category='scorecards').one().payload, before)

    def test_explicit_gimme_playoffs_unknown_par_and_missing_coordinates(self):
        h = first_hole();h['shots'][-1]['shotResult'] = 'NormalShot'
        h['shots'].append({'shotNumber': 5, 'shotResult': 'Gimme', 'club': 'Putter', 'finalLie': 'HoleCup'})
        playoff = first_hole();playoff['par'] = None
        playoff['shots'][-1].pop('finalPosition')
        self.seed_card(**scorecard(holes=[h], grossScore=5, playOffHoles=[playoff]))
        from services.trackman_models import TrackManRound
        from services.trackman_swing import round_shot_view
        with self.app.app_context():
            rid = TrackManRound.query.filter_by(user_id=self.owner).one().id
            view = round_shot_view(self.owner, rid)
            self.assertEqual(len(view['groups'][0]['rows']), 5)
            self.assertFalse(any(r['synthetic'] for r in view['groups'][0]['rows']))
            self.assertTrue(view['groups'][0]['rows'][-1]['conceded'])
            self.assertEqual(view['groups'][0]['rows'][-1]['distance_after'], 0)
            self.assertEqual(view['score'], 5)  # no playoff score added to main round
            self.assertEqual(view['groups'][1]['phase'], 'playoff')
            self.assertIsNone(view['groups'][1]['to_par'])
            self.assertIsNone(view['groups'][1]['rows'][3]['distance_after'])
