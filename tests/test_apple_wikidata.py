from datetime import datetime, timedelta, timezone
import unittest

from engine.apple_wikidata import refresh
from preview.build_preview import public_metadata


class AppleWikidataTests(unittest.TestCase):
    def setUp(self):
        self.mbid = "01234567-89ab-cdef-0123-456789abcdef"
        self.release = {"id": "one", "artist": "Example", "title": "Album", "release_type": "album", "edition": "original", "artist_ids": [self.mbid], "candidate_dates": ["2027-01-15"], "verified_date": None}
        self.wiki = {"artists": {self.mbid: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123"}}}
        statement = lambda value: {"rank": "normal", "mainsnak": {"datavalue": {"value": value}}}
        self.entity = {"entities": {"Q123": {"id": "Q123", "claims": {"P434": [statement(self.mbid)], "P2850": [statement("10")]}}}}
        self.row = {"artistId": 10, "collectionId": 20, "artistName": "Example", "collectionName": "Album", "collectionType": "Album", "trackCount": 10, "releaseDate": "2027-01-15T00:00:00Z", "collectionViewUrl": "https://music.apple.com/fr/album/album/20", "artistViewUrl": "https://music.apple.com/fr/artist/example/10", "artworkUrl100": "https://is1-ssl.mzstatic.com/image/art.jpg"}
        self.now = datetime(2026, 12, 6, tzinfo=timezone.utc)

    def test_independent_crosswalk_match_and_preview_artwork(self):
        def fetch(url):
            return self.entity if "wikidata.org" in url else {"results": [self.row]}
        cache, report = refresh([self.release], {"schema_version": 1, "records": {}}, self.wiki, budget=3, now=self.now, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report["verified"], 1)
        public = public_metadata(self.release, cache, self.wiki)
        self.assertIn("at=1010lScn", public["album_url"])
        self.assertIn("at=1010lScn", public["artist_url"])
        self.assertEqual(public["artwork_url"], self.row["artworkUrl100"])
        self.assertEqual(public["artwork_usage"], "apple_promotional_badge_required")
        _, report = refresh([self.release], cache, self.wiki, budget=3, now=self.now + timedelta(days=1), fetch=lambda _: self.fail("cached"), pause=lambda _: None)
        self.assertEqual(report["requests"], 0)

    def test_wrong_identity_or_ambiguous_result_never_verifies(self):
        self.entity["entities"]["Q123"]["claims"]["P434"][0]["mainsnak"]["datavalue"]["value"] = "wrong"
        cache, report = refresh([self.release], {"schema_version": 1, "records": {}}, self.wiki, budget=3, now=self.now, fetch=lambda _: self.entity, pause=lambda _: None)
        self.assertEqual(report["verified"], 0)
        self.assertEqual(cache["records"], {})
        self.assertIsNone(cache["wikidata_artists"][self.mbid]["artist_id"])

    def test_negative_search_is_cached_without_overwriting_prior_record(self):
        def fetch(url):
            return self.entity if "wikidata.org" in url else {"results": []}
        prior = {"identity": {}, "result": {"status": "artist_unresolved"}}
        cache, report = refresh([self.release], {"schema_version": 1, "records": {"one": prior}}, self.wiki, budget=3, now=self.now, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report["verified"], 0)
        self.assertEqual(cache["records"]["one"], prior)
        _, report = refresh([self.release], cache, self.wiki, budget=3, now=self.now + timedelta(hours=1), fetch=lambda _: self.fail("cached"), pause=lambda _: None)
        self.assertEqual(report["requests"], 0)
