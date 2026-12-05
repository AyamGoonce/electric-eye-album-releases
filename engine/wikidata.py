"""Bounded read-only Wikidata discovery; results are candidates, not verified dates."""
import json
import re
from datetime import date
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ENDPOINT = "https://query.wikidata.org/sparql"

def query(start, end, limit=500):
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    if start > end or not 1 <= limit <= 500:
        raise ValueError("Invalid query bounds")
    return f'''SELECT DISTINCT ?album ?albumLabel ?artist ?artistLabel ?date ?precision ?recordLabel ?recordLabelLabel ?recordLabelWebsite ?albumWebsite ?genre ?genreLabel ?image WHERE {{
      ?album wdt:P577 ?day.
      FILTER(?day >= "{start}T00:00:00Z"^^xsd:dateTime && ?day <= "{end}T23:59:59Z"^^xsd:dateTime)
      hint:Prior hint:rangeSafe true.
      ?album wdt:P31 wd:Q482994; p:P577 ?statement; wdt:P175 ?artist.
      ?statement psv:P577 ?value; wikibase:rank ?rank.
      FILTER(?rank != wikibase:DeprecatedRank)
      ?value wikibase:timeValue ?date; wikibase:timePrecision ?precision.
      FILTER(?precision = 11 && ?date >= "{start}T00:00:00Z"^^xsd:dateTime && ?date <= "{end}T23:59:59Z"^^xsd:dateTime)
      OPTIONAL {{ ?album wdt:P264 ?recordLabel. }}
      OPTIONAL {{ ?recordLabel wdt:P856 ?recordLabelWebsite. }}
      OPTIONAL {{ ?album wdt:P856 ?albumWebsite. }}
      OPTIONAL {{ ?album wdt:P136 ?genre. }}
      OPTIONAL {{ ?album wdt:P18 ?image. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }} LIMIT {limit}'''

def parse(payload):
    rows = {}
    bindings = payload["results"]["bindings"]
    for b in bindings:
        def value(key):
            return b[key]["value"]
        album, artist = value("album").rsplit("/",1)[-1], value("artist").rsplit("/",1)[-1]
        if not all(re.fullmatch(r"Q[1-9][0-9]*", v) for v in (album, artist)):
            raise ValueError("Invalid entity identifier")
        if value("precision") != "11":
            continue
        day = date.fromisoformat(value("date")[:10]).isoformat()
        title, name = value("albumLabel"), value("artistLabel")
        if title == album or name == artist or not title.strip() or not name.strip():
            continue
        row = rows.setdefault(album, {"source":"Wikidata","source_id":album,"title":title,
                    "source_url":"https://www.wikidata.org/wiki/"+album,"release_type":"album",
                    "verification":"candidate","artist_ids":[],"artists":[],"candidate_dates":[],
                    "label_assignments": [], "artwork": [], "genre_evidence": []})
        if artist not in row["artist_ids"]:
            row["artist_ids"].append(artist)
            row["artists"].append(name)
        if day not in row["candidate_dates"]:
            row["candidate_dates"].append(day)
        label_uri = b.get("recordLabel", {}).get("value")
        label_name = b.get("recordLabelLabel", {}).get("value")
        if label_uri and label_name:
            label_id = label_uri.rsplit("/", 1)[-1]
            if re.fullmatch(r"Q[1-9][0-9]*", label_id) and label_name != label_id:
                label_website = b.get("recordLabelWebsite", {}).get("value")
                album_website = b.get("albumWebsite", {}).get("value")
                assignment = {"name": label_name, "territory": "unknown",
                              "catalogue_number": None, "imprint": None,
                              "official_label_url": label_website if _public_url(label_website) else None,
                              "catalogue_url": album_website if _public_url(album_website) else None,
                              "entity_type": "record_label",
                              "verification_status": "verified_metadata"}
                if assignment not in row["label_assignments"]:
                    row["label_assignments"].append(assignment)
        image = b.get("image", {}).get("value")
        if image and _public_image_url(image):
            artwork = {"url": image, "usage_rights": "link_only"}
            if artwork not in row["artwork"]:
                row["artwork"].append(artwork)
        genre_uri = b.get("genre", {}).get("value")
        genre_name = b.get("genreLabel", {}).get("value")
        if genre_uri and genre_name:
            genre_id = genre_uri.rsplit("/", 1)[-1]
            if re.fullmatch(r"Q[1-9][0-9]*", genre_id) and genre_name != genre_id:
                evidence = {"label": genre_name, "scope": "album", "audited": True,
                            "source_url": "https://www.wikidata.org/wiki/" + album}
                if evidence not in row["genre_evidence"]:
                    row["genre_evidence"].append(evidence)
    for row in rows.values():
        row["artist"] = " & ".join(row["artists"])
        row["date"] = row["candidate_dates"][0] if len(row["candidate_dates"]) == 1 else None
    return list(rows.values())


def _public_image_url(value):
    return (isinstance(value, str) and value.startswith("https://") and
            ("upload.wikimedia.org/" in value or "commons.wikimedia.org/" in value))


def _public_url(value):
    return isinstance(value, str) and value.startswith(("http://", "https://"))

def discover(start,end,*,user_agent,limit=500,fetch=None):
    if not user_agent.strip():
        raise ValueError("Identifiable user agent required")
    q = query(start,end,limit)
    def network(url):
        with urlopen(Request(url,headers={"User-Agent":user_agent,"Accept":"application/sparql-results+json"}),timeout=30) as response:
            return json.load(response)
    try:
        payload = (fetch or network)(ENDPOINT+"?"+urlencode({"query":q,"format":"json"}))
        rows = parse(payload)
        return {"status":"partial" if len(payload["results"]["bindings"])>=limit else "complete","rows":rows}
    except Exception as exc:
        return {"status":"failed","rows":[],"error":type(exc).__name__+": "+str(exc)}
