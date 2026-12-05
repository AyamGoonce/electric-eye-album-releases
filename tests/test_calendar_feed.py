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
    def test_provider_and_uid_deduplication(self):
        event="BEGIN:VEVENT\nUID:one\nDTSTART;VALUE=DATE:20270115\nSUMMARY:Artist – Album\nEND:VEVENT\n"
        r=parse_calendar("BEGIN:VCALENDAR\n"+event+event+"END:VCALENDAR",
                         "https://example.org",provider="Provider",genre_hints=("rock",))
        self.assertEqual(len(r["rows"]),1)
        self.assertEqual(r["rows"][0]["source"],"Provider")
        self.assertEqual(r["rows"][0]["genre_hints"],["rock"])
    def test_explicit_category_requires_qualified_source(self):
        event="BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:one\nDTSTART;VALUE=DATE:20270115\nSUMMARY:Artist – Album\nCATEGORIES:Death Metal,Hard Rock\nEND:VEVENT\nEND:VCALENDAR"
        generic=parse_calendar(event,"https://example.org")
        self.assertNotIn("genre_evidence", generic["rows"][0])
        qualified=parse_calendar(event,"https://example.org",categories_are_album_genres=True)
        self.assertEqual([x["label"] for x in qualified["rows"][0]["genre_evidence"]], ["Death Metal", "Hard Rock"])
        self.assertTrue(all(x["scope"] == "album" for x in qualified["rows"][0]["genre_evidence"]))
    def test_calendar_category_reaches_album_classification(self):
        from engine.adapters import normalize_candidate
        from engine.editorial import DEFAULT_POLICY
        from engine.enrichment import enrich_state
        from engine.inventory import empty_state, reconcile_all
        event="BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:one\nDTSTART;VALUE=DATE:20270115\nSUMMARY:Artist – Album\nCATEGORIES:Stoner Rock / Metal\nEND:VEVENT\nEND:VCALENDAR"
        source={"name":"Provider", "genre":"metal"}
        row=parse_calendar(event,"https://example.org",provider="Provider",categories_are_album_genres=True)["rows"][0]
        timestamp="2026-12-05T10:00:00+00:00"
        row=normalize_candidate(row, source, evidence_type="calendar_subscription", observed_at=timestamp)
        state=reconcile_all(empty_state(), {"Provider":{"status":"complete","rows":[row]}}, timestamp)["state"]
        record=next(iter(enrich_state(state,[source],policy=DEFAULT_POLICY)["records"].values()))
        self.assertEqual(record["enrichment"]["genres"], ["metal", "rock"])
        self.assertEqual(record["enrichment"]["genre_classifications"][0]["scope"], "album")
