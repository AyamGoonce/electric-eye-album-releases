"""Conservative headline triage, not release verification."""
import re
import unicodedata

ALBUM = re.compile(r"\b(?:album|full[- ]length|long[- ]player|lp|box set|reissue)\b", re.I)
FUTURE = re.compile(r"\b(?:announces?|announced|forthcoming|upcoming|to release|due out|out on|set for|pre[- ]?order|unveils?)\b", re.I)
OTHER = re.compile(r"\b(?:single|music video|tour|festival|concert|gig|remix)\b", re.I)
PATTERN = re.compile(r"^(?P<artist>.+?)\s+(?:announces?|unveils?|reveals?)\s+(?:(?:their|his|her|a|the|new|forthcoming|upcoming|debut|studio)\s+)*(?:album|full[- ]length|lp)\s*[:–—]?\s*(?P<quote>[\"“‘'])(?P<title>.+?)[\"”’'](?=\s|$|[.,;:])",re.I)

def triage(headline):
    text = unicodedata.normalize("NFKC", headline).strip()
    if not ALBUM.search(text):
        return {"status":"other" if OTHER.search(text) else "unclear"}
    if not FUTURE.search(text):
        return {"status":"review"}
    m=PATTERN.search(text)
    if not m:
        return {"status":"album_research"}
    artist=m.group("artist").strip()
    title=m.group("title").strip()
    if not artist or not title:
        return {"status":"album_research"}
    return {"status":"album_candidate","artist":artist,"title":title,"date":None,"verification":"candidate"}

def summarize_announcements(rows):
    counts={}
    seen=set()
    candidates=[]
    for row in rows:
        key=row.get("source_url")
        if not key or key in seen:
            continue
        seen.add(key)
        result=triage(row["headline"])
        status=result["status"]
        counts[status]=counts.get(status,0)+1
        if status=="album_candidate":
            candidates.append({**result,"source_url":key})
    return {"unique_announcements":len(seen),"counts":counts,"candidates":candidates}
