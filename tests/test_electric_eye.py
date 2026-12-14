import unittest
import json
from pathlib import Path

from engine.electric_eye import match, match_distinctive, _permitted_styles
from engine.editorial import DEFAULT_POLICY
from engine.enrichment import enrich_state
from tests import test_enrichment


class ElectricEyeTests(unittest.TestCase):
    def setUp(self):
        self.row = {"name": "The Example", "slug": "the-example", "aliases": ["Example"],
                    "alternate_spellings": [], "musicbrainz_id": "artist-id",
                    "has_direct_articles": True,
                    "ambiguity": "distinctive", "evidence": [{"label": "jazz",
                    "scope": "artist", "audited": True, "source_url": "https://example.org/evidence"}]}
        self.cache = {"schema_version": 1, "artists": [self.row]}

    def test_exact_alias_and_identifier_conflicts(self):
        record = {"identity": {"artist": "Example", "artist_ids": []}}
        self.assertEqual(match(record, self.cache)["match_status"], "provisional_name")
        self.assertIsNone(match(record, self.cache)["artist_url"])
        record["identity"]["artist_ids"] = ["different"]
        self.assertIsNone(match(record, self.cache))
        record["identity"]["artist_ids"] = ["artist-id"]
        self.assertEqual(match(record, self.cache)["match_status"], "identifier_confirmed")
        self.assertEqual(match(record, self.cache)["artist_url"], "https://archive.electriceyerock.com/artist/the-example/")
        self.row["has_direct_articles"] = False
        self.assertIsNone(match(record, self.cache)["artist_url"])
        self.cache["artists"].append(dict(self.row, slug="another"))
        self.assertIsNone(match(record, self.cache))

    def test_provisional_evidence_is_hint_and_id_promotes(self):
        state = test_enrichment.EnrichmentTests().state()
        record = next(iter(state["records"].values()))
        record["identity"]["artist"] = "The Example"
        result = enrich_state(state, [{"name": "Jazz Source", "genre": "general"}], policy=DEFAULT_POLICY, electric_eye_cache=self.cache)
        enrichment = next(iter(result["records"].values()))["enrichment"]
        self.assertEqual(enrichment["genres"], [])
        self.assertEqual(enrichment["genre_hints"], ["jazz"])
        self.assertEqual(enrichment["electric_eye_artist_match"]["match_status"], "provisional_name")
        record["identity"]["artist_ids"] = ["artist-id"]
        result = enrich_state(state, [{"name": "Jazz Source", "genre": "general"}], policy=DEFAULT_POLICY, electric_eye_cache=self.cache)
        self.assertEqual(next(iter(result["records"].values()))["enrichment"]["genres"], ["jazz"])

    def test_reviewed_wikidata_identity_corroborates_exact_name(self):
        self.row["musicbrainz_id"] = None
        self.row["review"] = {"evidence_url": "https://www.wikidata.org/wiki/Q42"}
        record = {"identity": {"artist": "The Example", "artist_ids": ["id"]}}
        cache = {"artists": {"id": {"status": "matched", "entity": "https://www.wikidata.org/entity/Q42"}}}
        self.assertEqual(match(record, self.cache, cache)["artist_url"], "https://archive.electriceyerock.com/artist/the-example/")
        cache["artists"]["id"]["entity"] = "https://www.wikidata.org/entity/Q43"
        self.assertIsNone(match(record, self.cache, cache)["artist_url"])
        record["identity"]["artist"] = "Unrelated"
        self.assertIsNone(match(record, self.cache, cache))

    def test_uncleared_musicbrainz_tags_do_not_become_public_genre(self):
        record = {"identity": {"artist": "The Example", "artist_ids": ["artist-id"]}}
        self.row["review"] = {"notes": "dominant MusicBrainz tags: jazz"}
        self.assertEqual(match(record, self.cache)["evidence"], [])
        self.row["evidence"].append({"label": "folk", "scope": "artist", "audited": True,
                                    "source_url": "https://github.com/AyamGoonce/electric-eye-concert-calendar/blob/" + "a" * 40 + "/concert_calendar/artist_identity_overrides.json"})
        self.assertEqual([x["label"] for x in match(record, self.cache)["evidence"]], ["folk"])
        self.row["review"] = {}
        self.row["evidence"][0]["source_url"] = "https://musicbrainz.org/artist/123"
        self.assertEqual([x["label"] for x in match(record, self.cache)["evidence"]], ["folk"])

    def test_distinctive_exact_match_and_collision_safeguards(self):
        self.row.update(name="Psychedelic Example Band", aliases=["The Example Band"], musicbrainz_id=None)
        record = {"identity": {"artist": "The Example Band", "artist_ids": ["id"]}}
        self.assertEqual(match_distinctive(record, self.cache)["artist_url"], "https://archive.electriceyerock.com/artist/the-example/")
        self.cache["artists"].append(dict(self.row, slug="other", musicbrainz_id="another"))
        self.assertIsNone(match_distinctive(record, self.cache))
        self.cache["artists"].pop()
        self.row["musicbrainz_id"] = "other"
        self.assertIsNone(match_distinctive(record, self.cache))
        self.row["musicbrainz_id"] = None
        self.row["ambiguity"] = "ambiguous"
        self.assertIsNone(match_distinctive(record, self.cache))
        self.row.update(name="Knives", aliases=[], ambiguity="distinctive")
        record["identity"]["artist"] = "Knives"
        self.assertIsNone(match_distinctive(record, self.cache))
        record["identity"]["artist"] = "The Example Band feat Someone"
        self.assertIsNone(match_distinctive(record, self.cache))

    def test_reviewed_discography_bridges_and_homonym_rejection(self):
        cache=json.loads((Path(__file__).resolve().parents[1]/"data/electric_eye_cache.json").read_text())
        for name,identifier in (("Delain","3b0e8f01-3fd9-4104-9532-1e4b526ce562"),("Saxon","bbd80354-597e-4d53-94e4-92b3a7cb8f2c"),("GANS","8e5c16ed-5bd1-4614-bede-41f594abf8d8"),("Knives","9419548f-7322-41e1-813e-8ff8114a2eab")):
            record={"identity":{"artist":name,"artist_ids":[identifier]}}
            self.assertTrue(match(record,cache)["artist_url"])
            record["identity"]["artist_ids"]=["12345678-9abc-def0-1234-56789abcdef0"]
            self.assertIsNone(match(record,cache))

    def test_committed_snapshot_has_no_musicbrainz_derived_style_notes(self):
        cache = json.loads((Path(__file__).resolve().parents[1] / "data/electric_eye_cache.json").read_text())
        for row in cache["artists"]:
            self.assertNotIn("musicbrainz", str((row.get("review") or {}).get("notes") or "").casefold())
            self.assertEqual(row.get("evidence") or [], _permitted_styles(row))

