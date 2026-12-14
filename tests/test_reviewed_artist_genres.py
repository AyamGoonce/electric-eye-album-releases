import unittest
from engine.reviewed_artist_genres import validate, styles
from preview.build_preview import public_metadata

class ReviewedArtistGenreTests(unittest.TestCase):
    def setUp(self):
        self.identifier='d5765860-abca-4246-9e2b-fc2e55aeed81'
        self.value={'schema_version':1,'artists':{self.identifier:{'name':'Ayron Jones','labels':['alternative rock','blues'],'source_url':'https://www.electriceyerock.com/2021/11/example.html','reviewed_at':'2026-12-14','identity_evidence':'Reviewed artist identity'}}}
        self.release={'artist':'Ayron Jones','artist_ids':[self.identifier]}
    def test_exact_identity_and_provenance(self):
        validate(self.value)
        self.assertEqual(public_metadata(self.release,owned_genres=self.value)['genres'],['alternative','blues','rock'])
        self.assertEqual(styles(dict(self.release,artist='Another Artist'),self.value),[])
        self.assertEqual(styles(dict(self.release,artist_ids=[self.identifier,'another']),self.value),[])
    def test_editorial_genre_lock_precedes_reviewed_fallback(self):
        row=dict(self.release,evidence=[{'provider':'Electric Eye Editorial','evidence_type':'manual_editorial','manual_protected_fields':['genres']}])
        self.assertEqual(public_metadata(row,owned_genres=self.value)['genres'],[])
    def test_unowned_or_unmapped_evidence_is_rejected(self):
        item=self.value['artists'][self.identifier];item['source_url']='https://example.com/2021/11/example.html'
        with self.assertRaises(ValueError):validate(self.value)
        item['source_url']='https://www.electriceyerock.com/2021/11/example.html';item['labels']=['unknown fabricated style']
        with self.assertRaises(ValueError):validate(self.value)
