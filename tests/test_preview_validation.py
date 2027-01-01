import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from engine.preview_validation import stamp, check, require_same_projection, diagnostics


class PreviewValidationTests(unittest.TestCase):
    def fixture(self, path):
        payload = {"schema_version": 1, "mode": "public-test", "generated_at": "2027-01-01T01:00:00+00:00", "count": 2,
                   "releases": [{"id": "future", "artist": "Band", "title": "Album", "date": "2099-01-01",
                                 "genres": ["jazz"], "genre_scope": "album", "genre_status": "confirmed"},
                                {"id": "expired", "artist": "Band", "title": "Past", "date": "2025-01-01", "genres": []}]}
        raw = json.dumps(payload).encode()
        digest = hashlib.sha256(raw).hexdigest()
        asset = "releases-" + digest + ".json"
        (path / asset).write_bytes(raw)
        (path / "current.json").write_text(json.dumps({"asset": asset, "sha256": digest, "count": 2, "generated_at": payload["generated_at"]}))
        return payload

    def test_stamp_matches_exact_export_and_all_cache_inputs(self):
        inputs = {k: {} for k in ("wikidata", "apple", "electric_eye", "reviewed")}
        report = {"prepublication_genre_audit": {"evaluated_candidates": 2, "unclassified_candidates": 1,
                  "without_exact_core_identity": 1, "fresh_candidates_still_unclassified": 1}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            payload = self.fixture(path)
            with patch("engine.preview_validation.snapshot", return_value={"export_sha256":"a"*64,"generation_sha256":"b"*64}):
                proof = stamp(tmp, path, inputs, report)
                (path / "genre-validation.json").write_text(json.dumps(proof))
                self.assertEqual(check(tmp, path, inputs), payload)
                with self.assertRaisesRegex(ValueError, "matching validated preview"):
                    check(tmp, path, dict(inputs, wikidata={"modified": 1}))
                with self.assertRaisesRegex(ValueError, "Missing validation"):
                    check(tmp, path, {"wikidata": {}})
            with patch("engine.preview_validation.snapshot", return_value={"export_sha256":"a"*64,"generation_sha256":"c"*64}):
                with self.assertRaisesRegex(ValueError, "matching validated preview"):
                    check(tmp, path, inputs)
            pointer = json.loads((path / "current.json").read_text())
            (path / pointer["asset"]).write_bytes(b"corrupted")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                check(tmp, path, inputs)

    def test_unchecked_rows_or_genres_rejected_but_expiration_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            preview=self.fixture(Path(tmp))
            current={"releases": [preview["releases"][0]]}
            require_same_projection(current, preview, today="2027-01-01")
            with self.assertRaisesRegex(ValueError, "differs"):
                require_same_projection({"releases": [dict(current["releases"][0], genres=[])]}, preview, today="2027-01-01")
            with self.assertRaisesRegex(ValueError, "differs"):
                require_same_projection({"releases": [*current["releases"], dict(current["releases"][0], id="new")]}, preview, today="2027-01-01")
            with self.assertRaisesRegex(ValueError, "differs"):
                require_same_projection({"releases": []}, preview, today="2027-01-01")
        with self.assertRaises(ValueError):
            diagnostics({"evaluated_candidates": 1})


if __name__ == "__main__":
    unittest.main()
