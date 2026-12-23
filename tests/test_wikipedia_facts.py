import unittest
from datetime import datetime, timedelta, timezone
from copy import deepcopy
from engine.wikipedia_genre import factual_infobox_genres, factual_lead_genres, refresh_facts, factual_artist_evidence, refresh_album_facts, factual_album_evidence, refresh_apple_identities, resolved_artist_entity
from engine.runtime_bundle import validate_wikidata_cache
from preview.build_preview import public_metadata

ID = '11111111-1111-4111-8111-111111111111'
ENTITY = 'https://www.wikidata.org/entity/Q123'
NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
ROW = {'id': 'r', 'artist': 'Example Artist', 'artist_ids': [ID], 'candidate_dates': ['2027-01-01']}
CACHE = {'schema_version': 1, 'artists': {ID: {'status': 'matched', 'entity': ENTITY, 'labels': [], 'checked_at': NOW.isoformat()}}}

def payload(rows):
    return {'results': {'bindings': rows}}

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
        self.assertEqual(factual_infobox_genres('{{Infobox album|genre=folk}}', 'en', scope='album'), ['folk'])
        self.assertEqual(factual_infobox_genres('{{Infobox album|genre=folk}}', 'en'), [])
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

    def test_verified_apple_identifier_crosswalk_and_conflicts(self):
        cache = {'schema_version': 1, 'artists': {ID: {'status': 'not_found', 'entity': None, 'labels': [], 'checked_at': NOW.isoformat()}}}
        apple = {'schema_version': 1, 'records': {}, 'artists': {ID: {'artist_id': 123, 'checked_at': NOW.isoformat(), 'method': 'exact_album_date'}}}
        def identity_row(name='Example Artist', q='Q123', mbid=None):
            row = {'apple': {'value': '123'}, 'artist': {'value': 'https://www.wikidata.org/entity/' + q}, 'artistLabel': {'value': name}}
            if mbid: row['mbid'] = {'value': mbid}
            return row
        updated, report = refresh_apple_identities([ROW], cache, apple, now=NOW, fetch=lambda _: payload([identity_row()]))
        self.assertEqual(report['matched'], 1)
        self.assertEqual(resolved_artist_entity(ROW, updated, apple), ENTITY)
        facts, report = refresh_facts([ROW], updated, apple_cache=apple, now=NOW, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report['resolved'], 1)
        self.assertTrue(factual_artist_evidence(ROW, facts, apple))
        self.assertIn('rock', public_metadata(ROW, apple_cache=apple, wikidata_cache=facts)['genres'])
        self.assertEqual(factual_artist_evidence(ROW, facts), [])
        duplicate = deepcopy(apple); duplicate['artists']['22222222-2222-4222-8222-222222222222'] = dict(duplicate['artists'][ID])
        _, blocked = refresh_apple_identities([ROW], cache, duplicate, now=NOW, fetch=lambda _: self.fail('shared Apple ID'))
        self.assertEqual(blocked['selected'], 0)
        self.assertEqual(factual_artist_evidence(ROW, facts, duplicate), [])
        bad_apple = deepcopy(apple); bad_apple['artists'][ID]['artist_id'] = 999
        self.assertEqual(factual_artist_evidence(ROW, facts, bad_apple), [])
        for rows in ([identity_row('Other Artist')], [identity_row(mbid='22222222-2222-4222-8222-222222222222')], [identity_row(), identity_row(q='Q999')]):
            rejected, report = refresh_apple_identities([ROW], cache, apple, now=NOW, fetch=lambda _, rows=rows: payload(rows))
            self.assertEqual(report['matched'], 0)
            self.assertEqual(rejected.get('wikipedia_identity_crosswalks'), {})

    def test_album_identity_album_scope_and_ambiguity(self):
        group = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
        release = dict(ROW, title='Example Album', release_group_id=group, edition='original')
        def album_fetch(url):
            if 'query.wikidata.org' in url:
                return {'results': {'bindings': [{'gid': {'value': group}, 'album': {'value': 'https://www.wikidata.org/entity/Q999'}, 'artist': {'value': ENTITY}, 'artistLabel': {'value': 'Example Artist'}}]}}
            if 'wikidata.org' in url:
                return {'entities': {'Q999': {'labels': {'en': {'value': 'Example Album'}}, 'sitelinks': {'enwiki': {'title': 'Example Album'}}}}}
            return {'query': {'pages': [{'title': 'Example Album', 'revisions': [{'revid': 555, 'slots': {'main': {'content': '{{Infobox album|genre=folk}}'}}}]}]}}
        updated, report = refresh_album_facts([release], CACHE, now=NOW, fetch=album_fetch, pause=lambda _: None)
        self.assertEqual(report['resolved'], 1)
        validate_wikidata_cache(updated)
        evidence = factual_album_evidence(release, updated)
        self.assertEqual([(x['label'], x['scope']) for x in evidence], [('folk', 'album')])
        updated['artists'][ID]['labels'] = ['rock']
        public = public_metadata(release, wikidata_cache=updated)
        self.assertEqual(public['genres'], ['folk'])
        self.assertEqual(public['genre_scope'], 'album')
        self.assertEqual(public['genre_status'], 'confirmed')
        self.assertEqual(public['genre_attribution'][0]['scope'], 'album')
        self.assertEqual(factual_album_evidence(dict(release, title='Different Album'), updated), [])
        self.assertEqual(factual_album_evidence(dict(release, artist='Different Artist'), updated), [])
        bad = deepcopy(updated); bad['wikipedia_album_facts'][group]['wikidata_name'] = 'Different Album'
        self.assertEqual(factual_album_evidence(release, bad), [])
        old = deepcopy(updated); old['artists'][ID]['entity'] = 'https://www.wikidata.org/entity/Q777'
        self.assertEqual(factual_album_evidence(release, old), [])
        locked = dict(release, evidence=[{'provider': 'Electric Eye Editorial', 'evidence_type': 'manual_editorial', 'manual_protected_fields': ['genres']}])
        self.assertEqual(public_metadata(locked, wikidata_cache=updated)['genres'], [])
        _, retry = refresh_album_facts([release], updated, now=NOW + timedelta(days=1), fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(retry['selected'], 0)

    def test_maxlag_sets_retry_and_skips_until_backoff(self):
        calls = []
        def overloaded(url):
            calls.append(url)
            return {'error': {'code': 'maxlag'}}
        updated, report = refresh_facts([ROW], CACHE, now=NOW, fetch=overloaded)
        self.assertIn('maxlag=5', calls[0])
        self.assertEqual(report['provider_error_code'], 'maxlag')
        self.assertEqual(updated['wikipedia_facts_attempts'][ID]['status'], 'provider_error')
        validate_wikidata_cache(updated)
        _, retry = refresh_facts([ROW], updated, now=NOW + timedelta(minutes=30), fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(retry['selected'], 0)

    def test_failure_retains_positive_and_editorial_lock(self):
        updated, _ = refresh_facts([ROW], CACHE, now=NOW, fetch=fetch, pause=lambda _: None)
        later, report = refresh_facts([ROW], updated, now=NOW + timedelta(days=31), fetch=lambda _: (_ for _ in ()).throw(OSError('offline')))
        self.assertEqual(report['failure'], 'OSError')
        self.assertEqual(updated['wikipedia_facts'], later['wikipedia_facts'])
        _, retry = refresh_facts([ROW], later, now=NOW + timedelta(days=31, minutes=30), fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(retry['selected'], 0)
        row = dict(ROW, evidence=[{'provider': 'Electric Eye Editorial', 'evidence_type': 'manual_editorial', 'manual_protected_fields': ['genres']}])
        self.assertEqual(public_metadata(row, wikidata_cache=updated)['genres'], [])
