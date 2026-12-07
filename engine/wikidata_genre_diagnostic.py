"""Summarize cached artist-genre gaps without provider requests or name matching."""
import argparse
from collections import Counter
import json
from pathlib import Path

from engine.genre_cache import VARIOUS_ARTISTS
from engine.genres import STYLE_MAP, normalize
from engine.wikidata_evidence import style_label


def diagnose(releases, cache):
    artists = {}
    no_single_identity = 0
    for row in releases:
        ids = row.get("artist_ids") or []
        if len(ids) != 1 or ids[0] == VARIOUS_ARTISTS:
            no_single_identity += 1
            continue
        artists.setdefault(ids[0], []).append(row)
    counts, unmapped = Counter(), Counter()
    for identifier, rows in artists.items():
        entry = cache.get("artists", {}).get(identifier)
        if not entry:
            category = "never_retrieved"
        elif entry.get("status") != "matched":
            category = entry.get("status") if entry.get("status") in {"not_found", "ambiguous"} else "invalid_cache"
        else:
            labels = entry.get("labels") or []
            unknown = {label for label in labels if isinstance(label, str) and normalize(style_label(label)) not in STYLE_MAP}
            unmapped.update(unknown)
            if any(isinstance(label, str) and normalize(style_label(label)) in STYLE_MAP for label in labels):
                category = "mapped"
            elif unknown:
                category = "unmapped_only"
            elif not entry.get("labels_complete"):
                category = "legacy_empty_needs_recheck"
            else:
                category = "no_genre_evidence"
        counts[category] += 1
        counts[category + "_releases"] += len(rows)
    return {"unique_artists": len(artists), "releases_without_single_artist_id": no_single_identity,
            "categories": dict(sorted(counts.items())),
            "unmapped_styles": dict(sorted(unmapped.items()))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True)
    parser.add_argument("--cache", required=True)
    args = parser.parse_args()
    export = json.loads(Path(args.export).read_text())
    cache = json.loads(Path(args.cache).read_text())
    print(json.dumps(diagnose(export["releases"], cache), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
