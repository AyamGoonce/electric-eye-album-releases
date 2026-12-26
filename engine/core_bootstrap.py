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
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID
from zoneinfo import ZoneInfo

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
DUMP_SOURCE = "MusicBrainz core data dumps"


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
    report = {"attempted": 0, "accepted": 0, "no_candidate": 0, "errors": 0,
              "error_causes": {}, "retry_causes": {}, "requests": 0, "retries": 0}
    calls = 0
    def cause(error):
        if isinstance(error, HTTPError):
            return "http_" + str(error.code)
        if isinstance(error, (TimeoutError,)) or isinstance(error, URLError) and isinstance(error.reason, TimeoutError):
            return "timeout"
        if isinstance(error, (ValueError, KeyError, TypeError, json.JSONDecodeError)):
            return "malformed_response"
        return "network_or_other"
    def get(url):
        nonlocal calls
        for attempt in range(2):
            if calls: pause(1.1 if not attempt else 3.0)
            calls += 1
            report["requests"] += 1
            try:
                return fetch(url)
            except (HTTPError, URLError, TimeoutError) as error:
                retryable = (isinstance(error, HTTPError) and (error.code == 429 or 500 <= error.code < 600)
                             or not isinstance(error, HTTPError) and (isinstance(error, TimeoutError) or isinstance(error.reason, TimeoutError)))
                if attempt or not retryable:
                    raise
                report["retries"] += 1
                category = cause(error)
                report["retry_causes"][category] = report["retry_causes"].get(category, 0) + 1
    for group_id in jobs:
        report["attempted"] += 1
        try:
            group = get("https://musicbrainz.org/ws/2/release-group/" + group_id + "?" + urlencode({"inc": "artist-credits+releases", "fmt": "json"}))
            linked = group.get("releases")
            if not isinstance(linked, list):
                raise ValueError("Missing linked releases")
            # Linked lookups are capped at 25. Below that limit the result is
            # complete; at the limit a browse request must prove completeness.
            releases = ({"release-count": len(linked), "releases": linked} if len(linked) < 25 else
                        get("https://musicbrainz.org/ws/2/release?" + urlencode({"release-group": group_id, "inc": "artist-credits", "limit": 100, "fmt": "json"})))
            row = candidate(group_id, group, releases, observed_at=now.isoformat(), today=now.astimezone(ZoneInfo("Europe/Paris")).date())
            if row:
                result["rows"].append(row); report["accepted"] += 1
            else:
                report["no_candidate"] += 1
        except Exception as error:
            # Do not publish exception bodies, source results, or credentials.
            result["status"] = "partial"
            report["errors"] += 1
            category = cause(error)
            report["error_causes"][category] = report["error_causes"].get(category, 0) + 1
    return result, report


def discover_ids(*, now=None, fetch=_fetch):
    """Use fresh-release results only as ephemeral MusicBrainz ID pointers.

    Titles, dates, provider tags and all other fields are discarded; every
    accepted fact is fetched independently from MusicBrainz core endpoints.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone aware")
    today = now.astimezone(ZoneInfo("Europe/Paris")).date()
    url = "https://api.listenbrainz.org/1/explore/fresh-releases/?" + urlencode({"release_date": today.isoformat(), "days": 90, "past": "false", "future": "true", "sort": "release_date"})
    rows = (fetch(url).get("payload") or {}).get("releases")
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError("Invalid discovery response")
    identifiers = []
    for row in rows:
        try:
            identifier = _uuid(row.get("release_group_mbid"))
        except (ValueError, TypeError, AttributeError):
            continue
        if identifier not in identifiers:
            identifiers.append(identifier)
    return identifiers


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", action="append", default=[], help="canonical MusicBrainz release-group ID; repeat")
    parser.add_argument("--discover", action="store_true", help="use ephemeral discovery pointers, then retrieve MusicBrainz core")
    parser.add_argument("--official", action="store_true", help="also collect approved official label announcements")
    parser.add_argument("--bulk-import", help="checksum-verified, CC0-only dump extraction")
    parser.add_argument("--cache-directory", help="retain validated prior runtime cache files")
    parser.add_argument("--budget", type=int, default=10)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--bundle-root", help="capture a core-only bundle with empty caches")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    if not args.group and not args.discover and not args.official and not args.bulk_import:
        parser.error("--group, --discover, --official or --bulk-import is required")
    with _lock(Path(args.checkpoint_root)):
        current = load_current(args.checkpoint_root)
        jobs = list(args.group)
        discovery_failed = False
        next_cursor = None
        if args.discover:
            try:
                found = discover_ids(now=now)
            except Exception:
                if current is None:
                    raise
                found, discovery_failed = [], True
            if found:
                # Persist only a numeric cursor, never discovery-provider rows.
                # Unlike a date-derived offset, multiple same-day batches
                # advance through the backlog instead of repeating it.
                prior = current["state"].get("core_discovery_cursor", 0) if current else 0
                if isinstance(prior, bool) or not isinstance(prior, int) or prior < 0:
                    raise ValueError("Invalid core discovery cursor")
                start = prior % len(found)
                jobs.extend(found[start:] + found[:start])
                has_known = current and any(row.get("provider") == SOURCE and row.get("release_group_id") for record in current["state"]["records"].values() for row in record["observations"].values())
                reserved = max(1, args.budget // 3) if has_known else 0
                next_cursor = (start + max(1, args.budget - reserved - len(args.group))) % len(found)
        if current and (args.discover or args.group):
            # Refresh a bounded share of retained IDs so postponements can
            # be observed even if discovery no longer lists them.
            known = sorted({row.get("release_group_id") for record in current["state"]["records"].values() for row in record["observations"].values() if row.get("provider") == SOURCE and row.get("release_group_id")})
            if known:
                offset = now.astimezone(ZoneInfo("Europe/Paris")).date().toordinal() % len(known)
                known = known[offset:] + known[:offset]
                slots = max(1, args.budget // 3)
                jobs = known[:slots] + jobs
        batch, report = collect(jobs, now=now, budget=args.budget)
        batches = {SOURCE: batch} if jobs or args.discover else {}
        if args.bulk_import:
            document = json.loads(Path(args.bulk_import).read_text())
            if document.get("status") != "complete" or not isinstance(document.get("rows"), list):
                raise ValueError("Invalid or incomplete bulk extraction")
            snapshot, checksum = document.get("snapshot"), document.get("archive_sha256")
            if (snapshot is None) != (checksum is None):
                raise ValueError("Incomplete dump provenance")
            if snapshot is not None:
                import re
                if not isinstance(snapshot, str) or not re.fullmatch(r"\d{8}-\d{6}", snapshot) or not isinstance(checksum, str) or not re.fullmatch(r"[a-f0-9]{64}", checksum):
                    raise ValueError("Invalid dump provenance")
            allowed_fields = {"source", "source_id", "release_group_id", "artist", "title", "date", "artist_ids", "release_type", "verification", "source_url"}
            rows = []
            for item in document["rows"]:
                if not isinstance(item, dict) or set(item) - allowed_fields or item.get("source") != DUMP_SOURCE:
                    raise ValueError("Uncleared dump field or source")
                gid = _uuid(item.get("release_group_id"))
                if item.get("source_id") != gid or item.get("source_url") != "https://musicbrainz.org/release-group/" + gid:
                    raise ValueError("Invalid dump identity")
                row = normalize_candidate(item, {"name": DUMP_SOURCE}, evidence_type="open_metadata", observed_at=now.isoformat())
                if snapshot is not None:
                    row.update(dump_snapshot=snapshot, dump_sha256=checksum)
                rows.append(row)
            batches[DUMP_SOURCE] = {"status": "complete", "rows": rows, "research": []}
            report["bulk"] = {"accepted": len(rows), "snapshot": document.get("snapshot")}
        if args.official:
            from engine.official_announcements import PROVIDER, collect as collect_official
            from engine.shadow_all import fetch
            official = collect_official(now=now.astimezone(ZoneInfo("Europe/Paris")), read=fetch, pause=sleep)
            batches[PROVIDER] = official
            report["official"] = {"checked": official.get("checked", 0), "accepted": len(official["rows"]), "status": official["status"]}
        if discovery_failed:
            batch["status"] = "partial"
        report["discovery_failed"] = discovery_failed
        if not any(item["rows"] for item in batches.values()) and current is None:
            raise SystemExit("No validated core candidates; no checkpoint was written")
        allowed = {SOURCE, DUMP_SOURCE, "Electric Eye Editorial", "Pure Noise"}
        if current and any(row.get("provider") not in allowed for record in current["state"]["records"].values() for row in record["observations"].values()):
            raise ValueError("Core bootstrap cannot replace an uncleared mixed-source checkpoint")
        if current and any(row.get("provider") == "Electric Eye Editorial" and row.get("evidence_type") != "manual_editorial" for record in current["state"]["records"].values() for row in record["observations"].values()):
            raise ValueError("Unverified editorial observation")
        if current and any(row.get("provider") == "Pure Noise" and row.get("evidence_type") != "official_announcement" for record in current["state"]["records"].values() for row in record["observations"].values()):
            raise ValueError("Unverified official observation")
        state = current["state"] if current else empty_state()
        state = reconcile_all(state, batches, now.isoformat())["state"]
        if next_cursor is not None:
            state["core_discovery_cursor"] = next_cursor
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
                    if args.cache_directory:
                        paths[name] = Path(args.cache_directory) / name
                    else:
                        paths[name] = Path(temp) / name
                        _atomic_json(paths[name], value)
                if args.cache_directory:
                    noise = Path(args.cache_directory) / "every-noise-cache.json"
                    if noise.is_file(): paths[noise.name] = noise
                bundle = capture(args.bundle_root, args.checkpoint_root, paths)
            report["bundle_generation"] = bundle["generation"]
    print(json.dumps({**report, "generation": manifest["generation"], "inventory": len(export["releases"])}, sort_keys=True))


if __name__ == "__main__":
    main()
