"""Parse ECM's official WooCommerce release catalogue and product dates."""
from datetime import date, datetime
from html.parser import HTMLParser
import re


class _Catalogue(HTMLParser):
    def __init__(self):
        super().__init__()
        self.li_depth = 0
        self.active_depth = None
        self.item = None
        self.field = None
        self.buffer = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set(attributes.get("class", "").split())
        if tag == "li":
            self.li_depth += 1
        if tag == "li" and "product" in classes and self.item is None:
            self.active_depth = self.li_depth
            self.item = {"categories": sorted(
                value.removeprefix("product_cat-") for value in classes
                if value.startswith("product_cat-"))}
        if self.item is not None:
            if tag == "a" and "woocommerce-LoopProduct-link" in classes:
                self.item["source_url"] = attributes.get("href")
            elif tag == "img" and "cover_wrapper" not in classes:
                # Product images do not have a dedicated class; accept only the
                # first image inside the product card.
                self.item.setdefault("artwork_url", attributes.get("src"))
            if (tag == "div" and {"woocommerce-loop-product__artist", "artist"} <= classes):
                self._begin("artist")
            elif tag == "h2" and "woocommerce-loop-product__title" in classes:
                self._begin("title")
            elif tag == "span" and "ecm_no" in classes:
                self._begin("catalogue_number")
            elif tag == "span" and "ecm_release_date" in classes:
                self._begin("release_month")

    def _begin(self, field):
        self.field = field
        self.buffer = []

    def handle_data(self, data):
        if self.field:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if self.field and tag in {"div", "h2", "span"}:
            self.item[self.field] = " ".join("".join(self.buffer).split())
            self.field = None
            self.buffer = []
        if (tag == "li" and self.item is not None and
                self.li_depth == self.active_depth):
            self.rows.append(self.item)
            self.item = None
            self.active_depth = None
        if tag == "li":
            self.li_depth -= 1


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []

    def handle_data(self, data):
        self.values.append(data)


def parse_catalogue(html, *, today):
    parser = _Catalogue()
    parser.feed(html)
    rows = []
    for item in parser.rows:
        if not all(item.get(field) for field in (
                "artist", "title", "source_url", "release_month")):
            continue
        try:
            month = datetime.strptime(item["release_month"], "%B %Y").date()
        except ValueError:
            continue
        month = month.replace(day=1)
        if (month.year, month.month) < (today.year, today.month):
            continue
        rows.append({**item, "release_month": month.strftime("%Y-%m")})
    return rows


def parse_product_date(html):
    parser = _Text()
    parser.feed(html)
    text = " ".join(" ".join(parser.values).split())
    matches = re.findall(r"(?:Original\s+)?Release date:\s*(\d{2}\.\d{2}\.\d{4})",
                         text, flags=re.IGNORECASE)
    dates = set()
    for value in matches:
        try:
            dates.add(datetime.strptime(value, "%d.%m.%Y").date().isoformat())
        except ValueError:
            continue
    return next(iter(dates)) if len(dates) == 1 else None


def candidate(item, release_date):
    catalogue = item.get("catalogue_number") or item["source_url"]
    genres = []
    if "jazz" in item.get("categories", []):
        genres.append({"label": "jazz", "scope": "album", "audited": True,
                       "source_url": item["source_url"]})
    artwork = []
    if item.get("artwork_url", "").startswith("https://"):
        artwork.append({"url": item["artwork_url"], "usage_rights": "link_only"})
    return {
        "source_id": catalogue, "artist": item["artist"], "title": item["title"],
        "date": release_date, "release_month": item["release_month"],
        "release_type": "album", "territory": "DE",
        "source_url": item["source_url"], "catalogue_number": item.get("catalogue_number"),
        "label_catalogue_url": item["source_url"], "genre_evidence": genres,
        "artwork": artwork,
    }
