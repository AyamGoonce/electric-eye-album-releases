from copy import deepcopy
import unittest

from engine.genre_cache import refresh, styles_for
from engine.enrichment import enrich_state
from engine.editorial import DEFAULT_POLICY
from tests import test_enrichment


class GenreCacheTests(unittest.TestCase):
    gid = "02fc68d7-8303-4d4d-92e3-dc1a25b3c722"
    aid = "05c4b98b-516c-4b69-b61b-43335ad68543"

    def test_cache_first_and_positive_genre_votes(self):
        export = {"releases": [{"release_group_id": self.gid, "artist_ids": [self.aid]}]}
        cache = {"schema_version": 1, "release_groups": {}, "artists": {}}
        def fetch(kind, identifier):
            return {"id": identifier, "genres": [{"name": "jazz", "count": 2}, {"name": "rock", "count": 1}]}
        cache, report = refresh(export, cache, max_requests=2, fetch=fetch, pause=lambda _: None, retrieved_at="2026-12-05T10:00:00+00:00")
        self.assertEqual(report["failed"], [])
        self.assertEqual(cache["release_groups"][self.gid]["genres"], ["jazz"])
        _, report = refresh(export, cache, fetch=lambda *_: self.fail("cache missed"), retrieved_at="2026-12-06T10:00:00+00:00")
        self.assertEqual(report["requested"], 0)
        _, report = refresh(export, cache, max_requests=2, fetch=fetch, pause=lambda _: None, retrieved_at="2027-03-06T10:00:00+00:00")
        self.assertEqual(report["requested"], 2)
        state = test_enrichment.EnrichmentTests().state()
        record = next(iter(state["records"].values()))
        record["identity"].update(release_group_id=self.gid, artist_ids=[self.aid])
        result = enrich_state(state, [{"name": "Jazz Source", "genre": "jazz"}], policy=deepcopy(DEFAULT_POLICY), genre_cache=cache)
        enrichment = next(iter(result["records"].values()))["enrichment"]
        self.assertEqual(enrichment["genres"], ["jazz"])
        self.assertTrue(enrichment["genre_evidence"][0]["source_url"].endswith(self.gid))
        record["identity"]["artist_ids"].append(self.gid)
        self.assertEqual([x["scope"] for x in styles_for(record, cache)], ["album"])

    def test_failed_fetch_is_retryable(self):
        export = {"releases": [{"release_group_id": self.gid, "artist_ids": []}]}
        cache = {"schema_version": 1, "release_groups": {}, "artists": {}}
        def fail(*_):
            raise OSError("offline")
        updated, report = refresh(export, cache, fetch=fail)
        self.assertEqual(updated, cache)
        self.assertEqual(report["remaining"], 1)

