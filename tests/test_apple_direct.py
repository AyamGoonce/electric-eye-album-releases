import unittest
from datetime import datetime, timezone
from engine.apple_direct import refresh
from engine.apple_evidence import verified_match, verified_artist


class DirectAppleTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,14,tzinfo=timezone.utc)
        self.release={'id':'one','artist':'Distinctive Example','title':'Example Album','release_type':'album','edition':'original','artist_ids':['12345678-9abc-def0-1234-56789abcdef0'],'candidate_dates':['2027-01-15'],'verified_date':None}
        self.album={'artistId':10,'collectionId':20,'artistName':'Distinctive Example','collectionName':'Example Album','collectionType':'Album','trackCount':10,'releaseDate':'2027-01-15T00:00:00Z','collectionViewUrl':'https://music.apple.com/fr/album/album/20','artistViewUrl':'https://music.apple.com/fr/artist/example/10'}
    def test_exact_album_date_and_artist_prove_match_without_wikidata(self):
        c, report=refresh([self.release],{'schema_version':1,'records':{}},now=self.now,fetch=lambda _: {'results':[self.album]})
        self.assertEqual(report['verified'],1)
        self.assertIn('at=1010lScn',verified_match(self.release,c,None)['album_url'])
        self.assertIn('/artist/id10', verified_artist(dict(self.release,id='another',title='Another Album'),c,None))
        del c['artists'][self.release['artist_ids'][0]]
        recovered, next_report=refresh([self.release],c,now=self.now,fetch=lambda _: self.fail('unexpected request'))
        self.assertIn('/artist/id10', verified_artist(self.release,recovered,None))
        self.assertEqual(next_report['requests'],0)
        self.assertIsNone(verified_match(dict(self.release,title='Different'),c,None))
        recovered['artists'][self.release['artist_ids'][0]]['artist_id'] = 999
        self.assertIsNone(verified_match(self.release,recovered,None))
    def test_existing_artist_provenance_is_not_overwritten(self):
        mbid=self.release['artist_ids'][0]
        existing={'artist_id':10,'checked_at':self.now.isoformat(),'method':'two_album_discography'}
        cache={'schema_version':1,'records':{},'artists':{mbid:existing}}
        result,report=refresh([self.release],cache,now=self.now,fetch=lambda _: {'results':[self.album]})
        self.assertEqual(report['verified'],1)
        self.assertEqual(result['artists'][mbid],existing)

    def test_ambiguous_and_conflicting_rejected(self):
        other=dict(self.album,artistId=11,collectionId=21,collectionViewUrl='https://music.apple.com/fr/album/album/21')
        c, report=refresh([self.release],{'schema_version':1,'records':{}},now=self.now,fetch=lambda _: {'results':[self.album,other]})
        self.assertEqual(report['verified'],0)
        self.assertEqual(c['records'],{})
        self.assertEqual(c['direct_attempts']['one']['status'],'ambiguous')
        self.album['releaseDate']='2027-01-16T00:00:00Z'
        self.assertEqual(refresh([self.release],{'schema_version':1,'records':{}},now=self.now,fetch=lambda _: {'results':[self.album]})[1]['verified'],0)
    def test_conflicting_verified_artist_identity_blocks_album_match(self):
        mbid=self.release['artist_ids'][0]
        cache={'schema_version':1,'records':{},'artists':{mbid:{'artist_id':99,'checked_at':self.now.isoformat()}}}
        result,report=refresh([self.release],cache,now=self.now,fetch=lambda _: {'results':[self.album]})
        self.assertEqual(report['verified'],0)
        self.assertEqual(result['records'],{})
        cache={'schema_version':1,'records':{},'wikidata_artists':{mbid:{'entity':'Q42','artist_id':99,'checked_at':self.now.isoformat()}}}
        wiki={'artists':{mbid:{'status':'matched','entity':'https://www.wikidata.org/entity/Q42'}}}
        result,report=refresh([self.release],cache,wiki=wiki,now=self.now,fetch=lambda _: {'results':[self.album]})
        self.assertEqual(report['verified'],0)
        self.assertEqual(result['records'],{})

    def test_provider_outage_is_distinct_and_backs_off(self):
        from datetime import timedelta
        from urllib.error import HTTPError
        other=dict(self.release,id='two',artist='Another Artist',artist_ids=['01234567-89ab-cdef-0123-456789abcdef'])
        def unavailable(url):raise HTTPError(url,503,'unavailable',{},None)
        cache, report=refresh([self.release,other],{'schema_version':1,'records':{}},now=self.now,fetch=unavailable,pause=lambda _:None)
        self.assertEqual(report['requests'],1)
        self.assertEqual(report['http_status'],503)
        failure=next(iter(cache['direct_attempts'].values()))
        self.assertEqual(failure['provider'],'itunes.apple.com')
        self.assertEqual(failure['http_status'],503)
        attempted=next(r for r in (self.release,other) if r['artist']==failure['identity']['artist'])
        _, retry=refresh([attempted],cache,now=self.now+timedelta(minutes=30),fetch=lambda _:self.fail('retried before backoff'))
        self.assertEqual(retry['requests'],0)

    def test_single_name_and_collaboration_not_searched(self):
        for name in ('Cancer','Artist One & Artist Two'):
            r=dict(self.release,artist=name)
            self.assertEqual(refresh([r],{'schema_version':1,'records':{}},now=self.now,fetch=lambda _:self.fail('unsafe request'))[1]['requests'],0)
