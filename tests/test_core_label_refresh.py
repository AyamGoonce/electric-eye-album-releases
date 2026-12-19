import unittest
from urllib.error import HTTPError
from datetime import datetime, timezone
from copy import deepcopy
from engine.core_label_refresh import refresh, validate, key_for

NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)
ROW = {'id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'release_group_id': 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', 'candidate_dates': ['2027-01-29'], 'edition': 'original', 'status': 'candidate', 'evidence': []}
CACHE = {'schema_version': 1, 'release_groups': {}, 'records': {}, 'wikidata': {}}
RELEASE = {'id': 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', 'date': '2027-01-29', 'status': 'Official', 'country': 'FR', 'label-info': [{'label': {'name': 'Example', 'type': 'Original Production'}, 'catalog-number': 'A-1'}], 'tags': ['restricted']}

class CoreLabelRefreshTest(unittest.TestCase):
    def test_exact_record_date_and_retry(self):
        cache, report = refresh({'releases': [ROW]}, CACHE, now=NOW, fetch=lambda _: {'release-count': 1, 'releases': [RELEASE]}, pause=lambda _: None)
        self.assertEqual(report['matched'], 1)
        self.assertEqual(cache['records'][key_for(ROW)]['labels'][0]['name'], 'Example')
        self.assertNotIn('restricted', str(cache))
        again, report = refresh({'releases': [ROW]}, cache, now=NOW, fetch=lambda _: self.fail('unexpected request'))
        self.assertEqual(again, cache)
        self.assertEqual(report['due'], 0)
        changed = dict(ROW, candidate_dates=['2027-02-05'])
        self.assertNotIn(key_for(changed), cache['records'])

    def test_truncated_response_and_manual_lock(self):
        cache, report = refresh({'releases': [ROW]}, CACHE, now=NOW, fetch=lambda _: {'release-count': 2, 'releases': [RELEASE]})
        self.assertEqual(cache['records'], {})
        self.assertEqual(report['stopped'], 'ValueError')
        locked = dict(ROW, evidence=[{'provider': 'Electric Eye Editorial', 'manual_protected_fields': ['labels']}])
        _, report = refresh({'releases': [locked]}, CACHE, now=NOW, fetch=lambda _: self.fail('locked'))
        self.assertEqual(report['due'], 0)

    def test_provider_http_failure_is_reported_without_caching_a_negative(self):
        def unavailable(_):
            raise HTTPError('https://musicbrainz.org/', 503, 'unavailable', {}, None)
        cache, report = refresh({'releases': [ROW]}, CACHE, now=NOW, fetch=unavailable)
        self.assertEqual(report['stopped'], 'HTTP 503')
        self.assertFalse(cache['records'])
        self.assertFalse(cache['maintenance'])

    def test_uncleared_content_rejected(self):
        cache, _ = refresh({'releases': [ROW]}, CACHE, now=NOW, fetch=lambda _: {'release-count': 1, 'releases': [RELEASE]})
        bad = deepcopy(cache)
        bad['records'][key_for(ROW)]['labels'][0]['provenance'][0]['provider'] = 'Uncleared'
        with self.assertRaises(ValueError):
            validate(bad)
