"""Reusable, registry-driven source adapters with one candidate contract.

Adapters only discover candidates.  They do not promote source dates to verified
release dates or perform editorial filtering.
"""
from datetime import date, datetime, timedelta, timezone
import json
from urllib.parse import urlencode, urlsplit
from uuid import NAMESPACE_URL, uuid5

from engine.announcements import summarize_announcements
from engine.calendar_feed import parse_calendar
from engine.feeds import parse_feed
from engine.listenbrainz import parse_fresh_releases
from engine.ecm_catalogue import candidate as ecm_candidate
from engine.ecm_catalogue import parse_catalogue as parse_ecm_catalogue
from engine.ecm_catalogue import parse_product_date as parse_ecm_product_date
from engine.musicrow import parse_monthly
from engine.numero_catalogue import parse_catalogue as parse_numero_catalogue
from engine.structured import parse_albums
from engine.wikidata import discover as discover_wikidata


REQUIRED_CANDIDATE_FIELDS = frozenset({
    "provider", "source", "source_id", "artist", "title", "release_type",
    "date_precision", "territory", "source_url", "observed_at",
    "evidence_type", "verification",
})
REQUIRED_RESEARCH_FIELDS = frozenset({"headline", "source_url", "reason"})
OPTIONAL_RESEARCH_FIELDS = frozenset({"announcement_date"})


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def normalize_candidate(row, source, *, evidence_type, observed_at):
    """Return a source candidate in the shared adapter schema."""
    candidate = dict(row)
    provider = _text(source.get("name"))
    artist = _text(candidate.get("artist"))
    title = _text(candidate.get("title"))
    source_url = _text(candidate.get("source_url") or candidate.get("album_url"))
    source_id = _text(candidate.get("source_id") or candidate.get("announcement_id") or
                      candidate.get("album_url"))
    if not source_id and provider and artist and title:
        # Some qualified calendars expose several records on one page but no
        # row ID.  Keep the fallback date-independent so postponements do not
        # create new source identities.
        source_id = str(uuid5(NAMESPACE_URL,
                              provider + ":" + artist.casefold() + ":" + title.casefold()))
    if not provider or not artist or not title or not source_id:
        raise ValueError("Missing candidate identity")
    parsed = urlsplit(source_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid candidate source URL")
    raw_date = candidate.get("date")
    if raw_date is not None:
        if not isinstance(raw_date, str) or len(raw_date) != 10:
            raise ValueError("Invalid candidate date")
        try:
            if date.fromisoformat(raw_date).isoformat() != raw_date:
                raise ValueError("Invalid candidate date")
        except ValueError as exc:
            raise ValueError("Invalid candidate date") from exc
    candidate.update({
        "provider": provider,
        "source": provider,
        "source_id": source_id,
        "artist": artist,
        "title": title,
        "release_type": _text(candidate.get("release_type")) or "album",
        "date": raw_date,
        "date_precision": "day" if raw_date else "unknown",
        "territory": _text(candidate.get("territory")) or "unknown",
        "source_url": source_url,
        "observed_at": observed_at,
        "evidence_type": evidence_type,
        "verification": "candidate",
    })
    return candidate


def validate_candidate(row):
    if not isinstance(row, dict) or not REQUIRED_CANDIDATE_FIELDS.issubset(row):
        raise ValueError("Invalid normalized candidate")
    textual = REQUIRED_CANDIDATE_FIELDS - {"verification"}
    if any(not _text(row.get(field)) for field in textual):
        raise ValueError("Invalid normalized candidate")
    if row["source"] != row["provider"]:
        raise ValueError("Candidate source/provider mismatch")
    if row.get("verification") != "candidate":
        raise ValueError("Adapter candidates must remain unverified")
    if row.get("date_precision") not in {"day", "unknown"}:
        raise ValueError("Invalid candidate date precision")
    if bool(row.get("date")) != (row.get("date_precision") == "day"):
        raise ValueError("Candidate date precision mismatch")
    try:
        observed = datetime.fromisoformat(row["observed_at"])
        if observed.tzinfo is None:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid candidate observation timestamp") from exc
    # Reuse the strict checks without rewriting provider-owned optional fields.
    normalized = normalize_candidate(row, {"name": row.get("provider")},
                                     evidence_type=row.get("evidence_type"),
                                     observed_at=row.get("observed_at"))
    if normalized["source_id"] != row["source_id"]:
        raise ValueError("Invalid candidate source identifier")


def validate_research_item(item):
    if not isinstance(item, dict):
        raise ValueError("Invalid research item")
    keys = set(item)
    if not REQUIRED_RESEARCH_FIELDS.issubset(keys) or not keys.issubset(
            REQUIRED_RESEARCH_FIELDS | OPTIONAL_RESEARCH_FIELDS):
        raise ValueError("Invalid research item")
    if not _text(item.get("headline")) or not _text(item.get("source_url")):
        raise ValueError("Invalid research item")
    if item.get("reason") != "album_identity_or_date_incomplete":
        raise ValueError("Invalid research reason")
    parsed = urlsplit(item["source_url"])
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid research source URL")
    if "announcement_date" in item and not _text(item["announcement_date"]):
        raise ValueError("Invalid research announcement date")


def _dedupe(rows):
    unique = []
    seen = set()
    for row in rows:
        key = (row["provider"], row["source_id"])
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique


def _dedupe_research(items):
    unique = []
    seen = set()
    for item in items:
        key = item["source_url"]
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def build_adapters(*, read, pause, expired=lambda: False,
                   observed_at=None, today=None,
                   wikidata_discover=discover_wikidata):
    """Build adapters with injected I/O so shadow tests stay deterministic."""
    observed_at = observed_at or datetime.now(timezone.utc).isoformat()
    today = today or date.today()

    def normalized(rows, source, evidence_type):
        return _dedupe([normalize_candidate(row, source,
                                            evidence_type=evidence_type,
                                            observed_at=observed_at)
                        for row in rows])

    def rss(source):
        feeds = []
        candidates = []
        research = []
        configured = source.get("feeds") or []
        if not configured:
            raise ValueError("RSS source has no feeds")
        for feed in configured:
            group = feed.get("group", "general")
            if expired():
                feeds.append({"group": group, "status": "deferred"})
                continue
            try:
                parsed = parse_feed(read(feed["url"]), feed["url"],
                                    ignored_entry_urls=feed.get("ignored_entry_urls", ()))
                summary = summarize_announcements(parsed["rows"])
                candidates.extend(normalized(summary["candidates"], source,
                                             "publisher_announcement"))
                research.extend(summary["research"])
                feeds.append({"group": group, "status": parsed["status"],
                              "announcements": len(parsed["rows"]),
                              "errors": len(parsed["errors"]),
                              "ignored": len(parsed["ignored"]),
                              "triage": summary["counts"]})
            except Exception as exc:
                feeds.append({"group": group, "status": "failed",
                              "error": type(exc).__name__ + ": " + str(exc)})
            pause(2)
        failed = sum(item["status"] == "failed" for item in feeds)
        complete = all(item["status"] == "parsed" for item in feeds)
        status = "complete" if complete else ("failed" if failed == len(feeds) else "partial")
        return {"status": status, "feeds": feeds, "rows": _dedupe(candidates),
                "research": _dedupe_research(research)}

    def ical(source):
        endpoint = source["audit"]["endpoint"]
        genre = source.get("genre")
        result = parse_calendar(read(endpoint), endpoint, provider=source["name"],
                                genre_hints=(() if genre in {None, "general"} else (genre,)))
        result["rows"] = normalized(result["rows"], source, "calendar_subscription")
        pause(2)
        return result

    def jsonld(source):
        endpoint = source["audit"]["endpoint"]
        parsed = parse_albums(read(endpoint), endpoint)
        status = "complete" if parsed["status"] == "parsed" else "partial"
        return {**parsed, "status": status,
                "rows": normalized(parsed["rows"], source, "structured_metadata")}

    def musicrow(source):
        endpoint = source["audit"]["endpoint"]
        year = source.get("calendar_year")
        if not isinstance(year, int):
            raise ValueError("MusicRow adapter requires calendar_year")
        parsed = parse_monthly(read(endpoint), endpoint, year)
        return {**parsed, "rows": normalized(parsed["rows"], source,
                                              "editorial_release_calendar")}

    def listenbrainz(source):
        endpoint = source["audit"]["endpoint"]
        query = urlencode({"release_date": today.isoformat(), "days": 30,
                           "past": "false", "future": "true",
                           "sort": "release_date"})
        payload = json.loads(read(endpoint + "?" + query))
        rows = parse_fresh_releases(payload)
        return {"status": "complete", "rows": normalized(
            rows, source, "open_metadata")}

    def wikidata(source):
        end = today + timedelta(days=30)
        result = wikidata_discover(today.isoformat(), end.isoformat(),
                                    user_agent="ElectricEyeAlbumReleases/0.1 (https://github.com/AyamGoonce/electric-eye-album-releases)")
        if result.get("status") != "failed":
            return {**result, "rows": normalized(result.get("rows", []), source,
                                                   "open_metadata")}
        rows = []
        failures = []
        requests = 1
        max_requests = 10

        def collect(start, finish, *, split=True):
            nonlocal requests
            if expired():
                failures.append(start.isoformat() + ".." + finish.isoformat() + ": deferred")
                return False
            if requests >= max_requests:
                failures.append(start.isoformat() + ".." + finish.isoformat() + ": request budget exhausted")
                return False
            requests += 1
            part = wikidata_discover(start.isoformat(), finish.isoformat(),
                                      user_agent="ElectricEyeAlbumReleases/0.1 (https://github.com/AyamGoonce/electric-eye-album-releases)")
            pause(2)
            if part.get("status") == "complete":
                rows.extend(part.get("rows", []))
                return True
            days = (finish - start).days + 1
            if split and days > 1:
                midpoint = start + timedelta(days=(days // 2) - 1)
                left = collect(start, midpoint, split=False)
                right = collect(midpoint + timedelta(days=1), finish, split=False)
                if left and right:
                    return True
            # Partial responses still contribute useful candidates, but failed
            # or incomplete coverage must remain explicit in the final status.
            rows.extend(part.get("rows", []))
            failures.append(start.isoformat() + ".." + finish.isoformat() + ": " +
                            str(part.get("error") or part.get("status")))
            return False

        # Disjoint windows cover the inclusive 31-day range. A failed 10/11-day
        # slice gets one bounded subdivision, producing at most ten requests in
        # total including the initial broad query.
        for start_offset, end_offset in ((0, 9), (10, 19), (20, 30)):
            collect(today + timedelta(days=start_offset),
                    today + timedelta(days=end_offset))
        status = ("partial" if failures else "complete") if rows else "failed"
        return {"status": status, "rows": normalized(rows, source, "open_metadata"),
                "fallback": "10-day slices with bounded subdivision",
                "errors": failures,"initial_error":result.get("error"),
                **({"error":"; ".join(failures)} if failures else {})}

    def ecm_catalogue(source):
        endpoint = source["audit"]["endpoint"]
        products = parse_ecm_catalogue(read(endpoint), today=today)
        maximum = source.get("max_detail_requests", 40)
        if isinstance(maximum, bool) or not isinstance(maximum, int) or not 1 <= maximum <= 40:
            raise ValueError("Invalid ECM detail request budget")
        selected = products[:maximum]
        rows = []
        failures = []
        for item in selected:
            if expired():
                failures.append(item["source_url"] + ": deferred")
                continue
            try:
                release_date = parse_ecm_product_date(read(item["source_url"]))
                rows.append(ecm_candidate(item, release_date))
            except Exception as exc:
                failures.append(item["source_url"] + ": " + type(exc).__name__)
            pause(1)
        incomplete = len(products) > maximum or bool(failures)
        return {"status": "partial" if incomplete else "complete",
                "rows": normalized(rows, source, "official_catalogue"),
                "catalogue_count": len(products), "detail_failures": failures,
                **({"error": "ECM catalogue detail coverage incomplete"}
                   if incomplete else {})}

    def numero_catalogue(source):
        rows = parse_numero_catalogue(read(source["audit"]["endpoint"]), today=today)
        pause(1)
        return {"status": "complete", "rows": normalized(
            rows, source, "official_catalogue"), "catalogue_count": len(rows)}

    return {"rss": rss, "ical": ical, "jsonld": jsonld,
            "musicrow": musicrow, "listenbrainz": listenbrainz,
            "wikidata": wikidata, "ecm_catalogue": ecm_catalogue,
            "numero_catalogue": numero_catalogue}
