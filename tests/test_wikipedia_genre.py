from datetime import datetime, timedelta, timezone
import unittest

from engine.wikipedia_genre import infobox_genres, refresh, artist_evidence
from engine.runtime_bundle import validate_wikidata_cache
from engine.merge_evidence_cache import merge
from engine.editorial import DEFAULT_POLICY
from engine.enrichment import enrich_state
from engine.export import build_export
from preview.build_preview import public_metadata
from tests import test_enrichment


class WikipediaGenreTests(unittest.TestCase):
    identifier = "11111111-1111-4111-8111-111111111111"
    entity = "https://www.wikidata.org/entity/Q123"
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)

    def setUp(self):
        self.cache = {"schema_version": 1, "artists": {self.identifier: {"status": "matched", "entity": self.entity,
                        "labels": [], "checked_at": self.now.isoformat()}}}
        self.rows = [{"artist_ids": [self.identifier], "candidate_dates": ["2027-01-01"]}]

    def test_infobox_exact_links_nested_templates_and_no_prose(self):
        text = "{{Infobox musical artist\n| name = X\n| genre = {{flatlist|\n* [[Folk rock]]\n* [[folk metal]]<ref>[[pop]]</ref>\n}}\n| website = x\n}}\n[[jazz]]"
        self.assertEqual(infobox_genres(text), ["folk metal", "Folk rock"])
        self.assertEqual(infobox_genres("{{Infobox album|genre=[[jazz]]}}"), [])
        self.assertEqual(infobox_genres("{{Infobox musical artist|genre=[[jazz]]|genre=[[pop]]}}"), [])
        self.assertEqual(infobox_genres("{{Infobox musical artist|genre=[[jazz]]"), [])
        self.assertEqual(infobox_genres("{{Infobox musical artist|genre=<!-- [[jazz]] -->[[folk]]}}"), ["folk"])
        self.assertEqual(infobox_genres("{{Infobox musical artist|genre={{citation|[[jazz]]}}}}"), [])

    def test_persistent_identity_bound_genre_and_retry(self):
        calls = []
        def fetch(url):
            calls.append(url)
            if "wikidata.org" in url:
                return {"entities": {"Q123": {"sitelinks": {"enwiki": {"title": "Example"}}}}}
            return {"query": {"pages": [{"title": "Example", "revisions": [{"revid": 1234,
                    "slots": {"main": {"content": "{{Infobox musical artist|genre={{hlist|[[Folk rock]]|[[folk metal]]}}}}"}}}]}]}}
        updated, report = refresh(self.rows, self.cache, now=self.now, fetch=fetch, pause=lambda _: None)
        self.assertEqual(report["requests"], 2)
        self.assertEqual(report["resolved"], 1)
        self.assertEqual({x["label"] for x in artist_evidence([self.identifier], updated)}, {"Folk rock", "folk metal"})
        self.assertEqual(artist_evidence([self.identifier], updated)[0]["license"], "CC BY-SA 4.0")
        self.assertEqual(refresh(self.rows, updated, now=self.now + timedelta(days=1), fetch=fetch)[1]["requests"], 0)
        updated["artists"][self.identifier]["entity"] = "https://www.wikidata.org/entity/Q456"
        self.assertEqual(artist_evidence([self.identifier], updated), [])
        validate_wikidata_cache(updated)

    def test_failure_retains_old_evidence_and_cache_merge(self):
        old = {**self.cache, "wikipedia": {self.identifier: {"entity": self.entity, "checked_at": self.now.isoformat(),
               "license": "CC BY-SA 4.0", "status": "resolved", "labels": ["folk"],
               "source_url": "https://en.wikipedia.org/w/index.php?title=Example&oldid=123"}}}
        def fail(_): raise OSError("offline")
        updated, report = refresh(self.rows, old, now=self.now + timedelta(days=91), fetch=fail, pause=lambda _: None)
        self.assertEqual(report["errors"], 1)
        self.assertEqual(artist_evidence([self.identifier], updated)[0]["label"], "folk")
        self.assertEqual(refresh(self.rows, updated, now=self.now + timedelta(days=91, minutes=30), fetch=fail)[1]["requests"], 0)
        result = merge(self.cache, old, "wikidata")
        self.assertEqual(result["wikipedia"][self.identifier]["status"], "resolved")

    def test_future_releases_inherit_provisional_research_without_publication(self):
        cache = {**self.cache, "wikipedia": {self.identifier: {"entity": self.entity, "checked_at": self.now.isoformat(),
                 "license": "CC BY-SA 4.0", "status": "resolved", "labels": ["folk"],
                 "source_url": "https://en.wikipedia.org/w/index.php?title=Example&oldid=123"}}}
        state = test_enrichment.EnrichmentTests().state()
        record = next(iter(state["records"].values()))
        record["identity"]["artist_ids"] = [self.identifier]
        enriched = enrich_state(state, [], policy=DEFAULT_POLICY, wikidata_cache=cache)
        row = build_export(enriched, generated_at=self.now.isoformat())["releases"][0]
        self.assertIn({"label": "folk", "scope": "artist", "status": "provisional", "source_url": cache["wikipedia"][self.identifier]["source_url"]}, row["genre_classifications"])
        self.assertEqual(row["genres"], [])
        self.assertEqual(public_metadata(row, wikidata_cache=cache)["genres"], [])

    def test_conflicting_crosswalk_is_quarantined_without_network(self):
        other = "22222222-2222-4222-8222-222222222222"
        self.cache["artists"][other] = dict(self.cache["artists"][self.identifier])
        result, report = refresh(self.rows, self.cache, now=self.now, fetch=lambda _: self.fail("must not fetch"))
        self.assertEqual(report["requests"], 0)
        self.assertEqual(result["wikipedia"][self.identifier]["status"], "ambiguous")
        self.assertEqual(artist_evidence([self.identifier], result), [])
