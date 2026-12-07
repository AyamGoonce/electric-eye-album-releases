from datetime import datetime, timedelta, timezone
import unittest

from engine.wikidata_genre import parse, refresh
from engine.wikidata_genre_diagnostic import diagnose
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

    def test_entity_claimed_by_two_artists_is_not_published(self):
        entry = {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": ["jazz"]}
        cache = {"artists": {self.mbid: entry, "22222222-2222-4222-8222-222222222222": dict(entry)}}
        self.assertEqual(public_metadata(self.release, wikidata_cache=cache)["genres"], [])

    def test_new_styles_preserve_specificity_without_inferred_parents(self):
        cache = {"artists": {self.mbid: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": ["neofolk", "experimental music", "emo", "dance music"]}}}
        self.assertEqual(public_metadata(self.release, wikidata_cache=cache)["genres"], ["dance", "emo", "experimental", "folk"])

    def test_unmapped_evidence_is_retained_and_old_empty_entries_reassessed(self):
        unknown = dict(self.row, genreLabel={"value": "unmapped experimental style"})
        old = {"schema_version": 1, "artists": {self.mbid: {
            "status": "matched", "entity": "https://www.wikidata.org/entity/Q123",
            "labels": [], "checked_at": self.now.isoformat()}}}
        updated, report = refresh([self.release], old, now=self.now,
                                  fetch=lambda _: {"results": {"bindings": [unknown]}})
        self.assertEqual(report["unmapped_styles"], ["unmapped experimental style"])
        self.assertEqual(updated["artists"][self.mbid]["labels"], ["unmapped experimental style"])
        self.assertEqual(public_metadata(self.release, wikidata_cache=updated)["genres"], [])
        _, report = refresh([self.release], updated, now=self.now + timedelta(days=1),
                            fetch=lambda _: self.fail("complete result should be cached"))
        self.assertEqual(report["requested_artists"], 0)

    def test_rejects_unsolicited_ids_and_collaborations(self):
        with self.assertRaises(ValueError):
            parse({"results": {"bindings": [self.row]}}, ["someone-else"])
        self.release["artist_ids"].append("another")
        _, report = refresh([self.release], {"schema_version": 1, "artists": {}}, now=self.now, fetch=lambda _: self.fail("must not query"))
        self.assertEqual(report["requested_artists"], 0)

    def test_diagnostic_counts_entities_not_releases_and_preserves_unknowns(self):
        rows = [self.release, dict(self.release, id="two"), {"id": "three", "artist_ids": []}]
        cache = {"artists": {self.mbid: {"status": "matched", "labels": ["unmapped style"], "labels_complete": True}}}
        report = diagnose(rows, cache)
        self.assertEqual(report["unique_artists"], 1)
        self.assertEqual(report["releases_without_single_artist_id"], 1)
        self.assertEqual(report["categories"]["unmapped_only"], 1)
        self.assertEqual(report["categories"]["unmapped_only_releases"], 2)
        self.assertEqual(report["unmapped_styles"], {"unmapped style": 1})

    def test_exact_taxonomy_reassesses_cached_styles_without_network(self):
        cache = {"artists": {self.mbid: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123",
                                         "labels": ["traditional folk music", "hyperpop"]}}}
        self.assertEqual(public_metadata(self.release, wikidata_cache=cache)["genres"], ["electronic", "folk", "pop"])

    def test_wikidata_concept_id_is_resolved_without_treating_other_ids_as_genres(self):
        cache = {"artists": {self.mbid: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": ["Q3071", "Q999999"]}}}
        self.assertEqual(public_metadata(self.release, wikidata_cache=cache)["genres"], ["punk"])
        report = diagnose([self.release], cache)
        self.assertEqual(report["unmapped_styles"], {"Q999999": 1})
