from datetime import datetime, timedelta, timezone
import unittest

from engine.inventory import empty_state
from engine.manual_entries import upsert
from engine.manual_lookup import lookup


class ManualLookupTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 7, tzinfo=timezone.utc)
        entry = {"schema_version": 1, "artist": "Small Band", "title": "Album", "date": "2027-01-15"}
        self.state, self.manual_id, self.record_id = upsert(empty_state(), entry, self.now.isoformat())
        self.group = {"id": "11111111-1111-4111-8111-111111111111", "title": "Album", "primary-type": "Album", "secondary-types": [], "first-release-date": "2027-01-15", "artist-credit": [{"name": "Small Band", "artist": {"id": "22222222-2222-4222-8222-222222222222"}}]}

    def test_exact_lookup_creates_review_queue_and_is_cached(self):
        result, report = lookup(self.state, now=self.now, fetch=lambda _: {"count": 1, "release-groups": [self.group]})
        self.assertEqual(report["review_candidates"], 1)
        self.assertEqual(len(result["records"]), 2)
        self.assertTrue(any(x["reason"] == "possible_authoritative_match" for x in result["research_queue"].values()))
        _, report = lookup(result, now=self.now + timedelta(days=1), fetch=lambda _: self.fail("cached lookup"))
        self.assertEqual(report["attempted"], 0)

    def test_conflicts_and_incomplete_search_never_merge(self):
        other = dict(self.group, id="33333333-3333-4333-8333-333333333333")
        for payload in ({"count": 2, "release-groups": [self.group, other]}, {"count": 21, "release-groups": [self.group]}):
            state, report = lookup(self.state, now=self.now, fetch=lambda _, p=payload: p)
            self.assertEqual(report["ambiguous"], 1)
            self.assertEqual(len(state["records"]), 1)
        mismatch = dict(self.group, **{"first-release-date": "2027-02-01"})
        state, report = lookup(self.state, now=self.now, fetch=lambda _: {"count": 1, "release-groups": [mismatch]})
        self.assertEqual(report["not_found"], 1)
        self.assertEqual(len(state["records"]), 1)

    def test_provider_failure_has_retry_cooldown(self):
        def fail(_): raise OSError("offline")
        state, report = lookup(self.state, now=self.now, fetch=fail)
        self.assertEqual(report["errors"], 1)
        _, report = lookup(state, now=self.now + timedelta(minutes=30), fetch=lambda _: self.fail("too soon"))
        self.assertEqual(report["attempted"], 0)
