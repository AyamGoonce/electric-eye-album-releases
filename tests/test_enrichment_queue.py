import unittest

from engine.enrichment_queue import empty_queue, process, sync


class EnrichmentQueueTests(unittest.TestCase):
    one = "02fc68d7-8303-4d4d-92e3-dc1a25b3c722"
    two = "05c4b98b-516c-4b69-b61b-43335ad68543"
    now = "2026-12-05T10:00:00+00:00"

    def export(self):
        return {"releases": [{"release_group_id": self.one, "artist_ids": [], "candidate_dates": ["2026-12-20"]},
                              {"release_group_id": self.two, "artist_ids": [], "candidate_dates": ["2027-02-01"]}]}

    def test_failure_rotates_and_negative_results_are_cached(self):
        queue = sync(self.export(), empty_queue(), self.now)
        cache = {"schema_version": 1, "artists": {}, "release_groups": {}}
        def fetch(kind, identifier):
            if identifier == self.one:
                raise OSError("temporary")
            return {"id": identifier, "genres": []}
        queue, cache, report = process(queue, cache, now=self.now, budget=1, fetch=fetch)
        self.assertEqual(report["failed"], 1)
        queue, cache, report = process(queue, cache, now=self.now, budget=1, fetch=fetch)
        self.assertEqual(report["negative"], 1)
        self.assertEqual(report["due_remaining"], 0)
        self.assertEqual(queue["jobs"]["release_groups:" + self.two]["next_attempt"], "2027-01-04T10:00:00+00:00")
        self.assertIn(self.two, cache["release_groups"])

    def test_existing_cache_and_inactive_jobs_avoid_network(self):
        cache = {"schema_version": 1, "artists": {}, "release_groups": {
            self.one: {"retrieved_at": self.now, "genres": ["jazz"]},
            self.two: {"retrieved_at": self.now, "genres": []}}}
        queue = sync(self.export(), empty_queue(), self.now, cache=cache)
        queue = sync({"releases": []}, queue, self.now, cache=cache)
        _, _, report = process(queue, cache, now="2027-05-01T10:00:00+00:00", fetch=lambda *_: self.fail("unexpected fetch"))
        self.assertEqual(report["attempted"], 0)
        self.assertEqual(report["due_remaining"], 0)

    def test_negative_near_release_retries_earlier_and_persists(self):
        queue = sync(self.export(), empty_queue(), self.now)
        cache = {"schema_version": 1, "artists": {}, "release_groups": {}}
        checkpoints = []
        def fetch(kind, identifier):
            return {"id": identifier, "genres": []}
        queue, _, report = process(queue, cache, now=self.now, budget=1, fetch=fetch,
                                   persist=lambda q, c: checkpoints.append((len(q["jobs"]), len(c["release_groups"]))))
        self.assertEqual(report["negative"], 1)
        self.assertEqual(queue["jobs"]["release_groups:" + self.one]["next_attempt"], "2026-12-12T10:00:00+00:00")
        self.assertEqual(checkpoints, [(2, 1)])

    def test_upcoming_date_uses_paris_at_utc_midnight_boundary(self):
        export = {"releases": [{"release_group_id": self.one, "artist_ids": [], "candidate_dates": ["2026-12-05"]}]}
        queue = sync(export, empty_queue(), "2026-12-05T23:30:00+00:00")
        self.assertIsNone(queue["jobs"]["release_groups:" + self.one]["earliest_date"])

