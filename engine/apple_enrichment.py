"""Bounded Apple Search enrichment using MusicBrainz artist URL relationships.

This is an explicit maintenance operation, not a discovery or publication step.
Only a unique MusicBrainz-to-Apple artist or release-group relationship permits matching.
"""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
import re
from time import sleep
from urllib.parse import parse_qsl, urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID
from zoneinfo import ZoneInfo

from engine.apple_match import APPLE_STOREFRONT, affiliate_url, match_album
from engine.metadata_refresh import USER_AGENT


def artist_id_from_relations(payload, expected_id):
    if not isinstance(payload, dict) or payload.get("id") != expected_id or not isinstance(payload.get("relations"), list):
        raise ValueError("Invalid MusicBrainz artist response")
    ids = set()
    for relation in payload["relations"]:
        if not isinstance(relation, dict) or relation.get("type") not in {"streaming music", "official homepage"}:
            continue
        url_object = relation.get("url")
        resource = url_object.get("resource", "") if isinstance(url_object, dict) else ""
        if not isinstance(resource, str):
            continue
        try:
            parsed = urlsplit(resource)
            match = re.fullmatch(r"/[a-z]{2}/artist/(?:[^/]+/)?(?:id)?([0-9]+)", parsed.path)
            if (parsed.scheme == "https" and parsed.hostname == "music.apple.com" and
                    parsed.username is None and parsed.password is None and parsed.port in (None, 443) and
                    match and int(match.group(1)) > 0):
                ids.add(int(match.group(1)))
        except ValueError:
            continue
    return next(iter(ids)) if len(ids) == 1 else None


def album_id_from_relations(payload, expected_id):
    if not isinstance(payload, dict) or payload.get("id") != expected_id or not isinstance(payload.get("relations"), list):
        raise ValueError("Invalid MusicBrainz release-group response")
    ids = set()
    for relation in payload["relations"]:
        if not isinstance(relation, dict) or relation.get("type") != "streaming music":
            continue
        obj = relation.get("url")
        resource = obj.get("resource", "") if isinstance(obj, dict) else ""
        if not isinstance(resource, str):
            continue
        try:
            parsed = urlsplit(resource)
            match = re.fullmatch(r"/[a-z]{2}/album/(?:[^/]+/)?(?:id)?([0-9]+)", parsed.path)
            if (parsed.scheme == "https" and parsed.hostname == "music.apple.com" and
                    parsed.username is None and parsed.password is None and parsed.port in (None, 443) and
                    not any(key == "i" for key, _ in parse_qsl(parsed.query, keep_blank_values=True)) and
                    match and int(match.group(1)) > 0):
                ids.add(int(match.group(1)))
        except ValueError:
            continue
    return next(iter(ids)) if len(ids) == 1 else None


def _retry_after(release, status, now):
    if status == "verified":
        return timedelta(days=30)
    dates = [release["verified_date"]] if release.get("verified_date") else (release.get("candidate_dates") or [])
    if len(dates) == 1:
        try:
            remaining = (date.fromisoformat(dates[0]) - now.astimezone(ZoneInfo("Europe/Paris")).date()).days
            if 0 <= remaining <= 3:
                return timedelta(hours=6)
            if 0 <= remaining <= 14:
                return timedelta(days=1)
        except (TypeError, ValueError):
            pass
    return timedelta(days=3)


def refresh(releases, cache, *, budget=10, now=None, fetch=None, pause=sleep):
    """Refresh exact matches; negative results expire sooner than positive ones.

    Errors are not cached as negative results. Each attempted record uses at
    most four requests, with a conservative delay between every request.
    """
    if not isinstance(cache, dict) or cache.get("schema_version") != 1 or not isinstance(cache.get("records"), dict):
        raise ValueError("Invalid Apple cache")
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError("Invalid Apple request budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    output = deepcopy(cache)
    output.setdefault("failures", {})
    output.setdefault("artists", {})
    if not isinstance(output["failures"], dict) or not isinstance(output["artists"], dict):
        raise ValueError("Invalid Apple failure cache")
    failures, requests = [], 0
    def network(url):
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
            data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise ValueError("Apple enrichment response too large")
            return json.loads(data)
    def get(url):
        nonlocal requests
        if requests:
            pause(3.1)
        requests += 1
        return (fetch or network)(url)
    def priority(row):
        failure = output["failures"].get(row["id"], {})
        previous = output["records"].get(row["id"], {})
        return (failure.get("checked_at") or previous.get("checked_at") or "", row["id"])
    for release in sorted(releases, key=priority):
        ids = release.get("artist_ids") or []
        if len(ids) != 1:
            continue
        try:
            if str(UUID(ids[0])) != ids[0]:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        # Identity/date changes invalidate both positive and negative results.
        key = {name: release.get(name) for name in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
        failure = output["failures"].get(release["id"])
        if failure and failure.get("identity") == key:
            try:
                age = now - datetime.fromisoformat(failure["checked_at"])
                if timedelta(0) <= age < (_retry_after(release, failure["status"], now) if failure.get("status") else timedelta(hours=1)):
                    continue
            except (KeyError, ValueError, TypeError):
                pass
        previous = output["records"].get(release["id"])
        if previous and previous.get("identity") == key:
            try:
                age = now - datetime.fromisoformat(previous["checked_at"])
                result_before = previous["result"]
                needs_group_lookup = (result_before.get("status") == "artist_unresolved" and
                                      release.get("release_group_id") and
                                      (result_before.get("release_group_checked") != release["release_group_id"] or
                                       result_before.get("relation_parser_version") != 2))
                if not needs_group_lookup and timedelta(0) <= age < _retry_after(release, result_before["status"], now):
                    continue
            except (KeyError, ValueError, TypeError):
                pass
        artist_entry = output["artists"].get(ids[0])
        # This legacy path stamps MusicBrainz relationship provenance. A
        # crosswalk established by direct catalog evidence must not be
        # misrepresented as a MusicBrainz URL relationship.
        if artist_entry and artist_entry.get("method") in {"exact_album_date", "two_album_discography", "two_album_wikidata"}:
            continue
        try:
            artist_age = now - datetime.fromisoformat(artist_entry["checked_at"])
            valid_artist_cache = (timedelta(0) <= artist_age <
                                  timedelta(days=30 if artist_entry["artist_id"] else 3))
        except (KeyError, ValueError, TypeError):
            valid_artist_cache = False
        required = (0 if valid_artist_cache and artist_entry["artist_id"] is None else
                    1 if valid_artist_cache else 2)
        if requests + required > budget:
            break
        try:
            if valid_artist_cache:
                artist_id = artist_entry["artist_id"]
            else:
                mb = get("https://musicbrainz.org/ws/2/artist/" + ids[0] + "?inc=url-rels&fmt=json")
                artist_id = artist_id_from_relations(mb, ids[0])
                # A temporary absence must not erase a verified crosswalk.
                if artist_id is None and artist_entry and artist_entry.get("artist_id"):
                    artist_id = artist_entry["artist_id"]
                else:
                    output["artists"][ids[0]] = {"artist_id": artist_id, "checked_at": now.isoformat()}
            if artist_id is None:
                result = {"status": "artist_unresolved"}
                group_id = release.get("release_group_id")
                try:
                    valid_group = bool(group_id and str(UUID(group_id)) == group_id)
                except (ValueError, TypeError, AttributeError):
                    valid_group = False
                if valid_group:
                    if requests + 2 > budget:
                        break
                    group = get("https://musicbrainz.org/ws/2/release-group/" + group_id + "?inc=url-rels&fmt=json")
                    album_id = album_id_from_relations(group, group_id)
                    result["release_group_checked"] = group_id
                    result["relation_parser_version"] = 2
                    if album_id:
                        query = urlencode({"id": album_id, "entity": "album", "country": APPLE_STOREFRONT, "lang": "en_us"})
                        payload = get("https://itunes.apple.com/lookup?" + query)
                        rows = payload.get("results") if isinstance(payload, dict) else None
                        if not isinstance(rows, list):
                            raise ValueError("Invalid Apple lookup response")
                        artist_ids = {row.get("artistId") for row in rows if isinstance(row, dict) and row.get("collectionId") == album_id and isinstance(row.get("artistId"), int) and not isinstance(row["artistId"], bool) and row["artistId"] > 0}
                        if len(artist_ids) == 1:
                            result = match_album(release, rows, verified_apple_artist_id=next(iter(artist_ids)), storefront=APPLE_STOREFRONT)
                            if result["status"] == "verified" and result["album_id"] == album_id:
                                result["album_url"] = affiliate_url(result["album_url"])
                                if result.get("artist_url"):
                                    result["artist_url"] = affiliate_url(result["artist_url"])
                                result["release_identity_provenance"] = "https://musicbrainz.org/release-group/" + group_id
                            elif result["status"] == "verified":
                                result = {"status": "ambiguous"}
                            result.pop("genre_evidence", None)
            else:
                query = urlencode({"term": release["artist"] + " " + release["title"], "entity": "album", "country": APPLE_STOREFRONT, "lang": "en_us", "limit": 50})
                payload = get("https://itunes.apple.com/search?" + query)
                if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                    raise ValueError("Invalid Apple Search response")
                result = match_album(release, payload["results"], verified_apple_artist_id=artist_id, storefront=APPLE_STOREFRONT)
                if result["status"] == "verified":
                    result["album_url"] = affiliate_url(result["album_url"])
                    if result.get("artist_url"):
                        result["artist_url"] = affiliate_url(result["artist_url"])
                    result["artist_identity_provenance"] = "https://musicbrainz.org/artist/" + ids[0]
                # Provider-derived genre is not cleared for public reuse here.
                result.pop("genre_evidence", None)
            if (previous and previous.get("identity") == key and
                    (previous.get("result") or {}).get("status") == "verified" and result.get("status") != "verified"):
                output["failures"][release["id"]] = {"identity": key, "checked_at": now.isoformat(), "status": result.get("status", "not_found")}
            else:
                output["records"][release["id"]] = {"identity": key, "checked_at": now.isoformat(), "result": result}
                output["failures"].pop(release["id"], None)
        except Exception as exc:
            failures.append({"id": release["id"], "error": type(exc).__name__ + ": " + str(exc)})
            output["failures"][release["id"]] = {"identity": key, "checked_at": now.isoformat()}
            # Rate limiting or provider-wide unavailability should defer the
            # rest of the batch rather than repeat the same failed request.
            if getattr(exc, "code", None) in {429, 503}:
                break
    return output, {"requests": requests, "failures": failures}


def main():
    import argparse
    from pathlib import Path
    from engine.export import validate_export
    from engine.metadata_refresh import _atomic_json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--budget", type=int, default=10)
    parser.add_argument("--eligible-preview", help="Current public preview directory; enrich only its verified release IDs")
    args = parser.parse_args()
    export = validate_export(json.loads(Path(args.export).read_text()))
    path = Path(args.cache)
    cache = json.loads(path.read_text()) if path.exists() else {"schema_version": 1, "records": {}}
    releases = export["releases"]
    if args.eligible_preview:
        from hashlib import sha256
        preview = Path(args.eligible_preview)
        pointer = json.loads((preview / "current.json").read_text())
        asset = pointer.get("asset", "")
        if not re.fullmatch(r"releases-[0-9a-f]{64}\.json", asset):
            raise ValueError("Invalid public preview asset")
        data = (preview / asset).read_bytes()
        if sha256(data).hexdigest() != pointer.get("sha256"):
            raise ValueError("Public preview checksum mismatch")
        eligible = {row["id"] for row in json.loads(data)["releases"]}
        releases = [row for row in releases if row["id"] in eligible]
    result, report = refresh(releases, cache, budget=args.budget)
    _atomic_json(path, result)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
