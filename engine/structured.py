"""Extract explicitly typed Schema.org album metadata from supplied JSON-LD.

No network access. Caller must qualify the source and verify date semantics.
"""
import json
from html.parser import HTMLParser
from datetime import date
from urllib.parse import urljoin, urlsplit

class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active=False
        self.chunks=[]
        self.documents=[]
    def handle_starttag(self,tag,attrs):
        if tag=="script" and dict(attrs).get("type","").lower()=="application/ld+json":
            self.active=True
            self.chunks=[]
    def handle_data(self,data):
        if self.active:
            self.chunks.append(data)
    def handle_endtag(self,tag):
        if tag=="script" and self.active:
            self.documents.append("".join(self.chunks))
            self.active=False

def nodes(value):
    if isinstance(value,list):
        for item in value:
            yield from nodes(item)
    elif isinstance(value,dict):
        yield value
        if "@graph" in value:
            yield from nodes(value["@graph"])

def parse_albums(html, source_url):
    parser=_Scripts()
    parser.feed(html)
    rows=[]
    errors=[]
    for document in parser.documents:
        try:
            root=json.loads(document)
        except (ValueError,TypeError):
            errors.append("invalid_json_ld")
            continue
        for node in nodes(root):
            types=node.get("@type",[])
            if isinstance(types,str):
                types=[types]
            if not isinstance(types,list) or not any(t in types for t in ("MusicAlbum","https://schema.org/MusicAlbum","http://schema.org/MusicAlbum")):
                continue
            title=node.get("name")
            artist=node.get("byArtist")
            artists=artist if isinstance(artist,list) else [artist]
            names=[a.get("name") if isinstance(a,dict) else a for a in artists]
            if not isinstance(title,str) or not title.strip() or not names or not all(isinstance(n,str) and n.strip() for n in names):
                errors.append("missing_album_identity")
                continue
            raw=node.get("datePublished")
            release_date=None
            if isinstance(raw,str):
                try:
                    if len(raw)==10 and date.fromisoformat(raw).isoformat()==raw:
                        release_date=raw
                except ValueError:
                    pass
            url=node.get("url") or source_url
            if not isinstance(url,str):
                url=source_url
            url=urljoin(source_url,url)
            if urlsplit(url).scheme not in {"http","https"}:
                url=source_url
            genres=node.get("genre",[])
            if isinstance(genres,str):
                genres=[genres]
            if not isinstance(genres,list):
                genres=[]
            rows.append({"artist":" & ".join(n.strip() for n in names),"title":title.strip(),
                         "date":release_date,"date_semantics":"unverified_datePublished",
                         "source_url":source_url,"album_url":url,
                         "genre_hints":[g for g in genres if isinstance(g,str)],
                         "genre_evidence":[{"label":g, "scope":"album",
                                            "audited":True, "source_url":url}
                                           for g in genres
                                           if isinstance(g,str) and g.strip()],
                         "verification":"candidate"})
    return {"rows":rows,"errors":errors,"status":"partial" if errors else "parsed"}
