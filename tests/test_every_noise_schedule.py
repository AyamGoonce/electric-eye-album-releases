from contextlib import redirect_stdout
from datetime import date
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engine.core_bootstrap import candidate, main
from engine.every_noise import SOURCE, maintain
from engine.every_noise_schedule import (CACHE_NAME, empty_cache, refresh_private,
                                         validate_cache, validate_policy)
from engine.runtime_bundle import capture, restore
from preview.build_preview import build
from preview.rollback_preview import rollback
from engine.retention_audit import audit, enforce
from tests import test_core_bootstrap as fixture_module

POLICY = {"source": SOURCE, "retention_approved": True, "publication_approved": True,
          "immutable_history_approved": True, "basis_url": "https://example.test/permission"}
RETENTION = {"schema_version": 1, "approved_sources": ["MusicBrainz core release events"],
             "approved_caches": ["cache/apple-cache.json", "cache/electric-eye-cache.json",
                                 "cache/genre-cache.json", "cache/genre-queue.json",
                                 "cache/release-metadata-cache.json", "cache/wikidata-genre-cache.json",
                                 "cache/" + CACHE_NAME, "cache/" + CACHE_NAME + "#nonempty"],
             "derived_state_reviewed": True, "source_run_metadata_reviewed": True}


class EveryNoiseScheduleTests(unittest.TestCase):
    def test_default_and_retention_gates_fail_before_network(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / CACHE_NAME
            path.write_text(json.dumps(empty_cache()))
            fail = lambda *a, **k: self.fail("unexpected provider request")
            self.assertEqual(refresh_private(path, [], {}, {}, None, {}, maintain_fn=fail), {"enabled": False})
            self.assertFalse(path.exists())
            with self.assertRaisesRegex(ValueError, "does not approve"):
                refresh_private(path, [], {}, {}, POLICY, {}, maintain_fn=fail)
            with self.assertRaises(ValueError):
                validate_policy(dict(POLICY, immutable_history_approved=False))
            with self.assertRaises(ValueError):
                validate_cache(dict(empty_cache(), raw_payload={"unapproved": "data"}))

    def test_priority_includes_conflicts_and_skips_classified_artists(self):
        from engine.every_noise_schedule import target_releases
        first = {"id": "a", "artist": "Artist", "artist_ids": ["one"]}
        conflict = {"id": "b", "artist": "Other", "artist_ids": ["one"]}
        unrelated = {"id": "c", "artist": "Classified", "artist_ids": ["two"]}
        public = [{"id": "a", "date": "2099-01-01", "genres": []},
                  {"id": "c", "date": "2099-01-01", "genres": ["folk"]}]
        self.assertEqual(target_releases([first, conflict, unrelated], public, empty_cache()), [first, conflict])

    def test_bundle_projection_revocation_and_rollback(self):
        fixture = fixture_module.CoreBootstrapTests(); fixture.setUp()
        fixture.releases["releases"][0]["release-events"][0]["date"] = "2099-01-29"
        row = candidate(fixture_module.GROUP, fixture.group, fixture.releases, observed_at=fixture_module.NOW.isoformat(), today=date(2098, 12, 8))
        batch = {"status": "complete", "rows": [row], "research": []}
        stamp = fixture_module.NOW.isoformat()
        wiki = {"schema_version": 1, "artists": {fixture_module.ARTIST: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": ["folk"], "checked_at": stamp}}}
        spotify = "0123456789ABCDEFGHIJKL"
        def fake_maintain(releases, wiki, cache, **kwargs):
            def claim(value): return {"mainsnak": {"datavalue": {"value": value}}}
            entity = {"Q123": {"id": "Q123", "claims": {"P434": [claim(fixture_module.ARTIST)], "P1902": [claim(spotify)]}}}
            return maintain(releases, wiki, cache, now=fixture_module.NOW, fetch_wiki=lambda _: {"entities": entity}, fetch_genres=lambda _: {spotify: ["jazz", "unmapped example"]}, **kwargs)
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(StringIO()):
            path = Path(temp)
            with patch("engine.core_bootstrap.collect", return_value=(batch, {"accepted": 1})):
                main(["--group", fixture_module.GROUP, "--checkpoint-root", str(path / "checkpoint"), "--bundle-root", str(path / "bundle")])
            generation = (path / "bundle" / "CURRENT").read_text().strip()
            restored = path / "restored"; restore(path / "bundle", generation, restored)
            checkpoint = (restored / "checkpoint" / "CURRENT").read_text().strip()
            export = json.loads((restored / "checkpoint" / checkpoint / "export.json").read_text())
            cache = restored / "cache" / CACHE_NAME
            report = refresh_private(cache, export["releases"], wiki, {}, POLICY, RETENTION, maintain_fn=fake_maintain)
            self.assertEqual(report["genre"]["matched"], 1)
            self.assertEqual(json.loads(cache.read_text())["artists"][fixture_module.ARTIST]["labels"], ["jazz"])
            aux = {p.name: p for p in (restored / "cache").iterdir()}
            manifest = capture(path / "bundle2", restored / "checkpoint", aux)
            self.assertEqual(manifest["schema_version"], 3)
            independent = path / "independent"
            restore(path / "bundle2", manifest["generation"], independent)
            self.assertEqual((independent / "cache" / CACHE_NAME).read_bytes(), cache.read_bytes())
            denied = dict(RETENTION, approved_caches=[n for n in RETENTION["approved_caches"] if CACHE_NAME not in n])
            with self.assertRaisesRegex(ValueError, "Retention approval"):
                enforce(audit(path / "bundle2", manifest["generation"]), denied)
            out = path / "out"
            enforce(audit(path / "bundle2", manifest["generation"]), RETENTION)
            build(path / "bundle2", out, core_only=True, every_noise_policy=POLICY, wikidata_cache=wiki)
            first = json.loads((out / "current.json").read_text())
            first_payload = json.loads((out / first["asset"]).read_text())
            self.assertEqual(first_payload["releases"][0]["genres"], ["folk", "jazz"])
            self.assertTrue(any(x["text"] == SOURCE for x in first_payload["attributions"]))
            self.assertNotIn("unmapped example", json.dumps(first_payload))
            from engine.every_noise_schedule import require_rollback_permission
            with self.assertRaises(ValueError):
                require_rollback_permission(first_payload, dict(POLICY, basis_url="https://example.test/other"))
            refresh_private(cache, [], {}, {}, None, {}, maintain_fn=lambda *a, **k: self.fail("disabled request"))
            aux = {p.name: p for p in (restored / "cache").iterdir()}
            manifest = capture(path / "bundle3", restored / "checkpoint", aux)
            self.assertEqual(manifest["schema_version"], 2)
            build(path / "bundle3", out, core_only=True, wikidata_cache=wiki)
            second = json.loads((out / "current.json").read_text())
            self.assertEqual(json.loads((out / second["asset"]).read_text())["releases"][0]["genres"], ["folk"])
            self.assertNotIn(first["asset"], json.loads((out / "approved-assets.json").read_text())["assets"])
            with self.assertRaises(ValueError):
                rollback(out, first["asset"], expected_current=second["asset"])
            self.assertTrue((out / first["asset"]).exists())  # Immutable Git history is not erased.


if __name__ == "__main__":
    unittest.main()
