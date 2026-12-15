import unittest
from engine.reviewed_artist_genres import validate, styles
from preview.build_preview import public_metadata

class ReviewedArtistGenreTests(unittest.TestCase):
    def setUp(self):
        self.identifier='d5765860-abca-4246-9e2b-fc2e55aeed81'
        self.value={'schema_version':1,'artists':{self.identifier:{'name':'Ayron Jones','labels':['alternative rock','blues'],'source_url':'https://www.electriceyerock.com/2021/11/example.html','reviewed_at':'2026-12-14','identity_evidence':'Reviewed artist identity','scope':'artist','confidence':'strongly_supported'}}}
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
    def test_reviewed_member_corroboration_retains_index_precedence(self):
        import json
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]
        eye=json.loads((root/'data/electric_eye_cache.json').read_text())
        reviewed=validate(json.loads((root/'data/owned_artist_genres.json').read_text()))
        release={'artist':'WARGASM','artist_ids':['7a3fc4e1-bec5-49f4-888a-0c32fee5071f']}
        result=public_metadata(release,electric_eye_cache=eye,owned_genres=reviewed)
        self.assertIn('archive.electriceyerock.com/artist/',result['artist_url'])
        self.assertTrue({'metal','punk','hip_hop'} <= set(result['genres']))
        self.assertEqual(public_metadata(dict(release,artist_ids=['12345678-9abc-def0-1234-56789abcdef0']),electric_eye_cache=eye,owned_genres=reviewed)['genres'],[])
