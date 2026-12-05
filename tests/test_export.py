from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from engine.export import build_export, validate_export, write_json, write_jsonl
from engine.inventory import empty_state, reconcile_all


class ExportTests(unittest.TestCase):
    observed = "2026-12-05T10:00:00+01:00"

    def state(self):
        row = {
            "provider": "Source",
            "source": "Source",
            "source_id": "one",
            "artist": "Artist",
            "title": "Album",
            "release_type": "album",
            "date": "2027-01-15",
            "date_precision": "day",
            "territory": "worldwide",
            "source_url": "https://example.org/one",
            "observed_at": self.observed,
            "evidence_type": "open_metadata",
            "verification": "candidate",
        }
        state = reconcile_all(empty_state(), {
            "Source": {"status": "complete", "rows": [row]},
        }, self.observed)["state"]
        record = next(iter(state["records"].values()))
        record["enrichment"] = {
            "verified_date": "2027-01-15",
            "verification": "verified",
            "genres": ["jazz", "funk", "jazz"],
            "genre_hints": ["soul"],
            "unknown_styles": [],
        }
        record["editorial_assessment"] = {
            "status": "high", "score": 65, "breakdown": {"career": 25},
            "policy_version": "test-1",
        }
        return state

    def test_export_contains_every_record_and_evidence(self):
        payload = build_export(self.state(), generated_at=self.observed)
        self.assertEqual(payload["counts"]["releases"], 1)
        release = payload["releases"][0]
        self.assertEqual(release["candidate_dates"], ["2027-01-15"])
        self.assertEqual(release["genres"], ["funk", "jazz"])
        self.assertEqual(release["assessment"]["status"], "high")
        self.assertEqual(release["evidence"][0]["provider"], "Source")
        self.assertTrue(release["evidence"][0]["seen_in_latest_run"])
        self.assertIn("research_reasons", release)

    def test_export_does_not_filter_unassessed_records(self):
        state = self.state()
        record = next(iter(state["records"].values()))
        record.pop("editorial_assessment")
        payload = build_export(state, generated_at=self.observed)
        self.assertEqual(payload["counts"]["releases"], 1)
        self.assertEqual(payload["releases"][0]["assessment"]["status"],
                         "unassessed")

    def test_atomic_json_and_jsonl_outputs(self):
        payload = build_export(self.state(), generated_at=self.observed)
        with tempfile.TemporaryDirectory() as directory:
            json_path = Path(directory) / "inventory.json"
            jsonl_path = Path(directory) / "inventory.jsonl"
            write_json(json_path, payload)
            write_jsonl(jsonl_path, payload)
            self.assertIn('"schema_version": 6', json_path.read_text())
            self.assertEqual(len(jsonl_path.read_text().splitlines()), 1)

    def test_malformed_contract_fails_validation_before_write(self):
        payload = build_export(self.state(), generated_at=self.observed)
        payload["counts"]["sources"] = 99
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "export.json"
            with self.assertRaisesRegex(ValueError, "source count"):
                write_json(path, payload)
            self.assertFalse(path.exists())

        payload = build_export(self.state(), generated_at=self.observed)
        invalid = deepcopy(payload)
        invalid["releases"][0].pop("research_reasons")
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "release fields"):
                write_json(Path(directory) / "export.json", invalid)

    def test_duplicate_authoritative_or_observation_id_is_rejected(self):
        payload = build_export(self.state(), generated_at=self.observed)
        second = deepcopy(payload["releases"][0])
        second["id"] = "different-release"
        payload["releases"][0]["release_group_id"] = "same-group"
        second["release_group_id"] = "same-group"
        payload["releases"].append(second)
        with self.assertRaisesRegex(ValueError, "release-group"):
            validate_export(payload)
        second["release_group_id"] = "different-group"
        with self.assertRaisesRegex(ValueError, "observation identity"):
            validate_export(payload)

    def test_postponement_diagnostics_and_territorial_date_evidence(self):
        state = self.state()
        record = next(iter(state["records"].values()))
        record["date_history"].append({
            "observation_id": next(iter(record["observations"])),
            "observed_at": "2026-12-06T10:00:00+01:00",
            "date": "2027-02-01", "previous_date": "2027-01-15",
            "change_type": "postponed",
        })
        record["enrichment"]["date_evidence"] = [{
            "kind": "official_release", "date": "2027-02-01",
            "origin_id": "label", "source_url": "https://example.org/one",
            "territory": "GB", "authority": "primary",
        }]
        payload = build_export(state, generated_at=self.observed)
        self.assertEqual(payload["diagnostics"]["date_changes"]["postponed"], 1)
        self.assertEqual(payload["diagnostics"]["inventory_status"],
                         {"candidate": 1, "past": 0})
        self.assertEqual(payload["releases"][0]["territorial_dates"],
                         [{"territory": "GB", "date": "2027-02-01"}])

    def test_retained_observations_are_visible_after_source_failure(self):
        state = self.state()
        state["source_runs"]["Source"].update({
            "status": "failed", "observed_at": "2026-12-06T10:00:00+01:00",
            "candidate_count": 0, "research_count": 0,
            "last_success_at": self.observed,
        })
        payload = build_export(state, generated_at="2026-12-06T10:00:00+01:00")
        self.assertFalse(payload["releases"][0]["evidence"][0]["seen_in_latest_run"])
        self.assertEqual(payload["diagnostics"]["source_retention"], {
            "observations": 1, "seen_in_latest_run": 0,
            "retained_observations": 1, "records_without_latest_observation": 1,
        })


if __name__ == "__main__":
    unittest.main()
