import unittest
from engine.pipeline import evaluate,research_reasons

class PipelineTests(unittest.TestCase):
    def test_discovery_is_not_verification(self):
        r=evaluate({"artist":"Artist","title":"Album","date":"2027-01-15","release_type":"album"})
        self.assertEqual(r["selection"],"research")
        self.assertIsNone(r["verified_date"])
        self.assertIn("genre_unresolved",research_reasons(r))
    def test_complete_evidence(self):
        url="https://example.org/release"
        r=evaluate({"artist":"Artist","title":"Album","release_type":"album"},
            dates=[{"kind":"official_release","date":"2027-01-15","origin_id":"label","source_url":url,"territory":"worldwide","authority":"primary"}],
            styles=[{"label":"jazz-funk","scope":"album","audited":True,"source_url":url}],
            editorial=[{"category":c,"strength":1,"audited":True,"source_url":url} for c in ("career","critical","scope")])
        self.assertEqual(r["selection"],"selected")
        self.assertEqual(r["genres"],["funk","jazz"])
        self.assertEqual(research_reasons(r),[])
