import gzip
import tempfile
import unittest
from pathlib import Path
from engine.discogs_genre import corroborate, consensus, stream_masters

class DiscogsGenreTests(unittest.TestCase):
    def test_selective_stream_rejects_collaborations(self):
        xml = b'''<masters><master id="4"><artists><artist><id>9</id><name>Alpha</name></artist></artists><title>One</title><year>2021</year><genres><genre>Rock</genre></genres><styles><style>Punk</style></styles></master><master id="5"><artists><artist><id>9</id><name>Alpha</name></artist><artist><id>8</id><name>Beta</name></artist></artists><title>Duet</title><year>2020</year></master><master id="6"><artists><artist><id>2</id><name>Other</name></artist></artists><title>No</title><year>2020</year></master></masters>'''
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'masters.gz'
            with gzip.open(path, 'wb') as f: f.write(xml)
            result = stream_masters(path, ['ALPHA'])
        self.assertEqual(len(result['alpha']), 1)
        self.assertEqual(result['alpha'][0]['styles'], ['Punk'])

    def test_identity_requires_two_distinct_titles_and_single_id(self):
        rows = [{'artist_id': 9, 'title': x, 'year': y} for x,y in [('First','2019'),('Second','2020')]]
        apple = [{'wrapperType':'collection','artistId':5,'artistName':'Alpha','collectionName':x,'releaseDate':y+'-01-01'} for x,y in [('First','2019'),('Second','2020')]]
        self.assertEqual(corroborate('Alpha',5,apple,rows),9)
        self.assertIsNone(corroborate('Alpha',5,apple[:1],rows))
        self.assertIsNone(corroborate('Alpha',5,apple,rows + [dict(x, artist_id=10) for x in rows]))
        self.assertIsNone(corroborate('Other',5,apple,rows))
        self.assertIsNone(corroborate('Alpha',True,apple,rows))

    def test_single_distinctive_release_requires_unique_artist_and_explicit_opt_in(self):
        rows=[{'artist_id':9,'title':'Cerebral Purgatory','year':'2024'}]
        apple=[{'wrapperType':'collection','artistId':5,'artistName':'Alpha','collectionName':'Cerebral Purgatory','releaseDate':'2024-01-01'}]
        self.assertIsNone(corroborate('Alpha',5,apple,rows))
        self.assertEqual(corroborate('Alpha',5,apple,rows,allow_single=True),9)
        self.assertIsNone(corroborate('Alpha',5,apple,rows+[dict(rows[0],artist_id=10,title='Other')],allow_single=True))
        self.assertIsNone(corroborate('Alpha',5,[dict(apple[0],collectionName='Greatest Hits')],[dict(rows[0],title='Greatest Hits')],allow_single=True))
        self.assertIsNone(corroborate('Alpha',5,[dict(apple[0],collectionName='Chak Chak Chak')],[dict(rows[0],title='Chak Chak Chak')],allow_single=True))

    def test_consensus_uses_distinct_historical_releases_and_specific_styles(self):
        def m(title,styles,genres=['Rock'],year='2020'):
            return {'title':title,'year':year,'artist_id':9,'styles':styles,'genres':genres}
        self.assertEqual(consensus([m('One',['Punk']),m('Two',['Punk'])],9),['punk'])
        self.assertEqual(consensus([m('One',['Punk']),m('One',['Punk'])],9),['punk'])
        self.assertEqual(consensus([m('One',['Punk']),m('One',['Metal']),m('Two',['Punk'])],9),[])
        self.assertEqual(consensus([m('One',['Punk']),m('Two',['Punk'],year='2027')],9,before_year=2027),['punk'])
        self.assertEqual(consensus([m('One',['Punk']),m('Two',['Metal'])],9),['rock'])
        self.assertEqual(consensus([m('One',['Punk'])],9),['punk'])
        self.assertEqual(consensus([m('One',['Jazz'])],9),[])

    def test_varied_discography_retains_supported_broad_genres(self):
        def m(title, genre):
            return {'title':title,'year':'2020','artist_id':9,'styles':[],'genres':[genre]}
        self.assertEqual(consensus([m('One','Rock'),m('Two','Jazz'),m('Three','Pop')],9),['jazz','pop','rock'])
        self.assertEqual(consensus([m('One','Rock'),m('Two','Rock'),m('Three','Rock'),m('Four','Rock'),m('Five','Jazz')],9),['rock'])

if __name__ == '__main__': unittest.main()

class DiscogsPublicationTests(unittest.TestCase):
    def setUp(self):
        self.ident = '11111111-1111-4111-8111-111111111111'
        self.masters = [{'id':n,'artist_id':9,'title':title,'year':year,'genres':['Rock'],'styles':['Punk']} for n,title,year in [(1,'One','2020'),(2,'Two','2021')]]
        self.entry = {'identity_name':'Alpha','apple_artist_id':5,'discogs_artist_id':9,'checked_at':'2026-12-23T12:00:00+00:00','matches':[{'title':'One','year':'2020'},{'title':'Two','year':'2021'}],'masters':self.masters}
        self.cache = {'schema_version':1,'artists':{},'discogs':{'schema_version':1,'dataset_date':'20261201','dataset_sha256':'4'*64,'artists':{self.ident:self.entry}}}
        self.apple = {'artists':{self.ident:{'artist_id':5}}}
        self.row = {'artist':'Alpha','artist_ids':[self.ident],'candidate_dates':['2027-01-01']}

    def test_identity_conflicts_fail_closed(self):
        from copy import deepcopy
        from engine.discogs_genre import artist_evidence, validate_cache
        validate_cache(self.cache['discogs'])
        self.assertEqual(artist_evidence(self.row,self.cache,self.apple),['punk'])
        self.assertEqual(artist_evidence(dict(self.row,artist='Different'),self.cache,self.apple),[])
        self.assertEqual(artist_evidence(self.row,self.cache,{'artists':{self.ident:{'artist_id':6}}}),[])
        self.assertEqual(artist_evidence(dict(self.row,artist_ids=[self.ident,'different']),self.cache,self.apple),[])
        other=deepcopy(self.cache)
        other['discogs']['artists']['22222222-2222-4222-8222-222222222222']=deepcopy(self.entry)
        self.assertEqual(artist_evidence(self.row,other,self.apple),[])
        self.assertEqual(artist_evidence(dict(self.row,candidate_dates=['2021-01-01']),self.cache,self.apple),[])

    def test_cache_requires_two_distinct_corroborating_titles(self):
        from copy import deepcopy
        from engine.discogs_genre import validate_cache
        bad=deepcopy(self.cache['discogs']);bad['artists'][self.ident]['matches']=bad['artists'][self.ident]['matches'][:1]
        with self.assertRaises(ValueError): validate_cache(bad)
        bad=deepcopy(self.cache['discogs']);bad['dataset_sha256']='unknown'
        with self.assertRaises(ValueError): validate_cache(bad)

    def test_manual_genre_lock_prevents_discogs(self):
        from preview.build_preview import public_metadata
        row=dict(self.row,evidence=[{'provider':'Electric Eye Editorial','evidence_type':'manual_editorial','manual_protected_fields':['genres']}],genre_classifications=[],artwork=[])
        result=public_metadata(row,self.apple,self.cache)
        self.assertEqual(result['genres'],[])
        self.assertEqual(result['genre_sources'],[])

    def test_existing_album_and_artist_classifications_take_precedence(self):
        from preview.build_preview import public_metadata
        row=dict(self.row,evidence=[{'provider':'Electric Eye Editorial','evidence_type':'manual_editorial','source_url':'https://example.com/review'}],genre_classifications=[{'scope':'album','status':'confirmed','source_url':'https://example.com/review','label':'jazz'}],artwork=[])
        result=public_metadata(row,self.apple,self.cache)
        self.assertEqual(result['genres'],['jazz'])
        self.assertEqual(result['genre_scope'],'album')
        self.assertEqual(result['genre_sources'],[])

    def test_artist_sources_combine_without_losing_precise_genre(self):
        from copy import deepcopy
        from preview.build_preview import public_metadata
        cache=deepcopy(self.cache)
        cache['artists'][self.ident]={'status':'matched','entity':'https://www.wikidata.org/entity/Q123','labels':['rock']}
        row=dict(self.row,evidence=[],genre_classifications=[],artwork=[])
        result=public_metadata(row,self.apple,cache)
        self.assertEqual(result['genres'],['punk','rock'])
        self.assertEqual(result['genre_scope'],'artist')
        self.assertEqual(result['genre_sources'][0]['provider'],'Discogs data dump')

    def test_exact_album_evidence_precedes_artist_and_rejects_ambiguity(self):
        from copy import deepcopy
        from engine.discogs_genre import album_evidence
        from preview.build_preview import public_metadata
        cache=deepcopy(self.cache)
        album={'id':3,'artist_id':9,'title':'Upcoming','year':'2027','genres':['Jazz'],'styles':['Jazz']}
        cache['discogs']['artists'][self.ident]['masters'].append(album)
        row=dict(self.row,title='Upcoming',evidence=[],genre_classifications=[],artwork=[])
        self.assertEqual(album_evidence(row,cache,self.apple),{'genres':['jazz'],'master_id':3})
        result=public_metadata(row,self.apple,cache)
        self.assertEqual(result['genres'],['jazz']);self.assertEqual(result['genre_scope'],'album')
        self.assertEqual(result['genre_sources'][0]['master_url'],'https://www.discogs.com/master/3')
        cache['discogs']['artists'][self.ident]['masters'].append(dict(album,id=4))
        self.assertIsNone(album_evidence(row,cache,self.apple))
        self.assertIsNone(album_evidence(dict(row,title='Other'),self.cache,self.apple))
