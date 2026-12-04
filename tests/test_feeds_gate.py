import unittest
from engine.feeds import parse_feed
from engine.source_gate import can_collect

class FeedTests(unittest.TestCase):
    def test_rss_dates(self):
        r=parse_feed("<rss><channel><item><title>Album announcement</title><link>https://example.org/a</link><pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>","https://example.org")
        self.assertEqual(len(r["rows"]),1)
        self.assertIsNone(r["rows"][0]["release_date"])
        self.assertTrue(r["rows"][0]["announcement_date"])
    def test_atom(self):
        r=parse_feed('<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>one</id><title>Record</title><link href="/record"/><published>2026-12-04</published></entry></feed>',"https://example.org")
        self.assertEqual(r["rows"][0]["source_url"],"https://example.org/record")
    def test_wrong_document(self):
        with self.assertRaises(ValueError):
            parse_feed("<html/>","https://example.org")
    def test_exact_reviewed_entry_can_be_ignored_without_hiding_other_errors(self):
        payload=("<rss><channel>"
                 "<item><title></title><link>https://example.org/reviewed</link></item>"
                 "<item><title></title><link>https://example.org/unreviewed</link></item>"
                 "</channel></rss>")
        result=parse_feed(payload,"https://example.org/feed",
                          ignored_entry_urls=("https://example.org/reviewed",))
        self.assertEqual(result["ignored"],["https://example.org/reviewed"])
        self.assertEqual(result["errors"],["missing_announcement_identity"])
        self.assertEqual(result["status"],"partial")
    def test_entities(self):
        with self.assertRaises(ValueError):
            parse_feed('<!DOCTYPE rss><rss/>',"https://example.org")

class GateTests(unittest.TestCase):
    def test_permission_required(self):
        self.assertFalse(can_collect({"status":"adapter_tested"}))
    def test_shadow_only(self):
        s={"status":"adapter_tested","enabled":False,"audit":{"permission_confirmed":True,"references":["https://example.org"],"date":"2026-12-04","endpoint":"https://example.org/feed","cost":0}}
        self.assertTrue(can_collect(s))
        self.assertFalse(can_collect(s,shadow=False))
        self.assertFalse(can_collect(dict(s,status="manual_only")))
