import unittest
from engine.discovery import discover
from engine.inventory import reconcile

class DiscoveryTests(unittest.TestCase):
    def run_client(self, fetch, **kw):
        return discover("2026-12-01","2027-12-31",user_agent="Test/1.0",authorized=True,fetch=fetch,sleep=lambda _:None,**kw)

    def test_denied_by_default(self):
        with self.assertRaises(PermissionError):
            discover("2026-12-01","2027-12-31",user_agent="Test")

    def test_empty_success(self):
        self.assertEqual(self.run_client(lambda _:{"count":0,"release-groups":[]})["status"],"complete")

    def test_empty_partial(self):
        self.assertEqual(self.run_client(lambda _:{"count":1,"release-groups":[]})["status"],"failed")

    def test_page_budget(self):
        group = {"primary-type":"Single"}
        self.assertEqual(self.run_client(lambda _:{"count":3,"release-groups":[group]},max_pages=1)["status"],"partial")

    def test_retention_and_stable_id(self):
        row={"source":"MusicBrainz","source_id":"abc","date":"2027-01-01"}
        first=reconcile({},{"status":"complete","rows":[row]},"2026-12-04")
        second=reconcile(first,{"status":"failed","rows":[]},"2026-12-05")
        self.assertEqual(first,second)
        third=reconcile(second,{"status":"complete","rows":[dict(row,date="2027-02-01")]},"2026-12-06")
        self.assertEqual(list(first),list(third))
        self.assertEqual(next(iter(third.values()))["first_seen"],"2026-12-04")
