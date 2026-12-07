from engine.retention_audit import audit
from engine.runtime_bundle import capture
from tests.test_runtime_bundle import RuntimeBundleTests


class RetentionAuditTests(RuntimeBundleTests):
    def test_inventory_is_aggregate_and_does_not_infer_permission(self):
        root = self.root / "bundles"
        generation = capture(root, self.checkpoint, self.aux)["generation"]
        report = audit(root, generation)
        self.assertEqual(report["inventory_records"], 1)
        source = next(x for x in report["sources"] if x["provider"] == "Source")
        self.assertEqual(source["exclusive_records"], 1)
        self.assertEqual(source["retention_permission"], "not_established")
        self.assertNotIn("Artist", repr(report))
        self.assertEqual(report["caches"]["cache/genre-cache.json"]["retention_permission"], "not_established")
