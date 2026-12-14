import json
import unittest
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import test_trackman as fixture
from test_trackman import scorecard


class Links(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.links = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.append(dict(attrs).get('href', ''))


class CompleteShotTests(unittest.TestCase):
    setUp = fixture.TrackManIntegrationTests.setUp
    tearDown = fixture.TrackManIntegrationTests.tearDown
    seed_card = fixture.TrackManIntegrationTests.seed_card

    def seed_round(self):
        data = scorecard()
        data['holes'] = [{'holeNumber': 17, 'par': 4, 'isPlayed': True,
                          'grossScore': 3, 'shots': [
            {'id': 'drive', 'shotNumber': 1, 'club': 'Driver', 'shotResult': 'NormalShot'},
            {'id': 'approach', 'shotNumber': 2, 'club': '5Wood', 'shotResult': 'NormalShot', 'launchLie': 'Fairway'},
            {'id': 'chip', 'shotNumber': 3, 'club': '52Wedge', 'shotResult': 'HoleOut',
             'launchLie': 'Rough', 'finalLie': 'HoleCup', 'total': 14.004375900996532,
             'measurement': {'ballSpeed': 8, 'spinRate': 0}},
        ]}]
        self.seed_card(**data)
        from services.trackman_models import TrackManRound
        with self.app.app_context():
            return TrackManRound.query.filter_by(user_id=self.owner).one().id

    def shot_links(self, rid):
        response = self.client.get(f'/me/trackman/round/{rid}/shots')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cache_control.private)
        self.assertTrue(response.cache_control.no_store)
        # Both the shot number and its inline preview link to the same detail.
        return response, list(dict.fromkeys(url for url in Links(response.text).links if 'shot=' in url))

    def test_hole17_chip_is_in_complete_list_and_detail_with_clean_link(self):
        rid = self.seed_round()
        response, links = self.shot_links(rid)
        self.assertEqual(len(links), 3)
        self.assertIn('52° wedge', response.text)
        self.assertIn('Holed Out', response.text)
        params = parse_qs(urlsplit(links[2]).query)
        self.assertEqual(params['kind'], ['all'])
        self.assertEqual(params['view'], ['events'])
        self.assertEqual(params['scope'], ['all'])
        self.assertNotIn('approach', params)
        detail = self.client.get(f"/me/trackman/swing/shot/{rid}/{params['shot'][0]}").json
        self.assertEqual(detail['raw']['club'], '52Wedge')
        self.assertEqual(detail['raw']['shotResult'], 'HoleOut')
        self.assertTrue(detail['event']['eligible'])
        self.assertFalse(detail['event']['regulation_approach'])
        self.assertEqual(detail['event']['values']['measurement.spinRate'], 0)
        self.assertTrue(self.client.get(links[2]).status_code == 200)
        dataset = self.client.get(f'/me/trackman/swing/data?round_id={rid}').json
        self.assertEqual([e['number'] for e in dataset['events'] if e['regulation_approach']], [2])

    def test_all_observations_without_metrics_and_repeated_ids_remain_inspectable(self):
        rid = self.seed_round()
        from services.trackman_models import TrackManArchive
        with self.app.app_context():
            archive = TrackManArchive.query.filter_by(user_id=self.owner, category='scorecards').one()
            card = json.loads(archive.payload)
            # More than one analysis page, no measurements, a repeated ID,
            # unplayed/missing-par hole and a playoff observation.
            card['holes'].append({'holeNumber': 18, 'par': None, 'isPlayed': False, 'shots': [
                {'id': 'drive' if n == 0 else f'assigned-{n}', 'shotNumber': n,
                 'shotResult': ['Gimme', 'AutoPutt', 'Drop', 'FutureEvent'][n % 4], 'club': 'Putter',
                 'measurement': {'futureOnlyOnReference': 42} if n == 0 else None}
                for n in range(27)]})
            card['playOffHoles'] = [{'holeNumber': 17, 'shots': [{'shotNumber': 1, 'shotResult': 'NormalShot'}]}]
            archive.payload = json.dumps(card)
            self.db.session.commit()
        page, links = self.shot_links(rid)
        self.assertEqual(len(links), 31)
        self.assertIn('Omspill', page.text)
        keys = [parse_qs(urlsplit(url).query)['shot'][0] for url in links]
        self.assertEqual(len(set(keys)), 31)
        for key in keys:
            detail = self.client.get(f'/me/trackman/swing/shot/{rid}/{key}')
            self.assertEqual(detail.status_code, 200)
        repeated = self.client.get(f'/me/trackman/swing/shot/{rid}/{keys[3]}').json
        self.assertFalse(repeated['event']['eligible'])
        self.assertEqual(repeated['event']['values']['measurement.futureOnlyOnReference'], 42)
        self.assertEqual(repeated['metrics'][0]['key'], 'measurement.futureOnlyOnReference')
        dataset = self.client.get(f'/me/trackman/swing/data?round_id={rid}').json
        self.assertEqual(dataset['totals']['duplicate_events_omitted'], 1)
        self.assertNotIn(keys[3], {event['key'] for event in dataset['events']})

    def test_owner_scope_missing_archive_and_invalid_round(self):
        rid = self.seed_round()
        _, links = self.shot_links(rid)
        key = parse_qs(urlsplit(links[2]).query)['shot'][0]
        with self.client.session_transaction() as session:
            session['user_id'] = self.other
        self.assertEqual(self.client.get(f'/me/trackman/round/{rid}/shots').status_code, 404)
        self.assertEqual(self.client.get(f'/me/trackman/swing/shot/{rid}/{key}').status_code, 404)
        self.assertEqual(self.client.get(links[2]).status_code, 404)
        self.assertEqual(self.client.get('/me/trackman/round/999999999999999999999999/shots').status_code, 404)
        with self.client.session_transaction() as session:
            session['user_id'] = self.owner
        from services.trackman_models import TrackManArchive
        with self.app.app_context():
            TrackManArchive.query.filter_by(user_id=self.owner).delete()
            self.db.session.commit()
        page, links = self.shot_links(rid)
        self.assertEqual(links, [])
        self.assertIn('Ingen slagdata', page.text)


if __name__ == '__main__':
    unittest.main()
