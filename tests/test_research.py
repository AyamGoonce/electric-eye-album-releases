from copy import deepcopy
import unittest

from engine.inventory import empty_state, reconcile_all
from engine.research import apply_resolutions, validate_resolutions


class ResearchResolutionTests(unittest.TestCase):
    observed = "2026-12-05T10:00:00+01:00"

    def state(self):
        item = {
            "headline": "Artist announces a new album",
            "source_url": "https://example.org/news",
            "reason": "album_identity_or_date_incomplete",
        }
        return reconcile_all(empty_state(), {
            "Source": {"status": "complete", "rows": [], "research": [item]},
        }, self.observed)["state"]

    def decision(self, queue_id, status="resolved"):
        return {"schema_version": 1, "resolutions": {queue_id: {
            "status": status,
            "resolution": {
                "type": "announcement_reviewed",
                "reviewed_at": "2026-12-06T09:30:00+01:00",
                "notes": "Reviewed against the official announcement.",
            },
        }}}

    def test_reviewed_decision_is_applied_without_mutating_input(self):
        state = self.state()
        queue_id = next(iter(state["research_queue"]))
        updated = apply_resolutions(state, self.decision(queue_id, "dismissed"))
        self.assertEqual(state["research_queue"][queue_id]["status"], "open")
        self.assertEqual(updated["research_queue"][queue_id]["status"], "dismissed")
        self.assertEqual(updated["research_queue"][queue_id]["resolution"]["type"],
                         "announcement_reviewed")

    def test_unknown_queue_item_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "unknown queue items"):
            apply_resolutions(self.state(), self.decision("missing"))

    def test_unknown_record_reference_fails_closed(self):
        state = self.state()
        queue_id = next(iter(state["research_queue"]))
        decision = self.decision(queue_id)
        decision["resolutions"][queue_id]["resolution"]["record_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "unknown record"):
            apply_resolutions(state, decision)

    def test_schema_and_timezone_are_strict(self):
        invalid = self.decision("queue")
        invalid["resolutions"]["queue"]["resolution"]["reviewed_at"] = \
            "2026-12-06T09:30:00"
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            validate_resolutions(invalid)
        extra = deepcopy(self.decision("queue"))
        extra["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "document"):
            validate_resolutions(extra)


if __name__ == "__main__":
    unittest.main()
