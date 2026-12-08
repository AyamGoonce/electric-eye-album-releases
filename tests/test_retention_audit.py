import json
from engine.retention_audit import audit, enforce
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

    def test_wikipedia_evidence_requires_separate_retention_attestation(self):
        now = "2026-12-05T10:00:00+01:00"
        identifier = "11111111-1111-4111-8111-111111111111"
        wiki = {"schema_version": 1, "artists": {identifier: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": [], "checked_at": now}},
                "wikipedia": {identifier: {"status": "resolved", "entity": "https://www.wikidata.org/entity/Q123", "labels": ["folk"], "checked_at": now, "license": "CC BY-SA 4.0", "source_url": "https://en.wikipedia.org/w/index.php?title=Example&oldid=123"}}}
        apple_path = self.root / "apple.json"; apple_path.write_text(json.dumps({"schema_version": 1, "records": {}}))
        wiki_path = self.root / "wiki.json"; wiki_path.write_text(json.dumps(wiki))
        aux = {**self.aux, "apple-cache.json": apple_path, "wikidata-genre-cache.json": wiki_path}
        root = self.root / "bundles"
        generation = capture(root, self.checkpoint, aux)["generation"]
        report = audit(root, generation)
        special = "cache/wikidata-genre-cache.json#wikipedia"
        self.assertIn(special, report["caches"])
        policy = {"schema_version": 1, "approved_sources": ["Source"], "approved_caches": [x for x in report["caches"] if x != special], "derived_state_reviewed": True, "source_run_metadata_reviewed": True}
        with self.assertRaisesRegex(ValueError, "Retention approval missing"):
            enforce(report, policy)
        policy["approved_caches"].append(special)
        self.assertTrue(enforce(report, policy))

    def test_nonempty_cache_requires_separate_permission(self):
        from tests.test_remote_state import RemoteStateTests
        helper = RemoteStateTests(methodName="test_promote_recover_rollback_and_bounded_retention")
        helper.setUp()
        self.addCleanup(helper.tmp.cleanup)
        generation = helper.generation(1)
        report = audit(helper.root / "bundles", generation)
        self.assertIn("cache/genre-cache.json#nonempty", report["caches"])
        policy = dict(helper.policy, approved_caches=[x for x in helper.policy["approved_caches"] if not x.endswith("#nonempty")])
        with self.assertRaisesRegex(ValueError, "Retention approval missing"):
            enforce(report, policy)
