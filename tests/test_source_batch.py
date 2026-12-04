import unittest
from engine.source_batch import run_batch
class BatchTests(unittest.TestCase):
    def source(self,name,**kw):
        s={"name":name,"status":"adapter_tested","adapter":"test","audit":{"permission_confirmed":True,"references":["https://example.org"],"date":"2026-12-04","endpoint":"https://example.org","cost":0}}
        s.update(kw)
        return s
    def row(self,provider="b"):
        return {"provider":provider,"source":provider,"source_id":"one",
                "artist":"Artist","title":"Album","release_type":"album",
                "date":"2027-01-15","date_precision":"day","territory":"unknown",
                "source_url":"https://example.org/album","observed_at":"2026-12-04T00:00:00+00:00",
                "evidence_type":"test","verification":"candidate"}
    def test_failure_does_not_stop_batch(self):
        def adapter(s):
            if s["name"]=="a": raise TimeoutError("test")
            return {"status":"complete","rows":[self.row(s["name"])]}
        r=run_batch([self.source("a"),self.source("b"),self.source("c",status="manual_only")],{"test":adapter})
        self.assertEqual(r["attempted"],2)
        self.assertEqual(r["sources"]["a"]["status"],"failed")
        self.assertEqual(r["sources"]["b"]["status"],"complete")
        self.assertEqual(r["sources"]["c"]["status"],"not_qualified")
    def test_budget(self):
        r=run_batch([self.source("a"),self.source("b")],{"test":lambda s:{"status":"complete","rows":[]}},max_sources=1)
        self.assertEqual(r["sources"]["b"]["status"],"deferred")
    def test_malformed_candidate_fails_source(self):
        r=run_batch([self.source("a")],{"test":lambda s:{"status":"complete","rows":[{}]}})
        self.assertEqual(r["sources"]["a"]["status"],"failed")
        self.assertIn("Invalid normalized candidate",r["sources"]["a"]["error"])
    def test_naive_observation_timestamp_fails_source(self):
        row=self.row("a")
        row["observed_at"]="2026-12-04T00:00:00"
        r=run_batch([self.source("a")],{"test":lambda s:{"status":"complete","rows":[row]}})
        self.assertEqual(r["sources"]["a"]["status"],"failed")
    def test_deadline_defers_without_attempt(self):
        r=run_batch([self.source("a")],{"test":lambda s:{"status":"complete","rows":[]}},should_defer=lambda:True)
        self.assertEqual(r["attempted"],0)
        self.assertEqual(r["sources"]["a"]["status"],"deferred")
