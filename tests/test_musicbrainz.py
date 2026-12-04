import unittest
from engine.musicbrainz import parse_page

class MusicBrainzTests(unittest.TestCase):
    def group(self, **overrides):
        row = {"id":"11111111-1111-4111-8111-111111111111","title":"Example",
               "primary-type":"Album","secondary-types":[],
               "first-release-date":"2027-01-15",
               "artist-credit":[{"name":"Artist A","joinphrase":" & ","artist":{"id":"22222222-2222-4222-8222-222222222222"}},{"name":"Artist B","artist":{"id":"33333333-3333-4333-8333-333333333333"}}]}
        row.update(overrides)
        return row

    def test_candidate(self):
        row, = parse_page({"release-groups":[self.group()]})
        self.assertEqual(row["artist"], "Artist A & Artist B")
        self.assertEqual(row["verification"], "candidate")
        self.assertEqual(len(row["artist_ids"]), 2)

    def test_partial_date(self):
        self.assertEqual(parse_page({"release-groups":[self.group(**{"first-release-date":"2027-01"})]}), [])

    def test_single(self):
        self.assertEqual(parse_page({"release-groups":[self.group(**{"primary-type":"Single"})]}), [])

    def test_malformed_page(self):
        with self.assertRaises(ValueError):
            parse_page({})

    def test_invalid_date(self):
        with self.assertRaises(ValueError):
            parse_page({"release-groups":[self.group(**{"first-release-date":"2027-02-30"})]})
