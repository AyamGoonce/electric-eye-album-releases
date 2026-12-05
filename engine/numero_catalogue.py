"""Parse the dated pre-order carousel on Numero Group's official storefront."""
from datetime import datetime
from html.parser import HTMLParser
import re
from urllib.parse import urljoin


BASE_URL = "https://numerogroup.com/"


class _Homepage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.container = None
        self.div_depth = 0
        self.slide_depth = None
        self.item = None
        self.field = None
        self.field_tag = None
        self.buffer = []
        self.in_heading = False
        self.images = {}
        self.rows = []

    def _begin(self, field, tag):
        self.field = field
        self.field_tag = tag
        self.buffer = []

    def _finish(self):
        if self.item is not None and self.field:
            self.item[self.field] = " ".join("".join(self.buffer).split())
        self.field = None
        self.field_tag = None
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set(attributes.get("class", "").split())
        if tag in {"wm-main", "wm-aside"}:
            self.container = tag
        if tag == "div":
            self.div_depth += 1
            if (self.item is None and self.container in {"wm-main", "wm-aside"}
                    and "swiper-slide" in classes and attributes.get("data-btn-url")):
                self.slide_depth = self.div_depth
                self.item = {"path": attributes["data-btn-url"],
                             "container": self.container}
        if self.item is None:
            return
        if self.item["container"] == "wm-main" and tag == "img":
            source = attributes.get("src")
            if source:
                self.images.setdefault(self.item["path"], urljoin(BASE_URL, source))
        if self.item["container"] != "wm-aside":
            return
        if tag == "span" and "hero-eyebrow" in classes:
            self._begin("release_text", tag)
        elif tag == "h2":
            self.in_heading = True
            self._begin("artist", tag)
        elif tag == "span" and self.in_heading:
            self._finish()
            self._begin("title", tag)
        elif tag == "span" and "cat-number" in classes:
            self._begin("catalogue_number", tag)
        elif tag == "div" and "product-tags" in classes:
            self._begin("formats", tag)

    def handle_data(self, data):
        if self.field:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if self.field and tag == self.field_tag:
            self._finish()
        if tag == "h2":
            self.in_heading = False
        if tag == "div" and self.item is not None and self.div_depth == self.slide_depth:
            if self.item["container"] == "wm-aside":
                self.rows.append(self.item)
            self.item = None
            self.slide_depth = None
        if tag == "div":
            self.div_depth -= 1
        if tag in {"wm-main", "wm-aside"}:
            self.container = None


def parse_catalogue(html, *, today):
    parser = _Homepage()
    parser.feed(html)
    rows = []
    for item in parser.rows:
        release_text = item.get("release_text", "")
        marker = "Release Date:"
        if marker not in release_text:
            continue
        try:
            released = datetime.strptime(
                release_text.split(marker, 1)[1].strip(), "%b %d, %Y").date()
        except ValueError:
            continue
        formats = item.get("formats", "").upper()
        if not any(value in formats for value in (
                "LP", "DIGITAL", "CD", "CASSETTE", "BOXSET")):
            continue
        if released < today:
            continue
        if not all(item.get(field) for field in (
                "path", "artist", "title", "catalogue_number")):
            continue
        source_url = urljoin(BASE_URL, item["path"])
        artwork_url = parser.images.get(item["path"])
        rows.append({
            "source_id": item["catalogue_number"],
            "artist": item["artist"],
            "title": item["title"],
            "date": released.isoformat(),
            "release_type": "album",
            "edition": ("reissue" if re.search(
                r"\(\d+(?:st|nd|rd|th) Anniversary Edition\)$",
                item["title"], flags=re.IGNORECASE) else "original"),
            "territory": "US",
            "source_url": source_url,
            "catalogue_number": item["catalogue_number"],
            "label_catalogue_url": source_url,
            "artwork": ([{"url": artwork_url, "usage_rights": "link_only"}]
                        if artwork_url and artwork_url.startswith("https://") else []),
        })
    return rows
