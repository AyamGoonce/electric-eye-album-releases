from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from engine.checkpoint import create_checkpoint, load_current
from engine.editorial import DEFAULT_POLICY
from engine.export import build_export
from engine.inventory import empty_state, reconcile_all
from engine.state_sanitize import CORE, sanitize_inventory, sanitize_bundle
from engine.runtime_bundle import capture, restore, verify
from engine.publication import publish, current
from engine.manual_entries import upsert
from tests import test_checkpoint


class StateSanitizeTests(unittest.TestCase):
    def setUp(self):
        fixture = test_checkpoint.CheckpointTests()
        row = fixture.candidate()
        row["genre_hints"] = ["UNCLEARED_SENTINEL"]
        row["genre_hint_source_url"] = "https://example.org/restricted"
        self.state = reconcile_all(empty_state(), {"Source": {"status": "complete", "rows": [row],
            "research": [{"headline": "UNCLEARED_SENTINEL", "source_url": "https://example.org/r",
                          "reason": "album_identity_or_date_incomplete"}]}}, fixture.observed)["state"]
        self.state["source_runs"]["Source"]["error"] = "UNCLEARED_SENTINEL"
        next(iter(self.state["records"].values()))["enrichment"] = {"genre_hints": ["UNCLEARED_SENTINEL"]}
        self.registry = fixture.registry()
        self.permissions = {"Source": {"fields": sorted(CORE), "basis": "synthetic test permission"}}

    def test_strips_unapproved_fields_and_rebuilds_checkpoint(self):
        clean, report = sanitize_inventory(self.state, permissions=self.permissions,
                                           registry=self.registry, policy=deepcopy(DEFAULT_POLICY))
        self.assertNotIn("UNCLEARED_SENTINEL", repr(clean))
        self.assertEqual(len(clean["records"]), 1)
        self.assertEqual(set(clean["records"]), set(self.state["records"]))
        self.assertEqual(report["research_items"], 1)
        self.assertGreater(report["observation_fields"], 0)
        with tempfile.TemporaryDirectory() as root:
            export = build_export(clean, generated_at=test_checkpoint.CheckpointTests.observed)
            create_checkpoint(Path(root), clean, export)
            self.assertEqual(load_current(root)["state"], clean)

    def test_synthetic_sanitized_bundle_restores_and_publishes(self):
        clean, _ = sanitize_inventory(self.state, permissions=self.permissions,
                                      registry=self.registry, policy=deepcopy(DEFAULT_POLICY))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkpoint = root / "checkpoint"
            create_checkpoint(checkpoint, clean, build_export(clean, generated_at=test_checkpoint.CheckpointTests.observed))
            values = {"genre-cache.json": {"schema_version": 1, "artists": {}, "release_groups": {}},
                      "genre-queue.json": {"schema_version": 1, "jobs": {}},
                      "release-metadata-cache.json": {"schema_version": 1, "records": {}, "release_groups": {}, "wikidata": {}},
                      "electric-eye-cache.json": {"schema_version": 1, "artists": []}}
            paths = {}
            for name, value in values.items():
                path = root / name
                path.write_text(json.dumps(value))
                paths[name] = path
            manifest = capture(root / "bundles", checkpoint, paths)
            verify(root / "bundles", manifest["generation"])
            restore(root / "bundles", manifest["generation"], root / "restored")
            publish(root / "restored/checkpoint", root / "publication")
            self.assertEqual(len(current(root / "publication")["export"]["releases"]), 1)
            self.assertNotIn("UNCLEARED_SENTINEL", repr(current(root / "publication")))

    def test_bundle_sanitization_drops_cache_and_old_checkpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkpoint = root / "checkpoint"
            create_checkpoint(checkpoint, self.state, build_export(self.state, generated_at=test_checkpoint.CheckpointTests.observed))
            values = {"genre-cache.json": {"schema_version": 1, "artists": {"00000000-0000-0000-0000-000000000001": {"retrieved_at": test_checkpoint.CheckpointTests.observed, "genres": ["UNCLEARED_SENTINEL"]}}, "release_groups": {}},
                      "genre-queue.json": {"schema_version": 1, "jobs": {}},
                      "release-metadata-cache.json": {"schema_version": 1, "records": {}, "release_groups": {}, "wikidata": {}},
                      "electric-eye-cache.json": {"schema_version": 1, "artists": []}}
            paths = {}
            for name, value in values.items():
                path = root / name
                path.write_text(json.dumps(value))
                paths[name] = path
            old = capture(root / "old", checkpoint, paths)
            kwargs = dict(permissions=self.permissions, registry=self.registry,
                          policy=deepcopy(DEFAULT_POLICY), generated_at=test_checkpoint.CheckpointTests.observed)
            result = sanitize_bundle(root / "old", old["generation"], root / "new", **kwargs)
            verify(root / "new", result["generation"])
            restore(root / "new", result["generation"], root / "restored")
            for path in (root / "new").rglob("*"):
                if path.is_file():
                    self.assertNotIn(b"UNCLEARED_SENTINEL", path.read_bytes())
            publish(root / "restored/checkpoint", root / "publication")
            self.assertEqual(len(current(root / "publication")["export"]["releases"]), 1)
            with self.assertRaisesRegex(ValueError, "already exists"):
                sanitize_bundle(root / "old", old["generation"], root / "new", **kwargs)
            (root / "repository/.git").mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "Git repository"):
                sanitize_bundle(root / "old", old["generation"], root / "repository/output", **kwargs)

    def test_unapproved_source_is_excluded_and_missing_basis_rejected(self):
        clean, report = sanitize_inventory(self.state, permissions={}, registry=self.registry,
                                           policy=deepcopy(DEFAULT_POLICY))
        self.assertEqual(clean["records"], {})
        self.assertEqual(report["records"], 1)
        bad = {"Source": {"fields": sorted(CORE), "basis": " "}}
        with self.assertRaises(ValueError):
            sanitize_inventory(self.state, permissions=bad, registry=self.registry,
                               policy=deepcopy(DEFAULT_POLICY))

    def test_identity_dependent_on_disallowed_identifier_is_dropped(self):
        state = deepcopy(self.state)
        record = next(iter(state["records"].values()))
        record["identity"]["artist_ids"] = ["id-from-unapproved-evidence"]
        clean, report = sanitize_inventory(state, permissions=self.permissions,
                                           registry=self.registry, policy=deepcopy(DEFAULT_POLICY))
        self.assertFalse(clean["records"])
        self.assertEqual(report["unsupported_observations"], 1)

    def test_explicitly_permitted_manual_decisions_survive(self):
        entry = {"schema_version": 1, "artist": "Small Band", "title": "Album",
                 "date": "2027-01-15", "genres": ["folk"], "override": "include"}
        state, _, record_id = upsert(empty_state(), entry, test_checkpoint.CheckpointTests.observed)
        row = next(iter(state["records"][record_id]["observations"].values()))
        allowed = {"Electric Eye Editorial": {"fields": sorted(row), "basis": "synthetic owner-authored input"}}
        clean, _ = sanitize_inventory(state, permissions=allowed, registry=[], policy=deepcopy(DEFAULT_POLICY))
        record = clean["records"][record_id]
        self.assertEqual(record["editorial_assessment"]["status"], "high")
        self.assertEqual(build_export(clean, generated_at=test_checkpoint.CheckpointTests.observed)["releases"][0]["genres"], ["folk"])
