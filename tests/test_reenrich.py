from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from engine.checkpoint import create_checkpoint, load_current
from engine.editorial import DEFAULT_POLICY
from engine.reenrich import rebuild
from tests import test_checkpoint


class ReenrichTests(unittest.TestCase):
    def test_verified_apple_match_is_checkpointed_and_survives_offline_rebuild(self):
        helper = test_checkpoint.CheckpointTests()
        state, _ = helper.state_and_export()
        artist_id = "7d7017cd-96bd-4b13-bddc-58fcb7e1ce15"
        record = next(iter(state["records"].values()))
        record["identity"]["artist_ids"] = [artist_id]
        from engine.export import build_export
        export = build_export(state, generated_at=helper.observed)
        row = export["releases"][0]
        identity = {key: row.get(key) for key in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
        cache = {"records": {row["id"]: {"identity": identity, "result": {
            "status": "verified", "storefront": "fr", "artist_id": 10, "album_id": 20,
            "artist_identity_provenance": "https://musicbrainz.org/artist/" + artist_id,
            "album_url": "https://music.apple.com/fr/album/album/20",
            "artist_url": "https://music.apple.com/fr/artist/artist/10",
            "artwork_url": "https://is1-ssl.mzstatic.com/image.jpg",
            "artwork_provenance": "Apple Search API", "artwork_usage": "apple_promotional_badge_required"}}}}
        with tempfile.TemporaryDirectory() as root:
            create_checkpoint(root, state, export)
            kwargs = dict(registry=helper.registry(), policy=deepcopy(DEFAULT_POLICY), evidence={},
                          metadata_cache=None, label_mappings=None, genre_cache=None,
                          electric_eye_cache=None, generated_at="2026-12-06T10:00:00+01:00")
            rebuild(root, apple_cache=cache, **kwargs)
            match = load_current(root)["export"]["releases"][0]["apple_music"]
            self.assertIn("l=en&at=1010lScn", match["album_url"])
            self.assertEqual(match["artwork_usage"], "apple_promotional_badge_required")
            rebuild(root, **kwargs)
            self.assertEqual(load_current(root)["export"]["releases"][0]["apple_music"], match)
            from engine.apple_evidence import valid_stored_match
            altered = deepcopy(load_current(root)["export"]["releases"][0])
            altered["candidate_dates"] = ["2027-01-22"]
            self.assertFalse(valid_stored_match(altered, match))

    def test_wikidata_cache_is_exported_and_survives_offline_rebuild(self):
        helper = test_checkpoint.CheckpointTests()
        state, _ = helper.state_and_export()
        identifier = "7d7017cd-96bd-4b13-bddc-58fcb7e1ce15"
        next(iter(state["records"].values()))["identity"]["artist_ids"] = [identifier]
        from engine.export import build_export
        export = build_export(state, generated_at=helper.observed)
        cache = {"schema_version": 1, "artists": {identifier: {
            "status": "matched", "entity": "https://www.wikidata.org/entity/Q42",
            "labels": ["jazz"], "checked_at": helper.observed}}}
        with tempfile.TemporaryDirectory() as root:
            create_checkpoint(root, state, export)
            kwargs = dict(registry=helper.registry(), policy=deepcopy(DEFAULT_POLICY), evidence={},
                          metadata_cache=None, label_mappings=None, genre_cache=None,
                          electric_eye_cache=None, generated_at="2026-12-06T10:00:00+01:00")
            rebuild(root, wikidata_cache=cache, **kwargs)
            row = load_current(root)["export"]["releases"][0]
            self.assertEqual(row["genres"], ["jazz"])
            self.assertEqual(row["genre_classifications"][0]["status"], "strongly_supported")
            self.assertEqual(row["genre_evidence"][0]["scope"], "artist")
            rebuild(root, **kwargs)
            self.assertEqual(load_current(root)["export"]["releases"][0]["genres"], ["jazz"])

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

