from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from engine.backend import build
from engine.checkpoint import (create_checkpoint, load_current, recover_latest,
                               verify_checkpoint)
from engine.editorial import DEFAULT_POLICY
from engine.export import build_export
from engine.inventory import empty_state, reconcile_all


class CheckpointTests(unittest.TestCase):
    observed = "2026-12-05T10:00:00+01:00"

    def candidate(self, date="2027-01-15"):
        return {
            "provider": "Source", "source": "Source", "source_id": "one",
            "artist": "Artist", "title": "Album", "release_type": "album",
            "date": date, "date_precision": "day", "territory": "worldwide",
            "source_url": "https://example.org/one", "observed_at": self.observed,
            "evidence_type": "open_metadata", "verification": "candidate",
        }

    def state_and_export(self):
        state = reconcile_all(empty_state(), {
            "Source": {"status": "complete", "rows": [self.candidate()]},
        }, self.observed)["state"]
        return state, build_export(state, generated_at=self.observed)

    def registry(self):
        return [{"name": "Source", "url": "https://example.org/source",
                 "genre": "jazz", "status": "adapter_tested", "enabled": False,
                 "adapter": "ical", "audit": {"permission_confirmed": True,
                 "endpoint": "https://example.org/source.ics",
                 "references": ["https://example.org/source"]}},
                {"name": "Pending", "url": "https://example.org/pending",
                 "genre": "general", "status": "audit_pending", "enabled": False}]

    def test_checkpoint_round_trip_and_tamper_detection(self):
        state, export = self.state_and_export()
        with tempfile.TemporaryDirectory() as directory:
            manifest = create_checkpoint(directory, state, export)
            current = load_current(directory)
            self.assertEqual(current["generation"], manifest["generation"])
            self.assertEqual(current["state"], state)
            (current["path"] / "export.json").write_text("{}\n")
            with self.assertRaises(ValueError):
                verify_checkpoint(current["path"])
            with self.assertRaises(ValueError):
                load_current(directory)

    def test_cross_file_mismatch_is_rejected_even_with_updated_manifest_hash(self):
        state, export = self.state_and_export()
        with tempfile.TemporaryDirectory() as directory:
            manifest = create_checkpoint(directory, state, export)
            path = Path(directory, manifest["generation"])
            jsonl = path / "releases.jsonl"
            jsonl.write_text("", encoding="utf-8")
            altered = json.loads((path / "manifest.json").read_text())
            payload = jsonl.read_bytes()
            altered["files"]["releases.jsonl"] = {
                "sha256": sha256(payload).hexdigest(), "bytes": len(payload),
            }
            (path / "manifest.json").write_text(
                json.dumps(altered, indent=2, sort_keys=True) + "\n")
            with self.assertRaisesRegex(ValueError, "JSONL does not match"):
                verify_checkpoint(path)

    def test_unhealthy_build_cannot_advance_current(self):
        healthy = {"Source": {"status": "complete", "rows": [self.candidate()]},
                   "Pending": {"status": "not_qualified", "rows": []}}
        registry = self.registry()
        with tempfile.TemporaryDirectory() as directory:
            first = build(shadow=healthy, registry=registry,
                          policy=deepcopy(DEFAULT_POLICY), evidence={},
                          resolutions={"schema_version": 1, "resolutions": {}},
                          checkpoint_root=directory, generated_at=self.observed)
            pointer = Path(directory, "CURRENT").read_text()
            unhealthy = deepcopy(healthy)
            unhealthy["Source"] = {"status": "failed", "rows": [],
                                   "error": "timeout"}
            with self.assertRaises(ValueError):
                build(shadow=unhealthy, registry=registry,
                      policy=deepcopy(DEFAULT_POLICY), evidence={},
                      resolutions={"schema_version": 1, "resolutions": {}},
                      checkpoint_root=directory,
                      generated_at="2026-12-06T10:00:00+01:00")
            self.assertEqual(Path(directory, "CURRENT").read_text(), pointer)
            self.assertEqual(load_current(directory)["generation"],
                             first["generation"])

    def test_later_build_preserves_identity_and_date_history(self):
        registry = self.registry()[:1]
        first_shadow = {"Source": {"status": "complete",
                                   "rows": [self.candidate()]}}
        with tempfile.TemporaryDirectory() as directory:
            build(shadow=first_shadow, registry=registry,
                  policy=deepcopy(DEFAULT_POLICY), evidence={},
                  resolutions={"schema_version": 1, "resolutions": {}},
                  checkpoint_root=directory, generated_at=self.observed)
            changed = self.candidate("2027-02-01")
            changed["observed_at"] = "2026-12-06T10:00:00+01:00"
            build(shadow={"Source": {"status": "complete", "rows": [changed]}},
                  registry=registry, policy=deepcopy(DEFAULT_POLICY), evidence={},
                  resolutions={"schema_version": 1, "resolutions": {}},
                  checkpoint_root=directory,
                  generated_at="2026-12-06T10:00:00+01:00")
            state = load_current(directory)["state"]
            self.assertEqual(len(state["records"]), 1)
            history = next(iter(state["records"].values()))["date_history"]
            self.assertEqual(len(history), 2)

    def test_retained_mode_requires_recent_valid_checkpoint_and_discards_partial_rows(self):
        healthy = {"Source": {"status": "complete", "rows": [self.candidate()]},
                   "Pending": {"status": "not_qualified", "rows": []}}
        bad = deepcopy(healthy)
        bad["Source"] = {"status": "partial", "rows": [self.candidate("2028-01-01")]}
        args = dict(registry=self.registry(), policy=deepcopy(DEFAULT_POLICY), evidence={},
                    resolutions={"schema_version": 1, "resolutions": {}})
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                build(shadow=bad, checkpoint_root=directory, generated_at=self.observed, mode="retained", **args)
            build(shadow=healthy, checkpoint_root=directory, generated_at=self.observed, **args)
            build(shadow=bad, checkpoint_root=directory, generated_at="2026-12-06T10:00:00+01:00", mode="retained", **args)
            current = load_current(directory)
            self.assertEqual(current["export"]["releases"][0]["candidate_dates"], ["2027-01-15"])
            self.assertEqual(current["state"]["source_runs"]["Source"]["status"], "failed")
            build(shadow=bad, checkpoint_root=directory, generated_at="2026-12-14T10:00:00+01:00", mode="retained", **args)
            self.assertIn("staleness=warning", load_current(directory)["state"]["source_runs"]["Source"]["error"])
            build(shadow=bad, checkpoint_root=directory, generated_at="2027-01-15T10:00:00+01:00", mode="retained", **args)
            self.assertIn("staleness=critical", load_current(directory)["state"]["source_runs"]["Source"]["error"])

    def test_explicit_recovery_skips_corrupt_newest_generation(self):
        state, export = self.state_and_export()
        with tempfile.TemporaryDirectory() as directory:
            first = create_checkpoint(directory, state, export)
            newer = deepcopy(export)
            newer["generated_at"] = "2026-12-06T10:00:00+01:00"
            newer_manifest = create_checkpoint(directory, state, newer)
            newer_path = Path(directory, newer_manifest["generation"])
            (newer_path / "export.json").write_text("{}\n")
            with self.assertRaises(ValueError):
                load_current(directory)
            recovered = recover_latest(directory)
            self.assertEqual(recovered["generation"], first["generation"])
            self.assertEqual(Path(directory, "CURRENT").read_text().strip(),
                             newer_manifest["generation"])
            repaired = recover_latest(directory, repair_pointer=True)
            self.assertEqual(repaired["generation"], first["generation"])
            self.assertEqual(load_current(directory)["generation"],
                             first["generation"])


if __name__ == "__main__":
    unittest.main()
