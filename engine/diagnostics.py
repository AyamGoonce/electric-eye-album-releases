"""Read-only operational diagnostics for a validated backend export."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from zoneinfo import ZoneInfo

from engine.checkpoint import load_current
from engine.export import validate_export
from engine.genres import STYLE_MAP, normalize


def report(export, previous=None):
    validate_export(export)
    if previous is not None:
        validate_export(previous)
    today = datetime.fromisoformat(export["generated_at"]).astimezone(ZoneInfo("Europe/Paris")).date().isoformat()
    releases = export["releases"]
    upcoming = [row for row in releases if any(d >= today for d in row["candidate_dates"] + ([row["verified_date"]] if row["verified_date"] else []))]
    def coverage(rows):
        classified = sum(bool(row["genres"]) for row in rows)
        return {"records": len(rows), "classified": classified,
                "percent": round(100 * classified / len(rows), 2) if rows else 0.0,
                "provisional_only": sum(not row["genres"] and bool(row["genre_hints"]) for row in rows)}
    sources = defaultdict(list)
    for row in upcoming:
        for source in {item["provider"] for item in row["evidence"]}:
            sources[source].append(row)
    scopes = Counter()
    genres = Counter()
    missing = Counter()
    for row in upcoming:
        genres.update(set(row["genres"]))
        if not row["genres"]:
            missing["provisional_only" if row["genre_hints"] else "no_supported_evidence"] += 1
        for scope in {item["scope"] for item in row.get("genre_classifications", []) if item["status"] in {"confirmed", "strongly_supported"} and normalize(item["label"]) in STYLE_MAP}:
            scopes[scope] += 1
    result = {
        "generated_at": export["generated_at"],
        "overall": coverage(releases), "upcoming": coverage(upcoming),
        "genre_counts_upcoming": dict(sorted(genres.items())),
        "evidence_scopes_upcoming": dict(sorted(scopes.items())),
        "missing_genre_reasons_upcoming": dict(sorted(missing.items())),
        "by_source_upcoming": {name: {**coverage(rows), "unique_source_records": sum(len({x["provider"] for x in row["evidence"]}) == 1 for row in rows)} for name, rows in sorted(sources.items())},
        "source_health": dict(sorted(Counter(run["status"] for run in export["source_health"].values()).items())),
        "artist_identity": {"with_musicbrainz_ids": sum(bool(row["artist_ids"]) for row in upcoming),
                            "electric_eye_provisional": sum((row.get("electric_eye_artist_match") or {}).get("match_status") == "provisional_name" for row in upcoming),
                            "electric_eye_identifier_confirmed": sum((row.get("electric_eye_artist_match") or {}).get("match_status") == "identifier_confirmed" for row in upcoming),
                            "electric_eye_urls": sum(bool(row.get("electric_eye_artist_url")) for row in upcoming)},
        "source_retention": export["diagnostics"]["source_retention"],
        "open_research_items": export["counts"]["open_research_items"],
    }
    if previous is not None:
        old = {row["id"]: row for row in previous["releases"]}
        new = {row["id"]: row for row in releases}
        shared = set(old) & set(new)
        result["change"] = {"new_ids": len(set(new) - set(old)), "missing_ids": len(set(old) - set(new)),
                            "newly_classified": sum(not old[key]["genres"] and bool(new[key]["genres"]) for key in shared),
                            "lost_classification": sum(bool(old[key]["genres"]) and not new[key]["genres"] for key in shared)}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--previous-checkpoint-root")
    args = parser.parse_args(argv)
    current = load_current(args.checkpoint_root)
    previous = load_current(args.previous_checkpoint_root) if args.previous_checkpoint_root else None
    if current is None or (args.previous_checkpoint_root and previous is None):
        raise ValueError("Missing validated checkpoint")
    print(json.dumps(report(current["export"], previous["export"] if previous else None), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
