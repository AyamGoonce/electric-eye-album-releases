import json
import unittest
from engine.genres import classify
from engine.structured import parse_albums

class GenreTests(unittest.TestCase):
    def evidence(self,label,**kw):
        item={"label":label,"source_url":"https://example.org","scope":"album","audited":True}
        item.update(kw)
        return item
    def test_multi_genre(self):
        self.assertEqual(classify([self.evidence("Jazz-funk")])["genres"],["funk","jazz"])
        self.assertEqual(classify([self.evidence("Blues Rock")])["genres"],["blues","rock"])
    def test_reviewed_exact_unmapped_styles(self):
        for style, family in (("traditional heavy metal", "metal"), ("progressive jazz", "jazz"), ("alternative folk", "folk"), ("rapping", "hip_hop"), ("chiptune", "electronic"), ("alternative electronic", "electronic")):
            self.assertIn(family, classify([self.evidence(style)])["genres"])
        self.assertEqual(classify([self.evidence("heavy metal inspired artwork")])["genres"], [])

    def test_no_substring(self):
        self.assertEqual(classify([self.evidence("metallic pop sculpture")])["genres"],[])
    def test_expanded_exact_taxonomy_keeps_multiple_supported_families(self):
        self.assertEqual(classify([self.evidence("indie rock")])["genres"], ["indie", "rock"])
        self.assertEqual(classify([self.evidence("alternative country")])["genres"], ["alternative", "americana", "country", "roots"])
        self.assertEqual(classify([self.evidence("dubstep")])["genres"], ["electronic"])
        self.assertEqual(classify([self.evidence("hip hop")])["genres"], ["hip_hop"])
    def test_source_hint_only(self):
        r=classify([self.evidence("jazz",scope="source")])
        self.assertEqual(r["status"],"research")
        self.assertEqual(r["hints"],["jazz"])
    def test_all_families(self):
        for genre in ("rock","metal","punk","pop","jazz","blues","folk","country","soul","funk","roots"):
            self.assertIn(genre,classify([self.evidence(genre)])["genres"])
    def test_exact_structured_metadata_music_aliases(self):
        expected = {
            "rock music": "rock", "heavy metal music": "metal",
            "punk music": "punk", "pop music": "pop", "jazz music": "jazz",
            "blues music": "blues", "folk music": "folk",
            "soul music": "soul", "funk music": "funk",
        }
        for label, genre in expected.items():
            self.assertEqual(classify([self.evidence(label)])["genres"], [genre])

class StructuredTests(unittest.TestCase):
    def parse(self,node):
        return parse_albums('<script type="application/ld+json">'+json.dumps(node)+'</script>',"https://example.org/releases")
    def test_album(self):
        r=self.parse({"@graph":[{"@type":"MusicAlbum","name":"Example","byArtist":{"name":"Artist"},"datePublished":"2027-01-15","genre":"Jazz"}]})
        self.assertEqual(r["rows"][0]["date"],"2027-01-15")
        self.assertEqual(r["rows"][0]["verification"],"candidate")
        self.assertEqual(r["rows"][0]["genre_evidence"][0]["scope"], "album")
    def test_product_not_album(self):
        self.assertEqual(self.parse({"@type":"Product","name":"Example"})["rows"],[])
    def test_partial_date(self):
        r=self.parse({"@type":"MusicAlbum","name":"Example","byArtist":"Artist","datePublished":"2027-01"})
        self.assertIsNone(r["rows"][0]["date"])
    def test_malformed(self):
        self.assertEqual(parse_albums('<script type="application/ld+json">{bad}</script>',"https://example.org")["status"],"partial")
