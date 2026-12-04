import unittest
from engine.shadow_all import run
class ShadowTests(unittest.TestCase):
    def source(self,name,url):
        return {"name":name,"status":"adapter_tested","audit":{"permission_confirmed":True,"references":["https://example.org"],"date":"2026-12-04","endpoint":url,"cost":0},"feeds":[{"group":"test","url":url}]}
    def test_isolation(self):
        def read(url):
            if url.endswith("/a"): raise TimeoutError("test")
            return "<rss><channel><item><title>News</title><link>https://example.org/story</link></item></channel></rss>"
        r=run([self.source("a","https://example.org/a"),self.source("b","https://example.org/b"),{"name":"c","status":"manual_only"}],read=read,pause=lambda _:None)
        self.assertEqual(r["a"]["status"],"failed")
        self.assertEqual(r["b"]["status"],"complete")
        self.assertEqual(r["c"]["status"],"not_qualified")
