import unittest

from engine.listenbrainz import parse_fresh_releases


class ListenBrainzTests(unittest.TestCase):
    def release(self, **overrides):
        row = {
            "artist_credit_name": "Artist",
            "artist_mbids": ["22222222-2222-4222-8222-222222222222"],
            "release_date": "2027-01-15",
            "release_group_mbid": "11111111-1111-4111-8111-111111111111",
            "release_group_primary_type": "Album",
            "release_group_secondary_type": None,
            "release_name": "Example",
        }
        row.update(overrides)
        return row

    def test_album_candidate(self):
        row, = parse_fresh_releases({"payload": {"releases": [self.release()]}})
        self.assertEqual((row["artist"], row["title"], row["date"]),
                         ("Artist", "Example", "2027-01-15"))
        self.assertEqual(row["verification"], "candidate")

    def test_excludes_non_album_secondary_and_partial_dates(self):
        releases = [
            self.release(**{"release_group_primary_type": "Single"}),
            self.release(**{"release_group_secondary_type": "Compilation"}),
            self.release(**{"release_date": "2027-01"}),
        ]
        self.assertEqual(parse_fresh_releases({"payload": {"releases": releases}}), [])

    def test_deduplicates_release_group(self):
        release = self.release()
        self.assertEqual(len(parse_fresh_releases(
            {"payload": {"releases": [release, dict(release)]}})), 1)

    def test_malformed_payload(self):
        with self.assertRaises(ValueError):
            parse_fresh_releases({})

    def test_release_tags_are_provisional_and_preserve_provenance(self):
        from engine.adapters import normalize_candidate
        from engine.editorial import DEFAULT_POLICY
        from engine.enrichment import enrich_state
        from engine.inventory import empty_state, reconcile_all
        release = self.release(release_tags=["jazz", "jazz", "instrumental"])
        row, = parse_fresh_releases({"payload": {"releases": [release]}})
        self.assertEqual(row["genre_hints"], ["jazz", "instrumental"])
        timestamp = "2026-12-05T10:00:00+00:00"
        source = {"name": "ListenBrainz", "genre": "general"}
        row = normalize_candidate(row, source, evidence_type="open_metadata", observed_at=timestamp)
        state = reconcile_all(empty_state(), {"ListenBrainz": {"status": "complete", "rows": [row]}}, timestamp)["state"]
        record = next(iter(enrich_state(state, [source], policy=DEFAULT_POLICY)["records"].values()))
        self.assertEqual(record["enrichment"]["genres"], [])
        self.assertEqual(record["enrichment"]["genre_hints"], ["jazz"])
        self.assertEqual(record["enrichment"]["genre_classifications"][0]["status"], "provisional")
        self.assertIn("listenbrainz.org", record["enrichment"]["genre_classifications"][0]["source_url"])
        with self.assertRaises(ValueError):
            parse_fresh_releases({"payload": {"releases": [self.release(release_tags="jazz")]}})


if __name__ == "__main__":
    unittest.main()
