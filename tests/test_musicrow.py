import unittest
from engine.musicrow import parse_monthly
class MusicRowTests(unittest.TestCase):
    def test_scoped_album_section(self):
        html="<h3>Single/Track Releases:</h3><p>December 4<br>A/Single</p><h3>Album/EP Releases:</h3><p>December 4<br>A/Album/Label<br>B/Record</p><h3>Upcoming Nashville Concerts:</h3><p>December 5<br>C/Venue</p>"
        r=parse_monthly(html,"https://example.org",2026)
        self.assertEqual(r["status"],"complete")
        self.assertEqual([x["title"] for x in r["rows"]],["Album","Record"])
        self.assertEqual(r["rows"][0]["date"],"2026-12-04")
    def test_missing_section(self):
        self.assertEqual(parse_monthly("<h3>Other</h3>","https://example.org",2026)["status"],"partial")
