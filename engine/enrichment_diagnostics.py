"""Summarize public coverage and existing maintenance outcomes without new requests."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import urlsplit

from engine.identity import normalize


def report(rows, eye, apple, wiki, export=None):
    index = defaultdict(list)
    for item in eye.get("artists", []):
        if item.get("slug") and item.get("has_direct_articles"):
            for name in {normalize(x) for x in [item["name"], *item.get("aliases", []), *item.get("alternate_spellings", [])]}:
                index[name].append(item)
    found = {normalize(row["artist"]) for row in rows if normalize(row["artist"]) in index}
    eye_linked = {normalize(r["artist"]) for r in rows if urlsplit(r.get("artist_url") or "").hostname == "archive.electriceyerock.com"}
    counts = Counter()
    for row in rows:
        entry = (apple.get("records") or {}).get(row["id"], {})
        direct = (apple.get("direct_attempts") or {}).get(row["id"], {})
        failure = (apple.get("failures") or {}).get(row["id"], {})
        if row.get("album_url"):
            status = "verified"
        elif failure and not failure.get("status"):
            status = "temporarily_unavailable"
        else:
            raw = failure.get("status") or direct.get("status") or (entry.get("result") or {}).get("status")
            status = {"not_found": "no_exact_search_result", "absent": "no_search_results", "artist_unresolved": "identity_unresolved", "ambiguous": "ambiguous", "rejected": "conflicting_or_unsupported", "error": "temporarily_unavailable", "unsupported_edition_or_type": "deferred", "date_unresolved": "conflicting_or_unsupported"}.get(raw, "not_attempted" if not raw else "other_unresolved")
        counts[status] += 1
    queue = Counter(item.get("state", "unknown") for item in (wiki.get("maintenance") or {}).get("artists", {}).values())
    result = {"releases": len(rows), "distinct_artists": len({normalize(r["artist"]) for r in rows}),
            "index_present_artists": len(found), "index_linked_artists": len(found & eye_linked),
            "index_unlinked_artists": sorted(found - eye_linked),
            "coverage": {key: sum(bool(r.get(field)) for r in rows) for key, field in (("genres", "genres"), ("artist_links", "artist_url"), ("album_links", "album_url"), ("artwork", "artwork_url"))},
            "apple_album_outcomes": dict(sorted(counts.items())),
            "genre_queue_all_cached_artists": dict(sorted(queue.items()))}
    if export is not None:
        by_id = {r['id']: r for r in export['releases']}
        artists = defaultdict(list)
        for row in rows:
            record = by_id.get(row['id']) or {}
            ids = record.get('artist_ids') or []
            key = ('id', ids[0]) if len(ids) == 1 else ('unresolved', normalize(row['artist']))
            artists[key].append(row)
        outcomes = Counter()
        for (kind, identifier), releases in artists.items():
            if any(row.get('artist_url') for row in releases):
                state = 'linked'
            elif kind == 'unresolved':
                state = 'identity_unresolved'
            else:
                attempt = (apple.get('artist_attempts') or {}).get(identifier, {})
                discography = (apple.get('wikidata_discography_attempts') or {}).get(identifier, {})
                raw = attempt.get('status')
                state = {'not_found':'no_exact_search_result', 'ambiguous':'ambiguous',
                         'insufficient_evidence':'insufficient_evidence', 'error':'temporarily_unavailable',
                         'verified':'verified_not_projected'}.get(raw, 'insufficient_discography' if discography else 'not_attempted')
            outcomes[state] += 1
        result['artist_identity_outcomes'] = dict(sorted(outcomes.items()))
        result['artist_identity_total'] = len(artists)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", required=True)
    parser.add_argument("--eye", required=True)
    parser.add_argument("--apple", required=True)
    parser.add_argument("--wiki", required=True)
    parser.add_argument("--export", help="validated private export for distinct identity diagnostics")
    args = parser.parse_args()
    from hashlib import sha256
    root = Path(args.preview)
    pointer = json.loads((root / "current.json").read_bytes())
    name = pointer["asset"]
    if name != "releases-" + pointer["sha256"] + ".json":
        raise ValueError("Invalid asset pointer")
    raw = (root / name).read_bytes()
    if sha256(raw).hexdigest() != pointer["sha256"]:
        raise ValueError("Preview checksum mismatch")
    data = json.loads(raw)
    export = None
    if args.export:
        from engine.export import validate_export
        export = validate_export(json.loads(Path(args.export).read_bytes()))
    print(json.dumps(report(data["releases"], *(json.loads(Path(p).read_bytes()) for p in (args.eye, args.apple, args.wiki)), export=export), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
