import json
from pathlib import Path
import unittest

from engine.registry import validate_registry, validate_shadow_coverage


class RegistryTests(unittest.TestCase):
    def source(self):
        return {
            "name": "Source", "url": "https://example.org/", "genre": "rock",
            "status": "adapter_tested", "enabled": False, "adapter": "rss",
            "audit": {"permission_confirmed": True,
                      "endpoint": "https://example.org/feed/",
                      "references": ["https://example.org/"]},
            "feeds": [{"group": "rock", "url": "https://example.org/feed/"}],
        }

    def test_repository_registry_is_valid(self):
        sources = json.loads(Path("data/source_registry.json").read_text())["sources"]
        self.assertEqual(validate_registry(sources), sources)

    def test_duplicate_and_unqualified_adapter_are_rejected(self):
        source = self.source()
        with self.assertRaises(ValueError):
            validate_registry([source, dict(source)])
        restricted = dict(source, status="manual_only")
        with self.assertRaises(ValueError):
            validate_registry([restricted])

    def test_shadow_must_cover_registry_exactly(self):
        source = self.source()
        with self.assertRaises(ValueError):
            validate_shadow_coverage([source], {})
        results = {"Source": {"status": "complete", "rows": []}}
        self.assertEqual(validate_shadow_coverage([source], results), results)

    def test_shadow_qualification_state_must_match_registry(self):
        source = self.source()
        with self.assertRaisesRegex(ValueError, "qualification mismatch"):
            validate_shadow_coverage([source], {
                "Source": {"status": "not_qualified", "rows": []},
            })
        gated = dict(source, status="audit_pending")
        gated.pop("adapter")
        gated.pop("audit")
        gated.pop("feeds")
        self.assertEqual(validate_shadow_coverage([gated], {
            "Source": {"status": "not_qualified", "rows": []},
        })["Source"]["status"], "not_qualified")
        with self.assertRaisesRegex(ValueError, "qualification mismatch"):
            validate_shadow_coverage([gated], {
                "Source": {"status": "complete", "rows": []},
            })

    def test_date_evidence_configuration_is_strict(self):
        source = self.source()
        source["date_evidence"] = {
            "kind": "official_release", "authority": "primary", "territory": "US",
        }
        self.assertEqual(validate_registry([source]), [source])
        source["date_evidence"]["authority"] = "retailer"
        with self.assertRaises(ValueError):
            validate_registry([source])


if __name__ == "__main__":
    unittest.main()
