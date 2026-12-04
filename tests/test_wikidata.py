import unittest
from engine.wikidata import discover,parse,query

class WikidataTests(unittest.TestCase):
    def binding(self,day="2027-01-15",artist="Q2",precision="11"):
        return {k:{"value":v} for k,v in {"album":"http://www.wikidata.org/entity/Q1","albumLabel":"Album","artist":"http://www.wikidata.org/entity/"+artist,"artistLabel":artist+" artist","date":day+"T00:00:00Z","precision":precision}.items()}
    def test_conflict(self):
        r,=parse({"results":{"bindings":[self.binding(),self.binding("2027-02-15","Q3")]}})
        self.assertIsNone(r["date"])
        self.assertEqual(len(r["artist_ids"]),2)
    def test_precision(self):
        self.assertEqual(parse({"results":{"bindings":[self.binding(precision="9")]}}),[])
    def test_bounded(self):
        self.assertIn("LIMIT 500",query("2026-12-04","2027-01-01"))
        r=discover("2026-12-04","2027-12-31",user_agent="Test",limit=1,fetch=lambda _:{"results":{"bindings":[self.binding()]}})
        self.assertEqual(r["status"],"partial")
    def test_failure(self):
        self.assertEqual(discover("2026-12-04","2027-12-31",user_agent="Test",fetch=lambda _: {})["status"],"failed")
