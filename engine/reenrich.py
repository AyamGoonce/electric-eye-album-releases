"""Reassess an existing checkpoint from cached evidence without discovery."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from engine.checkpoint import create_checkpoint, load_current
from engine.editorial import load_policy
from engine.enrichment import enrich_state
from engine.export import build_export
from engine.inventory import update_lifecycle


def rebuild(checkpoint_root, *, registry, policy, evidence, metadata_cache,
            label_mappings, genre_cache, electric_eye_cache, wikidata_cache=None, apple_cache=None, generated_at=None):
    current = load_current(checkpoint_root)
    if current is None:
        raise ValueError("Enrichment requires an existing checkpoint")
    generated_at = generated_at or datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="seconds")
    state = current["state"]
    if update_lifecycle(state, generated_at):
        state["updated_at"] = generated_at
    state = enrich_state(state, registry, policy=policy, evidence=evidence,
                         metadata_cache=metadata_cache, label_mappings=label_mappings,
                         genre_cache=genre_cache, electric_eye_cache=electric_eye_cache,
                         wikidata_cache=wikidata_cache, apple_cache=apple_cache)
    export = build_export(state, generated_at=generated_at)
    manifest = create_checkpoint(checkpoint_root, state, export)
    return {"generation": manifest["generation"], "counts": export["counts"],
            "genre_coverage": export["diagnostics"]["genre_coverage"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--registry", default="data/source_registry.json")
    parser.add_argument("--policy", default="data/editorial_policy.json")
    parser.add_argument("--evidence", default="data/enrichment_evidence.json")
    parser.add_argument("--metadata-cache", default="data/release_metadata_cache.json")
    parser.add_argument("--label-mappings", default="data/label_mappings.json")
    parser.add_argument("--genre-cache", default="data/genre_cache.json")
    parser.add_argument("--electric-eye-cache", default="data/electric_eye_cache.json")
    parser.add_argument("--wikidata-cache")
    parser.add_argument("--apple-cache")
    args = parser.parse_args(argv)
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    result = rebuild(args.checkpoint_root, registry=read(args.registry)["sources"],
                     policy=load_policy(args.policy), evidence=read(args.evidence),
                     metadata_cache=read(args.metadata_cache), label_mappings=read(args.label_mappings),
                     genre_cache=read(args.genre_cache), electric_eye_cache=read(args.electric_eye_cache),
                     wikidata_cache=read(args.wikidata_cache) if args.wikidata_cache else None,
                     apple_cache=read(args.apple_cache) if args.apple_cache else None)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
