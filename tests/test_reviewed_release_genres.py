import unittest
from copy import deepcopy
from engine.reviewed_artist_genres import validate
from engine.reviewed_release_genres import evidence
from preview.build_preview import public_metadata

class ReviewedReleaseGenres(unittest.TestCase):
    def setUp(self):
        self.id='11111111-1111-4111-8111-111111111111'
        self.row={'id':self.id,'artist':'Alpha','title':'New Album','candidate_dates':['2027-01-01'],'artist_ids':[],'genre_classifications':[],'evidence':[],'artwork':[]}
        self.item={'artist':'Alpha','title':'New Album','date':'2027-01-01','labels':['punk rock'],'scope':'album','confidence':'confirmed','source_url':'https://artist.example/album/new','source_type':'official_artist','rights_basis':'owner-reviewed public factual genre labels','identity_evidence':'Exact album title and release date verified','genre_evidence':'Artist identifies genre as punk rock','reviewed_at':'2027-01-01'}
        self.cache={'schema_version':1,'artists':{},'releases':{self.id:self.item}}
    def test_exact_review_and_provenance(self):
        validate(self.cache)
        p=public_metadata(self.row,owned_genres=self.cache)
        self.assertEqual(p['genres'],['punk'])
        self.assertEqual(p['genre_scope'],'album')
        self.assertEqual(p['genre_sources'][0]['source_url'],self.item['source_url'])
        self.assertEqual(p['genre_status'],'confirmed')
        for key,value in [('artist','Other'),('title','Other'),('candidate_dates',['2027-01-02']),('id','22222222-2222-4222-8222-222222222222')]:
            self.assertIsNone(evidence(dict(self.row,**{key:value}),self.cache))
    def test_artist_fallback_and_protected_manual(self):
        self.item.update(scope='artist',confidence='strongly_supported')
        self.assertEqual(public_metadata(self.row,owned_genres=self.cache)['genre_scope'],'artist')
        self.row['evidence']=[{'provider':'Electric Eye Editorial','evidence_type':'manual_editorial','manual_protected_fields':['genres']}]
        self.assertEqual(public_metadata(self.row,owned_genres=self.cache)['genres'],[])
    def test_reviewed_album_does_not_override_manual_or_existing_exact_evidence(self):
        self.row['evidence']=[{'provider':'Electric Eye Editorial','evidence_type':'manual_editorial','source_url':'https://artist.example/manual','manual_protected_fields':['genres']}]
        self.row['genre_classifications']=[{'scope':'album','status':'confirmed','label':'jazz','source_url':'https://artist.example/manual'}]
        p=public_metadata(self.row,owned_genres=self.cache)
        self.assertEqual(p['genres'],['jazz'])
        self.assertFalse(any(x.get('provider')=='Electric Eye editorial genre review' for x in p['genre_sources']))

    def test_unknown_and_unsafe_rejected(self):
        for key,val in [('labels',['unmapped']),('rights_basis','unsupported'),('source_url','http://artist.example'),('confidence','strongly_supported'),('source_type','unknown')]:
            c=deepcopy(self.cache);c['releases'][self.id][key]=val
            with self.assertRaises(ValueError):validate(c)

    def test_reviewed_exact_style_synonyms_only(self):
        from engine.genres import STYLE_MAP, normalize
        examples = {'sweet soul': ['soul'], 'psychedelic sweet soul': ['soul'],
                    'noise-pop': ['alternative', 'pop'], 'alt-pop': ['pop'],
                    'rave-rock': ['electronic', 'rock'], 'rock ’n’ roll': ['rock']}
        for style, expected in examples.items():
            self.item['labels'] = [style]
            validate(self.cache)
            self.assertEqual(evidence(self.row, self.cache)['genres'], expected)
            self.assertNotIn(normalize(style), STYLE_MAP)
        for invalid in ('noise-pop influenced', 'rave-rock adjacent', 'almost sweet soul', 'world', 'classical'):
            self.item['labels'] = [invalid]
            with self.assertRaises(ValueError): validate(self.cache)
