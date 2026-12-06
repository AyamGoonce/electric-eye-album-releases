"""Direct Apple album search with independent Wikidata artist-ID corroboration."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine.apple_enrichment import _retry_after
from engine.apple_match import APPLE_STOREFRONT, affiliate_url, diagnose_album, match_album
from engine.export import validate_export
from engine.metadata_refresh import USER_AGENT, _atomic_json


def _values(entity, property_id):
    values = set()
    for statement in entity.get("claims", {}).get(property_id, []):
        if statement.get("rank") == "deprecated":
            continue
        value = statement.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(value, str):
            values.add(value)
    return values


def refresh(releases, cache, wikidata_cache, *, budget=10, now=None, fetch=None, pause=sleep):
    if not isinstance(cache, dict) or cache.get("schema_version") != 1 or not isinstance(cache.get("records"), dict):
        raise ValueError("Invalid Apple cache")
    if not isinstance(wikidata_cache, dict) or not isinstance(wikidata_cache.get("artists"), dict):
        raise ValueError("Invalid Wikidata cache")
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError("Invalid request budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    result = deepcopy(cache)
    crosswalks = result.setdefault("wikidata_artists", {})
    attempts = result.setdefault("direct_attempts", {})
    if not isinstance(crosswalks, dict) or not isinstance(attempts, dict):
        raise ValueError("Invalid Apple direct cache")
    requests, failures = 0, []
    def network(url):
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
            payload = response.read(2_000_001)
            if len(payload) > 2_000_000:
                raise ValueError("Response too large")
            return json.loads(payload)
    def get(url):
        nonlocal requests
        if requests:
            pause(3.1)
        requests += 1
        return (fetch or network)(url)
    candidates = []
    for release in releases:
        ids = release.get("artist_ids") or []
        if len(ids) != 1 or release.get("release_type") != "album" or release.get("edition", "original") != "original":
            continue
        entry = wikidata_cache["artists"].get(ids[0]) or {}
        entity = entry.get("entity") or ""
        match = re.fullmatch(r"https://www\.wikidata\.org/entity/(Q[1-9][0-9]*)", entity)
        if entry.get("status") != "matched" or not match:
            continue
        identity = {name: release.get(name) for name in ("artist", "title", "release_type", "edition", "artist_ids", "candidate_dates", "verified_date")}
        previous = result["records"].get(release["id"], {})
        if previous.get("identity") == identity and (previous.get("result") or {}).get("status") == "verified":
            continue
        attempt = attempts.get(release["id"], {})
        try:
            age = now - datetime.fromisoformat(attempt["checked_at"])
            retry = timedelta(hours=1) if attempt["status"] == "error" else _retry_after(release, attempt["status"], now)
            if attempt.get("identity") == identity and timedelta(0) <= age < retry:
                continue
        except (KeyError, ValueError, TypeError):
            pass
        candidates.append((release, ids[0], match.group(1), identity))
    candidates.sort(key=lambda item: (attempts.get(item[0]["id"], {}).get("checked_at", ""), item[0]["id"]))
    missing = {}
    for _, mbid, qid, _ in candidates:
        entry = crosswalks.get(mbid, {})
        try:
            age = now - datetime.fromisoformat(entry["checked_at"])
            fresh = entry.get("entity") == qid and timedelta(0) <= age < timedelta(days=30 if entry.get("artist_id") else 7)
        except (KeyError, TypeError, ValueError):
            fresh = False
        if not fresh:
            missing[mbid] = qid
    if missing:
        selected = dict(list(missing.items())[:20])
        query = urlencode({"action": "wbgetentities", "ids": "|".join(sorted(set(selected.values()))), "props": "claims", "format": "json"})
        try:
            entities = get("https://www.wikidata.org/w/api.php?" + query)["entities"]
            if not isinstance(entities, dict):
                raise ValueError("Invalid Wikidata response")
            for mbid, qid in selected.items():
                entity = entities.get(qid)
                if not isinstance(entity, dict) or entity.get("id") != qid or "claims" not in entity:
                    raise ValueError("Missing Wikidata entity")
                mbids = _values(entity, "P434")
                artist_ids = _values(entity, "P2850")
                verified = (mbids == {mbid} and len(artist_ids) == 1 and
                            re.fullmatch(r"[1-9][0-9]*", next(iter(artist_ids))) is not None)
                crosswalks[mbid] = {"entity": qid, "artist_id": int(next(iter(artist_ids))) if verified else None, "checked_at": now.isoformat()}
        except Exception as exc:
            failures.append({"provider": "Wikidata", "error": type(exc).__name__ + ": " + str(exc)})
            return result, {"requests": requests, "failures": failures, "verified": 0}
    verified_count = 0
    for release, mbid, qid, identity in candidates:
        if requests >= budget:
            break
        entry = crosswalks.get(mbid) or {}
        artist_id = entry.get("artist_id") if entry.get("entity") == qid else None
        if not isinstance(artist_id, int) or isinstance(artist_id, bool) or artist_id < 1:
            continue
        try:
            query = urlencode({"term": release["artist"] + " " + release["title"], "entity": "album", "country": APPLE_STOREFRONT, "lang": "en_us", "limit": 50})
            payload = get("https://itunes.apple.com/search?" + query)
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise ValueError("Invalid Apple search response")
            match = match_album(release, payload["results"], verified_apple_artist_id=artist_id, storefront=APPLE_STOREFRONT)
            match.pop("genre_evidence", None)
            outcome = ("absent" if not payload["results"] else "rejected") if match["status"] == "not_found" else match["status"]
            attempts[release["id"]] = {"identity": identity, "checked_at": now.isoformat(), "status": outcome,
                                       "rejection_counts": diagnose_album(release, payload["results"], verified_apple_artist_id=artist_id, storefront=APPLE_STOREFRONT)}
            if match["status"] == "verified":
                match["album_url"] = affiliate_url(match["album_url"])
                if match.get("artist_url"):
                    match["artist_url"] = affiliate_url(match["artist_url"])
                match["wikidata_identity_provenance"] = "https://www.wikidata.org/wiki/" + qid
                result["records"][release["id"]] = {"identity": identity, "checked_at": now.isoformat(), "result": match}
                verified_count += 1
        except Exception as exc:
            failures.append({"id": release["id"], "provider": "Apple", "error": type(exc).__name__ + ": " + str(exc)})
            attempts[release["id"]] = {"identity": identity, "checked_at": now.isoformat(), "status": "error"}
    return result, {"requests": requests, "failures": failures, "verified": verified_count}


def main():
    from hashlib import sha256
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--wikidata-cache", required=True)
    parser.add_argument("--eligible-preview", required=True)
    parser.add_argument("--release-id", help="Limit a diagnostic refresh to one release")
    parser.add_argument("--budget", type=int, default=10)
    args = parser.parse_args()
    preview = Path(args.eligible_preview)
    pointer = json.loads((preview / "current.json").read_text())
    asset = pointer.get("asset", "")
    if not re.fullmatch(r"releases-[0-9a-f]{64}\.json", asset):
        raise ValueError("Invalid preview asset")
    data = (preview / asset).read_bytes()
    if sha256(data).hexdigest() != pointer.get("sha256"):
        raise ValueError("Preview checksum mismatch")
    eligible = {row["id"] for row in json.loads(data)["releases"]}
    if args.release_id:
        eligible &= {args.release_id}
    export = validate_export(json.loads(Path(args.export).read_text()))
    cache = json.loads(Path(args.cache).read_text())
    wikidata = json.loads(Path(args.wikidata_cache).read_text())
    updated, report = refresh([row for row in export["releases"] if row["id"] in eligible], cache, wikidata, budget=args.budget)
    _atomic_json(args.cache, updated)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
