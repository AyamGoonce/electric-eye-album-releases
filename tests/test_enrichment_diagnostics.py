import unittest
from engine.enrichment_diagnostics import report


class EnrichmentDiagnosticsTests(unittest.TestCase):
    def test_outcomes_and_index_use_distinct_artists(self):
        rows = [dict(id="a", artist="Example Band", genres=[], artist_url=None, album_url=None, artwork_url=None),
                dict(id="b", artist="Example Band", genres=["rock"], artist_url="https://archive.electriceyerock.com/artist/example/", album_url=None, artwork_url=None),
                dict(id="c", artist="Other Artist", genres=[], artist_url=None, album_url=None, artwork_url=None)]
        eye = {"artists": [dict(name="Example Band", slug="example", has_direct_articles=True)]}
        apple = {"direct_attempts": {"a": {"status": "absent"}}, "failures": {"c": {}}}
        data = report(rows, eye, apple, {})
        self.assertEqual(data["index_present_artists"], 1)
        self.assertEqual(data["index_linked_artists"], 1)
        self.assertEqual(data["apple_album_outcomes"], {"not_attempted": 2, "no_search_results": 1})
        self.assertEqual(data["coverage"]["genres"], 1)

    def test_artist_outcomes_are_distinct_and_separate_absence_from_failures(self):
        rows=[dict(id=str(n),artist='Artist '+str(n),genres=[],artist_url=None,album_url=None,artwork_url=None) for n in range(5)]
        rows[0]['artist_url']='https://music.apple.com/fr/artist/id1'
        export={'releases':[{'id':str(n),'artist_ids':['id'+str(n)]} for n in range(5)]}
        apple={'artist_attempts':{'id1':{'status':'not_found'},'id2':{'status':'ambiguous'},'id3':{'status':'error'}},'wikidata_discography_attempts':{'id4':{'status':'no_two_albums'}}}
        out=report(rows,{'artists':[]},apple,{},export=export)
        self.assertEqual(out['artist_identity_total'],5)
        self.assertEqual(out['artist_identity_outcomes'],{'linked':1,'no_exact_search_result':1,'ambiguous':1,'temporarily_unavailable':1,'insufficient_discography':1})
