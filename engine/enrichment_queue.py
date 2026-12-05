"""Persistent, bounded MusicBrainz genre lookup queue with negative caching."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from time import sleep
from zoneinfo import ZoneInfo

from engine.genre_cache import VARIOUS_ARTISTS, refresh, validate_cache
from engine.metadata_refresh import _atomic_json


def _time(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("Queue timestamps must be timezone-aware")
    return result


def empty_queue():
    return {"schema_version": 1, "jobs": {}}


def sync(export, queue, now, *, cache=None):
    """Add identifiers once and retain their retry history across runs."""
    paris_date = _time(now).astimezone(ZoneInfo("Europe/Paris")).date()
    if not isinstance(queue, dict) or set(queue) != {"schema_version", "jobs"} or queue["schema_version"] != 1 or not isinstance(queue["jobs"], dict):
        raise ValueError("Invalid enrichment queue")
    result = deepcopy(queue)
    if cache is not None:
        validate_cache(cache)
    for job in result["jobs"].values():
        job["active"] = False
        job["earliest_date"] = None
    for row in export["releases"]:
        identifiers = []
        if row.get("release_group_id"):
            identifiers.append(("release_groups", row["release_group_id"]))
        artist_ids = row.get("artist_ids") or []
        if len(artist_ids) == 1 and artist_ids[0] != VARIOUS_ARTISTS:
            identifiers.append(("artists", artist_ids[0]))
        dates = [d for d in row.get("candidate_dates", []) if d >= paris_date.isoformat()]
        for kind, identifier in identifiers:
            key = kind + ":" + identifier
            job = result["jobs"].setdefault(key, {"kind": kind, "identifier": identifier,
                "next_attempt": now, "last_attempt": None, "attempts": 0,
                "consecutive_failures": 0, "status": "pending", "earliest_date": None,
                "active": True, "last_error": None})
            job["active"] = True
            if cache is not None and job["attempts"] == 0 and identifier in cache[kind]:
                entry = cache[kind][identifier]
                job["status"] = "resolved" if entry["genres"] else "negative"
                job["next_attempt"] = (_time(entry["retrieved_at"]) + timedelta(days=90 if entry["genres"] else 30)).isoformat(timespec="seconds")
            if dates:
                earliest = min(dates)
                if not job["earliest_date"] or earliest < job["earliest_date"]:
                    job["earliest_date"] = earliest
    if cache is not None:
        for job in result["jobs"].values():
            if job["active"] and job["status"] == "negative" and job["attempts"] == 0 and job["earliest_date"]:
                days_until = (datetime.fromisoformat(job["earliest_date"]).date() - paris_date).days
                if 0 <= days_until <= 30:
                    cached = cache[job["kind"]][job["identifier"]]
                    job["next_attempt"] = (_time(cached["retrieved_at"]) + timedelta(days=7)).isoformat(timespec="seconds")
    validate(result)
    return result


def validate(queue):
    if not isinstance(queue, dict) or set(queue) != {"schema_version", "jobs"} or queue["schema_version"] != 1 or not isinstance(queue["jobs"], dict):
        raise ValueError("Invalid enrichment queue")
    fields = {"kind", "identifier", "next_attempt", "last_attempt", "attempts", "consecutive_failures", "status", "earliest_date", "active", "last_error"}
    for key, job in queue["jobs"].items():
        if (not isinstance(job, dict) or set(job) != fields or job["kind"] not in {"artists", "release_groups"} or key != job["kind"] + ":" + str(job["identifier"]) or job["status"] not in {"pending", "resolved", "negative", "failed"}):
            raise ValueError("Invalid enrichment queue job")
        if not isinstance(job["active"], bool):
            raise ValueError("Invalid enrichment queue activity")
        if job["last_error"] is not None and not isinstance(job["last_error"], str):
            raise ValueError("Invalid enrichment queue error")
        _time(job["next_attempt"])
        if job["last_attempt"] is not None:
            _time(job["last_attempt"])
        for name in ("attempts", "consecutive_failures"):
            if isinstance(job[name], bool) or not isinstance(job[name], int) or job[name] < 0:
                raise ValueError("Invalid enrichment queue attempts")
        if job["earliest_date"] is not None:
            from datetime import date
            if date.fromisoformat(job["earliest_date"]).isoformat() != job["earliest_date"]:
                raise ValueError("Invalid queue release date")
    return queue


def process(queue, cache, *, now, budget=25, fetch=None, pause=sleep, persist=None):
    """Process due jobs, checkpointing each result if a persistence hook is supplied."""
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 100:
        raise ValueError("Invalid request budget")
    current_time = _time(now)
    jobs = deepcopy(validate(queue))
    cache = deepcopy(validate_cache(cache))
    due = sorted((job for job in jobs["jobs"].values() if job["active"] and _time(job["next_attempt"]) <= current_time),
                 key=lambda job: (job["next_attempt"], job["earliest_date"] or "9999-12-31", job["kind"], job["identifier"]))[:budget]
    report = {"attempted": 0, "resolved": 0, "negative": 0, "failed": 0}
    for index, job in enumerate(due):
        if index:
            pause(1.1)
        kind, identifier = job["kind"], job["identifier"]
        minimal = {"releases": [{"release_group_id": identifier if kind == "release_groups" else None,
                                  "artist_ids": [identifier] if kind == "artists" else []}]}
        fetched, diagnostics = refresh(minimal, {"schema_version": 1, "release_groups": {}, "artists": {}},
                                       max_requests=1, fetch=fetch, pause=lambda _: None, retrieved_at=now)
        job["attempts"] += 1
        job["last_attempt"] = now
        report["attempted"] += 1
        if diagnostics["failed"]:
            job["status"] = "failed"
            job["last_error"] = diagnostics["failed"][0]["error"]
            job["consecutive_failures"] += 1
            delay = timedelta(hours=min(168, 2 ** min(job["consecutive_failures"] - 1, 8)))
            report["failed"] += 1
        else:
            entry = fetched[kind][identifier]
            cache[kind][identifier] = entry
            job["consecutive_failures"] = 0
            job["last_error"] = None
            job["status"] = "resolved" if entry["genres"] else "negative"
            report[job["status"]] += 1
            days_until = (datetime.fromisoformat(job["earliest_date"]).date() - current_time.astimezone(ZoneInfo("Europe/Paris")).date()).days if job["earliest_date"] else 999
            delay = timedelta(days=90 if entry["genres"] else 7 if 0 <= days_until <= 30 else 30)
        job["next_attempt"] = (current_time + delay).isoformat(timespec="seconds")
        if persist:
            persist(jobs, cache)
    report["due_remaining"] = sum(job["active"] and _time(job["next_attempt"]) <= current_time for job in jobs["jobs"].values())
    return jobs, cache, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--queue", required=True)
    parser.add_argument("--cache", default="data/genre_cache.json")
    parser.add_argument("--budget", type=int, default=25)
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path = Path(args.queue)
    queue = json.loads(path.read_text()) if path.exists() else empty_queue()
    cache = json.loads(Path(args.cache).read_text())
    queue = sync(json.loads(Path(args.export).read_text()), queue, now, cache=cache)
    _atomic_json(path, queue)
    def persist(q, c):
        _atomic_json(args.cache, c)
        _atomic_json(path, q)
    _, _, report = process(queue, cache, now=now, budget=args.budget, persist=persist)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
