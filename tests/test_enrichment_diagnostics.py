import unittest
from engine.enrichment_diagnostics import report


class EnrichmentDiagnosticsTests(unittest.TestCase):
    def test_outcomes_and_index_use_distinct_artists(self):
        rows = [dict(id="a", artist="Example Band", genres=[], artist_url=None, album_url=None, artwork_url=None),
                dict(id="b", artist="Example Band", genres=["rock"], artist_url="https://archive.electriceyerock.com/artist/example/", album_url=None, artwork_url=None),
                dict(id="c", artist="Other Artist", genres=[], artist_url=None, album_url=None, artwork_url=None)]
        eye = {"artists": [dict(name="Example Band", slug="example", has_direct_articles=True)]}
        apple = {"direct_attempts": {"a": {"status": "absent"}}, "failures": {"c": {}}}
        data = report(rows, eye, apple, {})
        self.assertEqual(data["index_present_artists"], 1)
        self.assertEqual(data["index_linked_artists"], 1)
        self.assertEqual(data["apple_album_outcomes"], {"not_attempted": 2, "not_found": 1})
        self.assertEqual(data["coverage"]["genres"], 1)
