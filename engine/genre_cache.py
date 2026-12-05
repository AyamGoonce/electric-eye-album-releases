"""Bounded, persistent MusicBrainz genre maintenance, independent of discovery."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from time import sleep
from urllib.request import Request, urlopen
from uuid import UUID

from engine.metadata_refresh import USER_AGENT

VARIOUS_ARTISTS = "89ad4ac3-39f7-470e-963a-56509c546377"

def validate_cache(cache):
    if not isinstance(cache, dict) or set(cache) != {"schema_version", "release_groups", "artists"} or cache["schema_version"] != 1:
        raise ValueError("Invalid genre cache")
    for kind in ("release_groups", "artists"):
        if not isinstance(cache[kind], dict):
            raise ValueError("Invalid genre cache collection")
        for identifier, entry in cache[kind].items():
            try:
                if str(UUID(identifier)) != identifier:
                    raise ValueError
                if datetime.fromisoformat(entry["retrieved_at"]).tzinfo is None:
                    raise ValueError
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                raise ValueError("Invalid genre cache identity or timestamp") from exc
            if set(entry) != {"retrieved_at", "genres"} or not isinstance(entry["genres"], list) or any(not isinstance(x, str) or not x.strip() for x in entry["genres"]):
                raise ValueError("Invalid genre cache entry")
    return cache


def styles_for(record, cache):
    """Use album genre first; artist fallback requires one unambiguous artist ID."""
    identity = record["identity"]
    gid = identity.get("release_group_id")
    ids = identity.get("artist_ids") or []
    entries = []
    if gid and gid in cache["release_groups"]:
        entries.append(("album", "release-group", gid, cache["release_groups"][gid]))
    if len(ids) == 1 and ids[0] != VARIOUS_ARTISTS and ids[0] in cache["artists"]:
        entries.append(("artist", "artist", ids[0], cache["artists"][ids[0]]))
    return [{"label": label, "scope": scope, "audited": True,
             "source_url": f"https://musicbrainz.org/{kind}/{identifier}"}
            for scope, kind, identifier, entry in entries for label in entry["genres"]]


def refresh(export, cache, *, max_requests=25, fetch=None, pause=sleep, retrieved_at=None, max_age_days=90):
    if isinstance(max_requests, bool) or not isinstance(max_requests, int) or not 1 <= max_requests <= 100:
        raise ValueError("Invalid request budget")
    result = deepcopy(validate_cache(cache))
    if isinstance(max_age_days, bool) or not isinstance(max_age_days, int) or max_age_days < 1:
        raise ValueError("Invalid cache age")
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    now = datetime.fromisoformat(retrieved_at)
    if now.tzinfo is None:
        raise ValueError("Refresh timestamp must be timezone-aware")
    def due(collection, identifier):
        entry = result[collection].get(identifier)
        return entry is None or now - datetime.fromisoformat(entry["retrieved_at"]) >= timedelta(days=max_age_days)
    groups = sorted({r["release_group_id"] for r in export["releases"] if r.get("release_group_id") and due("release_groups", r["release_group_id"])})
    artists = sorted({r["artist_ids"][0] for r in export["releases"] if len(r.get("artist_ids") or []) == 1 and r["artist_ids"][0] != VARIOUS_ARTISTS and due("artists", r["artist_ids"][0])})
    # Artist metadata tends to have broader coverage; alternating prevents a
    # long group backlog from starving it under a small maintenance budget.
    group_jobs = [("release_groups", "release-group", x) for x in groups]
    artist_jobs = [("artists", "artist", x) for x in artists]
    jobs = []
    for index in range(max(len(group_jobs), len(artist_jobs))):
        if index < len(artist_jobs):
            jobs.append(artist_jobs[index])
        if index < len(group_jobs):
            jobs.append(group_jobs[index])
    def network(kind, identifier):
        url = f"https://musicbrainz.org/ws/2/{kind}/{identifier}?inc=genres&fmt=json"
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
            return json.load(response)
    failures = []
    for index, (collection, kind, identifier) in enumerate(jobs[:max_requests]):
        try:
            payload = (fetch or network)(kind, identifier)
            if payload.get("id") != identifier or not isinstance(payload.get("genres"), list):
                raise ValueError("Unexpected MusicBrainz response")
            # MusicBrainz genres are community-voted; require positive net support.
            genres = sorted({g["name"].strip() for g in payload["genres"] if isinstance(g, dict) and isinstance(g.get("name"), str) and g["name"].strip() and isinstance(g.get("count"), int) and not isinstance(g["count"], bool) and g["count"] >= 2})
            result[collection][identifier] = {"retrieved_at": retrieved_at, "genres": genres}
        except Exception as exc:
            failures.append({"kind": kind, "id": identifier, "error": type(exc).__name__ + ": " + str(exc)})
        if index + 1 < min(len(jobs), max_requests):
            pause(1.1)
    validate_cache(result)
    return result, {"requested": min(len(jobs), max_requests), "failed": failures, "remaining": len(jobs) - min(len(jobs), max_requests) + len(failures)}


def main():
    import argparse
    from pathlib import Path
    from engine.metadata_refresh import _atomic_json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", default="data/genre_cache.json")
    parser.add_argument("--max-requests", type=int, default=25)
    parser.add_argument("--max-age-days", type=int, default=90)
    args = parser.parse_args()
    cache, diagnostics = refresh(json.loads(Path(args.export).read_text()), json.loads(Path(args.cache).read_text()), max_requests=args.max_requests, max_age_days=args.max_age_days)
    _atomic_json(args.cache, cache)
    print(json.dumps(diagnostics, indent=2))


if __name__ == "__main__":
    main()
