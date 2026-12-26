"""Inventory a verified runtime bundle for source-retention review.

This is not a license determination. It emits provider names and aggregate
counts only, never raw source records or credentials.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from engine.runtime_bundle import verify


def audit(root, generation):
    root = Path(root)
    manifest = verify(root, generation)
    base = root / generation
    checkpoint = base / "checkpoint" / manifest["checkpoint_generation"]
    state = json.loads((checkpoint / "inventory.json").read_text())
    observations = Counter()
    exclusive = Counter()
    for record in state["records"].values():
        providers = {row["provider"] for row in record["observations"].values()}
        observations.update(row["provider"] for row in record["observations"].values())
        if len(providers) == 1:
            exclusive[next(iter(providers))] += 1
    sources = []
    for provider in sorted(set(observations) | set(state["source_runs"])):
        sources.append({"provider": provider, "observations": observations[provider],
                        "exclusive_records": exclusive[provider],
                        "has_run_metadata": provider in state["source_runs"],
                        "retention_permission": "not_established"})
    cache = {}
    for name in sorted(name for name in manifest["files"] if name.startswith("cache/") and name.endswith(".json")):
        payload = json.loads((base / name).read_text())
        cache[name] = {"collection_counts": {key: len(value) for key, value in payload.items() if isinstance(value, (dict, list))},
                       "retention_permission": "not_established"}
        # Approving an empty cache container must not silently approve data
        # inserted into that cache by a future workflow or provider.
        if any(isinstance(value, (dict, list)) and value for value in payload.values()):
            suffix = "#nonempty"
            if name == "cache/release-metadata-cache.json":
                try:
                    from engine.core_label_refresh import validate as validate_core_labels
                    validate_core_labels(payload)
                    suffix = "#musicbrainz-core-labels"
                except ValueError:
                    pass
            cache[name + suffix] = {"collection_counts": cache[name]["collection_counts"],
                                    "retention_permission": "not_established"}
        if name == "cache/release-metadata-cache.json" and any(payload.get(k) for k in ("cover_art", "cover_art_maintenance", "cover_art_exclusions")):
            from engine.core_artwork_refresh import validate as validate_cover_art
            validate_cover_art(payload)
            cache[name + "#cover-art-archive"] = {"collection_counts": cache[name]["collection_counts"],
                                                  "retention_permission": "not_established"}
        if name == "cache/wikidata-genre-cache.json" and payload.get("wikipedia"):
            cache[name + "#wikipedia"] = {"collection_counts": {"artists": len(payload["wikipedia"])},
                                          "retention_permission": "not_established"}
        if name == "cache/wikidata-genre-cache.json":
            for source in ('dbpedia','emk'):
                if payload.get(source+'_artist_genres') or (source=='dbpedia' and payload.get('dbpedia_album_genres')):
                    cache[name+'#'+source] = {"collection_counts": {"artists":len(payload.get(source+'_artist_genres',{})),"albums":len(payload.get('dbpedia_album_genres',{})) if source=='dbpedia' else 0},
                                              "retention_permission":"not_established"}
            if payload.get('acousticbrainz_album_genres') or payload.get('acousticbrainz_artist_genres'):
                cache[name+'#acousticbrainz']={"collection_counts":{"albums":len(payload.get('acousticbrainz_album_genres',{})),"artists":len(payload.get('acousticbrainz_artist_genres',{}))},"retention_permission":"not_established"}
            if payload.get('discogs_release_genres'):
                cache[name+'#discogs-releases']={"collection_counts":{"artists":len(payload['discogs_release_genres'])},"retention_permission":"not_established"}
        if name == "cache/apple-cache.json" and payload.get("genre_research"):
            cache[name + "#genre-research"] = {"collection_counts": {"artists": len(payload["genre_research"])},
                                                "retention_permission": "not_established"}
    return {"schema_version": 1, "bundle_generation": generation,
            "inventory_records": len(state["records"]), "sources": sources,
            "research_queue_items": len(state["research_queue"]), "caches": cache,
            "warnings": ["Source qualification is not private-storage permission.",
                         "Derived enrichment, metadata provenance, queues, and source-run errors also require review.",
                         "MusicBrainz genre-cache data is supplementary and not cleared for commercial public reuse.",
                         "Excluding sole-source records would make the recovery inventory incomplete."]}


def enforce(report, policy):
    """Require explicit review of observed sources and every bundled cache.

    This verifies the owner's supplied decision, not the underlying legal
    rights; downstream-derived state and source-run metadata need review too.
    """
    required = {"schema_version", "approved_sources", "approved_caches", "derived_state_reviewed", "source_run_metadata_reviewed"}
    if (not isinstance(policy, dict) or set(policy) != required or policy["schema_version"] != 1 or
            policy["derived_state_reviewed"] is not True or policy["source_run_metadata_reviewed"] is not True or
            any(not isinstance(policy[key], list) or any(not isinstance(x, str) or not x for x in policy[key]) or len(set(policy[key])) != len(policy[key])
                for key in ("approved_sources", "approved_caches"))):
        raise ValueError("Invalid source-retention approval policy")
    sources = {item["provider"] for item in report["sources"] if item["observations"]}
    missing_sources = sources - set(policy["approved_sources"])
    missing_caches = set(report["caches"]) - set(policy["approved_caches"])
    if missing_sources or missing_caches:
        raise ValueError("Retention approval missing for sources or caches")
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", required=True)
    parser.add_argument("--generation", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(audit(args.bundle_root, args.generation), indent=2, sort_keys=True))


if __name__ == "__main__": main()
