import unittest
from datetime import datetime, timezone
from engine.apple_artist_direct import refresh
from engine.apple_evidence import verified_artist

class ArtistDirectTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,14,tzinfo=timezone.utc)
        self.row={'id':'one','artist':'Distinctive Example','artist_ids':['12345678-9abc-def0-1234-56789abcdef0'],'candidate_dates':['2027-01-15']}
    def test_two_albums_resolve_artist_without_upcoming_album(self):
        def fetch(url):
            if '/search?' in url:return {'results':[{'artistId':10,'artistName':'Distinctive Example','artistLinkUrl':'https://music.apple.com/fr/artist/example/10'}]}
            if 'musicbrainz.org' in url:return {'release-groups':[{'title':'One','first-release-date':'2020-01-01'},{'title':'Two','first-release-date':'2021-02-02'}]}
            return {'results':[{'artistId':10,'collectionType':'Album','collectionName':'One','releaseDate':'2020-01-02','trackCount':9},{'artistId':10,'collectionType':'Album','collectionName':'Two','releaseDate':'2021-02-03','trackCount':10}]}
        cache, report=refresh([self.row],{'schema_version':1,'records':{}},now=self.now,fetch=fetch,pause=lambda _:None)
        self.assertEqual(report['verified'],1)
        self.assertIn('/artist/id10',verified_artist(self.row,cache,None))
        self.assertEqual(refresh([self.row],cache,now=self.now,fetch=lambda _:self.fail('repeated'))[1]['requests'],0)
    def test_one_album_or_conflicting_artist_does_not_match(self):
        def fetch(url):
            if '/search?' in url:return {'results':[{'artistId':10,'artistName':'Distinctive Example','artistLinkUrl':'https://music.apple.com/fr/artist/example/10'}]}
            if 'musicbrainz.org' in url:return {'release-groups':[{'title':'One','first-release-date':'2020'}]}
            return {'results':[{'artistId':10,'collectionType':'Album','collectionName':'One','releaseDate':'2020-01-02','trackCount':9}]}
        c,report=refresh([self.row],{'schema_version':1,'records':{}},now=self.now,fetch=fetch,pause=lambda _:None)
        self.assertEqual(report['verified'],0);self.assertIsNone(verified_artist(self.row,c,None))
    def test_ambiguous_search_and_provider_outage_fail_closed(self):
        from urllib.error import HTTPError
        rows=[{'artistId':i,'artistName':'Distinctive Example','artistLinkUrl':f'https://music.apple.com/fr/artist/example/{i}'} for i in (10,11)]
        cache, report=refresh([self.row],{'schema_version':1,'records':{}},now=self.now,fetch=lambda _: {'results':rows},pause=lambda _:None)
        self.assertEqual(report['verified'],0);self.assertEqual(report['requests'],1)
        other=dict(self.row,id='two',artist='Another Artist',artist_ids=['01234567-89ab-cdef-0123-456789abcdef'])
        def unavailable(url):raise HTTPError(url,503,'unavailable',{},None)
        cache, report=refresh([self.row,other],{'schema_version':1,'records':{}},now=self.now,fetch=unavailable,pause=lambda _:None)
        self.assertEqual(report['requests'],1);self.assertEqual(report['failure'],'HTTPError')
        self.assertEqual(report['failed_provider'],'itunes.apple.com');self.assertEqual(report['http_status'],503)
