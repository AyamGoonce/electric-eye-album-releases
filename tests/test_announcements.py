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

    def test_incomplete_album_announcement_enters_research_once(self):
        row={"source_url":"https://example.org/a",
             "headline":"New album forthcoming from Artist",
             "announcement_date":"Fri, 04 Dec 2026 10:00:00 GMT"}
        result=summarize_announcements([row,row])
        self.assertEqual(result["research"],[{
            "headline":row["headline"],"source_url":row["source_url"],
            "announcement_date":row["announcement_date"],
            "reason":"album_identity_or_date_incomplete"}])

    def test_unclear_and_non_album_announcements_stay_out_of_research(self):
        rows=[{"source_url":"https://example.org/a","headline":"Artist announces new single"},
              {"source_url":"https://example.org/b","headline":"General label news"},
              {"source_url":"https://example.org/c","headline":"Artist album review"}]
        self.assertEqual(summarize_announcements(rows)["research"],[])

    def test_explicit_dates(self):
        for suffix in ("out on January 15, 2027","due out 15 January 2027","out on 2027-01-15"):
            self.assertEqual(triage("Artist announces album ‘Example’ "+suffix)["date"],"2027-01-15")
    def test_no_inferred_year(self):
        self.assertIsNone(triage("Artist announces album ‘Example’ out January 15")["date"])
    def test_conflicting_dates(self):
        self.assertIsNone(triage("Artist announces album ‘Example’ out January 15, 2027; available February 5, 2027")["date"])
    def test_date_in_title_not_release_date(self):
        self.assertIsNone(triage("Artist announces album ‘Out January 15, 2027’")["date"])

    def test_label_to_release_full_length_construction(self):
        cases = (
            ("Tanith: New York Hard Rock Act to Release “Worldview” Full-Length "
             "February 19th, 2027 on Metal Blade Records", "Tanith", "Worldview",
             "2027-02-19"),
            ("Lifesick to Release ‘When Brutality Becomes the Language’ Full-Length "
             "January 22nd, 2027", "Lifesick",
             "When Brutality Becomes the Language", "2027-01-22"),
        )
        for headline, artist, title, release_date in cases:
            with self.subTest(headline=headline):
                result = triage(headline)
                self.assertEqual(result["status"], "album_candidate")
                self.assertEqual((result["artist"], result["title"], result["date"]),
                                 (artist, title, release_date))

    def test_label_to_release_conflicting_dates_remains_undated(self):
        result = triage("Artist to release ‘Album’ full-length January 15, 2027 "
                        "or February 5, 2027")
        self.assertEqual(result["status"], "album_candidate")
        self.assertIsNone(result["date"])
