from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from preview.rollback_preview import rollback


class PreviewRollbackTests(unittest.TestCase):
    def test_compare_and_swap_rejects_unsafe_assets_and_corruption(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def asset(payload):
                raw = json.dumps(payload).encode()
                name = "releases-" + sha256(raw).hexdigest() + ".json"
                (root / name).write_bytes(raw)
                return name
            payload = {"schema_version": 1, "mode": "public-test", "generated_at": "2026-12-06T12:00:00+01:00", "count": 1, "attribution": "", "releases": [{"id": "one", "artist": "Artist", "title": "Album", "date": "2027-01-01", "source": "", "source_url": ""}]}
            target = asset(payload)
            current = asset(dict(payload, generated_at="2026-12-07T12:00:00+01:00"))
            (root / "approved-assets.json").write_text(json.dumps({"schema_version": 1, "assets": [target, current]}))
            (root / "current.json").write_text(json.dumps({"asset": current, "sha256": current[9:-5]}))
            with self.assertRaisesRegex(ValueError, "changed"):
                rollback(root, target, "releases-" + "c" * 64 + ".json")
            result = rollback(root, target, current)
            self.assertEqual(result["asset"], target)
            payload["releases"][0]["source"] = "Discovery provider"
            unsafe = asset(payload)
            with self.assertRaisesRegex(ValueError, "not approved"):
                rollback(root, unsafe, target)
            (root / "approved-assets.json").write_text(json.dumps({"schema_version": 1, "assets": [target, current, unsafe]}))
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                rollback(root, unsafe, target)
            (root / unsafe).write_text("{}")
            with self.assertRaisesRegex(ValueError, "checksum"):
                rollback(root, unsafe, target)
            self.assertEqual(json.loads((root / "current.json").read_text())["asset"], target)
