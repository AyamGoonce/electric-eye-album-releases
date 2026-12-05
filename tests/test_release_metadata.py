from copy import deepcopy
import unittest

from engine.editorial import DEFAULT_POLICY
from engine.enrichment import enrich_state
from engine.export import build_export
from engine.inventory import empty_state, reconcile_all
from engine.metadata_refresh import refresh
from engine.release_metadata import validate_metadata_cache


class ReleaseMetadataTests(unittest.TestCase):
    observed = "2026-12-05T10:00:00+01:00"
    group_id = "12345678-1234-1234-1234-123456789abc"

    def state(self, provider="Official Label", extra=None):
        row = {
            "provider": provider, "source": provider, "source_id": "one",
            "artist": "Artist", "title": "Album", "release_type": "album",
            "release_group_id": self.group_id,
            "date": "2027-01-15", "date_precision": "day",
            "territory": "US", "source_url": "https://label.example/album",
            "observed_at": self.observed, "evidence_type": "publisher_announcement",
            "verification": "candidate",
        }
        row.update(extra or {})
        return reconcile_all(empty_state(), {
            provider: {"status": "complete", "rows": [row]},
        }, self.observed)["state"]

    def test_official_label_and_source_artwork_are_exported(self):
        registry = [{"name": "Official Label", "kind": "label",
                     "url": "https://label.example/",
                     "label_identity": {"name": "The Label",
                                        "official_label_url": "https://label.example/",
                                        "catalogue_url": "https://label.example/catalogue"}}]
        state = self.state(extra={"catalogue_number": "CAT-001", "artwork": [
            {"url": "https://label.example/cover.jpg", "usage_rights": "link_only"}]})
        enriched = enrich_state(state, registry, evidence={},
                                policy=deepcopy(DEFAULT_POLICY))
        exported = build_export(enriched, generated_at=self.observed)
        release = exported["releases"][0]
        self.assertEqual(release["record_label_names"], ["The Label"])
        self.assertEqual(release["catalogue_numbers"], ["CAT-001"])
        self.assertEqual(release["label_verification_status"], "official_source")
        self.assertEqual(release["artwork_urls"], ["https://label.example/cover.jpg"])
        self.assertEqual(release["artwork"][0]["usage_rights"], "link_only")
        self.assertEqual(exported["diagnostics"]["label_coverage"]["records"], 1)
        self.assertEqual(exported["diagnostics"]["artwork_coverage"]["records"], 1)

    def test_cached_multiple_territories_normalize_without_collapsing(self):
        provenance = [{"provider": "MusicBrainz",
                       "source_url": "https://musicbrainz.org/release/r1",
                       "retrieved_at": self.observed}]
        labels = [{"name": name, "imprint": None, "territory": territory,
                   "catalogue_number": catalogue, "official_label_url": None,
                   "catalogue_url": None, "entity_type": "record_label",
                   "verification_status": "verified_metadata", "provenance": provenance}
                  for name, territory, catalogue in (
                      ("Metal Blade", "US", "US-1"),
                      ("Metal Blade Records", "GB", "GB-2"))]
        cache = {"schema_version": 1, "release_groups": {
            self.group_id: {"labels": labels, "artwork": []}},
                 "wikidata": {}, "records": {}}
        mappings = {"schema_version": 1, "labels": {"metal-blade": {
            "canonical_name": "Metal Blade Records", "aliases": ["Metal Blade"],
            "official_label_url": "https://www.metalblade.com/"}}}
        enriched = enrich_state(self.state("Metadata Source"),
                                [{"name": "Metadata Source"}], evidence={},
                                policy=deepcopy(DEFAULT_POLICY), metadata_cache=cache,
                                label_mappings=mappings)
        release = build_export(enriched, generated_at=self.observed)["releases"][0]
        self.assertEqual(release["record_label_names"], ["Metal Blade Records"])
        self.assertEqual(release["catalogue_numbers"], ["GB-2", "US-1"])
        self.assertEqual(len(release["label_assignments"]), 2)

    def test_non_label_entity_is_rejected_and_missing_never_excludes(self):
        invalid = {"schema_version": 1, "release_groups": {self.group_id: {
            "labels": [{"name": "Retailer", "entity_type": "retailer",
                        "verification_status": "unverified", "provenance": []}],
            "artwork": []}}, "wikidata": {}, "records": {}}
        with self.assertRaisesRegex(ValueError, "record label"):
            validate_metadata_cache(invalid)
        enriched = enrich_state(self.state("Metadata Source"),
                                [{"name": "Metadata Source"}], evidence={},
                                policy=deepcopy(DEFAULT_POLICY))
        release = build_export(enriched, generated_at=self.observed)["releases"][0]
        self.assertEqual(release["label_verification_status"], "missing")
        self.assertEqual(release["status"], "candidate")

    def test_duplicate_metadata_combines_provenance_conservatively(self):
        prov1 = [{"provider": "First", "source_url": "https://example.org/one", "retrieved_at": self.observed}]
        prov2 = [{"provider": "Second", "source_url": "https://example.org/two", "retrieved_at": self.observed}]
        label = {"name": "Label", "entity_type": "record_label", "verification_status": "unverified", "provenance": prov1}
        second_label = {**label, "verification_status": "verified_metadata", "provenance": prov2}
        cache = {"schema_version": 1, "release_groups": {self.group_id: {
            "labels": [label, second_label], "artwork": [
                {"url": "https://example.org/cover", "usage_rights": "public_domain", "provenance": prov1},
                {"url": "https://example.org/cover", "usage_rights": "link_only", "provenance": prov2}]}}, "wikidata": {}, "records": {}}
        enriched = enrich_state(self.state("Metadata Source"), [{"name": "Metadata Source"}],
                                policy=deepcopy(DEFAULT_POLICY), metadata_cache=cache)
        metadata = next(iter(enriched["records"].values()))["release_metadata"]
        self.assertEqual(len(metadata["label_assignments"]), 1)
        self.assertEqual(metadata["label_assignments"][0]["verification_status"], "verified_metadata")
        self.assertEqual(len(metadata["label_assignments"][0]["provenance"]), 2)
        self.assertEqual(metadata["artwork"][0]["usage_rights"], "link_only")
        self.assertEqual(len(metadata["artwork"][0]["provenance"]), 2)

    def test_musicbrainz_refresh_is_bounded_cached_and_keeps_catalogue_pairing(self):
        export = {"releases": [{"release_group_id": self.group_id},
                               {"release_group_id": "other"}]}
        empty = {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {}}
        calls = []
        payload = {"releases": [{"id": "release-one", "country": "US",
                                  "label-info": [{"catalog-number": "CAT-9",
                                                  "label": {"name": "Label"}}],
                                  "cover-art-archive": {"front": True}}]}
        updated, diagnostics = refresh(export, empty, max_requests=1,
                                       fetch=lambda group: calls.append(group) or payload,
                                       pause=lambda _: None, retrieved_at=self.observed)
        self.assertEqual(len(calls), 1)
        self.assertEqual(diagnostics, {"requested": 1, "fetched": 1,
                                      "failed": [], "remaining": 1})
        entry = updated["release_groups"][calls[0]]
        self.assertEqual(entry["labels"][0]["catalogue_number"], "CAT-9")
        again, diagnostics = refresh({"releases": [{"release_group_id": calls[0]}]},
                                     updated, max_requests=1,
                                     fetch=lambda _: self.fail("cache miss"),
                                     pause=lambda _: None, retrieved_at=self.observed)
        self.assertEqual(again, updated)
        self.assertEqual(diagnostics["requested"], 0)
        self.assertEqual(diagnostics["fetched"], 0)

    def test_musicbrainz_refresh_isolates_provider_failures(self):
        export = {"releases": [{"release_group_id": self.group_id}]}
        empty = {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {}}
        updated, diagnostics = refresh(export, empty, max_requests=1,
                                       fetch=lambda _: (_ for _ in ()).throw(
                                           RuntimeError("temporary outage")),
                                       pause=lambda _: None, retrieved_at=self.observed)
        self.assertEqual(updated, empty)
        self.assertEqual(diagnostics["fetched"], 0)
        self.assertEqual(diagnostics["remaining"], 1)
        self.assertEqual(diagnostics["failed"][0]["release_group_id"], self.group_id)

    def test_musicbrainz_duplicate_label_keeps_each_release_source(self):
        export = {"releases": [{"release_group_id": self.group_id}]}
        empty = {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {}}
        release = {"id": "one", "country": "US", "label-info": [{"catalog-number": "A1", "label": {"name": "Label"}}]}
        updated, _ = refresh(export, empty, max_requests=1,
                             fetch=lambda _: {"releases": [release, {**release, "id": "two"}]},
                             pause=lambda _: None, retrieved_at=self.observed)
        labels = updated["release_groups"][self.group_id]["labels"]
        self.assertEqual(len(labels), 1)
        self.assertEqual(len(labels[0]["provenance"]), 2)

    def test_musicbrainz_pseudo_label_is_not_a_record_label(self):
        export = {"releases": [{"release_group_id": self.group_id}]}
        empty = {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {}}
        payload = {"releases": [{"id": "release-one", "country": "XW",
                                  "label-info": [{"catalog-number": None,
                                                  "label": {"name": "[no label]"}}]}]}
        updated, _ = refresh(export, empty, max_requests=1,
                             fetch=lambda _: payload, pause=lambda _: None,
                             retrieved_at=self.observed)
        self.assertEqual(updated["release_groups"][self.group_id]["labels"], [])

    def test_musicbrainz_distributor_is_not_a_record_label(self):
        export = {"releases": [{"release_group_id": self.group_id}]}
        empty = {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {}}
        payload = {"releases": [{"id": "release-one", "country": "XW",
                                  "label-info": [{"catalog-number": "D-1",
                                                  "label": {"name": "Delivery Co",
                                                            "type": "Distributor"}}]}]}
        updated, _ = refresh(export, empty, max_requests=1,
                             fetch=lambda _: payload, pause=lambda _: None,
                             retrieved_at=self.observed)
        self.assertEqual(updated["release_groups"][self.group_id]["labels"], [])

    def test_only_audited_label_sources_get_implicit_official_attribution(self):
        registry = [{"name": "Official Label", "kind": "label",
                     "url": "https://label.example/",
                     "status": "adapter_tested",
                     "audit": {"permission_confirmed": True}}]
        enriched = enrich_state(self.state(), registry, evidence={},
                                policy=deepcopy(DEFAULT_POLICY))
        release = build_export(enriched, generated_at=self.observed)["releases"][0]
        self.assertEqual(release["record_label_names"], ["Official Label"])
        publication = [{"name": "Official Label", "kind": "publication",
                        "url": "https://label.example/",
                        "audit": {"permission_confirmed": True}}]
        unenriched = enrich_state(self.state(), publication, evidence={},
                                  policy=deepcopy(DEFAULT_POLICY))
        self.assertEqual(build_export(unenriched, generated_at=self.observed)
                         ["releases"][0]["record_label_names"], [])


if __name__ == "__main__":
    unittest.main()
