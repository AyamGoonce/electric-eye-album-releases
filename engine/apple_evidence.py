"""Validate cached Apple matches against current release and independent identity."""
import re
from urllib.parse import urlsplit

from engine.apple_match import APPLE_STOREFRONT, _apple_url, _artwork_url, affiliate_url


def verified_artist(release, apple_cache, wikidata_cache):
    """Resolve an artist independently of the presence of any album listing."""
    ids = release.get("artist_ids") or []
    if len(ids) != 1:
        return None
    mbid = ids[0]
    cache = apple_cache or {}
    candidates = set()
    relation = (cache.get("artists") or {}).get(mbid, {})
    relation_id = relation.get("artist_id")
    relation_valid = True
    if relation.get("method") == "two_album_wikidata":
        entry = (wikidata_cache or {}).get("artists", {}).get(mbid, {})
        entity = relation.get("identity_entity")
        matches = sum(other.get("status") == "matched" and other.get("entity") == entity for other in (wikidata_cache or {}).get("artists", {}).values())
        relation_valid = entry.get("status") == "matched" and entry.get("entity") == entity and matches == 1
    if relation_valid and isinstance(relation_id, int) and not isinstance(relation_id, bool) and relation_id > 0:
        candidates.add(relation_id)
    cross = (cache.get("wikidata_artists") or {}).get(mbid, {})
    wiki = (wikidata_cache or {}).get("artists", {}).get(mbid, {})
    qid, artist_id = cross.get("entity"), cross.get("artist_id")
    if (isinstance(qid, str) and re.fullmatch(r"Q[1-9][0-9]*", qid) and
            wiki.get("status") == "matched" and wiki.get("entity") == "https://www.wikidata.org/entity/" + qid and
            isinstance(artist_id, int) and not isinstance(artist_id, bool) and artist_id > 0):
        candidates.add(artist_id)
    if len(candidates) != 1:
        return None
    return affiliate_url("https://music.apple.com/fr/artist/id" + str(next(iter(candidates))))


def verified_match(release, apple_cache, wikidata_cache):
    entry = (apple_cache or {}).get("records", {}).get(release.get("id"), {})
    identity = {name: release.get(name) for name in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
    result = entry.get("result") or {}
    ids = release.get("artist_ids") or []
    artist_proof = len(ids) == 1 and result.get("artist_identity_provenance") == "https://musicbrainz.org/artist/" + ids[0]
    group_id = release.get("release_group_id")
    group_proof = bool(group_id and result.get("release_identity_provenance") == "https://musicbrainz.org/release-group/" + group_id)
    wd_entry = (wikidata_cache or {}).get("artists", {}).get(ids[0], {}) if len(ids) == 1 else {}
    wd_apple = (apple_cache or {}).get("wikidata_artists", {}).get(ids[0], {}) if len(ids) == 1 else {}
    qid = wd_apple.get("entity")
    wiki_proof = bool(isinstance(qid, str) and re.fullmatch(r"Q[1-9][0-9]*", qid) and
                      wd_entry.get("status") == "matched" and
                      wd_entry.get("entity") == "https://www.wikidata.org/entity/" + qid and
                      wd_apple.get("artist_id") == result.get("artist_id") and
                      result.get("wikidata_identity_provenance") == "https://www.wikidata.org/wiki/" + qid)
    direct = result.get("direct_album_identity") or {}
    dates = {release["verified_date"]} if release.get("verified_date") else set(release.get("candidate_dates") or [])
    direct_proof = bool(direct == {"artist": release.get("artist"), "title": release.get("title"), "date": next(iter(dates)) if len(dates) == 1 else None})
    if direct_proof and len(ids) == 1:
        known = (apple_cache or {}).get("artists", {}).get(ids[0], {}).get("artist_id")
        wiki_artist = wd_apple.get("artist_id") if (wd_entry.get("status") == "matched" and wd_entry.get("entity") == "https://www.wikidata.org/entity/" + str(qid)) else None
        if any(value and value != result.get("artist_id") for value in (known, wiki_artist)):
            direct_proof = False
    if not (entry.get("identity") == identity and len(ids) == 1 and
            result.get("status") == "verified" and result.get("storefront") == APPLE_STOREFRONT and
            (artist_proof or group_proof or wiki_proof or direct_proof)):
        return None
    album_id, artist_id = result.get("album_id"), result.get("artist_id")
    if not (isinstance(album_id, int) and not isinstance(album_id, bool) and album_id > 0 and
            isinstance(artist_id, int) and not isinstance(artist_id, bool) and artist_id > 0 and
            _apple_url(result.get("album_url"), "album", album_id) and
            urlsplit(result["album_url"]).path.split("/")[1] == APPLE_STOREFRONT):
        return None
    artist_url = result.get("artist_url")
    if not (_apple_url(artist_url, "artist", artist_id) and urlsplit(artist_url).path.split("/")[1] == APPLE_STOREFRONT):
        artist_url = None
    artwork = _artwork_url(result.get("artwork_url"))
    if not (artwork and result.get("artwork_usage") == "apple_promotional_badge_required" and result.get("artwork_provenance") == "Apple Search API"):
        artwork = None
    proof = (result.get("artist_identity_provenance") if artist_proof else
             result.get("release_identity_provenance") if group_proof else result.get("wikidata_identity_provenance", "Apple Search API exact album/date match"))
    return {"identity": identity, "release_group_id": group_id, "album_id": album_id,
            "artist_id": artist_id, "album_url": affiliate_url(result["album_url"]),
            "artist_url": affiliate_url(artist_url) if artist_url else None,
            "identity_provenance": proof, "artwork_url": artwork,
            "artwork_provenance": "Apple Search API" if artwork else None,
            "artwork_usage": "apple_promotional_badge_required" if artwork else None}


def valid_stored_match(release, match):
    if not isinstance(match, dict) or set(match) != {"identity", "release_group_id", "album_id", "artist_id", "album_url", "artist_url", "identity_provenance", "artwork_url", "artwork_provenance", "artwork_usage"}:
        return False
    identity = {name: release.get(name) for name in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
    ids = release.get("artist_ids") or []
    if match["identity"] != identity or match["release_group_id"] != release.get("release_group_id") or len(ids) != 1:
        return False
    proof = match["identity_provenance"]
    if not isinstance(proof, str) or not (proof == "https://musicbrainz.org/artist/" + ids[0] or
            (release.get("release_group_id") and proof == "https://musicbrainz.org/release-group/" + release["release_group_id"]) or
            re.fullmatch(r"https://www\.wikidata\.org/wiki/Q[1-9][0-9]*", proof)):
        return False
    for kind in ("album", "artist"):
        ident, url = match[kind + "_id"], match[kind + "_url"]
        if not isinstance(ident, int) or isinstance(ident, bool) or ident < 1:
            return False
        if kind == "artist" and url is None:
            continue
        if not _apple_url(url, kind, ident) or urlsplit(url).path.split("/")[1] != APPLE_STOREFRONT or affiliate_url(url) != url:
            return False
    if match["artwork_url"] is None:
        return match["artwork_provenance"] is None and match["artwork_usage"] is None
    return bool(_artwork_url(match["artwork_url"]) and match["artwork_provenance"] == "Apple Search API" and match["artwork_usage"] == "apple_promotional_badge_required")
