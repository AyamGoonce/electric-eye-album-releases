import unittest
from datetime import datetime,timezone,timedelta
from engine.acousticbrainz_genre import aggregate,refresh,evidence,validate,refresh_historical,artist_evidence,validate_artists

A='11111111-1111-4111-8111-111111111111';G='22222222-2222-4222-8222-222222222222';R='33333333-3333-4333-8333-333333333333';RECS=['44444444-4444-4444-8444-44444444444'+str(i) for i in range(3)];NOW=datetime(2026,12,26,tzinfo=timezone.utc)
def credit():return [{'artist':{'id':A}}]
ROW={'artist':'Example','title':'Album','artist_ids':[A],'release_group_id':G,'edition':'original'}
GROUP={'id':G,'title':'Album','artist-credit':credit(),'releases':[{'id':R,'status':'Official'}]}
RELEASE={'id':R,'release-group':{'id':G},'artist-credit':credit(),'media':[{'tracks':[{'recording':{'id':x,'artist-credit':credit()}} for x in RECS]}]}
DATA={x:{'0':{'highlevel':{'genre_dortmund':{'value':'rock','probability':0.9}}}} for x in RECS}
class AcousticTests(unittest.TestCase):
 def test_consensus_and_identity(self):
  def mb(url):return GROUP if '/release-group/' in url else RELEASE
  out,report=refresh([ROW],{'schema_version':1,'artists':{}},now=NOW,fetch_mb=mb,fetch_ab=lambda _:DATA,pause=lambda _:None)
  self.assertEqual(report['matched'],1);self.assertEqual(evidence(ROW,out),['rock']);validate(out['acousticbrainz_album_genres'])
  self.assertEqual(evidence(dict(ROW,title='Other'),out),[])
  self.assertEqual(aggregate(RECS,{k:{'0':{'highlevel':{'genre_dortmund':{'value':'rock','probability':0.5}}}} for k in RECS}),[])
 def test_provider_failure_retains_evidence_and_backoff(self):
  out,r=refresh([ROW],{'schema_version':1,'artists':{}},now=NOW,fetch_mb=lambda _:(_ for _ in ()).throw(OSError()))
  self.assertEqual(r['failure'],'OSError')
  _,r=refresh([ROW],out,now=NOW+timedelta(minutes=1),fetch_mb=lambda _:self.fail('backoff ignored'))
  self.assertEqual(r['requests'],0)
 def test_historical_discography_reuses_artist_evidence_for_future_releases(self):
  historic=dict(GROUP,title='Earlier Album');browse={'release-groups':[{'id':G,'title':'Earlier Album','primary-type':'Album','first-release-date':'2020-01-01','artist-credit':credit()}]}
  def mb(url):return browse if '/release-group?' in url else historic if '/release-group/' in url else RELEASE
  out,report=refresh_historical([ROW],{'schema_version':1,'artists':{}},now=NOW,fetch_mb=mb,fetch_ab=lambda _:DATA,pause=lambda _:None)
  self.assertEqual(report['matched'],1);validate_artists(out['acousticbrainz_artist_genres'])
  self.assertEqual(artist_evidence(dict(ROW,title='New album'),out),['rock'])
  self.assertEqual(artist_evidence(dict(ROW,artist='Impostor'),out),[])
  _,again=refresh_historical([ROW],out,now=NOW+timedelta(days=1),fetch_mb=lambda _:self.fail('repeated'))
  self.assertEqual(again['requests'],0)
