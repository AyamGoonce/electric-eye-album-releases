import unittest
from datetime import datetime, timedelta, timezone
from engine.future_genre import (ALBUMS, BINDINGS, BACKOFF, refresh_albums, bind_reviews,
                                 artist_evidence, album_evidence, identity)
from engine.genre_maintenance import maintain
from engine.merge_evidence_cache import merge
from engine.runtime_bundle import validate_wikidata_cache
from engine.reviewed_artist_genres import validate as validate_owned
from preview.build_preview import public_metadata

ARTIST = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"
OLD_GROUP = "00000000-0000-4000-8000-000000000010"
NEW_GROUP = "00000000-0000-4000-8000-000000000011"
ANCHOR = "00000000-0000-4000-8000-000000000020"
NEW = "00000000-0000-4000-8000-000000000021"
NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)
EMPTY = {"schema_version": 1, "artists": {}}


def row(group=NEW_GROUP, identifier=NEW, artist_id=ARTIST, title="Future Album", date="2027-06-01"):
    return {"id": identifier, "release_group_id": group, "release_type": "album",
            "artist": "Verified Artist", "artist_ids": [artist_id],
            "title": title, "candidate_dates": [date], "status": "candidate",
            "evidence": [{"provider": "MusicBrainz core data dumps", "evidence_type": "open_metadata",
                          "source_id": group, "date_precision": "day", "date": date}],
            "genre_classifications": [], "artwork": []}


def reviewed():
    return validate_owned({"schema_version": 1, "artists": {}, "releases": {
        ANCHOR: {"artist": "Verified Artist", "title": "Original Album", "date": "2027-02-01",
                 "labels": ["jazz"], "scope": "artist", "source_url": "https://example.test/artist",
                 "source_type": "official_artist", "rights_basis": "owner-reviewed public factual genre labels",
                 "identity_evidence": "Exact credited artist and album.", "genre_evidence": "Verified artist genre.",
                 "reviewed_at": "2027-01-01", "confidence": "strongly_supported"}
    }})


def wikidata(group=NEW_GROUP, performer_id=ARTIST, entity="Q11", genre="rock", title="Future Album"):
    return {k: {"value": value} for k, value in {
        "group": group, "album": "https://www.wikidata.org/entity/" + entity,
        "performer": "https://www.wikidata.org/entity/Q2", "artistId": performer_id,
        "albumLabel": title, "genreLabel": genre}.items()}


class FutureGenreTests(unittest.TestCase):
    def test_actual_maintenance_cli_enriches_new_release_before_preview(self):
        import contextlib
        import hashlib
        import io
        import json
        import os
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        from engine.genre_maintenance import main
        old = row(OLD_GROUP, ANCHOR, title="Original Album", date="2027-02-01")
        fresh = row(date="2099-06-01")
        # A valid same-day core observation still counts when the legacy
        # candidate_dates field is empty.
        fresh["candidate_dates"] = []
        fresh["verified_date"] = "2099-06-01"
        export = {"releases": [old, fresh]}
        public = {"releases": [{"id": ANCHOR, "date": "2027-02-01", "genres": ["jazz"]}]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"data").mkdir()
            (root/"data"/"owned_artist_genres.json").write_text(json.dumps(reviewed()))
            (root/"export.json").write_text(json.dumps(export))
            (root/"public").mkdir()
            raw = json.dumps(public).encode()
            digest = hashlib.sha256(raw).hexdigest()
            name = "releases-" + digest + ".json"
            (root/"public"/name).write_bytes(raw)
            (root/"public"/"current.json").write_text(json.dumps({"asset": name, "sha256": digest}))
            current = os.getcwd()
            try:
                os.chdir(root)
                args = ["genre_maintenance", "--export", "export.json", "--cache", "cache.json", "--eligible-preview", "public"]
                with patch("sys.argv", args), patch("engine.export.validate_export", side_effect=lambda x: x), \
                     patch("engine.genre_maintenance.refresh", side_effect=lambda rows, cache, **kw: (cache, {"requested_artists": 0})), \
                     patch("engine.future_genre._fetch", return_value={"results": {"bindings": [wikidata()]}}), \
                     contextlib.redirect_stdout(io.StringIO()) as stdout:
                    main()
                report = json.loads(stdout.getvalue())
                cache = json.loads(Path("cache.json").read_text())
                self.assertEqual(report["wikidata_albums"]["requested"], 1)
                self.assertEqual(report["prepublication_genre_audit"]["fresh_candidates_still_unclassified"], 0)
                self.assertEqual(report["cohorts"]["new_candidate_releases"], 1)
                self.assertEqual(public_metadata(fresh, wikidata_cache=cache, owned_genres=reviewed())["genres"], ["rock"])
                self.assertEqual(report["reviewed_artist_bindings"]["bound"], 1)
            finally:
                os.chdir(current)

    def test_artists_reuse_review_when_original_leaves_inventory(self):
        old = row(OLD_GROUP, ANCHOR, title="Original Album", date="2027-02-01")
        owned = reviewed()
        cache, report = bind_reviews([old], EMPTY, owned, now=NOW)
        self.assertEqual(report["bound"], 1)
        validate_wikidata_cache(cache)
        self.assertEqual(cache[BINDINGS][ANCHOR]["artist_id"], ARTIST)
        # Rehearse a later calendar with only the brand-new release. The
        # reviewed original is no longer available, but its identity is.
        cache, report = bind_reviews([row()], cache, owned, now=NOW+timedelta(days=120))
        self.assertEqual(report["bound"], 1)
        projected = public_metadata(row(), wikidata_cache=cache, owned_genres=owned)
        self.assertEqual(projected["genres"], ["jazz"])
        self.assertEqual(projected["genre_scope"], "artist")
        self.assertEqual(projected["genre_sources"][0]["source_url"], "https://example.test/artist")
        self.assertIsNone(artist_evidence(row(artist_id=OTHER), cache, owned))
        wrong = dict(row(), artist="Homonym")
        self.assertIsNone(artist_evidence(wrong, cache, owned))
        owned["releases"][ANCHOR]["labels"] = ["rock"]
        self.assertIsNone(artist_evidence(row(), cache, owned))
        self.assertIsNone(artist_evidence(row(), cache, {"schema_version": 1, "artists": {}}))

    def test_binding_fails_closed_for_drift_and_conflicting_artist(self):
        owned = reviewed()
        bad = row(OLD_GROUP, ANCHOR, title="Original Album", date="2027-02-02")
        cache, report = bind_reviews([bad], EMPTY, owned, now=NOW)
        self.assertEqual(report["bound"], 0)
        old = row(OLD_GROUP, ANCHOR, title="Original Album", date="2027-02-01")
        cache, _ = bind_reviews([old], EMPTY, owned, now=NOW)
        cache, _ = bind_reviews([bad], cache, owned, now=NOW+timedelta(days=1))
        self.assertEqual(artist_evidence(row(), cache, owned)["genres"], ["jazz"])
        cache, report = bind_reviews([dict(old, artist_ids=[OTHER])], cache, owned, now=NOW+timedelta(days=2))
        self.assertEqual(report["ambiguous"], 1)
        self.assertIsNone(artist_evidence(row(), cache, owned))
        self.assertIsNone(artist_evidence(row(artist_id=OTHER), cache, owned))
        self.assertIsNone(identity(dict(row(), evidence=[])))
        self.assertIsNone(identity(dict(row(), artist_ids=[ARTIST, OTHER])))

    def test_new_release_exact_album_overrides_artist_fallback(self):
        old = row(OLD_GROUP, ANCHOR, title="Original Album", date="2027-02-01")
        owned = reviewed()
        cache, _ = bind_reviews([old], EMPTY, owned, now=NOW)
        def fetch(url):
            self.assertIn(NEW_GROUP, url)
            self.assertNotIn(OLD_GROUP, url)
            return {"results": {"bindings": [wikidata()]}}
        cache, report = refresh_albums([row()], cache, fresh_ids=[NEW], now=NOW, fetch=fetch)
        self.assertEqual(report["requested"], 1)
        self.assertEqual(report["mapped"], 1)
        validate_wikidata_cache(cache)
        output = public_metadata(row(), wikidata_cache=cache, owned_genres=owned)
        self.assertEqual(output["genres"], ["rock"])
        self.assertEqual(output["genre_scope"], "album")
        self.assertEqual(output["genre_sources"][0]["licence"], "CC0-1.0")
        # No title-only, wrong artist, or collaboration leakage.
        self.assertIsNone(album_evidence(dict(row(), title="Other Album"), cache))
        self.assertIsNone(album_evidence(row(artist_id=OTHER), cache))
        merged = merge(EMPTY, cache, "wikidata")
        self.assertEqual(merged[ALBUMS], cache[ALBUMS])
        self.assertEqual(merged[BINDINGS], cache[BINDINGS])
        # Manual genre lock suppresses automatic findings.
        locked = dict(row(), evidence=[*row()["evidence"],
                      {"provider": "Electric Eye Editorial", "evidence_type": "manual_editorial", "manual_protected_fields": ["genres"]}])
        self.assertEqual(public_metadata(locked, wikidata_cache=cache, owned_genres=owned)["genres"], [])

    def test_ambiguity_negative_cache_and_provider_outage(self):
        cache, report = refresh_albums([row()], EMPTY, now=NOW, fetch=lambda _: {"results": {"bindings": [wikidata(), wikidata(entity="Q12")]}})
        self.assertEqual(cache[ALBUMS][NEW_GROUP]["status"], "ambiguous")
        self.assertIsNone(album_evidence(row(), cache))
        negative, report = refresh_albums([row()], cache, now=NOW+timedelta(days=1), fetch=lambda _: self.fail("negative queried too soon"))
        self.assertEqual(report["requested"], 0)
        self.assertEqual(negative, cache)
        def fail(_): raise OSError("provider unavailable")
        retry, report = refresh_albums([row()], cache, now=NOW+timedelta(days=31), fetch=fail)
        self.assertEqual(retry[ALBUMS], cache[ALBUMS])
        self.assertIn(BACKOFF, retry)
        self.assertEqual(report["failure"], "OSError")
        refreshed, report = refresh_albums([row()], retry, now=NOW+timedelta(days=31, hours=2), fetch=lambda _: {"results": {"bindings": [wikidata()]}})
        self.assertEqual(album_evidence(row(), refreshed)["genres"], ["rock"])
        retained, report = refresh_albums([row()], refreshed, now=NOW+timedelta(days=62), fetch=lambda _: {"results": {"bindings": []}})
        self.assertEqual(report["retained"], 1)
        self.assertEqual(album_evidence(row(), retained)["genres"], ["rock"])

    def test_performer_or_title_mismatch_is_not_genre_evidence(self):
        for result in (wikidata(performer_id=OTHER), wikidata(title="Other Album")):
            cache, _ = refresh_albums([row()], EMPTY, now=NOW, fetch=lambda _: {"results": {"bindings": [result]}})
            self.assertEqual(cache[ALBUMS][NEW_GROUP]["status"], "identity_mismatch")
            self.assertIsNone(album_evidence(row(), cache))

    def test_fresh_candidates_prioritized_without_starving_older_queue(self):
        old = row(OLD_GROUP, ANCHOR, artist_id=OTHER, title="Earlier Album", date="2027-01-02")
        def fetch(url):
            self.assertIn(NEW_GROUP, url)
            self.assertNotIn(OLD_GROUP, url)
            return {"results": {"bindings": [wikidata()]}}
        cache, report = refresh_albums([old, row()], EMPTY, budget=1, fresh_ids=[NEW], now=NOW, fetch=fetch)
        self.assertEqual(report["pending"], 1)
        self.assertIn(NEW_GROUP, cache[ALBUMS])
        self.assertNotIn(OLD_GROUP, cache[ALBUMS])
        def artist_fetch(url):
            self.assertIn(ARTIST, url)
            self.assertNotIn(OTHER, url)
            return {"results": {"bindings": [{"mbid": {"value": ARTIST}, "artist": {"value": "https://www.wikidata.org/entity/Q2"}, "genreLabel": {"value": "rock"}}]}}
        cache, report = maintain([old, row()], EMPTY, budget=1, now=NOW, fresh_ids=[NEW], fetch=artist_fetch)
        self.assertEqual(cache["artists"][ARTIST]["labels"], ["rock"])
        self.assertEqual(report["pending"], 1)
        self.assertEqual(cache["maintenance"]["artists"][OTHER]["state"], "pending")


if __name__ == "__main__":
    unittest.main()
