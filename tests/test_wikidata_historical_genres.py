import unittest
from copy import deepcopy
from datetime import datetime, timezone
from engine.wikidata_historical_genres import refresh
from engine.wikidata_evidence import artist_styles
from engine.genres import STYLE_MAP, normalize

ID = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
ENTITY = 'https://www.wikidata.org/entity/Q123'
NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)
CACHE = {'schema_version': 1, 'artists': {ID: {'status': 'matched', 'entity': ENTITY, 'labels': [], 'checked_at': NOW.isoformat()}}}
RELEASES = [{'artist': 'Example Artist', 'artist_ids': [ID], 'candidate_dates': ['2027-01-29']}]

def row(album, genre, artist=ENTITY):
    return {'artist': {'value': artist}, 'artistLabel': {'value': 'Example Artist'}, 'album': {'value': 'https://www.wikidata.org/entity/' + album}, 'genreLabel': {'value': genre}}

def payload(rows):
    return {'results': {'bindings': rows}}

class HistoricalGenreTests(unittest.TestCase):
    def test_two_distinct_solo_albums_and_cache_reuse(self):
        data = payload([row('Q1', 'art pop'), row('Q1', 'art pop'), row('Q2', 'art pop')])
        updated, report = refresh(RELEASES, CACHE, now=NOW, fetch=lambda _: data)
        self.assertEqual(report['artists_with_supported_genres'], 1)
        evidence = artist_styles([ID], updated, 'Example Artist')
        self.assertEqual(evidence[0]['label'], 'art pop')
        self.assertEqual(evidence[0]['scope'], 'artist')
        self.assertEqual(STYLE_MAP[normalize(evidence[0]['label'])], {'pop'})
        again, report = refresh(RELEASES, updated, now=NOW, fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(again, updated)
        self.assertEqual(report['requested_artists'], 0)

    def test_one_album_is_artist_evidence_but_colliding_identity_is_rejected(self):
        updated, _ = refresh(RELEASES, CACHE, now=NOW, fetch=lambda _: payload([row('Q1', 'art pop')]))
        self.assertEqual([x['label'] for x in artist_styles([ID], updated, 'Example Artist')], ['pop'])
        collision = deepcopy(updated)
        collision['artists']['bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'] = deepcopy(CACHE['artists'][ID])
        self.assertEqual(artist_styles([ID], collision, 'Example Artist'), [])

    def test_different_album_styles_support_shared_umbrella(self):
        updated, _ = refresh(RELEASES, CACHE, now=NOW, fetch=lambda _: payload([row('Q1', 'art pop'), row('Q2', 'indie pop')]))
        evidence = artist_styles([ID], updated, 'Example Artist')
        self.assertEqual([x['label'] for x in evidence], ['pop'])
        self.assertTrue(all(x['scope'] == 'artist' for x in evidence))

    def test_failure_does_not_replace_old_evidence(self):
        def fail(_): raise OSError('unavailable')
        updated, report = refresh(RELEASES, CACHE, now=NOW, fetch=fail)
        self.assertEqual(updated, CACHE)
        self.assertEqual(report['failure'], 'OSError')
        updated, report = refresh(RELEASES, CACHE, now=NOW, fetch=lambda _: payload([row('Q1', 'art pop')] * 500))
        self.assertEqual(updated, CACHE)
        self.assertEqual(report['failure'], 'ValueError')

    def test_wikidata_name_collision_is_not_accepted(self):
        rows = [row('Q1', 'art pop'), row('Q2', 'art pop')]
        for item in rows:
            item['artistLabel']['value'] = 'Examples Artist'
        updated, report = refresh(RELEASES, CACHE, now=NOW, fetch=lambda _: payload(rows))
        self.assertEqual(report['artists_with_supported_genres'], 0)
        self.assertEqual(artist_styles([ID], updated, 'Example Artist'), [])
        for item in rows:
            item['artistLabel']['value'] = 'Points North'
        release = [{'artist': 'Point North', 'artist_ids': [ID], 'candidate_dates': ['2027-01-29']}]
        updated, _ = refresh(release, CACHE, now=NOW, fetch=lambda _: payload(rows))
        self.assertEqual(artist_styles([ID], updated, 'Point North'), [])
        updated['artists'][ID]['labels'] = ['art pop']
        self.assertEqual(artist_styles([ID], updated, 'Point North'), [])

    def test_legacy_history_is_not_used_without_name_confirmation(self):
        updated, _ = refresh(RELEASES, CACHE, now=NOW, fetch=lambda _: payload([row('Q1', 'art pop'), row('Q2', 'art pop')]))
        del updated['historical'][ID]['identity_name']
        del updated['historical'][ID]['wikidata_name']
        self.assertEqual(artist_styles([ID], updated, 'Example Artist'), [])

    def test_historical_evidence_requires_same_current_identity(self):
        updated, _ = refresh(RELEASES, CACHE, now=NOW, fetch=lambda _: payload([row('Q1', 'art pop'), row('Q2', 'art pop')]))
        updated['artists'][ID]['entity'] = 'https://www.wikidata.org/entity/Q999'
        self.assertEqual(artist_styles([ID], updated, 'Example Artist'), [])
