from hashlib import sha256
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from engine.runtime_bundle import capture, verify
from engine.state_archive import archive_bytes, install_archive
from tests.test_runtime_bundle import RuntimeBundleTests


class StateArchiveTests(RuntimeBundleTests):
    def test_archive_roundtrip_is_deterministic_and_checked(self):
        root = self.root / "bundles"
        generation = capture(root, self.checkpoint, self.aux)["generation"]
        payload = archive_bytes(root, generation)
        self.assertEqual(payload, archive_bytes(root, generation))
        target = self.root / "remote-restore"
        install_archive(payload, target, generation, sha256(payload).hexdigest())
        self.assertEqual(verify(target, generation)["generation"], generation)
        with self.assertRaisesRegex(ValueError, "already exists"):
            install_archive(payload, target, generation, sha256(payload).hexdigest())
        with self.assertRaisesRegex(ValueError, "checksum"):
            install_archive(payload, self.root / "bad", generation, "0" * 64)

    def test_traversal_and_interrupted_install_never_promote(self):
        root = self.root / "bundles"
        generation = capture(root, self.checkpoint, self.aux)["generation"]
        payload = archive_bytes(root, generation)
        buffer = BytesIO()
        with ZipFile(BytesIO(payload)) as source, ZipFile(buffer, "w") as target:
            for item in source.infolist(): target.writestr(item, source.read(item))
            target.writestr(generation + "/../escape", "bad")
        malicious = buffer.getvalue()
        dest = self.root / "bad"
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            install_archive(malicious, dest, generation, sha256(malicious).hexdigest())
        self.assertFalse((dest / generation).exists())
        with patch("engine.state_archive.os.rename", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                install_archive(payload, dest, generation, sha256(payload).hexdigest())
        self.assertFalse((dest / generation).exists())

    def test_tampered_inner_file_rejected_even_with_new_outer_checksum(self):
        root = self.root / "bundles"
        generation = capture(root, self.checkpoint, self.aux)["generation"]
        payload = archive_bytes(root, generation)
        buffer = BytesIO()
        with ZipFile(BytesIO(payload)) as source, ZipFile(buffer, "w") as target:
            for item in source.infolist():
                data = source.read(item)
                if item.filename.endswith("cache/genre-cache.json"):
                    data = b"{}"
                target.writestr(item, data)
        altered = buffer.getvalue()
        dest = self.root / "tampered"
        with self.assertRaisesRegex(ValueError, "checksum"):
            install_archive(altered, dest, generation, sha256(altered).hexdigest())
        self.assertFalse((dest / generation).exists())
