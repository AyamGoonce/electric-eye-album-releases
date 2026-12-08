"""Build a minimal launch checkpoint from independently fetched MusicBrainz core facts.

Input group IDs are discovery pointers only. No source titles, dates, tags or
other discovery-provider content are retained. The API's release-event dates,
not release-group first-release-date, are the date evidence.
"""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID

from engine.adapters import normalize_candidate
from engine.checkpoint import create_checkpoint, load_current
from engine.editorial import load_policy
from engine.enrichment import enrich_state
from engine.export import build_export
from engine.identity import normalize
from engine.inventory import empty_state, reconcile_all
from engine.metadata_refresh import USER_AGENT
from engine.publication import _lock

SOURCE = "MusicBrainz core release events"


def _uuid(value):
    result = str(UUID(value))
    if result != value:
        raise ValueError("Invalid canonical MusicBrainz ID")
    return result


def _credits(value):
    if not isinstance(value, list) or not value:
        raise ValueError("Missing artist credits")
    ids, names = [], []
    for credit in value:
        artist = credit.get("artist") or {}
        ids.append(_uuid(artist.get("id")))
        name = credit.get("name") or artist.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Missing artist name")
        names.append(name + (credit.get("joinphrase") or ""))
    return ids, "".join(names).strip()


def candidate(group_id, group, releases, *, observed_at, today, horizon=180):
    """Return a conservative album candidate or None; never infer missing dates."""
    group_id = _uuid(group_id)
    if group.get("id") != group_id:
        raise ValueError("Release-group identity mismatch")
    if not isinstance(group.get("secondary-types"), list):
        raise ValueError("Missing release-group secondary types")
    if group.get("primary-type") != "Album" or group["secondary-types"]:
        return None
    title = group.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Missing release-group title")
    ids, artist = _credits(group.get("artist-credit"))
    rows = releases.get("releases")
    count = releases.get("release-count")
    if not isinstance(rows, list) or isinstance(count, bool) or not isinstance(count, int) or count < len(rows):
        raise ValueError("Invalid release browse response")
    # A truncated browse cannot prove that the selected date is the earliest
    # eligible event, so do not silently substitute an incomplete edition set.
    if count != len(rows):
        return None
    dates = set()
    for release in rows:
        if release.get("status") != "Official" or normalize(release.get("title") or "") != normalize(title):
            continue
        release_ids, _ = _credits(release.get("artist-credit"))
        if release_ids != ids:
            continue
        _uuid(release.get("id"))
        events = release.get("release-events")
        if not isinstance(events, list):
            raise ValueError("Missing explicit release events")
        for event in events:
            value = event.get("date")
            if not value:
                continue
            if not isinstance(value, str) or len(value) != 10:
                # An incomplete event might be earlier than the full date.
                return None
            try:
                parsed = date.fromisoformat(value)
            except ValueError:
                continue
            if parsed.isoformat() == value:
                dates.add(value)
    if not dates:
        return None
    earliest = date.fromisoformat(min(dates))
    if not today <= earliest <= today + timedelta(days=horizon):
        return None
    return normalize_candidate({"source_id": group_id, "release_group_id": group_id,
        "artist": artist, "artist_ids": ids, "title": title, "date": min(dates),
        "release_type": "album", "source_url": "https://musicbrainz.org/release-group/" + group_id},
        {"name": SOURCE}, evidence_type="open_metadata", observed_at=observed_at)


def _fetch(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}), timeout=20) as response:
        body = response.read(2_000_001)
        if len(body) > 2_000_000:
            raise ValueError("MusicBrainz response too large")
        return json.loads(body)


def collect(group_ids, *, now=None, budget=10, fetch=_fetch, pause=sleep):
    if isinstance(budget, bool) or not isinstance(budget, int) or not 1 <= budget <= 50:
        raise ValueError("Invalid group budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone aware")
    jobs = list(dict.fromkeys(_uuid(x) for x in group_ids))[:budget]
    result = {"status": "complete", "rows": [], "research": []}
    report = {"attempted": 0, "accepted": 0, "no_candidate": 0, "errors": 0}
    calls = 0
    def get(url):
        nonlocal calls
        if calls: pause(1.1)
        calls += 1
        return fetch(url)
    for group_id in jobs:
        report["attempted"] += 1
        try:
            group = get("https://musicbrainz.org/ws/2/release-group/" + group_id + "?" + urlencode({"inc": "artist-credits", "fmt": "json"}))
            releases = get("https://musicbrainz.org/ws/2/release?" + urlencode({"release-group": group_id, "inc": "artist-credits", "limit": 100, "fmt": "json"}))
            row = candidate(group_id, group, releases, observed_at=now.isoformat(), today=now.date())
            if row:
                result["rows"].append(row); report["accepted"] += 1
            else:
                report["no_candidate"] += 1
        except Exception:
            # Do not publish exception bodies, source results, or credentials.
            result["status"] = "partial"
            report["errors"] += 1
    return result, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", action="append", required=True, help="canonical MusicBrainz release-group ID; repeat")
    parser.add_argument("--budget", type=int, default=10)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--bundle-root", help="capture a core-only bundle with empty caches")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    batch, report = collect(args.group, now=now, budget=args.budget)
    with _lock(Path(args.checkpoint_root)):
        current = load_current(args.checkpoint_root)
        if not batch["rows"] and current is None:
            raise SystemExit("No validated core candidates; no checkpoint was written")
        if current and any(row.get("provider") != SOURCE for record in current["state"]["records"].values() for row in record["observations"].values()):
            raise ValueError("Core bootstrap cannot replace a mixed-source checkpoint")
        state = current["state"] if current else empty_state()
        state = reconcile_all(state, {SOURCE: batch}, now.isoformat())["state"]
        state = enrich_state(state, [], policy=load_policy("data/editorial_policy.json"), wikidata_cache={})
        export = build_export(state, generated_at=now.isoformat())
        manifest = create_checkpoint(args.checkpoint_root, state, export)
        if args.bundle_root:
            from engine.metadata_refresh import _atomic_json
            from engine.runtime_bundle import capture
            empty = {"genre-cache.json": {"schema_version": 1, "artists": {}, "release_groups": {}},
                     "genre-queue.json": {"schema_version": 1, "jobs": {}},
                     "release-metadata-cache.json": {"schema_version": 1, "records": {}, "release_groups": {}, "wikidata": {}},
                     "electric-eye-cache.json": {"schema_version": 1, "artists": []},
                     "apple-cache.json": {"schema_version": 1, "records": {}},
                     "wikidata-genre-cache.json": {"schema_version": 1, "artists": {}}}
            with TemporaryDirectory(prefix="ee-core-caches-") as temp:
                paths = {}
                for name, value in empty.items():
                    paths[name] = Path(temp) / name
                    _atomic_json(paths[name], value)
                bundle = capture(args.bundle_root, args.checkpoint_root, paths)
            report["bundle_generation"] = bundle["generation"]
    print(json.dumps({**report, "generation": manifest["generation"], "inventory": len(export["releases"])}, sort_keys=True))


if __name__ == "__main__":
    main()
