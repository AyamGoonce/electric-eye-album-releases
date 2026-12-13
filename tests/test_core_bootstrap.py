from datetime import date, datetime, timezone
from copy import deepcopy
import unittest
import json
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from engine.core_bootstrap import candidate, collect, discover_ids

GROUP = "dcbc9e26-6605-4269-b0a6-81bd6da9dbd2"
ARTIST = "11111111-1111-4111-8111-111111111111"
RELEASE = "22222222-2222-4222-8222-222222222222"
NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


class CoreBootstrapTests(unittest.TestCase):
    def setUp(self):
        credit = [{"name": "Artist", "artist": {"id": ARTIST, "name": "Artist"}}]
        self.group = {"id": GROUP, "primary-type": "Album", "secondary-types": [], "title": "Album", "artist-credit": credit, "first-release-date": "1999-01-01", "tags": [{"name": "not permitted"}]}
        self.releases = {"release-count": 1, "releases": [{"id": RELEASE, "status": "Official", "title": "Album", "artist-credit": deepcopy(credit), "date": "1999-01-01", "release-events": [{"date": "2027-01-29"}], "tags": [{"name": "not permitted"}]}]}

    def candidate(self):
        return candidate(GROUP, self.group, self.releases, observed_at=NOW.isoformat(), today=NOW.date())

    def test_only_core_event_date_and_fields_are_retained(self):
        row = self.candidate()
        self.assertEqual(row["date"], "2027-01-29")
        self.assertEqual(row["artist_ids"], [ARTIST])
        self.assertNotIn("tags", row)
        self.assertNotIn("genre_hints", row)
        self.assertEqual(row["release_group_id"], GROUP)

    def test_rejects_truncation_old_partial_or_different_identity(self):
        self.releases["release-count"] = 2
        self.assertIsNone(self.candidate())
        self.releases["release-count"] = 1
        events = self.releases["releases"][0]["release-events"]
        events.append({"date": "2026-01-01"})
        self.assertIsNone(self.candidate())
        events[-1] = {"date": "2026"}
        self.assertIsNone(self.candidate())
        events.pop()
        self.releases["releases"][0]["artist-credit"][0]["artist"]["id"] = RELEASE
        self.assertIsNone(self.candidate())

    def test_failure_is_partial_and_does_not_leak_response(self):
        def fetch(url):
            raise OSError("private response")
        result, report = collect([GROUP], now=NOW, fetch=fetch, pause=lambda _: None)
        self.assertEqual(result, {"status": "partial", "rows": [], "research": []})
        self.assertEqual(report["errors"], 1)

    def test_group_lookup_uses_one_request_for_complete_small_groups(self):
        calls = []
        payload = dict(self.group, releases=self.releases["releases"])
        result, report = collect([GROUP], now=NOW, fetch=lambda url: calls.append(url) or payload, pause=lambda _: None)
        self.assertEqual(report["accepted"], 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["rows"][0]["date"], "2027-01-29")

    def test_transient_http_failure_retries_once_and_reports_failure_categories(self):
        calls, pauses = [], []
        def fetch(url):
            calls.append(url)
            if len(calls) == 1:
                raise HTTPError(url, 503, "unavailable", {}, None)
            return dict(self.group, releases=self.releases["releases"])
        _, report = collect([GROUP], now=NOW, fetch=fetch, pause=pauses.append)
        self.assertEqual((report["accepted"], report["requests"], report["retries"]), (1, 2, 1))
        self.assertEqual(report["retry_causes"], {"http_503": 1})
        self.assertEqual(pauses, [3.0])
        def failure(url):
            raise HTTPError(url, 429, "private response", {}, None)
        _, report = collect([GROUP], now=NOW, fetch=failure, pause=lambda _: None)
        self.assertEqual(report["error_causes"], {"http_429": 1})
        self.assertEqual(report["requests"], 2)

    def test_full_linked_page_requires_browse_completeness(self):
        calls = []
        payload = dict(self.group, releases=self.releases["releases"] * 25)
        def fetch(url):
            calls.append(url)
            return payload if len(calls) == 1 else {"release-count": 101, "releases": self.releases["releases"]}
        result, report = collect([GROUP], now=NOW, fetch=fetch, pause=lambda _: None)
        self.assertEqual(len(calls), 2)
        self.assertEqual(report["accepted"], 0)
        self.assertEqual(result["rows"], [])

    def test_secondary_releases_excluded(self):
        self.group["secondary-types"] = ["Compilation"]
        self.assertIsNone(self.candidate())

    def test_discovery_discards_provider_metadata_and_deduplicates(self):
        payload = {"payload": {"releases": [{"release_group_mbid": GROUP, "release_tags": ["uncleared"], "release_date": "2027-01-01"}, {"release_group_mbid": GROUP}, {"release_group_mbid": "invalid"}]}}
        self.assertEqual(discover_ids(now=NOW, fetch=lambda _: payload), [GROUP])

    def test_build_verified_bundle_and_local_preview(self):
        from engine.core_bootstrap import main
        from engine.runtime_bundle import verify
        from preview.build_preview import build
        self.releases["releases"][0]["release-events"][0]["date"] = "2099-01-29"
        row = candidate(GROUP, self.group, self.releases, observed_at=NOW.isoformat(), today=date(2098, 12, 8))
        batch = {"status": "complete", "rows": [row], "research": []}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            out = StringIO()
            with patch("engine.core_bootstrap.collect", return_value=(batch, {"accepted": 1})), redirect_stdout(out):
                main(["--group", GROUP, "--checkpoint-root", str(path / "checkpoint"), "--bundle-root", str(path / "bundle")])
            report = json.loads(out.getvalue())
            verify(path / "bundle", report["bundle_generation"])
            # Preview consumes a CURRENT pointer, matching the runtime workflow.
            (path / "bundle" / "CURRENT").write_text(report["bundle_generation"])
            build(path / "bundle", path / "public")
            pointer = json.loads((path / "public" / "current.json").read_text())
            public = json.loads((path / "public" / pointer["asset"]).read_text())
            self.assertEqual(public["count"], 1)
            self.assertEqual(public["releases"][0]["date"], "2099-01-29")
            self.assertEqual(public["releases"][0]["source"], "")
            wiki = {"schema_version": 1, "artists": {ARTIST: {"status": "matched", "entity": "https://www.wikidata.org/entity/Q123", "labels": ["folk"], "checked_at": NOW.isoformat()}}}
            build(path / "bundle", path / "wiki-public", wikidata_cache=wiki, core_only=True)
            wiki_pointer = json.loads((path / "wiki-public" / "current.json").read_text())
            wiki_public = json.loads((path / "wiki-public" / wiki_pointer["asset"]).read_text())
            self.assertEqual(wiki_public["releases"][0]["genres"], ["folk"])
            eye = {"schema_version": 1, "artists": [{"name": "Artist", "slug": "artist", "aliases": [], "alternate_spellings": [], "musicbrainz_id": ARTIST, "has_direct_articles": True, "ambiguity": "distinctive", "evidence": []}]}
            build(path / "bundle", path / "eye-public", electric_eye_cache=eye, core_only=True)
            eye_pointer = json.loads((path / "eye-public" / "current.json").read_text())
            eye_public = json.loads((path / "eye-public" / eye_pointer["asset"]).read_text())
            self.assertEqual(eye_public["releases"][0]["artist_url"], "https://archive.electriceyerock.com/artist/artist/")
            eye["artists"][0]["musicbrainz_id"] = RELEASE
            build(path / "bundle", path / "eye-other", electric_eye_cache=eye, core_only=True)
            other_pointer = json.loads((path / "eye-other" / "current.json").read_text())
            self.assertIsNone(json.loads((path / "eye-other" / other_pointer["asset"]).read_text())["releases"][0]["artist_url"])
            with self.assertRaisesRegex(ValueError, "external enrichment"):
                build(path / "bundle", path / "other", apple_cache={}, core_only=True)
            with self.assertRaisesRegex(ValueError, "Invalid Apple cache"):
                build(path / "bundle", path / "invalid-apple", apple_cache={}, core_only=True, allow_apple_promotional=True)
            build(path / "bundle", path / "empty-apple", apple_cache={"schema_version": 1, "records": {}}, core_only=True, allow_apple_promotional=True)
            # A large inventory reduction is permitted only by the explicit
            # core-only transition; the old immutable asset remains intact.
            import hashlib
            old = {"count": 3, "releases": [dict(public["releases"][0], id=str(n)) for n in range(3)]}
            raw = json.dumps(old).encode()
            digest = hashlib.sha256(raw).hexdigest()
            filename = "releases-" + digest + ".json"
            (path / "public" / filename).write_bytes(raw)
            (path / "public" / "current.json").write_text(json.dumps({"asset": filename, "sha256": digest, "count": 3, "generated_at": "2026-01-01T00:00:00+00:00"}))
            with self.assertRaisesRegex(ValueError, "inventory collapse"):
                build(path / "bundle", path / "public", core_only=True)
            expired = [dict(public["releases"][0], id="expired-" + str(n), date="2020-01-01") for n in range(3)]
            expired.append(public["releases"][0])
            old = {"count": len(expired), "releases": expired}
            raw = json.dumps(old).encode()
            digest = hashlib.sha256(raw).hexdigest()
            filename = "releases-" + digest + ".json"
            (path / "public" / filename).write_bytes(raw)
            (path / "public" / "current.json").write_text(json.dumps({"asset": filename, "sha256": digest, "count": len(expired), "generated_at": "2026-01-01T00:00:00+00:00"}))
            build(path / "bundle", path / "public", core_only=True)
            build(path / "bundle", path / "public", core_only=True, allow_core_reseed=True)
            self.assertEqual((path / "public" / filename).read_bytes(), raw)

    def test_existing_owner_entry_survives_incremental_refresh(self):
        from engine.core_bootstrap import main
        from engine.checkpoint import create_checkpoint, load_current
        from engine.editorial import DEFAULT_POLICY
        from engine.enrichment import enrich_state
        from engine.export import build_export
        from engine.inventory import empty_state
        from engine.manual_entries import upsert
        state, _, rid = upsert(empty_state(), {"schema_version": 1, "artist": "Independent Artist", "title": "Album", "date": "2099-01-29", "genres": ["folk"], "protected_fields": ["genres"], "override": "include"}, NOW.isoformat())
        state = enrich_state(state, [], policy=DEFAULT_POLICY)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "checkpoint"
            create_checkpoint(root, state, build_export(state, generated_at=NOW.isoformat()))
            batch = {"status": "partial", "rows": [], "research": []}
            with patch("engine.core_bootstrap.collect", return_value=(batch, {"accepted": 0})), redirect_stdout(StringIO()):
                main(["--group", GROUP, "--checkpoint-root", str(root)])
            result = load_current(root)["state"]["records"][rid]
            self.assertEqual(result["enrichment"]["genres"], ["folk"])
            self.assertEqual(result["editorial_assessment"]["status"], "high")

    def test_multiple_backlog_batches_advance_persistent_cursor(self):
        from engine.core_bootstrap import main
        from engine.checkpoint import create_checkpoint, load_current
        from engine.editorial import DEFAULT_POLICY
        from engine.enrichment import enrich_state
        from engine.export import build_export
        from engine.inventory import empty_state
        from engine.manual_entries import upsert
        state, _, _ = upsert(empty_state(), {"schema_version": 1, "artist": "Artist", "title": "Album", "date": "2099-01-29"}, NOW.isoformat())
        state = enrich_state(state, [], policy=DEFAULT_POLICY)
        ids = ["00000000-0000-4000-8000-%012d" % i for i in range(1, 7)]
        calls = []
        def fake_collect(jobs, **kwargs):
            calls.append(jobs[:2])
            return {"status": "partial", "rows": [], "research": []}, {"accepted": 0}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "checkpoint"
            create_checkpoint(root, state, build_export(state, generated_at=NOW.isoformat()))
            with patch("engine.core_bootstrap.collect", side_effect=fake_collect), patch("engine.core_bootstrap.discover_ids", return_value=ids), redirect_stdout(StringIO()):
                for _ in range(2): main(["--discover", "--budget", "2", "--checkpoint-root", str(root)])
            self.assertEqual(calls, [ids[:2], ids[2:4]])
            self.assertEqual(load_current(root)["state"]["core_discovery_cursor"], 4)
