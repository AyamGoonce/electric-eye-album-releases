import unittest
from copy import deepcopy
from engine.electric_eye_sync import reconcile, refresh

class ElectricEyeSyncTests(unittest.TestCase):
    def setUp(self):
        self.old={'schema_version':1,'source_revision':'a'*40,'index_revision':'b'*40,'artists':[{'name':'Example','slug':'example','musicbrainz_id':'id','identity_bridge':{'musicbrainz_id':'id','method':'reviewed'}}], 'identity_attempts':{'id':{'status':'verified'}},'payload_identity_attempts':{'id':{'status':'verified'}}}
        self.new={'schema_version':1,'source_revision':'c'*40,'index_revision':'d'*40,'artists':[{'name':'Example','slug':'example','musicbrainz_id':None},{'name':'New','slug':'new','musicbrainz_id':None}]}
    def test_retains_reviewed_bridge_and_attempts(self):
        out=reconcile(self.old,self.new)
        self.assertEqual(out['artists'][0]['musicbrainz_id'],'id');self.assertEqual(out['artists'][0]['identity_bridge'],self.old['artists'][0]['identity_bridge'])
        self.assertEqual(out['identity_attempts'],self.old['identity_attempts']);self.assertEqual(out['payload_identity_attempts'],self.old['payload_identity_attempts'])
        self.assertIsNone(self.new['artists'][0]['musicbrainz_id'])
    def test_conflict_missing_bridge_and_truncated_index_fail(self):
        bad=deepcopy(self.new);bad['artists'][0]['musicbrainz_id']='different'
        with self.assertRaises(ValueError):reconcile(self.old,bad)
        bad=deepcopy(self.new);bad['artists'][0]['slug']='renamed'
        with self.assertRaises(ValueError):reconcile(self.old,bad)
        bad=deepcopy(self.new);bad['artists']=[]
        with self.assertRaises(ValueError):reconcile(self.old,bad)
    def test_unchanged_source_does_not_fetch(self):
        result,report=refresh(self.old,refs=lambda:('a'*40,'b'*40),read=lambda *_:self.fail('unexpected fetch'))
        self.assertIs(result,self.old);self.assertEqual(report['status'],'unchanged')
    def test_fetch_failure_keeps_original_untouched(self):
        saved=deepcopy(self.old)
        def fail(*_):raise OSError('provider unavailable')
        with self.assertRaises(OSError):refresh(self.old,refs=lambda:('c'*40,'d'*40),read=fail)
        self.assertEqual(self.old,saved)

    def test_published_payload_bridge_must_remain_attached(self):
        old=deepcopy(self.old);new=deepcopy(self.new)
        old['artists'][0]['identity_bridge']={'musicbrainz_id':'id','method':'published_apple_payload','source':'https://github.com/AyamGoonce/electric-eye-concert-calendar/blob/'+'b'*40+'/proof/apple-payload-123.js'}
        new['artists'][0].update(article_ids=['123'],all_articles_direct=True)
        self.assertEqual(reconcile(old,new)['artists'][0]['musicbrainz_id'],'id')
        new['artists'][0]['article_ids']=[]
        with self.assertRaises(ValueError):reconcile(old,new)
