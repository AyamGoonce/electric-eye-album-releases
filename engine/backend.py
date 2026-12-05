"""Build a recoverable backend checkpoint from a healthy shadow artifact."""
import argparse
from datetime import datetime, timedelta
from copy import deepcopy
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
          generated_at=None, metadata_cache=None, label_mappings=None,
          genre_cache=None, electric_eye_cache=None, mode="strict"):
    validate_shadow_coverage(registry, shadow)
    unhealthy = unhealthy_sources(shadow, registry)
    current = load_current(checkpoint_root)
    generated_at = generated_at or datetime.now(
        ZoneInfo("Europe/Paris")).isoformat(timespec="seconds")
    if mode not in {"strict", "retained"}:
        raise ValueError("Invalid backend mode")
    if unhealthy and mode == "strict":
        raise ValueError("Unhealthy shadow cannot advance state: " +
                         json.dumps(unhealthy, sort_keys=True))
    if unhealthy:
        shadow = retained_results(shadow, registry, unhealthy, current, generated_at)
    previous = current["state"] if current else empty_state()
    reconciled = reconcile_all(previous, shadow, generated_at)
    reviewed = apply_resolutions(reconciled["state"], resolutions)
    enriched = enrich_state(reviewed, registry,
                            evidence=evidence, policy=policy,
                            metadata_cache=metadata_cache,
                            label_mappings=label_mappings, genre_cache=genre_cache,
                            electric_eye_cache=electric_eye_cache)
    export = build_export(enriched, generated_at=generated_at)
    manifest = create_checkpoint(checkpoint_root, enriched, export)
    return {"generation": manifest["generation"],
            "changes": reconciled["changes"],
            "counts": export["counts"]}


def retained_results(shadow, registry, unhealthy, current, generated_at):
    """Use validated prior observations for a small minority, warning on age."""
    automated = sum(source["status"] in {"adapter_tested", "shadow_validated", "enabled"} for source in registry)
    if not current or len(unhealthy) > max(1, automated // 10):
        raise ValueError("Retained mode requires a checkpoint and limited failures")
    now = datetime.fromisoformat(generated_at)
    if now.tzinfo is None:
        raise ValueError("Build timestamp must be timezone-aware")
    result = deepcopy(shadow)
    for name, reason in unhealthy.items():
        prior = current["state"]["source_runs"].get(name, {})
        try:
            last = datetime.fromisoformat(prior["last_success_at"])
            age = now - last
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError("No valid retained source history: " + name) from exc
        if last.tzinfo is None or age < timedelta(0):
            raise ValueError("Invalid retained source history: " + name)
        warning = ("critical" if age >= timedelta(days=30) else
                   "warning" if age >= timedelta(days=7) else "recent")
        result[name] = {"status": "failed", "rows": [], "research": [],
                        "error": f"Retained previous observations: {reason}; staleness={warning}; age_days={age.days}"}
    return result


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
    parser.add_argument("--genre-cache", default="data/genre_cache.json")
    parser.add_argument("--electric-eye-cache", default="data/electric_eye_cache.json")
    parser.add_argument("--mode", choices=("strict", "retained"), default="strict")
    args = parser.parse_args(argv)
    result = build(shadow=_json(args.shadow),
                   registry=_json(args.registry)["sources"],
                   policy=load_policy(args.policy),
                   evidence=_json(args.evidence),
                   resolutions=_json(args.resolutions),
                   metadata_cache=_json(args.metadata_cache),
                   label_mappings=_json(args.label_mappings),
                   genre_cache=_json(args.genre_cache), electric_eye_cache=_json(args.electric_eye_cache), mode=args.mode,
                   checkpoint_root=args.checkpoint_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
