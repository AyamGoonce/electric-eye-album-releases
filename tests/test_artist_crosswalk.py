import unittest

from engine.artist_crosswalk import ArticleText, corroborate, refresh


class ArtistCrosswalkTests(unittest.TestCase):
    def setUp(self):
        self.row = {"name": "Clutch", "slug": "clutch", "ambiguity": "distinctive", "has_direct_articles": True,
                    "members": ["Neil Fallon", "Tim Sult"], "article_ids": ["123"],
                    "article_urls": ["https://www.electriceyerock.com/example"]}
        self.release = {"artist": "Clutch", "artist_ids": ["id"]}
        self.provider = {"id": "id", "name": "Clutch", "relations": [
            {"type": "member of band", "direction": "backward", "artist": {"name": n}}
            for n in ("Neil Fallon", "Tim Sult", "Dan Maines")]}

    def test_indexed_members_establish_crosswalk_without_name_only(self):
        self.assertEqual(corroborate(self.row, self.release, self.provider)["source"], "indexed_members")
        self.row["members"] = []
        self.assertIsNone(corroborate(self.row, self.release, self.provider))

    def test_direct_article_can_corroborate_member(self):
        self.row.update(name="Doro", slug="doro", members=[])
        self.row["all_articles_direct"] = True
        self.release["artist"] = "Doro"; self.provider["name"] = "Doro"
        self.provider["relations"][0]["artist"]["name"] = "Doro Pesch"
        article = {"id": "123", "url": self.row["article_urls"][0], "text": "Metal singer Doro Pesch performed."}
        self.assertEqual(corroborate(self.row, self.release, self.provider, [article])["source"], article["url"])
        article["id"] = "999"
        self.assertIsNone(corroborate(self.row, self.release, self.provider, [article]))

    def test_conflicts_and_ambiguous_names_fail_closed(self):
        self.row["ambiguity"] = "ambiguous"
        self.assertIsNone(corroborate(self.row, self.release, self.provider))
        self.row["ambiguity"] = "distinctive"; self.row["musicbrainz_id"] = "other"
        self.assertIsNone(corroborate(self.row, self.release, self.provider))
        self.row["musicbrainz_id"] = None; self.provider["name"] = "Different"
        self.assertIsNone(corroborate(self.row, self.release, self.provider))

    def test_article_parser_excludes_navigation_and_scripts(self):
        parser = ArticleText()
        parser.feed('<nav>Wrong Person</nav><div class="post-body entry-content">Doro <b>Pesch</b><br/><script>Bad Name</script> performed.</div><footer>Other Person</footer>')
        text = " ".join(parser.parts)
        self.assertIn("Doro", text); self.assertIn("Pesch", text)
        self.assertNotIn("Wrong Person", text); self.assertNotIn("Bad Name", text); self.assertNotIn("Other Person", text)

    def test_provider_outage_defers_unattempted_artists(self):
        from urllib.error import HTTPError
        row2 = dict(self.row, name="Another Artist", slug="another-artist")
        release = dict(self.release, id="one", artist_ids=["0cdb0359-5698-487d-9aae-a25fb4dcdc4d"], candidate_dates=["2027-01-22"])
        other = dict(release, id="two", artist="Another Artist", artist_ids=["12345678-9abc-def0-1234-56789abcdef0"])
        def unavailable(url):
            raise HTTPError(url, 503, "unavailable", {}, None)
        cache, report = refresh([release, other], {"schema_version": 1, "artists": [self.row, row2]}, fetch=unavailable, pause=lambda _: None)
        self.assertEqual(report["processed"], 1)
        self.assertEqual(report["requests"], 1)
        self.assertEqual(len(cache["identity_attempts"]), 1)

    def test_cached_identity_reused_for_later_releases_without_requests(self):
        identifier = "0cdb0359-5698-487d-9aae-a25fb4dcdc4d"
        self.release.update(id="one", artist_ids=[identifier], candidate_dates=["2027-01-22"])
        self.provider["id"] = identifier
        cache = {"schema_version": 1, "artists": [self.row]}
        updated, report = refresh([self.release, dict(self.release, id="two")], cache,
                                  fetch=lambda url: self.provider, pause=lambda seconds: None)
        self.assertEqual(report["requests"], 1)
        self.assertEqual(report["resolved"], ["Clutch"])
        _, later = refresh([dict(self.release, id="three")], updated,
                           fetch=lambda url: self.fail("cached artist made a request"), pause=lambda seconds: None)
        self.assertEqual(later["requests"], 0)
