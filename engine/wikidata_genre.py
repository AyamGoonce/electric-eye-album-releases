"""Bounded, persistent Wikidata artist genres keyed by MusicBrainz ID."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID

from engine.genres import STYLE_MAP, normalize
from engine.metadata_refresh import USER_AGENT, _atomic_json
from engine.genre_cache import VARIOUS_ARTISTS
from engine.wikidata_evidence import style_label


def parse(payload, identifiers):
    requested = set(identifiers)
    groups = {identifier: {} for identifier in requested}
    for row in payload["results"]["bindings"]:
        identifier = row["mbid"]["value"]
        entity = row["artist"]["value"]
        if identifier not in requested or not re.fullmatch(r"https?://www\.wikidata\.org/entity/Q[1-9][0-9]*", entity):
            raise ValueError("Invalid Wikidata artist result")
        labels = groups[identifier].setdefault(entity, set())
        genre = row.get("genreLabel", {}).get("value")
        # Preserve unknown styles: taxonomy evolves independently of retrieval.
        # Only exact mapped labels are eligible for public classification.
        if isinstance(genre, str) and genre.strip() and len(genre) <= 200:
            labels.add(genre.strip())
    result = {}
    for identifier, entities in groups.items():
        if len(entities) == 1:
            entity, labels = next(iter(entities.items()))
            result[identifier] = {"status": "matched", "entity": entity.replace("http://", "https://"), "labels": sorted(labels), "labels_complete": True}
        else:
            result[identifier] = {"status": "ambiguous" if entities else "not_found", "entity": None, "labels": []}
    return result


def refresh(releases, cache, *, batch_size=5, now=None, fetch=None):
    if not isinstance(cache, dict) or cache.get("schema_version") != 1 or not isinstance(cache.get("artists"), dict):
        raise ValueError("Invalid Wikidata genre cache")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 50:
        raise ValueError("Invalid Wikidata batch size")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Timestamp must be timezone-aware")
    ids = set()
    dates = {}
    for row in releases:
        artists = row.get("artist_ids") or []
        if len(artists) == 1:
            try:
                if str(UUID(artists[0])) == artists[0] and artists[0] != VARIOUS_ARTISTS:
                    ids.add(artists[0])
                    candidates = [value for value in (row.get("verified_date"), *(row.get("candidate_dates") or []))
                                  if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)]
                    if candidates:
                        dates[artists[0]] = min(dates.get(artists[0], "9999-99-99"), *candidates)
            except (ValueError, TypeError, AttributeError):
                pass
    def due(identifier):
        try:
            entry = cache["artists"][identifier]
            # Old versions discarded unmapped labels. Revisit only empty
            # matched entries once; preserve all successful existing evidence.
            if entry.get("status") == "matched" and not entry.get("labels") and not entry.get("labels_complete"):
                return True
            age = now - datetime.fromisoformat(cache["artists"][identifier]["checked_at"])
            return age < timedelta(0) or age >= timedelta(days=30)
        except (KeyError, ValueError, TypeError):
            return True
    jobs = sorted((identifier for identifier in ids if due(identifier)),
                  key=lambda identifier: (cache["artists"].get(identifier, {}).get("checked_at", ""), dates.get(identifier, "9999-99-99"), identifier))[:batch_size]
    if not jobs:
        return cache, {"requested_artists": 0, "matched_genres": 0}
    values = " ".join('"' + identifier + '"' for identifier in jobs)
    query = ('SELECT ?mbid ?artist ?genreLabel WHERE { VALUES ?mbid { ' + values +
             ' } ?artist wdt:P434 ?mbid. OPTIONAL { ?artist wdt:P136 ?genre. } '
             'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }')
    url = "https://query.wikidata.org/sparql?" + urlencode({"query": query, "format": "json"})
    def network(url):
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"}), timeout=30) as response:
            data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise ValueError("Wikidata response too large")
            return json.loads(data)
    parsed = parse((fetch or network)(url), jobs)
    result = {**cache, "artists": dict(cache["artists"])}
    for identifier, entry in parsed.items():
        result["artists"][identifier] = {**entry, "checked_at": now.isoformat()}
    return result, {"requested_artists": len(jobs), "matched_genres": sum(any(normalize(style_label(label)) in STYLE_MAP for label in entry["labels"]) for entry in parsed.values()),
                    "unmapped_styles": sorted({label for entry in parsed.values() for label in entry["labels"] if normalize(style_label(label)) not in STYLE_MAP})}


def main():
    from hashlib import sha256
    from engine.export import validate_export
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--eligible-preview", required=True)
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--batches", type=int, default=1)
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
    export = validate_export(json.loads(Path(args.export).read_text()))
    path = Path(args.cache)
    cache = json.loads(path.read_text()) if path.exists() else {"schema_version": 1, "artists": {}}
    if not 1 <= args.batches <= 3:
        parser.error("--batches must be between 1 and 3")
    releases = [row for row in export["releases"] if row["id"] in eligible]
    for batch in range(args.batches):
        try:
            result, report = refresh(releases, cache, batch_size=args.batch_size)
        except Exception as exc:
            # A provider outage must not poison the cache or block retained data.
            print(json.dumps({"status": "failed", "error": type(exc).__name__ + ": " + str(exc)}))
            return
        _atomic_json(path, result)
        cache = result
        print(json.dumps(report, sort_keys=True))
        if not report["requested_artists"]:
            break
        if batch + 1 < args.batches:
            from time import sleep
            sleep(2)


if __name__ == "__main__":
    main()
