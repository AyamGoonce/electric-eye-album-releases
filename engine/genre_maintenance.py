"""Persistent, bounded artist-genre maintenance independent of discovery."""
import argparse
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from uuid import UUID

from engine.genre_cache import VARIOUS_ARTISTS
from engine.genres import STYLE_MAP, normalize
from engine.metadata_refresh import _atomic_json
from engine.wikidata_genre import refresh
from engine.wikidata_evidence import style_label


def maintain(releases, cache, *, budget=20, now=None, fetch=None):
    from engine.runtime_bundle import validate_wikidata_cache
    validate_wikidata_cache(cache)
    if not isinstance(budget, int) or isinstance(budget, bool) or not 1 <= budget <= 50:
        raise ValueError("Invalid artist budget")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    result = deepcopy(cache)
    queue = result.setdefault("maintenance", {"schema_version": 1, "artists": {}})
    validate_queue(queue)
    jobs = queue["artists"]
    current = {}
    for row in releases:
        ids = row.get("artist_ids") or []
        if len(ids) != 1 or ids[0] == VARIOUS_ARTISTS:
            continue
        try:
            if str(UUID(ids[0])) != ids[0]:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        current.setdefault(ids[0], []).append(row)
    for identifier, rows in current.items():
        dates = [d for row in rows for d in (row.get("candidate_dates") or []) if isinstance(d, str)]
        if identifier not in jobs:
            initial = {"state": "pending", "due_at": now.isoformat(), "attempts": 0, "updated_at": now.isoformat()}
            cached = result.get("artists", {}).get(identifier)
            if cached and not (cached.get("status") == "matched" and not cached.get("labels") and not cached.get("labels_complete")):
                try:
                    checked = datetime.fromisoformat(cached["checked_at"])
                    if checked.tzinfo is None or checked > now:
                        raise ValueError
                    initial["state"] = "resolved" if cached.get("status") == "matched" and any(normalize(style_label(x)) in STYLE_MAP for x in cached.get("labels", [])) else "unresolved"
                    initial["checked_at"] = checked.isoformat()
                    initial["due_at"] = (checked + timedelta(days=30)).isoformat()
                except (KeyError, ValueError, TypeError):
                    pass
            jobs[identifier] = initial
        entry = jobs[identifier]
        cached = result.get("artists", {}).get(identifier, {})
        if (entry["state"] == "unresolved" and cached.get("status") == "matched" and
                any(normalize(style_label(x)) in STYLE_MAP for x in cached.get("labels", []))):
            entry.update(state="resolved", updated_at=now.isoformat())
        earliest = min(dates, default="9999-12-31")
        if entry.get("release_date") != earliest:
            entry["release_date"] = earliest
            entry["updated_at"] = now.isoformat()
    due = []
    for identifier in current:
        entry = jobs[identifier]
        try:
            when = datetime.fromisoformat(entry["due_at"])
            if when.tzinfo is None or entry["state"] not in {"pending", "resolved", "unresolved", "error"}:
                raise ValueError
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError("Invalid genre maintenance entry") from exc
        if when <= now:
            due.append(identifier)
    # Oldest due work goes first. Dates break ties without allowing an endless
    # stream of newly discovered artists to starve previously deferred work.
    due.sort(key=lambda i: (jobs[i]["due_at"], jobs[i]["release_date"], i))
    selected = due[:budget]
    if not selected:
        return result, {"requested": 0, "pending": len(due), "states": _states(jobs, current)}
    # Existing successful cache entries are accounted for without a request;
    # refresh's own freshness check is the authoritative retrieval policy.
    rows = [current[i][0] for i in selected]
    failure = None
    try:
        updated, report = refresh(rows, result, batch_size=budget, now=now, fetch=fetch)
        result = updated
        jobs = result["maintenance"]["artists"]
        for identifier in selected:
            artist = result["artists"].get(identifier, {})
            labels = artist.get("labels") or []
            state = "resolved" if artist.get("status") == "matched" and any(normalize(style_label(x)) in STYLE_MAP for x in labels) else "unresolved"
            jobs[identifier].update(state=state, checked_at=now.isoformat(), attempts=0,
                                    updated_at=now.isoformat(), due_at=(now + timedelta(days=30)).isoformat())
        requested = report["requested_artists"]
    except Exception as exc:
        # Provider outages do not overwrite known evidence or lose queue state.
        requested = len(selected)
        failure = type(exc).__name__
        for identifier in selected:
            entry = jobs[identifier]
            attempts = min(entry.get("attempts", 0) + 1, 8)
            entry.update(state="error", attempts=attempts, checked_at=now.isoformat(),
                         updated_at=now.isoformat(), due_at=(now + timedelta(minutes=min(60 * 2 ** (attempts - 1), 1440))).isoformat())
    return result, {"requested": requested, "pending": max(0, len(due) - len(selected)), "states": _states(jobs, current), "failure": failure}


def _states(jobs, current):
    from collections import Counter
    return dict(sorted(Counter(jobs[i]["state"] for i in current).items()))


def validate_queue(queue):
    if not isinstance(queue, dict) or set(queue) != {"schema_version", "artists"} or queue["schema_version"] != 1 or not isinstance(queue["artists"], dict):
        raise ValueError("Invalid genre maintenance queue")
    for identifier, entry in queue["artists"].items():
        try:
            if str(UUID(identifier)) != identifier or not isinstance(entry, dict):
                raise ValueError
            if entry.get("state") not in {"pending", "resolved", "unresolved", "error"}:
                raise ValueError
            if isinstance(entry.get("attempts"), bool) or not isinstance(entry.get("attempts"), int) or not 0 <= entry["attempts"] <= 8:
                raise ValueError
            for field in ("due_at", "updated_at"):
                if datetime.fromisoformat(entry[field]).tzinfo is None:
                    raise ValueError
            if entry.get("checked_at") and datetime.fromisoformat(entry["checked_at"]).tzinfo is None:
                raise ValueError
            if not isinstance(entry.get("release_date"), str):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid genre maintenance entry") from exc
    return queue


def main():
    from engine.export import validate_export
    from hashlib import sha256
    import re
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--eligible-preview")
    parser.add_argument("--budget", type=int, default=20)
    parser.add_argument("--historical-budget", type=int, default=0, help="CC0 historical artist-album genre budget")
    parser.add_argument("--discogs-index", help="validated selective CC0 Discogs master index")
    parser.add_argument("--discogs-budget", type=int, default=0)
    parser.add_argument("--discogs-core-budget", type=int, default=0)
    parser.add_argument("--discogs-wikidata-budget", type=int, default=0)
    parser.add_argument("--dbpedia-budget", type=int, default=0)
    parser.add_argument("--dbpedia-album-budget", type=int, default=0)
    parser.add_argument("--emk-budget", type=int, default=0)
    parser.add_argument("--acousticbrainz-budget", type=int, default=0)
    parser.add_argument("--every-noise-cache", help="separate private cache, only after retention approval")
    parser.add_argument("--every-noise-budget", type=int, default=0)
    parser.add_argument("--every-noise-retention-reviewed", action="store_true", help="attest source-specific private retention approval")
    parser.add_argument("--wikipedia-reviewed-identities")
    parser.add_argument("--wikipedia-identity-budget", type=int, default=0)
    parser.add_argument("--wikipedia-facts-budget", type=int, default=0)
    parser.add_argument("--wikipedia-album-facts-budget", type=int, default=0)
    parser.add_argument("--wikipedia-budget", type=int, default=0,
                        help="optional research-only Wikipedia artist budget (0 disables)")
    parser.add_argument("--itunes-budget", type=int, default=0,
                        help="optional research-only iTunes artist budget (0 disables)")
    parser.add_argument("--apple-cache", help="private Apple cache; retention approval required")
    parser.add_argument("--allow-itunes-research-retention", action="store_true",
                        help="attest that this private research cache may be retained")
    args = parser.parse_args()
    export = validate_export(json.loads(Path(args.export).read_text()))
    if args.eligible_preview:
        root = Path(args.eligible_preview)
        pointer = json.loads((root / "current.json").read_text())
        asset = pointer.get("asset", "")
        if not re.fullmatch(r"releases-[0-9a-f]{64}\.json", asset):
            raise ValueError("Invalid preview asset")
        data = (root / asset).read_bytes()
        if sha256(data).hexdigest() != pointer.get("sha256"):
            raise ValueError("Preview checksum mismatch")
        public_rows = json.loads(data)["releases"]
        eligible = {row["id"] for row in public_rows}
        unclassified = {row["id"] for row in public_rows if not row.get("genres")}
    else:
        eligible = {row["id"] for row in export["releases"] if row.get("status") == "candidate"}
        unclassified = eligible
    path = Path(args.cache)
    cache = json.loads(path.read_text()) if path.exists() else {"schema_version": 1, "artists": {}}
    updated, report = maintain([row for row in export["releases"] if row["id"] in eligible], cache, budget=args.budget)
    if args.historical_budget:
        from engine.wikidata_historical_genres import refresh as historical_refresh
        updated, report["historical"] = historical_refresh(
            [row for row in export["releases"] if row["id"] in eligible], updated, budget=args.historical_budget)
    if args.wikipedia_reviewed_identities:
        from engine.wikipedia_genre import validate_reviewed_identities
        reviewed = validate_reviewed_identities(json.loads(Path(args.wikipedia_reviewed_identities).read_text()))
        updated["wikipedia_reviewed_identities"] = reviewed["records"]
    factual_apple = json.loads(Path(args.apple_cache).read_text()) if args.apple_cache else None
    if args.wikipedia_identity_budget:
        if factual_apple is None: parser.error("--wikipedia-identity-budget requires --apple-cache")
        from engine.wikipedia_genre import refresh_apple_identities
        updated, report["wikipedia_identity"] = refresh_apple_identities(
            [row for row in export["releases"] if row["id"] in unclassified], updated, factual_apple, budget=args.wikipedia_identity_budget)
    if args.wikipedia_facts_budget:
        from engine.wikipedia_genre import refresh_facts
        updated, report["wikipedia_facts"] = refresh_facts(
            [row for row in export["releases"] if row["id"] in unclassified], updated, apple_cache=factual_apple, budget=args.wikipedia_facts_budget)
    if args.wikipedia_album_facts_budget:
        from engine.wikipedia_genre import refresh_album_facts
        updated, report["wikipedia_album_facts"] = refresh_album_facts(
            [row for row in export["releases"] if row["id"] in unclassified], updated, apple_cache=factual_apple, budget=args.wikipedia_album_facts_budget)
    if args.every_noise_budget:
        if not args.every_noise_cache or not args.every_noise_retention_reviewed:
            parser.error("Every Noise requires a separate private cache and retention approval")
        source_path = Path(args.every_noise_cache).resolve()
        if source_path.is_relative_to(Path(__file__).resolve().parent.parent):
            parser.error("Every Noise cache cannot be stored in the repository")
        from engine.every_noise import maintain as every_noise_maintain
        try:
            source_cache = json.loads(source_path.read_text()) if source_path.exists() else {"schema_version":1,"artists":{}}
            source_cache, report["every_noise"] = every_noise_maintain(
                [row for row in export["releases"] if row["id"] in unclassified], updated, source_cache,
                apple=factual_apple, enabled=True, budget=args.every_noise_budget)
            _atomic_json(source_path, source_cache)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            report["every_noise"] = {"failure":type(exc).__name__}
    if args.acousticbrainz_budget:
        try:
            from engine.acousticbrainz_genre import refresh as acoustic_refresh
            updated,report['acousticbrainz']=acoustic_refresh([row for row in export['releases'] if row['id'] in unclassified],updated,budget=args.acousticbrainz_budget)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            report['acousticbrainz']={'failure':type(exc).__name__,'requests':0}
    for source, source_budget in (('dbpedia_album',args.dbpedia_album_budget),('dbpedia',args.dbpedia_budget),('emk',args.emk_budget)):
        if source_budget:
            try:
                from engine.open_genre_sources import refresh as refresh_open_genres
                updated, report[source] = refresh_open_genres(
                    [row for row in export['releases'] if row['id'] in unclassified], updated, source,
                    apple=factual_apple, budget=source_budget)
            except (OSError,ValueError,TypeError,KeyError) as exc:
                report[source]={'failure':type(exc).__name__,'requests':0}
    if args.discogs_budget:
        if factual_apple is None or not args.discogs_index: parser.error("--discogs-budget requires --apple-cache and --discogs-index")
        from engine.discogs_maintenance import refresh as discogs_refresh
        try:
            index = json.loads(Path(args.discogs_index).read_text())
            updated, report["discogs"] = discogs_refresh(
                [row for row in export["releases"] if row["id"] in unclassified], updated, factual_apple, index, budget=args.discogs_budget)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            # Keep the previously validated genre cache and allow unrelated enrichment.
            report["discogs"] = {"failure": type(exc).__name__, "requests": 0, "matched": 0}
    if args.discogs_wikidata_budget:
        if not args.discogs_index: parser.error("--discogs-wikidata-budget requires --discogs-index")
        try:
            from engine.discogs_maintenance import refresh_wikidata
            index = json.loads(Path(args.discogs_index).read_text())
            updated, report["discogs_wikidata"] = refresh_wikidata(
                [row for row in export["releases"] if row["id"] in unclassified], updated, index, apple_cache=factual_apple, budget=args.discogs_wikidata_budget)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            report["discogs_wikidata"] = {"failure": type(exc).__name__, "requests": 0, "matched": 0}
    if args.discogs_core_budget:
        if not args.discogs_index: parser.error("--discogs-core-budget requires --discogs-index")
        try:
            from engine.discogs_maintenance import refresh_core
            index = json.loads(Path(args.discogs_index).read_text())
            updated, report["discogs_core"] = refresh_core(
                [row for row in export["releases"] if row["id"] in unclassified], updated, index, budget=args.discogs_core_budget)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            report["discogs_core"] = {"failure": type(exc).__name__, "requests": 0, "matched": 0}
    if args.wikipedia_budget:
        from engine.wikipedia_genre import refresh as wikipedia_refresh
        updated, report["wikipedia"] = wikipedia_refresh(
            [row for row in export["releases"] if row["id"] in eligible], updated, budget=args.wikipedia_budget)
    if args.itunes_budget:
        if not args.apple_cache or not args.allow_itunes_research_retention:
            parser.error("--itunes-budget requires --apple-cache and explicit retention attestation")
        from engine.itunes_genre import refresh as itunes_refresh
        apple_path = Path(args.apple_cache)
        apple = json.loads(apple_path.read_text())
        apple, report["itunes"] = itunes_refresh(
            [row for row in export["releases"] if row["id"] in eligible], apple, updated, budget=args.itunes_budget)
        _atomic_json(apple_path, apple)
    _atomic_json(path, updated)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
