from datetime import datetime, timedelta, timezone
import unittest

from engine.wikidata_genre import parse, refresh
from preview.build_preview import public_metadata


class WikidataGenreTests(unittest.TestCase):
    def setUp(self):
        self.mbid = "01234567-89ab-cdef-0123-456789abcdef"
        self.now = datetime(2026, 12, 6, tzinfo=timezone.utc)
        self.release = {"id": "one", "artist_ids": [self.mbid]}
        self.row = {"mbid": {"value": self.mbid}, "artist": {"value": "http://www.wikidata.org/entity/Q123"}, "genreLabel": {"value": "jazz funk"}}

    def test_exact_identifier_match_and_cache(self):
        payload = {"results": {"bindings": [self.row]}}
        cache, report = refresh([self.release], {"schema_version": 1, "artists": {}}, now=self.now, fetch=lambda _: payload)
        self.assertEqual(report["matched_genres"], 1)
        result = public_metadata(self.release, wikidata_cache=cache)
        self.assertEqual(result["genres"], ["funk", "jazz"])
        self.assertEqual(result["genre_scope"], "artist")
        self.assertEqual(result["genre_status"], "strongly_supported")
        _, report = refresh([self.release], cache, now=self.now + timedelta(days=1), fetch=lambda _: self.fail("should be cached"))
        self.assertEqual(report["requested_artists"], 0)

    def test_ambiguous_identifier_never_publishes_genres(self):
        other = dict(self.row, artist={"value": "http://www.wikidata.org/entity/Q456"})
        data = parse({"results": {"bindings": [self.row, other]}}, [self.mbid])
        self.assertEqual(data[self.mbid]["status"], "ambiguous")
        self.assertEqual(public_metadata(self.release, wikidata_cache={"artists": data})["genres"], [])

    def test_rejects_unsolicited_ids_and_collaborations(self):
        with self.assertRaises(ValueError):
            parse({"results": {"bindings": [self.row]}}, ["someone-else"])
        self.release["artist_ids"].append("another")
        _, report = refresh([self.release], {"schema_version": 1, "artists": {}}, now=self.now, fetch=lambda _: self.fail("must not query"))
        self.assertEqual(report["requested_artists"], 0)
