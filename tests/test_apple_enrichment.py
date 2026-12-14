from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from engine.apple_enrichment import _retry_after, album_id_from_relations, artist_id_from_relations, refresh


class AppleEnrichmentTests(unittest.TestCase):
    def setUp(self):
        self.mbid = "01234567-89ab-cdef-0123-456789abcdef"
        self.release = {"id": "one", "artist": "Example", "title": "Album", "release_type": "album", "edition": "original", "artist_ids": [self.mbid], "candidate_dates": ["2027-01-15"], "verified_date": None}
        self.relations = {"id": self.mbid, "relations": [{"type": "streaming music", "url": {"resource": "https://music.apple.com/fr/artist/example/10"}}]}
        self.row = {"artistId": 10, "collectionId": 20, "artistName": "Example", "collectionName": "Album", "collectionType": "Album", "trackCount": 10, "releaseDate": "2027-01-15T00:00:00Z", "collectionViewUrl": "https://music.apple.com/fr/album/album/20", "artistViewUrl": "https://music.apple.com/fr/artist/example/10"}
        self.now = datetime(2026, 12, 6, tzinfo=timezone.utc)

    def test_exact_crosswalk_match_and_cache(self):
        calls = []
        def fetch(url):
            calls.append(url)
            return self.relations if "musicbrainz.org" in url else {"results": [self.row]}
        cache, report = refresh([self.release], {"schema_version": 1, "records": {}}, budget=2, now=self.now, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report["requests"], 2)
        result = cache["records"]["one"]["result"]
        self.assertEqual(result["status"], "verified")
        self.assertIn("l=en&at=1010lScn", result["album_url"])
        self.assertIn("l=en&at=1010lScn", result["artist_url"])
        _, report = refresh([self.release], cache, budget=2, now=self.now + timedelta(days=1), fetch=fetch, pause=lambda _: None)
        self.assertEqual(report["requests"], 0)
        self.assertEqual(len(calls), 2)

    def test_ambiguous_relationship_and_no_name_only_lookup(self):
        self.relations["relations"].append({"type": "streaming music", "url": {"resource": "https://music.apple.com/fr/artist/other/11"}})
        self.assertIsNone(artist_id_from_relations(self.relations, self.mbid))
        cache, report = refresh([self.release], {"schema_version": 1, "records": {}}, budget=2, now=self.now, fetch=lambda _: self.relations, pause=lambda _: None)
        self.assertEqual(report["requests"], 1)
        self.assertEqual(cache["records"]["one"]["result"]["status"], "artist_unresolved")

    def test_network_failure_does_not_create_negative_cache(self):
        def failed(_):
            raise OSError("unavailable")
        cache, report = refresh([self.release], {"schema_version": 1, "records": {}}, budget=2, now=self.now, fetch=failed, pause=lambda _: None)
        self.assertEqual(cache["records"], {})
        self.assertEqual(len(report["failures"]), 1)
        _, second = refresh([self.release], cache, budget=2, now=self.now + timedelta(minutes=5), fetch=failed, pause=lambda _: None)
        self.assertEqual(second["requests"], 0)

    def test_provider_outage_stops_remaining_requests(self):
        from urllib.error import HTTPError
        def unavailable(url):
            raise HTTPError(url, 503, "unavailable", {}, None)
        other = dict(self.release, id="two")
        cache, report = refresh([self.release, other], {"schema_version": 1, "records": {}}, budget=10, now=self.now, fetch=unavailable, pause=lambda _: None)
        self.assertEqual(report["requests"], 1)
        self.assertEqual(len(cache["failures"]), 1)

    def test_oversized_provider_response_is_not_cached_as_negative(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *_):
                return False
            def read(self, size):
                return b"x" * size
        with patch("engine.apple_enrichment.urlopen", return_value=Response()):
            cache, report = refresh([self.release], {"schema_version": 1, "records": {}}, budget=2, now=self.now, pause=lambda _: None)
        self.assertEqual(cache["records"], {})
        self.assertIn("too large", report["failures"][0]["error"])

    def test_negative_retries_accelerate_near_release(self):
        self.assertEqual(_retry_after(self.release, "not_found", self.now), timedelta(days=3))
        self.assertEqual(_retry_after(self.release, "not_found", self.now + timedelta(days=33)), timedelta(days=1))
        self.assertEqual(_retry_after(self.release, "not_found", self.now + timedelta(days=39)), timedelta(hours=6))
        self.assertEqual(_retry_after(self.release, "verified", self.now + timedelta(days=39)), timedelta(days=30))

    def test_artist_crosswalk_is_reused_for_another_album(self):
        other = dict(self.release, id="two")
        def fetch(url):
            return self.relations if "musicbrainz.org" in url else {"results": [self.row]}
        cache, report = refresh([self.release, other], {"schema_version": 1, "records": {}}, budget=4, now=self.now, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report["requests"], 3)
        self.assertEqual(cache["records"]["two"]["result"]["status"], "verified")

    def test_verified_match_survives_absent_album_and_retry_is_bounded(self):
        def available(url):
            return self.relations if "musicbrainz.org" in url else {"results": [self.row]}
        cache, _ = refresh([self.release], {"schema_version": 1, "records": {}}, budget=2, now=self.now, fetch=available, pause=lambda _: None)
        verified = cache["records"]["one"]
        def temporarily_absent(url):
            return self.relations if "musicbrainz.org" in url else {"results": []}
        refreshed, _ = refresh([self.release], cache, budget=2, now=self.now + timedelta(days=31), fetch=temporarily_absent, pause=lambda _: None)
        self.assertEqual(refreshed["records"]["one"], verified)
        self.assertEqual(refreshed["failures"]["one"]["status"], "not_found")
        _, report = refresh([self.release], refreshed, budget=2, now=self.now + timedelta(days=31, hours=1), fetch=temporarily_absent, pause=lambda _: None)
        self.assertEqual(report["requests"], 0)

    def test_direct_crosswalk_is_not_mislabeled_as_musicbrainz_relationship(self):
        cache={"schema_version":1,"records":{},"artists":{self.mbid:{"artist_id":10,"method":"two_album_discography","checked_at":self.now.isoformat()}}}
        result, report=refresh([self.release],cache,budget=2,now=self.now,fetch=lambda _:self.fail("unexpected request"))
        self.assertEqual(report["requests"],0)
        self.assertEqual(result["records"],{})

    def test_release_group_crosswalk_verifies_album_without_artist_url_relation(self):
        group_id = "12345678-9abc-def0-1234-56789abcdef0"
        self.release["release_group_id"] = group_id
        artist_response = {"id": self.mbid, "relations": []}
        group_response = {"id": group_id, "relations": [{"type": "streaming music", "url": {"resource": "https://music.apple.com/us/album/album/20?uo=4"}}]}
        def fetch(url):
            if "/ws/2/artist/" in url:
                return artist_response
            if "/ws/2/release-group/" in url:
                return group_response
            return {"results": [self.row]}
        cache, report = refresh([self.release], {"schema_version": 1, "records": {}}, budget=4, now=self.now, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report["requests"], 3)
        result = cache["records"]["one"]["result"]
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["release_identity_provenance"], "https://musicbrainz.org/release-group/" + group_id)
        track_response = {"id": group_id, "relations": [{"type": "streaming music", "url": {"resource": "https://music.apple.com/us/album/album/20?i=999"}}]}
        self.assertIsNone(album_id_from_relations(track_response, group_id))
        group_response["relations"].append({"type": "streaming music", "url": {"resource": "https://music.apple.com/us/album/other/21"}})
        self.assertIsNone(album_id_from_relations(group_response, group_id))
