import json
import tempfile
import unittest
from pathlib import Path

from engine.shadow_health import main, unhealthy_sources


class ShadowHealthTests(unittest.TestCase):
    def test_complete_and_gated_sources_are_healthy(self):
        results = {
            "active": {"status": "complete", "rows": []},
            "pending": {"status": "not_qualified", "rows": []},
        }
        self.assertEqual(unhealthy_sources(results), {})

    def test_every_nonhealthy_state_is_reported(self):
        results = {
            "partial": {"status": "partial"},
            "failed": {"status": "failed"},
            "deferred": {"status": "deferred"},
            "missing": {"rows": []},
            "invalid": None,
        }
        self.assertEqual(unhealthy_sources(results), {
            "partial": "partial",
            "failed": "failed",
            "deferred": "deferred",
            "missing": "missing_status",
            "invalid": "invalid_result",
        })

    def test_cli_exit_code_tracks_health(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shadow.json"
            path.write_text(json.dumps({"source": {"status": "failed"}}))
            self.assertEqual(main(path), 1)

    def test_reviewed_nonempty_baseline_detects_empty_regression(self):
        registry = [{
            "name": "Feed", "adapter": "rss",
            "audit": {"shadow": {"announcements": 10}},
        }, {
            "name": "Metadata", "adapter": "wikidata",
            "audit": {"shadow": {"candidates": 14}},
        }, {
            "name": "Known Empty", "adapter": "rss",
            "audit": {"shadow": {"status": "unexpected_empty",
                                  "announcements": 0}},
        }]
        results = {
            "Feed": {"status": "complete", "rows": [],
                     "feeds": [{"status": "parsed", "announcements": 0}]},
            "Metadata": {"status": "complete", "rows": []},
            "Known Empty": {"status": "complete", "rows": [],
                            "feeds": [{"status": "parsed", "announcements": 0}]},
        }
        self.assertEqual(unhealthy_sources(results, registry), {
            "Feed": "unexpected_empty_announcements",
            "Metadata": "unexpected_empty_candidates",
        })


if __name__ == "__main__":
    unittest.main()
