import unittest
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from engine.open_genre_sources import refresh,evidence,validate

ID='11111111-1111-4111-8111-111111111111'; Q='https://www.wikidata.org/entity/Q123'; NOW=datetime(2026,12,26,tzinfo=timezone.utc)
ROW={'artist':'Example','artist_ids':[ID]}; CACHE={'schema_version':1,'artists':{ID:{'status':'matched','entity':Q,'labels':[],'checked_at':NOW.isoformat()}}}
def cell(value):return {'value':value}
class OpenGenreTests(unittest.TestCase):
 def test_dbpedia_batch_and_identity(self):
  data={'results':{'bindings':[{'entity':cell(Q.replace('https','http')),'resource':cell('http://dbpedia.org/resource/Example'),'label':cell('Jazz')}]}}
  out,r=refresh([ROW],CACHE,'dbpedia',now=NOW,fetch=lambda _:data)
  self.assertEqual(r['matched'],1);self.assertEqual(evidence(ROW,out,'dbpedia'),['jazz']);validate(out['dbpedia_artist_genres'])
  self.assertEqual(evidence(dict(ROW,artist='Other'),out,'dbpedia'),[])
  again,r=refresh([ROW],out,'dbpedia',now=NOW+timedelta(days=1),fetch=lambda _:self.fail('repeated'))
  self.assertEqual(r['requests'],0);self.assertEqual(out,again)
 def test_provider_failure_preserves_facts(self):
  out,r=refresh([ROW],CACHE,'dbpedia',now=NOW,fetch=lambda _:(_ for _ in ()).throw(OSError()))
  self.assertEqual(r['failure'],'OSError');self.assertEqual(out['artists'],CACHE['artists'])
  _,r=refresh([ROW],out,'dbpedia',now=NOW+timedelta(minutes=1),fetch=lambda _:self.fail('backoff'))
  self.assertEqual(r['requests'],0)
 def test_emk_verified_id_only(self):
  c=dict(CACHE,discogs_core={ID:{'identity_name':'Example','discogs_artist_id':42}})
  data={'num_rows_total':1,'rows':[{'row':{'source':'discogs','discogs_artist_id':'42','primary_genres':'Deep House, Jazz'}}]}
  out,r=refresh([ROW],c,'emk',now=NOW,fetch=lambda _:data)
  self.assertEqual(r['matched'],1);self.assertEqual(evidence(ROW,out,'emk'),['electronic','jazz'])
  self.assertEqual(evidence(dict(ROW,artist='Impostor'),out,'emk'),[])
  data['rows'][0]['row']['discogs_artist_id']='99'
  _,r=refresh([ROW],c,'emk',now=NOW,fetch=lambda _:data);self.assertEqual(r['rejected'],1)
 def test_emk_keeps_earlier_match_when_later_request_fails(self):
  other='22222222-2222-4222-8222-222222222222'
  c=dict(CACHE,discogs_core={ID:{'identity_name':'Example','discogs_artist_id':42},other:{'identity_name':'Second','discogs_artist_id':43}})
  calls=[]
  def get(_):
   calls.append(1)
   if len(calls)>1:raise OSError('unavailable')
   return {'num_rows_total':1,'rows':[{'row':{'source':'discogs','discogs_artist_id':'42','primary_genres':'Deep House'}}]}
  out,r=refresh([ROW,{'artist':'Second','artist_ids':[other]}],c,'emk',now=NOW,budget=2,fetch=get)
  self.assertEqual(r['failure'],'OSError');self.assertEqual(evidence(ROW,out,'emk'),['electronic'])
  self.assertEqual(r['matched'],1)
 def test_projection_preserves_prior_genres_and_source_attribution(self):
  from preview.build_preview import public_metadata
  data={'results':{'bindings':[{'entity':cell(Q.replace('https','http')),'resource':cell('http://dbpedia.org/resource/Example'),'label':cell('Jazz')}]}}
  cache=deepcopy(CACHE);cache['artists'][ID]['labels']=['rock']
  out,_=refresh([ROW],cache,'dbpedia',now=NOW,fetch=lambda _:data)
  result=public_metadata(dict(ROW,artwork=[],evidence=[],genre_classifications=[]),wikidata_cache=out)
  self.assertEqual(result['genres'],['jazz','rock']);self.assertEqual(result['genre_sources'][0]['licence'],'CC BY-SA 3.0')
  self.assertIn('action=history',result['genre_sources'][0]['attribution_url'])
 def test_dbpedia_rejects_point_north_points_north_collision(self):
  row=dict(ROW,artist='Point North')
  data={'results':{'bindings':[{'entity':cell(Q.replace('https','http')),'resource':cell('http://dbpedia.org/resource/Points_North'),'label':cell('Rock')}]}}
  out,r=refresh([row],CACHE,'dbpedia',now=NOW,fetch=lambda _:data)
  self.assertEqual(r['matched'],0);self.assertEqual(evidence(row,out,'dbpedia'),[])
  out['dbpedia_artist_genres'][ID].update(status='matched',labels=['rock'])
  self.assertEqual(evidence(row,out,'dbpedia'),[])
 def test_dbpedia_accepts_exact_name_with_disambiguation(self):
  row=dict(ROW,artist='Ralph')
  data={'results':{'bindings':[{'entity':cell(Q.replace('https','http')),'resource':cell('http://dbpedia.org/resource/Ralph_(singer)'),'label':cell('Pop')}]}}
  out,r=refresh([row],CACHE,'dbpedia',now=NOW,fetch=lambda _:data)
  self.assertEqual(r['matched'],1);self.assertEqual(evidence(row,out,'dbpedia'),['pop'])
 def test_dbpedia_album_requires_verified_album_and_artist(self):
  from preview.build_preview import public_metadata
  group='22222222-2222-4222-8222-222222222222';album='https://www.wikidata.org/entity/Q456'
  row=dict(ROW,title='Album',release_group_id=group,evidence=[],genre_classifications=[],artwork=[])
  cache=deepcopy(CACHE);cache['wikipedia_album_facts']={group:{'entity':album,'identity_name':'Album','wikidata_name':'Album','artist_entity':Q,'artist_name':'Example','artist_wikidata_name':'Example'}}
  data={'results':{'bindings':[{'entity':cell(album.replace('https','http')),'resource':cell('http://dbpedia.org/resource/Album'),'label':cell('Jazz')}]}}
  out,r=refresh([row],cache,'dbpedia_album',now=NOW,fetch=lambda _:data)
  self.assertEqual(r['matched'],1);self.assertEqual(evidence(row,out,'dbpedia_album'),['jazz'])
  result=public_metadata(row,wikidata_cache=out);self.assertEqual(result['genre_scope'],'album');self.assertEqual(result['genres'],['jazz'])
  self.assertEqual(evidence(dict(row,title='Other'),out,'dbpedia_album'),[])
