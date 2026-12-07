import unittest
import json
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from engine.editorial import DEFAULT_POLICY
from engine.enrichment import enrich_state
from engine.export import build_export
from engine.inventory import empty_state, reconcile_all
from engine.manual_entries import upsert, _guard_existing_metadata, main
from engine.research import apply_resolutions
from preview.build_preview import public_metadata, build


class ManualEntryTests(unittest.TestCase):
    now = "2026-12-06T12:00:00+01:00"
    def test_create_revise_discover_review_merge_and_expire(self):
        entry = {"schema_version": 1, "artist": "Underground Artist", "title": "First Album", "date": "2027-01-15", "genres": ["folk"], "override": "include"}
        state, manual_id, rid = upsert(empty_state(), entry, self.now)
        enriched = enrich_state(state, [], policy=DEFAULT_POLICY)
        record = enriched["records"][rid]
        self.assertEqual(record["editorial_assessment"]["status"], "high")
        self.assertEqual(record["enrichment"]["verification"], "unverified")
        row = build_export(enriched, generated_at=self.now)["releases"][0]
        self.assertEqual(public_metadata(row)["genres"], ["folk"])
        self.assertEqual(public_metadata(row)["genre_scope"], "album")
        entry.update(id=manual_id, date="2027-01-22", override="auto")
        state, _, same_id = upsert(state, entry, "2026-12-07T12:00:00+01:00")
        self.assertEqual(rid, same_id)
        self.assertEqual(state["records"][rid]["date_history"][-1]["change_type"], "postponed")
        candidate = {"provider": "Source", "source": "Source", "source_id": "new", "artist": entry["artist"], "title": entry["title"], "release_type": "album", "date": entry["date"], "date_precision": "day", "territory": "worldwide", "source_url": "https://example.org/a", "observed_at": self.now, "evidence_type": "open_metadata", "verification": "candidate", "release_group_id": "11111111-1111-4111-8111-111111111111"}
        state = reconcile_all(state, {"Source": {"status": "complete", "rows": [candidate]}}, "2026-12-08T12:00:00+01:00")["state"]
        self.assertEqual(len(state["records"]), 2)
        queue_id, item = next((k, v) for k, v in state["research_queue"].items() if v["reason"] == "possible_authoritative_match")
        target = item["details"]["target_record_id"]
        resolution = {"schema_version": 1, "resolutions": {queue_id: {"status": "resolved", "resolution": {"type": "authoritative_identity_merge", "record_id": target, "reviewed_at": "2026-12-08T13:00:00+01:00"}}}}
        state = apply_resolutions(state, resolution)
        self.assertEqual(len(state["records"]), 1)
        self.assertEqual(len(state["records"][target]["observations"]), 2)
        state = reconcile_all(state, {}, "2027-01-23T12:00:00+01:00")["state"]
        self.assertEqual(state["records"][target]["status"], "past")

    def test_exclusion_and_restoration(self):
        entry = {"schema_version": 1, "artist": "Band", "title": "Album", "date": "2027-01-01", "override": "exclude"}
        state, identifier, rid = upsert(empty_state(), entry, self.now)
        self.assertEqual(enrich_state(state, [], policy=DEFAULT_POLICY)["records"][rid]["editorial_assessment"]["status"], "excluded")
        entry.update(id=identifier, override="auto")
        state, _, _ = upsert(state, entry, "2026-12-07T12:00:00+01:00")
        self.assertEqual(enrich_state(state, [], policy=DEFAULT_POLICY)["records"][rid]["editorial_assessment"]["status"], "research")

    def test_protected_correction_survives_reviewed_merge_and_can_be_released(self):
        entry = {"schema_version": 1, "artist": "Small Band", "title": "Album", "date": "2027-01-15"}
        state, manual_id, manual_rid = upsert(empty_state(), entry, self.now)
        row = {"provider": "Source", "source": "Source", "source_id": "new", "artist": "Small Band", "title": "Album", "release_type": "album", "date": "2027-01-15", "date_precision": "day", "territory": "worldwide", "source_url": "https://example.org/a", "observed_at": self.now, "evidence_type": "open_metadata", "verification": "candidate", "release_group_id": "11111111-1111-4111-8111-111111111111"}
        state = reconcile_all(state, {"Source": {"status": "complete", "rows": [row]}}, "2026-12-08T12:00:00+01:00")["state"]
        queue_id, item = next((k, v) for k, v in state["research_queue"].items() if v["reason"] == "possible_authoritative_match")
        target = item["details"]["target_record_id"]
        resolution = {"schema_version": 1, "resolutions": {queue_id: {"status": "resolved", "resolution": {"type": "authoritative_identity_merge", "record_id": target, "reviewed_at": "2026-12-08T13:00:00+01:00"}}}}
        state = apply_resolutions(state, resolution)
        entry.update(id=manual_id, title="Album: Corrected", protected_fields=["title"])
        state, _, rid = upsert(state, entry, "2026-12-09T12:00:00+01:00")
        self.assertEqual(rid, target)
        row["title"] = "Album: Source Update"
        state = reconcile_all(state, {"Source": {"status": "complete", "rows": [row]}}, "2026-12-10T12:00:00+01:00")["state"]
        self.assertEqual(state["records"][target]["identity"]["title"], "Album: Corrected")
        from engine.checkpoint import create_checkpoint, load_current
        enriched = enrich_state(state, [], policy=DEFAULT_POLICY)
        exported = build_export(enriched, generated_at="2026-12-10T12:00:00+01:00")
        self.assertEqual(next(r for r in exported["releases"] if r["id"] == target)["title"], "Album: Corrected")
        with tempfile.TemporaryDirectory() as root:
            from engine.publication import publish, current
            create_checkpoint(root, enriched, exported)
            publish(root, Path(root) / "publication")
            self.assertEqual(next(r for r in current(Path(root) / "publication")["export"]["releases"] if r["id"] == target)["title"], "Album: Corrected")
            state = load_current(root)["state"]
        entry["protected_fields"] = []
        state, _, _ = upsert(state, entry, "2026-12-11T12:00:00+01:00")
        self.assertEqual(state["records"][target]["identity"]["title"], "Album: Source Update")
        self.assertEqual(state["record_redirects"][manual_rid], target)
        state = reconcile_all(state, {}, "2027-01-16T12:00:00+01:00")["state"]
        self.assertEqual(state["records"][target]["status"], "past")

    def test_invalid_protected_fields_rejected(self):
        entry = {"schema_version": 1, "artist": "Band", "title": "Album", "date": "2027-01-01", "protected_fields": ["imaginary"]}
        with self.assertRaisesRegex(ValueError, "protected fields"):
            upsert(empty_state(), entry, self.now)

    def test_genre_lock_preserves_sources_and_releases_to_automatic_evidence(self):
        entry = {"schema_version": 1, "artist": "Small Band", "title": "Album", "date": "2027-01-15", "genres": ["folk"], "protected_fields": ["genres"]}
        state, manual_id, _ = upsert(empty_state(), entry, self.now)
        row = {"provider": "Source", "source": "Source", "source_id": "new", "artist": "Small Band", "title": "Album", "release_type": "album", "date": "2027-01-15", "date_precision": "day", "territory": "worldwide", "source_url": "https://example.org/a", "observed_at": self.now, "evidence_type": "open_metadata", "verification": "candidate", "release_group_id": "11111111-1111-4111-8111-111111111111", "genre_evidence": [{"label": "jazz", "scope": "album", "audited": True, "source_url": "https://example.org/a"}]}
        state = reconcile_all(state, {"Source": {"status": "complete", "rows": [row]}}, "2026-12-08T12:00:00+01:00")["state"]
        queue_id, item = next((k, v) for k, v in state["research_queue"].items() if v["reason"] == "possible_authoritative_match")
        target = item["details"]["target_record_id"]
        resolution = {"schema_version": 1, "resolutions": {queue_id: {"status": "resolved", "resolution": {"type": "authoritative_identity_merge", "record_id": target, "reviewed_at": "2026-12-08T13:00:00+01:00"}}}}
        state = apply_resolutions(state, resolution)
        record = enrich_state(state, [], policy=DEFAULT_POLICY)["records"][target]
        self.assertEqual(record["enrichment"]["genres"], ["folk"])
        projected = next(row for row in build_export(enrich_state(state, [], policy=DEFAULT_POLICY), generated_at=self.now)["releases"] if row["id"] == target)
        with patch("preview.build_preview.artist_styles", return_value=[{"label": "jazz"}]):
            self.assertEqual(public_metadata(projected)["genres"], ["folk"])
        self.assertEqual(record["observations"][next(k for k, v in record["observations"].items() if v["provider"] == "Source")]["genre_evidence"][0]["label"], "jazz")
        entry.update(id=manual_id, genres=[], protected_fields=["genres"])
        state, _, _ = upsert(state, entry, "2026-12-09T12:00:00+01:00")
        self.assertEqual(enrich_state(state, [], policy=DEFAULT_POLICY)["records"][target]["enrichment"]["genres"], [])
        entry["protected_fields"] = []
        state, _, _ = upsert(state, entry, "2026-12-10T12:00:00+01:00")
        self.assertEqual(enrich_state(state, [], policy=DEFAULT_POLICY)["records"][target]["enrichment"]["genres"], ["jazz"])

    def test_date_lock_controls_expiry_and_unlock_restores_later_source(self):
        entry = {"schema_version": 1, "artist": "Small Band", "title": "Album", "date": "2027-01-15", "protected_fields": ["date"]}
        state, manual_id, _ = upsert(empty_state(), entry, self.now)
        row = {"provider": "Source", "source": "Source", "source_id": "new", "artist": "Small Band", "title": "Album", "release_type": "album", "date": "2027-01-15", "date_precision": "day", "territory": "worldwide", "source_url": "https://example.org/a", "observed_at": self.now, "evidence_type": "open_metadata", "verification": "candidate", "release_group_id": "11111111-1111-4111-8111-111111111111"}
        state = reconcile_all(state, {"Source": {"status": "complete", "rows": [row]}}, "2026-12-08T12:00:00+01:00")["state"]
        queue_id, item = next((k, v) for k, v in state["research_queue"].items() if v["reason"] == "possible_authoritative_match")
        target = item["details"]["target_record_id"]
        resolution = {"schema_version": 1, "resolutions": {queue_id: {"status": "resolved", "resolution": {"type": "authoritative_identity_merge", "record_id": target, "reviewed_at": "2026-12-08T13:00:00+01:00"}}}}
        state = apply_resolutions(state, resolution)
        row["date"] = "2027-02-01"
        state = reconcile_all(state, {"Source": {"status": "complete", "rows": [row]}}, "2027-01-16T12:00:00+01:00")["state"]
        self.assertEqual(state["records"][target]["status"], "past")
        entry.update(id=manual_id, protected_fields=[])
        state, _, _ = upsert(state, entry, "2027-01-17T12:00:00+01:00")
        self.assertEqual(state["records"][target]["status"], "candidate")
        self.assertEqual({row["date"] for row in state["records"][target]["observations"].values()}, {"2027-01-15", "2027-02-01"})

    def test_manual_metadata_and_real_projection_without_external_id(self):
        entry = {"schema_version": 1, "artist": "Small Band", "title": "Unheard", "date": "2099-01-01",
                 "genres": ["jazz"], "source_url": "https://label.example/release",
                 "labels": [{"name": "Small Label", "verified": True, "official_label_url": "https://label.example/"}],
                 "artwork": [{"url": "https://label.example/cover.jpg", "usage_rights": "licensed"}]}
        state, _, _ = upsert(empty_state(), entry, self.now)
        exported = build_export(enrich_state(state, [], policy=DEFAULT_POLICY), generated_at=self.now)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root); generation = "a" * 64
            (path / "CURRENT").write_text(generation)
            target = path / generation / "checkpoint" / "g"; target.mkdir(parents=True)
            (target / "export.json").write_text(json.dumps(exported))
            manifest = {"checkpoint_generation": "g", "files": {"checkpoint/g/export.json": "unused"}}
            with patch("preview.build_preview.verify_bundle", return_value=manifest):
                build(path, path / "public")
            pointer = json.loads((path / "public" / "current.json").read_text())
            rows = json.loads((path / "public" / pointer["asset"]).read_text())["releases"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["genres"], ["jazz"])
        self.assertEqual(rows[0]["labels"], [{"name": "Small Label", "url": "https://label.example/"}])
        self.assertEqual(rows[0]["artwork_url"], "https://label.example/cover.jpg")

    def test_reversible_label_and_artwork_locks(self):
        entry = {"schema_version": 1, "artist": "Small Band", "title": "Album", "date": "2027-01-15", "source_url": "https://label.example/release", "labels": [{"name": "Manual Label", "verified": True}], "artwork": [{"url": "https://label.example/manual.jpg", "usage_rights": "licensed"}], "protected_fields": ["labels", "artwork"]}
        state, manual_id, rid = upsert(empty_state(), entry, self.now)
        provenance = [{"provider": "MusicBrainz", "source_url": "https://musicbrainz.org/release/a", "retrieved_at": self.now}]
        cache = {"schema_version": 1, "release_groups": {}, "wikidata": {}, "records": {rid: {"labels": [{"name": "Automatic Label", "entity_type": "record_label", "verification_status": "verified_metadata", "provenance": provenance}], "artwork": [{"url": "https://example.org/auto.jpg", "usage_rights": "public_domain", "provenance": provenance}]}}}
        def exported():
            return build_export(enrich_state(state, [], policy=DEFAULT_POLICY, metadata_cache=cache), generated_at=self.now)["releases"][0]
        row = exported()
        self.assertEqual(row["record_label_names"], ["Manual Label"])
        apple = {"album_url": "https://music.apple.com/fr/album/id1", "artist_url": None, "artwork_url": "https://example.org/apple.jpg", "artwork_provenance": "Apple Search API", "artwork_usage": "apple_promotional_badge_required"}
        with patch("preview.build_preview.verified_match", return_value=apple):
            self.assertEqual(public_metadata(row)["artwork_url"], "https://label.example/manual.jpg")
        entry.update(id=manual_id, labels=[], artwork=[])
        state, _, _ = upsert(state, entry, "2026-12-07T12:00:00+01:00")
        self.assertEqual(exported()["record_label_names"], [])
        self.assertEqual(exported()["artwork_urls"], [])
        entry["protected_fields"] = []
        state, _, _ = upsert(state, entry, "2026-12-08T12:00:00+01:00")
        self.assertEqual(exported()["record_label_names"], ["Automatic Label"])
        self.assertEqual(exported()["artwork_urls"], ["https://example.org/auto.jpg"])

    def test_unrelated_metadata_loss_blocks_checkpoint(self):
        old = {"releases": [{"id": "other", "genres": ["jazz"], "artwork": [], "label_assignments": [], "genre_evidence": []}]}
        new = {"releases": [{"id": "other", "genres": [], "artwork": [], "label_assignments": [], "genre_evidence": []}]}
        with self.assertRaisesRegex(ValueError, "lost unrelated genres"):
            _guard_existing_metadata(old, new, "manual")

    def test_cli_writes_and_verifies_a_real_checkpoint(self):
        from engine.checkpoint import create_checkpoint, load_current
        from tests.test_checkpoint import CheckpointTests
        state, exported = CheckpointTests().state_and_export()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root); checkpoint = path / "checkpoint"
            create_checkpoint(checkpoint, state, exported)
            entry = path / "entry.json"
            entry.write_text(json.dumps({"schema_version": 1, "artist": "Small Band", "title": "Album", "date": "2099-01-01"}))
            files = {"metadata": {"schema_version": 1, "records": {}, "release_groups": {}, "wikidata": {}},
                     "genre": {"schema_version": 1, "artists": {}, "release_groups": {}},
                     "eye": {"schema_version": 1, "artists": []}, "wiki": {"schema_version": 1, "artists": {}},
                     "apple": {"schema_version": 1, "records": {}}}
            for name, value in files.items(): (path / (name + ".json")).write_text(json.dumps(value))
            args = ["--checkpoint-root", str(checkpoint), "--entry", str(entry)]
            for option, name in (("--metadata-cache", "metadata"), ("--genre-cache", "genre"), ("--electric-eye-cache", "eye"), ("--wikidata-cache", "wiki"), ("--apple-cache", "apple")):
                args.extend([option, str(path / (name + ".json"))])
            output = StringIO()
            with redirect_stdout(output): main(args)
            result = json.loads(output.getvalue())
            current = load_current(checkpoint)
            self.assertEqual(current["generation"], result["generation"])
            self.assertIn(result["record_id"], current["state"]["records"])
