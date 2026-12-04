import unittest
from engine.announcements import triage,summarize_announcements
class AnnouncementTests(unittest.TestCase):
    def test_explicit_album(self):
        r=triage("Artist announces new album ‘Example’")
        self.assertEqual((r["status"],r["artist"],r["title"]),("album_candidate","Artist","Example"))
        self.assertIsNone(r["date"])
    def test_single(self):
        self.assertEqual(triage("Artist announces new single")["status"],"other")
    def test_review(self):
        self.assertEqual(triage("Artist album review")["status"],"review")
    def test_uncertain(self):
        self.assertEqual(triage("New album forthcoming from Artist")["status"],"album_research")
    def test_dedup(self):
        row={"source_url":"https://example.org/a","headline":"Artist announces album ‘Example’"}
        self.assertEqual(summarize_announcements([row,row])["unique_announcements"],1)
