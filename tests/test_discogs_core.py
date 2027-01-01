import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from engine.discogs_maintenance import refresh_core
from engine.discogs_genre import core_evidence, consensus
from engine.runtime_bundle import validate_wikidata_cache
from preview.build_preview import public_metadata

class DiscogsCoreTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,23,tzinfo=timezone.utc);self.id='11111111-1111-4111-8111-111111111111'
        self.row={'id':'22222222-2222-4222-8222-222222222222','artist':'Alpha','artist_ids':[self.id],'candidate_dates':['2027-01-01'],'evidence':[],'genre_classifications':[],'artwork':[]}
        self.cache={'schema_version':1,'artists':{}}
        self.master={'id':10,'artist_id':9,'title':'Old','year':'2020','genres':['Rock'],'styles':['Punk']}
        self.index={'schema_version':1,'dataset_date':'20261201','dataset_sha256':'4'*64,'candidates':{'alpha':[self.master]}}
        self.response={'id':self.id,'name':'Alpha','relations':[{'type':'discogs','url':{'resource':'https://www.discogs.com/artist/9-Alpha'}}]}
    def test_explicit_relationship_classifies_single_historical_master(self):
        updated,report=refresh_core([self.row],self.cache,self.index,now=self.now,fetch=lambda url:self.response,pause=lambda _:None)
        self.assertEqual(report['matched'],1);validate_wikidata_cache(updated)
        self.assertEqual(core_evidence(self.row,updated)['genres'],['punk'])
        public=public_metadata(self.row,None,updated);self.assertEqual(public['genres'],['punk']);self.assertEqual(public['genre_scope'],'artist')
        self.assertEqual(public['genre_sources'][0]['identity_url'],'https://musicbrainz.org/artist/'+self.id)
        _,report=refresh_core([self.row],updated,self.index,now=self.now,fetch=lambda _:self.fail('repeated'))
        self.assertEqual(report['requests'],0)
    def test_exact_core_album_precedes_historical_artist_fallback(self):
        from engine.discogs_genre import core_album_evidence
        row=dict(self.row,title='New')
        index=deepcopy(self.index)
        index['candidates']['alpha'].append(dict(self.master,id=11,title='New',year='2027',genres=['Rock'],styles=['Metal']))
        cache,_=refresh_core([row],self.cache,index,now=self.now,fetch=lambda _:self.response,pause=lambda _:None)
        self.assertEqual(core_album_evidence(row,cache)['genres'],['metal'])
        public=public_metadata(row,None,cache)
        self.assertEqual(public['genres'],['metal']); self.assertEqual(public['genre_scope'],'album')
        self.assertEqual(public['genre_sources'][0]['master_url'],'https://www.discogs.com/master/11')
        self.assertEqual(public['genre_sources'][0]['scope'],'album')
        self.assertIsNone(core_album_evidence(dict(row,candidate_dates=['2027-01-01','2027-01-02']),cache))
        self.assertIsNone(core_album_evidence(dict(row,artist='Different'),cache))
        self.assertIsNone(core_album_evidence(dict(row,artist_ids=[]),cache))
        cache['discogs_core'][self.id]['masters'].append(dict(index['candidates']['alpha'][-1],id=12))
        self.assertIsNone(core_album_evidence(row,cache))

    def test_name_only_ambiguous_relationship_and_other_artist_fail_closed(self):
        for response in ({'id':self.id,'name':'Alpha','relations':[]}, {'id':self.id,'name':'Alpha','relations':self.response['relations']+[{'type':'discogs','url':{'resource':'https://www.discogs.com/artist/10'}}]}):
            c,r=refresh_core([self.row],self.cache,self.index,now=self.now,fetch=lambda _,v=response:v,pause=lambda _:None)
            self.assertEqual(r['matched'],0);self.assertIsNone(core_evidence(self.row,c))
        bad=deepcopy(self.response);bad['name']='Different'
        c,r=refresh_core([self.row],self.cache,self.index,now=self.now,fetch=lambda _:bad,pause=lambda _:None)
        self.assertEqual(r['matched'],0)
    def test_provider_failure_keeps_prior_data_and_backoff(self):
        def fail(url):raise HTTPError(url,503,'busy',{},None)
        c,r=refresh_core([self.row],self.cache,self.index,now=self.now,fetch=fail,pause=lambda _:None)
        self.assertEqual(r['requests'],1);self.assertEqual(r['failure'],'HTTPError')
        _,r=refresh_core([self.row],c,self.index,now=self.now+timedelta(minutes=1),fetch=lambda _:self.fail('backoff ignored'))
        self.assertEqual(r['requests'],0)
    def test_manual_genre_lock_and_identity_conflict(self):
        c,_=refresh_core([self.row],self.cache,self.index,now=self.now,fetch=lambda _:self.response,pause=lambda _:None)
        locked=dict(self.row,evidence=[{'provider':'Electric Eye Editorial','evidence_type':'manual_editorial','manual_protected_fields':['genres']}])
        self.assertEqual(public_metadata(locked,None,c)['genres'],[])
        c['discogs']={'schema_version':1,'dataset_date':'20261201','dataset_sha256':'4'*64,'artists':{self.id:{'discogs_artist_id':99}}}
        self.assertIsNone(core_evidence(self.row,c))
    def test_broad_genre_fallback_and_contradiction(self):
        def row(i,style,genre='Rock'):
            return {'id':i,'artist_id':9,'title':str(i),'year':'2020','genres':[genre],'styles':[style]}
        self.assertEqual(consensus([row(1,'Punk'),row(2,'Metal')],9),['rock'])
        self.assertEqual(consensus([row(1,'Punk')],9),['punk'])
        self.assertEqual(consensus([row(1,'Jazz')],9),[])
        self.assertEqual(consensus([row(1,'Jazz'),row(2,'Metal')],9),[])
        self.assertEqual(consensus([row(1,'Metal'),row(2,'Metal'),row(3,'Metal'),row(4,'Jazz')],9),['metal'])
        self.assertEqual(consensus([row(1,'Punk'),row(2,'Metal'),row(3,'Jazz')],9),['rock'])

    def test_core_path_ignores_old_apple_negative_and_rejects_bad_urls(self):
        c=deepcopy(self.cache)
        c['discogs_attempts']={self.id:{'status':'unresolved','checked_at':self.now.isoformat(),'retry_after':(self.now+timedelta(days=30)).isoformat(),'dataset_date':'20261201','apple_artist_id':5}}
        updated,report=refresh_core([self.row],c,self.index,now=self.now,fetch=lambda _:self.response,pause=lambda _:None)
        self.assertEqual(report['matched'],1);self.assertEqual(core_evidence(self.row,updated)['genres'],['punk'])
        bad=deepcopy(self.response);bad['relations'][0]['url']['resource']='https://evil.example/artist/9'
        updated,report=refresh_core([self.row],self.cache,self.index,now=self.now,fetch=lambda _:bad,pause=lambda _:None)
        self.assertEqual(report['matched'],0)

    def test_verified_identity_survives_exact_name_miss_and_resolves_suffix_by_id(self):
        empty=deepcopy(self.index);empty['candidates']['alpha']=[]
        cache, report=refresh_core([self.row],self.cache,empty,now=self.now,fetch=lambda _:self.response,pause=lambda _:None)
        self.assertEqual(report['matched'],1)
        self.assertEqual(cache['discogs_core'][self.id]['masters'],[])
        self.assertIsNone(core_evidence(self.row,cache))
        # A same-name Discogs artist with a different ID must not be adopted.
        empty['candidates']['alpha 2']=[dict(self.master,artist_id=99)]
        cache,_=refresh_core([self.row],cache,empty,now=self.now,fetch=lambda _:self.fail('unexpected request'))
        self.assertIsNone(core_evidence(self.row,cache))
        empty['candidates']['alpha 3']=[self.master]
        cache,_=refresh_core([self.row],cache,empty,now=self.now,fetch=lambda _:self.fail('unexpected request'))
        self.assertEqual(core_evidence(self.row,cache)['genres'],['punk'])
        future=dict(self.row,title='A later album',candidate_dates=['2029-01-01'])
        self.assertEqual(core_evidence(future,cache)['genres'],['punk'])

    def test_same_title_conflicting_editions_do_not_qualify_for_single_master(self):
        a=self.master;b=dict(a,id=11,styles=['Metal'])
        self.assertEqual(consensus([a,b],9),[])

    def test_wikidata_identifier_crosswalk_requires_unique_matching_identity(self):
        c,_=refresh_core([self.row],self.cache,self.index,now=self.now,fetch=lambda _:self.response,pause=lambda _:None)
        q='https://www.wikidata.org/entity/Q123';c['artists'][self.id]={'status':'matched','entity':q,'labels':[],'checked_at':self.now.isoformat()}
        item=c['discogs_core'][self.id];item.update(wikidata_entity=q,wikidata_name='Alpha',identity_url='https://www.wikidata.org/wiki/Q123')
        validate_wikidata_cache(c);self.assertEqual(core_evidence(self.row,c)['genres'],['punk'])
        wrong=deepcopy(c);wrong['artists'][self.id]['entity']='https://www.wikidata.org/entity/Q124';self.assertIsNone(core_evidence(self.row,wrong))
        wrong=deepcopy(c);wrong['discogs_core'][self.id]['wikidata_name']='Different';self.assertIsNone(core_evidence(self.row,wrong))
        wrong=deepcopy(c);wrong['artists']['33333333-3333-4333-8333-333333333333']=deepcopy(wrong['artists'][self.id]);self.assertIsNone(core_evidence(self.row,wrong))

    def test_wikidata_crosswalk_uses_exact_alias_and_detects_conflicts(self):
        from engine.discogs_maintenance import refresh_wikidata
        cache=deepcopy(self.cache);q='https://www.wikidata.org/entity/Q123';cache['artists'][self.id]={'status':'matched','entity':q,'labels':[],'checked_at':self.now.isoformat()}
        def binding(name='Alpha',did='9',mbid=None):return {'artist':{'value':'http://www.wikidata.org/entity/Q123'},'mbid':{'value':mbid or self.id},'discogs':{'value':did},'name':{'value':name}}
        out,report=refresh_wikidata([self.row],cache,self.index,now=self.now,fetch=lambda _: {'results':{'bindings':[binding()]}})
        self.assertEqual(report['matched'],1);self.assertEqual(core_evidence(self.row,out)['genres'],['punk'])
        self.assertEqual(core_evidence(self.row,out)['source']['identity_url'],'https://www.wikidata.org/wiki/Q123')
        _,report=refresh_wikidata([self.row],out,self.index,now=self.now,fetch=lambda _:self.fail('repeated'))
        self.assertEqual(report['requests'],0)
        out,report=refresh_wikidata([self.row],cache,self.index,now=self.now,fetch=lambda _: {'results':{'bindings':[binding(name='Different')]}})
        self.assertEqual(report['matched'],0);self.assertIsNone(core_evidence(self.row,out))
        out,report=refresh_wikidata([self.row],cache,self.index,now=self.now,fetch=lambda _: {'results':{'bindings':[binding(),binding(did='10')]}})
        self.assertEqual(report['matched'],0);self.assertEqual(out['discogs_wikidata_attempts'][self.id]['status'],'ambiguous')
    def test_wikidata_provider_failure_keeps_prior_and_backs_off(self):
        from engine.discogs_maintenance import refresh_wikidata
        cache=deepcopy(self.cache);q='https://www.wikidata.org/entity/Q123';cache['artists'][self.id]={'status':'matched','entity':q,'labels':[],'checked_at':self.now.isoformat()}
        def fail(url):raise HTTPError(url,503,'busy',{},None)
        out,report=refresh_wikidata([self.row],cache,self.index,now=self.now,fetch=fail)
        self.assertEqual(report['requests'],1);self.assertEqual(report['failure'],'HTTPError');self.assertEqual(out['artists'],cache['artists'])
        _,later=refresh_wikidata([self.row],out,self.index,now=self.now+timedelta(minutes=1),fetch=lambda _:self.fail('backoff ignored'))
        self.assertEqual(later['requests'],0)

    def test_discogs_reuses_verified_apple_wikipedia_crosswalk(self):
        from engine.discogs_maintenance import refresh_wikidata
        cache=deepcopy(self.cache);q='https://www.wikidata.org/entity/Q123';stamp=self.now.isoformat()
        cache['artists'][self.id]={'status':'not_found','entity':None,'labels':[],'checked_at':stamp}
        cache['wikipedia_identity_crosswalks']={self.id:{'entity':q,'apple_artist_id':5,'identity_name':'Alpha','wikidata_name':'Alpha','checked_at':stamp}}
        apple={'schema_version':1,'records':{},'artists':{self.id:{'artist_id':5,'checked_at':stamp}}}
        row={'artist':'Alpha','artist_ids':[self.id],'candidate_dates':['2027-01-01']}
        payload={'results':{'bindings':[{'artist':{'value':'http://www.wikidata.org/entity/Q123'},'mbid':{'value':self.id},'discogs':{'value':'9'},'name':{'value':'Alpha'}}]}}
        out,report=refresh_wikidata([row],cache,self.index,apple_cache=apple,now=self.now,fetch=lambda _:payload)
        self.assertEqual(report['matched'],1);self.assertEqual(core_evidence(row,out,apple)['genres'],['punk'])
        self.assertIsNone(core_evidence(row,out,None))
        bad=deepcopy(apple);bad['artists'][self.id]['artist_id']=6
        self.assertIsNone(core_evidence(row,out,bad))
