"""Build a recoverable backend checkpoint from a healthy shadow artifact."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from engine.checkpoint import create_checkpoint, load_current
from engine.editorial import load_policy
from engine.enrichment import enrich_state
from engine.export import build_export
from engine.inventory import empty_state, reconcile_all
from engine.research import apply_resolutions
from engine.registry import validate_shadow_coverage
from engine.shadow_health import unhealthy_sources


def build(*, shadow, registry, policy, evidence, resolutions, checkpoint_root,
          generated_at=None, metadata_cache=None, label_mappings=None):
    validate_shadow_coverage(registry, shadow)
    unhealthy = unhealthy_sources(shadow, registry)
    if unhealthy:
        raise ValueError("Unhealthy shadow cannot advance state: " +
                         json.dumps(unhealthy, sort_keys=True))
    current = load_current(checkpoint_root)
    previous = current["state"] if current else empty_state()
    generated_at = generated_at or datetime.now(
        ZoneInfo("Europe/Paris")).isoformat(timespec="seconds")
    reconciled = reconcile_all(previous, shadow, generated_at)
    reviewed = apply_resolutions(reconciled["state"], resolutions)
    enriched = enrich_state(reviewed, registry,
                            evidence=evidence, policy=policy,
                            metadata_cache=metadata_cache,
                            label_mappings=label_mappings)
    export = build_export(enriched, generated_at=generated_at)
    manifest = create_checkpoint(checkpoint_root, enriched, export)
    return {"generation": manifest["generation"],
            "changes": reconciled["changes"],
            "counts": export["counts"]}


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shadow", required=True)
    parser.add_argument("--checkpoint-root", required=True)
    parser.add_argument("--registry", default="data/source_registry.json")
    parser.add_argument("--policy", default="data/editorial_policy.json")
    parser.add_argument("--evidence", default="data/enrichment_evidence.json")
    parser.add_argument("--resolutions", default="data/research_resolutions.json")
    parser.add_argument("--metadata-cache", default="data/release_metadata_cache.json")
    parser.add_argument("--label-mappings", default="data/label_mappings.json")
    args = parser.parse_args(argv)
    result = build(shadow=_json(args.shadow),
                   registry=_json(args.registry)["sources"],
                   policy=load_policy(args.policy),
                   evidence=_json(args.evidence),
                   resolutions=_json(args.resolutions),
                   metadata_cache=_json(args.metadata_cache),
                   label_mappings=_json(args.label_mappings),
                   checkpoint_root=args.checkpoint_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
