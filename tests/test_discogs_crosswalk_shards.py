import gzip
from hashlib import sha256
import json
from datetime import datetime, timezone
from copy import deepcopy
import unittest
from unittest.mock import patch
from engine.discogs_crosswalk_shards import bucket, hydrate, extract
from engine.discogs_genre import core_evidence

class CrosswalkShardTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,26,tzinfo=timezone.utc);self.id='11111111-1111-4111-8111-111111111111';self.other='22222222-2222-4222-8222-222222222222'
        self.row={'artist':'Alpha','artist_ids':[self.id],'candidate_dates':['2027-01-01']};self.cache={'schema_version':1,'artists':{}}
        self.master={'id':10,'artist_id':9,'title':'Old','year':'2020','genres':['Rock'],'styles':['Punk']}
        self.index={'schema_version':1,'dataset_date':'20261201','dataset_sha256':'4'*64,'candidates':{'alpha':[self.master]}}
        self.pointer={'schema_version':1,'dataset_date':'20261201','dataset_sha256':'5'*64,'tag':'discogs-artist-links-v1-20261201-'+'5'*12,'manifest_sha256':'6'*64}
        self.state={'schema_version':1,'dataset_sha256':'5'*64,'attempted':{},'retry_after':None};self.data={};self.manifest={'schema_version':1,'dataset_date':'20261201','dataset_sha256':'5'*64,'shards':[]}
        for i in range(16):
            lines=([self.id,'Alpha',9],) if bucket(self.id)==i else ()
            raw=gzip.compress(b''.join((json.dumps(x)+'\n').encode() for x in lines));name=f'artist-links-20261201-{i:02x}.jsonl.gz';self.data[name]=raw;self.manifest['shards'].append({'bucket':i,'name':name,'sha256':sha256(raw).hexdigest(),'size':len(raw),'records':len(lines)})
    def assets(self,*a,**kw):return self.manifest,lambda name,limit:self.data[name]
    def test_new_artist_inherits_and_subsequent_refresh_needs_no_transport(self):
        with patch('engine.discogs_crosswalk_shards._assets',self.assets):
            out,state,report=hydrate(self.cache,self.index,self.pointer,[self.row],self.state,None,now=self.now)
        self.assertEqual(report['matched'],1);self.assertEqual(core_evidence(self.row,out)['genres'],['punk'])
        future=dict(self.row,candidate_dates=['2029-01-01']);self.assertEqual(core_evidence(future,out)['genres'],['punk'])
        with patch('engine.discogs_crosswalk_shards._assets',side_effect=AssertionError('repeated download')):
            again,state,report=hydrate(out,self.index,self.pointer,[future],state,None,now=self.now)
        self.assertEqual(report['status'],'current');self.assertEqual(again,out)
    def test_wrong_name_and_conflicting_identifier_rejected(self):
        with patch('engine.discogs_crosswalk_shards._assets',self.assets):
            out,_,report=hydrate(self.cache,self.index,self.pointer,[dict(self.row,artist='Different')],self.state,None,now=self.now)
        self.assertEqual(report['matched'],0)
        existing=deepcopy(self.cache);existing['discogs_release_genres']={self.id:{'identity_name':'Alpha','discogs_artist_id':99,'checked_at':self.now.isoformat(),'dataset_date':'20261201','dataset_sha256':'5'*64,'musicbrainz_snapshot':'20261215-002756','records':[]}}
        with patch('engine.discogs_crosswalk_shards._assets',self.assets):
            out,_,report=hydrate(existing,self.index,self.pointer,[self.row],self.state,None,now=self.now)
        self.assertEqual(report['matched'],0)
    def test_failure_does_not_mutate_cache_and_retry_can_succeed(self):
        original=deepcopy(self.cache)
        with patch('engine.discogs_crosswalk_shards._assets',side_effect=OSError('unavailable')):
            with self.assertRaises(OSError):hydrate(self.cache,self.index,self.pointer,[self.row],self.state,None,now=self.now)
        self.assertEqual(self.cache,original);self.assertEqual(self.state['attempted'],{})
        with patch('engine.discogs_crosswalk_shards._assets',self.assets):
            out,_,report=hydrate(self.cache,self.index,self.pointer,[self.row],self.state,None,now=self.now)
        self.assertEqual(report['matched'],1)
    def test_negative_is_reused_until_snapshot_or_name_changes(self):
        missing=dict(self.row,artist_ids=[self.other])
        with patch('engine.discogs_crosswalk_shards._assets',self.assets):
            out,state,report=hydrate(self.cache,self.index,self.pointer,[missing],self.state,None,now=self.now)
        self.assertEqual(report['matched'],0)
        with patch('engine.discogs_crosswalk_shards._assets',side_effect=AssertionError('repeated negative')):
            _,_,report=hydrate(out,self.index,self.pointer,[missing],state,None,now=self.now.replace(year=2028))
        self.assertEqual(report['status'],'current')
    def test_corruption_rejected(self):
        i=bucket(self.id);name=self.manifest['shards'][i]['name']
        with self.assertRaises(ValueError):extract(self.data[name]+b'x',self.manifest,i,[self.id])

if __name__=='__main__':unittest.main()
