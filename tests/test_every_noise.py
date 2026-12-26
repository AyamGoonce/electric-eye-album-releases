import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from engine.every_noise import wikidata_bindings, musicbrainz_binding, refresh, public_evidence, purge, maintain, supported_labels

MBID='11111111-1111-4111-8111-111111111111'
SPOTIFY='0123456789ABCDEFGHIJKL'
ENTITY='https://www.wikidata.org/entity/Q123'
NOW=datetime(2026,12,24,tzinfo=timezone.utc)
ROW={'artist':'Example','artist_ids':[MBID]}
WIKI={'artists':{MBID:{'status':'matched','entity':ENTITY,'labels':[]}}}
def claim(value): return {'mainsnak':{'datavalue':{'value':value}}}
ENTITY_DATA={'Q123':{'id':'Q123','claims':{'P434':[claim(MBID)],'P1902':[claim(SPOTIFY)]}}}

class EveryNoiseTests(unittest.TestCase):
    def test_wikidata_identity_and_collision_checks(self):
        bindings=wikidata_bindings([ROW],WIKI,ENTITY_DATA)
        self.assertEqual(bindings[MBID]['spotify_id'],SPOTIFY)
        bad=deepcopy(ENTITY_DATA);bad['Q123']['claims']['P434']=[claim('other')]
        self.assertEqual(wikidata_bindings([ROW],WIKI,bad),{})
        bad=deepcopy(ENTITY_DATA);bad['Q123']['claims']['P1902'].append(claim('ABCDEFGHIJKLMNOPQRSTUV'))
        self.assertEqual(wikidata_bindings([ROW],WIKI,bad),{})
        collision=deepcopy(WIKI);collision['artists']['22222222-2222-4222-8222-222222222222']=deepcopy(WIKI['artists'][MBID])
        self.assertEqual(wikidata_bindings([ROW],collision,ENTITY_DATA),{})

    def test_musicbrainz_relation_is_explicit_and_name_bound(self):
        payload={'id':MBID,'name':'Example','relations':[{'type':'streaming','url':{'resource':'https://open.spotify.com/artist/'+SPOTIFY}}]}
        self.assertEqual(musicbrainz_binding(ROW,payload)['spotify_id'],SPOTIFY)
        self.assertIsNone(musicbrainz_binding(dict(ROW,artist='Other'),payload))
        payload['relations'][0]['url']['resource']='https://evil.example/artist/'+SPOTIFY
        self.assertIsNone(musicbrainz_binding(ROW,payload))

    def test_explicit_umbrella_words_and_no_artist_name_inference(self):
        self.assertEqual(supported_labels(['swedish melodic death metal','indie pop','jazz fusion','unmapped']),['indie pop','jazz fusion','metal'])
        self.assertEqual(supported_labels(['rocksteady','poppy','unmapped']),[])

    def test_gates_cache_retry_purge_and_future_album(self):
        bindings=wikidata_bindings([ROW],WIKI,ENTITY_DATA); empty={'schema_version':1,'artists':{}}
        _,report=refresh(bindings,empty,fetch=lambda _:self.fail('disabled request'))
        self.assertEqual(report['requested'],0)
        out,report=refresh(bindings,empty,enabled=True,now=NOW,fetch=lambda _:{SPOTIFY:['rock','indie pop']})
        self.assertEqual(report['matched'],1);self.assertEqual(out['artists'][MBID]['rights_status'],'pending')
        self.assertEqual(public_evidence(ROW,out,enabled=True),[])
        clear={'source':'Every Noise at Once','publication_approved':True,'basis_url':'https://example.org/permission'}
        self.assertEqual(public_evidence(ROW,out,enabled=True,clearance=clear),[])
        self.assertEqual(len(public_evidence(dict(ROW,title='Future album'),out,enabled=True,clearance=clear,verified_bindings=bindings)),2)
        self.assertEqual(public_evidence(dict(ROW,artist='Different'),out,enabled=True,clearance=clear,verified_bindings=bindings),[])
        again,rep=refresh(bindings,out,enabled=True,now=NOW+timedelta(days=1),fetch=lambda _:self.fail('early retry'))
        self.assertEqual(rep['requested'],0);self.assertEqual(again,out)
        failed,rep=refresh(bindings,out,enabled=True,now=NOW+timedelta(days=181),fetch=lambda _:(_ for _ in ()).throw(OSError()))
        self.assertEqual(rep['failure'],'OSError');self.assertEqual(failed['artists'],out['artists'])
        self.assertEqual(purge(failed),empty)
        negative,rep=refresh(bindings,out,enabled=True,now=NOW+timedelta(days=181),fetch=lambda _:{SPOTIFY:[]})
        self.assertEqual(negative['artists'],out['artists']);self.assertEqual(rep['unresolved'],1)
        _,rep=refresh(bindings,negative,enabled=True,now=NOW+timedelta(days=182),fetch=lambda _:self.fail('negative retried'))
        self.assertEqual(rep['requested'],0)

    def test_malformed_batch_does_not_leave_partial_facts(self):
        cache={'schema_version':1,'artists':{}}
        out,report=refresh(wikidata_bindings([ROW],WIKI,ENTITY_DATA),cache,enabled=True,now=NOW,fetch=lambda _:{SPOTIFY:'rock'})
        self.assertEqual(report['failure'],'ValueError');self.assertEqual(out['artists'],{})

    def test_maintenance_batches_identity_and_reuses_persistent_artist_fact(self):
        empty={'schema_version':1,'artists':{}}
        out,report=maintain([ROW],WIKI,empty,enabled=True,now=NOW,
                            fetch_wiki=lambda _: {'entities':ENTITY_DATA},
                            fetch_genres=lambda _: {SPOTIFY:['rock']})
        self.assertEqual(report['identity_matched'],1)
        self.assertEqual(report['genre']['matched'],1)
        future=dict(ROW,title='Future album')
        later,report=maintain([future],WIKI,out,enabled=True,now=NOW+timedelta(days=1),
                              fetch_wiki=lambda _:self.fail('identity retried'),
                              fetch_genres=lambda _:self.fail('genre retried'))
        self.assertEqual(later,out);self.assertEqual(report['genre']['requested'],0)
        self.assertEqual(purge(later),empty)

    def test_projection_is_disabled_until_cleared_and_keeps_other_genres(self):
        from preview.build_preview import public_metadata, reject_metadata_loss
        binding=wikidata_bindings([ROW],WIKI,ENTITY_DATA)
        cache,_=refresh(binding,{'schema_version':1,'artists':{}},enabled=True,now=NOW,
                        fetch=lambda _:{SPOTIFY:['swedish melodic death metal']})
        release=dict(ROW,evidence=[],genre_classifications=[],artwork=[])
        configuration={'enabled':True,'cache':cache,'bindings':binding}
        self.assertEqual(public_metadata(release,every_noise=configuration)['genres'],[])
        configuration['clearance']={'source':'Every Noise at Once','publication_approved':True,'basis_url':'https://example.org/permission'}
        result=public_metadata(release,every_noise=configuration)
        self.assertEqual(result['genres'],['metal'])
        self.assertEqual(result['genre_sources'][0]['provider'],'Every Noise at Once')
        self.assertEqual(public_metadata(release,every_noise={**configuration,'enabled':False})['genres'],[])
        independent=public_metadata(release,wikidata_cache={**WIKI,'artists':{MBID:{'status':'matched','entity':ENTITY,'labels':['rock']}}},every_noise=configuration)
        self.assertEqual(independent['genres'],['metal','rock'])
        self.assertEqual(independent['genre_sources'][0]['exclusive_genres'],['metal'])
        old=dict(independent,id='one'); new=dict(old,genres=['rock'],genre_sources=[])
        with self.assertRaises(ValueError):reject_metadata_loss([new],[old])
        reject_metadata_loss([new],[old],purged_genre_sources=['Every Noise at Once'])
        with self.assertRaises(ValueError):reject_metadata_loss([dict(new,genres=[])],[old],purged_genre_sources=['Every Noise at Once'])

    def test_conflicting_names_block_all_provider_requests_and_reuse(self):
        empty={'schema_version':1,'artists':{}}
        cache,_=maintain([ROW],WIKI,empty,enabled=True,now=NOW,
                         fetch_wiki=lambda _: {'entities':ENTITY_DATA},
                         fetch_genres=lambda _: {SPOTIFY:['rock']})
        rows=[ROW,dict(ROW,artist='Different'),ROW]
        def unexpected(_): self.fail('conflicting identity must not query a provider')
        for existing in (empty, cache):
            with self.subTest(cached=bool(existing['artists'])):
                out,report=maintain(rows,WIKI,existing,enabled=True,
                                    now=NOW+timedelta(days=181),
                                    fetch_wiki=unexpected,fetch_mb=unexpected,
                                    fetch_genres=unexpected)
                self.assertEqual(report['identity_requests'],0)
                self.assertNotIn('musicbrainz_requests',report)
                self.assertEqual(report['genre']['requested'],0)
                self.assertEqual(out['artists'],existing['artists'])

    def test_musicbrainz_fallback_and_shared_provider_backoff(self):
        empty={'schema_version':1,'artists':{}}
        wiki={'artists':{}}
        response={'id':MBID,'name':'Example','relations':[{'type':'free streaming','url':{'resource':'https://open.spotify.com/artist/'+SPOTIFY}}]}
        out,report=maintain([ROW],wiki,empty,enabled=True,now=NOW,fetch_mb=lambda _:response,
                            fetch_genres=lambda _:{SPOTIFY:['jazz']})
        self.assertEqual(report['musicbrainz_requests'],1)
        self.assertEqual(out['artists'][MBID]['labels'],['jazz'])
        blocked=dict(wiki,discogs_core_backoff_until=(NOW+timedelta(hours=1)).isoformat())
        _,report=maintain([ROW],blocked,empty,enabled=True,now=NOW,
                          fetch_mb=lambda _:self.fail('backoff ignored'),fetch_genres=lambda _:self.fail('unexpected request'))
        self.assertNotIn('musicbrainz_requests',report)

if __name__=='__main__':unittest.main()
