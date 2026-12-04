"""Parse public RSS/Atom announcements supplied by a qualified source.

Feed timestamps are publication dates of announcements, never album release dates.
No network access or article-body retention.
"""
from xml.etree import ElementTree as ET
from urllib.parse import urljoin,urlsplit

def parse_feed(payload, source_url, *, ignored_entry_urls=()):
    if len(payload)>5_000_000:
        raise ValueError("Feed size limit exceeded")
    if "<!DOCTYPE" in payload.upper() or "<!ENTITY" in payload.upper():
        raise ValueError("DTD/entity declarations not accepted")
    root=ET.fromstring(payload)
    def tag(el):
        return el.tag.rsplit("}",1)[-1]
    if tag(root) not in {"rss","feed","RDF"}:
        raise ValueError("Not a recognized feed")
    records=[]
    errors=[]
    ignored=[]
    seen=set()
    ignored_entry_urls=set(ignored_entry_urls)
    for entry in root.iter():
        if tag(entry) not in {"item","entry"}:
            continue
        fields={}
        links=[]
        for child in entry:
            key=tag(child)
            if key=="link":
                if child.get("rel","alternate")=="alternate":
                    links.append(child.get("href") or child.text or "")
            else:
                fields[key]=(child.text or "").strip()
        title=fields.get("title","")
        url=urljoin(source_url,links[0].strip()) if links and links[0].strip() else ""
        # RSS GUID is a permalink by default, unless explicitly marked otherwise.
        if not url:
            for child in entry:
                if tag(child)=="guid" and child.get("isPermaLink","true").lower()=="true":
                    candidate=(child.text or "").strip()
                    if urlsplit(candidate).scheme in {"http","https"} and urlsplit(candidate).netloc:
                        url=candidate
                        break
        if url in ignored_entry_urls:
            ignored.append(url)
            continue
        if not title or not url or urlsplit(url).scheme not in {"http","https"}:
            errors.append("missing_announcement_identity")
            continue
        identity=fields.get("guid") or fields.get("id") or url
        if identity in seen:
            continue
        seen.add(identity)
        records.append({"announcement_id":identity,"headline":title,"source_url":url,
                        "announcement_date":fields.get("pubDate") or fields.get("published") or None,
                        "release_date":None,"verification":"research"})
    return {"status":"partial" if errors else "parsed","rows":records,
            "errors":errors,"ignored":ignored}
