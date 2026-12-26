import unittest
from datetime import datetime, timezone, timedelta
from urllib.error import HTTPError
from engine.discogs_maintenance import refresh
from engine.discogs_genre import artist_evidence

class DiscogsMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,23,tzinfo=timezone.utc); self.key='11111111-1111-4111-8111-111111111111'; self.row={'artist':'Alpha','artist_ids':[self.key],'candidate_dates':['2027-01-01']}
        self.cache={'schema_version':1,'artists':{}}; self.apple={'schema_version':1,'records':{},'artists':{self.key:{'artist_id':5,'checked_at':self.now.isoformat()}}}
        self.masters=[{'id':i,'artist_id':9,'title':title,'year':year,'genres':['Rock'],'styles':['Punk']} for i,title,year in [(1,'One','2020'),(2,'Two','2021')]]
        self.index={'schema_version':1,'dataset_date':'20261201','dataset_sha256':'4'*64,'candidates':{'alpha':self.masters}}
        self.results={'results':[{'wrapperType':'collection','artistId':5,'artistName':'Alpha','collectionName':title,'releaseDate':year+'-01-01'} for title,year in [('One','2020'),('Two','2021')]]}
    def test_positive_cache_and_reuse(self):
        updated, report=refresh([self.row],self.cache,self.apple,self.index,now=self.now,fetch=lambda url:self.results,pause=lambda _:None)
        self.assertEqual(report['matched'],1);self.assertEqual(artist_evidence(self.row,updated,self.apple),['punk'])
        _, next_report=refresh([self.row],updated,self.apple,self.index,now=self.now,fetch=lambda url:self.fail('unexpected request'),pause=lambda _:None)
        self.assertEqual(next_report['requests'],0)
    def test_distinctive_release_identity_persists_across_inventory_changes(self):
        from engine.merge_evidence_cache import merge
        from engine.discogs_genre import artist_evidence
        import json
        masters=[dict(self.masters[0],title='Cerebral Purgatory')]
        index=dict(self.index,candidates={'alpha':masters})
        result={'results':[{'wrapperType':'collection','artistId':5,'artistName':'Alpha','collectionName':'Cerebral Purgatory','releaseDate':'2020-01-01'}]}
        cached,report=refresh([self.row],self.cache,self.apple,index,now=self.now,fetch=lambda _:result,pause=lambda _:None)
        self.assertEqual(report['matched'],1)
        self.assertEqual(cached['discogs']['artists'][self.key]['corroboration'],'single_distinctive_release')
        restored=merge(self.cache,json.loads(json.dumps(cached)),'wikidata')
        future=dict(self.row,title='Later album',candidate_dates=['2028-05-01'])
        self.assertEqual(artist_evidence(future,restored,self.apple),['punk'])
        unseen='22222222-2222-4222-8222-222222222222'
        other=dict(self.row,artist='New Artist',artist_ids=[unseen],title='Debut')
        self.assertEqual(artist_evidence(other,restored,self.apple),[])
        _,report=refresh([future,other],restored,self.apple,index,now=self.now+timedelta(days=1),fetch=lambda _:self.fail('cached artist queried again'))
        self.assertEqual(report['requests'],0)
    def test_single_release_rejects_competing_discogs_identity(self):
        masters=[dict(self.masters[0],title='Cerebral Purgatory'),dict(self.masters[1],artist_id=10,title='Other Album')]
        index=dict(self.index,candidates={'alpha':masters})
        result={'results':[{'wrapperType':'collection','artistId':5,'artistName':'Alpha','collectionName':'Cerebral Purgatory','releaseDate':'2020-01-01'}]}
        out,report=refresh([self.row],self.cache,self.apple,index,now=self.now,fetch=lambda _:result,pause=lambda _:None)
        self.assertEqual(report['matched'],0);self.assertEqual(out['discogs']['artists'],{})
    def test_identity_survives_without_supported_genre(self):
        from engine.open_genre_sources import _core_discogs
        masters=[dict(self.masters[0],title='Cerebral Purgatory',genres=['Unmapped'],styles=['Unmapped'])]
        index=dict(self.index,candidates={'alpha':masters})
        result={'results':[{'wrapperType':'collection','artistId':5,'artistName':'Alpha','collectionName':'Cerebral Purgatory','releaseDate':'2020-01-01'}]}
        out,report=refresh([self.row],self.cache,self.apple,index,now=self.now,fetch=lambda _:result,pause=lambda _:None)
        self.assertEqual(report['matched'],1);self.assertEqual(artist_evidence(self.row,out,self.apple),[])
        self.assertEqual(_core_discogs(self.row,out,self.apple),9)
    def test_failure_retains_positive_and_backoff(self):
        good,_=refresh([self.row],self.cache,self.apple,self.index,now=self.now,fetch=lambda url:self.results,pause=lambda _:None)
        other='22222222-2222-4222-8222-222222222222'; apple=dict(self.apple,artists={**self.apple['artists'],other:{'artist_id':6,'checked_at':self.now.isoformat()}})
        row=dict(self.row,artist_ids=[other]);
        def fail(url): raise HTTPError(url,503,'busy',{},None)
        bad,report=refresh([row],good,apple,self.index,now=self.now,fetch=fail,pause=lambda _:None)
        self.assertEqual(report['requests'],1);self.assertEqual(artist_evidence(self.row,bad,self.apple),['punk'])
        _,report=refresh([row],bad,apple,self.index,now=self.now+timedelta(minutes=1),fetch=lambda _:self.fail('backoff ignored'),pause=lambda _:None)
        self.assertEqual(report['requests'],0)
    def test_negative_not_retried_and_invalid_index_rejected(self):
        updated,report=refresh([self.row],self.cache,self.apple,self.index,now=self.now,fetch=lambda url:{'results':[]},pause=lambda _:None)
        self.assertEqual(report['unresolved'],1)
        _,report=refresh([self.row],updated,self.apple,self.index,now=self.now+timedelta(days=1),fetch=lambda _:self.fail('negative repeated'))
        self.assertEqual(report['requests'],0)
        with self.assertRaises(ValueError): refresh([self.row],self.cache,self.apple,dict(self.index,dataset_sha256='bad'),now=self.now)

    def test_new_dump_preserves_old_positive_provenance(self):
        good,_=refresh([self.row],self.cache,self.apple,self.index,now=self.now,fetch=lambda url:self.results,pause=lambda _:None)
        changed=dict(self.index,dataset_date='20270101',dataset_sha256='5'*64)
        later,_=refresh([],good,self.apple,changed,now=self.now+timedelta(days=10),fetch=lambda _:self.fail('unexpected request'))
        old=later['discogs']['artists'][self.key]
        self.assertEqual(old['dataset_date'],'20261201');self.assertEqual(old['dataset_sha256'],'4'*64)
        self.assertEqual(artist_evidence(self.row,later,self.apple),['punk'])
        self.assertEqual(later['discogs']['dataset_date'],'20270101')

    def test_merge_older_and_newer_datasets_retains_evidence(self):
        from engine.merge_evidence_cache import merge
        good,_=refresh([self.row],self.cache,self.apple,self.index,now=self.now,fetch=lambda url:self.results,pause=lambda _:None)
        changed=dict(self.index,dataset_date='20270101',dataset_sha256='5'*64)
        newer,_=refresh([],good,self.apple,changed,now=self.now+timedelta(days=10),fetch=lambda _:self.fail('unexpected request'))
        merged=merge(good,newer,'wikidata');self.assertEqual(merged['discogs']['dataset_date'],'20270101')
        self.assertEqual(merged['discogs']['artists'][self.key]['dataset_date'],'20261201')
        self.assertEqual(artist_evidence(self.row,merged,self.apple),['punk'])
        stale=merge(newer,good,'wikidata');self.assertEqual(stale['discogs']['dataset_date'],'20270101')
        self.assertEqual(artist_evidence(self.row,stale,self.apple),['punk'])

    def test_artist_without_musicbrainz_id_uses_verified_direct_album(self):
        from copy import deepcopy
        from engine.discogs_genre import verified_apple_id
        from preview.build_preview import public_metadata
        rid='33333333-3333-4333-8333-333333333333'
        row={'id':rid,'artist':'Alpha','title':'Upcoming','release_type':'album','edition':'original','artist_ids':[],
             'candidate_dates':['2027-01-01'],'verified_date':None,'evidence':[],'genre_classifications':[],'artwork':[]}
        identity={k:row.get(k) for k in ('artist','title','release_type','edition','artist_ids','candidate_dates','verified_date')}
        apple={'schema_version':1,'records':{rid:{'checked_at':self.now.isoformat(),'identity':identity,'result':{'status':'verified','storefront':'fr','artist_id':5,'album_id':15,'artist_url':'https://music.apple.com/fr/artist/alpha/5','album_url':'https://music.apple.com/fr/album/upcoming/15','direct_album_identity':{'artist':'Alpha','title':'Upcoming','date':'2027-01-01'}}}}}
        self.assertEqual(verified_apple_id(row,apple,self.cache),5)
        updated,report=refresh([row],self.cache,apple,self.index,now=self.now,fetch=lambda url:self.results,pause=lambda _:None)
        self.assertEqual(report['matched'],1);self.assertEqual(updated['discogs']['artists'][rid]['identity_scope'],'record')
        self.assertEqual(artist_evidence(row,updated,apple),['punk'])
        self.assertEqual(public_metadata(row,apple,updated)['genres'],['punk'])
        bad=deepcopy(apple);bad['records'][rid]['result']['direct_album_identity']['title']='Different'
        self.assertIsNone(verified_apple_id(row,bad,self.cache))
        self.assertEqual(artist_evidence(row,updated,bad),[])

    def test_policy_change_retries_old_unresolved_only_once(self):
        old=dict(self.cache,discogs_attempts={self.key:{'status':'unresolved','checked_at':self.now.isoformat(),'retry_after':(self.now+timedelta(days=30)).isoformat(),'dataset_date':'20261201','apple_artist_id':5}})
        updated,report=refresh([self.row],old,self.apple,self.index,now=self.now+timedelta(seconds=1),fetch=lambda _:self.results,pause=lambda _:None)
        self.assertEqual(report['requests'],1);self.assertEqual(report['matched'],1)
        self.assertEqual(updated['discogs_attempts'][self.key]['policy_revision'],4)
        _,report=refresh([self.row],updated,self.apple,self.index,now=self.now+timedelta(seconds=2),fetch=lambda _:self.fail('repeated'))
        self.assertEqual(report['requests'],0)
