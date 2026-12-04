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


if __name__ == "__main__":
    unittest.main()
