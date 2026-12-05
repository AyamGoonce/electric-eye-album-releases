"""Run one qualified discovery source for diagnostics without changing state."""
import argparse
import json
from pathlib import Path
from time import sleep

from engine.adapters import build_adapters
from engine.registry import validate_registry
from engine.shadow_all import fetch
from engine.source_batch import run_batch
from engine.shadow_health import unhealthy_sources


def diagnose(registry, name, *, read=fetch, pause=sleep):
    validate_registry(registry)
    matches = [source for source in registry if source["name"] == name]
    if len(matches) != 1:
        raise ValueError("Unknown source")
    result = run_batch(matches, build_adapters(read=read, pause=pause), max_sources=1)["sources"][name]
    rows = result.get("rows") or []
    return {"source": name, "status": result.get("status"),
            "candidates": len(rows), "dated": sum(bool(row.get("date")) for row in rows),
            "release_genre_evidence": sum(bool(row.get("genre_evidence")) for row in rows),
            "research_items": len(result.get("research") or []),
            "error": result.get("error"), "feeds": result.get("feeds") or [],
            "health_gate": unhealthy_sources({name: result}, matches).get(name)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--registry", default="data/source_registry.json")
    args = parser.parse_args(argv)
    report = diagnose(json.loads(Path(args.registry).read_text())["sources"], args.source)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "complete" and not report["health_gate"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
