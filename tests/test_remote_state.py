from copy import deepcopy
import json
from unittest.mock import patch

from engine.remote_state import publish, recover, rollback
from engine.runtime_bundle import capture, verify
from tests.test_runtime_bundle import RuntimeBundleTests


class MemoryRemote:
    def __init__(self):
        self.payloads = {}; self.current = None; self.version = None; self.counter = 0
        self.is_private = True; self.corrupt = False; self.interrupt = False
    def private(self): return self.is_private
    def pointer(self): return deepcopy(self.current), self.version
    def create(self, generation, digest, payload):
        self.counter += 1
        if self.interrupt: raise OSError("interrupted")
        self.payloads[self.counter] = payload
        return {"generation": generation, "sha256": digest, "release_id": self.counter, "asset_id": self.counter}
    def download(self, record):
        payload = self.payloads[record["asset_id"]]
        return payload + b"bad" if self.corrupt else payload
    def advance(self, pointer, *, expected_version):
        if self.version != expected_version: raise ValueError("stale")
        self.current = deepcopy(pointer); self.version = str(int(self.version or "0") + 1)
    def delete(self, record): del self.payloads[record["release_id"]]


class RemoteStateTests(RuntimeBundleTests):
    policy = {"schema_version": 1, "approved_sources": ["Source"],
              "approved_caches": ["cache/genre-cache.json", "cache/genre-cache.json#nonempty", "cache/genre-queue.json", "cache/release-metadata-cache.json", "cache/electric-eye-cache.json"],
              "derived_state_reviewed": True, "source_run_metadata_reviewed": True}
    def generation(self, n):
        identifier = "00000000-0000-4000-8000-000000000001"
        self.aux["genre-cache.json"].write_text(json.dumps({"schema_version": 1, "release_groups": {}, "artists": {identifier: {"retrieved_at": "2026-12-0" + str(n) + "T12:00:00+00:00", "genres": ["folk"]}}}))
        return capture(self.root / "bundles", self.checkpoint, self.aux)["generation"]

    def test_promote_recover_rollback_and_bounded_retention(self):
        remote = MemoryRemote(); generations = []
        for n in range(1, 5):
            generation = self.generation(n); generations.append(generation)
            result = publish(remote, self.root / "bundles", generation, consent=True, expected_version=remote.version, retention_policy=self.policy)
            self.assertEqual(result["prune_failures"], [])
        self.assertEqual(len(remote.payloads), 3)
        target = self.root / "fresh"
        recover(remote, target, consent=True)
        self.assertEqual(verify(target, generations[3])["generation"], generations[3])
        rollback(remote, generations[1], consent=True, expected_version=remote.version)
        self.assertEqual(remote.current["generations"][0]["generation"], generations[1])
        self.assertEqual(verify(self.root / "rollback", recover(remote, self.root / "rollback", consent=True)["generation"])["generation"], generations[1])

    def test_failure_does_not_replace_pointer_or_delete_retained_state(self):
        remote = MemoryRemote(); generation = self.generation(1)
        publish(remote, self.root / "bundles", generation, consent=True, expected_version=None, retention_policy=self.policy)
        pointer = deepcopy(remote.current); old_version = remote.version
        with self.assertRaisesRegex(ValueError, "Stale"):
            publish(remote, self.root / "bundles", generation, consent=True, expected_version=None, retention_policy=self.policy)
        remote.corrupt = True
        with self.assertRaisesRegex(ValueError, "verification"):
            publish(remote, self.root / "bundles", generation, consent=True, expected_version=old_version, retention_policy=self.policy)
        self.assertEqual(pointer, remote.current)
        with self.assertRaises(ValueError): recover(remote, self.root / "corrupt", consent=True)
        remote.corrupt = False; remote.interrupt = True
        with self.assertRaises(OSError): publish(remote, self.root / "bundles", generation, consent=True, expected_version=old_version, retention_policy=self.policy)
        self.assertEqual(pointer, remote.current)
        remote.is_private = False
        with self.assertRaisesRegex(ValueError, "private"): recover(remote, self.root / "unsafe", consent=True)
        with self.assertRaisesRegex(ValueError, "permission"): recover(remote, self.root / "unsafe", consent=False)

    def test_interrupted_pointer_advance_never_prunes(self):
        remote = MemoryRemote(); generation = self.generation(1)
        publish(remote, self.root / "bundles", generation, consent=True, expected_version=None, retention_policy=self.policy)
        old = deepcopy(remote.current)
        with patch.object(remote, "advance", side_effect=OSError("failed")):
            with self.assertRaises(OSError): publish(remote, self.root / "bundles", generation, consent=True, expected_version=remote.version, retention_policy=self.policy)
        self.assertEqual(old, remote.current)
        self.assertIn(old["generations"][0]["release_id"], remote.payloads)

    def test_unapproved_source_or_cache_never_uploads(self):
        remote = MemoryRemote(); generation = self.generation(1)
        policy = dict(self.policy, approved_sources=[])
        with self.assertRaisesRegex(ValueError, "Retention approval missing"):
            publish(remote, self.root / "bundles", generation, consent=True, expected_version=None, retention_policy=policy)
        self.assertEqual(remote.counter, 0)
        policy = dict(self.policy, approved_caches=[])
        with self.assertRaisesRegex(ValueError, "Retention approval missing"):
            publish(remote, self.root / "bundles", generation, consent=True, expected_version=None, retention_policy=policy)
        self.assertEqual(remote.counter, 0)
