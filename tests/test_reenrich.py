from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from engine.checkpoint import create_checkpoint, load_current
from engine.editorial import DEFAULT_POLICY
from engine.reenrich import rebuild
from tests import test_checkpoint


class ReenrichTests(unittest.TestCase):
    def test_existing_observations_and_first_seen_survive(self):
        helper = test_checkpoint.CheckpointTests()
        state, export = helper.state_and_export()
        with tempfile.TemporaryDirectory() as root:
            create_checkpoint(root, state, export)
            before = load_current(root)["state"]
            rebuild(root, registry=helper.registry(), policy=deepcopy(DEFAULT_POLICY), evidence={},
                    metadata_cache=None, label_mappings=None, genre_cache=None, electric_eye_cache=None,
                    generated_at="2026-12-06T10:00:00+01:00")
            after = load_current(root)["state"]
            self.assertEqual(before["source_runs"], after["source_runs"])
            old = next(iter(before["records"].values()))
            new = next(iter(after["records"].values()))
            self.assertEqual(old["id"], new["id"])
            self.assertEqual(old["observations"], new["observations"])
            self.assertEqual(old["date_history"], new["date_history"])

    def test_missing_checkpoint_does_not_create_state(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError, "existing checkpoint"):
                rebuild(root, registry=[], policy=DEFAULT_POLICY, evidence={}, metadata_cache=None,
                        label_mappings=None, genre_cache=None, electric_eye_cache=None)
            self.assertFalse(Path(root, "CURRENT").exists())

    def test_expiration_uses_paris_date_without_changing_observations(self):
        helper = test_checkpoint.CheckpointTests()
        state, export = helper.state_and_export()
        with tempfile.TemporaryDirectory() as root:
            create_checkpoint(root, state, export)
            rebuild(root, registry=helper.registry(), policy=deepcopy(DEFAULT_POLICY), evidence={},
                    metadata_cache=None, label_mappings=None, genre_cache=None, electric_eye_cache=None,
                    generated_at="2027-01-15T23:30:00+00:00")
            current = load_current(root)["state"]
            self.assertEqual(next(iter(current["records"].values()))["status"], "past")
            self.assertEqual(current["source_runs"], state["source_runs"])

