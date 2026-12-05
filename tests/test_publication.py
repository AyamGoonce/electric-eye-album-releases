from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engine.checkpoint import create_checkpoint
from engine.export import build_export
from engine.inventory import empty_state, reconcile_all
from engine.publication import current, publish, rollback, verify


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.checkpoint = Path(self.tmp.name, "checkpoint")
        self.publication = Path(self.tmp.name, "publication")

    def make_checkpoint(self, day, count=12, title="Album"):
        timestamp = f"2026-12-{day:02d}T10:00:00+01:00"
        rows = [{"provider": "Source", "source": "Source", "source_id": str(i),
                 "artist": "Artist " + str(i), "title": title, "release_type": "album",
                 "date": "2027-02-01", "date_precision": "day", "territory": "worldwide",
                 "source_url": "https://example.org/" + str(i), "observed_at": timestamp,
                 "evidence_type": "open_metadata", "verification": "candidate"}
                for i in range(count)]
        state = reconcile_all(empty_state(), {"Source": {"status": "complete", "rows": rows}}, timestamp)["state"]
        create_checkpoint(self.checkpoint, state, build_export(state, generated_at=timestamp))

    def test_publish_idempotent_interruption_and_rollback(self):
        self.make_checkpoint(5)
        first = publish(self.checkpoint, self.publication)["generation"]
        self.assertEqual(publish(self.checkpoint, self.publication)["generation"], first)
        self.make_checkpoint(6, title="New title")
        with patch("engine.publication._promote", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                publish(self.checkpoint, self.publication)
        self.assertEqual(current(self.publication)["manifest"]["generation"], first)
        second = publish(self.checkpoint, self.publication)["generation"]
        self.assertNotEqual(first, second)
        rollback(self.publication, first)
        self.assertEqual(current(self.publication)["manifest"]["generation"], first)
        self.assertEqual(verify(self.publication, second)["manifest"]["generation"], second)

    def test_missing_corrupt_assets_and_checkpoint_cannot_replace_current(self):
        self.make_checkpoint(5)
        first = publish(self.checkpoint, self.publication)["generation"]
        asset = self.publication / "assets" / (first + ".json")
        saved = asset.read_bytes()
        asset.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            verify(self.publication, first)
        with self.assertRaises(ValueError):
            publish(self.checkpoint, self.publication)
        asset.write_bytes(saved)
        asset.unlink()
        with self.assertRaises(FileNotFoundError):
            rollback(self.publication, first)

    def test_identity_loss_and_empty_inventory_fail_closed(self):
        self.make_checkpoint(5)
        first = publish(self.checkpoint, self.publication)["generation"]
        self.make_checkpoint(6, count=2)
        with self.assertRaisesRegex(ValueError, "identities"):
            publish(self.checkpoint, self.publication)
        self.assertEqual(current(self.publication)["manifest"]["generation"], first)
        with self.assertRaises(ValueError):
            rollback(self.publication, "../escape")

    def test_malformed_checkpoint_fails_before_promotion(self):
        self.make_checkpoint(5)
        first = publish(self.checkpoint, self.publication)["generation"]
        generation = (self.checkpoint / "CURRENT").read_text().strip()
        (self.checkpoint / generation / "export.json").write_text("{}")
        with self.assertRaises(ValueError):
            publish(self.checkpoint, self.publication)
        self.assertEqual(current(self.publication)["manifest"]["generation"], first)

    def test_inventory_collapse_fails_with_stable_ids(self):
        self.make_checkpoint(5)
        first = publish(self.checkpoint, self.publication)["generation"]
        from engine.checkpoint import load_current
        state = load_current(self.checkpoint)["state"]
        timestamp = "2026-12-06T10:00:00+01:00"
        rows = []
        for i, record in enumerate(state["records"].values()):
            row = dict(next(iter(record["observations"].values())))
            row["observed_at"] = timestamp
            if i >= 2:
                row["date"] = "2026-01-01"
            rows.append(row)
        changed = reconcile_all(state, {"Source": {"status": "complete", "rows": rows}}, timestamp)["state"]
        create_checkpoint(self.checkpoint, changed, build_export(changed, generated_at=timestamp))
        with self.assertRaisesRegex(ValueError, "collapse"):
            publish(self.checkpoint, self.publication)
        self.assertEqual(current(self.publication)["manifest"]["generation"], first)

    def test_provisional_artist_url_cannot_be_published(self):
        from engine.checkpoint import load_current
        self.make_checkpoint(5)
        state = load_current(self.checkpoint)["state"]
        record = next(iter(state["records"].values()))
        url = "https://archive.electriceyerock.com/artist/example/"
        record["enrichment"] = {"electric_eye_artist_url": url, "electric_eye_artist_match": {"artist_url": url, "match_status": "provisional_name", "evidence": []}}
        create_checkpoint(self.checkpoint, state, build_export(state, generated_at="2026-12-06T10:00:00+01:00"))
        with self.assertRaisesRegex(ValueError, "unverified Electric Eye"):
            publish(self.checkpoint, self.publication)

