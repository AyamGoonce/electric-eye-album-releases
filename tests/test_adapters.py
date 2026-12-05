import unittest
from datetime import date

from engine.adapters import build_adapters


class AdapterTests(unittest.TestCase):
    def source(self,name,adapter,endpoint="https://example.org/releases"):
        return {"name":name,"adapter":adapter,"genre":"rock","status":"adapter_tested",
                "audit":{"endpoint":endpoint}}

    def test_rss_normalizes_and_deduplicates_across_feeds(self):
        source=self.source("Label","rss")
        source["feeds"]=[{"group":"a","url":"https://example.org/a"},
                         {"group":"b","url":"https://example.org/b"}]
        payload='<rss><channel><item><title>Artist announces album ‘Album’ out January 15, 2027</title><link>https://example.org/story</link></item></channel></rss>'
        adapter=build_adapters(read=lambda _:payload,pause=lambda _:None,
                               observed_at="2026-12-04T00:00:00+00:00")["rss"]
        result=adapter(source)
        self.assertEqual(result["status"],"complete")
        self.assertEqual(len(result["rows"]),1)
        row=result["rows"][0]
        self.assertEqual((row["provider"],row["date_precision"],row["evidence_type"]),
                         ("Label","day","publisher_announcement"))
        self.assertEqual(row["verification"],"candidate")

    def test_rss_partial_feed_failure(self):
        source=self.source("Label","rss")
        source["feeds"]=[{"group":"a","url":"https://example.org/a"},
                         {"group":"b","url":"https://example.org/b"}]
        payload='<rss><channel><item><title>News</title><link>https://example.org/story</link></item></channel></rss>'
        def read(url):
            if url.endswith("/a"):
                raise TimeoutError("test")
            return payload
        result=build_adapters(read=read,pause=lambda _:None)["rss"](source)
        self.assertEqual(result["status"],"partial")

    def test_rss_retains_and_deduplicates_only_album_research(self):
        source=self.source("Label","rss")
        source["feeds"]=[{"group":"a","url":"https://example.org/a"},
                         {"group":"b","url":"https://example.org/b"}]
        payload='<rss><channel><item><title>New album forthcoming from Artist</title><link>https://example.org/research</link><pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate></item><item><title>General label news</title><link>https://example.org/noise</link></item></channel></rss>'
        result=build_adapters(read=lambda _:payload,pause=lambda _:None)["rss"](source)
        self.assertEqual(result["rows"],[])
        self.assertEqual(len(result["research"]),1)
        self.assertEqual(result["research"][0]["source_url"],"https://example.org/research")
        self.assertEqual(result["research"][0]["reason"],"album_identity_or_date_incomplete")

    def test_jsonld_adapter_translates_status(self):
        source=self.source("Label","jsonld")
        payload='<script type="application/ld+json">{"@type":"MusicAlbum","name":"Album","byArtist":{"name":"Artist"},"datePublished":"2027-01-15"}</script>'
        result=build_adapters(read=lambda _:payload,pause=lambda _:None)["jsonld"](source)
        self.assertEqual(result["status"],"complete")
        self.assertEqual(result["rows"][0]["release_type"],"album")

    def test_page_calendar_rows_receive_distinct_date_independent_ids(self):
        source=self.source("Calendar","musicrow")
        source["calendar_year"]=2027
        payload='<h3>Album/EP Releases:</h3><p>January 15<br>A/One/Label<br>B/Two/Label</p>'
        adapter=build_adapters(read=lambda _:payload,pause=lambda _:None)["musicrow"]
        first=adapter(source)["rows"]
        source["calendar_year"]=2028
        later=adapter(source)["rows"]
        self.assertEqual(len({row["source_id"] for row in first}),2)
        self.assertEqual(first[0]["source_id"],later[0]["source_id"])

    def test_listenbrainz_adapter_uses_one_bounded_future_window(self):
        source=self.source("ListenBrainz","listenbrainz",
                           "https://api.listenbrainz.org/1/explore/fresh-releases/")
        urls=[]
        payload='{"payload":{"releases":[{"artist_credit_name":"Artist","artist_mbids":[],"release_date":"2027-01-15","release_group_mbid":"11111111-1111-4111-8111-111111111111","release_group_primary_type":"Album","release_group_secondary_type":null,"release_name":"Example"}]}}'
        def read(url):
            urls.append(url)
            return payload
        result=build_adapters(read=read,pause=lambda _:None,today=date(2027,1,1),
                              observed_at="2027-01-01T00:00:00+00:00")["listenbrainz"](source)
        self.assertEqual(len(urls),1)
        self.assertIn("release_date=2027-01-01",urls[0])
        self.assertIn("days=30",urls[0])
        self.assertEqual(result["rows"][0]["provider"],"ListenBrainz")
        self.assertEqual(result["rows"][0]["evidence_type"],"open_metadata")

    def test_wikidata_failed_window_uses_slices(self):
        calls=[]
        def discover(start,end,**kwargs):
            calls.append((start,end))
            if len(calls)==1:
                return {"status":"failed","rows":[],"error":"timeout"}
            return {"status":"complete","rows":[{"source_id":"Q1","artist":"Artist","title":"Album","date":"2027-01-05","release_type":"album","source_url":"https://www.wikidata.org/wiki/Q1"}]}
        source=self.source("Wikidata","wikidata","https://query.wikidata.org/sparql")
        result=build_adapters(read=lambda _:None,pause=lambda _:None,
                              today=date(2027,1,1),wikidata_discover=discover)["wikidata"](source)
        self.assertEqual(len(calls),7)
        self.assertEqual(result["status"],"complete")
        self.assertEqual(len(result["rows"]),1)

    def test_wikidata_failed_slice_uses_bounded_subdivision(self):
        calls=[]
        def row(identifier,day):
            return {"source_id":identifier,"artist":"Artist","title":"Album "+identifier,
                    "date":day,"release_type":"album",
                    "source_url":"https://www.wikidata.org/wiki/"+identifier}
        def discover(start,end,**kwargs):
            calls.append((start,end))
            if (start,end)==("2027-01-01","2027-01-07"):
                return {"status":"failed","rows":[],"error":"TimeoutError: timed out"}
            return {"status":"complete","rows":[row("Q"+str(len(calls)),start)]}
        source=self.source("Wikidata","wikidata","https://query.wikidata.org/sparql")
        result=build_adapters(read=lambda _:None,pause=lambda _:None,
                              today=date(2027,1,1),wikidata_discover=discover)["wikidata"](source)
        self.assertEqual(calls,[
            ("2027-01-01","2027-01-07"),
            ("2027-01-01","2027-01-03"),
            ("2027-01-04","2027-01-07"),
            ("2027-01-08","2027-01-14"),
            ("2027-01-15","2027-01-21"),
            ("2027-01-22","2027-01-28"),
            ("2027-01-29","2027-01-31"),
        ])
        self.assertEqual(result["status"],"complete")
        self.assertEqual(result["errors"],[])
        self.assertNotIn("error",result)

    def test_wikidata_unrecovered_subdivision_remains_partial(self):
        calls=[]
        good={"source_id":"Q1","artist":"Artist","title":"Album","date":"2027-01-15",
              "release_type":"album","source_url":"https://www.wikidata.org/wiki/Q1"}
        def discover(start,end,**kwargs):
            calls.append((start,end))
            if len(calls)==1 or start=="2027-01-01":
                return {"status":"failed","rows":[],"error":"TimeoutError: timed out"}
            return {"status":"complete","rows":[good]}
        source=self.source("Wikidata","wikidata","https://query.wikidata.org/sparql")
        result=build_adapters(read=lambda _:None,pause=lambda _:None,
                              today=date(2027,1,1),wikidata_discover=discover)["wikidata"](source)
        self.assertLessEqual(len(calls),10)
        self.assertEqual(result["status"],"partial")
        self.assertTrue(result["errors"])
        self.assertIn("TimeoutError",result["error"])

