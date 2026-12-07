from datetime import datetime, timedelta, timezone
import unittest

from engine.genre_maintenance import maintain
from engine.merge_evidence_cache import merge
from engine.runtime_bundle import validate_wikidata_cache


class GenreMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 6, tzinfo=timezone.utc)
        self.ids = ["00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"]
        self.rows = [{"artist_ids": [i], "candidate_dates": [d]} for i, d in zip(self.ids, ["2027-03-01", "2026-12-07"])]
        self.cache = {"schema_version": 1, "artists": {}}

    def test_priority_cache_and_future_release_inheritance(self):
        def fetch(url):
            self.assertIn(self.ids[1], url)
            return {"results": {"bindings": [{"mbid": {"value": self.ids[1]}, "artist": {"value": "http://www.wikidata.org/entity/Q10"}, "genreLabel": {"value": "jazz"}}]}}
        cache, report = maintain(self.rows, self.cache, budget=1, now=self.now, fetch=fetch)
        self.assertEqual(report["states"], {"pending": 1, "resolved": 1})
        self.assertEqual(cache["artists"][self.ids[1]]["labels"], ["jazz"])
        validate_wikidata_cache(cache)
        only_same_artist = [dict(self.rows[1], candidate_dates=["2027-12-01"])]
        _, report = maintain(only_same_artist, cache, budget=1, now=self.now + timedelta(days=1), fetch=lambda _: self.fail("fresh artist queried again"))
        self.assertEqual(report["requested"], 0)

    def test_failure_is_persisted_and_later_recovers(self):
        def fail(_): raise OSError("outage")
        cache, report = maintain(self.rows, self.cache, budget=1, now=self.now, fetch=fail)
        self.assertEqual(report["failure"], "OSError")
        self.assertEqual(cache["maintenance"]["artists"][self.ids[1]]["state"], "error")
        cache, report = maintain([self.rows[1]], cache, budget=1, now=self.now + timedelta(minutes=30), fetch=lambda _: self.fail("retried too soon"))
        self.assertEqual(report["requested"], 0)
        cache, report = maintain([self.rows[1]], cache, budget=1, now=self.now + timedelta(hours=2), fetch=lambda _: {"results": {"bindings": []}})
        self.assertEqual(cache["maintenance"]["artists"][self.ids[1]]["state"], "unresolved")
        self.assertIsNone(report["failure"])

    def test_queue_survives_runtime_cache_merge(self):
        cache, _ = maintain(self.rows, self.cache, budget=1, now=self.now, fetch=lambda _: {"results": {"bindings": []}})
        merged = merge(self.cache, cache, "wikidata")
        self.assertEqual(merged["maintenance"], cache["maintenance"])
        validate_wikidata_cache(merged)

    def test_existing_unresolved_is_reclassified_offline_after_taxonomy_update(self):
        identifier = self.ids[0]
        cache = {"schema_version": 1, "artists": {identifier: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q10", "labels": ["Q3071"], "checked_at": self.now.isoformat()}},
                 "maintenance": {"schema_version": 1, "artists": {identifier: {"state": "unresolved", "attempts": 0, "updated_at": self.now.isoformat(), "due_at": (self.now + timedelta(days=10)).isoformat(), "release_date": "2027-03-01"}}}}
        updated, report = maintain([self.rows[0]], cache, now=self.now + timedelta(days=1), fetch=lambda _: self.fail("must stay offline"))
        self.assertEqual(updated["maintenance"]["artists"][identifier]["state"], "resolved")
        self.assertEqual(report["requested"], 0)
