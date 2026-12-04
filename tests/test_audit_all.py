import unittest
from engine.audit_all import audit
class AuditTests(unittest.TestCase):
    def test_all_entries_and_no_permission_inference(self):
        calls=[]
        def fetch(url):
            calls.append(url)
            return "User-agent: *\nDisallow: /blocked"
        rows=audit([{"name":"a","url":"https://example.org/a"},{"name":"b","url":"https://example.org/blocked"},{"name":"c","status":"manual_only","url":"https://other.example/"}],fetch=fetch,pause=lambda _:None)
        self.assertEqual(len(rows),3)
        self.assertEqual(len(calls),1)
        self.assertEqual(rows[0]["result"],"access_review_required")
        self.assertFalse(rows[0]["permission_confirmed"])
        self.assertEqual(rows[1]["result"],"robots_disallowed")
        self.assertEqual(rows[2]["result"],"restricted")
