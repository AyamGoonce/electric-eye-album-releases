import json
import unittest
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from engine.electric_eye_payloads import parse_payload,corroborate,refresh
from preview.build_preview import public_metadata,reject_metadata_loss

class PublishedPayloadTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,23,tzinfo=timezone.utc);self.mbid='88d17133-abbc-42db-9526-4e2c1db60336'
        self.row={'name':'Beabadoobee','slug':'beabadoobee','aliases':[],'alternate_spellings':[],'ambiguity':'distinctive','article_ids':['4565100155642790558'],'all_articles_direct':True,'has_direct_articles':True,'musicbrainz_id':None,'evidence':[]}
        self.release={'id':'209dfba4-8c98-5f2f-845f-03a1af1caee1','artist':'beabadoobee','title':'Bananas 4 Cats','artist_ids':[self.mbid],'candidate_dates':['2027-02-19'],'evidence':[],'genre_classifications':[],'artwork':[]}
        self.cache={'schema_version':1,'source_revision':'a'*40,'index_revision':'b'*40,'artists':[self.row]}
        self.apple={'schema_version':1,'records':{},'artists':{self.mbid:{'artist_id':1307650474,'checked_at':self.now.isoformat()}}}
        self.payload={'schemaVersion':1,'postId':'4565100155642790558','storefront':'FR','subject':{'primaryArtists':['Beabadoobee']},'identity':{'level':'HIGH','artistId':'1307650474','confidenceScore':100}}
        self.text='window.__EE_APPLE_STATIC_PAYLOAD__='+json.dumps(self.payload)+';if(window.__eeAppleStaticReceive)window.__eeAppleStaticReceive(window.__EE_APPLE_STATIC_PAYLOAD__);'
    def test_verified_payload_links_indexed_artist_and_reuses_bridge(self):
        self.assertEqual(parse_payload(self.text),self.payload)
        out,report=refresh([self.release],self.cache,self.apple,{},now=self.now,fetch=lambda _:self.text)
        self.assertEqual(report['resolved'],['Beabadoobee'])
        link=public_metadata(self.release,self.apple,electric_eye_cache=out)['artist_url']
        self.assertEqual(link,'https://archive.electriceyerock.com/artist/beabadoobee/')
        _,later=refresh([self.release],out,self.apple,{},now=self.now+timedelta(days=1),fetch=lambda _:self.fail('unexpected request'))
        self.assertEqual(later['requests'],0)
    def test_rejects_mismatched_or_ambiguous_evidence(self):
        for change in ({'identity':{'level':'HIGH','artistId':'999','confidenceScore':100}},{'identity':{'level':'LOW','artistId':'1307650474','confidenceScore':100}},{'subject':{'primaryArtists':['Beabadoobee','Other']}}):
            value={**self.payload,**change};self.assertFalse(corroborate(self.row,self.release,1307650474,self.row['article_ids'][0],value))
        conflict=deepcopy(self.cache);conflict['artists'].append(dict(self.row,slug='another'))
        _,report=refresh([self.release],conflict,self.apple,{},now=self.now,fetch=lambda _:self.fail('ambiguous name'))
        self.assertEqual(report['requests'],0)
        with self.assertRaises(ValueError):parse_payload(self.text+'alert(1)')
    def test_failure_retains_cache_and_uses_retry(self):
        def fail(_):raise OSError('offline')
        out,report=refresh([self.release],self.cache,self.apple,{},now=self.now,fetch=fail)
        self.assertEqual(report['failure'],'OSError');self.assertIsNone(out['artists'][0]['musicbrainz_id'])
        _,later=refresh([self.release],out,self.apple,{},now=self.now+timedelta(minutes=1),fetch=lambda _:self.fail('retry too soon'))
        self.assertEqual(later['requests'],0)
    def test_existing_internal_link_cannot_be_downgraded(self):
        old={'id':'one','artist_url':'https://archive.electriceyerock.com/artist/example/','genres':[],'labels':[]}
        new={'id':'one','artist_url':'https://music.apple.com/fr/artist/example/1','genres':[],'labels':[]}
        with self.assertRaisesRegex(ValueError,'artist link loss'):reject_metadata_loss([new],[old])
