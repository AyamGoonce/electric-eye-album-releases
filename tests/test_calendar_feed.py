import unittest
from engine.calendar_feed import parse_calendar
class CalendarTests(unittest.TestCase):
    def test_release(self):
        r=parse_calendar("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:one\nDTSTART;VALUE=DATE:20270115\nSUMMARY:Artist – Album\nEND:VEVENT\nEND:VCALENDAR","https://example.org")
        self.assertEqual(r["rows"][0]["date"],"2027-01-15")
        self.assertEqual(r["rows"][0]["title"],"Album")
    def test_unresolved(self):
        r=parse_calendar("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Unknown\nEND:VEVENT\nEND:VCALENDAR","https://example.org")
        self.assertEqual(r["status"],"partial")
