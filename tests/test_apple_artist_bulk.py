from datetime import datetime, timezone
import unittest
from engine.apple_artist_bulk import refresh


class BulkArtistTests(unittest.TestCase):
    def test_batch_identity_conflict_and_reuse(self):
        ids = ['12345678-9abc-def0-1234-56789abcdef0', '01234567-89ab-cdef-0123-456789abcdef']
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        wiki = {'schema_version': 1, 'artists': {i: {'status':'matched','entity':'https://www.wikidata.org/entity/Q'+str(n),'labels':[],'checked_at':now.isoformat()} for n,i in enumerate(ids,1)}}
        def statement(v): return {'mainsnak':{'datavalue':{'value':v}}}
        payload = {'entities': {'Q1':{'id':'Q1','claims':{'P434':[statement(ids[0])], 'P2850':[statement('123')]}}, 'Q2':{'id':'Q2','claims':{'P434':[statement('wrong')], 'P2850':[statement('456')]}}}}
        rows = [{'artist_ids':[i]} for i in ids]
        cache, report = refresh(rows, {'schema_version':1,'records':{}}, wiki, now=now, fetch=lambda url: {'results':[{'wrapperType':'artist','artistId':123,'artistLinkUrl':'https://music.apple.com/fr/artist/example/123'}]} if 'itunes.apple.com' in url else payload, pause=lambda _:None)
        self.assertEqual(report['requests'],2)
        self.assertEqual(report['verified'],1)
        self.assertEqual(cache['wikidata_artists'][ids[0]]['artist_id'],123)
        self.assertIsNone(cache['wikidata_artists'][ids[1]]['artist_id'])
        _, next_report = refresh(rows, cache, wiki, now=now, fetch=lambda _:self.fail('fresh cache queried'))
        self.assertEqual(next_report['requests'],0)

    def test_provider_failure_preserves_cache(self):
        mbid='12345678-9abc-def0-1234-56789abcdef0';now=datetime(2026,12,14,tzinfo=timezone.utc)
        wiki={'schema_version':1,'artists':{mbid:{'status':'matched','entity':'https://www.wikidata.org/entity/Q1','labels':[],'checked_at':now.isoformat()}}}
        def failed(_): raise OSError('down')
        cache, report = refresh([{'artist_ids':[mbid]}], {'schema_version':1,'records':{}},wiki,now=now,fetch=failed)
        self.assertEqual(report['failure'],'OSError')
        self.assertEqual(cache['wikidata_artists'],{})
