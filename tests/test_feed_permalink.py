import unittest
from engine.feeds import parse_feed
class PermalinkTests(unittest.TestCase):
    def test_permalink(self):
        r=parse_feed("<rss><channel><item><title>News</title><guid>https://example.org/news</guid></item></channel></rss>","https://example.org/feed")
        self.assertEqual(len(r["rows"]),1)
    def test_opaque_guid(self):
        r=parse_feed('<rss><channel><item><title>News</title><guid isPermaLink="false">https://example.org/news</guid></item></channel></rss>',"https://example.org/feed")
        self.assertEqual(len(r["rows"]),0)
