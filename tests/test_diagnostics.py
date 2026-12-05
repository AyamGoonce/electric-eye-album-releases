import unittest

from engine.diagnostics import report
from engine.export import build_export
from tests import test_export


class DiagnosticsTests(unittest.TestCase):
    def test_upcoming_source_coverage_and_increment(self):
        state = test_export.ExportTests().state()
        record = next(iter(state["records"].values()))
        record["enrichment"]["genres"] = []
        before = build_export(state, generated_at="2026-12-05T10:00:00+01:00")
        record["enrichment"]["genres"] = ["jazz"]
        record["enrichment"]["genre_classifications"] = [{"label": "jazz", "scope": "album", "status": "confirmed", "source_url": "https://example.org/a"}]
        after = build_export(state, generated_at="2026-12-06T10:00:00+01:00")
        result = report(after, before)
        self.assertEqual(result["upcoming"]["classified"], 1)
        self.assertEqual(result["evidence_scopes_upcoming"], {"album": 1})
        self.assertEqual(result["by_source_upcoming"]["Source"]["unique_source_records"], 1)
        self.assertEqual(result["change"]["newly_classified"], 1)

