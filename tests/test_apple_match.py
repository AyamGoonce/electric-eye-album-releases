from copy import deepcopy
import unittest

from engine.apple_match import affiliate_url, diagnose_album, match_album


class AppleMatchTests(unittest.TestCase):
    def test_rejection_diagnostics_share_match_stages(self):
        rows = [dict(self.row, artistId=11), dict(self.row, collectionName="Album Deluxe"),
                dict(self.row, releaseDate="2027-01-22T00:00:00Z"), self.row]
        self.assertEqual(diagnose_album(self.release, rows, verified_apple_artist_id=10, storefront="us"),
                         {"date_discrepancy": 1, "eligible": 1, "incorrect_artist": 1, "title_variation": 1})

    def test_title_typography_is_normalized_without_dropping_editions(self):
        self.release["title"] = "Artist’s Album – Volume 1"
        self.row["collectionName"] = "Artist's Album - Volume 1"
        self.assertEqual(self.match([self.row])["status"], "verified")
        self.row["collectionName"] += " (Deluxe)"
        self.assertEqual(self.match([self.row])["status"], "not_found")

    def setUp(self):
        self.release = {"artist": "Example", "title": "Album", "release_type": "album", "edition": "original", "candidate_dates": ["2027-01-15"]}
        self.row = {"artistId": 10, "collectionId": 20, "artistName": "Example", "collectionName": "Album", "collectionType": "Album", "trackCount": 10, "releaseDate": "2027-01-15T00:00:00Z", "collectionViewUrl": "https://music.apple.com/us/album/album/20?uo=4", "artistViewUrl": "https://music.apple.com/us/artist/example/10", "primaryGenreName": "Rock"}

    def match(self, rows):
        return match_album(self.release, rows, verified_apple_artist_id=10, storefront="us")

    def test_exact_verified_identity_and_affiliate(self):
        result = self.match([self.row])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["genre_evidence"][0]["scope"], "album")
        self.assertEqual(affiliate_url(result["album_url"] + "&at=old", "abc123"), "https://music.apple.com/us/album/album/20?uo=4&l=en&at=abc123")

    def test_default_configuration_is_idempotent_and_never_targets_internal_links(self):
        url = "https://music.apple.com/fr/artist/example/10?at=old&l=fr&at=extra"
        formatted = affiliate_url(url)
        self.assertEqual(formatted, "https://music.apple.com/fr/artist/example/10?l=en&at=1010lScn")
        self.assertEqual(affiliate_url(formatted), formatted)
        with self.assertRaises(ValueError):
            affiliate_url("https://electric-eye.example/artist/example")

    def test_artwork_is_retained_with_conditional_rights_only_for_apple_cdn(self):
        self.row["artworkUrl100"] = "https://is1-ssl.mzstatic.com/image/example.jpg"
        result = self.match([self.row])
        self.assertEqual(result["artwork_url"], self.row["artworkUrl100"])
        self.assertEqual(result["artwork_usage"], "apple_promotional_badge_required")
        self.row["artworkUrl100"] = "https://mzstatic.com.evil.example/image.jpg"
        self.assertNotIn("artwork_url", self.match([self.row]))

    def test_rejects_mismatched_artist_date_edition_and_single(self):
        for field, value in (("artistId", 11), ("artistName", "Someone Else"), ("releaseDate", "2026-01-15T00:00:00Z"), ("collectionName", "Album (Deluxe)"), ("trackCount", 1), ("collectionViewUrl", "https://music.apple.com/gb/album/album/20"), ("collectionViewUrl", "https://music.apple.com/us/album/album/20?i=999")):
            candidate = deepcopy(self.row)
            candidate[field] = value
            self.assertEqual(self.match([candidate])["status"], "not_found", field)
        self.release["edition"] = "reissue"
        self.assertEqual(self.match([self.row])["status"], "unsupported_edition_or_type")

    def test_conflicting_dates_do_not_use_a_convenient_match(self):
        self.release["candidate_dates"].append("2027-01-22")
        self.assertEqual(self.match([self.row])["status"], "date_unresolved")
        self.release["verified_date"] = "2027-01-22"
        self.assertEqual(self.match([self.row])["status"], "not_found")

    def test_rejects_ambiguous_results_and_bad_urls(self):
        other = deepcopy(self.row)
        other["collectionId"] = 21
        other["collectionViewUrl"] = "https://music.apple.com/us/album/album/21"
        self.assertEqual(self.match([self.row, other])["status"], "ambiguous")
        with self.assertRaises(ValueError):
            affiliate_url("https://music.apple.com.evil.example/a", "abc123")
        with self.assertRaises(ValueError):
            match_album(self.release, [self.row], verified_apple_artist_id=None, storefront="us")

