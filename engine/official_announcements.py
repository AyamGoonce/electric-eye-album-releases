"""Bounded extraction of independently attributed official album facts."""
from datetime import datetime
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit

from engine.adapters import normalize_candidate
from engine.announcements import explicit_release_date
from engine.feeds import parse_feed
from engine.identity import normalize

PROVIDER = "Pure Noise"
FEED = "https://www.purenoise.net/feed/"


def _official(url, section=None):
    p = urlsplit(url)
    return (p.scheme == "https" and p.hostname == "www.purenoise.net" and
            p.username is None and p.password is None and p.port in (None, 443) and
            not p.query and not p.fragment and (section is None or p.path.startswith(section)))


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphs, self.current, self.anchor = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "p" and self.current is None:
            self.current = {"text": [], "links": []}
        elif tag == "a" and self.current is not None:
            self.anchor = {"url": dict(attrs).get("href", ""), "text": []}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"].append(data)
        if self.anchor is not None:
            self.anchor["text"].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None and self.current is not None:
            self.current["links"].append(self.anchor)
            self.anchor = None
        elif tag == "p" and self.current is not None:
            self.paragraphs.append(self.current)
            self.current, self.anchor = None, None


def extract_article(html, url, headline, *, today, observed_at):
    if not _official(url) or len(html) > 2_000_000:
        raise ValueError("Invalid official announcement")
    if not re.search(r"\b(?:announce[sd]?|unveils?|reveals?)\b.*\b(?:album|full.length|lp)\b", headline, re.I):
        return None
    parser = _Paragraphs()
    parser.feed(html)
    found = set()
    for paragraph in parser.paragraphs:
        text = " ".join("".join(paragraph["text"]).split())
        if not re.search(r"\b(?:album|full.length|lp)\b", text, re.I):
            continue
        artists, albums = set(), set()
        for link in paragraph["links"]:
            target = urljoin(url, link["url"])
            name = " ".join("".join(link["text"]).split())
            if not name:
                continue
            if _official(target, "/artists/"):
                artists.add(name)
            elif _official(target, "/releases/"):
                albums.add(name)
        if len(artists) != 1 or len(albums) != 1:
            continue
        artist, title = next(iter(artists)), next(iter(albums))
        if not normalize(headline).startswith(normalize(artist) + " "):
            continue
        # Restrict date extraction to the sentence containing the unique
        # linked title; never treat feed publication or tour dates as release dates.
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            if normalize(title) not in normalize(sentence):
                continue
            # Only date the album from its own immediate suffix. A following
            # single, tour or video can carry a different date in the same
            # sentence and must never be treated as an album event.
            position = sentence.casefold().find(title.casefold())
            if position < 0:
                continue
            suffix = sentence[position + len(title):]
            suffix = re.split(r"\b(?:single|tour|video|ep)\b", suffix, maxsplit=1, flags=re.I)[0]
            date = explicit_release_date(suffix)
            if date and today.isoformat() <= date:
                found.add((artist, title, date))
    if len(found) != 1:
        return None
    artist, title, date = found.pop()
    return normalize_candidate({"source_id": url, "artist": artist, "title": title,
                                "date": date, "source_url": url, "release_type": "album"},
                               {"name": PROVIDER}, evidence_type="official_announcement", observed_at=observed_at)


def collect(*, now, read, pause, limit=8):
    """Fetch one official feed and at most eight same-origin article pages."""
    if not 1 <= limit <= 8:
        raise ValueError("Invalid official announcement budget")
    observed_at = now.isoformat()
    today = now.date()
    try:
        feed = parse_feed(read(FEED), FEED)
    except Exception:
        return {"status": "failed", "rows": [], "research": [], "error": "feed_unavailable"}
    rows, failures, checked = [], 0, 0
    for item in feed["rows"]:
        if checked >= limit:
            break
        headline, url = item["headline"], item["source_url"]
        if not _official(url) or not re.search(r"\bannounce[sd]?\b.*\balbum\b", headline, re.I):
            continue
        checked += 1
        try:
            pause(1)
            row = extract_article(read(url), url, headline, today=today, observed_at=observed_at)
            if row:
                rows.append(row)
        except Exception:
            failures += 1
    return {"status": "partial" if failures or feed["errors"] else "complete",
            "rows": rows, "research": [], "checked": checked, "failures": failures}
