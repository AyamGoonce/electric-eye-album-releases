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
    return {"schema_version": 1, "bundle_generation": generation,
            "inventory_records": len(state["records"]), "sources": sources,
            "research_queue_items": len(state["research_queue"]), "caches": cache,
            "warnings": ["Source qualification is not private-storage permission.",
                         "Derived enrichment, metadata provenance, queues, and source-run errors also require review.",
                         "MusicBrainz genre-cache data is supplementary and not cleared for commercial public reuse.",
                         "Excluding sole-source records would make the recovery inventory incomplete."]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", required=True)
    parser.add_argument("--generation", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(audit(args.bundle_root, args.generation), indent=2, sort_keys=True))


if __name__ == "__main__": main()
