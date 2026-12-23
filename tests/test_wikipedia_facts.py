import unittest
from datetime import datetime, timedelta, timezone
from copy import deepcopy
from engine.wikipedia_genre import factual_infobox_genres, factual_lead_genres, refresh_facts, factual_artist_evidence
from engine.runtime_bundle import validate_wikidata_cache
from preview.build_preview import public_metadata

ID = '11111111-1111-4111-8111-111111111111'
ENTITY = 'https://www.wikidata.org/entity/Q123'
NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
ROW = {'id': 'r', 'artist': 'Example Artist', 'artist_ids': [ID], 'candidate_dates': ['2027-01-01']}
CACHE = {'schema_version': 1, 'artists': {ID: {'status': 'matched', 'entity': ENTITY, 'labels': [], 'checked_at': NOW.isoformat()}}}

def fetch(url):
    if 'wikidata.org' in url:
        return {'entities': {'Q123': {'labels': {'en': {'value': 'Example Artist'}}, 'sitelinks': {'enwiki': {'title': 'Example Artist'}, 'frwiki': {'title': 'Example Artist'}}}}}
    if 'en.wikipedia.org' in url: text = '{{Infobox musical artist|genre=rock, [[folk]]}}'
    elif 'fr.wikipedia.org' in url: text = '{{Infobox Musique (artiste)|genre=rock alternatif}}'
    else: raise AssertionError('unexpected host')
    return {'query': {'pages': [{'title': 'Example Artist', 'revisions': [{'revid': 123, 'slots': {'main': {'content': text}}}]}]}}

class WikipediaFactsTest(unittest.TestCase):
    def test_multilingual_plain_linked_and_malformed(self):
        self.assertEqual(factual_infobox_genres('{{Infobox musical artist|genre=rock, [[folk]]}}', 'en'), ['folk', 'rock'])
        self.assertEqual(factual_infobox_genres('{{Infobox Musique (artiste)|genre=rock alternatif}}', 'fr'), ['alternative rock'])
        self.assertEqual(factual_infobox_genres('{{Infobox Band|genre=rock}}', 'de'), ['rock'])
        self.assertEqual(factual_infobox_genres('{{Ficha de artista musical|género=rock alternativo}}', 'es'), ['alternative rock'])
        self.assertEqual(factual_infobox_genres('{{Infobox Musician|ジャンル=ロック}}', 'ja'), ['rock'])
        self.assertEqual(factual_infobox_genres('{{Infobox musical artist|genre={{citation|[[rock]]}}}}', 'en'), [])
        self.assertEqual(factual_infobox_genres('{{Infobox musical artist|genre=rock', 'en'), [])
        self.assertEqual(factual_infobox_genres('Influenced by jazz.', 'en'), [])
        self.assertEqual(factual_lead_genres("'''Example Artist''' is an American rock band.", 'Example Artist', 'en'), ['rock'])
        self.assertEqual(factual_lead_genres("'''Example Artist''' is a band influenced by rock.", 'Example Artist', 'en'), [])
        self.assertEqual(factual_lead_genres("'''Other Artist''' is a rock band.", 'Example Artist', 'en'), [])
        self.assertEqual(factual_lead_genres("<!-- '''Example Artist''' is a rock band. -->", 'Example Artist', 'en'), [])
        self.assertEqual(factual_lead_genres("{{quote|\n'''Example Artist''' is a rock band.}}", 'Example Artist', 'en'), [])
        self.assertEqual(factual_infobox_genres('{{Infobox musical artist|genre=rock|genre=jazz}}', 'en'), [])

    def test_identity_matching_publication_and_retry(self):
        updated, report = refresh_facts([ROW], CACHE, now=NOW, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report['resolved'], 1)
        self.assertEqual(report['languages'], {'en': 1, 'fr': 1})
        validate_wikidata_cache(updated)
        evidence = factual_artist_evidence(ROW, updated)
        self.assertEqual({x['label'] for x in evidence}, {'rock', 'folk', 'alternative rock'})
        self.assertTrue(all(x['revision_id'] == 123 for x in evidence))
        result = public_metadata(ROW, wikidata_cache=updated)
        self.assertIn('rock', result['genres'])
        self.assertEqual(result['genre_scope'], 'artist')
        self.assertTrue(result['genre_attribution'])
        again, report = refresh_facts([ROW], updated, now=NOW + timedelta(days=1), fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(report['selected'], 0)
        self.assertEqual(again, updated)
        conflict = dict(ROW, artist='Different Artist')
        self.assertEqual(factual_artist_evidence(conflict, updated), [])
        duplicate = deepcopy(updated); duplicate['artists']['22222222-2222-4222-8222-222222222222'] = dict(duplicate['artists'][ID])
        self.assertEqual(factual_artist_evidence(ROW, duplicate), [])

    def test_failure_retains_positive_and_editorial_lock(self):
        updated, _ = refresh_facts([ROW], CACHE, now=NOW, fetch=fetch, pause=lambda _: None)
        later, report = refresh_facts([ROW], updated, now=NOW + timedelta(days=31), fetch=lambda _: (_ for _ in ()).throw(OSError('offline')))
        self.assertEqual(report['failure'], 'OSError')
        self.assertEqual(updated['wikipedia_facts'], later['wikipedia_facts'])
        _, retry = refresh_facts([ROW], later, now=NOW + timedelta(days=31, minutes=30), fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(retry['selected'], 0)
        row = dict(ROW, evidence=[{'provider': 'Electric Eye Editorial', 'evidence_type': 'manual_editorial', 'manual_protected_fields': ['genres']}])
        self.assertEqual(public_metadata(row, wikidata_cache=updated)['genres'], [])
