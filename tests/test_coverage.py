import unittest
from engine.coverage import summarize

class CoverageTests(unittest.TestCase):
    def test_multi_genre_and_unselected(self):
        r=summarize([{"genres":["jazz","funk"],"assessment":"high"},{"genres":["jazz"]},{}],
                    {"source":{"status":"partial","rows":[{}],"error":"timeout"}})
        self.assertEqual(r["records"],3)
        self.assertEqual(r["unknown_genre"],1)
        self.assertEqual(r["discovered_by_genre"],{"funk":1,"jazz":2})
        self.assertEqual(r["high_assessment_by_genre"],{"funk":1,"jazz":1})
        self.assertEqual(r["sources"]["source"]["status"],"partial")
