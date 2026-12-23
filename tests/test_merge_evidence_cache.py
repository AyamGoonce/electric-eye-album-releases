import unittest

from engine.merge_evidence_cache import merge


class CacheMergeTests(unittest.TestCase):
    def test_electric_eye_bridge_merge_rejects_conflicting_identifiers(self):
        base = {"schema_version": 1, "source_revision": "a", "index_revision": "b", "artists": [{"name": "Band", "slug": "band", "musicbrainz_id": None}]}
        incoming = {**base, "identity_attempts": {"id": {"status": "verified", "checked_at": "2026-01-01T00:00:00+00:00"}}, "artists": [{"name": "Band", "slug": "band", "musicbrainz_id": "id", "identity_bridge": {"musicbrainz_id": "id"}}]}
        merged = merge(base, incoming, "electric-eye")
        self.assertEqual(merged["artists"][0]["musicbrainz_id"], "id")
        self.assertEqual(merged["identity_attempts"]["id"]["status"], "verified")
        base["artists"][0]["musicbrainz_id"] = "other"
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            merge(base, incoming, "electric-eye")

    def test_merge_preserves_distinct_entries_and_newer_evidence(self):
        old = {"schema_version": 1, "records": {}, "artists": {"a": {"artist_id": 1, "checked_at": "2026-01-01T00:00:00+00:00"}}}
        new = {"schema_version": 1, "records": {}, "artists": {"a": {"artist_id": 2, "checked_at": "2026-02-01T00:00:00+00:00"}, "b": {"artist_id": 3, "checked_at": "2026-01-01T00:00:00+00:00"}}}
        result = merge(old, new, "apple")
        self.assertEqual(result["artists"]["a"]["artist_id"], 2)
        self.assertEqual(result["artists"]["b"]["artist_id"], 3)
        self.assertEqual(old["artists"]["a"]["artist_id"], 1)

    def test_equal_time_conflicts_fail_closed(self):
        entry = {"artist_id": 1, "checked_at": "2026-01-01T00:00:00+00:00"}
        left = {"schema_version": 1, "records": {}, "artists": {"a": entry}}
        right = {"schema_version": 1, "records": {}, "artists": {"a": {**entry, "artist_id": 2}}}
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            merge(left, right, "apple")

    def test_verified_result_survives_later_unresolved_retry(self):
        identity = {"artist": "Example"}
        positive = {"identity": identity, "result": {"status": "verified"}, "checked_at": "2026-01-01T00:00:00+00:00"}
        unresolved = {"identity": identity, "result": {"status": "artist_unresolved"}, "checked_at": "2026-02-01T00:00:00+00:00"}
        left = {"schema_version": 1, "records": {"one": positive}}
        right = {"schema_version": 1, "records": {"one": unresolved}}
        self.assertEqual(merge(left, right, "apple")["records"]["one"], positive)
        self.assertEqual(merge(right, left, "apple")["records"]["one"], positive)

    def test_electric_eye_merge_retains_payload_retry_state(self):
        base={'schema_version':1,'source_revision':'a','index_revision':'b','artists':[]}
        incoming={'schema_version':1,'source_revision':'a','index_revision':'b','artists':[], 'payload_identity_attempts':{'id':{'checked_at':'2026-12-23T12:00:00+00:00','status':'unresolved'}}}
        result=merge(base,incoming,'electric-eye')
        self.assertEqual(result['payload_identity_attempts']['id']['status'],'unresolved')
