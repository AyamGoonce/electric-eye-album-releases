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

    def test_explicit_dates(self):
        for suffix in ("out on January 15, 2027","due out 15 January 2027","out on 2027-01-15"):
            self.assertEqual(triage("Artist announces album ‘Example’ "+suffix)["date"],"2027-01-15")
    def test_no_inferred_year(self):
        self.assertIsNone(triage("Artist announces album ‘Example’ out January 15")["date"])
    def test_conflicting_dates(self):
        self.assertIsNone(triage("Artist announces album ‘Example’ out January 15, 2027; available February 5, 2027")["date"])
    def test_date_in_title_not_release_date(self):
        self.assertIsNone(triage("Artist announces album ‘Out January 15, 2027’")["date"])
