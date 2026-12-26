import unittest
from copy import deepcopy
from datetime import datetime, timezone

from engine.discogs_release_refresh import apply, evidence, validate
from engine.runtime_bundle import validate_wikidata_cache
from preview.build_preview import public_metadata


class DiscogsReleaseTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 26, tzinfo=timezone.utc)
        self.mbid = '11111111-1111-4111-8111-111111111111'
        self.row = {'id':'22222222-2222-4222-8222-222222222222', 'artist':'Alpha', 'artist_ids':[self.mbid], 'candidate_dates':['2027-01-01'], 'evidence':[], 'genre_classifications':[], 'artwork':[]}
        self.cache = {'schema_version':1, 'artists':{}}
        self.index = {'schema_version':1, 'dataset_date':'20261201', 'dataset_sha256':'4'*64, 'candidates':{}}
        self.snapshot = {'date':'20261201', 'sha256':'5'*64, 'mb':'20261215-002756'}
        self.record = {'id':10, 'artist_id':9, 'title':'Old', 'year':'2020', 'genres':['Rock'], 'styles':['Punk']}
    def update(self, cache=None, record=None):
        return apply(cache or self.cache, self.index, {self.mbid:'Alpha'}, {self.mbid:('Alpha',9)}, {self.mbid:[record or self.record]}, self.snapshot, self.now)[0]
    def test_verified_evidence_is_persistent_and_inherited(self):
        cache=self.update(); validate_wikidata_cache(cache)
        self.assertEqual(evidence(self.row,cache)['genres'],['punk'])
        self.assertEqual(public_metadata(self.row,None,cache)['genres'],['punk'])
        self.assertEqual(evidence(dict(self.row,candidate_dates=['2029-01-01']),cache)['genres'],['punk'])
        self.assertEqual(evidence(self.row,cache)['source']['licence'],'CC0-1.0')
    def test_identity_conflicts_and_name_only_fail_closed(self):
        cache=self.update()
        self.assertIsNone(evidence(dict(self.row,artist='Other'),cache))
        self.assertIsNone(evidence(dict(self.row,artist_ids=[]),cache))
        cache['discogs_core'][self.mbid]['discogs_artist_id']=99
        self.assertIsNone(evidence(self.row,cache))
        cache, report=apply(self.cache,self.index,{self.mbid:'Alpha'}, {},{self.mbid:[self.record]},self.snapshot,self.now)
        self.assertEqual(report['no_identity'],1);self.assertIsNone(evidence(self.row,cache))
    def test_prior_genres_survive_changed_release_data_at_every_year(self):
        cache=self.update(); earlier=deepcopy(cache['discogs_release_genres'][self.mbid])
        replacement=dict(self.record,id=11,year='2024')
        updated=self.update(cache,replacement)
        self.assertEqual(updated['discogs_release_genres'][self.mbid],earlier)
        self.assertEqual(evidence(dict(self.row,candidate_dates=['2022-01-01']),updated)['genres'],['punk'])
    def test_manual_lock_and_invalid_payload(self):
        cache=self.update(); locked=dict(self.row,evidence=[{'provider':'Electric Eye Editorial','evidence_type':'manual_editorial','manual_protected_fields':['genres']}])
        self.assertEqual(public_metadata(locked,None,cache)['genres'],[])
        cache['discogs_release_genres'][self.mbid]['records'][0]['artist_id']=99
        with self.assertRaises(ValueError):validate(cache['discogs_release_genres'])

if __name__ == '__main__': unittest.main()
