import gzip
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from engine.discogs_shards import build,bucket,extract,hydrate,validate_pointer,eligible_releases

class DiscogsShardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.dump=self.root/'dump.gz'
        xml=b'''<masters><master id="4"><artists><artist><id>9</id><name>Alpha</name></artist></artists><title>One</title><year>2021</year><genres><genre>Rock</genre></genres></master><master id="5"><artists><artist><id>8</id><name>Beta</name></artist></artists><title>Two</title><year>2022</year><styles><style>Jazz</style></styles></master><master id="6"><artists><artist><id>9</id><name>Alpha</name></artist><artist><id>8</id><name>Beta</name></artist></artists><title>Duet</title><year>2021</year></master></masters>'''
        with gzip.open(self.dump,'wb') as f:f.write(xml)
        self.digest=sha256(self.dump.read_bytes()).hexdigest();self.manifest=build(self.dump,self.digest,'20261201',self.root/'shards')
    def test_selective_index_and_negative_lookup(self):
        n=bucket('Alpha');data=(self.root/'shards'/self.manifest['shards'][n]['name']).read_bytes()
        found=extract(data,self.manifest,n,['Alpha']);self.assertEqual(found['alpha'][0]['title'],'One');self.assertEqual(len(found['alpha']),1)
        # Every absent name in a fetched shard becomes an explicit empty result.
        names=['Unlisted '+str(i) for i in range(100) if bucket('Unlisted '+str(i))==n]
        if names:self.assertEqual(extract(data,self.manifest,n,names)[names[0].lower()],[])
        with self.assertRaises(ValueError):extract(data+b'x',self.manifest,n,['Alpha'])
    def test_unusable_title_is_not_treated_as_usable_master(self):
        data='<masters><master id="7"><artists><artist><id>9</id><name>Alpha</name></artist></artists><title>💜</title><year>2021</year><genres><genre>Rock</genre></genres></master></masters>'.encode()
        path=self.root/'emoji.gz'
        with gzip.open(path,'wb') as f:f.write(data)
        manifest=build(path,sha256(path.read_bytes()).hexdigest(),'20261201',self.root/'emoji-shards');n=bucket('Alpha')
        found=extract((self.root/'emoji-shards'/manifest['shards'][n]['name']).read_bytes(),manifest,n,['Alpha'])
        self.assertEqual(found['alpha'],[])
    def test_only_unclassified_or_new_upcoming_releases_are_hydrated(self):
        public={'releases':[{'id':'classified','genres':['rock']},{'id':'unclassified','genres':[]}]}
        export={'releases':[{'id':'classified','status':'candidate','candidate_dates':['2027-01-01']},{'id':'unclassified','status':'candidate','candidate_dates':['2027-01-01']},{'id':'new','status':'candidate','candidate_dates':['2027-01-02']},{'id':'old','status':'candidate','candidate_dates':['2026-01-01']}]}
        self.assertEqual([x['id'] for x in eligible_releases(public,export,'2026-12-24')],['unclassified','new'])
    def test_wrong_source_checksum_fails(self):
        with self.assertRaises(ValueError):build(self.dump,'f'*64,'20261201',self.root/'wrong')
    def test_pointer_requires_content_addressed_source(self):
        p={'schema_version':1,'dataset_date':'20261201','dataset_sha256':self.digest,'tag':'discogs-masters-v1-20261201-'+self.digest[:12],'manifest_sha256':'a'*64}
        self.assertEqual(validate_pointer(p),p)
        with self.assertRaises(ValueError):validate_pointer(dict(p,tag='untrusted'))
    def test_hydration_reuses_index_and_rejects_mismatched_generation(self):
        index={'schema_version':1,'dataset_date':'20261201','dataset_sha256':self.digest,'candidates':{'alpha':[]}}
        p={'schema_version':1,'dataset_date':'20261201','dataset_sha256':self.digest,'tag':'discogs-masters-v1-20261201-'+self.digest[:12],'manifest_sha256':'a'*64}
        out,report=hydrate(index,p,[{'artist':'Alpha','candidate_dates':['2027-01-01']}],None)
        self.assertIs(out,index);self.assertEqual(report['shards'],0)
        with self.assertRaises(ValueError):hydrate(index,dict(p,dataset_date='20261101',tag='discogs-masters-v1-20261101-'+self.digest[:12]),[],None)

    def test_private_transport_publish_hydrate_and_corruption(self):
        from urllib.parse import urlsplit,parse_qs
        from engine.discogs_shards import publish
        class Fake:
            repo='owner/private'
            def __init__(self):self.assets={};self.release=None
            def _require_private(self):pass
            def _url(self,path):return 'https://api.github.com/repos/'+self.repo+path
            def _json(self,method,path,value=None):
                if method=='POST':self.release={'id':1,'tag_name':value['tag_name'],'draft':True};return self.release.copy()
                if method=='PATCH':self.release['draft']=False;return self.release.copy()
                if method=='GET':
                    if self.release is None:raise FileNotFoundError('missing')
                    return {**self.release,'assets':[{'name':name,'id':aid} for name,(aid,_) in self.assets.items()]}
                raise AssertionError(method)
            def _request(self,method,url,*,data=None,**kwargs):
                if method=='POST':
                    name=parse_qs(urlsplit(url).query)['name'][0];aid=len(self.assets)+1;self.assets[name]=(aid,data)
                    return json.dumps({'name':name,'id':aid,'state':'uploaded','size':len(data)}).encode()
                aid=int(url.rsplit('/',1)[1]);return next(data for _,(i,data) in self.assets.items() if i==aid)
        remote=Fake();pointer=publish(remote,self.root/'shards',self.manifest);self.assertEqual(publish(remote,self.root/'shards',self.manifest),pointer)
        index={'schema_version':1,'dataset_date':'20261201','dataset_sha256':self.digest,'candidates':{}}
        rows=[{'artist':'Alpha','candidate_dates':['2027-01-01']},{'artist':'Beta','candidate_dates':['2027-01-02']}]
        updated,report=hydrate(index,pointer,rows,remote,budget=16)
        self.assertEqual(report['found'],2);self.assertEqual(updated['candidates']['alpha'][0]['title'],'One');self.assertEqual(index['candidates'],{})
        unseen=[{'artist':'Previously Unindexed','candidate_dates':['2027-02-01']}]
        added,report=hydrate(updated,pointer,unseen,remote,budget=1)
        self.assertIn('previously unindexed',added['candidates']);self.assertEqual(added['candidates']['previously unindexed'],[])
        _,again=hydrate(added,pointer,unseen,None,budget=1);self.assertEqual(again['shards'],0)
        uid='11111111-1111-4111-8111-111111111111'
        crosswalk={'discogs_core':{uid:{'identity_name':'Alpha','discogs_artist_id':9,'checked_at':'2026-12-24T00:00:00+00:00','dataset_date':'20261201','dataset_sha256':self.digest,'masters':[],'identity_url':'https://musicbrainz.org/artist/'+uid,'relationship_url':'https://www.discogs.com/artist/9'}}}
        variants,report=hydrate(updated,pointer,[dict(rows[0],artist_ids=[uid])],remote,budget=16,genre_cache=crosswalk)
        self.assertEqual(report['names'],3)
        self.assertEqual(variants['candidates']['alpha 2'],[])
        _,report=hydrate(variants,pointer,[dict(rows[0],artist_ids=[uid])],None,budget=16,genre_cache=crosswalk)
        self.assertEqual(report['shards'],0)
        name=self.manifest['shards'][bucket('Alpha')]['name'];aid,data=remote.assets[name];remote.assets[name]=(aid,data+b'bad')
        with self.assertRaises(ValueError):hydrate(index,pointer,rows,remote,budget=16)
        self.assertEqual(index['candidates'],{})
