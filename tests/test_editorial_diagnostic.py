import unittest

from engine.editorial_diagnostic import summarize


class EditorialDiagnosticTests(unittest.TestCase):
    def test_exact_collision_is_reported_without_merging_or_filtering(self):
        def row(identifier, group, title="Album", day="2027-01-15"):
            return {"id": identifier, "release_group_id": group, "artist": "Artist",
                    "title": title, "candidate_dates": [day], "edition": "original",
                    "release_type": "album", "status": "candidate", "assessment": {"status": "research"}}
        rows = [row("1", "group1"), row("2", "group2"), row("3", "group3", "Another")]
        report = summarize({"releases": rows}, "2026-12-06")
        self.assertEqual(report["upcoming_records"], 3)
        self.assertEqual(report["assessment_status"], {"research": 3})
        self.assertEqual(len(report["exact_identity_date_collisions_for_review"]), 1)
        self.assertEqual(len(report["exact_identity_date_collisions_for_review"][0]["records"]), 2)
        self.assertEqual(len(rows), 3)
