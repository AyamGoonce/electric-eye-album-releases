"""Conservative Apple matching and centralized affiliate-link formatting."""
from datetime import datetime
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from engine.genres import STYLE_MAP, normalize as normalize_genre
from engine.identity import normalize

APPLE_STOREFRONT = "fr"
APPLE_LANGUAGE = "en"
APPLE_AFFILIATE_TOKEN = "1010lScn"


def _positive_id(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _title_key(value):
    # Typographic punctuation only: retain all words and edition descriptors.
    return normalize(value).translate(str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "–": "-", "—": "-", "‐": "-", "‑": "-"}))


def _apple_url(value, kind, identifier):
    if not isinstance(value, str):
        return False
    parsed = urlsplit(value)
    parts = parsed.path.strip("/").split("/")
    try:
        port = parsed.port
    except ValueError:
        return False
    return (parsed.scheme == "https" and parsed.hostname == "music.apple.com" and
            parsed.username is None and parsed.password is None and port in {None, 443} and
            len(parts) >= 3 and parts[1] == kind and
            parts[-1] in {str(identifier), "id" + str(identifier)} and
            (kind != "album" or not any(key == "i" for key, _ in parse_qsl(parsed.query))))


def affiliate_url(url, token=APPLE_AFFILIATE_TOKEN, *, language=APPLE_LANGUAGE):
    """Format an Apple Music link without changing the represented catalog item."""
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname != "music.apple.com" or
            parsed.username is not None or parsed.password is not None or parsed.port not in {None, 443}):
        raise ValueError("Invalid Apple Music URL")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", token):
        raise ValueError("Invalid affiliate token")
    if not isinstance(language, str) or not re.fullmatch(r"[a-z]{2}", language):
        raise ValueError("Invalid Apple language")
    query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if key not in {"at", "l"}]
    query.append(("l", language))
    query.append(("at", token))
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))


def _artwork_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if (parsed.scheme == "https" and parsed.hostname and
                         parsed.hostname.endswith(".mzstatic.com") and
                         parsed.username is None and parsed.password is None and
                         parsed.port in (None, 443)) else None
    except ValueError:
        return None


def _rejection(row, release, artist_id, storefront, dates):
    if not isinstance(row, dict) or not _positive_id(row.get("artistId")) or not _positive_id(row.get("collectionId")):
        return "invalid_identity"
    if row["artistId"] != artist_id:
        return "incorrect_artist"
    if row.get("collectionType") != "Album":
        return "release_type"
    count = row.get("trackCount")
    if not isinstance(count, int) or isinstance(count, bool) or count < 7:
        return "track_count"
    if not isinstance(row.get("artistName"), str) or normalize(row["artistName"]) != normalize(release["artist"]):
        return "artist_name"
    if not isinstance(row.get("collectionName"), str) or _title_key(row["collectionName"]) != _title_key(release["title"]):
        return "title_variation"
    if re.search(r"\b(?:single|ep|deluxe|remaster(?:ed)?|anniversary|reissue|live)\b", row["collectionName"], re.I):
        return "edition"
    try:
        released = datetime.fromisoformat(row["releaseDate"].replace("Z", "+00:00")).date().isoformat()
    except (ValueError, KeyError, TypeError, AttributeError):
        return "invalid_date"
    if released not in dates:
        return "date_discrepancy"
    if not _apple_url(row.get("collectionViewUrl"), "album", row["collectionId"]):
        return "invalid_album_url"
    if urlsplit(row["collectionViewUrl"]).path.strip("/").split("/")[0] != storefront:
        return "storefront"
    return None


def diagnose_album(release, results, *, verified_apple_artist_id, storefront):
    """Count rejection stages without treating an unverified candidate as a match."""
    from collections import Counter
    dates = {release["verified_date"]} if release.get("verified_date") else set(release.get("candidate_dates") or [])
    if len(dates) != 1:
        return {"date_unresolved": len(results)}
    counts = Counter(_rejection(row, release, verified_apple_artist_id, storefront, dates) or "eligible" for row in results)
    return dict(sorted(counts.items()))


def match_album(release, results, *, verified_apple_artist_id, storefront):
    """Return a unique supported exact album match or an explicit no-match status."""
    if not _positive_id(verified_apple_artist_id):
        raise ValueError("A separately verified Apple artist ID is required")
    if not isinstance(storefront, str) or not re.fullmatch(r"[a-z]{2}", storefront):
        raise ValueError("Invalid Apple storefront")
    if not isinstance(results, list):
        raise ValueError("Invalid Apple result collection")
    if release.get("release_type") != "album" or release.get("edition", "original") != "original" or len(release.get("artist_ids") or []) > 1:
        return {"status": "unsupported_edition_or_type"}
    verified_date = release.get("verified_date")
    dates = {verified_date} if verified_date else set(release.get("candidate_dates") or [])
    if len(dates) != 1:
        return {"status": "date_unresolved"}
    matches = {}
    for row in results:
        if _rejection(row, release, verified_apple_artist_id, storefront, dates):
            continue
        identifier = row["collectionId"]
        if identifier in matches and matches[identifier] != row:
            return {"status": "ambiguous"}
        matches[identifier] = row
    if not matches:
        return {"status": "not_found"}
    if len(matches) != 1:
        return {"status": "ambiguous"}
    row = next(iter(matches.values()))
    result = {"status": "verified", "album_id": row["collectionId"],
              "artist_id": verified_apple_artist_id, "album_url": row["collectionViewUrl"],
              "storefront": storefront, "genre_evidence": []}
    genre = row.get("primaryGenreName")
    if isinstance(genre, str) and normalize_genre(genre) in STYLE_MAP:
        result["genre_evidence"].append({"label": genre, "scope": "album", "audited": True, "source_url": row["collectionViewUrl"]})
    artist_url = row.get("artistViewUrl")
    if _apple_url(artist_url, "artist", verified_apple_artist_id) and urlsplit(artist_url).path.strip("/").split("/")[0] == storefront:
        result["artist_url"] = artist_url
    artwork = _artwork_url(row.get("artworkUrl100"))
    if artwork:
        # Retain only the URL, not the image. Publication requires Apple's
        # promotional display conditions, including an appropriate badge.
        result["artwork_url"] = artwork
        result["artwork_provenance"] = "Apple Search API"
        result["artwork_usage"] = "apple_promotional_badge_required"
    return result
