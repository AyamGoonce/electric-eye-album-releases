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
            with patch("preview.production.build", wraps=build) as projector, redirect_stdout(StringIO()):
                first = publish(path / "bundle", output, policy, expected_current="absent", presentation_policy=presentation)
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
