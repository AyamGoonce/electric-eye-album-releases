import unittest
from datetime import datetime, timezone
from engine.wikidata_discography import collect
from engine.apple_artist_direct import refresh
from engine.apple_evidence import verified_artist

class DiscographyTests(unittest.TestCase):
    def test_batch_and_artist_identity_without_musicbrainz_network(self):
        mb='12345678-9abc-def0-1234-56789abcdef0';entity='https://www.wikidata.org/entity/Q42'
        row={'id':'one','artist':'Distinctive Example','artist_ids':[mb],'candidate_dates':['2027-01-15']}
        wiki={'artists':{mb:{'status':'matched','entity':entity,'labels':[]}}}
        def binding(title,year,n):return {'artist':{'value':entity},'album':{'value':'http://www.wikidata.org/entity/Q'+str(n)},'albumLabel':{'value':title},'date':{'value':year+'-01-01T00:00:00Z'}}
        discs,report=collect([row],wiki,fetch=lambda _: {'results':{'bindings':[binding('One','2020',1),binding('Two','2021',2)]}},pause=lambda _:None)
        self.assertEqual(report['artists_with_two_albums'],1)
        self.assertEqual(report['checked_ids'],[mb])
        def apple(url):
            self.assertNotIn('musicbrainz.org',url)
            if '/search?' in url:return {'results':[{'artistId':10,'artistName':'Distinctive Example','artistLinkUrl':'https://music.apple.com/fr/artist/example/10'}]}
            return {'results':[{'artistId':10,'collectionType':'Album','collectionName':'One','releaseDate':'2020-01-02','trackCount':9},{'artistId':10,'collectionType':'Album','collectionName':'Two','releaseDate':'2021-02-02','trackCount':9}]}
        cache,out=refresh([row],{'schema_version':1,'records':{}},discographies=discs,now=datetime(2026,12,14,tzinfo=timezone.utc),fetch=apple,pause=lambda _:None)
        self.assertEqual(out['verified'],1);self.assertEqual(out['requests'],2)
        self.assertIn('/artist/id10',verified_artist(row,cache,wiki))
        self.assertIsNone(verified_artist(row,cache,{'artists':{mb:{'status':'matched','entity':'https://www.wikidata.org/entity/Q99'}}}))
        self.assertIsNone(verified_artist(row,cache,{'artists':{mb:{'status':'matched','entity':entity},'other':{'status':'matched','entity':entity}}}))
    def test_truncated_result_does_not_confirm_negative(self):
        mb='12345678-9abc-def0-1234-56789abcdef0';entity='https://www.wikidata.org/entity/Q42'
        wiki={'artists':{mb:{'status':'matched','entity':entity}}}
        row={'artist_ids':[mb]}
        binding={'artist':{'value':entity},'album':{'value':'http://www.wikidata.org/entity/Q1'},'albumLabel':{'value':'One'},'date':{'value':'2020-01-01T00:00:00Z'}}
        result,report=collect([row],wiki,fetch=lambda _: {'results':{'bindings':[binding]*500}})
        self.assertEqual(result,{})
        self.assertEqual(report['checked_ids'],[])

    def test_persistent_negative_entry_is_strictly_validated(self):
        from engine.runtime_bundle import validate_apple_cache
        mb='12345678-9abc-def0-1234-56789abcdef0'
        entry={'entity':'https://www.wikidata.org/entity/Q42','checked_at':'2026-12-15T00:00:00+00:00','status':'no_two_albums'}
        cache={'schema_version':1,'records':{},'wikidata_discography_attempts':{mb:entry}}
        validate_apple_cache(cache)
        entry['entity']='https://example.test/Q42'
        with self.assertRaises(ValueError):validate_apple_cache(cache)

    def test_duplicate_entity_is_ambiguous(self):
        wiki={'artists':{'one':{'status':'matched','entity':'https://www.wikidata.org/entity/Q42'},'two':{'status':'matched','entity':'https://www.wikidata.org/entity/Q42'}}}
        result,report=collect([{'artist_ids':['one']}],wiki,fetch=lambda _:self.fail('collision queried'))
        self.assertEqual(result,{});self.assertEqual(report['requests'],0)
