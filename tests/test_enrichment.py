from copy import deepcopy
import unittest

from engine.editorial import DEFAULT_POLICY
from engine.enrichment import enrich_state
from engine.inventory import empty_state, reconcile_all


class EnrichmentTests(unittest.TestCase):
    observed = "2026-12-05T10:00:00+01:00"

    def state(self):
        row = {
            "provider": "Jazz Source", "source": "Jazz Source", "source_id": "one",
            "artist": "Artist", "title": "Album", "release_type": "album",
            "date": "2027-01-15", "date_precision": "day", "territory": "worldwide",
            "source_url": "https://example.org/one", "observed_at": self.observed,
            "evidence_type": "publisher_announcement", "verification": "candidate",
        }
        return reconcile_all(empty_state(), {
            "Jazz Source": {"status": "complete", "rows": [row]},
        }, self.observed)["state"]

    def test_source_genre_is_hint_not_confirmation(self):
        state = enrich_state(self.state(), [{"name": "Jazz Source", "genre": "jazz"}],
                             evidence={}, policy=deepcopy(DEFAULT_POLICY))
        record = next(iter(state["records"].values()))
        self.assertEqual(record["enrichment"]["genres"], [])
        self.assertEqual(record["enrichment"]["genre_hints"], ["jazz"])
        self.assertIn("genre_unresolved", record["enrichment"]["research_reasons"])
        self.assertEqual(record["editorial_assessment"]["status"], "research")

    def test_reviewed_evidence_can_verify_classify_and_score(self):
        state = self.state()
        record_id = next(iter(state["records"]))
        url = "https://label.example/release"
        evidence = {record_id: {
            "dates": [{"kind": "official_release", "date": "2027-01-15",
                       "origin_id": "label", "source_url": url,
                       "territory": "worldwide", "authority": "primary"}],
            "styles": [{"label": "jazz-funk", "scope": "album", "audited": True,
                        "source_url": url}],
            "editorial": [{"category": value, "strength": 1, "audited": True,
                           "source_url": url}
                          for value in ("career", "critical", "scope")],
        }}
        enriched = enrich_state(state, [{"name": "Jazz Source", "genre": "jazz"}],
                                evidence=evidence, policy=deepcopy(DEFAULT_POLICY))
        record = enriched["records"][record_id]
        self.assertEqual(record["enrichment"]["verification"], "verified")
        self.assertEqual(record["enrichment"]["genres"], ["funk", "jazz"])
        self.assertEqual(record["editorial_assessment"]["status"], "high")

    def test_redirected_evidence_follows_authoritative_merge(self):
        state = self.state()
        record_id = next(iter(state["records"]))
        old_id = "retired-provisional-record"
        state["record_redirects"][old_id] = record_id
        url = "https://label.example/release"
        evidence = {old_id: {
            "dates": [{"kind": "official_release", "date": "2027-01-15",
                       "origin_id": "label", "source_url": url,
                       "territory": "worldwide", "authority": "primary"}],
            "styles": [{"label": "jazz", "scope": "album", "audited": True,
                        "source_url": url}],
        }}
        enriched = enrich_state(state, [{"name": "Jazz Source", "genre": "jazz"}],
                                evidence=evidence, policy=deepcopy(DEFAULT_POLICY))
        record = enriched["records"][record_id]
        self.assertEqual(record["enrichment"]["verification"], "verified")
        self.assertEqual(record["enrichment"]["genres"], ["jazz"])

    def test_invalid_or_orphaned_reviewed_evidence_fails_visibly(self):
        state = self.state()
        record_id = next(iter(state["records"]))
        with self.assertRaisesRegex(ValueError, "unknown record"):
            enrich_state(state, [{"name": "Jazz Source", "genre": "jazz"}],
                         evidence={"typo": {}}, policy=deepcopy(DEFAULT_POLICY))
        invalid = {record_id: {"styles": [{
            "label": "jazz", "scope": "source", "audited": True,
            "source_url": "not-a-url",
        }]}}
        with self.assertRaisesRegex(ValueError, "style evidence"):
            enrich_state(state, [{"name": "Jazz Source", "genre": "jazz"}],
                         evidence=invalid, policy=deepcopy(DEFAULT_POLICY))

    def test_typed_source_evidence_can_verify_date_and_genre(self):
        state = self.state()
        observation = next(iter(next(iter(state["records"].values()))
                                ["observations"].values()))
        observation["genre_evidence"] = [{
            "label": "Jazz-funk", "scope": "album", "audited": True,
            "source_url": observation["source_url"],
        }]
        registry = [{"name": "Jazz Source", "kind": "label", "genre": "jazz",
                     "date_evidence": {"kind": "official_release",
                                       "authority": "primary",
                                       "territory": "worldwide"}}]
        enriched = enrich_state(state, registry, evidence={},
                                policy=deepcopy(DEFAULT_POLICY))
        record = next(iter(enriched["records"].values()))
        self.assertEqual(record["enrichment"]["verification"], "verified")
        self.assertEqual(record["enrichment"]["genres"], ["funk", "jazz"])
        self.assertEqual(record["enrichment"]["date_evidence"][0]["authority"],
                         "primary")


if __name__ == "__main__":
    unittest.main()
