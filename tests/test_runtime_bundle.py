import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engine.checkpoint import create_checkpoint, load_current
from engine.runtime_bundle import capture, restore, verify
from tests import test_checkpoint


class RuntimeBundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.checkpoint = self.root / "checkpoint"
        state, export = test_checkpoint.CheckpointTests().state_and_export()
        create_checkpoint(self.checkpoint, state, export)
        self.aux = {}
        values = {"genre-cache.json": {"schema_version": 1, "release_groups": {}, "artists": {}},
                  "genre-queue.json": {"schema_version": 1, "jobs": {}},
                  "release-metadata-cache.json": {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {}},
                  "electric-eye-cache.json": {"schema_version": 1, "artists": []}}
        for name, value in values.items():
            path = self.root / name
            path.write_text(json.dumps(value))
            self.aux[name] = path

    def test_roundtrip_idempotency_and_refusal_to_overwrite(self):
        bundles = self.root / "bundles"
        first = capture(bundles, self.checkpoint, self.aux)
        self.assertEqual(capture(bundles, self.checkpoint, self.aux)["generation"], first["generation"])
        restored = self.root / "restored"
        restore(bundles, first["generation"], restored)
        self.assertEqual(load_current(restored / "checkpoint")["generation"], first["checkpoint_generation"])
        self.assertEqual(json.loads((restored / "cache" / "genre-queue.json").read_text()), {"schema_version": 1, "jobs": {}})
        with self.assertRaisesRegex(ValueError, "already exists"):
            restore(bundles, first["generation"], restored)

    def test_corruption_and_interrupted_restore_fail_safely(self):
        bundles = self.root / "bundles"
        manifest = capture(bundles, self.checkpoint, self.aux)
        generation = manifest["generation"]
        target = self.root / "restored"
        with patch("engine.runtime_bundle.os.rename", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                restore(bundles, generation, target)
        self.assertFalse(target.exists())
        cache = bundles / generation / "cache" / "genre-cache.json"
        cache.write_text("{}")
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify(bundles, generation)
        with self.assertRaises(ValueError):
            restore(bundles, generation, target)
        self.assertFalse(target.exists())

    def test_restore_refuses_dangling_symlink_destination(self):
        bundles = self.root / "bundles"
        manifest = capture(bundles, self.checkpoint, self.aux)
        target = self.root / "restored"
        target.symlink_to(self.root / "missing")
        with self.assertRaisesRegex(ValueError, "already exists"):
            restore(bundles, manifest["generation"], target)
        self.assertTrue(target.is_symlink())

    def test_v2_preserves_both_enrichment_caches_and_rejects_bad_schema(self):
        apple = self.root / "apple.json"
        wiki = self.root / "wikidata.json"
        apple.write_text(json.dumps({"schema_version": 1, "records": {}, "wikidata_artists": {}}))
        wiki.write_text(json.dumps({"schema_version": 1, "artists": {}}))
        aux = {**self.aux, "apple-cache.json": apple, "wikidata-genre-cache.json": wiki}
        bundles = self.root / "bundles"
        manifest = capture(bundles, self.checkpoint, aux)
        self.assertEqual(manifest["schema_version"], 2)
        target = self.root / "restored"
        restore(bundles, manifest["generation"], target)
        self.assertEqual(json.loads((target / "cache" / "apple-cache.json").read_text())["records"], {})
        self.assertEqual(json.loads((target / "cache" / "wikidata-genre-cache.json").read_text())["artists"], {})
        apple.write_text(json.dumps({"schema_version": 1, "records": {"bad": {}}}))
        with self.assertRaises(ValueError):
            capture(bundles, self.checkpoint, aux)

