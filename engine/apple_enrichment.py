"""Bounded Apple Search enrichment using MusicBrainz artist URL relationships.

This is an explicit maintenance operation, not a discovery or publication step.
Only a unique MusicBrainz-to-Apple artist relationship permits album matching.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
from time import sleep
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import UUID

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
        parsed = urlsplit(resource)
        match = re.fullmatch(r"/[a-z]{2}/artist/(?:[^/]+/)?(?:id)?([0-9]+)", parsed.path)
        if parsed.scheme == "https" and parsed.hostname == "music.apple.com" and parsed.username is None and parsed.password is None and match:
            ids.add(int(match.group(1)))
    return next(iter(ids)) if len(ids) == 1 else None


def refresh(releases, cache, *, budget=10, now=None, fetch=None, pause=sleep):
    """Refresh exact matches; negative results expire sooner than positive ones.

    Errors are not cached as negative results. Each attempted record uses at
    most two requests, with a conservative delay between every request.
    """
    if not isinstance(cache, dict) or cache.get("schema_version") != 1 or not isinstance(cache.get("records"), dict):
        raise ValueError("Invalid Apple cache")
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError("Invalid Apple request budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    output = deepcopy(cache)
    failures, requests = [], 0
    def network(url):
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
            return json.load(response)
    def get(url):
        nonlocal requests
        if requests:
            pause(3.1)
        requests += 1
        return (fetch or network)(url)
    for release in sorted(releases, key=lambda row: row["id"]):
        if requests + 2 > budget:
            break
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
        previous = output["records"].get(release["id"])
        if previous and previous.get("identity") == key:
            try:
                age = now - datetime.fromisoformat(previous["checked_at"])
                if timedelta(0) <= age < timedelta(days=30 if previous["result"]["status"] == "verified" else 3):
                    continue
            except (KeyError, ValueError, TypeError):
                pass
        try:
            mb = get("https://musicbrainz.org/ws/2/artist/" + ids[0] + "?inc=url-rels&fmt=json")
            artist_id = artist_id_from_relations(mb, ids[0])
            if artist_id is None:
                result = {"status": "artist_unresolved"}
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
            output["records"][release["id"]] = {"identity": key, "checked_at": now.isoformat(), "result": result}
        except Exception as exc:
            failures.append({"id": release["id"], "error": type(exc).__name__ + ": " + str(exc)})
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
    args = parser.parse_args()
    export = validate_export(json.loads(Path(args.export).read_text()))
    path = Path(args.cache)
    cache = json.loads(path.read_text()) if path.exists() else {"schema_version": 1, "records": {}}
    result, report = refresh(export["releases"], cache, budget=args.budget)
    _atomic_json(path, result)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
