import unittest
from engine.source_batch import run_batch
class BatchTests(unittest.TestCase):
    def source(self,name,**kw):
        s={"name":name,"status":"adapter_tested","adapter":"test","audit":{"permission_confirmed":True,"references":["https://example.org"],"date":"2026-12-04","endpoint":"https://example.org","cost":0}}
        s.update(kw)
        return s
    def test_failure_does_not_stop_batch(self):
        def adapter(s):
            if s["name"]=="a": raise TimeoutError("test")
            return {"status":"complete","rows":[{}]}
        r=run_batch([self.source("a"),self.source("b"),self.source("c",status="manual_only")],{"test":adapter})
        self.assertEqual(r["attempted"],2)
        self.assertEqual(r["sources"]["a"]["status"],"failed")
        self.assertEqual(r["sources"]["b"]["status"],"complete")
        self.assertEqual(r["sources"]["c"]["status"],"not_qualified")
    def test_budget(self):
        r=run_batch([self.source("a"),self.source("b")],{"test":lambda s:{"status":"complete","rows":[]}},max_sources=1)
        self.assertEqual(r["sources"]["b"]["status"],"deferred")
