import unittest

from engine.source_diagnostic import diagnose


class SourceDiagnosticTests(unittest.TestCase):
    def test_one_qualified_calendar_is_read_without_writing_state(self):
        source = {"name": "Source", "url": "https://example.org/", "genre": "metal",
                  "status": "adapter_tested", "enabled": False, "adapter": "ical",
                  "calendar_categories": "album_genre", "audit": {"permission_confirmed": True, "date": "2026-12-06", "cost": 0,
                  "endpoint": "https://example.org/calendar", "references": ["https://example.org/"]}}
        calendar = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:one\nDTSTART;VALUE=DATE:20270115\nSUMMARY:Artist – Album\nCATEGORIES:Death Metal\nEND:VEVENT\nEND:VCALENDAR"
        calls = []
        result = diagnose([source], "Source", read=lambda url: calls.append(url) or calendar, pause=lambda _: None)
        self.assertEqual(calls, ["https://example.org/calendar"])
        self.assertEqual((result["status"], result["candidates"], result["dated"], result["release_genre_evidence"]), ("complete", 1, 1, 1))

    def test_unqualified_source_is_not_fetched(self):
        source = {"name": "Pending", "url": "https://example.org/", "status": "audit_pending", "enabled": False}
        result = diagnose([source], "Pending", read=lambda _: self.fail("unexpected read"))
        self.assertEqual(result["status"], "not_qualified")

