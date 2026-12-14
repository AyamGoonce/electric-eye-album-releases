import unittest
from datetime import date
from engine.licensed_genres import authorize, map_artist

class LicensedGenreTests(unittest.TestCase):
    def setUp(self):
        self.identifier='d5765860-abca-4246-9e2b-fc2e55aeed81'
        self.policy={'schema_version':1,'provider':'MusicBrainz supplementary','grant_reference':'example-grant','proof_url':'https://example.test/grant','commercial_use':True,'retention':True,'publication':True,'valid_from':'2026-01-01','valid_until':'2027-01-01'}
        self.today=date(2026,12,14)
    def test_denied_by_default_and_incomplete_grants(self):
        with self.assertRaises(PermissionError):map_artist(self.identifier,['rock'],self.policy,today=self.today)
        for field in ('commercial_use','retention','publication'):
            with self.assertRaises(PermissionError):authorize(dict(self.policy,**{field:False}),explicit_enable=True,today=self.today)
        with self.assertRaises(PermissionError):authorize(self.policy,explicit_enable=True,today=date(2028,1,1))
    def test_explicit_licensed_mapping_discards_unmapped_raw_tags(self):
        result=map_artist(self.identifier,['jazz-funk','unknown tag'],self.policy,explicit_enable=True,today=self.today)
        self.assertEqual(result['genres'],['funk','jazz'])
        self.assertNotIn('labels',result)
        with self.assertRaises(ValueError):map_artist('bad',['rock'],self.policy,explicit_enable=True,today=self.today)
