"""Conservative headline triage, not release verification."""
import re
import unicodedata
from datetime import date


ALBUM = re.compile(r"\b(?:album|full[- ]length|long[- ]player|lp|box set|reissue)\b", re.I)
FUTURE = re.compile(r"\b(?:announces?|announced|forthcoming|upcoming|to release|due out|out on|set for|pre[- ]?order|unveils?)\b", re.I)
OTHER = re.compile(r"\b(?:single|music video|tour|festival|concert|gig|remix)\b", re.I)
PATTERN = re.compile(r"^(?P<artist>.+?)\s+(?:announces?|unveils?|reveals?)\s+(?:(?:their|his|her|a|the|new|forthcoming|upcoming|debut|studio)\s+)*(?:album|full[- ]length|lp)\s*[:–—]?\s*(?P<quote>[\"“‘'])(?P<title>.+?)[\"”’'](?=\s|$|[.,;:])",re.I)
TO_RELEASE_PATTERN = re.compile(
    r"^(?P<artist>[^:]+?)(?::.*?)?\s+to release\s+"
    r"(?P<quote>[\"“‘'])(?P<title>.+?)[\"”’']\s+"
    r"(?:album|full[- ]length|lp)\s*,?\s*(?P<tail>.*)$", re.I)

def triage(headline):
    text = unicodedata.normalize("NFKC", headline).strip()
    if not ALBUM.search(text):
        return {"status":"other" if OTHER.search(text) else "unclear"}
    if not FUTURE.search(text):
        return {"status":"review"}
    direct=TO_RELEASE_PATTERN.search(text)
    if direct:
        artist=direct.group("artist").strip()
        title=direct.group("title").strip()
        if artist and title:
            return {"status":"album_candidate","artist":artist,"title":title,
                    "date":explicit_date_text(direct.group("tail")),
                    "verification":"candidate"}
    m=PATTERN.search(text)
    if not m:
        return {"status":"album_research"}
    artist=m.group("artist").strip()
    title=m.group("title").strip()
    if not artist or not title:
        return {"status":"album_research"}
    return {"status":"album_candidate","artist":artist,"title":title,"date":explicit_release_date(text[m.end():]),"verification":"candidate"}

def summarize_announcements(rows):
    counts={}
    seen=set()
    candidates=[]
    research=[]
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
        elif status=="album_research":
            item={"headline":row["headline"],"source_url":key,
                  "reason":"album_identity_or_date_incomplete"}
            if row.get("announcement_date"):
                item["announcement_date"]=row["announcement_date"]
            research.append(item)
    return {"unique_announcements":len(seen),"counts":counts,
            "candidates":candidates,"research":research}

# Require explicit release wording and an explicit four-digit year.
MONTHS = {name.casefold(): i for i, name in enumerate(
    ("January","February","March","April","May","June","July","August","September","October","November","December"),1)}
MONTHS.update({k[:3]:v for k,v in list(MONTHS.items())})
DATE_MARKER = re.compile(r"\b(?:due(?:\s+out)?|out|released|arrives|available|release\s+date\s*:)\s*(?:on\s+)?",re.I)
DATE_FORMAT = re.compile(r"(?:(\d{4}-\d{2}-\d{2})|(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?\s+(\d{4})|([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4}))\b",re.I)

def _parsed_date(match):
    if match[1]:
        return date.fromisoformat(match[1])
    if match[2]:
        return date(int(match[4]),MONTHS[match[3].casefold()],int(match[2]))
    return date(int(match[7]),MONTHS[match[5].casefold()],int(match[6]))

def explicit_date_text(text):
    """Parse one explicit full date from an already release-scoped suffix."""
    dates=set()
    for match in DATE_FORMAT.finditer(text):
        try:
            dates.add(_parsed_date(match).isoformat())
        except (ValueError,KeyError):
            continue
    return next(iter(dates)) if len(dates)==1 else None

def explicit_release_date(text):
    dates=set()
    for marker in DATE_MARKER.finditer(text):
        m=DATE_FORMAT.match(text,marker.end())
        if not m:
            continue
        try:
            dates.add(_parsed_date(m).isoformat())
        except (ValueError,KeyError):
            continue
    return next(iter(dates)) if len(dates)==1 else None
