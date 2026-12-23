from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

from engine.core_bootstrap import candidate, main
from preview.production import publish, rollback
from preview.build_preview import build
from tests import test_core_bootstrap as fixture_module


class ProductionPreviewTests(unittest.TestCase):
    def test_wikipedia_factual_genre_has_revision_and_license_credits(self):
        fixture = fixture_module.CoreBootstrapTests(); fixture.setUp()
        fixture.releases["releases"][0]["release-events"][0]["date"] = "2099-01-29"
        row = candidate(fixture_module.GROUP, fixture.group, fixture.releases, observed_at=fixture_module.NOW.isoformat(), today=date(2098, 12, 8))
        batch = {"status": "complete", "rows": [row], "research": []}
        policy = {"schema_version": 1, "approved_sources": ["MusicBrainz core release events"],
                  "approved_caches": ["cache/apple-cache.json", "cache/electric-eye-cache.json", "cache/genre-cache.json", "cache/genre-queue.json", "cache/release-metadata-cache.json", "cache/wikidata-genre-cache.json"],
                  "derived_state_reviewed": True, "source_run_metadata_reviewed": True}
        stamp = fixture_module.NOW.isoformat()
        url = "https://en.wikipedia.org/w/index.php?title=Artist&oldid=123"
        wiki = {"schema_version": 1, "artists": {fixture_module.ARTIST: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": [], "checked_at": stamp}},
                "wikipedia_facts": {fixture_module.ARTIST: {"entity": "https://www.wikidata.org/entity/Q123", "identity_name": "Artist", "wikidata_name": "Artist", "checked_at": stamp,
                    "articles": {"en": {"status": "resolved", "source_url": url, "revision_id": 123, "labels": ["folk"], "checked_at": stamp, "scope": "artist", "license": "CC BY-SA 4.0", "method": "infobox"}}}}}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch("engine.core_bootstrap.collect", return_value=(batch, {"accepted": 1})), redirect_stdout(StringIO()):
                main(["--group", fixture_module.GROUP, "--checkpoint-root", str(path / "checkpoint"), "--bundle-root", str(path / "bundle")])
            with redirect_stdout(StringIO()):
                pointer = publish(path / "bundle", path / "out", policy, expected_current="absent", wikidata_cache=wiki)
            payload = json.loads((path / "out" / pointer["asset"]).read_text())
            self.assertEqual(payload["releases"][0]["genres"], ["folk"])
            self.assertTrue(any(x["url"] == url for x in payload["attributions"]))
            self.assertTrue(any(x["url"] == "https://creativecommons.org/licenses/by-sa/4.0/" for x in payload["attributions"]))

    def test_cover_art_publication_exclusion_and_rollback_guard(self):
        from engine.core_artwork_refresh import extract
        from engine.runtime_bundle import restore, capture
        fixture = fixture_module.CoreBootstrapTests(); fixture.setUp()
        fixture.releases["releases"][0]["release-events"][0]["date"] = "2099-01-29"
        row = candidate(fixture_module.GROUP, fixture.group, fixture.releases, observed_at=fixture_module.NOW.isoformat(), today=date(2098, 12, 8))
        batch = {"status": "complete", "rows": [row], "research": []}
        policy = {"schema_version": 1, "approved_sources": ["MusicBrainz core release events"],
                  "approved_caches": ["cache/apple-cache.json", "cache/electric-eye-cache.json", "cache/genre-cache.json", "cache/genre-queue.json", "cache/release-metadata-cache.json", "cache/release-metadata-cache.json#musicbrainz-core-labels", "cache/release-metadata-cache.json#cover-art-archive", "cache/wikidata-genre-cache.json"],
                  "derived_state_reviewed": True, "source_run_metadata_reviewed": True}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch("engine.core_bootstrap.collect", return_value=(batch, {"accepted": 1})), redirect_stdout(StringIO()):
                main(["--group", fixture_module.GROUP, "--checkpoint-root", str(path / "checkpoint"), "--bundle-root", str(path / "bundle")])
            generation = (path / "bundle" / "CURRENT").read_text().strip()
            restored = path / "restored"; restore(path / "bundle", generation, restored)
            cache_path = restored / "cache" / "release-metadata-cache.json"
            cache = json.loads(cache_path.read_text())
            rid = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
            url = f"https://coverartarchive.org/release/{rid}/123-500.jpg"
            payload = {"release": f"https://musicbrainz.org/release/{rid}", "images": [{"id": 123, "front": True, "approved": True, "thumbnails": {"500": url}}]}
            cache['cover_art'] = {fixture_module.GROUP: extract(fixture_module.GROUP, payload, fixture_module.NOW)}
            cache['cover_art_exclusions'] = {'release_groups': [], 'images': []}
            cache_path.write_text(json.dumps(cache))
            aux = {p.name: p for p in (restored / "cache").iterdir()}
            capture(path / "bundle2", restored / "checkpoint", aux)
            output = path / "out"
            denied = dict(policy, approved_caches=[x for x in policy["approved_caches"] if "#cover-art-archive" not in x])
            with self.assertRaisesRegex(ValueError, "Retention approval"):
                publish(path / "bundle2", output, denied, expected_current="absent")
            with redirect_stdout(StringIO()):
                first = publish(path / "bundle2", output, policy, expected_current="absent")
            release = json.loads((output / first['asset']).read_text())['releases'][0]
            self.assertEqual(release['artwork_url'], url)
            self.assertEqual(release['artwork_rights_status'], 'copyright_applies_permission_not_established')
            cache['cover_art_exclusions']['release_groups'].append(fixture_module.GROUP)
            cache_path.write_text(json.dumps(cache))
            capture(path / "bundle3", restored / "checkpoint", aux)
            with redirect_stdout(StringIO()):
                second = publish(path / "bundle3", output, policy, expected_current=first['asset'])
            self.assertIsNone(json.loads((output / second['asset']).read_text())['releases'][0]['artwork_url'])
            with self.assertRaisesRegex(ValueError, 'not approved'):
                rollback(output, first['asset'], expected_current=second['asset'])
            cache['cover_art_exclusions']['release_groups'].clear()
            cache_path.write_text(json.dumps(cache))
            capture(path / "bundle4", restored / "checkpoint", aux)
            with redirect_stdout(StringIO()):
                restored_pointer = publish(path / "bundle4", output, policy, expected_current=second['asset'])
            self.assertEqual(json.loads((output / restored_pointer['asset']).read_text())['releases'][0]['artwork_url'], url)

    def test_cc0_label_cache_projects_through_private_bundle(self):
        from engine.core_label_refresh import refresh
        from engine.runtime_bundle import restore, capture
        fixture = fixture_module.CoreBootstrapTests(); fixture.setUp()
        fixture.releases["releases"][0]["release-events"][0]["date"] = "2099-01-29"
        row = candidate(fixture_module.GROUP, fixture.group, fixture.releases, observed_at=fixture_module.NOW.isoformat(), today=date(2098, 12, 8))
        batch = {"status": "complete", "rows": [row], "research": []}
        policy = {"schema_version": 1, "approved_sources": ["MusicBrainz core release events"],
                  "approved_caches": ["cache/apple-cache.json", "cache/electric-eye-cache.json", "cache/genre-cache.json", "cache/genre-queue.json", "cache/release-metadata-cache.json", "cache/release-metadata-cache.json#musicbrainz-core-labels", "cache/wikidata-genre-cache.json"],
                  "derived_state_reviewed": True, "source_run_metadata_reviewed": True}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch("engine.core_bootstrap.collect", return_value=(batch, {"accepted": 1})), redirect_stdout(StringIO()):
                main(["--group", fixture_module.GROUP, "--checkpoint-root", str(path / "checkpoint"), "--bundle-root", str(path / "bundle")])
            generation = (path / "bundle" / "CURRENT").read_text().strip()
            restored = path / "restored"
            restore(path / "bundle", generation, restored)
            cp = (restored / "checkpoint" / "CURRENT").read_text().strip()
            export = json.loads((restored / "checkpoint" / cp / "export.json").read_text())
            cache_path = restored / "cache" / "release-metadata-cache.json"
            cache = json.loads(cache_path.read_text())
            payload = {"release-count": 1, "releases": [{"id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc", "date": "2099-01-29", "country": "FR", "status": "Official", "label-info": [{"label": {"name": "Qualified Label"}}]}]}
            cache, report = refresh(export, cache, now=fixture_module.NOW, fetch=lambda _: payload)
            self.assertEqual(report["matched"], 1)
            cache_path.write_text(json.dumps(cache))
            aux = {p.name: p for p in (restored / "cache").iterdir()}
            capture(path / "bundle2", restored / "checkpoint", aux)
            with redirect_stdout(StringIO()):
                pointer = publish(path / "bundle2", path / "out", policy, expected_current="absent")
            release = json.loads((path / "out" / pointer["asset"]).read_text())["releases"][0]
            self.assertIn({"name": "Qualified Label"}, release["labels"])
            denied = dict(policy, approved_caches=[x for x in policy["approved_caches"] if "#musicbrainz" not in x])
            with self.assertRaisesRegex(ValueError, "Retention approval"):
                publish(path / "bundle2", path / "out2", denied, expected_current="absent")

    def test_local_publication_rollback_and_failure_guard(self):
        fixture = fixture_module.CoreBootstrapTests(); fixture.setUp()
        fixture.releases["releases"][0]["release-events"][0]["date"] = "2099-01-29"
        row = candidate(fixture_module.GROUP, fixture.group, fixture.releases, observed_at=fixture_module.NOW.isoformat(), today=date(2098, 12, 8))
        batch = {"status": "complete", "rows": [row], "research": []}
        policy = {"schema_version": 1, "approved_sources": ["MusicBrainz core release events"],
                  "approved_caches": ["cache/apple-cache.json", "cache/electric-eye-cache.json", "cache/genre-cache.json", "cache/genre-queue.json", "cache/release-metadata-cache.json", "cache/wikidata-genre-cache.json"],
                  "derived_state_reviewed": True, "source_run_metadata_reviewed": True}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch("engine.core_bootstrap.collect", return_value=(batch, {"accepted": 1})), redirect_stdout(StringIO()):
                main(["--group", fixture_module.GROUP, "--checkpoint-root", str(path / "checkpoint"), "--bundle-root", str(path / "bundle")])
            output = path / "production"
            presentation = {"schema_version": 1, "separate": ["separate-id"], "groups": [["one", "two"]]}
            mappings = {"schema_version": 1, "labels": {"example": {"canonical_name": "Example", "aliases": [], "official_label_url": "https://example.test/"}}}
            with patch("preview.production.build", wraps=build) as projector, redirect_stdout(StringIO()):
                first = publish(path / "bundle", output, policy, expected_current="absent", presentation_policy=presentation, label_mappings=mappings)
            self.assertEqual(projector.call_args.kwargs["label_mappings"], mappings)
            self.assertEqual(projector.call_args.kwargs["reviewed_groups"], [["one", "two"]])
            self.assertEqual(projector.call_args.kwargs["separate"], {"separate-id"})
            with self.assertRaisesRegex(ValueError, "presentation policy"):
                publish(path / "bundle", output, policy, expected_current=first["asset"], presentation_policy={})
            raw = (output / first["asset"]).read_bytes()
            self.assertEqual(sha256(raw).hexdigest(), first["sha256"])
            self.assertEqual(json.loads(raw)["mode"], "public-production")
            self.assertEqual(json.loads(raw)["attributions"], [])
            self.assertEqual(json.loads(raw)["attribution_sources"][0]["name"], "MusicBrainz")
            with self.assertRaisesRegex(ValueError, "pointer changed"):
                publish(path / "bundle", output, policy, expected_current="absent")
            denied = dict(policy, approved_sources=[])
            with self.assertRaises(ValueError):
                publish(path / "bundle", output, denied, expected_current=first["asset"])
            self.assertEqual(json.loads((output / "current.json").read_bytes()), first)
            with self.assertRaisesRegex(ValueError, "not approved"):
                rollback(output, "releases-" + "a" * 64 + ".json", expected_current=first["asset"])
            wiki = {"schema_version": 1, "artists": {fixture_module.ARTIST: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": ["folk"], "checked_at": fixture_module.NOW.isoformat()}}}
            with redirect_stdout(StringIO()):
                second = publish(path / "bundle", output, policy, expected_current=first["asset"], wikidata_cache=wiki)
            self.assertNotEqual(first["asset"], second["asset"])
            with self.assertRaisesRegex(ValueError, "pointer changed"):
                rollback(output, first["asset"], expected_current=first["asset"])
            (output / first["asset"]).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                rollback(output, first["asset"], expected_current=second["asset"])
            self.assertEqual(json.loads((output / "current.json").read_bytes()), second)
            (output / first["asset"]).write_bytes(raw)
            self.assertEqual(rollback(output, first["asset"], expected_current=second["asset"]), first)
            self.assertEqual(json.loads((output / "current.json").read_bytes()), first)
