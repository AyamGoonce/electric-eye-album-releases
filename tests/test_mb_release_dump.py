import json
import unittest
from engine.mb_release_dump import scan

GID = '12345678-1234-4234-8234-123456789abc'
RID = '87654321-4321-4321-8321-cba987654321'
EMPTY = {'schema_version': 1, 'release_groups': {}, 'records': {}, 'wikidata': {}}
EXPORT = {'releases': [{'release_group_id': GID, 'candidate_dates': ['2027-01-29'], 'edition': 'original'}]}

def entity(**kwargs):
    value = {'id': RID, 'release-group': {'id': GID}, 'status': 'Official',
             'date': '2027-01-29', 'country': 'FR',
             'label-info': [{'label': {'name': 'Example', 'type': 'Original Production'},
                             'catalog-number': 'ABC-123'}],
             'genres': [{'name': 'restricted'}], 'tags': [{'name': 'restricted'}]}
    value.update(kwargs)
    return json.dumps(value).encode()

class ReleaseDumpTest(unittest.TestCase):
    def test_exact_join_and_cc0_projection(self):
        cache, report = scan([entity()], EXPORT, EMPTY, retrieved_at='2026-12-19T00:00:00Z')
        label = cache['release_groups'][GID]['labels'][0]
        self.assertEqual((label['name'], label['territory'], label['catalogue_number']), ('Example', 'FR', 'ABC-123'))
        self.assertNotIn('restricted', json.dumps(cache))
        self.assertEqual(report['matched_groups'], 1)
        again, _ = scan([entity()], EXPORT, cache, retrieved_at='2026-12-20T00:00:00Z')
        self.assertEqual(again, cache)

    def test_rejects_wrong_date_status_group_or_distributor(self):
        lines = [entity(date='2028-01-29'), entity(status='Bootleg'),
                 entity(**{'release-group': {'id': RID}}),
                 entity(**{'label-info': [{'label': {'name': 'Distribution Inc', 'type': 'Distributor'}}]})]
        cache, report = scan(lines, EXPORT, EMPTY, retrieved_at='2026-12-19T00:00:00Z')
        self.assertFalse(cache['release_groups'])
        self.assertEqual(report['matched_groups'], 0)

    def test_malformed_stream_cannot_install_partial_results(self):
        with self.assertRaises(ValueError):
            scan([entity(), b'not-json'], EXPORT, EMPTY, retrieved_at='2026-12-19T00:00:00Z')
        self.assertFalse(EMPTY['release_groups'])
