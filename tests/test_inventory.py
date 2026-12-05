import json
from pathlib import Path
import tempfile
import unittest

from engine.inventory import empty_state, load_state, reconcile_all, save_state


class InventoryTests(unittest.TestCase):
    observed = "2026-12-05T10:00:00+01:00"

    def candidate(self, provider="Source A", source_id="one", **updates):
        row = {
            "provider": provider,
            "source": provider,
            "source_id": source_id,
            "artist": "Artist",
            "title": "Album",
            "release_type": "album",
            "date": "2027-01-15",
            "date_precision": "day",
            "territory": "worldwide",
            "source_url": "https://example.org/" + source_id,
            "observed_at": self.observed,
            "evidence_type": "open_metadata",
            "verification": "candidate",
        }
        row.update(updates)
        return row

    def reconcile(self, previous, results, observed=None):
        return reconcile_all(previous, results, observed or self.observed)["state"]

    def test_failed_run_retains_records_and_last_success(self):
        first = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [self.candidate()]},
        })
        later = "2026-12-06T10:00:00+01:00"
        second = self.reconcile(first, {
            "Source A": {"status": "failed", "rows": [], "error": "timeout"},
        }, later)
        self.assertEqual(first["records"], second["records"])
        self.assertEqual(second["source_runs"]["Source A"]["last_success_at"],
                         self.observed)
        self.assertEqual(second["source_runs"]["Source A"]["status"], "failed")

    def test_release_lifecycle_is_date_driven_and_postponement_reversible(self):
        first_result = reconcile_all(empty_state(), {
            "Source A": {"status": "complete", "rows": [
                self.candidate(date="2026-12-05")
            ]},
        }, self.observed)
        record = next(iter(first_result["state"]["records"].values()))
        self.assertEqual(record["status"], "candidate")

        second_result = reconcile_all(first_result["state"], {
            "Source A": {"status": "failed", "rows": [], "error": "timeout"},
        }, "2026-12-06T10:00:00+01:00")
        record = next(iter(second_result["state"]["records"].values()))
        self.assertEqual(record["status"], "past")
        self.assertEqual(second_result["changes"]["status_changes"], 1)

        postponed = self.candidate(date="2026-12-20")
        third_result = reconcile_all(second_result["state"], {
            "Source A": {"status": "complete", "rows": [postponed]},
        }, "2026-12-06T11:00:00+01:00")
        record = next(iter(third_result["state"]["records"].values()))
        self.assertEqual(record["status"], "candidate")
        self.assertEqual(third_result["changes"]["status_changes"], 1)

    def test_authoritative_release_group_merges_sources(self):
        group = "11111111-1111-4111-8111-111111111111"
        state = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [
                self.candidate(release_group_id=group)
            ]},
            "Source B": {"status": "complete", "rows": [
                self.candidate("Source B", "two", release_group_id=group,
                               source_url="https://example.net/two")
            ]},
        })
        self.assertEqual(len(state["records"]), 1)
        record = next(iter(state["records"].values()))
        self.assertEqual(len(record["observations"]), 2)

    def test_late_authoritative_identity_consolidates_provisional_record(self):
        group = "11111111-1111-4111-8111-111111111111"
        first = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [self.candidate()]},
            "Source B": {"status": "complete", "rows": [
                self.candidate("Source B", "two",
                               source_url="https://example.net/two")
            ]},
        })
        source_a_id = next(record_id for record_id, record in first["records"].items()
                           if any(row["provider"] == "Source A"
                                  for row in record["observations"].values()))
        source_b_id = next(record_id for record_id, record in first["records"].items()
                           if any(row["provider"] == "Source B"
                                  for row in record["observations"].values()))
        grouped = self.reconcile(first, {
            "Source B": {"status": "complete", "rows": [
                self.candidate("Source B", "two", release_group_id=group,
                               source_url="https://example.net/two")
            ]},
        }, "2026-12-06T09:00:00+01:00")
        updated = self.candidate(release_group_id=group)
        second = self.reconcile(grouped, {
            "Source A": {"status": "complete", "rows": [updated]},
            "Source B": {"status": "complete", "rows": [
                self.candidate("Source B", "two", release_group_id=group,
                               source_url="https://example.net/two")
            ]},
        }, "2026-12-06T10:00:00+01:00")
        self.assertEqual(set(second["records"]), {source_b_id})
        self.assertEqual(second["record_redirects"][source_a_id], source_b_id)
        self.assertEqual(len(second["records"][source_b_id]["observations"]), 2)
        duplicate = next(iter(second["research_queue"].values()))
        self.assertEqual(duplicate["status"], "resolved")
        self.assertEqual(duplicate["details"]["record_ids"], [source_b_id])

    def test_text_similarity_never_silently_merges(self):
        state = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [self.candidate()]},
            "Source B": {"status": "complete", "rows": [
                self.candidate("Source B", "two", source_url="https://example.net/two")
            ]},
        })
        self.assertEqual(len(state["records"]), 2)
        item = next(iter(state["research_queue"].values()))
        self.assertEqual(item["reason"], "possible_duplicate")
        self.assertEqual(len(item["details"]["record_ids"]), 2)

    def test_date_changes_are_historical_not_new_identity(self):
        first = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [self.candidate()]},
        })
        changed = self.candidate(date="2027-02-01")
        second = self.reconcile(first, {
            "Source A": {"status": "complete", "rows": [changed]},
        }, "2026-12-06T10:00:00+01:00")
        self.assertEqual(set(first["records"]), set(second["records"]))
        history = next(iter(second["records"].values()))["date_history"]
        self.assertEqual([entry["date"] for entry in history],
                         ["2027-01-15", "2027-02-01"])
        self.assertEqual(history[-1]["previous_date"], "2027-01-15")
        self.assertEqual(history[-1]["change_type"], "postponed")

    def test_exact_dated_group_match_enters_review_instead_of_merging(self):
        group = "11111111-1111-4111-8111-111111111111"
        state = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [
                self.candidate(release_group_id=group)]},
            "Source B": {"status": "complete", "rows": [
                self.candidate("Source B", "two",
                               source_url="https://example.net/two")]},
        })
        self.assertEqual(len(state["records"]), 2)
        matches = [item for item in state["research_queue"].values()
                   if item["reason"] == "possible_authoritative_match"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["details"]["release_group_id"], group)
        self.assertEqual(matches[0]["details"]["matching_dates"], ["2027-01-15"])

    def test_research_queue_is_durable_and_counted(self):
        item = {
            "headline": "Artist announces a new album",
            "source_url": "https://example.org/research",
            "reason": "album_identity_or_date_incomplete",
        }
        first = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [], "research": [item]},
        })
        second = self.reconcile(first, {
            "Source A": {"status": "complete", "rows": [], "research": [item]},
        }, "2026-12-06T10:00:00+01:00")
        queued = next(iter(second["research_queue"].values()))
        self.assertEqual(queued["occurrences"], 2)
        self.assertEqual(queued["first_seen"], self.observed)
        self.assertEqual(queued["sources"], ["Source A"])

    def test_atomic_state_round_trip_and_validation_before_replace(self):
        state = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [self.candidate()]},
        })
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            save_state(path, state)
            self.assertEqual(load_state(path), state)
            invalid = json.loads(json.dumps(state))
            invalid["schema_version"] = 999
            with self.assertRaises(ValueError):
                save_state(path, invalid)
            self.assertEqual(load_state(path), state)

    def test_internal_state_inconsistency_is_rejected(self):
        state = self.reconcile(empty_state(), {
            "Source A": {"status": "complete", "rows": [self.candidate()]},
        })
        invalid = json.loads(json.dumps(state))
        observation_id = next(iter(invalid["observation_index"]))
        invalid["observation_index"]["orphan"] = invalid["observation_index"][observation_id]
        with self.assertRaisesRegex(ValueError, "does not match"):
            save_state(Path(tempfile.gettempdir()) / "must-not-write.json", invalid)

        invalid = json.loads(json.dumps(state))
        invalid["source_runs"]["Source A"]["candidate_count"] = -1
        with self.assertRaisesRegex(ValueError, "source run count"):
            save_state(Path(tempfile.gettempdir()) / "must-not-write.json", invalid)


if __name__ == "__main__":
    unittest.main()
