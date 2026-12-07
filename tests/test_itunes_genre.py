import unittest
from datetime import datetime, timedelta, timezone

from engine.itunes_genre import artist_evidence, refresh
from engine.merge_evidence_cache import merge
from engine.runtime_bundle import validate_apple_cache

ID = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)


class ITunesGenreTests(unittest.TestCase):
    def setUp(self):
        self.apple = {"schema_version": 1, "records": {}, "artists": {ID: {"artist_id": 42, "checked_at": NOW.isoformat()}}}
        self.wiki = {"schema_version": 1, "artists": {}}
        self.rows = [{"artist_ids": [ID], "candidate_dates": ["2027-01-01"]}]

    def test_artist_lookup_without_album_and_cache_reuse(self):
        def fetch(url):
            self.assertIn("id=42", url)
            return {"resultCount": 1, "results": [{"wrapperType": "artist", "artistId": 42, "primaryGenreName": "Rock"}]}
        cache, report = refresh(self.rows, self.apple, self.wiki, now=NOW, fetch=fetch)
        self.assertEqual(report["resolved"], 1)
        self.assertEqual(artist_evidence([ID], cache, self.wiki)[0]["status"], "provisional")
        cache, report = refresh(self.rows, cache, self.wiki, now=NOW + timedelta(days=1), fetch=lambda _: self.fail("unexpected request"))
        self.assertEqual(report["requests"], 0)
        self.assertEqual(merge(cache, self.apple, "apple")["genre_research"], cache["genre_research"])

    def test_collision_and_failure_preserve_evidence(self):
        response = lambda _: {"resultCount": 1, "results": [{"wrapperType": "artist", "artistId": 42, "primaryGenreName": "Rock"}]}
        cache, _ = refresh(self.rows, self.apple, self.wiki, now=NOW, fetch=response)
        cache, report = refresh(self.rows, cache, self.wiki, now=NOW + timedelta(days=91), fetch=lambda _: (_ for _ in ()).throw(OSError()))
        self.assertEqual(report["errors"], 1)
        self.assertEqual(cache["genre_research"][ID]["labels"], ["Rock"])
        cache["artists"][OTHER] = {"artist_id": 42, "checked_at": NOW.isoformat()}
        self.assertEqual(artist_evidence([ID], cache, self.wiki), [])
        cache, report = refresh(self.rows, cache, self.wiki, now=NOW + timedelta(days=92), fetch=response)
        self.assertEqual(report["ambiguous"], 1)
        self.assertEqual(report["requests"], 0)

    def test_wrong_identity_and_malformed_cache_fail_closed(self):
        cache, report = refresh(self.rows, self.apple, self.wiki, now=NOW, fetch=lambda _: {"resultCount": 1, "results": [{"wrapperType": "artist", "artistId": 43, "primaryGenreName": "Rock"}]})
        self.assertEqual(report["errors"], 1)
        cache["genre_research"][ID]["permission"] = "public"
        with self.assertRaises(ValueError):
            validate_apple_cache(cache)
