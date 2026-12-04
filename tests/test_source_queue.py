import unittest
from engine.source_queue import plan,batches
class SourceQueueTests(unittest.TestCase):
    def test_all_sources_accounted(self):
        rows=[{"name":"a","genre":"rock","status":"audit_pending","url":"https://example.org"},
              {"name":"b","genre":"jazz","status":"audit_pending"},
              {"name":"c","status":"manual_only"},{"name":"d","status":"shadow_validated"},
              {"name":"e","status":"permitted","url":"https://example.org"}]
        r=plan(rows)
        self.assertEqual(r["total"],5)
        self.assertEqual(len(r["queue"]),3)
        self.assertEqual(len(r["ready"]),1)
        self.assertEqual(len(r["manual"]),1)
        self.assertEqual({x["action"] for x in r["queue"]},{"audit_access","locate_endpoint","implement_adapter"})
        self.assertEqual([len(x) for x in batches(r["queue"],2)],[2,1])
    def test_no_starvation(self):
        rows=[{"name":str(i),"genre":"rock"} for i in range(20)]+[{"name":"j","genre":"jazz"}]
        self.assertIn("j",[x["name"] for x in plan(rows)["queue"][:2]])
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            plan([{"name":"a"},{"name":"a"}])
