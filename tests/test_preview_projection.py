import unittest

from preview.build_preview import public_metadata, reject_metadata_loss


class PreviewProjectionTests(unittest.TestCase):
    def test_existing_metadata_cannot_silently_disappear(self):
        old = [{"id": "one", "labels": [{"name": "Label"}], "genres": ["rock"], "artwork_url": "https://example.test/a"}]
        row = {"id": "one", "labels": [{"name": "Label"}], "genres": ["rock"], "artwork_url": "https://example.test/b"}
        reject_metadata_loss([row], old)
        for field, value in (("artwork_url", None), ("genres", []), ("labels", [])):
            altered = dict(row, **{field: value})
            with self.assertRaises(ValueError):
                reject_metadata_loss([altered], old)

    def test_only_cleared_artwork_and_verified_internal_link(self):
        release = {"artwork": [{"url": "https://example.test/a.jpg", "usage_rights": "link_only"},
                               {"url": "https://example.test/b.jpg", "usage_rights": "licensed"}],
                   "electric_eye_artist_match": {"match_status": "identifier_confirmed"},
                   "electric_eye_artist_url": "https://archive.electriceyerock.com/artist/example/"}
        result = public_metadata(release)
        self.assertEqual(result["artwork_url"], "https://example.test/b.jpg")
        self.assertEqual(result["artist_url"], release["electric_eye_artist_url"])
        release["electric_eye_artist_match"]["match_status"] = "provisional_name"
        self.assertIsNone(public_metadata(release)["artist_url"])
        release["electric_eye_artist_match"]["match_status"] = "identifier_confirmed"
        release["electric_eye_artist_url"] = "https://archive.electriceyerock.com.evil.test/artist/example/"
        self.assertIsNone(public_metadata(release)["artist_url"])

    def test_label_url_requires_verified_metadata_and_hides_provenance(self):
        release = {"label_assignments": [{"name": "Label", "entity_type": "record_label",
                    "verification_status": "verified_metadata", "official_label_url": "https://label.example/",
                    "provenance": [{"provider": "MusicBrainz"}]},
                   {"name": "Other", "entity_type": "record_label", "verification_status": "unverified",
                    "provenance": [{"provider": "MusicBrainz"}]}]}
        self.assertEqual(public_metadata(release)["labels"], [{"name": "Label", "url": "https://label.example/"}])
