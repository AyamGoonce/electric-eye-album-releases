import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from preview.build_preview import build, public_metadata, reject_metadata_loss, reject_upcoming_identity_loss, group_indistinguishable


class PreviewProjectionTests(unittest.TestCase):
    def test_reviewed_group_supports_manual_identity_and_rejects_conflict(self):
        row = {"artist": "Small Band", "title": "Album", "date": "2027-01-01", "genres": [], "labels": [], "artwork_url": None}
        rows = [dict(row, id="one"), dict(row, id="two")]
        export = {"releases": [{"id": i, "artist_ids": [], "release_type": "album", "edition": "original", "catalogue_numbers": []} for i in ("one", "two")]}
        output, aliases = group_indistinguishable(rows, export, reviewed_groups=[["one", "two"]])
        self.assertEqual(len(output), 1)
        self.assertEqual(aliases, {"two": "one"})
        with self.assertRaisesRegex(ValueError, "Invalid reviewed"):
            group_indistinguishable(rows, export, separate={"one"}, reviewed_groups=[["one", "two"]])
        rows[1]["title"] = "Different edition"
        with self.assertRaisesRegex(ValueError, "conflicting"):
            group_indistinguishable(rows, export, reviewed_groups=[["one", "two"]])

    def test_reviewed_group_preserves_verified_identity_and_complementary_metadata(self):
        base = {"artist": "Artist", "title": "Album", "date": "2027-01-29", "genres": [], "labels": [], "artwork_url": None}
        rows = [dict(base, id="a", date_verified=False), dict(base, id="z", date_verified=True, labels=[{"name": "Label", "url": "https://example.org/"}])]
        export = {"releases": [{"id": i, "artist_ids": [], "release_type": "album", "edition": "original", "catalogue_numbers": []} for i in ("a", "z")]}
        out, aliases = group_indistinguishable(rows, export, reviewed_groups=[["a", "z"]])
        self.assertEqual((out[0]["id"], aliases), ("z", {"a": "z"}))
        self.assertEqual(out[0]["labels"][0]["name"], "Label")
        export["releases"][0]["first_seen"] = "2026-12-01T00:00:00+00:00"
        export["releases"][1]["first_seen"] = "2026-12-02T00:00:00+00:00"
        out, aliases = group_indistinguishable(rows, export, reviewed_groups=[["a", "z"]])
        self.assertEqual((out[0]["id"], aliases), ("a", {"z": "a"}))
        self.assertTrue(out[0]["date_verified"])
        rows[0]["artwork_url"] = "https://example.org/one.jpg"
        rows[1]["artwork_url"] = "https://example.org/two.jpg"
        with self.assertRaisesRegex(ValueError, "conflicting metadata"):
            group_indistinguishable(rows, export, reviewed_groups=[["a", "z"]])

    def test_artist_crosswalk_works_without_album_and_rejects_conflict(self):
        release = {"id": "one", "artist_ids": ["id"]}
        apple = {"wikidata_artists": {"id": {"entity": "Q42", "artist_id": 123}}}
        wiki = {"artists": {"id": {"status": "matched", "entity": "https://www.wikidata.org/entity/Q42", "labels": []}}}
        output = public_metadata(release, apple, wiki)
        self.assertIn("/fr/artist/id123?l=en&at=1010lScn", output["artist_url"])
        self.assertIsNone(output["album_url"])
        apple["artists"] = {"id": {"artist_id": 999}}
        self.assertIsNone(public_metadata(release, apple, wiki)["artist_url"])
        wiki["artists"]["id"]["status"] = "ambiguous"
        del apple["artists"]
        self.assertIsNone(public_metadata(release, apple, wiki)["artist_url"])
    def test_distinctive_index_link_precedes_independent_apple_artist(self):
        release = {"id": "one", "artist": "Example Distinctive", "artist_ids": ["id"]}
        eye = {"schema_version": 1, "artists": [{"name": "Example Distinctive", "slug": "example-distinctive", "aliases": [], "alternate_spellings": [], "ambiguity": "distinctive", "has_direct_articles": True}]}
        apple = {"artists": {"id": {"artist_id": 123}}}
        self.assertEqual(public_metadata(release, apple, electric_eye_cache=eye)["artist_url"], "https://archive.electriceyerock.com/artist/example-distinctive/")
        eye["artists"][0]["ambiguity"] = "ambiguous"
        self.assertIn("music.apple.com/fr/artist/id123", public_metadata(release, apple, electric_eye_cache=eye)["artist_url"])

    def test_exact_presentation_duplicates_preserve_backend_and_guard(self):
        base = {"artist": "Helpers Street Boys", "title": "I Seed It That Way (Tous nos plus grands classiques)", "date": "2026-12-06", "genres": [], "labels": [], "artwork_url": None}
        rows = [dict(base, id="one"), dict(base, id="two")]
        backend = {"releases": [{"id": i, "artist_ids": ["same"], "release_type": "album", "edition": "original", "catalogue_numbers": []} for i in ("one", "two")], "record_redirects": {}}
        output, aliases = group_indistinguishable(rows, backend)
        self.assertEqual(len(output), 1)
        self.assertEqual(aliases, {"two": "one"})
        self.assertEqual(len(backend["releases"]), 2)
        reject_upcoming_identity_loss(output, rows, backend, "2026-12-06", aliases)
        self.assertEqual(len(group_indistinguishable(rows, backend, separate={"two"})[0]), 2)
        backend["releases"][1]["edition"] = "deluxe"
        self.assertEqual(len(group_indistinguishable(rows, backend)[0]), 2)
        backend["releases"][1]["edition"] = "original"
        rows[1]["artwork_url"] = "https://example.test/other.jpg"
        self.assertEqual(len(group_indistinguishable(rows, backend)[0]), 2)

    def test_preview_refuses_unverified_bundle(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path / "CURRENT").write_text("a" * 64)
            with patch("preview.build_preview.verify_bundle", side_effect=ValueError("corrupt bundle")):
                with self.assertRaisesRegex(ValueError, "corrupt bundle"):
                    build(path, path / "output")
            self.assertFalse((path / "output").exists())

    def test_existing_metadata_cannot_silently_disappear(self):
        old = [{"id": "one", "labels": [{"name": "Label", "url": "https://label.example/"}], "genres": ["rock"], "artwork_url": "https://example.test/a"}]
        row = {"id": "one", "labels": [{"name": "Label", "url": "https://label.example/"}], "genres": ["rock"], "artwork_url": "https://example.test/b"}
        reject_metadata_loss([row], old)
        for field, value in (("artwork_url", None), ("genres", []), ("labels", []), ("labels", [{"name": "Label"}])):
            altered = dict(row, **{field: value})
            with self.assertRaises(ValueError):
                reject_metadata_loss([altered], old)

    def test_upcoming_identity_loss_requires_expiry_or_valid_redirect(self):
        old = [{"id": "one", "date": "2027-01-15"}]
        with self.assertRaisesRegex(ValueError, "lost an upcoming"):
            reject_upcoming_identity_loss([], old, {"releases": [], "record_redirects": {}}, "2026-12-06")
        reject_upcoming_identity_loss([], old, {"releases": [{"id": "one", "status": "past"}]}, "2026-12-06")
        reject_upcoming_identity_loss([{"id": "two"}], old, {"releases": [], "record_redirects": {"one": "two"}}, "2026-12-06")
        reject_upcoming_identity_loss([], old, {"releases": []}, "2027-01-16")

    def test_only_cleared_artwork_and_verified_internal_link(self):
        release = {"artwork": [{"url": "https://example.test/a.jpg", "usage_rights": "link_only"},
                               {"url": "https://example.test/b.jpg", "usage_rights": "licensed", "provenance": [{"provider": "Electric Eye Editorial"}]}],
                   "electric_eye_artist_match": {"match_status": "identifier_confirmed"},
                   "electric_eye_artist_url": "https://archive.electriceyerock.com/artist/example/"}
        result = public_metadata(release)
        self.assertEqual(result["artwork_url"], "https://example.test/b.jpg")
        self.assertEqual(result["artwork_provenance"], "Electric Eye Editorial")
        self.assertEqual(result["artwork_usage"], "licensed")
        self.assertEqual(result["artist_url"], release["electric_eye_artist_url"])
        release["electric_eye_artist_match"]["match_status"] = "provisional_name"
        self.assertIsNone(public_metadata(release)["artist_url"])
        release["electric_eye_artist_match"]["match_status"] = "identifier_confirmed"
        release["electric_eye_artist_url"] = "https://archive.electriceyerock.com.evil.test/artist/example/"
        self.assertIsNone(public_metadata(release)["artist_url"])

    def test_independent_artwork_survives_apple_match(self):
        release = {"artwork": [{"url": "https://example.test/cover.jpg", "usage_rights": "public_domain", "provenance": [{"provider": "Electric Eye Editorial"}]}]}
        apple = {"album_url": "https://music.apple.com/fr/album/id1", "artist_url": None,
                 "artwork_url": "https://example.test/apple.jpg", "artwork_provenance": "Apple Search API",
                 "artwork_usage": "apple_promotional_badge_required"}
        with patch("preview.build_preview.verified_match", return_value=apple):
            result = public_metadata(release)
        self.assertEqual(result["album_url"], apple["album_url"])
        self.assertEqual(result["artwork_url"], "https://example.test/cover.jpg")
        self.assertEqual(result["artwork_usage"], "public_domain")
        self.assertEqual(result["artwork_provenance"], "Electric Eye Editorial")

    def test_label_url_requires_verified_metadata_and_hides_provenance(self):
        release = {"label_assignments": [{"name": "Label", "entity_type": "record_label",
                    "verification_status": "verified_metadata", "official_label_url": "https://label.example/",
                    "provenance": [{"provider": "MusicBrainz"}]},
                   {"name": "Other", "entity_type": "record_label", "verification_status": "unverified",
                    "provenance": [{"provider": "MusicBrainz"}]}]}
        self.assertEqual(public_metadata(release)["labels"], [{"name": "Label", "url": "https://label.example/"}])

    def test_reviewed_exact_label_mapping_adds_official_link(self):
        release = {"label_assignments": [{"name": "Napalm Records", "entity_type": "record_label", "verification_status": "verified_metadata", "provenance": [{"provider": "MusicBrainz"}]}]}
        mappings = {"labels": {"napalm": {"canonical_name": "Napalm Records", "aliases": [], "official_label_url": "https://label.napalmrecords.com/"}}}
        self.assertEqual(public_metadata(release, label_mappings=mappings)["labels"], [{"name": "Napalm Records", "url": "https://label.napalmrecords.com/"}])
        release["label_assignments"][0]["name"] = "Napalm Records Unrelated"
        self.assertNotIn("url", public_metadata(release, label_mappings=mappings)["labels"][0])

    def test_apple_match_requires_unchanged_identity_and_internal_link_wins(self):
        mbid = "01234567-89ab-cdef-0123-456789abcdef"
        release = {"id": "one", "artist": "Example", "title": "Album", "release_type": "album", "edition": "original", "artist_ids": [mbid], "candidate_dates": ["2027-01-15"], "verified_date": None}
        identity = {name: release.get(name) for name in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
        cache = {"records": {"one": {"identity": identity, "result": {"status": "verified", "storefront": "fr", "artist_identity_provenance": "https://musicbrainz.org/artist/" + mbid, "album_id": 20, "artist_id": 10, "album_url": "https://music.apple.com/fr/album/album/20", "artist_url": "https://music.apple.com/fr/artist/example/10"}}}}
        result = public_metadata(release, cache)
        self.assertIn("l=en&at=1010lScn", result["album_url"])
        self.assertIn("l=en&at=1010lScn", result["artist_url"])
        release["electric_eye_artist_match"] = {"match_status": "identifier_confirmed"}
        release["electric_eye_artist_url"] = "https://archive.electriceyerock.com/artist/example/"
        self.assertEqual(public_metadata(release, cache)["artist_url"], release["electric_eye_artist_url"])
        release["candidate_dates"] = ["2027-01-22"]
        self.assertIsNone(public_metadata(release, cache)["album_url"])

    def test_release_group_proof_is_bound_to_current_release(self):
        group = "12345678-9abc-def0-1234-56789abcdef0"
        release = {"id": "one", "artist_ids": ["id"], "release_group_id": group}
        identity = {name: release.get(name) for name in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
        result = {"status": "verified", "storefront": "fr", "release_identity_provenance": "https://musicbrainz.org/release-group/" + group, "album_id": 20, "artist_id": 10, "album_url": "https://music.apple.com/fr/album/album/20"}
        cache = {"records": {"one": {"identity": identity, "result": result}}}
        self.assertIsNotNone(public_metadata(release, cache)["album_url"])
        release["release_group_id"] = "different"
        self.assertIsNone(public_metadata(release, cache)["album_url"])
