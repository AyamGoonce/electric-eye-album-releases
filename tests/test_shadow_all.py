import unittest
from engine.shadow_all import run
class ShadowTests(unittest.TestCase):
    def source(self,name,url):
        return {"name":name,"url":"https://example.org/"+name,"status":"adapter_tested","enabled":False,"adapter":"rss","audit":{"permission_confirmed":True,"references":["https://example.org"],"date":"2026-12-04","endpoint":url,"cost":0},"feeds":[{"group":"test","url":url}]}
    def test_isolation(self):
        def read(url):
            if url.endswith("/a"): raise TimeoutError("test")
            return "<rss><channel><item><title>News</title><link>https://example.org/story</link></item></channel></rss>"
        r=run([self.source("a","https://example.org/a"),self.source("b","https://example.org/b"),{"name":"c","url":"https://example.org/c","status":"manual_only","enabled":False}],read=read,pause=lambda _:None)
        self.assertEqual(r["a"]["status"],"failed")
        self.assertEqual(r["b"]["status"],"complete")
        self.assertEqual(r["c"]["status"],"not_qualified")
    def test_dispatch_requires_adapter_not_provider_name(self):
        source=self.source("Not HeavyMusicGuide","https://example.org/releases.ics")
        source["adapter"]="ical"
        source.pop("feeds")
        payload="BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:one\nDTSTART;VALUE=DATE:20270115\nSUMMARY:Artist – Album\nEND:VEVENT\nEND:VCALENDAR"
        r=run([source],read=lambda _:payload,pause=lambda _:None)
        self.assertEqual(r[source["name"]]["status"],"complete")
        self.assertEqual(r[source["name"]]["rows"][0]["provider"],source["name"])
    def test_deadline_defers_source(self):
        r=run([self.source("a","https://example.org/a")],deadline=-1,pause=lambda _:None)
        self.assertEqual(r["a"]["status"],"deferred")
